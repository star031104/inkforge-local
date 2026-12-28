"""What earlier chapters hold about the one being written.

A long page wins every plain word count.  Twelve places used to be filled with
pages and summaries of the last few chapters, some of them twice, and hardly a
single fact came through.  Here a rare word counts more than a common one, each
kind of memory takes its turn, and whatever the prompt already shows is left
out.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from app.story.memory import normalize_thread_status, terms, thread_lifecycle
from app.story.told_since import told_since

KIND_LABELS = {
    "chapter": "前文摘要", "passage": "前文原文", "fact": "事实", "thread": "线索", "timeline": "经过",
    "relationship": "关系", "character_knowledge": "人物知情",
}
# Their title only repeats the label.
NAMELESS = {"fact", "timeline", "relationship"}
# One round of picks; a kind that runs out leaves its turn to the next.
TURNS = (
    "fact", "passage", "chapter", "fact", "relationship", "passage", "timeline", "fact", "character_knowledge", "thread",
)
PAGES_PER_CHAPTER = 2
EXCERPT_CHARS = 420
# How much a candidate loses for repeating what was picked before it, and when it is a plain repeat.
REPEAT_COST, SAME = 0.6, 0.92
# This many characters of a memory found in the prompt mean the prompt shows it.
SHOWN_CHARS = 36
TIMELINE_EVENTS = 60


@dataclass
class MemoryHit:
    kind: str
    title: str
    content: str
    score: float
    source_id: str = ""
    origin: str = "lexical"


@dataclass
class _Candidate:
    hit: MemoryHit
    core: str  # the words that would be in the prompt if it showed this already
    match: str  # the words compared with the query
    bonus: float = 0.0
    always: bool = False  # kept even when it shares no word with the query
    chapter: str = ""
    words: set[str] = field(default_factory=set)


def _plain(text: str) -> str:
    return re.sub(r"[^\w]", "", text)


def _chapters(project: dict[str, Any], current_index: int) -> Iterator[_Candidate]:
    for index, chapter in enumerate(project.get("chapters", [])[:current_index]):
        summary = str(chapter.get("summary", "") or "").strip()
        if summary:
            title = str(chapter.get("title", "") or "").strip()
            yield _Candidate(
                MemoryHit("chapter", f"第{index + 1}章" + (f"·{title}" if title else ""), summary, 0.0, str(chapter.get("id", ""))),
                summary, f"{title} {summary}",
                bonus=0.3 / math.sqrt(current_index - index), always=index >= current_index - 3,
            )


def _qualifier(visibility: str, confidence: str = "confirmed") -> str:
    return ("[未证实推测，不得写成客观真相]" if confidence == "suspected" else "") + {
        "private": "[私密事实，不代表其他人物知情]", "rumor": "[传闻，只能以传闻或猜测处理]",
    }.get(visibility, "")


def _facts(project: dict[str, Any], memory: dict[str, Any], number: int) -> Iterator[_Candidate]:
    for fact in memory.get("facts", []):
        if not isinstance(fact, dict) or not fact.get("active", True):
            continue
        since, until = (max(0, int(fact.get(key, 0) or 0)) for key in ("valid_from_chapter", "valid_until_chapter"))
        if (since and number < since) or (until and number > until):
            continue
        text = str(fact.get("text", "") or "")
        importance = min(5, max(1, int(fact.get("importance", 3))))
        confidence, visibility = str(fact.get("confidence", "confirmed")), str(fact.get("visibility", "objective"))
        told = "".join(f"（{row.since}）" for row in told_since(project, number, text)[:1])
        doubt = (0.25 if confidence == "suspected" else 0) + (0.15 if visibility == "rumor" else 0)
        yield _Candidate(
            MemoryHit("fact", "事实", _qualifier(visibility, confidence) + text + told, 0.0, str(fact.get("id", ""))),
            text, " ".join([text, *map(str, fact.get("tags", []) or [])]),
            bonus=0.1 * (importance - 3) - doubt, always=importance >= 5,
        )


def _threads(project: dict[str, Any], memory: dict[str, Any], current_index: int) -> Iterator[_Candidate]:
    open_threads = [
        item for item in memory.get("plot_threads", [])
        if isinstance(item, dict) and normalize_thread_status(item.get("status", "open")) != "closed"
    ]
    for place, thread in enumerate(open_threads):
        lifecycle = thread_lifecycle(project, thread, current_index)
        text = "；".join(
            str(thread.get(key, ""))
            for key in ("title", "type", "setup", "latest", "expected_payoff", "payoff_condition", "payoff") if thread.get(key)
        )
        for key, label in (("stakeholders", "相关人物"), ("knowledge_holders", "当前知情者")):
            if names := "、".join(str(item) for item in thread.get(key, []) or []):
                text += f"；{label}：{names}"
        state = f"；状态：{lifecycle['status']}；静默：{lifecycle['dormancy']}章；治理：{lifecycle['action']}"
        recent = place >= len(open_threads) - 5
        yield _Candidate(
            MemoryHit("thread", f"未结线索：{thread.get('title', '未命名')}", text + state, 0.0, str(thread.get("id", ""))),
            str(thread.get("latest") or thread.get("title") or ""), text,
            bonus=(0.6 if lifecycle["stale"] else 0) + (0.2 if recent else 0), always=recent or lifecycle["stale"],
        )


def _events(memory: dict[str, Any]) -> Iterator[_Candidate]:
    for event in memory.get("timeline", [])[-TIMELINE_EVENTS:]:
        if not isinstance(event, dict):
            continue
        text = f"{event.get('time', '')}｜{event.get('location', '')}：{event.get('event', '')}"
        if people := "、".join(str(item) for item in event.get("participants", []) or []):
            text += f"；参与者：{people}"
        if effects := "、".join(str(item) for item in event.get("effects", []) or []):
            text += f"；后果：{effects}"
        yield _Candidate(MemoryHit("timeline", "时间线", text, 0.0, str(event.get("id", ""))), str(event.get("event", "") or ""), text)


def _relations(memory: dict[str, Any]) -> Iterator[_Candidate]:
    for relation in memory.get("relationships", []):
        if not isinstance(relation, dict) or not relation.get("active", True):
            continue
        text = (
            f"{relation.get('left', '')}—{relation.get('right', '')}：{relation.get('state', '')}；张力：{relation.get('tension', '')}；"
            f"信任：{relation.get('trust', '')}；信息差：{relation.get('knowledge_gap', '')}"
        )
        yield _Candidate(
            MemoryHit("relationship", "关系状态", text, 0.0, str(relation.get("id", ""))), str(relation.get("state", "") or ""), text,
        )


def _indexed(project: dict[str, Any], rows: list[dict[str, Any]], number: int) -> Iterator[_Candidate]:
    """What the search index found; it alone knows the pages themselves."""
    stale_from = int(project.get("memory", {}).get("stale_from_chapter", 0) or 0)
    for place, item in enumerate(rows):
        if not isinstance(item, dict):
            continue
        kind, content = str(item.get("kind", "passage") or "passage"), str(item.get("content", "") or "").strip()
        source = int(item.get("chapter_number", 0) or 0)
        if not content or source >= number or (stale_from and source >= stale_from and kind != "passage"):
            continue
        source_id, origin = str(item.get("source_id", "")), str(item.get("origin", "fts5"))
        meant = "semantic" in origin  # close in meaning, perhaps without a shared word
        title = str(item.get("title", "") or "历史正文片段")
        yield _Candidate(
            MemoryHit(
                kind, f"第{source}章·{title}" if source and kind in {"passage", "chapter"} else title,
                _qualifier(str(item.get("visibility", "objective"))) + content, 0.0,
                source_id.removesuffix(":summary"), origin,
            ),
            content, f"{title} {content} {item.get('tags', '')}",
            bonus=0.4 * (1 - place / len(rows)) if meant else 0.0, always=meant, chapter=source_id.partition(":")[0],
        )


def _once(candidates: Iterable[_Candidate], shown: str, pages: str = "") -> list[_Candidate]:
    """Every memory once, without those the prompt shows in another section, and no page of the ``pages`` it holds."""
    prompt, open_pages, seen, kept = _plain(shown), _plain(pages), set(), []
    for item in candidates:
        key, core = (item.hit.kind, item.hit.source_id), _plain(item.core)[:SHOWN_CHARS]
        if not core or (item.hit.source_id and key in seen) or core in (open_pages if item.hit.kind == "passage" else prompt):
            continue
        seen.add(key)
        kept.append(item)
    return kept


def _weigh(candidates: list[_Candidate], query: str) -> dict[str, float]:
    """Score every candidate within its kind; returns what each word of the query is worth."""
    wanted = terms(query)
    for item in candidates:
        item.words = terms(item.match)
    frequency = Counter(word for item in candidates for word in item.words & wanted)
    worth = {
        word: math.log(1 + len(candidates) / count) * (1.0 if len(word) > 1 else 0.35) for word, count in frequency.items()
    }
    values = [sum(worth[word] for word in item.words & wanted) for item in candidates]
    best: dict[str, float] = {}
    for item, value in zip(candidates, values, strict=True):
        best[item.hit.kind] = max(best.get(item.hit.kind, 0.0), value)
    for item, value in zip(candidates, values, strict=True):
        item.hit.score = value / (best[item.hit.kind] or 1.0) + item.bonus
    return worth


def _alike(left: set[str], right: set[str]) -> float:
    shared = len(left & right)
    return shared / (len(left) + len(right) - shared) if shared else 0.0


def _next(queue: list[_Candidate], chosen: list[_Candidate]) -> tuple[_Candidate, float]:
    """The one that says most that has not been said, and how close it comes to one of the chosen.

    Being like another only takes away from a score, so whoever scores less
    than the best found so far need not be held against the chosen ones.
    """
    best: tuple[float, int, _Candidate, float] | None = None
    for place, item in sorted(enumerate(queue), key=lambda row: -row[1].hit.score):
        if best and item.hit.score < best[0]:
            break
        close = max((_alike(item.words, other.words) for other in chosen), default=0.0)
        value = item.hit.score - REPEAT_COST * close
        if best is None or (value, -place) > (best[0], -best[1]):
            best = (value, place, item, close)
    assert best is not None
    return best[2], best[3]


def _choose(candidates: list[_Candidate], limit: int) -> list[_Candidate]:
    waiting: dict[str, list[_Candidate]] = {}
    for item in candidates:
        waiting.setdefault(item.hit.kind, []).append(item)
    turns = [*TURNS, *(kind for kind in waiting if kind not in TURNS)]
    chosen: list[_Candidate] = []
    pages: Counter[str] = Counter()
    while len(chosen) < limit and any(waiting.values()):
        for kind in turns:
            queue = waiting.get(kind)
            if not queue or len(chosen) >= limit:
                continue
            item, close = _next(queue, chosen)
            queue.remove(item)
            if close > SAME or (kind == "passage" and pages[item.chapter] >= PAGES_PER_CHAPTER):
                continue
            pages[item.chapter] += kind == "passage"
            chosen.append(item)
    return chosen


def excerpt(text: str, worth: dict[str, float], size: int = EXCERPT_CHARS) -> str:
    """The stretch of a page that has most to do with the query."""
    if len(text) <= size:
        return text
    marks = [match.start() for match in re.finditer(r"(?<=[。！？!?”」\n])(?=[^。！？!?”」\s])", text)]
    spans = []
    for start in [0, *(mark for mark in marks if mark)]:
        end = next((mark for mark in reversed(marks) if start < mark <= start + size), min(len(text), start + size))
        end = len(text) if len(text) - start <= size else end
        spans.append((round(sum(worth.get(word, 0.0) for word in terms(text[start:end])), 6), start, end))
    # Of equally good stretches the middle one shows what comes before and after.
    best = [span for span in spans if span[0] == max(spans)[0]]
    _value, start, end = best[len(best) // 2]
    return ("……" if start else "") + text[start:end].strip() + ("……" if end < len(text) else "")


def retrieve_memories(
    project: dict[str, Any],
    query: str,
    current_chapter_index: int,
    limit: int = 12,
    indexed_hits: list[dict[str, Any]] | None = None,
    shown: str = "",
    pages: str = "",
) -> list[MemoryHit]:
    """The memories closest to ``query``, a few of every kind.

    ``shown`` is the text of the prompt's other sections: a fact or summary
    that stands there already does not use up a place here.  ``pages`` are
    the chapters it holds word for word.
    """
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    number = current_chapter_index + 1
    # The project's own records come first: where the index holds the same one, it says less.
    candidates = _once([
        *_chapters(project, current_chapter_index), *_facts(project, memory, number), *_threads(project, memory, current_chapter_index),
        *_events(memory), *_relations(memory), *_indexed(project, indexed_hits or [], number),
    ], shown, pages)
    worth = _weigh(candidates, query)
    chosen = _choose([item for item in candidates if item.always or item.words & worth.keys()], limit)
    for item in chosen:
        if item.hit.kind == "passage":
            item.hit.content = excerpt(item.hit.content, worth)
    return [item.hit for item in chosen]


def render_memories(hits: list[MemoryHit]) -> str:
    lines = []
    for hit in hits:
        title = "" if hit.kind in NAMELESS else f"{hit.title}："
        lines.append(f"- 【{KIND_LABELS.get(hit.kind, hit.kind)}】{title}{hit.content}")
    return "\n".join(lines)
