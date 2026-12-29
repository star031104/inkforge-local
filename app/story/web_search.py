"""Searching the web and reading a page of it.

Every new book used to search through Bing's RSS feed, which needs no key.
Tried from the author's own network it answered “宋代 仵作 验尸 格目” with a
cipher made of animal noises and “明代漕运” with how to level up on a video site,
three queries out of three.  DeepSeek has had a search of its own since
November 2026: the key that writes the book is enough, it returns a summary of
each page and says how far the site can be trusted, and a search costs $0.00075.
So that is what is used where the book is written with DeepSeek; whoever writes
with something else names a SearXNG, a Brave key or Wikipedia.

Whatever comes back is somebody else's text.  Nothing here follows it: rows that
do not share a word with the question, and sites that carry fiction, are left
out, and a page is only fetched from a public address.
"""
from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from html import unescape
from typing import Any
from urllib.parse import quote_plus, urljoin, urlparse

import httpx

from app.llm import telemetry
from app.llm.providers import guess_server, resolved_api_key
from app.story.memory import relevance, terms

AUTO, DEEPSEEK, WIKIPEDIA, SEARXNG, BRAVE = "auto", "deepseek", "wikipedia", "searxng", "brave"
SERVICE_NAMES = {DEEPSEEK: "DeepSeek 搜索", WIKIPEDIA: "Wikipedia", SEARXNG: "SearXNG", BRAVE: "Brave Search"}
PROVIDERS = (AUTO, DEEPSEEK, WIKIPEDIA, SEARXNG, BRAVE)

DEEPSEEK_SEARCH_URL = "https://api.deepseek.com/v1/tools/search"
# https://api-docs.deepseek.com/quick_start/pricing/: only a search that found something is charged.
DEEPSEEK_SEARCH_USD = 0.00075
AGENT = {"User-Agent": "InkForge-Research/1.0"}
SEARCH_SECONDS, PAGE_SECONDS = 25.0, 15.0
PAGE_BYTES, PAGE_CHARS, REDIRECTS = 3_000_000, 120_000, 5
# Worth another try after a moment.
BUSY = {408, 429, 500, 502, 503, 504}
# So many of the pairs of a question stand in a row, or it is about something else.
ON_TOPIC = 0.2
# Novels and films get it wrong as readily as this book would.
FICTION_SITES = (
    "qidian.com", "jjwxc.net", "fanqienovel.com", "zongheng.com", "17k.com", "hongxiu.com", "xxsy.net", "readnovel.com",
    "ciweimao.com", "sfacg.com", "faloo.com", "qimao.com", "webnovel.com", "wattpad.com", "iqiyi.com", "youku.com",
)
_FICTION_TITLE = re.compile(r"最新章节|全文免费阅读|小说网|无弹窗|第[零〇一二三四五六七八九十百千\d]+章")
_CHARSET = re.compile(rb"""charset\s*=\s*["']?\s*([A-Za-z0-9_\-]+)""", re.I)
# Proxies that answer DNS themselves hand out addresses of this block; it is no network anybody has at home.
_PROXY_DNS = ipaddress.ip_network("198.18.0.0/15")


class SearchError(ValueError):
    """No answer from the search service, in words the author can act on."""


def _research(settings: dict[str, Any]) -> dict[str, Any]:
    value = settings.get("research") if isinstance(settings, dict) else None
    return value if isinstance(value, dict) else {}


def _deepseek_key(settings: dict[str, Any]) -> str:
    """The key of the writing endpoint, and only where that endpoint is DeepSeek's: no other key is ever sent there."""
    return resolved_api_key(settings) if guess_server(str(settings.get("base_url") or "")) == "deepseek" else ""


def normalize_provider(value: Any) -> str:
    """A stored choice; ``bing_rss`` was everybody's default and finds nothing, so it counts as no choice."""
    name = str(value or "").strip().lower()
    return name if name in PROVIDERS else AUTO


def search_provider(settings: dict[str, Any]) -> str:
    """The service a search goes to."""
    research = _research(settings)
    chosen = normalize_provider(research.get("provider"))
    if chosen != AUTO:
        return chosen
    if _deepseek_key(settings):
        return DEEPSEEK
    if str(research.get("searxng_url") or "").strip():
        return SEARXNG
    if str(research.get("brave_api_key") or "").strip():
        return BRAVE
    # With DeepSeek's address and no key it is the key that is missing, and that is what the author should be told.
    return DEEPSEEK if guess_server(str(settings.get("base_url") or "")) == "deepseek" else WIKIPEDIA


def searches_by_itself(settings: dict[str, Any]) -> bool:
    """Whether the software may search unasked: at DeepSeek, which gets the whole book anyway, or where the author named a service."""
    return search_provider(settings) != WIKIPEDIA or normalize_provider(_research(settings).get("provider")) == WIKIPEDIA


def html_text(raw: str) -> str:
    value = re.sub(r"(?is)<(script|style|noscript).*?>.*?</\1>", " ", raw)
    value = re.sub(r"(?s)<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", unescape(value)).strip()


def site_of(url: str) -> str:
    return (urlparse(str(url or "")).hostname or "").lower().removeprefix("www.")


def is_fiction(row: dict[str, Any]) -> bool:
    site = site_of(row.get("url", ""))
    return any(site == name or site.endswith(f".{name}") for name in FICTION_SITES) or bool(_FICTION_TITLE.search(str(row.get("title", ""))))


def _pairs(text: str) -> set[str]:
    return {term for term in terms(text) if len(term) > 1}


def on_topic(query: str, row: dict[str, Any]) -> bool:
    asked = _pairs(query)
    if not asked:
        return True
    return len(asked & _pairs(f"{row.get('title', '')} {row.get('snippet', '')} {row.get('text', '')}")) >= ON_TOPIC * len(asked)


def _row(provider: str, title: Any, url: Any, snippet: Any, **more: Any) -> dict[str, Any]:
    link = str(url or "").strip()
    return {
        "title": html_text(str(title or ""))[:200], "url": link if link.startswith(("http://", "https://")) else "",
        "snippet": html_text(str(snippet or ""))[:600], "provider": provider, "site": site_of(link),
        "text": "", "date": "", "authority": -1, **more,
    }


def _why(status: int) -> str:
    return {
        401: "Key 不对，或者已经失效", 402: "账户余额不足", 403: "服务拒绝了这次请求", 404: "搜索地址不对", 429: "搜得太频繁，被限流了",
    }.get(status, f"服务返回 {status}")


async def _answer(client: httpx.AsyncClient, method: str, url: str, **request: Any) -> dict[str, Any]:
    """The JSON of one search, tried twice where the service is busy."""
    for attempt in range(2):
        try:
            response = await client.request(method, url, **request)
        except httpx.TimeoutException as exc:
            raise SearchError("搜索服务没有按时回应") from exc
        except httpx.HTTPError as exc:
            raise SearchError("连不上搜索服务，请检查网络") from exc
        if response.status_code in BUSY and not attempt:
            await asyncio.sleep(1.5)
            continue
        if response.status_code != 200:
            raise SearchError(_why(response.status_code))
        try:
            data = response.json()
        except ValueError as exc:
            raise SearchError("搜索服务返回的不是结果") from exc
        return data if isinstance(data, dict) else {}
    raise SearchError("搜索服务没有回应")


def _rows(value: Any) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


async def _deepseek(client: httpx.AsyncClient, settings: dict[str, Any], query: str, count: int) -> list[dict[str, Any]]:
    key = _deepseek_key(settings)
    if not key:
        raise SearchError("没有 DeepSeek 的接口地址或 Key，请在模型设置里填好并保存，或者换一种检索服务")
    data = await _answer(
        client, "POST", DEEPSEEK_SEARCH_URL, headers={"Authorization": f"Bearer {key}"}, json={"query": query, "count": count},
    )
    found = _rows(data.get("results"))
    if found:
        telemetry.record_fee(settings, "research", "deepseek-search", DEEPSEEK_SEARCH_USD)
    return [
        _row(
            DEEPSEEK, row.get("title"), row.get("url"), row.get("snippet") or row.get("summary"),
            text=html_text(str(row.get("summary") or row.get("snippet") or ""))[:1600], date=str(row.get("date") or "")[:10],
            authority=int(row["authority"]) if isinstance(row.get("authority"), (int, float)) else -1,
        )
        for row in found
    ]


async def _searxng(client: httpx.AsyncClient, settings: dict[str, Any], query: str, count: int) -> list[dict[str, Any]]:
    # The author's own server, as a rule on this very machine: here a local address is right.
    endpoint = str(_research(settings).get("searxng_url") or "").strip().rstrip("/")
    parsed = urlparse(endpoint)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise SearchError("请在模型设置里填好 SearXNG 地址，例如 http://127.0.0.1:8888")
    data = await _answer(client, "GET", f"{endpoint}/search", params={"q": query, "format": "json"})
    return [_row(SEARXNG, row.get("title"), row.get("url"), row.get("content")) for row in _rows(data.get("results"))[:count]]


async def _brave(client: httpx.AsyncClient, settings: dict[str, Any], query: str, count: int) -> list[dict[str, Any]]:
    token = str(_research(settings).get("brave_api_key") or "").strip()
    if not token:
        raise SearchError("尚未配置 Brave Search API Key")
    data = await _answer(
        client, "GET", "https://api.search.brave.com/res/v1/web/search",
        params={"q": query, "count": count}, headers={"X-Subscription-Token": token},
    )
    web = data.get("web") if isinstance(data.get("web"), dict) else {}
    return [_row(BRAVE, row.get("title"), row.get("url"), row.get("description")) for row in _rows(web.get("results"))[:count]]


async def _wikipedia(client: httpx.AsyncClient, settings: dict[str, Any], query: str, count: int) -> list[dict[str, Any]]:
    data = await _answer(
        client, "GET", "https://zh.wikipedia.org/w/api.php",
        params={"action": "query", "list": "search", "srsearch": query, "format": "json", "utf8": 1, "srlimit": count},
    )
    found = data.get("query") if isinstance(data.get("query"), dict) else {}
    return [
        _row(
            WIKIPEDIA, row.get("title"), f"https://zh.wikipedia.org/wiki/{quote_plus(str(row.get('title', '')).replace(' ', '_'))}",
            row.get("snippet"), authority=2,
        )
        for row in _rows(found.get("search"))[:count]
    ]


_SERVICES = {DEEPSEEK: _deepseek, SEARXNG: _searxng, BRAVE: _brave, WIKIPEDIA: _wikipedia}


async def search_sources(settings: dict[str, Any], query: str, limit: int = 8) -> list[dict[str, Any]]:
    """``[{"title","url","snippet","text","site","date","authority","provider"}]``, best first; raises ``SearchError``."""
    query = re.sub(r"\s+", " ", str(query or "")).strip()[:200]
    if not query:
        raise SearchError("请写要查什么")
    async with httpx.AsyncClient(timeout=SEARCH_SECONDS, headers=AGENT) as client:
        provider = search_provider(settings)
        try:
            rows = await _SERVICES[provider](client, settings, query, max(limit, 8))
        except SearchError as exc:
            raise SearchError(f"{SERVICE_NAMES[provider]}：{exc}") from exc
    kept: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row["url"] and row["title"] and not is_fiction(row) and on_topic(query, row):
            kept.setdefault(row["url"], row)
    return list(kept.values())[:limit]


# --------------------------------------------------------------------------
# Reading a page
# --------------------------------------------------------------------------

def public_url(url: str) -> None:
    """Raises unless ``url`` is a page on the public web."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("只允许公开的 http/https 资料地址")
    if parsed.username or parsed.password:
        raise ValueError("资料地址不能包含账号或密码")
    if parsed.hostname.lower() in {"localhost", "localhost.localdomain"}:
        raise ValueError("不允许访问本机地址")
    try:
        literal = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        literal = None
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except (OSError, UnicodeError) as exc:
        raise ValueError("资料地址无法解析") from exc
    for address in addresses:
        ip = ipaddress.ip_address(str(address[4][0]).split("%")[0])
        if not ip.is_global and (literal is not None or ip not in _PROXY_DNS):
            raise ValueError("不允许访问内网或保留地址")


def page_text(body: bytes, content_type: str) -> str:
    """The words of a page; many Chinese sites say only in the page itself that it is GBK, some nowhere."""
    named = _CHARSET.search(content_type.encode("ascii", "ignore")) or _CHARSET.search(body[:4096])
    for name in (*([named.group(1).decode("ascii")] if named else []), "utf-8", "gb18030"):
        try:
            return html_text(body.decode("gb18030" if name.lower() in {"gb2312", "gbk"} else name))
        except (LookupError, UnicodeDecodeError):
            continue
    return html_text(body.decode("utf-8", "replace"))


async def fetch_public_source(url: str) -> dict[str, str]:
    """``{"url","text"}`` of a public page; every address on the way there is looked at before it is asked."""
    async with httpx.AsyncClient(timeout=PAGE_SECONDS, headers=AGENT) as client:
        for _hop in range(REDIRECTS + 1):
            await asyncio.to_thread(public_url, url)
            async with client.stream("GET", url) as response:
                if response.is_redirect and response.headers.get("location"):
                    url = urljoin(url, response.headers["location"])
                    continue
                response.raise_for_status()
                kind = str(response.headers.get("content-type", "")).lower()
                if not any(value in kind for value in ("text/", "html", "xml", "json")):
                    raise ValueError("该地址不是可提取的文本资料")
                body = b""
                async for piece in response.aiter_bytes():
                    body += piece
                    if len(body) > PAGE_BYTES:
                        raise ValueError("资料页面过大，拒绝导入")
                return {"url": url, "text": page_text(body, kind)[:PAGE_CHARS]}
    raise ValueError("资料地址转来转去，没有打开")


def passages(text: str, query: str, limit: int = 1200) -> str:
    """The sentences of a page that are about ``query``, in their order."""
    pieces = [piece for piece in re.findall(r"[^。！？!?]+[。！？!?]?", text) if piece.strip()]
    asked, size, chosen = terms(query), 0, set()
    for place in sorted(range(len(pieces)), key=lambda at: -relevance(asked, pieces[at][:400])):
        piece = pieces[place][:400]
        if size + len(piece) > limit or relevance(asked, piece) <= 0:
            break
        chosen.add(place)
        size += len(piece)
    return "".join(pieces[place][:400] for place in sorted(chosen)).strip()


async def with_page_text(rows: list[dict[str, Any]], query: str, pages: int = 3) -> list[dict[str, Any]]:
    """The rows with words to go by: a service that gives only a line of each page has the first few read."""
    async def read(row: dict[str, Any]) -> dict[str, Any]:
        try:
            page = await asyncio.wait_for(fetch_public_source(row["url"]), PAGE_SECONDS)
        except Exception:  # noqa: BLE001 - a page that does not open leaves the line the search gave
            return {**row, "text": row["snippet"]}
        return {**row, "text": passages(page["text"], query) or row["snippet"]}

    bare = [row for row in rows if not row["text"]][:pages]
    known = {row["url"]: row for row in await asyncio.gather(*(read(row) for row in bare))}
    return [known.get(row["url"]) or {**row, "text": row["text"] or row["snippet"]} for row in rows]
