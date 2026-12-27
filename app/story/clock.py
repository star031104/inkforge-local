"""Read clock times such as 未时三刻 and work out how far apart they are.

Models keep old clock times but miscount the distance between them, and a wrong
sum such as 辰时末刻与未时三刻差一个时辰 is then repeated for the rest of the book.
Every time is read as a short span of minutes, so only clear mistakes are named.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from app.story.day_count import han_number, read_number

_HOURS = "子丑寅卯辰巳午未申酉戌亥"
_COUNT = {"初": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
# 孩子正要 and 中午初次 are no clock times: without 时 or 刻 a boundary is needed on both sides.
_CLOCK = re.compile(
    rf"(?P<hour>[{_HOURS}])(?:"
    r"时(?:(?P<half>初|正|中|末)刻?|(?P<quarter>[一二两三四五六七])刻)?"
    r"|(?P<bare>初|正)(?P<bare_quarter>[初一二两三四])刻"
    r")"
    rf"|(?<![\u3400-\u9fff])(?P<alone>[{_HOURS}])(?P<alone_half>初|正)(?=时分|前后|到|至|[，。、；：！？”」』]|$)"
)
_MAYBE = re.compile(rf"[{_HOURS}](?:时|初|正)")
# A count is read whole or not at all: 早十一刻 taken for 一刻 made a mistake of the very figure a book was about.
_NUMERAL = r"\d零一二两三四五六七八九十百"
_LENGTH = re.compile(
    r"(?P<about>将近|不到|不足|近|快)?"
    rf"(?:(?P<part>大半|小半|半)个?|(?<![{_NUMERAL}])(?P<count>[{_NUMERAL}]{{1,4}})个?(?P<half>半)?(?P<many>多)?)"
    r"(?P<unit>时辰|刻)钟?(?P<more>半|多|有余|出头|开外)?(?:(?<=时辰)[零又加]?(?P<rest>[一二两三四五六七])刻)?"
)
# 三四刻, 十一二刻: one or the other.
_EITHER = re.compile(r"(?P<ten>十?)(?P<low>[一二两三四五六七八九])(?P<high>[一二两三四五六七八九])")
# 差十一刻，一个半时辰 and 一个多时辰（十一刻） say one length twice.
_AGAIN = re.compile(r"[，,（(]?(?P<word>也就是|就是|便是|即是|即|折合|折成|合成|合|等于)?(?P<loose>大约|约莫|约|差不多|大致|几乎)?(?:有|是|整|足)?")
_AFTER_IT = re.compile(r"(?P<loose>上下|左右|光景)?(?:[，。、；：！？!?）)”」』]|$)")
_APART = re.compile(r"(?:早|晚|迟|差|提前|提早|推迟|推后|延后|相隔|相距|隔)(?:了|着|出|开|来|到|整整|足足|约莫|大约|约|上|有|去|过){0,2}$")
_SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?[”」』]?")
_COMPARED = re.compile(r"早|晚|迟|差|先|后|提前|推")
# Two times of the sentence before are meant only when they are pointed at.
_BOTH = re.compile(r"中间|之间|两者|两下|两个时[刻辰]|两处|前后|这一来一去")
# 比昨日早了两刻 measures against a time that is not on the page.
_OTHER_DAY = re.compile(r"比(?:昨|前|上|往|平日|平时|去年|头|早先|先前)[^，。；！？]{0,8}?(?:早|晚|迟|提|推)")
# 比官历早五刻, and nobody has said what the calendar has.
_THAN = re.compile(r"比(?P<what>[^，。；：！？比]{1,8}?)(?:还|又|要|都|更|整整|足足)?$")
# 每日迟三刻，推两日: how much a day adds is not how far the two times are apart.
_RATE = re.compile(
    r"(?:(?:每[日天夜晚]|逐[日夜]|日日|天天|夜夜|[日天夜]比一[日天夜])[^，。；！？]{0,8}"
    r"|一[日天夜晚](?:就|便|要|得|总|约|大约)?(?:早|晚|迟|差|推|慢|快|挪)了?(?:约|大约|不到|近)?)$"
)
SLACK = 15


@dataclass(frozen=True)
class ClockTime:
    text: str
    start: int
    end: int
    exact: bool


def clock_times(text: Any) -> list[tuple[ClockTime, int, int]]:
    """Every clock time with its place in ``text``; minutes count from midnight."""
    found = []
    for match in _CLOCK.finditer(str(text or "")):
        hour = match["hour"] or match["alone"]
        base = (_HOURS.index(hour) * 120 - 60) % 1440
        half = match["half"] or match["bare"] or match["alone_half"]
        quarter = match["quarter"] or match["bare_quarter"]
        start, length = base, 120
        if half in {"正", "中"}:
            start, length = base + 60, 15
        elif half == "末":
            start, length = base + 90, 30
        elif half == "初":
            length = 15
        if quarter:
            start, length = start + _COUNT[quarter] * 15, 15
        found.append((ClockTime(match[0], start, start + length, bool(half or quarter)), *match.span()))
    return found


def _lengths(sentence: str) -> list[re.Match[str]]:
    """Every length the sentence names; the 三刻 of 未时三刻 is not one."""
    taken = [(start, end) for _time, start, end in clock_times(sentence)]
    return [match for match in _LENGTH.finditer(sentence) if all(match.end() <= start or match.start() >= end for start, end in taken)]


def _stated(sentence: str) -> list[re.Match[str]]:
    """Lengths the sentence gives as a distance."""
    return [
        match for match in _lengths(sentence)
        if (_APART.search(sentence[:match.start()]) or re.match(r"(?:的|之)?差", sentence[match.end():])) and not _RATE.search(sentence[:match.start()])
    ]


def _from_elsewhere(match: re.Match[str], sentence: str, before: str) -> bool:
    """Whether a length is measured from something whose time stands neither in the sentence nor in the one before."""
    apart = _APART.search(sentence[:match.start()])
    than = _THAN.search(sentence[:apart.start()]) if apart else None
    return bool(than) and not clock_times(than["what"]) and than["what"].rstrip("的") not in before + sentence[:than.start()]


def _exact_times(text: str) -> list[ClockTime]:
    """Different exact times in ``text``; none when some time in it cannot be read."""
    read = clock_times(text)
    if len(_MAYBE.findall(text)) > len(read):
        return []
    return list({time.text: time for time, _start, _end in read if time.exact}.values())


def _length(match: re.Match[str], over: float = 0.75) -> tuple[int, int]:
    """Shortest and longest number of minutes the words can mean; ``over`` is how far 一个多时辰 goes beyond the one."""
    unit = 120 if match["unit"] == "时辰" else 15
    if match["part"]:
        low, high = {"半": (0.5, 0.5), "大半": (0.55, 0.95), "小半": (0.2, 0.5)}[match["part"]]
    else:
        half = 0.5 if match["half"] or match["more"] == "半" else 0
        low, high = (count + half for count in _counted(match["count"]))
    if match["many"] or match["more"] in {"多", "有余", "出头", "开外"}:
        # One and a bit is never just one: a table that made 八刻 of 一个多时辰 put the whole plan right by it.
        low, high = low + 0.125, high + (9 if match["many"] and match["count"].endswith("十") else over)
    if match["about"]:
        low -= 0.4
    rest = _COUNT[match["rest"]] * 15 if match["rest"] else 0
    return int(low * unit) + rest, int(high * unit) + rest


def _counted(said: str) -> tuple[int, int]:
    either = _EITHER.fullmatch(said)
    if not either:
        return read_number(said), read_number(said)
    ten = 10 if either["ten"] else 0
    low, high = sorted((ten + _COUNT[either["low"]], ten + _COUNT[either["high"]]))
    return low, high


def _gap(left: ClockTime, right: ClockTime) -> tuple[int, int]:
    """Shortest and longest distance between two times, the short way round the day."""
    middle = (right.start + right.end - left.start - left.end) // 2 % 1440
    middle = min(middle, 1440 - middle)
    spread = (left.end - left.start + right.end - right.start) // 2
    return max(0, middle - spread), middle + spread


def length_label(minutes: int) -> str:
    """295 minutes read as 约两个半时辰, 45 as 约三刻."""
    digits = "零一两三四五六七八九十"
    if minutes < 105:
        quarters = max(1, round(minutes / 15))
        return "约半个时辰" if quarters == 4 else f"约{digits[quarters]}刻"
    halves = round(minutes / 60)
    return f"约{digits[halves // 2]}个{'半' if halves % 2 else ''}时辰"


def in_hours(quarters: int) -> str:
    """Eleven quarters as 一个时辰零三刻, the whole of it; told 约一个半时辰, the hero reckoned 十一刻，一个半时辰."""
    hours, rest = divmod(quarters, 8)
    return f"{_number(hours)}个时辰{f'零{_number(rest)}刻' if rest else ''}" if hours else "半个时辰" if rest == 4 else ""


def _number(value: int) -> str:
    return "两" if value == 2 else han_number(value)


def _apart(left: ClockTime, right: ClockTime, minutes: int) -> str:
    """How far two times lie apart: in quarters where both are given to the quarter, about so much otherwise."""
    if any(time.end - time.start != 15 for time in (left, right)):
        return length_label(minutes)
    quarters, hours = minutes // 15, in_hours(minutes // 15)
    return hours if quarters >= 16 else f"{_number(quarters)}刻" + (f"（{hours}）" if quarters >= 8 else "")


def _middle(gap: tuple[int, int]) -> int:
    return (gap[0] + gap[1]) // 2


def clock_slips(text: Any) -> list[dict[str, str]]:
    """Sentences that state a wrong distance between two clock times they name.

    巳时两刻。历上那一行，十八日未时三刻，今日午时五刻，差十一刻: what he has just measured is that much earlier than today's
    hour in the calendar, and the calendar's hour for another day stands between them.  So the distance may be that of any
    two times of the sentence and the one before.
    """
    sentences = [match[0].strip() for match in _SENTENCE.finditer(str(text or ""))]
    slips: list[dict[str, str]] = []
    for index, sentence in enumerate(sentences):
        before = sentences[index - 1] if index else ""
        lengths = [match for match in _stated(sentence) if not _from_elsewhere(match, sentence, before)]
        if not lengths or _OTHER_DAY.search(sentence):
            continue
        times = _exact_times(sentence)
        if len(times) != 2 and index and (len(times) == 1 or (not times and _BOTH.search(sentence))):
            # The other time is often in the sentence before.
            times = _exact_times(before + sentence)
        if len(times) != 2:
            continue
        gap, near = _gap(*times), _exact_times(before + sentence)
        # Where the right one is said as well, the other is of something else.
        if any(
            low - SLACK <= most and least <= high + SLACK for low, high in map(_length, _lengths(sentence))
            for least, most in (gap, *(_gap(one, other) for place, one in enumerate(near) for other in near[place + 1:]))
        ):
            continue
        right = _apart(*times, _middle(gap))
        slips.append({
            "quote": sentence, "said": lengths[0][0], "right": right, "fact": f"{times[0].text}到{times[1].text}相差{right}",
        })
    return slips + [slip for sentence in sentences for slip in _said_twice(sentence)]


def _said_twice(sentence: str) -> Iterator[dict[str, str]]:
    """One length given in quarters and in hours that do not come to the same: 差十一刻，一个半时辰."""
    lengths = _lengths(sentence)
    for first, second in zip(lengths, lengths[1:]):
        again, after = _AGAIN.fullmatch(sentence, first.end(), second.start()), _AFTER_IT.match(sentence, second.end())
        if first["unit"] == second["unit"] or not again or not after:
            continue
        if not (again["word"] or again[0][:1] in {"（", "("} or _APART.search(sentence[:first.start()])):
            continue
        quarters, hours = (first, second) if first["unit"] == "刻" else (second, first)
        (low, high), (least, most) = _length(quarters), _length(hours)
        slack = 30 if again["loose"] or after["loose"] else 0
        count = low // 15
        if low != high or low % 15 or (least - slack <= low <= most + slack) or not (right := in_hours(count)):
            continue
        yield {"quote": sentence, "said": hours[0], "right": right, "fact": f"{quarters[0]}合{right}"}


def clock_problems(texts: Iterable[Any]) -> list[str]:
    """The slips of planned lines, in words the planner can act on."""
    return [
        f"“{item['quote'][:50]}”里的差数算错了：{item['fact']}，改差数，或者改其中一个时刻"
        for item in (slip for text in texts for slip in clock_slips(text))
    ][:4]


def _order(left: ClockTime, right: ClockTime) -> str:
    """``辰时末刻比未时三刻早约两个半时辰``, the short way round the day.

    A bare 卯时 is taken from its first minute, as in 历上写卯时，鼓在卯时三刻.
    Two times given to the quarter are so many quarters apart and no more:
    told 约一个时辰 of 午时二刻 and 未时三刻, the plan wrote 十刻 and the reader
    who counted them was asked to put his right nine back.
    """
    if left.exact and right.exact:
        ahead = (right.start + right.end - left.start - left.end) // 2 % 1440
    else:
        ahead = (right.start - left.start) % 1440
    minutes = min(ahead, 1440 - ahead)
    return f"{left.text}比{right.text}{'早' if ahead <= 720 else '晚'}{_apart(left, right, minutes)}" if minutes >= 15 else ""


def clock_notes(*texts: Any, limit: int = 3) -> list[str]:
    """Which of the exact times named in ``texts`` is the earlier one, and by how much; those the text compares come first."""
    times = list({
        time.text: time for text in texts for time, _start, _end in clock_times(text) if time.exact
    }.values())
    notes = [_order(left, right) for position, left in enumerate(times) for right in times[position + 1:]]
    compared = [note for note in clock_orders("\n".join(map(str, texts))) if note in notes]
    return list(dict.fromkeys([*compared, *filter(None, notes)]))[:limit]


def clock_steps(text: Any, limit: int = 4) -> list[str]:
    """How far each clock time of ``text`` is from the next, from the earliest of the day to the latest, and the first from the last.

    一支香只燃四刻，酉时还差两指才烧到头 was excused twice, by readers who had
    counted from the lighting to the drum and not from the drum to the lamp.
    """
    times = sorted({time.text: time for time, _start, _end in clock_times(text)}.values(), key=lambda time: (time.start, time.end))
    if len(times) < 2 or len(times) > limit + 1:
        return []
    pairs = list(zip(times, times[1:], strict=False)) + ([(times[0], times[-1])] if len(times) > 2 else [])
    return [note for note in (_order(left, right) for left, right in pairs) if note]


def clock_orders(text: Any, limit: int = 5) -> list[str]:
    """The same for every pair of times that ``text`` itself compares within two sentences."""
    sentences = [match[0].strip() for match in _SENTENCE.finditer(str(text or ""))]
    notes: dict[str, None] = {}
    for index, sentence in enumerate(sentences):
        if not _COMPARED.search(sentence):
            continue
        for window in (sentence, (sentences[index - 1] if index else "") + sentence):
            times = list({time.text: time for time, _start, _end in clock_times(window)}.values())
            if len(times) == 2:
                if note := _order(*times):
                    notes.setdefault(note)
                break
    return list(notes)[:limit]


@dataclass(frozen=True)
class ClockShift:
    """One time the author names and how far from it the other one lies: 历上未时三刻，真的早一个多时辰."""
    time: ClockTime
    early: bool
    low: int
    high: int
    said: str
    day: str
    matter: frozenset[str]

    def at(self, hours: int) -> str:
        """The time that many 时辰 away, in the direction the author gives."""
        place = _HOURS.index(self.time.text[0]) + (-hours if self.early else hours)
        return _HOURS[place % 12] + self.time.text[1:]

    @property
    def note(self) -> str:
        """The distance ready worked out: 比未时三刻早一个时辰是午时三刻，早两个时辰是巳时三刻."""
        steps = (f"{'早' if self.early else '晚'}{word}个时辰是{self.at(count)}" for count, word in ((1, "一"), (2, "两")))
        return f"比{self.time.text}{'，'.join(steps)}"

    @property
    def span(self) -> str:
        """Between which full hours the other time lies: 早一个多时辰 of 未时三刻 is 午时三刻到巳时三刻之间."""
        first, last = self.low // 120, -(-self.high // 120)
        return f"{self.at(first)}前后" if first == last else f"{self.at(first)}到{self.at(last)}之间"

    @property
    def entries(self) -> str:
        """The note for a writer who is about to copy such a time out of an old table or to measure one."""
        day = f"{self.day}前后" if self.day else "那一天"
        said = f"{'早' if self.early else '晚'}{self.said}"
        return f"{self.note}；{said}就是在{self.span}，{day}真的时刻，往年记下的、这一回量到的，都写在这中间"

    def fits(self, time: ClockTime) -> bool:
        """Whether ``time`` can be one of the two, or belongs to another turn of the day altogether."""
        away = (time.start + time.end - self.time.start - self.time.end) // 2 % 1440
        away = away - 1440 if away > 720 else away
        if abs(away) <= NEAR or abs(away) > ANOTHER_TURN:
            return True
        return (away < 0) == self.early and self.low - NEAR <= abs(away) <= self.high + NEAR

    def near(self, said: re.Match[str], against: bool) -> bool:
        """Whether a distance can be the one the author gives.

        官历偏晚一个多时辰 says the same as 比官历早一个多时辰, so the direction
        counts only where the official time is what is measured ``against``.
        """
        low, high = _length(said)
        turned = against and (said["way"] in {"早", "提前"}) != self.early
        return not turned and low <= self.high + 2 * SLACK and high >= self.low - 2 * SLACK

    def slip(self, quote: str, said: str) -> dict[str, str]:
        distance = f"{'早' if self.early else '晚'}{self.said}"
        return {"quote": quote, "said": said, "time": self.time.text, "right": self.span, "distance": distance}


# Where the program has to settle on a figure, one and a bit is one and a half at the most: a table took 十五刻
# for 一个多时辰, nearly two, and the water had come and gone before anybody stood on the dyke.
A_BIT = 0.5
# From one day to the next such a time moves by three quarters; a first measurement may be half an 时辰 out.
NEAR = 60
ANOTHER_TURN = 480
MONTH_DAY = r"[正一二三四五六七八九十冬腊]{1,2}月(?:初[一二三四五六七八九十]|[十廿二三]{1,2}[一二三四五六七八九十]?)"
_BESIDE = r"[^。！？!?；;\n]{0,4}$"
_YEAR = r"(?:年|去岁|上回|那回)"
_NO_WORD = re.compile(rf"[^\u3400-\u9fff]|{MONTH_DAY}|{_CLOCK.pattern}")


def _near_words(line: str, start: int, end: int) -> set[str]:
    """Pairs of characters in the clause around a place, without its dates and hours."""
    left = max((line.rfind(mark, 0, start) for mark in "，。；！？\n"), default=-1) + 1
    right = min((place for mark in "，。；！？\n" if (place := line.find(mark, end)) >= 0), default=len(line))
    words = _NO_WORD.sub("　", line[left:right]).split("　")
    return {word[place:place + 2] for word in words for place in range(len(word) - 1)}


def clock_shifts(text: Any) -> list[ClockShift]:
    """Lines that name one time and, for the same matter, a distance from it."""
    found = []
    for line in str(text or "").splitlines():
        times, lengths = _exact_times(line), [item for item in _stated(line) if item["unit"] == "时辰"]
        if len(times) != 1 or not lengths:
            continue
        first = lengths[0]
        before = line[max(0, first.start() - 5):first.start()]
        start, end = next((start, end) for time, start, end in clock_times(line) if time.text == times[0].text)
        days = re.findall(MONTH_DAY, line[:start])
        found.append(ClockShift(
            times[0], "早" in before or "提前" in before, *_length(first, A_BIT), first[0], days[-1] if days else "",
            frozenset(_near_words(line, start, end) & _near_words(line, first.start(), first.end())),
        ))
    return found


def loses_shift(before: Any, after: Any, shifts: Iterable[ClockShift]) -> bool:
    """Whether a rewrite puts another distance where the line had the author's own: 早一个多时辰 turned into 早一个时辰.

    What is worked out from his words must never be used to correct them.
    """
    old, new = str(before or ""), str(after or "")
    known = {time.text for time in _exact_times(old)}
    for shift in shifts:
        if shift.said not in old or shift.said in new:
            continue
        if any(not shift.low <= low <= high <= shift.high for low, high in map(_length, _stated(new))):
            return True
        for time in _exact_times(new):
            away = (shift.time.start - time.start if shift.early else time.start - shift.time.start) % 1440
            if time.text not in known and 0 < away < ANOTHER_TURN and not shift.low <= away <= shift.high:
                return True
    return False


def shifted_notes(text: Any) -> list[str]:
    """What 未时三刻 less 一个多时辰 comes to, for lines that name one time and a distance."""
    return list(dict.fromkeys(shift.note for shift in clock_shifts(text)))[:2]


def _same_days(day: str) -> str:
    """八月十八 and the days beside it, as a pattern."""
    month, _, number = day.partition("月")
    place = DAYS.index(number) if number in DAYS else -1
    days = DAYS[max(0, place - 1):place + 2] if place >= 0 else [number]
    # 二十 is no beginning of 二十二; what comes after 十七 cannot belong to it.
    names = [name + ("(?![一二三四五六七八九])" if name.endswith("十") else "") for name in sorted(days, key=len, reverse=True)]
    return f"{month}月(?:{'|'.join(names)})"


DAYS = [f"初{digit}" for digit in "一二三四五六七八九十"] + [
    f"{tens}{digit}" for tens in ("十", "二十") for digit in "一二三四五六七八九"
]
DAYS.insert(19, "二十")
DAYS.append("三十")


def shift_slips(text: Any, shifts: Iterable[ClockShift]) -> list[dict[str, str]]:
    """Times given for the matter of a shift, on its day of this or another year, that are neither of its two.

    An old table with 大潮，辰时二刻 in it stands five hours from the calendar of
    a book in which the water comes 一个多时辰 early.  Only a time that stands
    right beside the matter, or right beside that day in another year, is
    meant; who gets up at which hour on that day is nobody's mistake.
    """
    sentences = [match[0].strip() for match in _SENTENCE.finditer(str(text or ""))]
    slips: dict[str, dict[str, str]] = {}
    for shift in shifts:
        if not shift.day:
            continue
        that_day = _same_days(shift.day)
        matter = "|".join(re.escape(word) for word in sorted(shift.matter))
        for place, sentence in enumerate(sentences):
            known = "".join(sentences[max(0, place - 2):place])
            for time, start, end in clock_times(sentence):
                before = sentence[:start]
                named = matter and re.search(rf"(?:{matter}){_BESIDE}", before) and re.search(that_day, known + before)
                entry = re.search(rf"{_YEAR}{that_day}{_BESIDE}", before) and re.match(r"[；;。”』」]|到|$", sentence[end:])
                if time.exact and (named or entry) and not shift.fits(time):
                    slips.setdefault(sentence, shift.slip(sentence, time.text))
            day = re.search(f"{_YEAR}{that_day}", sentence)
            if day and (_RECORD.search(sentence) or (matter and re.search(matter, sentence))):
                for said, against in _away(sentence, day.end()):
                    if not shift.near(said, against):
                        slips.setdefault(sentence, shift.slip(sentence, said[0]))
    return list(slips.values())


# 三年八月十八，旧簿记早官历半个时辰: the entry of another year by its distance from the calendar.
_RECORD = re.compile(r"[历簿册]|记[着的有为]|抄")
_AWAY = re.compile(rf"(?P<way>早|晚|迟|提前|推迟)[^，。；！？“”]{{0,6}}?{_LENGTH.pattern}")
_FROM = re.compile(r"比([^，。；！？“”]{1,10}?)(?:早|晚|迟|提前|推迟)")
_OFFICIAL = re.compile(r"[官历]")


def _away(sentence: str, after: int) -> list[tuple[re.Match[str], bool]]:
    """Distances behind ``after``, and whether each is measured against the official time.

    比三年早一刻 measures against something else and is left out.
    """
    clocks = [(start, end) for _time, start, end in clock_times(sentence)]
    found = []
    for match in _AWAY.finditer(sentence, after):
        clause = sentence[max((sentence.rfind(mark, 0, match.start()) for mark in "，。；！？“”"), default=-1) + 1:match.end()]
        other = _FROM.search(clause)
        if any(start < match.end("unit") <= end for start, end in clocks) or (other and not _OFFICIAL.search(other[1])):
            continue
        found.append((match, bool(other or _OFFICIAL.search(match[0]))))
    return found
