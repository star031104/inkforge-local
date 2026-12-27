"""One short line for each chapter of a finished arc, held against the summary it was written from.

The lines stand in for the summaries once those no longer fit, until the book
is finished, and nobody compared them: 韩敬斋 came in later and took the copy
away, the digest had it taken by the inspector who had come to keep the page
safe.  Asked whether anything is wrong, the model quoted the line itself as
its proof.  So the program puts the question, for every person a line names,
and takes only words that stand in the summary for an answer.

Told in one paragraph, five chapters were copied until the third one filled
the room.  A line for each chapter has its own limit, and none is missing.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.llm.together import all_answers
from app.planning.validation import _chinese_bigrams
from app.story.cast import named_in, names_of
from app.story.evidence import verify_quote
from app.story.story_digest import chapter_lines, store_digest
from app.story.summary_names import name_people, pronouns

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

LINE_CHARS, ARC_CHARS = 90, 160
# What a line may run over its limit before it is sent back, and before it is cut.
LENIENT = 1.25
# So many lines are checked in one call: the reasoning over ten of them did not end in time.
CHECKED_TOGETHER, THINK_TOKENS = 5, 20000
QUOTE_MATCH, MIN_QUOTE = 0.85, 6
# A corrected line is still that line.
SAME_LINE = 0.4
# Whole chapters are read to find out whom a summary means by 他, so few of them at a time.
READ_TOGETHER = 3
MENTIONED = "只提到"

_TEXT = {"type": "string"}
LINES_SCHEMA = object_schema({"lines": {"type": "array", "items": object_schema({"code": _TEXT, "text": _TEXT})}})
LINES_SYSTEM = """下面是一部长篇小说里已经写完的几段摘要，每段前面标着编号。后面的章节放不下全文，请把每一段各缩成一行，每行不超过 {limit} 个字，写满了就删次要的。
先写这一段里局面怎样变了：谁做成了什么，或者没做成什么，付出什么。再留下后面还用得着的：说定的事和期限，东西现在在谁手里，谁对谁改了态度，还没有回答的问题，不能写错的数目。来回的话、动作和场面不写。
只写这一段摘要里有的事，日子照抄。谁做的就写谁：摘要里先说甲、再说乙，动作跟在谁后面就是谁做的；缩短以后，每个动作前面都要看得出是谁。
每个编号都要有一行，不许漏。只输出 JSON：{{"lines":[{{"code":"3","text":"……"}}]}}"""

CHECK_SCHEMA = object_schema({
    "people": {"type": "array", "items": object_schema({"code": _TEXT, "did": _TEXT, "quote": _TEXT, "by": _TEXT})},
    "wrong": {"type": "array", "items": object_schema({"code": _TEXT, "quote": _TEXT, "now": _TEXT})},
})
CHECK_SYSTEM = """下面每一段先是【原文】，再是别人把它缩成的一行【缩写】。这一行要代替原文，一直用到全书写完，记错一处，后面每一章都跟着错。
一段一段核对。每一行下面列着这一行里写到的人，people 里每个人填一条：
- code：照抄，比如 3.某某；
- did：缩写里说他做了什么，不超过 15 字；只是提到他、没有说他做什么，写“只提到”；
- quote：【原文】里讲这件事的话，逐字照抄 8 到 60 字。要从【原文】里抄，不要抄【缩写】；
- by：照原文，这件事是谁做的，只写名字。原文里先说甲、再说乙，动作跟在谁后面就是谁做的。
by 写的不是 code 里那个人，这一行就写错了。东西到了谁手里、数目、日子和原文对不上，也是写错了。
写错的行写进 wrong，没有就返回空数组：code 是编号；quote 从【原文】里逐字照抄；now 是改好的这一整行，错了哪样改哪样，别的字不动，长短和原来差不多。只是说法不同、写得简略，不算写错。
只输出 JSON：{"people":[{"code":"3.某某","did":"","quote":"","by":""}],"wrong":[{"code":"3","quote":"","now":""}]}"""


@dataclass
class Report:
    """Which lines were put right, and which had to be cut from the summary because nobody could vouch for them."""

    corrected: list[str] = field(default_factory=list)
    cut: list[str] = field(default_factory=list)
    unchecked: list[str] = field(default_factory=list)


def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _items(answer: Any, key: str) -> list[dict[str, Any]]:
    value = answer.get(key) if isinstance(answer, dict) else None
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def cut_to(text: str, limit: float) -> str:
    """The beginning of ``text`` up to the last place within ``limit`` where a clause ends."""
    if len(text) <= limit:
        return text
    ends = [match.end() for match in re.finditer(r"[，；。！？][”’」』]?", text) if match.end() <= limit]
    kept = text[:ends[-1]] if ends else text[:int(limit)]
    return re.sub(r"[，；]?$", "。", kept, count=1) if kept[-1] not in "。！？”’」』" else kept


async def _written(project: dict[str, Any], sources: dict[str, str], limit: int, completion: Completion) -> dict[str, str]:
    """A line for every source; one that stays too long is cut, one that is missing is cut from its source."""
    found: dict[str, str] = {}

    def validate(answer: dict[str, Any]) -> None:
        lines = {str(item.get("code", "")).strip(): _text(item.get("text")) for item in _items(answer, "lines")}
        found.update({code: line for code, line in lines.items() if line and code in sources})
        missing = [code for code in sources if not lines.get(code)]
        if missing:
            raise ValueError(f"lines 里漏了编号 {'、'.join(missing)}")
        if long := [f"{code} 写了 {len(line)} 字" for code, line in lines.items() if code in sources and len(line) > LENIENT * limit]:
            raise ValueError(f"每行不超过 {limit} 个字：{'，'.join(long)}。删掉次要的，留下结果和后面用得着的")

    try:
        await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": LINES_SYSTEM.format(limit=limit)},
                {"role": "user", "content": "\n".join(f"{code}. {source}" for code, source in sources.items())},
            ],
            temperature=0.2, max_tokens=400 + 2 * limit * len(sources), timeout_seconds=150,
            workload="extraction", schema=LINES_SCHEMA, validate=validate,
        )
    except Exception as exc:  # noqa: BLE001 - what is there is used, and cut where it is too long
        if not recoverable_model_error(exc) or len(found) * 2 < len(sources):
            raise
    return {code: cut_to(found.get(code) or source, LENIENT * limit) for code, source in sources.items()}


def _named(project: dict[str, Any], text: str) -> dict[str, str]:
    """The people a text names: the name on the card, and the one that stands there."""
    found = {}
    for person in project.get("characters", []) or []:
        names = names_of(person)
        if names and named_in(person, text):
            found[names[0]] = next((name for name in names if name in text), names[0])
    return found


def _somebody_else(project: dict[str, Any], source: str, name: str, by: str) -> bool:
    """Whether ``by`` is another person of the cast, or somebody without a card the source speaks of."""
    people = _named(project, by)
    return name not in people and (bool(people) or len(by) > 1 and by != MENTIONED and by in source)


def _in_source(source: str, quote: Any) -> bool:
    return len(_text(quote)) >= MIN_QUOTE and bool(verify_quote(source, quote, QUOTE_MATCH)["verified"])


def _corrected(source: str, line: str, item: dict[str, Any], limit: int) -> str:
    """The line as it is to read; ``""`` when nothing in the source shows it or it is another line altogether."""
    now, words = _text(item.get("now")), _chinese_bigrams(line)
    if not now or not _in_source(source, item.get("quote")) or len(now) > max(LENIENT * limit, 1.3 * len(line)):
        return ""
    return now if len(words & _chinese_bigrams(now)) >= SAME_LINE * len(words) else ""


def _faults(
    project: dict[str, Any], sources: dict[str, str], lines: dict[str, str], asked: dict[str, tuple[str, str]],
    answer: dict[str, Any], limit: int,
) -> dict[str, str]:
    """What is still open about a line, by its code: an answer without words of the source, or a wrong name left in."""
    open_: dict[str, str] = {}
    mended = {
        code for item in _items(answer, "wrong")
        if (code := str(item.get("code", "")).strip().split(".")[0]) in lines and _corrected(sources[code], lines[code], item, limit)
    }
    told = {str(item.get("code", "")).strip(): item for item in _items(answer, "people")}
    for key, (code, name) in asked.items():
        item = told.get(key)
        if item is None:
            open_.setdefault(code, f"people 里漏了 {key}")
        elif _text(item.get("did")) in ("", MENTIONED) or code in mended:
            continue
        elif not _in_source(sources[code], item.get("quote")):
            open_.setdefault(code, f"{key} 的 quote 在编号 {code} 的【原文】里找不到，要逐字从【原文】里抄")
        elif _somebody_else(project, sources[code], name, _text(item.get("by"))):
            open_.setdefault(code, f"{key}：缩写说是{name}做的，by 却写着{_text(item['by'])}，wrong 里没有改这一行")
    for item in _items(answer, "wrong"):
        code = str(item.get("code", "")).strip().split(".")[0]
        if code in lines and code not in mended:
            open_.setdefault(code, f"wrong 里编号 {code} 的 quote 要逐字从【原文】里抄，now 要写改好的整行，不超过 {limit} 个字")
    return open_


async def _check(
    project: dict[str, Any], sources: dict[str, str], lines: dict[str, str], limit: int, completion: Completion, report: Report,
) -> dict[str, str]:
    """These lines with whatever they say of the wrong person, thing or day put right."""
    asked: dict[str, tuple[str, str]] = {}
    shown = []
    for code, line in lines.items():
        keys = {f"{code}.{called}": (code, name) for name, called in _named(project, line).items()}
        asked |= keys
        shown.append(f"{code}.【原文】{sources[code]}\n{code}.【缩写】{line}" + (f"\n   （{'；'.join(keys)}）" if keys else ""))
    answers: list[dict[str, Any]] = []

    def validate(answer: dict[str, Any]) -> None:
        answers.append(answer)
        if open_ := _faults(project, sources, lines, asked, answer, limit):
            raise ValueError("；".join(open_.values()))

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": CHECK_SYSTEM}, {"role": "user", "content": "\n\n".join(shown)}],
            temperature=0.1, max_tokens=3200, token_ceiling=4800, timeout_seconds=240, workload="extraction",
            validate=validate, schema=CHECK_SCHEMA, think=CHECK, think_tokens=THINK_TOKENS,
        )
    except Exception as exc:  # noqa: BLE001 - without a second reading the first one stands
        if not recoverable_model_error(exc):
            raise
    if not answers:
        report.unchecked += list(lines)
        return lines
    result = dict(lines)
    for code in _faults(project, sources, lines, asked, answers[-1], limit):
        result[code] = cut_to(sources[code], LENIENT * limit)
        report.cut.append(code)
    for item in _items(answers[-1], "wrong"):
        code = str(item.get("code", "")).strip().split(".")[0]
        if code in lines and code not in report.cut and (now := _corrected(sources[code], lines[code], item, limit)) and now != lines[code]:
            result[code] = now
            report.corrected.append(code)
    return result


async def short_lines(
    project: dict[str, Any], sources: dict[str, str], limit: int, completion: Completion,
) -> tuple[dict[str, str], Report]:
    """A line of at most about ``limit`` characters for each source, and what the check made of them."""
    lines, report = await _written(project, sources, limit, completion), Report()
    codes = list(lines)
    groups = [codes[first:first + CHECKED_TOGETHER] for first in range(0, len(codes), CHECKED_TOGETHER)]
    checked = await all_answers(project.get("settings", {}), [
        lambda group=group: _check(
            project, {code: sources[code] for code in group}, {code: lines[code] for code in group}, limit, completion, report,
        ) for group in groups
    ])
    return {code: line for part in checked for code, line in part.items()}, report


async def _with_names(project: dict[str, Any], numbers: range, completion: Completion) -> list[int]:
    """Names for whoever these summaries only call 他, before what is around them is left out."""
    unnamed = [number for number in numbers if pronouns(str(project["chapters"][number - 1].get("summary") or ""))]
    changed = await all_answers(project.get("settings", {}), [
        lambda group=unnamed[first:first + READ_TOGETHER]: name_people(project, group, completion)
        for first in range(0, len(unnamed), READ_TOGETHER)
    ])
    return sorted(number for group in changed for number in group)


async def digest_arc(project: dict[str, Any], start: int, end: int, whole: bool, completion: Completion) -> str:
    """Store the lines of these chapters, or one line for all of them, in ``project``; returns what to tell the author."""
    lines = chapter_lines(project, start, end) if whole else []
    if whole:
        code = f"{start}-{end}"
        source = "\n".join(f"第{number}章：{line}" for number, line in enumerate(lines, start=start))
        told, report = await short_lines(project, {code: source}, ARC_CHARS, completion)
        store_digest(project, start, end, lines, told[code])
        message = f"第 {start}-{end} 章合成了一行，最早的故事在全书回顾里只留要点"
    else:
        named = await _with_names(project, range(start, end + 1), completion)
        sources = {str(number): _text(project["chapters"][number - 1].get("summary")) for number in range(start, end + 1)}
        told, report = await short_lines(project, sources, LINE_CHARS, completion)
        store_digest(project, start, end, list(told.values()))
        message = f"第 {start}-{end} 章的摘要各缩成了一行，全书回顾放不下全文时，从最早的章用起"
        message += f"；第 {'、'.join(map(str, named))} 章的摘要先把“他”换成了名字" if named else ""
    for text, codes in (
        ("和原文核对，改正了第 {} 章", report.corrected),
        ("第 {} 章核对不上，改用原文的开头", report.cut),
        ("第 {} 章没有核对成", report.unchecked),
    ):
        message += f"；{text.format('、'.join(codes))}" if codes else ""
    return message
