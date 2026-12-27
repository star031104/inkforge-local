"""How far two tables lie apart on a day that is named, held against the measures of the book.

The calendar is out by one quarter in May and by eleven in August; the program
works out how much it is on any day.  A plan let the lead win her over with
七月初十和八月十一两回实测都差十刻, and on the first of the two it had been five.
Nobody counts a hundred days back to find that, and it is she who had stood
there and seen the water.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.calendar import StoryDate, find_dates, later_day, parse_story_dates
from app.story.clock import clock_times
from app.story.daily import gaps_on
from app.story.day_count import read_number

_SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?[”」』]?")
_CLAUSE = re.compile(r"[^，。；：！？!?“”\n]+")
_N = r"[一二两三四五六七八九十]{1,3}"
_CLAIM = re.compile(rf"(?<!误)(?P<way>相差|差|早|晚|迟|慢|快)(?:了|着|出|开|到|是|有|整整|足足|约莫|大约|约){{0,2}}(?P<count>{_N})刻(?!钟?[初正])")
# How well he measures, what somebody else gave out, how much a day adds: these are other distances.
_ANOTHER = re.compile(r"误差|量[错偏]|报的|[我他她你]报|比(?:昨|前|上|往|平|头|早先|先前)|每[天日夜]|逐[日夜]|一[天日夜][^，。；]{0,4}(?:早|晚|迟|推)")
_THAN = re.compile(r"比(?P<than>[^，。；：！？比]{1,10}?)(?:还|又|要|都|更|整整|足足)?$")
_REALLY = re.compile(r"实[测到际潮]|真[正潮]|量到|量出")
# 两回实测，都差十刻: the clause has nothing of its own to say, and belongs to the one before it.
_GOES_ON = re.compile(r"^(?:两回|回回|两边|都|各|也|又|还|正好|整整|刚好|恰好|足足)*$")
_LONG_AGO = re.compile(r"[零〇元一二三四五六七八九十\d]年(?:前|里|间|那)|当年|那年|去年|往年|旧年|头年")
_TODAY, _YESTERDAY = re.compile(r"今[日天早晨晚夜儿]"), re.compile(r"昨[日天早晨晚夜儿]")
# The table is rounded to a quarter, and so is what anybody measures.
SLACK = 1
MOST_DAYS = 6


def _names(what: str) -> set[str]:
    """官颁潮历 in 官颁潮历比实际晚, and how people say it: 官历."""
    whose = what.partition("比")[0]
    return {whose[place:place + 2] for place in range(len(whose) - 1)} | {whose[:1] + whose[-1:]} if len(whose) > 1 else {whose}


def _year(today: str) -> int | None:
    dates = parse_story_dates(today)
    return dates[0].year if dates else None


def _days(sentence: str, before: int, start: int, today: str) -> tuple[list[str], str]:
    """The days a claim is about, as they are written, with the clause that names them: its own, or else the last one before it that does."""
    year = _year(today)

    def named(text: str) -> list[tuple[StoryDate, str]]:
        return [(date, text[first:last].strip()) for date, first, last in find_dates(text)]

    own = sentence[before:start]
    dates = named(own)
    if not dates and not _TODAY.search(own) and not _YESTERDAY.search(own):
        earlier = [clause[0] for clause in _CLAUSE.finditer(sentence[:before]) if named(clause[0]) or _TODAY.search(clause[0]) or _YESTERDAY.search(clause[0])]
        own = earlier[-1] if earlier else ""
        dates = named(own)
    if any(not date.exact or date.year and year and date.year != year for date, _said in dates):
        return [], ""
    if dates:
        return [said for _date, said in dates], own
    if not today or not own:
        return [], ""
    return ([today] if _TODAY.search(own) else [day] if (day := later_day(today, -1)) else []), own


def gap_slips(text: Any, table: str, today: str = "", slack: int = SLACK) -> list[dict[str, str]]:
    """``{"quote", "said", "day", "right", "fact"}`` for every distance that is another one on the day it is said of."""
    slips: dict[str, dict[str, str]] = {}
    for found in _SENTENCE.finditer(str(text or "")):
        sentence = found[0].strip()
        if _LONG_AGO.search(sentence):
            continue
        clocks = [(start, end) for _time, start, end in clock_times(sentence)]
        for claim in _CLAIM.finditer(sentence):
            if any(start < claim.end() <= end for start, end in clocks):
                continue
            before = max((sentence.rfind(mark, 0, claim.start()) for mark in "，。；：！？“”"), default=-1) + 1
            clause = sentence[before:claim.end()]
            than = _THAN.search(sentence[before:claim.start()])
            if _ANOTHER.search(clause):
                continue
            days, there = _days(sentence, before, claim.start(), today)
            if _GOES_ON.match(sentence[before:claim.start()]) and not _ANOTHER.search(there):
                clause = f"{there}，{clause}"
            for day in days:
                for what, amount, said in gaps_on(table, day):
                    names = _names(what)
                    meant = any(name in than["than"] for name in names) if than else any(name in clause for name in names) or _REALLY.search(clause)
                    if than and not meant:
                        meant = any(name in sentence[before:before + than.start()] for name in names) and bool(_REALLY.search(than["than"]))
                    if said.endswith("刻") and meant and abs(read_number(claim["count"]) - amount) > slack:
                        slips.setdefault(claim[0] + day, {
                            "quote": sentence, "said": claim[0], "day": day, "right": said, "fact": f"{day}{what}{said}",
                        })
    return list(slips.values())


def gaps_note(text: Any, table: str, today: str = "") -> str:
    """The line for whoever works out what is said of them; empty when there is nothing to tell apart."""
    found = gaps_named(text, table, today)
    return f"【那几天各差多少】{found}。几天放在一句里说，各说各的" if found else ""


def gaps_named(text: Any, table: str, today: str = "") -> str:
    """``官颁潮历比实际晚：七月初十是五刻，八月十一是十刻`` for the days a text names, when they are not all alike.

    凭两回实测差十刻, he was to say to her, of two days that he did not name.
    Nothing can find that afterwards; whoever writes it has the two figures before him.
    """
    year, days = _year(today), {}
    for date, first, last in find_dates(str(text or "")):
        if date.exact and not (date.year and year and date.year != year):
            days.setdefault((date.month, date.day), str(text)[first:last].strip())
    found: dict[str, dict[str, str]] = {}
    for _place, day in sorted(days.items()):
        for what, _amount, said in gaps_on(table, day):
            found.setdefault(what, {})[day] = said
    return "；".join(
        f"{what}：" + "，".join(f"{day}是{said}" for day, said in list(amounts.items())[:MOST_DAYS])
        for what, amounts in found.items() if len(set(amounts.values())) > 1
    )
