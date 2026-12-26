"""Ask of every planned chapter what comes of it.

Two readers already keep dates, things and promises in order, and a plan they
have nothing against can still be a row of incidents: the culprit is named in
chapter fifteen and nobody stirs until chapter twenty-six, a proof is laid out
in public and forgotten, a woman who believed nothing in one chapter leads
everybody to the sluice in the next one she appears in.  A third reader names
for each chapter who later acts because of it, and mends what leads nowhere.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK, LONG_READ_TOKENS
from app.planning.conflicts import CONFLICT_SCHEMA, SENTENCE, accepted_conflicts
from app.planning.doubts import Row, by_chapter
from app.planning.prompts import DIRECTOR_CAUSES_PROMPT

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# The last chapters of a volume may leave it to the next one what comes of them.
OPEN_END = 2
# So many chapters without a person who had a part before and has one again.
LONG_ABSENCE = 5
MAX_ABSENT = 4
_TEXT, _NUMBER = {"type": "string"}, {"type": "integer"}
CAUSES_SCHEMA = object_schema({
    "links": {
        "type": "array",
        "items": object_schema({"number": _NUMBER, "changed": _TEXT, "next": _NUMBER, "how": _TEXT}, ["number", "changed", "next"]),
    },
    **CONFLICT_SCHEMA["properties"],
}, ["links", "conflicts"])


def absences(rows: Iterable[Row], people: Iterable[list[str]]) -> list[str]:
    """Who drops out of the plan for a long while and comes back."""
    chapters = by_chapter(rows)
    found = []
    for names in people:
        seen = sorted(number for number, text in chapters.items() if any(name in text for name in names))
        found += [
            (later - earlier, f"{names[0]}：第 {earlier} 章以后，到第 {later} 章才又出现")
            for earlier, later in zip(seen, seen[1:], strict=False) if later - earlier > LONG_ABSENCE
        ]
    return [text for _gap, text in sorted(found, reverse=True)[:MAX_ABSENT]]


def _number(value: Any) -> int:
    return int(value) if str(value).strip().isdigit() else 0


def _check(numbers: list[int]) -> Callable[[dict[str, Any]], None]:
    """Every chapter needs its line, and what leads nowhere needs an answer."""
    asked = numbers[:-OPEN_END] or numbers

    def validate(result: dict[str, Any]) -> None:
        links = {
            _number(item.get("number")): _number(item.get("next")) for item in result.get("links") or [] if isinstance(item, dict)
        }
        if missing := [str(number) for number in asked if number not in links]:
            raise ValueError(f"links 里没有第 {'、'.join(missing)} 章，一章也不能少")
        idle = [str(number) for number in asked if links[number] <= number]
        if idle and not result.get("conflicts"):
            raise ValueError(f"第 {'、'.join(idle)} 章后面没有人因为它做事，conflicts 里却没有接上")
    return validate


async def find_loose_ends(
    settings: dict[str, Any], rows: list[Row], *, settled: str, listed: str, aims: str, people: Iterable[list[str]],
    completion: Completion, author: str = "",
) -> list[dict[str, str]]:
    """The accepted rewrites that make chapters lead somewhere.  Raises what the model call raises."""
    away = "\n".join(f"- {text}" for text in absences(rows, people))
    context = f"{settled}\n\n【这一卷要达到的目标】\n{aims}"
    result, _warnings = await completion(
        settings,
        [
            {"role": "system", "content": DIRECTOR_CAUSES_PROMPT},
            {"role": "user", "content": f"{context}\n\n【这一卷的计划（还没有动笔）】\n{listed}" + (
                f"\n\n【程序数出来，很久没有露面的人】\n{away}" if away else ""
            )},
        ],
        temperature=0.1, max_tokens=5000, timeout_seconds=240, workload="planning", schema=CAUSES_SCHEMA,
        validate=_check(sorted(by_chapter(rows))), think=CHECK, think_tokens=LONG_READ_TOKENS,
    )
    return accepted_conflicts(result, rows, f"{context}\n{listed}", SENTENCE, author)
