"""Read in-story dates such as 定波七年五月初三 and tell which comes first.

A long story loses its calendar one chapter at a time: a deadline passes
unnoticed, or a chapter falls back two weeks.  These helpers only compare the
short date fields of routes, chapters and beats; prose is never parsed here.
Months count as 30 days, so every distance is an estimate.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_DIGITS = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9,
}
_NUM = r"(?:\d{1,4}|[零〇一二三四五六七八九十百廿卅]{1,5})"
_DATE = re.compile(
    rf"(?:(?P<era>[\u3400-\u9fff]{{2}})?(?P<year>元|{_NUM})年)?\s*"
    rf"(?P<leap>闰)?(?P<month>正|腊|冬|{_NUM})月(?!\s*(?:后|前|内|来|间|里))\s*"
    rf"(?:(?P<day>初?{_NUM})(?:日|号)?|(?P<part>月初|上旬|中旬|下旬|月中|月底|末|初|中|底))?"
)
_ISO = re.compile(r"(?P<year>\d{4})[-/.](?P<month>\d{1,2})[-/.](?P<day>\d{1,2})")
_MONTHS = {"正": 1, "冬": 11, "腊": 12}
_PARTS = {"初": 3, "上": 5, "中": 15, "下": 25, "末": 29, "底": 29}


@dataclass(frozen=True)
class StoryDate:
    month: int
    day: int
    year: int | None = None
    era: str = ""
    exact: bool = True

    @property
    def in_year(self) -> int:
        return (self.month - 1) * 30 + self.day


def _number(text: str) -> int:
    text = str(text or "").removeprefix("初")
    if text.isdigit():
        return int(text)
    if text.startswith("廿"):
        return 20 + _DIGITS.get(text[1:2], 0)
    if text.startswith("卅"):
        return 30 + _DIGITS.get(text[1:2], 0)
    total = current = 0
    for char in text:
        if char == "百":
            total, current = total + (current or 1) * 100, 0
        elif char == "十":
            total, current = total + (current or 1) * 10, 0
        elif char in _DIGITS:
            # 二〇三一 is written digit by digit.
            current = current * 10 + _DIGITS[char]
        else:
            return 0
    return total + current


def parse_story_dates(text: Any) -> list[StoryDate]:
    """Every readable date in a short date field, in the order written."""
    source = re.sub(r"\s+", "", str(text or ""))
    found: list[tuple[int, StoryDate]] = []
    for match in _ISO.finditer(source):
        month, day = int(match.group("month")), int(match.group("day"))
        if 1 <= month <= 12 and 1 <= day <= 31:
            found.append((match.start(), StoryDate(month, day, int(match.group("year")))))
    for match in _DATE.finditer(source):
        month = _MONTHS.get(match.group("month")) or _number(match.group("month"))
        if not 1 <= month <= 12:
            continue
        year_text = match.group("year")
        year = 1 if year_text == "元" else _number(year_text) if year_text else None
        day = _number(match.group("day")) if match.group("day") else 0
        part = (match.group("part") or "").removeprefix("月")[:1]
        exact = 1 <= day <= 31
        if not exact:
            day = _PARTS.get(part, 15)
        found.append((match.start(), StoryDate(month, day, year, match.group("era") or "", exact)))
    return [item for _start, item in sorted(found, key=lambda row: row[0])]


def gap_days(left: StoryDate, right: StoryDate) -> int | None:
    """Estimated days from ``left`` to ``right``; ``None`` when they cannot be compared.

    Without a year on both sides a jump back of more than half a year is read
    as the turn of the year.
    """
    if left.era and right.era and left.era != right.era:
        return None
    gap = right.in_year - left.in_year
    if left.year is not None and right.year is not None:
        return gap + (right.year - left.year) * 360
    return gap + 360 if gap < -180 else gap


def days_between(earlier: Any, later: Any) -> int | None:
    """Estimated days between two date texts; negative when it runs back."""
    left, right = parse_story_dates(earlier), parse_story_dates(later)
    return gap_days(left[-1], right[0]) if left and right else None


def runs_backwards(earlier: Any, later: Any) -> bool:
    gap = days_between(earlier, later)
    return gap is not None and gap < 0


def days_label(days: int) -> str:
    if days <= 0:
        return "就在今天" if days == 0 else f"已经过去约 {-days} 天"
    return f"还有约 {days} 天"


def countdown_lines(today: Any, fixed: Any, limit: int = 4) -> list[str]:
    """``八月十八（大潮）：还有约 30 天`` for the fixed days near ``today``.

    A fixed day with a year is skipped while ``today`` has none: it may be the
    same day of another year.
    """
    now = parse_story_dates(today)
    lines = []
    for item in fixed if now and isinstance(fixed, list) else []:
        dates = parse_story_dates(item.get("date")) if isinstance(item, dict) else []
        if not dates or (dates[0].year is not None and now[-1].year is None):
            continue
        gap = gap_days(now[-1], dates[0])
        if gap is None or gap < -10:
            continue
        event = str(item.get("event", "")).strip()
        lines.append((abs(gap), f"{item['date']}{f'（{event}）' if event else ''}：{days_label(gap)}"))
    return [text for _gap, text in sorted(lines, key=lambda row: row[0])[:limit]]
