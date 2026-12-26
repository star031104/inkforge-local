"""A word to the writer of a scene about something that comes at another hour every day.

The table has the lamp up at 子时三刻 that night.  The plan says 傍晚至夜, the
chapter opens in the dusk, the lamp goes up a page later, and four hours are
gone: the hour stands in a table far above, the dusk in the first line, and
no critic reads the two together.
"""
from __future__ import annotations

from typing import Any

from app.planning.scenes import staged_text
from app.planning.validation import _chinese_bigrams
from app.story.calendar import parse_story_dates
from app.story.daily import clock_label, hours_on
from app.story.matters import chapter_day
from app.story.scales import render_scales

_LIGHT = {
    "子": "半夜", "丑": "后半夜", "寅": "天亮以前", "卯": "天亮前后", "辰": "早上", "巳": "上午",
    "午": "中午", "未": "午后", "申": "下午", "酉": "傍晚", "戌": "天黑以后", "亥": "夜深了",
}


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
