"""What an hour's work, a mile and a string of cash come to in this book.

One stick of incense burned from dusk to midnight in the first chapter and
for half a quarter of an hour in the third; the tide came half a 时辰 later
every day, and four days on two quarters in all; the official table was a
quarter off in May and more than a 时辰 in August, and nobody had said how it
got there.  Every chapter made such figures up, since no step had written
them down.  One call settles the table before the first beat sheet, and for
an older plan before its next chapter: from the author's words, from what is
planned and written, and where nobody has said anything, once and for all.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable, Iterator
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_SCALES_PROMPT
from app.story.clock import ClockShift, clock_shifts
from app.story.daily import (
    against_author,
    by_night_too,
    correct_spans,
    daily_line,
    gap_line,
    hours_on,
    made_to_grow,
    meet_author,
    on_the_day,
    steady_line,
)
from app.story.scales import SOURCE, TITLE, UNKNOWN, scales_entry

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

FEWEST, MOST, MOST_DAILY = 3, 10, 5
WHAT_LENGTH, IS_LENGTH = 30, 70
SAID, SAID_CHARS, WORLD_CHARS = 24, 2400, 3000
_NUMBER = r"[\d〇一二两三四五六七八九十百千半]+"
_NUMERAL = re.compile(_NUMBER)
_MEASURE = re.compile(
    rf"{_NUMBER}\s*(?:炷|盏茶|顿饭|更|刻|时辰|里|步|丈|尺|寸|贯|两|文|吊|斤|石|斗|亩|天|日|夜|元|块|公里|米|分钟|小时)"
)
# 每日迟三刻, 一炷香烧完, 一贯合多少文: here a sentence says what something comes to.
_RATE = re.compile(r"每|逐[日夜]|一[天日夜]|炷|[合折]")
_SENTENCE = re.compile(r"[^。！？；\n]+")
# 约三刻, 一到两里: a table that leaves it open settles nothing.  初三到八月十八 is a stretch of time, and 上下各一刻 are the stairs.
_OPEN = re.compile(
    rf"大概|{_NUMBER}\s*[\u3400-\u9fff]{{1,3}}(?:左右|上下)(?!各|都|来回|一趟|楼|台)|不等|若干|约(?={_NUMBER})|[几数][十百]?[刻里步天日夜文贯]"
    rf"|(?<![初月第\d〇一二两三四五六七八九十百千半]){_NUMBER}(?:到|至|或|～|~|—){_NUMBER}(?!月)"
)
# 每日迟三刻 among the fixed measures would leave the counting to every chapter after all.
_MOVES = re.compile(r"(?:每[天日夜]|逐[日天]|一天天|往后每)[^，。；]{0,6}(?:推|迟|晚|早|提前|[加减增多少差])")
# 每年都早两刻: here the author himself says that nothing grows.
_ALWAYS = re.compile(r"(?:每[天日年]|天天|日日|年年|向来|历来|从来|一直|一贯)[^，。；！？\n]{0,8}?(?:[早晚迟]|[相]?差)")
# An old count of the day; the clock of the book reckons with eight quarters to the 时辰.
_HUNDRED = re.compile(r"(?:一百|百|100)刻")
# 官颁潮历写着八月十八大潮未时三刻到: whose hour it is.
_WHOSE = re.compile(r"(?P<whose>[\u3400-\u9fff]{2,8}?)(?:上面?|里面?)?(?:写着|写的|写明|写了|载着|载明|标着|标的|印着|注着|定的)")
# A word for "what is written" that no one in the book would use for the table he means.
_ON_PAPER = re.compile(r"[账纸书]面上?的?|写着的(?:那一?套)?|^甲(?=比)")
_TEXT = {"type": "string"}
_DAILY_KEYS = ("kind", "what", "day", "value", "step", "times", "day2", "value2")
SCALES_SCHEMA = object_schema({
    "scales": {"type": "array", "items": object_schema({"what": _TEXT, "is": _TEXT}, ["what", "is"])},
    "daily": {"type": "array", "items": object_schema(dict.fromkeys(_DAILY_KEYS, _TEXT), ["kind", "what", "day"])},
}, ["scales"])


def _rows(result: dict[str, Any]) -> list[tuple[str, str]]:
    rows = []
    for item in result.get("scales") or []:
        what, comes_to = (correct_spans(str(item.get(key, "") or "").strip(" 。；：")) for key in ("what", "is"))
        if re.search(r"昼夜|[一整][天日]", f"{what}{comes_to}"):
            comes_to = _HUNDRED.sub("九十六刻", comes_to)
        if what and len(what) <= WHAT_LENGTH and len(comes_to) <= IS_LENGTH and _NUMERAL.search(comes_to):
            rows.append((what, comes_to))
    return rows[:MOST]


def _whose(author: str, shifts: list[ClockShift]) -> str:
    """What the author calls the table one of his two hours stands in."""
    line = next((line for line in _SENTENCE.findall(author) if any(shift.time.text in line for shift in shifts)), "")
    whose = _WHOSE.search(line)
    return whose["whose"] if whose else ""


def _daily(result: dict[str, Any], fixed: list[tuple[str, str]], author: str) -> tuple[list[str], list[str], list[str]]:
    """``(lines, what is wrong, what was set right)`` of what moves with the days; what contradicts the author is left out."""
    given, shifts = [daily_line(item, fixed) for item in result.get("daily") or [] if isinstance(item, dict)], clock_shifts(author)
    told = [line for line, _wrong in given if line][:MOST_DAILY]
    told += [line for what, comes_to in _rows(result) if (line := steady_line(what, comes_to, shifts))]
    if (whose := _whose(author, shifts)) and not _ON_PAPER.search(author):
        told = [_ON_PAPER.sub(whose, line) for line in told]
    lines, changed = meet_author(dict.fromkeys(told), shifts)
    against = against_author(lines, shifts)
    if not _ALWAYS.search(author):
        # What contradicts him is refused as it was given, not as it would have grown.
        grown, more = made_to_grow([line for line in lines if line not in against], shifts, fixed[0][0] if fixed else "")
        return grown, [*(wrong for _line, wrong in given if wrong), *against.values()], [*changed, *more]
    return [line for line in lines if line not in against], [*(wrong for _line, wrong in given if wrong), *against.values()], changed


def _measures(result: dict[str, Any], daily: list[str], author: str) -> list[tuple[str, str]]:
    """The fixed measures, without what the program counts from now on: it must not stand there a second time in words."""
    shifts = clock_shifts(author)
    return [
        (what, comes_to) for what, comes_to in _rows(result)
        if not (daily and (_MOVES.search(f"{what}{comes_to}") or steady_line(what, comes_to, shifts)))
    ]


def _gap(daily: list[str], rows: list[tuple[str, str]], fixed: list[tuple[str, str]], author: str) -> str:
    """The line that says how far the author's two hours lie apart, when the table has only one of the two."""
    if any(re.search(r"比.{1,12}[早晚迟]", f"{what}{comes_to}") for what, comes_to in rows):
        return ""  # the same distance every day stands among the fixed measures
    shifts = clock_shifts(author)
    return gap_line(daily, shifts, fixed[0][0] if fixed else "", _whose(author, shifts) or "写着的时刻")


def _texts(project: dict[str, Any]) -> Iterator[tuple[int, str]]:
    """What stands on the page already, or in the plan where nothing is written."""
    written = False
    for number, chapter in enumerate(project.get("chapters", []) or [], start=1):
        if content := str(chapter.get("content", "") or "").strip():
            written = True
            yield number, content
    if written:
        return
    for volume in project.get("planning", {}).get("volumes", []) or []:
        for row in [*(volume.get("beats") or []), *(volume.get("chapters") or [])]:
            if isinstance(row, dict):
                yield int(row.get("number", 0) or 0), "\n".join(
                    "\n".join(str(part) for part in value) if isinstance(value, list) else str(value or "") for value in row.values()
                )


def _said(project: dict[str, Any]) -> str:
    """Sentences of the text or the plan that reckon with a measure, the first ones first."""
    lines: list[str] = []
    for number, text in _texts(project):
        for sentence in _SENTENCE.findall(text):
            measures = len(_MEASURE.findall(sentence))
            line = f"- 第{number}章：{sentence.strip()[:120]}"
            if (measures > 1 or measures and _RATE.search(sentence)) and line not in lines:
                lines.append(line)
        if len(lines) >= SAID:
            break
    return "\n".join(lines[:SAID])[:SAID_CHARS]


def _world(project: dict[str, Any]) -> str:
    return "\n".join(
        f"- {item.get('title', '')}：{str(item.get('content', ''))[:240]}" for item in project.get("world_entries", []) or []
        if isinstance(item, dict) and item.get("enabled", True) is not False and item.get("content")
    )[:WORLD_CHARS]


async def settle_scales(project: dict[str, Any], completion: Completion) -> tuple[dict[str, Any] | None, list[str]]:
    """``(world entry, notes)``.  Never stops the run: a book without the table is planned as before."""
    if scales_entry(project):
        return None, []
    fixed = [
        (str(item.get("date", "")), str(item.get("event", "")))
        for item in project.get("planning", {}).get("fixed_dates", []) or [] if isinstance(item, dict)
    ]
    dates = "\n".join(f"- {day}：{event}" for day, event in fixed)
    author = str(project.get("production_spec", "") or project.get("premise", ""))
    world, said, shifts, tries = _world(project), _said(project), clock_shifts(author), 0

    def validate(result: dict[str, Any]) -> None:
        nonlocal tries
        tries += 1
        if not isinstance(result.get("scales"), list):
            raise ValueError("字段 scales 必须是数组")
        rows = _rows(result)
        if result["scales"] and len(rows) < FEWEST:
            raise ValueError(f"能用的不到 {FEWEST} 条：what 不超过 {WHAT_LENGTH} 字，is 不超过 {IS_LENGTH} 字，is 里要有数目")
        if tries > 1:
            return
        # Asked for once more; a table with one open line is still better than none.
        daily, wrong, _changed = _daily(result, fixed, author)
        if gap := _gap(daily, _measures(result, daily, author), fixed, author):
            wrong.append(
                f"作者写了两套对不上的时刻，表里只有一套：在 daily 里再写一条“数目”，说两套差多少，"
                f"头一天只差一点，一天天越差越大，照这个样子：{gap}"
            )
        if daily and shifts and shifts[0].day and not hours_on("；".join(daily), shifts[0].day):
            wrong.append(
                f"daily 里没有一条写那样东西当天几时来，每一章只好自己编：真正来的时刻写一条“时刻”，"
                f"{shifts[0].day}是几时、每天往后推几刻、一昼夜几回"
            )
        if not daily and not wrong and shifts:
            wrong.append(
                f"daily 是空的，可作者写了两套对不上的时刻：{shifts[0].time.text}，和比它{'早' if shifts[0].early else '晚'}"
                f"{shifts[0].said}的那一个。每一章都要知道当天是几时、两套差多少：那样东西的时刻每天推几刻、差的数从头一天到"
                f"{shifts[0].day or '那一天'}怎么变、隔几天来一回的，各写一条。真的一天也不变，就照原样再交一次"
            )
        if vague := [what for what, comes_to in rows if _OPEN.search(comes_to)]:
            wrong.append(f"{'、'.join(vague[:4])} 没有写死：只写一个数，不写大约、几、一到两")
        if moving := [what for what, comes_to in rows if _MOVES.search(f"{what}{comes_to}")]:
            wrong.append(f"{'、'.join(moving[:4])} 天天在变，从 scales 里拿掉，写进 daily")
        if wrong:
            raise ValueError("；".join(wrong))

    try:
        result, _warnings = await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIRECTOR_SCALES_PROMPT},
                {"role": "user", "content": "\n\n".join(part for part in (
                    author_block(project, author, 9000, 2600),
                    f"【世界书】\n{world}" if world else "",
                    f"【作者定下的日期】\n{dates}" if dates else "",
                    f"【已经写进规划或正文的说法，先写的在前】\n{said}" if said else "",
                ) if part)},
            ],
            temperature=0.1, max_tokens=2200, timeout_seconds=240, workload="planning", schema=SCALES_SCHEMA,
            validate=validate, think=PLAN,
        )
    except Exception as exc:  # noqa: BLE001 - every chapter can still be planned
        return None, [f"全书的尺度没有定下来，照原来的设定继续：{str(exc)[:120]}"]
    daily, _wrong, changed = _daily(result, fixed, author)
    daily, rows = [by_night_too(line, author) for line in daily], _measures(result, daily, author)
    if gap := _gap(daily, rows, fixed, author):
        daily.append(gap)
        changed.append(f"表里没有写两套时刻差多少，先照这个算：{gap}")
    if daily and shifts and shifts[0].day and not hours_on("；".join(daily), shifts[0].day):
        changed.append("尺度表里没有写真正的时刻每天几时来，要在世界书里补上这一条，否则每一章只能自己估")
    if not rows and not daily:
        return None, ["这本书用不上统一的尺度"]
    lines = [*(f"{what}：{comes_to}" for what, comes_to in rows), *daily]
    if "时辰" in f"{project.get('production_spec', '')}{world}" and not any(what.startswith("一个时辰") for what, _is in rows):
        lines.insert(0, "一个时辰：八刻")
    entry = {
        "id": str(uuid.uuid4()), "title": TITLE, "category": "度量换算", "keys": [], "content": f"{'；'.join(lines)}。{UNKNOWN}",
        "canon": "hard", "constant": True, "enabled": True, "order": 5, "source": SOURCE,
    }
    notes = [f"全书的尺度已经定下，写进世界书，以后每一章照它算：{'；'.join(lines[:4])}", *changed]
    if daily and fixed and (then := on_the_day("；".join(daily), fixed[-1][0])):
        notes.append(f"天天在变的数由程序按日期算，{fixed[-1][0]}是：{then}")
    return entry, notes


def with_nights(project: dict[str, Any]) -> dict[str, Any]:
    """The project with 一昼夜两回 in a table written without it; the same object when nothing is missing."""
    entry = scales_entry(project)
    if not entry or (told := by_night_too(str(entry.get("content", "") or ""), str(project.get("production_spec", "") or ""))) == entry.get("content"):
        return project
    return {**project, "world_entries": [{**item, "content": told} if item is entry else item for item in project["world_entries"]]}
