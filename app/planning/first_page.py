"""The first and the last chapter of a volume: what a sheet has to begin with, and what it may not end on.

A sheet is laid out from its turning points, and what stands at both ends of
it falls out: how the lead came to be where he is, since the outline has told
it already, and which of two chapters on one day the volume closes with.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.story.crossing import crossing, waking

# What a chapter tells, without its place in the calendar.
_PLACE = ("number", "date")
EVENT_CHARS = 200


def opening_duty(project: dict[str, Any]) -> dict[str, str]:
    """How the lead came into the life he leads, for the first page of the book; empty when it lies behind him."""
    crossed = crossing(project)
    if not crossed:
        return {}
    return {
        "text": (
            f"全书第1章从{crossed['lead']}醒来、发觉自己成了{crossed['name']}写起：当场演给读者看，这一天别的事接在它后面"
            f"（作者原文：{crossed['line']}）"
        ),
        "opening": f"{crossed['lead']}醒来，发觉自己成了{crossed['name']}",
    }


def _opening(beats: list[dict[str, Any]], duties: Iterable[dict[str, str]]) -> dict[str, str] | None:
    """The duty of the first page when the first chapter does not do it."""
    if not beats or int(beats[0]["number"]) != 1 or waking(beats[0]):
        return None
    return next((duty for duty in duties if duty.get("opening")), None)


def _closing_turn(beats: list[dict[str, Any]], duties: Iterable[dict[str, str]], last: int) -> int | None:
    """Where the last turning point stands when chapters of the very same day come behind it, up to the end of the volume."""
    turns = [duty["code"] for duty in duties if duty["kind"] == "T"]
    place = next((order for order, item in enumerate(beats) if turns and turns[-1] in item["covers"]), None)
    if place is None or place == len(beats) - 1 or int(beats[-1]["number"]) != last:
        return None
    day = str(beats[place]["date"]).strip()
    return place if day and all(str(item["date"]).strip() == day for item in beats[place + 1:]) else None


def both_ends(beats: list[dict[str, Any]], duties: list[dict[str, str]], *, last: int, final: bool) -> list[str]:
    """What is wrong with the first and the last chapter, in words the planner can act on."""
    problems = []
    if duty := _opening(beats, duties):
        problems.append(f"第 1 章没有写主角是怎么到这里来的，写进它的 scene 和 event：{duty['text']}")
    if not final and (place := _closing_turn(beats, duties, last)) is not None:
        problems.append(
            f"第 {beats[place]['number']} 章和第 {last} 章是同一天，这一卷最后一条转折却在第 {beats[place]['number']} 章："
            f"把它放到第 {last} 章，那天先发生的事写进前面那一章"
        )
    return problems


def mend_both_ends(beats: list[dict[str, Any]], duties: list[dict[str, str]], *, last: int, final: bool) -> None:
    """The same by code: he wakes up in the first line, and the heavier chapter of the last day comes last."""
    if duty := _opening(beats, duties):
        beats[0]["event"] = f"{duty['opening']}；{beats[0]['event']}".rstrip("；")[:EVENT_CHARS]
    place = None if final else _closing_turn(beats, duties, last)
    if place is None:
        return
    told = [{key: value for key, value in item.items() if key not in _PLACE} for item in beats[place:]]
    for item, content in zip(beats[place:], [*told[1:], told[0]], strict=True):
        item.update(content)
