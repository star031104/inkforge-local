"""Deadlines set and counted down in planned lines, worked out by the program.

三日之内补全 on the twenty-sixth and 只剩两天 on the twenty-ninth cannot both be
true, but each line is fine on its own.  Every deadline is given its day, and
a later countdown that fits none of them is named.  A day that comes without
a word on what became of the deadline is named as well: the creditor who gave
him until the fifteenth is not simply forgotten on the fifteenth.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.story.calendar import days_between, find_dates, later_day, parse_story_dates
from app.story.day_count import read_number

_NUMBER = r"(?:\d{1,3}|[一二两三四五六七八九十]{1,3})"
_SET = re.compile(
    rf"(?P<count>{_NUMBER})(?:日|天)(?:之内|以内|内|为限|为期|之期|之限)"
    rf"|(?:限期?|宽限|再给|只给|给)(?:他|她|你|我|其|他们)?(?P<given>{_NUMBER})(?:日|天)"
)
_LEFT = re.compile(rf"(?:只|仅|就)?(?:剩下|剩|还有)(?:最后)?(?P<count>{_NUMBER})(?:日|天)(?!的|没)")
LONGEST = 60
# 期限改到八月十五, 八月十五前给一个准数: the day is where something ends.
_ENDS = re.compile(r"期限|限期|为限|到期|截止|宽限|暂缓|[延改推拖缓宽]到|还清|结清|交清|来[收取拿要]|收账|约[在定好]")
_BEFORE = re.compile(r"(?:之|以)?前(?!后|面|头|来)")
# 不交代期限的结果 leaves it open in so many words.
_LEFT_OPEN = re.compile(r"不(?:兑现|写|交代|涉及|处理)|留到|留给|暂不")
# How such a thing ends: with one of these a single word about the matter is enough.
_OUTCOME = re.compile(
    r"[还结交付算]清|清了账|收[下走了]|交[上出给齐]|写[给成出完]|[办做]成|宽限|暂缓|[误错]过|误了|没有?[能交办拿]|拿不出|交不出|还不上|"
    r"抵[了掉给债账]|答复|回绝|认了|作罢|不再"
)
_STATEMENT = re.compile(r"[^。；！？\n]+")
# The day itself or the chapter after it says what became of a deadline.
OUTCOME_CHAPTERS = 2
MAX_UNANSWERED = 5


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


def promised_days(rows: Iterable[tuple[int, str, str]]) -> list[Deadline]:
    """Every deadline of the rows, whether counted in days or named by its day."""
    rows = list(rows)
    found = deadlines_set(rows)
    for number, date, text in rows:
        for statement in _STATEMENT.findall(text):
            for _day, start, end in find_dates(statement):
                due = statement[start:end]
                if (days_between(date, due) or 0) > 0 and (_ENDS.search(statement) or _BEFORE.match(statement, end)):
                    found.append(Deadline(number, date, statement.strip(), due))
    return found


def _matter(text: str, names: Iterable[str]) -> set[str]:
    """Pairs of characters that say what a deadline is about: without its days, its people and the word itself."""
    for _day, start, end in reversed(find_dates(text)):
        text = f"{text[:start]}，{text[end:]}"
    for name in names:
        text = text.replace(name, "，")
    text = _ENDS.sub("，", _SET.sub("，", text))
    return {part[place:place + 2] for part in re.findall(r"[\u3400-\u9fff]+", text) for place in range(len(part) - 1)}


def _set_by(item: Deadline, others: list[list[str]]) -> str:
    """Who the lead owes it to: whoever is named last before the day, else first behind it."""
    place = item.text.find(item.due)
    before, behind = (item.text, "") if place < 0 else (item.text[:place], item.text[place:])
    named = [(before.rfind(name), names[0]) for names in others for name in names if name in before]
    named = named or [(-behind.find(name), names[0]) for names in others for name in names if name in behind]
    return max(named)[1] if named else item.text


def unanswered(rows: Iterable[tuple[int, str, str]], people: list[list[str]], first: int = 0) -> list[str]:
    """Deadlines whose day comes in chapter ``first`` or later while nobody says what became of them.

    ``people`` are the names of one person each, the lead first.  The last day
    the lead and somebody agreed on before it came is the one that counts.
    """
    rows = sorted(rows)
    every = [name for names in people for name in names]
    agreed: dict[str, dict[int, tuple[Deadline, set[str]]]] = {}
    for item in promised_days(rows):
        own = agreed.setdefault(_set_by(item, people[1:]), {})
        earlier, words = own.get(item.number, (item, set()))
        own[item.number] = item if days_between(earlier.due, item.due) else earlier, words | _matter(item.text, every)
    names_by_card = {names[0]: names for names in people[1:]}
    owed = [entry for who, by_chapter in agreed.items() if who in names_by_card for entry in by_chapter.values()]
    doubts: dict[tuple[str, str], str] = {}
    for who, by_chapter in agreed.items():
        for number, (item, words) in by_chapter.items():
            if who not in names_by_card and any(
                not days_between(item.due, other.due) and len(words & more) >= min(2, len(words)) for other, more in owed
            ):
                continue  # the same debt, told without the creditor
            after = [
                row for row in rows if row[0] > number and (gap := days_between(item.due, row[1])) is not None and gap >= 0
            ][:OUTCOME_CHAPTERS]
            if not after or after[0][0] < first or (item.due, who) in doubts:
                continue
            # A new day replaces the old one; naming the same day again says more about the matter.
            later = [(other, more) for place, (other, more) in by_chapter.items() if number < place <= after[0][0]]
            if any(days_between(item.due, other.due) for other, _more in later):
                continue
            words = words.union(*(more for _other, more in later))
            told = [
                statement for _number, _date, text in after for statement in _STATEMENT.findall(text)
                if not _LEFT_OPEN.search(statement) and any(name in statement for name in names_by_card.get(who, [""]))
            ]
            if any(
                len(words & _matter(statement, every)) >= (3 if who not in names_by_card else 1 if _OUTCOME.search(statement) else 2)
                for statement in told
            ):
                continue
            doubts[item.due, who] = (
                f"第{number}章写着“{item.text[:60]}”，{item.due}到期；到了那天的第{after[0][0]}章（{after[0][1]}）没有写结果："
                "要写出办成了、宽限了，还是误了、付了什么代价"
            )
    return list(doubts.values())[:MAX_UNANSWERED]
