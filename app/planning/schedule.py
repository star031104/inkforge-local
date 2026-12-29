"""The days of a volume, checked and settled by the program.

The author's last fixed day is usually the climax of the book.  A model that
fills in one line per chapter puts it into the last line together with every
consequence, and telling it not to does not help, because the day itself is
fixed.  So the program says which chapter carries that day and hands the
ending out to the chapters behind it.  Turning points name days as well,
written as 八月初 or 七月中旬; the chapter that carries one has to fall inside.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.planning.retelling import retold
from app.story.calendar import (
    days_between, days_outside, exact_day, find_dates, gap_days, later_day, leading_date, parse_story_dates, runs_backwards, span_dates, span_text,
)
from app.story.day_count import read_number

MIN_CHAPTERS = 6
# Chapters a last volume keeps for what the climax costs.
ENDING_SHARE = 0.2
# The last fixed day closes the book only when it comes this late in the volume.
CLOSING_SHARE = 0.6
TURN_SLACK = 2
# Days that may lie between the last fixed day and the chapter right before it.
EVE_DAYS = 5
# So many days nobody tells, and more than this share of all of them, are a hole in the calendar.
SILENT_DAYS, SILENT_SHARE = 10, 0.5
# Chapters a book keeps for what its climax costs, and how many chapters lie between two rows of its calendar.
AFTERMATH, ROW_CHAPTERS = 0.1, 5
# Lines an ending is cut into when the steps before the beat sheet have to leave it alone.
CONSEQUENCES = 6
# 交出旧潮簿 is four words long, and three of them are enough to know it by.
CONSEQUENCE_WORDS, CONSEQUENCE_SHARE = 3, 0.75
_SENTENCE = re.compile(r"[^。！？\n]+[。！？]?")
_CLAUSE = re.compile(r"[^；;。！？\n]+[；;。！？]?")
_PART = re.compile(r"[^，、；;。！？\n]+")
_SUMMARY = re.compile(r"(?:不可逆的?)?代价(?:是|有)?[：:，]")

# Another day inside one turning point.
_CLAUSE_END = re.compile(r"[，；;。]")
NEXT = {word: 1 for word in ("次日", "翌日", "第二天", "第二日", "隔天", "隔日", "转天")}
_LATER = re.compile(rf"(?:到了?|又?过了?)?(?:(?P<word>{'|'.join(NEXT)})|(?P<days>[一二两三四五六七八九十]{{1,2}})[天日](?:以后|之后|后))[，,]?")
# Shorter than this it is no turn of its own.
WHOLE_TURN = 10

Beat = dict[str, Any]
Duty = dict[str, str]


@dataclass(frozen=True)
class Finale:
    """The chapter of the last fixed day and the chapters that live with it."""

    date: str
    event: str
    climax: int
    after: tuple[int, ...]


def ending_chapters(start: int, end: int) -> int:
    count = end - start + 1
    return max(1, round(count * ENDING_SHARE)) if count >= MIN_CHAPTERS else 0


def climax_chapter(total: int) -> int:
    """The chapter the last fixed day falls into, as long as no volume has said anything else."""
    return total - max(1, round(total * AFTERMATH))


def day_of_chapter(fixed: list[dict[str, Any]] | None, total: int, chapter: int) -> str:
    """The day a chapter falls on when the author's days are spread evenly over the book; ``""`` when they cannot be."""
    days = [(date, str(item["date"])) for item in fixed or [] if (date := next(iter(parse_story_dates(item.get("date"))), None)) and date.exact]
    if len(days) < 2 or total < MIN_CHAPTERS * 2:
        return ""
    whole, climax = max(gap_days(days[0][0], date) or 0 for date, _text in days), climax_chapter(total)
    if whole < ROW_CHAPTERS:
        return ""
    return later_day(days[0][1], round(whole * (min(chapter, climax) - 1) / (climax - 1)))


def chapter_days(fixed: list[dict[str, Any]] | None, total: int) -> str:
    """``第1章 五月初三；第5章 五月十九；…`` for whoever sets a chapter and a day beside each other.

    A bible gave the culprit's name to chapter eighteen and told it on
    六月三十, which is chapter fifteen.  The volume went by the day, two
    answers came out in the middle of the book, and nothing was left to find
    out behind it.
    """
    climax, step = climax_chapter(total), max(ROW_CHAPTERS, total // 8)
    rows = [1, *range(step, climax - 1, step), climax]
    return "；".join(f"第{chapter}章 {day}" for chapter in rows if (day := day_of_chapter(fixed, total, chapter)))


def last_fixed_day(fixed: list[dict[str, Any]] | None) -> str:
    """The latest of the author's exact days, which is where the book comes to its height; ``""`` when there is none."""
    days = [(date, str(item["date"])) for item in fixed or [] if (date := next(iter(parse_story_dates(item.get("date"))), None)) and date.exact]
    return max(days, key=lambda day: gap_days(days[0][0], day[0]) or 0)[1] if days else ""


def day_in_volume(time_span: Any, start: int, end: int, chapter: int, climax: tuple[int, str] = (0, "")) -> str:
    """The day a chapter of a volume falls on when its days are spread evenly before the book's climax, and evenly after it.

    Without the climax in between, chapter twenty-eight of thirty lay two days
    before the flood of chapter twenty-seven, and a reading that went by that
    day had the culprit confess before anybody had drowned.
    """
    text = span_text(time_span)
    days = [text[first:last] for date, first, last in find_dates(text) if date.exact]
    if not start <= chapter <= end or len(days) < 2:
        return ""
    marks = [(start, days[0]), (end, days[-1])]
    height, day = climax
    whole, before = days_between(days[0], days[-1]), days_between(days[0], day) if day else None
    if start < height < end and whole and before and 0 < before <= whole:
        marks.insert(1, (height, day))
    for (left, first), (right, last) in zip(marks, marks[1:]):
        if left <= chapter <= right and (between := days_between(first, last)) is not None:
            return later_day(first, round(between * (chapter - left) / max(1, right - left)))
    return ""


def span_days(time_span: Any) -> str:
    """``定波七年五月初三至六月三十，前后 57 天``; ``""`` when the two ends cannot be read."""
    dates = span_dates(time_span)
    days = gap_days(*dates) if dates else None
    if not dates or not days or days < 0:
        return ""
    return f"{str(time_span).strip().rstrip('。；')}，前后{'' if dates[0].exact and dates[-1].exact else '约'} {days} 天"


def plan_finale(fixed: list[dict[str, str]], time_span: Any, start: int, end: int) -> Finale | None:
    """Where the last fixed day of a closing volume belongs, or ``None`` when no day closes the book."""
    kept = ending_chapters(start, end)
    dated = [(dates[0], item) for item in fixed if (dates := parse_story_dates(item.get("date"))) and item.get("event")]
    if not kept or not dated:
        return None
    last, item = dated[0]
    for date, other in dated[1:]:
        gap = gap_days(last, date)
        if gap is not None and gap > 0:
            last, item = date, other
    if span := span_dates(time_span):
        length, position = gap_days(*span), gap_days(span[0], last)
        if length and position is not None and position < length * CLOSING_SHARE:
            return None
    climax = end - kept
    return Finale(str(item["date"]), str(item["event"]), climax, tuple(range(climax + 1, end + 1)))


def _told_anew(sentences: list[str], names: Iterable[str]) -> list[str]:
    """The sentences without the closing sum of what was lost, as far as it only names the same people again."""
    kept: list[str] = []
    for sentence in sentences:
        if (match := _SUMMARY.match(sentence)) and kept:
            known = [name for name in names if any(name in other for other in kept)]
            left = [part for part in _PART.findall(sentence[match.end():]) if not any(name in part for name in known)]
            if left:
                kept.append("，".join(part.strip() for part in left) + "。")
        else:
            kept.append(sentence)
    return kept


def _joined(pieces: list[str], count: int) -> list[str]:
    """Neighbours put together, the shortest first, until ``count`` portions are left."""
    pieces = list(pieces)
    while len(pieces) > max(1, count):
        position = min(range(len(pieces) - 1), key=lambda index: len(pieces[index]) + len(pieces[index + 1]))
        pieces[position: position + 2] = [pieces[position] + pieces[position + 1]]
    return pieces


def ending_parts(text: Any, count: int, names: Iterable[str] = ()) -> list[str]:
    """The ending in up to ``count`` portions, in the order it is written.

    The first sentence is what the closing day itself brings and stays alone;
    the consequences are shared out clause by clause, so that three people's
    fates do not end up in one chapter because they stand in one sentence.
    """
    source = str(text or "").strip()
    sentences = _told_anew([part.strip() for part in _SENTENCE.findall(source) if part.strip()], list(names))
    if count <= 1 or not sentences:
        return [source] if source else []
    pieces = [part.strip() for sentence in sentences[1:] for part in _CLAUSE.findall(sentence) if part.strip()]
    if len(pieces) < count - 1:
        return _joined([part.strip() for sentence in sentences for part in _CLAUSE.findall(sentence) if part.strip()], count)
    return [sentences[0], *_joined(pieces, count - 1)]


def consequences(ending: Any, names: Iterable[str] = ()) -> list[str]:
    """What the ending keeps for the time after its closing day, about one fate a line."""
    return ending_parts(ending, CONSEQUENCES + 1, names)[1:]


def told_too_early(story: Any, closing_day: Any, later: list[str], names: Iterable[str] = ()) -> list[str]:
    """What a synopsis tells of the consequences before the day that brings them."""
    sentences = [part.strip() for part in _SENTENCE.findall(str(story or "")) if part.strip()]
    # The last mention: 推得八月十八大潮早来 speaks of the day long before it comes.
    day = max(
        (position for position, text in enumerate(sentences) if any(
            days_outside(clause, closing_day) == 0 for clause in _PART.findall(text)
        )), default=0,
    )
    return retold(sentences[:day], later, set(names), words=CONSEQUENCE_WORDS, share=CONSEQUENCE_SHARE)


def finale_lines(finale: Finale, start: int, last_day: str) -> list[str]:
    """The division of the volume, for the planner; ``last_day`` is where the earlier volumes stopped."""
    before = finale.climax - 1
    lines = [f"- 第 {start}-{before} 章：{f'{last_day}之后' if last_day else '本卷开头'}一直写到{finale.date}的前一天"] if before >= start else []
    lines.append(
        f"- 第 {finale.climax} 章：{finale.date}，{finale.event}。这一天就是全书高潮，正面写它怎样到来、谁在现场做了什么；"
        "climax 标在这一章"
    )
    lines.append(
        f"- 第 {finale.after[0]}-{finale.after[-1]} 章：{finale.date}之后几日到十几日，日期各自往后走。"
        "一章写一个人或一件事的后果，要有现场，不能再回到那一天，也不能一章全交代完"
    )
    return lines


def long_silence(days: list[str]) -> tuple[int, int, int] | None:
    """``(place, days, all days)`` of the hole behind the day at ``place``; ``None`` when there is none.

    A book counts down forty-five days to the fifteenth of the first month.  Told that a chapter has to stand on the eve, the model
    set one there and left the one before it on 腊月二十, twice in three plans: more than half of the time ran out unseen, the New
    Year with it.
    """
    gaps = [(days_between(day, after) or 0, place) for place, (day, after) in enumerate(zip(days, days[1:]))]
    longest, place = max(gaps, default=(0, 0), key=lambda gap: gap[0])
    whole = sum(gap for gap, _place in gaps if gap > 0)
    return (place, longest, whole) if longest >= SILENT_DAYS and longest > SILENT_SHARE * whole else None


def silence_problems(beats: list[Beat]) -> list[str]:
    dated = [item for item in beats if parse_story_dates(item["date"])]
    if not (found := long_silence([item["date"] for item in dated])):
        return []
    place, days, whole = found
    left, right = dated[place], dated[place + 1]
    return [
        f"第 {left['number']} 章（{left['date']}）到第 {right['number']} 章（{right['date']}）空着 {days} 天，这几章一共才 {whole} 天："
        f"把挤在{left['date']}以前的章挪一两章进这段日子，写主角在这些天里自己动手做成或者做坏的一件事；这段日子里该有的节令、忙的活计照写"
    ]


def finale_problems(beats: list[Beat], finale: Finale) -> list[str]:
    """Whether the last fixed day has its chapter, with chapters left behind it."""
    numbers = {item["number"] for item in beats}
    if finale.climax not in numbers and not numbers & set(finale.after):
        return []
    on_day = [item["number"] for item in beats if days_outside(item["date"], finale.date) == 0]
    after = f"第 {finale.after[0]}-{finale.after[-1]} 章写这天之后几日到十几日，一章一个后果"
    if not on_day:
        return [f"没有一章写{finale.date}（{finale.event}）：排在第 {finale.climax} 章，{after}"]
    problems = []
    if on_day[0] > finale.climax or on_day[-1] >= finale.after[-1]:
        problems.append(
            f"{finale.date}（{finale.event}）排到了第 {on_day[0]} 章，后面没有地方写结局："
            f"把它提前到第 {finale.climax} 章，{after}，前面删掉或合并最弱的章"
        )
    elif on_day[0] < finale.climax - 1:
        problems.append(f"{finale.date}（{finale.event}）排得太早，应该在第 {finale.climax} 章")
    before = [item for item in beats if item["number"] < on_day[0] and parse_story_dates(item["date"])]
    away = abs(days_outside(before[-1]["date"], finale.date) or 0) if before else 0
    if away > EVE_DAYS:
        problems.append(
            f"第 {before[-1]['number']} 章（{before[-1]['date']}）到{finale.date}隔了 {away} 天，没有一章写临到跟前的几天："
            f"把它的日子挪到{finale.date}之前的一到三天，写事情已经逼到眼前：谁在准备，谁还不肯信，主角还差什么"
        )
    return problems


def _next_day(text: str) -> tuple[str, str]:
    """``(what the first day has, what a later day in the same text has)``; ``("", "")`` when it tells one day only."""
    day = leading_date(text)
    for match in _CLAUSE_END.finditer(text) if day else ():
        head, rest = text[:match.start()], text[match.end():]
        after = _LATER.match(rest)
        if after:
            other = later_day(day, NEXT.get(after["word"] or "", 0) or read_number(after["days"] or ""))
            rest = f"{other}，{rest[after.end():].lstrip('，')}"
        else:
            other = leading_date(rest) if match.group() in "；;。" else ""
            other = other if days_outside(other, day) else ""
        if other and min(len(head), len(rest)) >= WHOLE_TURN:
            return f"{head}。", rest
    return "", ""


def one_day_each(points: Iterable[Any]) -> list[str]:
    """The turning points with one day in each: 八月十八，祭典撤下；次日她当众点名 is two of them.

    A chapter carries a whole turning point, and no chapter before it may tell
    any of it.  So the one that ran over the day of the climax into the next
    morning was given to the morning, and the climax itself was made to leave
    out what the lead did.
    """
    parts: list[str] = []
    for point in points:
        text = str(point).strip()
        while text:
            first, rest = _next_day(text)
            parts.append(first or text)
            text = rest
    return parts


def _whole_days(duties: list[Duty]) -> list[str]:
    """The days the author has fixed: what a turning point says of one of them belongs into its chapter and no other."""
    days = [leading_date(duty["text"]) for duty in duties if duty["kind"] == "D"]
    return [day for day in days if day and parse_story_dates(day)[0].exact]


def _of_that_day(duty: Duty, days: list[str]) -> bool:
    return duty["kind"] == "D" or duty["kind"] == "T" and any(days_outside(leading_date(duty["text"]), day) == 0 for day in days)


def fixed_day_of(duty: Duty, duties: list[Duty]) -> str:
    """The author's day a duty belongs to, a turning point as well as the day itself; ``""`` when its chapter may choose."""
    return leading_date(duty["text"]) if _of_that_day(duty, _whole_days(duties)) else ""


def misdated(beats: list[Beat], duties: list[Duty]) -> list[tuple[Beat, Duty, int]]:
    """``(beat, duty, days off)`` for duties that name a day their chapter does not fall on."""
    found, days = [], _whole_days(duties)
    for item in beats:
        for duty in duties:
            if duty["code"] not in item["covers"] or duty["kind"] not in {"T", "D"} or not (own := leading_date(duty["text"])):
                continue
            missed = days_outside(item["date"], own)
            if missed and (abs(missed) > TURN_SLACK or _of_that_day(duty, days)):
                found.append((item, duty, missed))
    return found


def date_problems(beats: list[Beat], duties: list[Duty]) -> list[str]:
    problems, days = [], _whole_days(duties)
    for item, duty, _missed in misdated(beats, duties):
        own = leading_date(duty["text"])
        problems.append(
            f"第 {item['number']} 章的日期是{item['date']}，它落实的 {duty['code']} 写明是“{own}”："
            + ("这件事只能排在那一天的章" if _of_that_day(duty, days) else "把这一章的日期改到那时候，或者把它换到日期合适的章")
        )
    vague = [
        str(item["number"]) for item in beats
        if (dates := parse_story_dates(item["date"])) and not dates[-1].exact
    ]
    if vague:
        problems.append(f"第 {'、'.join(vague)} 章的日期没有写到哪一天")
    return problems


def _fits(beats: list[Beat], position: int, date: str, before: str) -> bool:
    """Whether ``date`` keeps the order around ``position``."""
    earlier = next((item["date"] for item in reversed(beats[:position]) if parse_story_dates(item["date"])), before)
    later = next((item["date"] for item in beats[position + 1:] if parse_story_dates(item["date"])), "")
    return not (earlier and runs_backwards(earlier, date)) and not (later and runs_backwards(date, later))


def _day_in(date: str, period: str, day: int) -> str:
    """Day ``day`` of the month ``period`` names, in the year ``date`` is written in."""
    year = match.group() if (match := re.match(r"^.*?年", date)) else ""
    month = re.search(r"闰?(?:\d{1,2}|[正冬腊]|[一二三四五六七八九十]{1,2})月", period)
    return exact_day(year + month.group(), day) if month else ""


def _take_day(beats: list[Beat], position: int, before: str, options: Iterable[str]) -> None:
    """Give a chapter the first of ``options`` that keeps the order of the days."""
    for date in options:
        if parse_story_dates(date) and _fits(beats, position, date, before):
            beats[position]["date"] = date
            return


def settle_dates(beats: list[Beat], duties: list[Duty], before: str = "") -> None:
    """Repair what the model left wrong: duties on other days, months without a day."""
    for item, duty, _missed in misdated(beats, duties):
        if fixed_day_of(duty, duties):
            # Placed anew on its own day, with whatever the model has left out.
            item["covers"].remove(duty["code"])
            continue
        period = leading_date(duty["text"])
        own = parse_story_dates(period)[0]
        _take_day(beats, beats.index(item), before, (
            _day_in(item["date"], period, day) for day in (own.first, own.day, own.last)
        ))
    for position, item in enumerate(beats):
        dates = parse_story_dates(item["date"])
        if dates and not dates[-1].exact:
            vague = dates[-1]
            # The middle first, then every other day of the period.
            days = sorted(range(max(1, vague.first), vague.last + 1), key=lambda value: abs(value - vague.day))
            _take_day(beats, position, before, (exact_day(item["date"], day) for day in days))


def take_fixed_day(beats: list[Beat], date: str, before: str = "") -> Beat | None:
    """The chapter of a fixed day; the nearest one moves there when none has it."""
    own = parse_story_dates(date)
    if not own or not beats:
        return None
    found = next((item for item in beats if days_outside(item["date"], date) == 0), None)
    if found:
        return found
    distances = []
    for position, item in enumerate(beats):
        gap = days_outside(item["date"], date)
        fixed = any(code[0] == "D" for code in item["covers"])
        if gap is not None and not fixed and _fits(beats, position, date, before):
            distances.append((abs(gap), position))
    if distances:
        item = beats[min(distances)[1]]
        item["date"] = date
        return item
    return next((item for item in beats if (days_outside(item["date"], date) or -1) > 0), beats[-1])


def make_room(
    beats: list[Beat], finale: Finale, endings: list[tuple[str, str]], ignore: Iterable[str] = ()
) -> list[int]:
    """Move the last fixed day forward when the model kept it for the end.

    ``endings`` are the codes and texts of the ending, the first one for the
    day itself.  Chapters nothing depends on give their place up.  Returns the
    numbers of the chapters that were written anew.
    """
    numbers = [item["number"] for item in beats]
    if finale.climax not in numbers or numbers[-1] != finale.after[-1]:
        return []
    day = next((position for position, item in enumerate(beats) if days_outside(item["date"], finale.date) == 0), None)
    wanted = numbers.index(finale.climax)
    if day is None or day <= wanted:
        return []

    def weight(position: int) -> tuple[int, int, int]:
        covers = beats[position]["covers"]
        return (
            sum(code[0] in "TD" for code in covers), sum(code[0] in "ME" for code in covers), len(covers)
        )

    head, tail = list(range(day)), beats[day:]
    # The opening of the volume and the chapter right before the day stay.
    while len(head) > wanted:
        loose = [position for position in head[1:-1] if weight(position)[0] == 0] or head[1:-1] or head
        lightest = min(loose, key=lambda position: (weight(position), -position))
        neighbour = beats[head[head.index(lightest) - 1]]
        neighbour["covers"] += [code for code in beats[lightest]["covers"] if code not in neighbour["covers"]]
        head.remove(lightest)
    rows = [beats[position] for position in head] + tail
    words = set(ignore)
    consequences = [text for _code, text in endings[1:]]
    main = rows[wanted]
    if repeated := retold([main["event"]], consequences, words):
        kept = [part for part in re.split(r"(?<=[，；。])", main["event"]) if part.strip("，；。 ") not in repeated]
        main["event"] = "".join(kept).strip("，； ") or main["event"]
    codes = {code for code, _text in endings[1:]}
    written = []
    while len(rows) < len(numbers):
        index = len(rows) - wanted - 1
        code, text = endings[1:][index] if index < len(endings) - 1 else ("", "")
        date = later_day(finale.date, 2 + 3 * index)
        rows.append({
            "date": date, "scene": "", "event": text or "日常重新开始，各人带着后果去做眼前的事", "method": "",
            "covers": [code] if code else [], "gain": "", "reader_learns": "", "climax": False,
        })
        written.append(numbers[len(rows) - 1])
    for item in rows[: wanted + 1]:
        item["covers"] = [code for code in item["covers"] if code not in codes]
    for number, item in zip(numbers, rows, strict=True):
        item["number"] = number
    beats[:] = rows
    return written
