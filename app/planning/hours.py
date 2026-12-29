"""A word to the writer of a scene about something that comes at another hour every day.

The table has the lamp up at 子时三刻 that night.  The plan says 傍晚至夜, the
chapter opens in the dusk, the lamp goes up a page later, and four hours are
gone: the hour stands in a table far above, the dusk in the first line, and
no critic reads the two together.

Whoever checks the plan is told as well, before anything is written.  入夜后，
守住这一回涨潮的线香 on a day whose tide had come at 未时七刻 made the writer
keep a stick that burns for half an hour alight from the afternoon to the
lamps, and no correction could put that right.
"""
from __future__ import annotations

import re
from typing import Any

from app.planning.scenes import staged_text
from app.planning.validation import _chinese_bigrams
from app.story.calendar import parse_story_dates
from app.story.clock import clock_times
from app.story.daily import DAY, clock_label, hours_on
from app.story.matters import chapter_day
from app.story.scales import render_scales

_LIGHT = {
    "子": "半夜", "丑": "后半夜", "寅": "天亮以前", "卯": "天亮前后", "辰": "早上", "巳": "上午",
    "午": "中午", "未": "午后", "申": "下午", "酉": "傍晚", "戌": "天黑以后", "亥": "夜深了",
}

# What a scene calls its time of the day, and from which hour to which that can be; a night ends on the next day.
_PARTS = tuple((re.compile(words), start * 60, end * 60) for words, start, end in (
    (r"凌晨|拂晓|黎明|天[没不未]亮|天亮[之以]?前|后半夜|[四五]更", 0, 7),
    (r"清早|清晨|早晨|早上|[大一]早|天[刚蒙一]*亮(?![之以]?前)", 4, 10),
    (r"白天|白日|日间", 5, 19),
    (r"上午|午前|近午", 7, 13),
    (r"正午|中午|晌午|当午", 10, 14),
    (r"午后|下午|过午|后半晌", 12, 18),
    (r"傍晚|黄昏|日落|日头落|掌灯|上灯|擦黑|天黑[之以]?前", 16, 20),
    (r"入夜|天[一刚]?黑(?![之以]?前)|初更|[一二]更", 18, 23),
    (r"半夜|深夜|夜深|子夜|三更", 22, 28),
    (r"(?<![半深子入后])夜(?![深半])|晚上|当晚|晚间|今晚", 18, 30),
))
# A clock time in a plan is meant roughly.
_ROUGHLY = 60


def light_at(minute: int) -> str:
    """What the sky looks like at this minute of the day."""
    return _LIGHT[clock_label(minute % DAY)[0]]


def _day(project: dict[str, Any], index: int, scene: dict[str, str]) -> str:
    """The day the scene names itself, or the chapter's."""
    own = scene.get("when", "")
    dates = parse_story_dates(own)
    return own if dates and dates[0].exact else chapter_day(project, index)


def hour_note(project: dict[str, Any], index: int, scene: dict[str, str]) -> str:
    """At what hour of this day the thing the scene is about comes, and what the sky looks like then."""
    words = _chinese_bigrams(staged_text(scene))
    said = []
    for what, minutes in hours_on(render_scales(project), _day(project, index, scene)):
        # One word of its name is enough: the note says for itself when it does not apply.
        if words & _chinese_bigrams(what):
            labels = [clock_label(minute) for minute in minutes]
            said.append(f"“{what}”在{'、'.join(f'{label}（{_LIGHT[label[0]]}）' for label in labels)}")
    return (
        f"照尺度表，这一天{'；'.join(said)}。这一场写到它当场发生，就是那个时刻前后，天色也要对得上；"
        "从更早的时候写起，要让读者看出中间等了多久、这段时间他在做什么。人物没有量过，就只写天色，不报这个时刻。"
    ) if said else ""


def stretch_of(when: str) -> tuple[int, int] | None:
    """From when to when a scene can last, in minutes from midnight, or ``None`` when it does not say."""
    parts = [(start, end) for words, start, end in _PARTS if words.search(when)]
    parts += [(time.start - _ROUGHLY, time.end + _ROUGHLY) for time, _start, _end in clock_times(when)]
    return (min(start for start, _end in parts), max(end for _start, end in parts)) if parts else None


def missed_hours(project: dict[str, Any], index: int, plan: dict[str, Any]) -> list[str]:
    """Scenes laid out around a thing that does not come at that time of this day."""
    table, notes = render_scales(project), []
    for number, scene in enumerate(plan.get("scenes") or [], start=1):
        stretch = stretch_of(str(scene.get("when", "") or "")) if isinstance(scene, dict) else None
        if stretch is None:
            continue
        words = _chinese_bigrams(staged_text(scene))
        for what, minutes in hours_on(table, _day(project, index, scene)):
            if not words & _chinese_bigrams(what) or any(
                stretch[0] <= minute + turn <= stretch[1] for minute in minutes for turn in (-DAY, 0, DAY)
            ):
                continue
            labels = "、".join(f"{label}（{_LIGHT[label[0]]}）" for label in map(clock_label, minutes))
            notes.append(
                f"第{number}场写在“{scene['when']}”，照尺度表这一天的{what}在{labels}，碰不上。这一场要是当场等它、听它、量它，"
                "就改到碰得上的时候，或者改成那以后做得成的事；只是说起它、翻从前的记录，不用改"
            )
    return notes
