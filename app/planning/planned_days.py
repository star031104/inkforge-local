"""The day the spine of the book gives an event, for whoever sees that event in another line.

The bible tells what happens with its days: 八月十二 he tells her, 八月十六 the
witness speaks.  A volume wrote 八月十六 and 八月十七, and the reading that
wanted to put it right was stopped, because the only day it had been shown was
reckoned from the number of a chapter.  A day somebody has planned is worth
more than one that was counted out, and it is known by the sentence it stands in.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.planning.validation import _chinese_bigrams
from app.story.calendar import StoryDate, days_between, days_outside, find_dates

_PART = re.compile(r"[^。；！？\n]+")
# Half of what a sentence of the spine says stands in the line as well: it tells the same event.
SAME, FEWEST_WORDS = 0.5, 5
# A day that was reckoned from the number of a chapter is right by a week or so.
ABOUT_DAYS = 8
# 七月下旬 is a day somebody has planned, 七月 is not.
A_THIRD = 10


def exact_days(text: str) -> list[tuple[StoryDate, str]]:
    return [(date, text[first:last]) for date, first, last in find_dates(text) if date.exact]


def undated(text: str) -> str:
    """A sentence without its dates."""
    for _date, first, last in reversed(find_dates(text)):
        text = f"{text[:first]}，{text[last:]}"
    return text


def _words(text: str) -> set[str]:
    return _chinese_bigrams(undated(text))


def _told(spine: Any) -> list[tuple[str, str]]:
    """``(day as written, sentence)`` for each part of the spine that names one day, or a third of a month."""
    found = []
    for part in _PART.findall(str(spine or "")):
        dates = find_dates(part)
        if len(dates) == 1 and dates[0][0].last - dates[0][0].first <= A_THIRD:
            found.append((part[dates[0][1]:dates[0][2]], part.strip()))
    return found


def _same_event(sentence: str, words: set[str]) -> float:
    own = _words(sentence)
    share = len(own & words) / len(own) if len(own) >= FEWEST_WORDS else 0.0
    return share if share >= SAME else 0.0


def planned_event(text: str, spine: Any) -> tuple[str, str]:
    """``(八月十二, the sentence of the spine that tells what text tells)``; ``("", "")`` when it does not tell it."""
    words = _words(text)
    share, day, sentence = max(((_same_event(sentence, words), day, sentence) for day, sentence in _told(spine)), key=lambda item: item[0], default=(0.0, "", ""))
    return (day, sentence) if share else ("", "")


def planned_day(text: str, spine: Any) -> str:
    """The day the spine gives what ``text`` tells."""
    return planned_event(text, spine)[0]


def day_doubts(rows: Iterable[tuple[str, str]], spine: Any) -> list[str]:
    """Lines ``(name, text)`` that give an event another day than the spine does, one sentence for each."""
    told, found = _told(spine), []
    for name, text in rows:
        for part in _PART.findall(text):
            dates = exact_days(part)
            if len(dates) != 1:
                continue
            words = _words(part)
            for day, sentence in told:
                if days_outside(dates[0][1], day) and _same_event(sentence, words):
                    found.append(f"{name}写的是{dates[0][1]}，主线里写在{day}：“{sentence[:60]}”")
    return list(dict.fromkeys(found))


def kept_day(change: dict[str, str], estimates: list[str], spine: Any = "") -> dict[str, str]:
    """The change without a day that rests on nothing but where a chapter lies.

    大约八月十六 stood beside chapter twenty-eight, and the confession after the
    flood of 八月十八, planned for 八月二十, was moved in front of the flood.
    What the spine itself has on that day is no estimate.
    """
    guessed = {(date.month, date.day) for text in estimates for date, _written in exact_days(text)}
    old, after = exact_days(change["before"]), change["after"]
    vague = [change["before"][first:last] for date, first, last in find_dates(change["before"]) if not date.exact]
    planned = planned_day(after, spine)
    for date, written in exact_days(after):
        known = any((date.month, date.day) == (day.month, day.day) for day, _text in old)
        if known or (date.month, date.day) not in guessed or (planned and days_outside(written, planned) == 0):
            continue
        near = next((text for _day, text in old if abs(days_between(text, written) or 0) <= ABOUT_DAYS), "")
        if near or not old and vague:
            after = after.replace(written, near or vague[0], 1)
        elif not old and after.startswith(written):
            after = after[len(written):].lstrip("，,、 ")
    return {**change, "after": after}
