"""Numbers that are another one every day: an hour that moves on, a gap that grows, a thing that comes round.

A table of measures that only says 每天迟三刻 leaves the sum to every chapter,
and a model that counts a hundred days back loses its way: of three tables
one let the spring tide fall two days beside the day the book is about, and
none said at what hour the water came on the first evening.  So the table
gives a beginning and a step, and the program works out what the number is
today, for planner, writer and critics alike.  Each of these lines keeps one
fixed form inside the world entry; a figure the author changes there is the
figure everybody reckons with.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from typing import Any

from app.story.calendar import days_between, find_dates, later_day, parse_story_dates
from app.story.clock import _HOURS, ClockShift, clock_times, in_hours
from app.story.day_count import han_number, read_number

QUARTER, DAY = 15, 1440
# Days between two rows of the table for whoever plans the book, and the most rows it has.
ROW_DAYS, MOST_ROWS = 10, 14
# A date further back than this is something that happened long before the book.
MOST_BEFORE = 200
_N = r"[\d零〇一二两三四五六七八九十百廿卅]+"
_HOUR = re.compile(
    rf"(?P<what>[^：；。]{{1,30}})：(?P<day>[^在；。]{{3,20}})在(?P<value>[{_HOURS}][^，；。]{{1,6}})，"
    rf"每天往(?P<way>[前后])推(?P<step>{_N})刻(?:，一昼夜(?P<times>{_N})回)?"
)
_AMOUNT = re.compile(
    rf"(?P<what>[^：；。]{{1,30}})：(?P<day>[^是；。]{{3,20}})是(?P<value>{_N})(?P<unit>[^，；。\d]{{1,3}})，"
    rf"一天天变到(?P<day2>[^的；。]{{3,20}})的(?P<value2>{_N})(?P=unit)"
)
_ROUND = re.compile(rf"(?P<what>[^：；。]{{1,30}})：每(?P<step>{_N})天一回，(?P<day>[^是；。]{{3,20}})是其中一回")
# Two tables that lie the same distance apart from the first day to the last.
_STEADY = re.compile(rf"(?P<what>[^：；。]{{1,30}})：天天都是(?P<value>{_N})(?P<unit>刻)")
_FIGURE = re.compile(rf"^(?P<value>{_N})个?(?P<unit>[^\d，；。]{{1,3}})$")
# 0.5刻, 半刻: next to nothing on the first day, and the clock of the book has nothing smaller than one.
_NEXT_TO_NOTHING = re.compile(r"^(?:0?[.．]\d+|零点[一二三四五六七八九]|半)个?")
_BROKEN = re.compile(r"(?<=\d)[.．]\d+|(?<=.)半(?=.{0,2}$)")
# 官历比实际晚: whoever knows the real hour knows what the other table says.
_AGAINST = re.compile(r"(?P<whose>[^比：；。]{1,12})比[^早晚]{1,12}(?P<way>[早晚])$")
# 官历上的潮时 is the table itself, not what really comes.
_WRITTEN = re.compile(r"历|榜|告示|[时刻班]表|官[颁定]|[写印]着?的|[账纸书]面")
# 官历所载第一次涨潮时刻 without the words that say in whose table it stands.
_PAPER = re.compile(
    r"[（(][^（）()]*[)）]|^.*?(?:历[书本]?|榜文?|告示|[时刻班]表)(?:[上里中内]面?)?(?:所?[写印载标记列注定])?的?|官[颁定]的?|所?[写印载标记列注]的"
)
# 官颁潮历所载比实际晚: 官颁潮历所载写的是 is what every chapter would read.
_SAYS_SO = re.compile(r"(?<=[\u3400-\u9fff]{2})[上里中内]?所?[载写记印][着明]?的?(?=比)")
_WHICH_TURN = re.compile(r"第[一二两]次|头一?[次回]")
# 实际比官历早: the two clocks the other way round.
_TWO = re.compile(r"^(?P<left>[^比]{1,12})比(?P<right>[^早晚比]{1,12})(?P<way>[早晚])[来到]?$")
# These characters say nothing about what a line is about.
_NO_MATTER = frozenset("时刻日天夜早晚的一了到")
# 把误差从四刻缩到七刻 took how far the calendar is out for how badly he measures, and the reading made it grow.
APART = "上面两套时刻差多少，说的是写着的和真的差多少，不是谁量错了多少。人量得准不准（误差）另外写，越量越小。"
# 白天敲鼓：涨潮三通 and 夜里挂灯：涨潮挂红灯 are two tides.
_BY_DAY = re.compile(r"白[天日昼]|日[里间]")
# What a sentence says from 白天 on, up to 夜里, and the other way round.
_STRETCH = re.compile(r"(?:白[天日昼]|日[里间]|夜[里间晚]|入夜|晚[上间]|半夜)(?:(?!白[天日昼]|日[里间]|夜[里间晚]|入夜|晚[上间]|半夜)[^。；！？\n])*")
_SAYS_WHEN = re.compile(r"(?:到来|来到|来|到|涨到|开始)?的?(?:时[刻辰候间]|钟点)$")
# 一个时辰，即八刻; 一个时辰零三刻; 半个时辰; 十一刻.
_LONG = re.compile(rf"(?P<half>半)个?时辰|(?P<hours>{_N})个?(?P<more>半)?时辰(?:[零又加]?(?P<rest>{_N})刻)?|(?P<quarters>{_N})刻")
_SPAN = re.compile(rf"^[^，。；\d零〇一二两三四五六七八九十百]{{0,4}}[，,]?[共整合计总一是有]{{0,3}}?(?P<days>{_N})[天日](?![后前初])")


def by_night_too(text: str, author: str) -> str:
    """The table with 一昼夜两回 for what the author has come by day and by night.

    A table that let the tide in once a day left every night at the lamp of
    the tower without an hour, and each of those chapters made one up.
    """
    stretches = _STRETCH.findall(author)

    def twice(match: re.Match[str]) -> str:
        what = _SAYS_WHEN.sub("", match["what"].strip()) or match["what"]
        by_day = {bool(_BY_DAY.match(stretch)) for stretch in stretches if what in stretch}
        return f"{match[0]}，一昼夜两回" if len(by_day) == 2 and not match["times"] else match[0]

    return _HOUR.sub(twice, text)


def clock_label(minutes: int) -> str:
    """The quarter that begins ``minutes`` after midnight: 975 is 申时五刻."""
    minutes = (minutes + 60) % DAY
    hour, quarter = _HOURS[minutes // 120], minutes % 120 // QUARTER
    return f"{hour}时{'初刻' if not quarter else '正刻' if quarter == 4 else f'{_count(quarter)}刻'}"


def _count(value: int) -> str:
    return "两" if value == 2 else han_number(value)


def _first(day: str) -> Any:
    dates = parse_story_dates(day)
    return dates[0] if dates and dates[0].exact else None


def _start(value: str) -> int | None:
    times = clock_times(value)
    return times[0][0].start if len(times) == 1 and times[0][0].exact else None


def _field(item: dict[str, Any], key: str) -> str:
    return re.sub(r"\s+", "", str(item.get(key, "") if item.get(key) is not None else "")).strip("。；，：")


def _whole(item: dict[str, Any], key: str, unit: str) -> int:
    """三刻, 3 or 三刻半: the whole number of it, since the clock of the book has nothing smaller."""
    match = re.search(rf"(?P<value>{_N})(?:\.\d+)?个?半?(?:{unit}|$)", _field(item, key))
    return read_number(match["value"]) if match else 0


def _figure(value: str) -> re.Match[str] | None:
    """九刻, 9刻, 八刻半 as a whole number with its unit; 0.5刻 is the least there is, one."""
    return _FIGURE.match(_BROKEN.sub("", _NEXT_TO_NOTHING.sub("一", value)))


def _in_quarters(long: re.Match[str]) -> int:
    whole, rest = (read_number(long[key]) if long[key] else 0 for key in ("hours", "rest"))
    return read_number(long["quarters"]) if long["quarters"] else 4 if long["half"] else whole * 8 + (4 if long["more"] else rest)


def _as_quarters(value: str) -> int:
    """一个时辰零三刻, 半个时辰 or 半刻 as a number of quarters; 0 for what is no length of time."""
    if value.endswith("刻") and _NEXT_TO_NOTHING.match(value):
        return 1
    long = _LONG.fullmatch(value)
    return _in_quarters(long) if long else 0


_ITS_DAY = re.compile(r"^(?:[\u4e00-\u9fff]{2,4}年)?[正一二三四五六七八九十冬腊]{1,2}月[初廿卅]?[一二三四五六七八九十]{1,3}[日号]?(?:那天|当天|当日|的)*")


def daily_line(item: dict[str, Any], fixed: Iterable[tuple[str, str]] = ()) -> tuple[str, str]:
    """``(line, what is wrong)`` for one row a model has given; ``fixed`` are the author's own days."""
    kind, what, day = (_field(item, key) for key in ("kind", "what", "day"))
    # 五月初三　八月十八大潮到来时刻：寅时六刻: what comes every day has no day in its name.
    what = _SAYS_SO.sub("", without_day if len(without_day := _ITS_DAY.sub("", what)) >= 2 else what)
    if not 0 < len(what) <= 30 or _first(day) is None:
        return "", f"daily 里“{what or kind}”要写明是什么，day 写到几月几日"
    if kind == "周期":
        every = _whole(item, "step", "天")
        if not 2 <= every <= 60:
            return "", f"daily 里“{what}”的 step 写隔几天来一回，2 到 60"
        words = {what[place:place + 2] for place in range(len(what) - 1)}
        # The day the author has named for it is one of its days, whatever the model counted.
        day = next((
            named for named, event in fixed
            if _first(named) and any(word in event for word in words) and (days_between(named, day) or 0) % every
        ), day)
        return f"{what}：每{_count(every)}天一回，{day}是其中一回", ""
    if kind == "时刻":
        value, step, often = _field(item, "value"), _whole(item, "step", "刻"), _whole(item, "times", "回")
        if _start(value) is None or not 1 <= step <= 48:
            return "", f"daily 里“{what}”的 value 写到刻，例如“午时三刻”，step 写每天推几刻"
        way = "前" if _field(item, "step").startswith("-") else "后"
        return f"{what}：{day}在{value}，每天往{way}推{_count(step)}刻" + (f"，一昼夜{_count(often)}回" if 1 < often <= 4 else ""), ""
    if kind != "数目":
        return "", f"daily 里“{what}”的 kind 只能写 时刻、数目、周期"
    day2, value, value2 = (_field(item, key) for key in ("day2", "value", "value2"))
    if _as_quarters(value) and _as_quarters(value2):
        # 半刻 on the first day and 一时辰三刻 on the last are one kind of number, and 半个时辰 is not one of them.
        value, value2 = f"{_as_quarters(value)}刻", f"{_as_quarters(value2)}刻"
    first, last = _figure(value), _figure(value2)
    if not first or not last or first["unit"] != last["unit"] or (days_between(day, day2) or 0) <= 0 or _first(day2) is None:
        return "", f"daily 里“{what}”的 value 和 value2 写成数目加同一个单位，day2 是 day 以后的一天，写到几月几日"
    return (
        f"{what}：{day}是{_count(read_number(first['value']))}{first['unit']}，"
        f"一天天变到{day2}的{_count(read_number(last['value']))}{last['unit']}"
    ), ""


def _same_matter(what: str, shift: ClockShift) -> bool:
    """Whether a line of the table is about what the author's two hours are about: 涨潮时刻 and 大潮."""
    return not shift.matter or bool(set(what) & set("".join(shift.matter)) - _NO_MATTER)


def _leader(rows: list[re.Match[str]], shift: ClockShift) -> re.Match[str]:
    """The line that is most about it: 涨潮 rather than 换班 where the author speaks of 大潮, and the first of two alike."""
    return max(rows, key=lambda match: len(set(match["what"]) & set("".join(shift.matter)) - _NO_MATTER))


def _distances(text: str, day: str) -> Iterator[tuple[re.Match[str], int]]:
    """Every line that says how far one table lies from another, with the quarters it gives for that day."""
    for match in _AMOUNT.finditer(text):
        if match["unit"] == "刻" and _AGAINST.search(match["what"]) and days_between(match["day2"], day) == 0:
            yield match, read_number(match["value2"])
    for match in _STEADY.finditer(text):
        if _AGAINST.search(match["what"]):
            yield match, read_number(match["value"])


def _apart(lines: Iterable[str], shift: ClockShift) -> tuple[int, bool]:
    """How many quarters lie between the author's two hours, and whether the table says so itself.

    What it says is taken where that can be; otherwise it is a figure that fits.
    """
    said = (quarters for _match, quarters in _distances("；".join(lines), shift.day) if shift.low <= quarters * QUARTER <= shift.high)
    given = next(said, 0)
    return given or -(-(shift.low + shift.high) // (2 * QUARTER)), bool(given)


def steady_line(what: str, comes_to: str, shifts: list[ClockShift]) -> str:
    """官历比实际晚：一个时辰，即八刻 as a line the program reckons with; ``""`` for a measure that is about something else.

    As one fixed measure among others it left the sum to every chapter: the
    real hour was worked out day by day, and what the calendar says never.
    """
    two, long = _TWO.match(what), _LONG.search(comes_to)
    if not shifts or not two or not long or not (_WRITTEN.search(two["left"]) or _WRITTEN.search(two["right"])):
        return ""
    quarters = _in_quarters(long)
    return _paper_first(f"{what}：天天都是{_count(quarters)}刻", shifts) if quarters else ""


def _out_by(match: re.Match[str], shift: ClockShift, quarters: int, given: bool) -> int:
    """How many minutes a line has to be moved to meet the author's day, the short way round; 0 for one that does.

    ``given``: the table says itself how far the two lie apart.  Its hour then
    has to agree with it: that is the sum over a hundred days that goes wrong.
    """
    hours, own = _minutes(match, shift.day), shift.time.start
    if _WRITTEN.search(match["what"]):
        wanted, near = own, 0
    else:
        wanted, near = own + quarters * QUARTER * (-1 if shift.early else 1), QUARTER
        if not given and any(shift.low <= (own - hour if shift.early else hour - own) % DAY <= shift.high for hour in hours):
            return 0
    moved = min(((wanted - hour + DAY // 2) % DAY - DAY // 2 for hour in hours), key=abs, default=0)
    return moved if abs(moved) > near else 0


def _paper_first(line: str, shifts: list[ClockShift]) -> str:
    """实际比官历早 turned round to 官历比实际晚, and early or late as the author has it: the hour that counts is the real one."""
    match = _AMOUNT.fullmatch(line) or _STEADY.fullmatch(line)
    two = _TWO.match(match["what"]) if match and match["unit"] == "刻" else None
    if not two or not (_WRITTEN.search(two["left"]) or _WRITTEN.search(two["right"])):
        return line
    first, second, way = two["left"], two["right"], two["way"]
    if not _WRITTEN.search(first):
        first, second, way = second, first, "晚" if way == "早" else "早"
    day = match.groupdict().get("day2")
    if shift := next((shift for shift in shifts if not day or days_between(day, shift.day) == 0), None):
        way = "晚" if shift.early else "早"
    return f"{first}比{second}{way}{line[match.end('what'):]}"


def _off_the_paper(match: re.Match[str], shift: ClockShift) -> str:
    """涨潮时刻 out of 官历所载第一次涨潮时刻: what comes, without the table that speaks of it."""
    bare = _PAPER.sub("", match["what"])
    if match["times"]:
        bare = _WHICH_TURN.sub("", bare)
    if len(bare) < 2 or _WRITTEN.search(bare) or not _same_matter(bare, shift):
        bare = f"{max(sorted(shift.matter), key=len, default='实际')}时刻"
    return f"{bare}{match.string[match.end('what'):]}"


def _rows_about(lines: list[str], shift: ClockShift) -> list[tuple[int, re.Match[str]]]:
    return [
        (place, match) for place, line in enumerate(lines)
        if (match := _HOUR.fullmatch(line)) and shift.day and _same_matter(match["what"], shift)
    ]


def meet_author(lines: Iterable[str], shifts: Iterable[ClockShift]) -> tuple[list[str], list[str]]:
    """``(lines, what was changed)``: hours that move on every day, begun anew so that they meet the day the author names.

    五月初三在辰时六刻，每天往后推三刻, and on the day the book is about the
    water came an hour after the official table instead of an hour and more
    before it: nobody counts a hundred days forward in his head.  The step is
    kept, and the beginning is worked out backwards from the author's day;
    落潮 beside 涨潮 is moved with it.  A table that has only the official
    hour is turned into the real one: lamps, drums and whoever measures go by
    the water, and what the calendar says follows from the distance.
    """
    shifts = list(shifts)
    kept, changed = [_paper_first(line, shifts) for line in lines], []
    for shift in shifts:
        rows = _rows_about(kept, shift)
        if rows and all(_WRITTEN.search(match["what"]) for _place, match in rows):
            for place, match in rows:
                kept[place] = _off_the_paper(match, shift)
            changed.append(f"表里只有“{rows[0][1]['what']}”，没有真正来的时刻：换成真的那一个，写着的由两套差多少算出来")
            rows = _rows_about(kept, shift)
        quarters, given = _apart(kept, shift)
        for written in (False, True):
            group = [(place, match) for place, match in rows if bool(_WRITTEN.search(match["what"])) is written]
            if not group:
                continue
            if not (moved := _out_by(_leader([match for _place, match in group], shift), shift, quarters, given)):
                continue
            for place, match in group:
                begins = clock_label((_start(match["value"]) or 0) + moved)
                kept[place] = f"{match.string[:match.start('value')]}{begins}{match.string[match.end('value'):]}"
                changed.append(
                    f"“{match['what']}”从{match['day']}{match['value']}算起，到{shift.day}是{_hours(match, shift.day)}，"
                    f"和作者写的{shift.time.text}、{'早' if shift.early else '晚'}{shift.said}对不上；从{shift.day}倒推，{match['day']}改成{begins}"
                )
    return kept, changed


def against_author(lines: Iterable[str], shifts: Iterable[ClockShift]) -> dict[str, str]:
    """``{line: why}`` for a distance between two tables that contradicts the one the author names: 历上未时三刻，真的早一个多时辰."""
    text, wrong = "；".join(lines), {}
    for shift in shifts:
        hours = [
            (match["what"], _minutes(match, shift.day)) for match in _HOUR.finditer(text)
            if shift.day and _same_matter(match["what"], shift) and not _WRITTEN.search(match["what"])
        ]
        for match, quarters in _distances(text, shift.day) if shift.day else ():
            said = f"daily 里“{match['what']}”{match.groupdict().get('day2') or shift.day}写成{_count(quarters)}刻"
            least, most = -(-shift.low // QUARTER), shift.high // QUARTER
            if not least <= quarters <= most:
                wrong[match[0]] = f"{said}，作者写的是{shift.said}，该" + (
                    f"在{_count(least)}刻到{_count(most)}刻之间" if least < most else f"是{_count(least)}刻"
                )
                continue
            away = [min(abs(hour - shift.time.start) for hour in turns) // QUARTER for _what, turns in hours if turns]
            if away and all(gap and abs(gap - quarters) > 1 for gap in away):
                wrong[match[0]] = f"{said}，可照“{hours[0][0]}”那一条和作者写的{shift.time.text}，差的是{_count(away[0])}刻，改成一样"
    return wrong


def _growing(what: str, day: str, last_day: str, quarters: int) -> str:
    """A quarter of the distance on the first day, all of it on the author's.

    Little enough to pass for a slip of whoever measures, and many nights show that it grows.
    """
    return f"{what}：{day}是{_count(max(1, round(quarters / 4)))}刻，一天天变到{last_day}的{_count(quarters)}刻"


def made_to_grow(lines: Iterable[str], shifts: Iterable[ClockShift], first: str) -> tuple[list[str], list[str]]:
    """``(lines, what was changed)``: a distance between the author's two tables that was all there on the first day.

    官历比实际晚：天天都是八刻, and whoever lives by the water would have known
    it for years: nobody would be left to be told, and nothing to be measured
    for fifteen nights.  The author names the distance for one day only.
    """
    shifts, kept, changed = list(shifts), list(lines), []
    if len(shifts) != 1 or not (last_day := shifts[0].day):
        return kept, changed  # he says more about it than what it is on one day
    for place, line in enumerate(kept):
        match = _AMOUNT.fullmatch(line) or _STEADY.fullmatch(line)
        if not match or match["unit"] != "刻" or not _AGAINST.search(match["what"]):
            continue
        whole, given = read_number(match["value"]), match.groupdict()
        if given.get("day2") and (days_between(given["day2"], last_day) != 0 or whole * 2 <= read_number(given["value2"])):
            continue
        quarters, day = read_number(given["value2"]) if given.get("value2") else whole, given.get("day") or first
        if quarters < 4 or (days_between(day, last_day) or 0) <= 1:
            continue
        kept[place] = _growing(match["what"], day, last_day, quarters)
        changed.append(
            f"“{match['what']}”头一天就差{_count(whole)}刻，天天靠它过日子的人早该看出来了：改成从{day}的"
            f"{_count(max(1, round(quarters / 4)))}刻一天天差到{last_day}的{_count(quarters)}刻"
        )
    return kept, changed


def gap_line(lines: Iterable[str], shifts: Iterable[ClockShift], first: str, whose: str) -> str:
    """How far the author's two hours lie apart from day to day, when the table has only one of them; ``""`` when nothing is missing.

    With one hour a day every chapter made up what the other table says.
    """
    text = "；".join(lines)
    if any(match["unit"] == "刻" and _AGAINST.search(match["what"]) for pattern in (_AMOUNT, _STEADY) for match in pattern.finditer(text)):
        return ""
    for shift in shifts:
        rows = [match for match in _HOUR.finditer(text) if shift.day and _same_matter(match["what"], shift)]
        if not rows or any(_WRITTEN.search(row["what"]) for row in rows):
            continue
        real = _leader(rows, shift)
        day = next((day for day in (real["day"], first) if (days_between(day, shift.day) or 0) > 1), "")
        quarters = min((abs(hour - shift.time.start) for hour in _minutes(real, shift.day)), default=0) // QUARTER
        if day and quarters > 1:
            return _growing(f"{whose}比实际{'晚' if shift.early else '早'}", day, shift.day, quarters)
    return ""


def correct_spans(text: str) -> str:
    """五月初三到八月十八共一百零四天 with the number the calendar of the book gives."""
    dates = [(date, start, end) for date, start, end in find_dates(text) if date.exact]
    for (left, start, end), (_right, start2, end2) in reversed(list(zip(dates, dates[1:]))):
        said = _SPAN.match(text[end2:])
        days = days_between(text[start:end], text[start2:end2])
        if said and days and days > 0 and re.fullmatch(r"[起算始]{0,2}[到至]", text[end:start2]) and left.month:
            place, over = end2 + said.start("days"), end2 + said.end("days")
            text = text[:place] + (str(days) if said["days"].isdigit() else han_number(days)) + text[over:]
    return text


def _quarters(value: int, unit: str) -> str:
    said = f"{_count(value)}{unit}"
    if unit != "刻" or value < 9:
        return said
    return f"{said}，合{in_hours(value)}"


def _minutes(match: re.Match[str], today: str, moved: int = 0) -> list[int]:
    """The times of the day it falls on, ``moved`` quarters away for a table that is out by that much."""
    start, gap = _start(match["value"]), days_between(match["day"], today)
    if start is None or gap is None:
        return []
    step = read_number(match["step"]) * (-1 if match["way"] == "前" else 1)
    often = max(1, read_number(match["times"]) if match["times"] else 1)
    first = start + (gap * step + moved) * QUARTER
    return sorted((first + DAY // often * turn) % DAY for turn in range(often))


def _hours(match: re.Match[str], today: str, moved: int = 0) -> str:
    return "、".join(clock_label(hour) for hour in _minutes(match, today, moved))


def hours_on(text: str, today: str) -> list[tuple[str, list[int]]]:
    """``(what, the minutes of the day it comes at)`` for everything in ``text`` whose hour moves on from day to day."""
    return [
        (match["what"], hours) for match in _HOUR.finditer(text) if _first(today) and (hours := _minutes(match, today))
    ]


def _amounts(text: str, today: str) -> Iterator[tuple[re.Match[str], int]]:
    """What each number that grows, and each that stays, comes to on one day.

    Two tables lay apart before the first day named for it as well, a little
    less each day back: a table that began on 六月三十 left the first fifteen
    chapters of a book, all about that distance, without it.
    """
    for match in _AMOUNT.finditer(text):
        gap, whole = days_between(match["day"], today), days_between(match["day"], match["day2"])
        if gap is None or not whole or (gap < 0 and not _AGAINST.search(match["what"])):
            continue
        first, last = read_number(match["value"]), read_number(match["value2"])
        amount = round(first + (last - first) * min(gap, whole) / whole)
        yield match, amount if gap >= 0 else max(1, amount) if last > first else first
    for match in _STEADY.finditer(text):
        yield match, read_number(match["value"])


def gaps_on(text: str, today: str) -> list[tuple[str, int, str]]:
    """``(what, how much, the same in words)`` on one day, for every two tables whose distance is another one each day."""
    return [
        (match["what"], amount, f"{_count(amount)}{match['unit']}") for match, amount in _amounts(text, today)
        if match.re is _AMOUNT and _AGAINST.search(match["what"])
    ]


def _on(text: str, today: str) -> Iterator[tuple[str, str]]:
    """``(what, how much it is)`` on one day, for every line of ``text`` that moves with the days."""
    hours = list(_HOUR.finditer(text))
    for match in hours:
        if said := _hours(match, today):
            yield match["what"], said
    for match, amount in _amounts(text, today):
        other = _AGAINST.search(match["what"])
        table = ""
        if other and match["unit"] == "刻" and (real := [hour for hour in hours if not _WRITTEN.search(hour["what"])]):
            moved = amount if other["way"] == "晚" else -amount
            table = f"，{other['whose']}写的是" + "，".join(
                (hour["what"] if len(real) > 1 else "") + _hours(hour, today, moved) for hour in real
            )
        yield match["what"], _quarters(amount, match["unit"]) + table
    for match in _ROUND.finditer(text):
        gap, every = days_between(match["day"], today), read_number(match["step"])
        if gap is None or not every:
            continue
        since = gap % every
        before, after = later_day(today, -since), later_day(today, every - since)
        yield match["what"], "今天正是一回" if not since else "，".join(
            f"{word}{day}" for word, day in (("上一回", before), ("下一回", after)) if day
        )


def on_the_day(text: str, today: str) -> str:
    """What the moving numbers of the table come to on the day of a chapter."""
    return "；".join(f"{what}：{said}" for what, said in _on(text, today) if said) if _first(today) else ""


def beside(text: str, today: str) -> str:
    """The same for the day before and the day after, when the table has an hour that moves on.

    A page of the calendar shows more than one day, and whoever had only
    today's figure wrote the fourth and the sixth down with the same hour.
    """
    if not _HOUR.search(text) or not _first(today):
        return ""
    return "　".join(
        f"{day}，{said}" for day in (later_day(today, -1), later_day(today, 1)) if day and (said := on_the_day(_ROUND.sub("", text), day))
    )


def day_by_day(text: str, known: Iterable[str] = ()) -> str:
    """The same numbers every ten days from the first day the table names to the last, for whoever plans the book.

    Of the ``known`` days of the book an earlier one is taken, when the table begins in the middle of it.
    """
    named = [match.groupdict() for pattern in (_HOUR, _AMOUNT, _ROUND) for match in pattern.finditer(text)]
    days = [day for item in named for key in ("day", "day2") if (day := item.get(key)) and _first(day)]
    if not days:
        return ""
    first = min(days, key=lambda day: days_between(days[0], day) or 0)
    first = max((day for day in known if 0 < (days_between(day, first) or 0) <= MOST_BEFORE), key=lambda day: days_between(day, first) or 0, default=first)
    whole = max(days_between(first, day) or 0 for day in days)
    if not whole:
        return ""
    lines = []
    for match in _ROUND.finditer(text):
        every, start = read_number(match["step"]), days_between(first, match["day"]) or 0
        if every:
            turns = [later_day(first, offset) for offset in range(start % every, whole + 1, every)]
            lines.append(f"{match['what']}：{'、'.join(day for day in turns if day)}")
    for offset in [*range(0, whole, max(ROW_DAYS, -(-whole // MOST_ROWS))), whole]:
        if (day := later_day(first, offset)) and (moving := "；".join(
            f"{what}：{said}" for what, said in _on(_ROUND.sub("", text), day) if said
        )):
            lines.append(f"{day}　{moving}")
    if any(match["unit"] == "刻" and _AGAINST.search(match["what"]) for pattern in (_AMOUNT, _STEADY) for match in pattern.finditer(text)):
        lines.append(APART)
    return "\n".join(lines)
