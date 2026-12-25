"""Deadlines set and counted down in planned lines, worked out by the program.

三日之内补全 on the twenty-sixth and 只剩两天 on the twenty-ninth cannot both be
true, but each line is fine on its own.  Every deadline is given its day, and
a later countdown that fits none of them is named.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.story.calendar import days_between, later_day, parse_story_dates
from app.story.day_count import read_number

_NUMBER = r"(?:\d{1,3}|[一二两三四五六七八九十]{1,3})"
_SET = re.compile(
    rf"(?P<count>{_NUMBER})(?:日|天)(?:之内|以内|内|为限|为期|之期|之限)"
    rf"|(?:限期?|宽限|再给|只给|给)(?:他|她|你|我|其|他们)?(?P<given>{_NUMBER})(?:日|天)"
)
_LEFT = re.compile(rf"(?:只|仅|就)?(?:剩下|剩|还有)(?:最后)?(?P<count>{_NUMBER})(?:日|天)(?!的|没)")
LONGEST = 60


@dataclass(frozen=True)
class Deadline:
    number: int
    date: str
    text: str
    due: str


def _around(text: str, start: int, end: int) -> str:
    """The clause a match stands in."""
    left = max(text.rfind(mark, 0, start) for mark in "，。；！？\n") + 1
    right = min((place for mark in "，。；！？\n" if (place := text.find(mark, end)) >= 0), default=len(text))
    return text[left:right].strip()


def deadlines_set(rows: Iterable[tuple[int, str, str]]) -> list[Deadline]:
    """Every ``三日之内`` in ``(chapter, date, text)`` rows with the day it runs out."""
    found = []
    for number, date, text in rows:
        for match in _SET.finditer(text):
            due = later_day(date, read_number(match["count"] or match["given"]))
            if due and all((item.number, item.due) != (number, due) for item in found):
                found.append(Deadline(number, date, _around(text, *match.span()), due))
    return found


def countdown_doubts(rows: list[tuple[int, str, str]], fixed: Iterable[tuple[str, str]] = ()) -> list[str]:
    """``只剩两天`` that agrees with no deadline set before it and with no fixed day."""
    known = deadlines_set(rows)
    doubts = []
    for number, date, text in rows:
        if not parse_story_dates(date):
            continue
        for match in _LEFT.finditer(text):
            left = read_number(match["count"])
            clause = _around(text, *match.span())
            # A day named in the same clause is checked against the calendar elsewhere.
            if not left or left > LONGEST or parse_story_dates(clause):
                continue
            ends = [
                (days_between(date, item.due), f"第{item.number}章（{item.date}）“{item.text}”，{item.due}到期")
                for item in known if item.number <= number and item.text != clause
            ]
            ends += [(days_between(date, day), f"{day}（{event}）") for day, event in fixed]
            near = sorted((abs(gap - left), what) for gap, what in ends if gap is not None and abs(gap) <= LONGEST)
            if near and near[0][0] <= 1:
                continue
            doubts.append(
                f"第{number}章（{date}）写“{clause}”，和前面定下的期限都对不上："
                + ("；".join(what for _off, what in near[:2]) or "前面没有定过期限")
            )
    return doubts
