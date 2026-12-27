"""Which day 昨夜 is, scene by scene, in a chapter that runs over more than one day.

A chapter is dated by the day its main matter happens: the fourteenth.  The one
before it had ended on the twelfth, so planner, writer and critics were all told
that 昨夜 is the thirteenth.  The plan opened on the evening of the thirteenth,
with a guard who asked who had been talking in the room 昨夜, and he was right.
The check of the plan made 前夜 of it, and three readings of the page let it
stand, because they had been told the same thing.  A scene counts its yesterdays
from its own day.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.bare_days import days_named
from app.story.calendar import days_between, later_day
from app.story.day_count import day_names

_NEXT_DAY = re.compile(r"^(?:次日|翌日|第二[天日]|隔[天日]|转天)")


def scene_days(plan: Any, today: Any) -> list[list[str]]:
    """The days every scene of ``plan`` is set on: read off its 时候, or carried on from the scene before it."""
    days: list[list[str]] = []
    for scene in (plan.get("scenes") or []) if isinstance(plan, dict) else []:
        when = str(scene.get("when", "") or "").strip() if isinstance(scene, dict) else ""
        before = days[-1][-1] if days else str(today or "")
        days.append(days_named(when) or [(later_day(before, 1) if days and _NEXT_DAY.match(when) else "") or before])
    return days


def names_in_scenes(plan: Any, today: Any, before: Any, chapter: str) -> list[tuple[str, list[int], str]]:
    """``(day, its scenes, what 昨夜 means on it)``; empty when every scene is set on the chapter's own day."""
    rows: list[tuple[str, list[int]]] = []
    for number, days in enumerate(scene_days(plan, today), start=1):
        for day in days:
            row = next((row for row in rows if days_between(row[0], day) == 0), None)
            if row is None:
                rows.append((day, [number]))
            elif number not in row[1]:
                row[1].append(number)
    if all(days_between(day, today) in (0, None) for day, _numbers in rows):
        return []
    named = [(day, numbers, day_names(day, before, chapter, near=True)) for day, numbers in rows]
    return [row for row in named if row[2]]


def scenes_line(rows: list[tuple[str, list[int], str]]) -> str:
    return "这一章不在同一天里，“昨天”“昨夜”照那一场的日子算：" + "".join(
        f"\n- 第{'、'.join(map(str, numbers))}场在{day}：{said}" for day, numbers, said in rows
    )
