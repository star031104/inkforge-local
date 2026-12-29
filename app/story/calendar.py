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
_MONTH = r"(?:正|腊|冬|十[一二]?|[一二三四五六七八九]|\d{1,2})"
# Only as much as names a day: 六月三十四十贯 is a day and a sum of money.
_DAY = r"(?:\d{1,2}|初[一二三四五六七八九十]|(?:二十|廿|十)[一二三四五六七八九]?|(?:三十|卅)一?|[一二三四五六七八九])"
_DATE = re.compile(
    rf"(?:(?P<era>[\u3400-\u9fff]{{2}})?(?P<year>元|{_NUM})年)?\s*"
    rf"(?P<leap>闰)?(?P<month>{_MONTH})月(?!\s*(?:后|前|内|来|间|里))\s*"
    rf"(?:(?P<day>初?{_DAY})(?:日|号)?|(?P<part>月初|上旬|中旬|下旬|月中|月底|末|初|中|底))?"
)
_ISO = re.compile(r"(?P<year>\d{4})[-/.](?P<month>\d{1,2})[-/.](?P<day>\d{1,2})")
_MONTHS = {"正": 1, "冬": 11, "腊": 12}
_PARTS = {"初": 3, "上": 5, "中": 15, "下": 25, "末": 29, "底": 29}
_PART_DAYS = {"初": (1, 10), "上": (1, 10), "中": (11, 20), "下": (21, 30), "末": (25, 30), "底": (25, 30)}
# 六月三十一早 is the morning of the thirtieth: no month of that calendar has a thirty-first,
# and 初 never stands before eleven.
_ONE_MORNING = re.compile(r"(?:三十|初十)一(?=[早大清夜整直到过])")
_DAY_WORDS = (
    "初一 初二 初三 初四 初五 初六 初七 初八 初九 初十 十一 十二 十三 十四 十五 十六 十七 十八 十九 二十 "
    "廿一 廿二 廿三 廿四 廿五 廿六 廿七 廿八 廿九 三十"
).split()


@dataclass(frozen=True)
class StoryDate:
    """One day, or the days ``first`` to ``last`` of a month when only 八月初 is written."""

    month: int
    day: int
    year: int | None = None
    era: str = ""
    exact: bool = True
    first: int = 0
    last: int = 0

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


def find_dates(text: Any) -> list[tuple[StoryDate, int, int]]:
    """Every readable date of a text with its place in it, in the order written."""
    source = str(text or "")
    found: list[tuple[StoryDate, int, int]] = []
    for match in _ISO.finditer(source):
        month, day = int(match.group("month")), int(match.group("day"))
        if 1 <= month <= 12 and 1 <= day <= 31:
            found.append((StoryDate(month, day, int(match.group("year")), first=day, last=day), *match.span()))
    for match in _DATE.finditer(source):
        month = _MONTHS.get(match.group("month")) or _number(match.group("month"))
        if not 1 <= month <= 12:
            continue
        year_text = match.group("year")
        year = 1 if year_text == "元" else _number(year_text) if year_text else None
        written, end = match.group("day") or "", match.end()
        if written and _ONE_MORNING.match(source, match.start("day")):
            written, end = written[:2], match.start("day") + 2
        day = _number(written)
        part = (match.group("part") or "").removeprefix("月")[:1]
        exact = 1 <= day <= 31
        # 八九月 is a time of year; in 廖三六月三十来 the first numeral belongs to a man's name.
        if not exact and not year_text and source[max(0, match.start("month") - 1):match.start("month")] in _DIGITS:
            continue
        if not exact:
            day = _PARTS.get(part, 15)
        first, last = (day, day) if exact else _PART_DAYS.get(part, (1, 30))
        found.append((StoryDate(month, day, year, match.group("era") or "", exact, first, last), match.start(), end))
    return sorted(found, key=lambda row: row[1])


def parse_story_dates(text: Any) -> list[StoryDate]:
    """Every readable date in a short date field, in the order written."""
    return [date for date, _start, _end in find_dates(re.sub(r"\s+", "", str(text or "")))]


def span_text(text: Any) -> str:
    """永宁六年腊月二十至永宁七年正月十五（紧接前卷腊月十九，共二十六天） without what is said of it in brackets."""
    return re.sub(r"[（(][^）)]*[）)]", "", str(text or ""))


def span_dates(text: Any) -> tuple[StoryDate, StoryDate] | None:
    """The first and the last day of a stretch of time; ``None`` when it does not name two."""
    dates = parse_story_dates(span_text(text))
    return (dates[0], dates[-1]) if len(dates) > 1 else None


def leading_date(text: Any) -> str:
    """The date a line opens with: ``八月初`` of 八月初，崔守拙开口; ``""`` when it opens otherwise."""
    source = str(text or "").strip()
    match = _DATE.match(source) or _ISO.match(source)
    return match.group().strip() if match and parse_story_dates(match.group()) else ""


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


def days_outside(date: Any, period: Any) -> int | None:
    """Days by which ``date`` misses the first date of ``period``: 0 inside, negative when too early.

    七月二十 misses 八月初 by -10 days and lies inside 七月中旬.
    """
    left, right = parse_story_dates(date), parse_story_dates(period)
    if not left or not right:
        return None
    middle = gap_days(right[0], left[-1])
    if middle is None:
        return None
    first, last = right[0].first - right[0].day, right[0].last - right[0].day
    return middle - first if middle < first else middle - last if middle > last else 0


def exact_day(text: Any, day: int) -> str:
    """``五月中旬`` with a day of the month put in: ``五月十五``."""
    source = str(text or "").strip()
    match = next((item for item in _DATE.finditer(source) if not item.group("day")), None)
    if match is None or not 1 <= day <= 30:
        return source
    month = source[match.start("month"): match.end("month")]
    word = f"{day}日" if month.isdigit() else _DAY_WORDS[day - 1]
    return source[: match.end("month")] + "月" + word + source[match.end():]


# 初 is for the first ten days; 初十二更 is the second watch of the tenth and stays.
_FIRST_TEN = re.compile(r"(?<=月)初(?=十[一二三四五六七八九](?:[日以，。、；：（）\s]|[子丑寅卯辰巳午未申酉戌亥][时初正]|$))")


# 八月18 in a story that counts its months in characters.
_FIGURE_DAY = re.compile(r"(?<=[正冬腊一二三四五六七八九十]月)([1-9]|[12]\d|30)(?=[日号以，。、；：（）\s]|[子丑寅卯辰巳午未申酉戌亥][时初正]|$)")


def names_day(text: Any, day: StoryDate) -> bool:
    """Whether ``text`` speaks of that day, by its date or only by its place in the month: 十三日验牌 for 八月十三."""
    if any(date.exact and (date.month, date.day) == (day.month, day.day) for date, _start, _end in find_dates(text)):
        return True
    word = _DAY_WORDS[day.day - 1] if 1 <= day.day <= len(_DAY_WORDS) else ""
    after = "" if word.startswith("初") else "(?=[日号那这早晚夜])"
    return bool(word) and any(
        re.search(f"(?<![月一二三四五六七八九十廿]){way}{after}", str(text or "")) for way in {word, word.replace("廿", "二十")}
    )


def proper_days(text: str) -> str:
    """五月初十二 and 五月12 as everybody writes it: 五月十二."""
    return _FIGURE_DAY.sub(lambda match: _DAY_WORDS[int(match.group()) - 1], _FIRST_TEN.sub("", text))


def later_day(text: Any, days: int) -> str:
    """The date ``days`` after ``text``, written the same way; ``""`` when it cannot be read."""
    dates = parse_story_dates(text)
    if not dates or not dates[-1].exact:
        return ""
    source, base = str(text).strip(), dates[-1]
    total = base.in_year - 1 + days
    if not 0 <= total < 360:
        return ""
    month, day = total // 30 + 1, total % 30 + 1
    if _ISO.search(source):
        return f"{base.year}-{month:02d}-{day:02d}"
    if re.search(r"\d\s*月", source):
        return f"{month}月{day}日"
    names = "正 二 三 四 五 六 七 八 九 十 十一 十二".split()
    if re.search(r"[冬腊]月", source):
        names[10:] = ["冬", "腊"]
    return f"{names[month - 1]}月{_DAY_WORDS[day - 1]}"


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
