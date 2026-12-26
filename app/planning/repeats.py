"""Judge the chapters of a plan that look alike, pair by pair.

Asked whether thirty planned chapters repeat anything, a small model says no.
Shown chapter 5 and chapter 18 side by side, it sees that the same boy falls
on the same stair.  So the program ranks the pairs by the rare words they
share, and every pair needs a verdict; a rewrite counts only when the two
chapters are less alike afterwards, or when the chapter tells something else
although the stair, the boy and the lamp are still there.
"""
from __future__ import annotations

import math
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK, LONG_READ_TOKENS
from app.planning.conflicts import bare_line
from app.planning.prompts import DIRECTOR_REPEATS_PROMPT
from app.planning.validation import _chinese_bigrams

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Pair = tuple[int, int]

ALIKE = 0.06
MAX_PAIRS = 12
MIN_LINE = 8
LONGEST = 1.8
# A rewritten chapter has to share this much less with its twin, or to have lost this much of its own wording.
LESS_ALIKE = 0.8
TOLD_ANEW = 0.25
# A line that lost so much of its words tells something else, and the lines around it have to follow.
ANOTHER_THING = 0.5
STORY_LINES = ("scene", "event", "goal", "conflict", "turning_point", "ending_hook")
AGAIN = "（上一次判为重复，可是没有改够，两章还是同一件事：这一次把发生的事、地点和结果一起换掉，写到它的几行都要改）"

_TEXT = {"type": "string"}
REPEATS_SCHEMA = object_schema({
    "pairs": {
        "type": "array",
        "items": object_schema({
            "number": {"type": "integer"}, "both": _TEXT, "same": {"type": "boolean"}, "chapter": {"type": "integer"},
            "rewrite": {"type": "object", "additionalProperties": _TEXT},
        }, ["number", "both", "same"]),
    },
})


def likeness(texts: dict[int, str], ignore: set[str]) -> dict[Pair, float]:
    """How much of the rare wording two chapters share, from 0 to 1.

    Words most chapters use weigh next to nothing, so the hero's daily tools
    do not make two chapters alike.
    """
    bags = {number: _chinese_bigrams(text) - ignore for number, text in texts.items()}
    spread = Counter(word for bag in bags.values() for word in bag)
    weight = {word: math.log(len(bags) / count) ** 2 for word, count in spread.items()}
    size = {number: math.sqrt(sum(weight[word] for word in bag)) for number, bag in bags.items()}
    order = sorted(bags)
    return {
        (first, second): sum(weight[word] for word in bags[first] & bags[second]) / (size[first] * size[second])
        for position, first in enumerate(order) for second in order[position + 1:] if size[first] and size[second]
    }


def alike(texts: dict[int, str], ignore: set[str], free: set[int], done: set[Pair]) -> list[Pair]:
    """The pairs worth a verdict, the closest first; at least one chapter of each may still change."""
    scores = likeness(texts, ignore)
    close = [
        pair for pair, score in scores.items()
        if score >= ALIKE and pair not in done and (pair[0] in free or pair[1] in free)
    ]
    return sorted(close, key=lambda pair: -scores[pair])[:MAX_PAIRS]


def _lost(before: str, after: str, names: set[str]) -> float:
    words = _chinese_bigrams(before) - names
    return len(words - _chinese_bigrams(after)) / len(words) if words else 0.0


def told_anew(before: dict[str, str], rewrite: dict[str, str], names: set[str]) -> bool:
    """Whether a chapter tells something else now, although people, place and things may stay the same."""
    told = {key: before[key] for key in STORY_LINES if key in before}
    return _lost("。".join(told.values()), "。".join({**told, **rewrite}.values()), names) >= TOLD_ANEW


def half_done(before: dict[str, str], rewrite: dict[str, str], names: set[str]) -> bool:
    """A new event among lines that still tell the old one: the chapter would contradict itself."""
    told = [key for key in STORY_LINES if key in before]
    moved = any(_lost(before[key], rewrite[key], names) >= ANOTHER_THING for key in ("event", "goal") if key in before and key in rewrite)
    return moved and 2 * sum(key in rewrite for key in told) < len(told) + 1


@dataclass(frozen=True)
class Verdict:
    pair: Pair
    both: str
    chapter: int
    rewrite: dict[str, str]


def _verdicts(raw: dict[str, Any], pairs: list[Pair], lines: dict[int, dict[str, str]], free: set[int]) -> list[Verdict]:
    """The pairs called the same event whose rewrite can be used."""
    found = []
    for item in raw.get("pairs", []) if isinstance(raw.get("pairs"), list) else []:
        number = int(item["number"]) if isinstance(item, dict) and str(item.get("number", "")).strip().isdigit() else 0
        if not 1 <= number <= len(pairs) or item.get("same") is not True:
            continue
        pair = pairs[number - 1]
        chapter = int(item["chapter"]) if str(item.get("chapter", "")).strip().isdigit() else 0
        asked = item.get("rewrite") if isinstance(item.get("rewrite"), dict) else {}
        rewrite = {
            key: text for name, value in asked.items()
            if (key := str(name).strip("[] ").split(".")[-1]) in lines.get(chapter, {})
            and MIN_LINE <= len(text := bare_line(value)) <= max(60, int(len(lines[chapter][key]) * LONGEST))
            and text != lines[chapter][key]
        }
        if chapter in pair and chapter in free and rewrite:
            found.append(Verdict(pair, str(item.get("both", "") or "").strip()[:60], chapter, rewrite))
    return found


async def judge_pairs(
    settings: dict[str, Any], context: str, pairs: list[Pair], lines: dict[int, dict[str, str]],
    shown: Callable[[int], str], free: set[int], again: set[Pair], completion: Completion,
) -> list[Verdict]:
    """One verdict per pair; ``again`` are those whose last rewrite changed next to nothing.

    Raises what the model call raises.
    """
    def validate(result: dict[str, Any]) -> None:
        answered = {
            int(item["number"]) for item in result.get("pairs", [])
            if isinstance(item, dict) and str(item.get("number", "")).strip().isdigit() and isinstance(item.get("same"), bool)
        }
        if missing := [str(number) for number in range(1, len(pairs) + 1) if number not in answered]:
            raise ValueError(f"第 {'、'.join(missing)} 对没有给出结论")

    listed = "\n\n".join(
        f"【第 {number} 对】{AGAIN if (first, second) in again else ''}\n{shown(first)}\n{shown(second)}"
        for number, (first, second) in enumerate(pairs, start=1)
    )
    result, _warnings = await completion(
        settings,
        [{"role": "system", "content": DIRECTOR_REPEATS_PROMPT}, {"role": "user", "content": f"{context}\n\n{listed}"}],
        temperature=0.2, max_tokens=600 + 260 * len(pairs), timeout_seconds=240, workload="planning",
        schema=REPEATS_SCHEMA, validate=validate, think=CHECK, think_tokens=LONG_READ_TOKENS,
    )
    return _verdicts(result, pairs, lines, free)
