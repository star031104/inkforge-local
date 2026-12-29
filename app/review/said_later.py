"""What later chapters already say of a thing that is to be put right in an earlier one.

The review of a volume saw that two chapters promise to show the plate in public on the thirteenth, and that the next one
begins on the fourteenth.  It asked for a word on why nothing had come of it, 如韩敬斋未到、塘务厅不肯开柜, and the
chapter got both, word for word: he had not come.  Three chapters on a guard reads from his slip that he had come and
wanted to take the plate away.  Whoever mended the chapter had only that chapter, and it passed with a hundred points.

So whoever carries out a list is shown the lines of the chapters behind that speak of the same matter, and what he
wrote is held against them.  The program finds them by the words an entry has in common with a paragraph; the fewer
paragraphs have a word, the more it counts, and a day counts like a word.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from math import log
from typing import Any

from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.story.own_plan import naming_pairs

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# So many lines for an entry, so long each; and what a paragraph must have in common with it: so many words, and so much
# weight, where a word that stands in one paragraph only weighs 1 and one that stands in all of them nothing.
MOST, LONGEST, SHARED, WEIGHT = 4, 150, 3, 1.75
_NUMBER = re.compile(r"[初一二三四五六七八九十廿卅百]{2,}")
_CHAPTERS = re.compile(r"第[\d\s、，和到至—-]+章")

CLASH, FINE = "打架", "不打架"
_TEXT = {"type": "string"}
LATER_SCHEMA = object_schema({"checked": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "here": _TEXT, "there": _TEXT, "verdict": {"type": "string", "enum": [CLASH, FINE]}, "what": _TEXT},
    ["n", "here", "there", "verdict", "what"],
)}}, ["checked"])
LATER_SYSTEM = """一部长篇小说回头改了前面一章的几句话。后面几章早就写完了，读者接着就会读到，不会再改。每一条给你两样：前面那一章现在的几句，后面某一章里说到同一件事的原话。
每一条都答：
- here：照前面那几句，这件事是怎样的：哪一天，谁来了谁没来，谁做了什么、不肯做什么，为的什么。照字面写，不超过 50 字；没有说到这件事，写“没有说到”。
- there：照后面那一句，这件事是怎样的，同样几样，照字面写，不超过 50 字。
- verdict：两边只要有一样照字面不能同时是真的，写“打架”，比如一处说信当夜就烧了，一处说第二天信还在他手里；说法不同、一处多说几句、一处没有提，都不算，写“不打架”。
- what：“打架”的，写清哪一样对不上，不超过 40 字；“不打架”写空字符串。
只返回 JSON：{"checked":[{"n":1,"here":"","there":"","verdict":"不打架","what":""}]}"""


def said_later(project: dict[str, Any], index: int, item: dict[str, Any]) -> list[str]:
    """``第28章：……`` for each paragraph behind chapter ``index + 1`` that speaks of what the entry is about."""
    asked = _CHAPTERS.sub("", f"{item.get('message', '')}\n{item.get('suggestion', '')}")
    words = naming_pairs(asked) | set(_NUMBER.findall(asked))
    pages = [
        (number, text) for number, chapter in enumerate(project.get("chapters", [])[index + 1:], start=index + 2)
        for part in str(chapter.get("content", "") or "").split("\n") if (text := part.strip())
    ]
    held = [{word for word in words if word in text} for _number, text in pages]
    among = {word: sum(word in found for found in held) for word in words}
    weight = {word: log((len(pages) + 1) / count) / log(len(pages) + 1) for word, count in among.items() if count}
    scored = [(sum(weight[word] for word in found), place) for place, found in enumerate(held) if len(found) >= SHARED]
    best = sorted((score, -place) for score, place in scored if score >= WEIGHT)[-MOST:]
    return [f"第{pages[-place][0]}章：{pages[-place][1][:LONGEST]}" for _score, place in sorted(best, key=lambda one: -one[1])]


async def against_what_follows(
    changed: list[tuple[int, str]], later: dict[int, list[str]], naming: str, settings: dict[str, Any], completion: Completion
) -> dict[int, str]:
    """``{entry: what does not agree}`` for what was written for an entry and the lines behind that speak of the same thing."""
    pairs = [(entry, text, line) for entry, text in changed if text.strip() for line in later.get(entry) or []]
    if not pairs:
        return {}
    shown = [f"【{number}】前面那一章现在的几句：\n{text}\n后面{line}" for number, (_entry, text, line) in enumerate(pairs, start=1)]
    verdicts: dict[int, tuple[str, str]] = {}

    def validate(result: dict[str, Any]) -> None:
        rows = [row for row in result.get("checked") or [] if isinstance(row, dict)]
        verdicts.update({row.get("n"): (str(row.get("verdict", "")), str(row.get("what", "") or "").strip()) for row in rows})
        missing = [str(number) for number in range(1, len(pairs) + 1) if verdicts.get(number, ("", ""))[0] not in (CLASH, FINE)]
        if missing:
            raise ValueError(f"第 {'、'.join(missing)} 条没有判")

    try:
        await completion(
            settings,
            [{"role": "system", "content": LATER_SYSTEM}, {"role": "user", "content": "\n\n".join(part for part in (naming, *shown) if part)}],
            temperature=0.1, max_tokens=300 + 160 * len(pairs), timeout_seconds=180, workload="audit", schema=LATER_SCHEMA,
            validate=validate, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - the text is what was asked for; nobody has held it against what follows
        if not recoverable_model_error(exc):
            raise
    found: dict[int, str] = {}
    for number, (entry, _text, line) in enumerate(pairs, start=1):
        verdict, what = verdicts.get(number, ("", ""))
        if verdict == CLASH:
            found.setdefault(entry, f"和{line.partition('：')[0]}已经写定的对不上：{what[:60]}")
    return found
