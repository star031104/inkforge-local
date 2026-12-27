"""初十, said right after 七月初三、初七, is the tenth of the seventh month.

On the twelfth of the eighth month he reminds her of the days on which she had
seen the water come early: 七月初三、初七，……初十我到旧闸口当面报数.  The critic had
the chapter of the tenth of the eighth before it, in which he went nowhere near
that gate and the figures were others.  It reported a contradiction, the second
look confirmed it, and a sentence that was right cost the chapter its points;
from then on every later plan was told that this page is wrong, and what it
ought to have said.

Which month a day without one belongs to can be read off the last date named
before it in the same paragraph, so the program reads it and tells whoever
checks the page.  Only a month that is not the chapter's own is worth a word.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.story.calendar import StoryDate, find_dates, gap_days, parse_story_dates
from app.story.evidence import split_draft_units

# 初十 is a day wherever it stands, but for 大年初一 and 初一更; a bare 十八 only in a row of days: 十六、十八.
_BARE = re.compile(
    r"(?<![月年零〇一二三四五六七八九十百千第\d])初(?P<first>[一二三四五六七八九十])(?![刻时更点次回])"
    r"|(?<=[、和与到至])(?P<listed>(?:二十|廿|十)[一二三四五六七八九]|二十|三十)(?=[、，。；日号那夜早晚清在])"
)
_UNITS = {word: value for value, word in enumerate("一二三四五六七八九十", start=1)}
_MONTHS = "正 二 三 四 五 六 七 八 九 十 十一 十二".split()
MOST = 4


@dataclass(frozen=True)
class _Said:
    """The date the talk has got to: its year where one was written, and how its month was written."""

    year: int | None
    month: int
    day: int
    prefix: str


def _day_of(match: re.Match[str]) -> int:
    if first := match["first"]:
        return _UNITS[first]
    word = match["listed"]
    tens = 30 if word.startswith("三") else 20 if word[0] in "二廿" else 10
    return tens + _UNITS.get(word.removeprefix("二十").removeprefix("三十").removeprefix("廿").removeprefix("十")[:1], 0)


def _next_named(said: _Said, day: int, word: str) -> _Said:
    """廿九 and then 初三: the month after it.  初七 and then 初十: the same one."""
    if day > said.day:
        return _Said(said.year, said.month, day, said.prefix)
    month = said.month % 12 + 1
    year = said.year + 1 if said.year is not None and month == 1 else said.year
    return _Said(year, month, day, f"{_MONTHS[month - 1]}月")


def days_named(line: Any) -> list[str]:
    """Every day a short line names, each with its month: 八月初二入夜至初三午时 names two."""
    text = str(line or "")
    dates = [(first, last, date) for date, first, last in find_dates(text) if date.exact]
    bare = [(match.start(), match.end(), match) for match in _BARE.finditer(text)]
    said: _Said | None = None
    days: list[str] = []
    for first, last, what in sorted(dates + bare, key=lambda item: item[0]):
        written = text[first:last].strip()
        if isinstance(what, StoryDate):
            said = _Said(what.year, what.month, what.day, written[:written.rfind("月") + 1])
        elif said is None:
            continue
        else:
            said = _next_named(said, _day_of(what), written)
            written = f"{said.prefix}{written}"
        days.append(written)
    return list(dict.fromkeys(days))


def days_of_another_month(text: Any, today: Any) -> list[dict[str, str]]:
    """``[{"id", "word", "after", "day"}]`` for every day without a month that is not one of the chapter's own month."""
    now = next(reversed(parse_story_dates(today)), None)
    if now is None:
        return []
    source, rows = str(text or ""), []
    units = split_draft_units(source)
    for paragraph in re.finditer(r"[^\n]+", source):
        said: _Said | None = None
        dates = [(first, last, date) for date, first, last in find_dates(paragraph[0]) if date.exact]
        bare = [(match.start(), match.end(), match) for match in _BARE.finditer(paragraph[0])]
        after = ""
        for first, last, what in sorted(dates + bare, key=lambda item: item[0]):
            written = paragraph[0][first:last].strip()
            if isinstance(what, StoryDate):
                said, after = _Said(what.year, what.month, what.day, written[:written.rfind("月") + 1]), written
                continue
            if said is None:
                continue
            here = _next_named(said, _day_of(what), written)
            gap = gap_days(StoryDate(here.month, here.day, here.year if here.year is not None else now.year), now)
            if gap is None or gap < 0:
                continue  # it has not come yet: the speaker is back in his own month
            said = here
            if (here.year or now.year, here.month) != (now.year, now.month):
                place = paragraph.start() + first
                unit = next((name for name, start, sentence in units if start <= place < start + len(sentence)), "")
                rows.append({"id": unit, "word": written, "after": after, "day": f"{here.prefix}{written}"})
    return rows


def render_other_days(text: Any, today: Any, chapters: Iterable[tuple[Any, int]] = ()) -> str:
    """The line under the numbered draft; empty for nearly every chapter."""
    rows = days_of_another_month(text, today)
    if not rows:
        return ""
    now = parse_story_dates(today)[-1]
    written = {(date.year or now.year, date.month, date.day): number for day, number in chapters for date in parse_story_dates(day)[-1:] if date.exact}
    lines = []
    for row in rows[:MOST]:
        date = parse_story_dates(row["day"])[-1]
        number = written.get((date.year or now.year, date.month, date.day))
        own = f"{'今年' if date.month == now.month else ''}{_MONTHS[now.month - 1]}月{row['word']}"
        lines.append(
            f"{row['id']} 的“{row['word']}”接着“{row['after']}”往下说，是{row['day']}{f'（第{number}章那一天）' if number else ''}，不是{own}"
        )
    return f"【程序认过的日子，不是正文】{'；'.join(lines)}。"
