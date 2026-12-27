"""Count the days a sentence names, so that nobody has to guess them.

A model writes 六月三十只剩三十一天 on the eighth of the sixth month, plans the
next chapter around it, and the critics excuse the number because the plan
says so.  The program knows the day of the chapter: a stated distance to a
named day is checked, corrected in plans, and reported in prose with the
right number.  What only a reader can judge, such as 三天前他送来的信, gets a
table of the real distances instead.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.story.calendar import days_between, find_dates, gap_days, later_day, parse_story_dates

_NUMBER = r"(?:\d{1,3}|[零〇一二两三四五六七八九十百廿卅]{1,5})"
_DIGITS = "零一二三四五六七八九"
_AHEAD = re.compile(
    r"^(?P<middle>[^，。；！？\n]{0,8}?)[，,]?"
    r"(?P<only>(?:就|还|只|仅|仅仅|眼看|眼下|如今|总共|一共|满打满算){0,3})"
    r"(?P<verb>剩下|剩|差|余|有|是|约|大约|约莫|不到|不足)?(?:了|着|约|大约|约莫|整整|足足|不到|不足|将近|近)?"
    rf"(?P<count>{_NUMBER})(?P<more>多|来|余)?(?P<unit>天|日)"
    r"(?!的|内|之内|以内|后|之后|以后|前|之前|以前|里|限|期|为|一|没|不|未)"
)
_TOWARDS = re.compile(r"(?:离|距|距离|距着|离着)$")
# 到八月十八只有十天了 looks ahead from today; 连测到五月廿八满十五日 counts from the day it began.
_UP_TO = re.compile(r"到$")
_LEFT = re.compile(r"还|只|仅|就")
# 今日五月初三，还有五十七天: that day is where the count starts, not what it leads to.
_NOW = re.compile(r"(?:今日|今天|今儿|今夜|今晚|这天|这日|眼下|如今|现在|已|已经|才|刚|刚刚)(?:便|就|也|都)?(?:是|到|到了|过)?[，,]?$")
_SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?[”」』]?")
SLACK = 2
YESTERDAY = re.compile(r"昨[日天夜晚儿晨早午]|昨傍晚|(?<![目眼跟面当从以之])前(?:[夜晚日]|天(?![色光边上])|儿个?)")


def han_number(value: int) -> str:
    """31 as 三十一; plain digits from a thousand on."""
    if not 0 <= value < 1000:
        return str(value)
    if value < 10:
        return _DIGITS[value]
    if value < 100:
        tens, ones = divmod(value, 10)
        return ("" if tens == 1 else _DIGITS[tens]) + "十" + (_DIGITS[ones] if ones else "")
    hundreds, rest = divmod(value, 100)
    if not rest:
        return _DIGITS[hundreds] + "百"
    return _DIGITS[hundreds] + "百" + ("零" + _DIGITS[rest] if rest < 10 else ("一" if rest < 20 else "") + han_number(rest))


def read_number(text: str) -> int:
    """三十一, 廿二 or 31; 0 when it is none of these."""
    if text.isdigit():
        return int(text)
    total = current = 0
    for char in text.replace("廿", "二十").replace("卅", "三十").replace("两", "二").replace("〇", "零"):
        if char == "百":
            total, current = total + (current or 1) * 100, 0
        elif char == "十":
            total, current = total + (current or 1) * 10, 0
        elif char in _DIGITS:
            current = _DIGITS.index(char)
        else:
            return 0
    return total + current


def _stated(sentence: str, date_end: int, lead: str) -> re.Match[str] | None:
    """The number of days said about the date that ends at ``date_end``."""
    match = _AHEAD.match(sentence[date_end:])
    if match is None or _NOW.search(lead):
        return None
    towards = bool(_TOWARDS.search(lead)) or bool(_UP_TO.search(lead) and _LEFT.search(match["only"]))
    counted = match["verb"] in {"剩下", "剩", "差", "余"} or ("还" in match["only"] and match["verb"] == "有")
    return match if towards or counted else None


def day_slips(text: Any, today: Any) -> list[dict[str, str]]:
    """Stated distances from ``today`` to a named day that are plainly wrong.

    Months count as thirty days, so a real one may be a day shorter for every
    month in between; a chapter may also run into the next day.
    """
    now = [item for item in parse_story_dates(today) if item.exact]
    if not now:
        return []
    slips = []

    def fits(stated: re.Match[str], gap: int) -> bool:
        loose = max(3, gap // 5) if stated["more"] or re.search(r"约|不到|不足|近", stated[0]) else 0
        return abs(read_number(stated["count"]) - gap) <= SLACK + gap // 30 + loose

    for found in _SENTENCE.finditer(str(text or "")):
        sentence = found[0].strip()
        dates = find_dates(sentence)
        for date, start, end in dates:
            stated = _stated(sentence, end, sentence[:start]) if date.exact else None
            gap = gap_days(now[-1], date) if stated else None
            if stated is None or gap is None or gap < 0 or (date.year is not None and now[-1].year is None):
                continue
            if gap == 0 and not re.search(r"[离距到]着?$", sentence[:start]):
                continue  # the day of the chapter itself: the number leads to some other day
            if not read_number(stated["count"]) or fits(stated, gap):
                continue
            # 六月三十收四十贯，距五月初三五十七天 counts from one named day to the other, not from today.
            between = [abs(way) for other, _start, _end in dates if other.exact and (way := gap_days(other, date))]
            if any(fits(stated, way) for way in between):
                continue
            gap = gap or next(iter(between), 0)
            slips.append({
                "quote": sentence, "said": f"{stated['count']}{stated['unit']}", "right": f"{han_number(gap)}{stated['unit']}",
                "day": sentence[start:end], "whole": sentence[start: end + stated.end("unit")],
            })
    return slips


def correct_day_counts(text: str, today: Any) -> str:
    """``text`` with every wrong distance replaced by the right one.

    Nobody writes 离五月初三还有零天: what a count to the day itself was meant to say is not for the program to guess.
    """
    for item in day_slips(text, today):
        if not item["right"].startswith(_DIGITS[0]):
            text = text.replace(item["whole"], item["whole"][: -len(item["said"])] + item["right"], 1)
    return text


def distance_label(gap: int) -> str:
    if gap == 0:
        return "就是今天"
    return f"还有 {gap} 天" if gap > 0 else f"{-gap} 天前"


def day_names(today: Any, before: Any, chapter: str, *, near: bool = False) -> str:
    """Which day 昨夜 is when ``chapter``, the last one, was not the day before; empty when it was, unless ``near`` asks for that too.

    The table said 八月十二：2 天前, and the plan still let the guard ask who
    had been talking in the room 昨夜: the last chapter is always yesterday
    unless somebody says what it is.
    """
    gap, yesterday = days_between(before, today), later_day(today, -1)
    last = f"上一章（{chapter}，{before}）"
    if gap is None or gap < 0 or not yesterday:
        return ""
    if gap < 2:
        said = f"“昨天”“昨夜”说的就是{last}那一天，不叫“前天”“前夜”。" if gap else f"和{last}是同一天，那一章的事不叫“昨天”“昨夜”。"
        return said if near else ""
    yesterday = "上个月最后一天" if yesterday.endswith("三十") else yesterday
    return f"“昨天”“昨夜”说的是{yesterday}；" + (
        f"{last}是前天，那天夜里叫“前夜”。" if gap == 2 else f"{last}已经过去 {gap} 天，那一章的事不说“昨天”“昨夜”。"
    )


def day_table(today: Any, texts: Iterable[Any], days: Iterable[tuple[str, str]] = (), limit: int = 14) -> str:
    """``六月三十：还有 22 天`` for the ``(day, what)`` pairs and every other day ``texts`` name."""
    now = [item for item in parse_story_dates(today) if item.exact]
    if not now:
        return ""
    rows: list[str] = []
    seen: list[int] = []

    def add(date: Any, written: str, what: str) -> None:
        gap = gap_days(now[-1], date) if date.exact and not (date.year is not None and now[-1].year is None) else None
        # A day of another year is history; its distance says nothing about this chapter.
        if gap is None or abs(gap) > 200 or (gap in seen and not what):
            return
        seen.append(gap)
        rows.append(f"- {written}{f'（{what}）' if what else ''}：{distance_label(gap)}")

    for written, what in days:
        for date, start, end in find_dates(str(written or ""))[:1]:
            add(date, str(written)[start:end], str(what or "").strip()[:40])
    for text in texts:
        for date, start, end in find_dates(str(text or "")):
            add(date, str(text)[start:end], "")
    return "\n".join([f"今天是{today}。", *rows[:limit]]) if rows else ""
