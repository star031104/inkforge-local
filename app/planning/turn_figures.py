"""What a chapter counts differently by now, in the turning point it carries.

Fifteen ledgers a month cannot be copied at two days each.  Asked how, the
author gave the chapter five in all of its lines, and the later chapter that
settles accounts as well.  The turning point above them went on asking for
fifteen.  A route is planned from both, and whoever goes over the finished
volume holds the text against the older one.
"""
from __future__ import annotations

import re
from typing import Any

_DIGIT = r"\d一二两三四五六七八九十百千万零廿卅"
_COUNT = re.compile(rf"([{_DIGIT}]{{1,9}})([\u4e00-\u9fff])")
# The day of a chapter and the hours of its table are settled by other steps.
_TIMES = "年月日初旬时刻更章卷"
LINES = ("scene", "event", "gain", "reader_learns")


def _counts(text: str) -> dict[str, str]:
    """``{十五册: 册}`` for every number of things in a text."""
    return {match[0]: match[2] for match in _COUNT.finditer(text) if match[2] not in _TIMES}


def _said(item: dict[str, Any]) -> str:
    return "。".join(str(item.get(key, "") or "") for key in LINES)


def _beside(text: str, figure: str) -> set[tuple[str, str]]:
    """The two characters in front of a figure and the two behind it, wherever it stands."""
    places = [match.start() for match in re.finditer(rf"(?<![{_DIGIT}]){re.escape(figure)}", text)]
    return {
        pair for place in places
        for pair in (("in front", text[max(0, place - 2):place]), ("behind", text[place + len(figure):place + len(figure) + 2])) if len(pair[1]) == 2
    }


def _changed(turn: str, was: str, now: str) -> list[tuple[str, str]]:
    """``(old, new)`` for the figures of a turning point that its chapter gives differently now.

    Only where one number of a kind has given way to one other in the same
    surroundings: with two of them nobody can say which stands for which.
    """
    old, new = _counts(was), _counts(now)
    gone = [(said, unit) for said, unit in _counts(turn).items() if said in old and said not in new]
    found = []
    for said, unit in gone:
        come = [other for other, kind in new.items() if kind == unit and other not in old]
        if len(come) == 1 and sum(kind == unit for _figure, kind in gone) == 1 and _beside(was, said) & _beside(now, come[0]):
            found.append((said, come[0]))
    return found


def follow_figures(
    project: dict[str, Any], volume: dict[str, Any], before: list[dict[str, Any]], after: list[dict[str, Any]], duties: list[dict[str, str]]
) -> list[str]:
    """Brings the turning points of a volume, and the outline that repeats them, into line with its chapters; returns the notes."""
    was = {int(item["number"]): _said(item) for item in before}
    master, notes = project.get("planning", {}).get("master", {}), []
    for duty in duties:
        chapter = next((item for item in after if duty["code"] in item.get("covers", [])), None) if duty["kind"] == "T" else None
        if chapter is None:
            continue
        number, old = int(chapter["number"]), duty["text"]
        for said, new in _changed(old, was.get(number, ""), _said(chapter)):
            duty["text"] = re.sub(rf"(?<![{_DIGIT}]){re.escape(said)}", new, duty["text"])
            notes.append(f"第 {number} 章的“{said}”改成了“{new}”，大纲里写着它的那条转折一起改了")
        if duty["text"] != old:
            volume["turning_points"] = [duty["text"] if item == old else item for item in volume.get("turning_points", [])]
            for holder, key in ((project, "outline"), (master, "full_outline")):
                if old in str(holder.get(key, "") or ""):
                    holder[key] = holder[key].replace(old, duty["text"])
    return notes
