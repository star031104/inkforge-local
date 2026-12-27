"""The day a goal ran to, once that day is over.

On the morning after the great tide the cards still said of three people that they want 稳住祭典, 赶在祭典前 and
留下等十八日午时.  The chapter that brings such a day settles it and seldom writes down what its people want next, so
whoever planned the next one had an official busy with a rite that had been washed away the day before.  What he is
after now is for the chapter to say; that the old goal is over, the calendar says.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.calendar import StoryDate, find_dates, gap_days, later_day, parse_story_dates

# 今日 counts for the day the goal was set on, 明日 for the next; 今日起 is where something begins.
_COUNTED = (
    (re.compile(r"今[日天夜晚早](?!起)|当[夜晚]|天黑前"), 0), (re.compile(r"明[日天晚早晨](?!起)|次日(?!起)|翌日|天亮前"), 1),
    (re.compile(r"后[日天](?!起)"), 2),
)
_MONTH_END = re.compile(r"月底|月末")
_BEGINS = re.compile(r"(?:起|以来|以后|之后|后)")
# 十八日午时, with its month left out; 连测十五日 is a length of time.
_BARE = re.compile(
    r"(?<![月年初零〇一二三四五六七八九十第连测])(?P<day>二十[一二三四五六七八九]?|廿[一二三四五六七八九]?|三十|十[一二三四五六七八九]?)"
    r"日?(?=[午早晚夜前那子丑寅卯辰巳未申酉戌亥])"
)
_UNITS = {word: value for value, word in enumerate("一二三四五六七八九", start=1)}
_WORDS = re.compile(r"[与和及、，,；;（）()\s]+")
_HEAD, _TAIL = re.compile(r"(?:稳住|办[稳好成]|赶[在上]?|撑到|[直等拖]到|等着?|到|开)$"), re.compile(r"(?:大典|当天|那天|那日)?(?:之|以)?前")
_LONGEST = 5
_CLAUSE = re.compile(r"[，；。]")


def _bare_day(word: str) -> int:
    if word == "三十":
        return 30
    tens, units = (2, word[2:] if word.startswith("二十") else word[1:]) if word[0] in "二廿" else (1, word[1:])
    return tens * 10 + _UNITS.get(units, 0)


def _speaks_of(goal: str, event: str) -> bool:
    """祭典前, 稳住祭典 or 等大潮 of 大潮与祭潮大典: the event by its name or the ends of it, as something to be ready for."""
    for word in _WORDS.split(event):
        for size in range(min(_LONGEST, len(word)), 1, -1):
            for name in {word[place:place + size] for place in range(len(word) - size + 1)} | ({word[0] + word[-1]} if size == 2 else set()):
                for match in re.finditer(re.escape(name), goal):
                    if _TAIL.match(goal, match.end()) or _HEAD.search(goal[:match.start()]):
                        return True
    return False


def _runs_to(goal: str, base: StoryDate, fixed: list[tuple[str, str]]) -> int | None:
    """Days from the day a goal was set to the last day it speaks of; ``None`` where it speaks of none."""
    days = [ahead for pattern, ahead in _COUNTED if pattern.search(goal)]
    if _MONTH_END.search(goal):
        days.append(30 - base.day)
    for date, _start, end in find_dates(goal):
        gap = gap_days(base, date)
        if gap is not None and not _BEGINS.match(goal, end):
            days.append(gap + date.last - date.day)
    for match in _BARE.finditer(goal):
        gap = _bare_day(match["day"]) - base.day
        days.append(gap if gap >= 0 else gap + 30)
    for date, event in fixed:
        found = parse_story_dates(date)
        if found and _speaks_of(goal, event) and (gap := gap_days(base, found[0])) is not None:
            days.append(gap)
    return max((day for day in days if day >= 0), default=None)


def outlived(project: dict[str, Any], number: int, goal: str, since: int) -> str:
    """What to say beside the goal set in chapter ``since`` about the days in it that are over when chapter ``number`` begins."""
    chapters = project.get("chapters") or []
    if not (goal and 0 < since <= len(chapters) and since < number <= len(chapters)):
        return ""
    set_on, today = (str((chapters[place - 1] or {}).get("story_date", "") or "") for place in (since, number))
    first, now = parse_story_dates(set_on), parse_story_dates(today)
    gone = gap_days(first[0], now[0]) if first and now and first[0].exact else None
    if gone is None:
        return ""
    fixed = [
        (str(item.get("date", "")), str(item.get("event", "")))
        for item in (project.get("planning") or {}).get("fixed_dates") or [] if isinstance(item, dict)
    ]
    over = [
        f"“{clause}”说的是{later_day(set_on, last)}" for clause in _CLAUSE.split(goal)
        if clause and (last := _runs_to(clause, base=first[0], fixed=fixed)) is not None and last < gone
    ]
    return f"（{'，'.join(over)}，已经过了：现在要什么，照后来的结果写）" if over else ""
