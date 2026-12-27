"""A route changes with the page in hand, and as one piece.

What a replan rests on is a note of the written chapter, and a note is shorter
than the page.  六月三十他在赌坊等，人不到，他上门 had been noted as 六月三十在赌坊等:
two lines of a route that was to have him call at the office moved into the
gambling house, a third change was refused for want of proof, and in the end he
sat there waiting and then walked down the office stairs.  The page had never
spoken against the route at all.

So a second reader gets the chapters word for word.  He first says whether the
old route can still stand beside them, and where it cannot he goes through
every line of it, those the chapter has to keep as well.  What he has not
answered for stays as it was.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.conflicts import bare_line
from app.planning.validation import _chinese_bigrams
from app.story.near_text import near_chapters, render_near
from app.story.recalls import closest_passages

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

FIELD_NAMES = {"goal": "目标", "conflict": "阻力", "turning_point": "转折", "ending_hook": "章末"}
KEEP = "must_keep"
# The line of the beat a route stands on; it is no part of the route itself.
EVENT = "event"
# A line that goes along with a change still says most of what it said.
KEEPS_LINE = 0.5
MOST_LINES = 9

_TEXT = {"type": "string"}
WHOLE_ROUTE_SCHEMA = object_schema({
    "chapters": {"type": "array", "items": object_schema({
        "chapter": {"type": "integer"}, "page": _TEXT, "why": _TEXT, "verdict": {"type": "string", "enum": ["keep", "change"]},
        "lines": {"type": "array", "items": object_schema({"code": _TEXT, "rewrite": _TEXT}), "maxItems": MOST_LINES},
    })},
})

WHOLE_ROUTE_SYSTEM = """你是长篇小说的责任编辑。书写到某一章，有人说后面几章的路线和写好的正文对不上，想改其中几栏。这些路线动笔以前连着读过好几遍，一章的几栏说的是同一件事：只改一半，那一章就自己和自己打架；本来走得通的改了，前后扣好的地方就散了。
正文原文在前面，一章一章定：
1. 先在原文里找到想改的理由出自哪一句，连它前后的话读完整。理由是从提要里抄来的，提要常把话抄短。原文后半句留了余地，说话的人自己留了第二手，只是打算、猜测、吓唬人的话，原来的路线照样走得通。只要有一种说得通的走法，就写 keep，原来的字一个不动。
2. 原文真把路堵死了，才写 change。这时把这一章的每一栏从头读一遍：在哪里、谁在场、谁来谁去、什么时候、手里有什么，凡是跟着要变的，那一栏都写出改好以后的全文，“必须写到”的几条也一样；不用变的栏不写。没有毛病的字原样留着。改完把整章的几栏连起来读，只许有一种说法。
节拍里的日期和事件不能动，不能把事情挪到别的章，不能添出大事。
只返回严格 JSON，要改的每一章一条，先写前三样再定：{"chapters":[{"chapter":3,"page":"原文里那一两句，逐字照抄","why":"走得通的写怎么走得通，走不通的写堵在哪里，60字以内","verdict":"keep 或 change","lines":[{"code":"3.goal","rewrite":"这一栏改好以后的全文"}]}]}"""


def route_lines(route: dict[str, Any]) -> list[tuple[str, str, str]]:
    """``(key, label, text)`` of everything a route says will happen; ``must_keep.2`` is the second line it has to keep."""
    kept = route.get(KEEP) if isinstance(route.get(KEEP), list) else []
    rows = [(key, name, str(route.get(key, "") or "").strip()) for key, name in FIELD_NAMES.items()]
    rows += [(f"{KEEP}.{number}", f"必须写到{number}", str(text or "").strip()) for number, text in enumerate(kept, start=1)]
    return [row for row in rows if row[2]]


def line_name(key: str) -> str:
    name, _, number = key.partition(".")
    return "事件" if name == EVENT else FIELD_NAMES.get(name) or f"必须写到{number}"


def line_at(route: dict[str, Any], key: str) -> str | None:
    """What a route says under a key of ``route_lines``; ``None`` for a line it does not have."""
    name, _, number = key.partition(".")
    if name == KEEP:
        kept = route.get(KEEP) if isinstance(route.get(KEEP), list) else []
        return str(kept[int(number) - 1] or "").strip() if number.isdigit() and 0 < int(number) <= len(kept) else None
    return str(route.get(name, "") or "").strip() if name in FIELD_NAMES else None


def put_line(route: dict[str, Any], key: str, text: str) -> None:
    name, _, number = key.partition(".")
    if name == KEEP:
        route[KEEP] = [text if place == int(number) else line for place, line in enumerate(route[KEEP], start=1)]
    else:
        route[name] = text


def _pages(project: dict[str, Any], index: int, facts: list[str]) -> str:
    """The chapters just written, and of the older ones the passages the reasons come from."""
    near = near_chapters(project, index + 1)
    older = [
        f"第{number}章：{passage}"
        for found in closest_passages(project, index + 1, facts) for number, passage in found if number not in near
    ]
    return "\n\n".join(part for part in (render_near(project, index + 1), "\n".join(dict.fromkeys(older))) if part)


def _asked(project: dict[str, Any], proposals: list[dict[str, Any]]) -> str:
    parts = []
    for proposal in proposals:
        number = proposal["chapter"]
        route = project["chapters"][number - 1]["route"]
        parts.append("\n".join([
            f"第{number}章《{route.get('title', '')}》现在的路线：",
            *(f"[{number}.{key}] {label}：{text}" for key, label, text in route_lines(route)),
            "有人想这样改：",
            *(
                f"- [{number}.{key}] 理由是「{values.get('fact', '')}」；想改成：{values['after']}"
                for key, values in proposal["fields"].items()
            ),
        ]))
    return "\n\n".join(parts)


def _agreed(route: dict[str, Any], number: int, proposal: dict[str, Any], lines: Any) -> dict[str, dict[str, str]]:
    """The proposed changes with the second reader's wording over them, and the lines he found have to go along."""
    fields = {key: {"before": values["before"], "after": values["after"]} for key, values in proposal["fields"].items()}
    for item in lines if isinstance(lines, list) else []:
        key = str(item.get("code", "") if isinstance(item, dict) else "").strip().strip("[]").removeprefix(f"{number}.")
        before = line_at(route, key)
        if not before:
            continue
        after = bare_line(item.get("rewrite"), line_name(key))
        words = _chinese_bigrams(before)
        if len(words & _chinese_bigrams(after)) < KEEPS_LINE * len(words) or len(after) > max(60, int(len(before) * 1.8)):
            continue
        if after == before:
            fields.pop(key, None)
        else:
            fields[key] = {"before": before, "after": after}
    return fields


async def settle_whole_routes(
    project: dict[str, Any], index: int, proposals: list[dict[str, Any]], beats: str,
    *, settings: dict[str, Any], completion: Completion,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """``(changes, routes that stay with the reason, what went wrong)`` for proposed changes after chapter ``index``."""
    if not proposals:
        return [], [], ""
    facts = [str(values.get("fact", "")) for proposal in proposals for values in proposal["fields"].values()]
    user = "\n\n".join(part for part in (
        f"【正文原文】\n{_pages(project, index, list(dict.fromkeys(facts)))}",
        f"【节拍（日期和事件不可改）】\n{beats}" if beats else "",
        f"【后面几章的路线】\n{_asked(project, proposals)}",
    ) if part)
    try:
        result, _warnings = await completion(
            settings,
            [{"role": "system", "content": WHOLE_ROUTE_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.2, max_tokens=2400, timeout_seconds=240, workload="planning", schema=WHOLE_ROUTE_SCHEMA, think=PLAN,
        )
    except Exception as exc:  # noqa: BLE001 - the routes were read before; without an answer they stay
        if not recoverable_model_error(exc):
            raise
        return [], [], f"后面路线的改动没有核对成，沿用原路线：{exc}"
    answers = {
        item["chapter"]: item for item in result.get("chapters", [])
        if isinstance(item, dict) and isinstance(item.get("chapter"), int)
    } if isinstance(result, dict) and isinstance(result.get("chapters"), list) else {}
    changes, kept = [], []
    for proposal in proposals:
        number = proposal["chapter"]
        answer = answers.get(number, {})
        if answer.get("verdict") != "change":
            kept.append({"chapter": number, "why": " ".join(str(answer.get("why", "") or "没有人说得出原来的路线哪里走不通").split())[:80]})
            continue
        route = project["chapters"][number - 1]["route"]
        if fields := _agreed(route, number, proposal, answer.get("lines")):
            changes.append({**proposal, "fields": fields})
    return changes, kept, ""


def shown(changes: list[dict[str, Any]]) -> str:
    """第9章（目标、阻力、必须写到1）、第10章（章末）."""
    lines: dict[int, dict[str, None]] = {}
    for item in changes:
        lines.setdefault(item["chapter"], {}).update(dict.fromkeys(map(line_name, item["fields"])))
    return "、".join(f"第{number}章（{'、'.join(names)}）" for number, names in lines.items())
