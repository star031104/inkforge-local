"""A thing that is done over a while, step by step: what may stand in one of its steps, whatever the thing is.

Asked to work out how something goes on, a model gives names nobody in the book has, figures nobody has heard, and the same step
in other words twice.  ``underway`` (something somebody does while others quarrel) and ``penalty`` (what is done to somebody at
last) both hold their steps to this.
"""
from __future__ import annotations

import re
from typing import Any

from app.llm.json_schemas import object_schema
from app.planning.amounts import figures
from app.story.cast import in_full
from app.story.clauses import pairs

FEWEST, MOST = 3, 5
DOES_CHARS, BACK_CHARS = (8, 90), 60
# So much of a step is in another one: it is no step of its own.
SAME = 0.6
# A speech of this length that stands on a page the reader has had is heard for the second time.
HEARD = 6
_QUOTED = re.compile(r"“([^”]+)”")
# 第四十三个: how far it has come is the plan's own reckoning.
_PLACE_IN_ORDER = re.compile(r"第[零〇一二两三四五六七八九十百千\d]+\w?")
_TEXT = {"type": "string"}


def step_schema(*more: tuple[str, dict[str, Any]]) -> dict[str, Any]:
    """The steps as a list; ``more`` are fields of one kind of step, put first and wanted of each."""
    return {"type": "array", "items": object_schema(
        {**dict(more), "does": _TEXT, "back": _TEXT, "names": {"type": "array", "items": _TEXT}}, [*(name for name, _kind in more), "does"],
    )}


def share(one: str, other: str) -> float:
    """How much of the shorter of two lines stands in the other."""
    left, right = pairs(one), pairs(other)
    return len(left & right) / min(len(left), len(right)) if left and right else 0.0


def as_step(project: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    """``{"does", "back", "names"}`` of what the model has given for one step."""
    names = item.get("names") if isinstance(item.get("names"), list) else []
    return {
        **{key: in_full(project, str(item.get(key, "") or "").strip().strip("。；;")) for key in ("does", "back")},
        "names": [name for value in names if (name := str(value or "").strip())],
    }


def opening(step: dict[str, Any]) -> str:
    return str(step["does"])[:24]


def step_faults(steps: list[dict[str, Any]], known: str, page: str = "") -> list[str]:
    """What is wrong with any of them by itself; ``known`` is all the model was given, ``page`` one the reader has read."""
    faults = [] if FEWEST <= len(steps) <= MOST else [f"steps 要 {FEWEST} 到 {MOST} 步，现在 {len(steps)} 步"]
    for place, step in enumerate(steps):
        said, start = f"{step['does']}。{step['back']}", opening(step)
        if not DOES_CHARS[0] <= len(step["does"]) <= DOES_CHARS[1] or len(step["back"]) > BACK_CHARS:
            faults.append(f"“{start}”：does 写 20 到 60 字，back 写 10 到 40 字")
        if strange := next((name for name in step["names"] if name not in known and not _PLACE_IN_ORDER.fullmatch(name)), ""):
            faults.append(f"“{start}”里的“{strange}”资料里没有：人名、数目不要自己添，写看得见的样子")
        elif figure := next((found for found in figures(_PLACE_IN_ORDER.sub("", said)) if found not in known), ""):
            faults.append(f"“{start}”里的“{figure}”资料里没有，数目不要自己添")
        if any(share(step["does"], other["does"]) >= SAME for other in steps[:place]):
            faults.append(f"“{start}”把前面一步又做了一遍，往下走一步")
        if heard := next((words for words in _QUOTED.findall(said) if len(words) >= HEARD and words.strip("。！？") in page), ""):
            faults.append(f"“{heard}”前文那一回已经说过，这一回要往前走一步")
    return faults
