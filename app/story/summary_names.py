"""Names for the 他 and 她 of chapter summaries, read from the chapters themselves.

Later chapters are shown a summary and never the page.  钟四娘 “要他找出三十一个
人的名字” stood right behind a sentence about the debt collector; shortened to a
line, the task was his, and nothing in the summary says otherwise.  The chapter
does.  So every pronoun gets a number, the chapter is asked for each of them,
and a name counts only with the words of the page that show it.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.story.cast import named_in, names_of
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

_PRONOUN = re.compile(r"(?<!其)[他她](?![们人])")
_SAID = re.compile(r"“[^”]*”|「[^」]*」|『[^』]*』")
QUOTE_MATCH, MIN_QUOTE = 0.85, 6
UNKNOWN = "不明"

SCHEMA = object_schema({"names": {"type": "array", "items": object_schema({
    "n": {"type": "integer"}, "quote": {"type": "string"}, "who": {"type": "string"},
})}})
SYSTEM = """下面是一部长篇小说里几章的【正文】和【摘要】。后面的章节只看得到摘要，看不到正文，所以摘要里的“他”“她”都要换成名字。每个“他”“她”后面标了编号，像“他〔3〕”。请对着正文，逐个说清楚指的是谁。
names 里每个编号一条，不许漏：
- n：编号；
- quote：【正文】里讲这件事的话，逐字照抄 8 到 60 字。要从【正文】里抄，不要抄【摘要】；
- who：指的是谁，只写名字，用【摘要】里对这个人的叫法；【摘要】里没有这个人的名字，就用【正文】里的叫法。看了正文还是说不准，写“不明”。
摘要里前一句刚说到谁，“他”不一定就是谁：要看【正文】里这件事是谁做的，对谁做的。
只输出 JSON：{"names":[{"n":1,"quote":"……","who":"……"}]}"""


def pronouns(text: str) -> list[int]:
    """Where a summary says 他 or 她 for somebody; what people say in quotation marks keeps its own."""
    bare = _SAID.sub(lambda said: "“" * len(said[0]), text)
    return [match.start() for match in _PRONOUN.finditer(bare)]


def _called(project: dict[str, Any], summary: str, content: str, who: Any) -> str:
    """The name a summary is to use for ``who``; ``""`` for somebody neither the cast nor the chapter knows."""
    told = " ".join(str(who or "").split())
    for person in project.get("characters", []) or []:
        if told and named_in(person, told):
            return next((name for name in names_of(person) if name in summary), names_of(person)[0])
    known = len(told) > 1 and told != UNKNOWN and not _PRONOUN.search(told) and (told in summary or told in content)
    return told if known else ""


async def name_people(project: dict[str, Any], numbers: list[int], completion: Completion) -> list[int]:
    """Put names for the pronouns in the summaries of these chapters; returns the chapters whose summary changed."""
    asked: dict[int, tuple[int, int]] = {}
    shown = []
    for number in numbers:
        chapter = project["chapters"][number - 1]
        summary, found, last = str(chapter.get("summary") or ""), [], 0
        for place in pronouns(summary):
            asked[len(asked) + 1] = (number, place)
            found.append(f"{summary[last:place + 1]}〔{len(asked)}〕")
            last = place + 1
        if found:
            shown.append(f"第{number}章【正文】\n{chapter.get('content', '')}\n第{number}章【摘要】\n{''.join(found)}{summary[last:]}")
    if not asked:
        return []
    names: dict[int, str] = {}

    def validate(answer: dict[str, Any]) -> None:
        told = {item.get("n"): item for item in answer.get("names") or [] if isinstance(item, dict)}
        faults = []
        for n, (number, _place) in asked.items():
            chapter, item = project["chapters"][number - 1], told.get(n)
            if item is None:
                faults.append(f"names 里漏了编号 {n}")
            elif str(item.get("who") or "").strip() == UNKNOWN:
                names.pop(n, None)
            elif not (name := _called(project, str(chapter.get("summary") or ""), str(chapter.get("content") or ""), item.get("who"))):
                faults.append(f"编号 {n} 的 who 要写一个人的名字")
            elif len(quote := str(item.get("quote") or "").strip()) < MIN_QUOTE or not verify_quote(
                str(chapter.get("content") or ""), quote, QUOTE_MATCH,
            )["verified"]:
                faults.append(f"编号 {n} 的 quote 在第 {number} 章的【正文】里找不到，要逐字照抄")
            else:
                names[n] = name
        if faults:
            raise ValueError("；".join(faults))

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n\n".join(shown)}],
            temperature=0.1, max_tokens=400 + 120 * len(asked), timeout_seconds=240, workload="extraction",
            validate=validate, schema=SCHEMA, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - a pronoun nobody can place stays one
        if not recoverable_model_error(exc):
            raise
    changed = []
    for n, (number, place) in reversed(asked.items()):
        if n in names:
            chapter = project["chapters"][number - 1]
            chapter["summary"] = f"{chapter['summary'][:place]}{names[n]}{chapter['summary'][place + 1:]}"
            if isinstance(chapter.get("settlement"), dict) and "summary" in chapter["settlement"]:
                chapter["settlement"]["summary"] = chapter["summary"]
            changed.append(number)
    return sorted(set(changed))
