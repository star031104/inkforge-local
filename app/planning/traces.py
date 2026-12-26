"""Follow every thing, promise, secret and minor person of a plan from its first chapter to its last.

A reader who looks for clashes finds two lines that contradict each other.  A
half tally that lies in an old register in one chapter and in a coat lining
fourteen chapters later contradicts nothing: each line is fine, only nobody
took it out.  Such breaks show when one thing is followed at a time, so a
second reader keeps a continuity sheet, says where a path breaks off, and
mends the step that is missing.  A minor person who is called two names gets
one; the program changes the name everywhere itself.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK, LONG_READ_TOKENS
from app.planning.conflicts import CONFLICT_SCHEMA, SENTENCE, accepted_conflicts
from app.planning.doubts import Row, by_chapter
from app.planning.prompts import DIRECTOR_TRACE_PROMPT

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

MAX_TRACES = 16
_TEXT = {"type": "string"}
TRACE_SCHEMA = object_schema({
    "traces": {
        "type": "array", "maxItems": MAX_TRACES,
        "items": object_schema({"what": _TEXT, "path": _TEXT, "broken": _TEXT}),
    },
    **CONFLICT_SCHEMA["properties"],
    "same_person": {
        "type": "array", "items": object_schema({"names": {"type": "array", "items": _TEXT}, "use": _TEXT}),
    },
}, ["traces", "conflicts"])
_WHOLE = re.compile(r"^(?:无|没有|没断|没有断|全接得上|接得上)?[。.]?$")


def one_name(raw: Any, rows: Iterable[Row], settled: str, carded: Iterable[str]) -> dict[str, str]:
    """``{other name: the one that stays}`` for minor people a plan calls two names.

    A name the chapters in front already use is the one that stays.  Names of
    people with a card, and names that meet in one chapter, are left alone.
    """
    chapters = list(by_chapter(rows).values())
    carded = set(carded)
    renamed: dict[str, str] = {}
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("names"), list):
            continue
        use = str(item.get("use", "") or "").strip()
        names = [name for name in dict.fromkeys([*(str(text or "").strip() for text in item["names"]), use]) if name]
        places = {name: {place for place, text in enumerate(chapters) if name in _without(text, names, name)} for name in names}
        if len(names) < 2 or not use or any(len(name) < 2 or name in carded or not places[name] for name in names):
            continue
        if any(places[name] & places[other] for name in names for other in names if name != other):
            continue
        use = next((name for name in names if name in settled), use)
        renamed |= {name: use for name in names if name != use}
    return renamed


def _without(text: str, names: list[str], name: str) -> str:
    """The text without the longer names that contain ``name``: 周老六 is no 老六."""
    for other in names:
        if name != other and name in other:
            text = text.replace(other, "，")
    return text


def rename(value: Any, renamed: dict[str, str]) -> Any:
    """A part of a plan with every other name replaced by the one that stays."""
    if isinstance(value, dict):
        return {key: text if key in {"id", "number"} else rename(text, renamed) for key, text in value.items()}
    if isinstance(value, list):
        return [rename(item, renamed) for item in value]
    if not isinstance(value, str) or not renamed:
        return value
    every = sorted({*renamed, *renamed.values()}, key=len, reverse=True)
    return re.sub("|".join(map(re.escape, every)), lambda match: renamed.get(match[0], match[0]), value)


def _check(result: dict[str, Any]) -> None:
    traces = [item for item in result.get("traces") or [] if isinstance(item, dict) and str(item.get("what", "")).strip()]
    if not traces:
        raise ValueError("traces 是空的：先把东西、约定、消息、小人物一条一条跟出来")
    broken = [str(item["what"]) for item in traces if not _WHOLE.match(str(item.get("broken", "") or "").strip())]
    if broken and not result.get("conflicts") and not result.get("same_person"):
        raise ValueError(f"traces 写了 {'、'.join(broken[:4])} 断在哪里，conflicts 里却没有接上")


async def find_breaks(
    settings: dict[str, Any], rows: list[Row], *, settled: str, listed: str, carded: Iterable[str], completion: Completion,
    author: str = "",
) -> tuple[list[dict[str, str]], dict[str, str]]:
    """``(clashes, renamed)`` of one reading that follows one thing at a time.  Raises what the model call raises."""
    result, _warnings = await completion(
        settings,
        [
            {"role": "system", "content": DIRECTOR_TRACE_PROMPT},
            {"role": "user", "content": f"{settled}\n\n【这一卷的计划（还没有动笔）】\n{listed}"},
        ],
        temperature=0.1, max_tokens=5000, timeout_seconds=240, workload="planning", schema=TRACE_SCHEMA,
        validate=_check, think=CHECK, think_tokens=LONG_READ_TOKENS,
    )
    clashes = accepted_conflicts(result, rows, f"{settled}\n{listed}", SENTENCE, author)
    return clashes, one_name(result.get("same_person"), rows, settled, carded)
