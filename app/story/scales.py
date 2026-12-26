"""The measures a book keeps to, held as a world entry of their own.

``app.planning.scales`` writes the entry before the first chapter is planned;
whoever plans, writes or checks a chapter reads the same lines.
"""
from __future__ import annotations

from typing import Any

from app.story.calendar import find_dates
from app.story.daily import beside, day_by_day, on_the_day
from app.story.sums import work_sums

SOURCE = "scales"
TITLE = "尺度（全书照此换算）"
# Knowing what the writer reckons with is not the same as having measured it.
UNKNOWN = "这是写作时换算用的底：人物没有量过、问过的，不能张口就说出来；做一件活要多久，写的是熟手平常的快慢，带伤、手生、返工的照情形多算。"


def scales_entry(project: dict[str, Any]) -> dict[str, Any] | None:
    return next((
        item for item in project.get("world_entries", []) or [] if isinstance(item, dict) and item.get("source") == SOURCE
    ), None)


def _known_days(project: dict[str, Any]) -> list[str]:
    """The days the author has named, and the first one of the plan."""
    planning = project.get("planning", {})
    named = [
        *(item.get("date") for item in planning.get("fixed_dates") or [] if isinstance(item, dict)),
        *(volume.get("time_span") for volume in (planning.get("volumes") or [])[:1] if isinstance(volume, dict)),
    ]
    return [text[start:end] for text in map(str, named) for day, start, end in find_dates(text)[:1] if day.exact]


def render_scales(project: dict[str, Any], *, days: bool = False) -> str:
    """The table as it stands in the world book; ``""`` when there is none or the author has switched it off.

    ``days`` adds what moves with the calendar, worked out from the first day to the last, and what a debt comes to in work.
    """
    entry = scales_entry(project)
    text = str(entry.get("content", "") or "").strip() if entry and entry.get("enabled", True) is not False else ""
    counted = "\n".join(part for part in (*work_sums(project, text), day_by_day(text, _known_days(project))) if part) if text and days else ""
    return f"{text}\n程序照这张表推算好的（直接用，不要另算）：\n{counted}" if counted else text


def scales_today(project: dict[str, Any], today: str) -> str:
    """What the hours and gaps that move with the days come to on the day of one chapter."""
    return on_the_day(render_scales(project), today)


def scales_beside(project: dict[str, Any], today: str) -> str:
    """The same for the day before and the day after."""
    return beside(render_scales(project), today)
