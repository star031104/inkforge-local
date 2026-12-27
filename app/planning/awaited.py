"""The day a book has been running towards gets a scene with room for it.

八月十八 had been counted down to for twenty-four chapters, and three thousand people had just been sent off the dyke for
it: 水头不高，撞在石脚上闷响一声.  The plan told what came of it, 只冲走祭器, and whoever wrote the scene took that for
its measure.
"""
from __future__ import annotations

import re
from typing import Any

from app.planning.scenes import normalize_scenes
from app.planning.validation import _chinese_bigrams
from app.story.calendar import gap_days, parse_story_dates

# So many chapters after the book first speaks of the day, the reader has been waiting for it.
WAITED = 5
# With fewer words of the event in it, a scene of that day is not the one it comes in.
FEWEST_WORDS = 3
_PAYOFF = re.compile(r"[：:]\s*(?:payoff|回收)\s*[+＋—–\-：:]*\s*(?P<deed>\S.*)$", re.IGNORECASE)
_MONTH_ON = re.compile(r"[^年]*月.*")


def _on(when: str, day: str, before: list[Any]) -> tuple[bool, list[Any]]:
    """Whether a scene falls on ``day``; one that names no day is on that of the scene before it."""
    dates = parse_story_dates(when) or before
    fixed = parse_story_dates(day)
    return bool(fixed) and any(gap_days(date, fixed[0]) == 0 for date in dates), dates


def falls_on(project: dict[str, Any], index: int, scenes: list[dict[str, str]], date: str) -> list[int]:
    """The numbers of the scenes of chapter ``index`` that fall on ``date``."""
    chapters = project.get("chapters") or []
    dates = parse_story_dates(chapters[index].get("story_date", "") if index < len(chapters) and isinstance(chapters[index], dict) else "")
    there = []
    for number, scene in enumerate(scenes, start=1):
        on, dates = _on(scene["when"], date, dates)
        there += [number] if on else []
    return there


def awaited(project: dict[str, Any], index: int, plan: dict[str, Any], *, loosely: bool = False) -> dict[str, Any]:
    """``{"scene", "since", "date", "event", "deed"}`` where one of the author's fixed days comes in chapter ``index``; else ``{}``.

    ``since`` is the chapter that first speaks of the day, ``deed`` what the plan says of an answer it brings.  Where its coming
    has been worked out (``arrival.py``), that is its scene, and in the chapters after that one nobody waits for it any more.
    ``loosely`` names the likeliest scene of the day however few words it shares with the event, for somebody who will look at it.
    """
    def coming(chapter_plan: Any) -> dict[str, Any]:
        row = chapter_plan.get("arrival") if isinstance(chapter_plan, dict) else {}
        return row if isinstance(row, dict) else {}

    settled = coming(plan)
    chapters, scenes = project.get("chapters") or [], normalize_scenes(plan.get("scenes"))
    for item in (project.get("planning") or {}).get("fixed_dates") or []:
        date, event = (str(item.get(key, "") or "").strip() for key in ("date", "event")) if isinstance(item, dict) else ("", "")
        named = found[0] if (found := _MONTH_ON.search(date)) else date
        since = next((number for number, chapter in enumerate(chapters[:index], start=1) if named and named in str(chapter.get("content", "") or "")), 0)
        if not event or not since or index + 1 - since < WAITED or any(coming(chapter.get("plan")).get("date") == date for chapter in chapters[:index]):
            continue
        there = falls_on(project, index, scenes, date)
        words = _chinese_bigrams(f"{date}，{event}")
        # The day may stand in the question alone: 八月十八大潮究竟何时到？：payoff + 潮头午时初刻到.
        deeds = [(str(action), found["deed"].strip()) for action in plan.get("thread_actions") or [] if (found := _PAYOFF.search(str(action)))]
        whole, deed = max(deeds, key=lambda pair: len(words & _chinese_bigrams(pair[0])), default=("", ""))
        deed = deed if words & _chinese_bigrams(whole) else ""
        words |= _chinese_bigrams(deed)

        def shares(number: int, words: set[str] = words) -> int:
            return len(words & _chinese_bigrams("；".join(scenes[number - 1][key] for key in ("choice", "outcome", "by"))))

        best = max(there, key=lambda number: (shares(number), number), default=0)
        if settled.get("date") == date and settled.get("scene") in range(1, len(scenes) + 1):
            best = settled["scene"]
        elif best and shares(best) < FEWEST_WORDS and not loosely:
            best = 0
        if best:
            return {"scene": best, "since": since, "date": date, "event": event, "deed": deed}
    return {}


def awaited_note(day: dict[str, Any], number: int) -> str:
    """A word to the writer of the scene in which the day comes."""
    return (
        f"读者从第 {day['since']} 章起就在等{day['date']}（{day['event']}），这一场它来了" + (f"：{day['deed'].rstrip('。')}" if day["deed"] else "") + "。"
        "这一下要写足，不能两三句带过：先有来的动静，再到跟前；来的是什么阵势，写看得见、听得见的，一样一样有先有后；"
        "它撞上了什么、带走了什么，原先在那里的人和东西怎么样了。"
        "计划里写的“只坏了什么、没伤着谁”是事后点出来的结果，不是说它来得轻：它来得越重，前面担的那些才越值得。"
    ) if day.get("scene") == number else ""
