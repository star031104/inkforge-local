"""How a chapter stops, and whom the last one of the book is about.

Four chapters in a row stopped on somebody's words, and three of them on a
guard who asks a question through the door.  Each is a good last line; the
reader hears the third one coming.  And the last chapter of the book was about
who stands surety for the lead's debt, because that came first in the plan of
its day.  The lead straightened a lamp in half a sentence.
"""
from __future__ import annotations

import re
from typing import Any

LAST_CHAPTER = (
    "这是全书最后一章：写出结局和人物付出的代价，不再开新的悬念。goal、conflict、turning_point、ending_hook 都写主角自己：他最后在哪里，"
    "谁不让他从容，他亲手做了什么，自己拿定了什么主意；别人的去处各带一句，写进 must_keep，不当这一章的主要事件"
)
IN_A_ROW = 2
QUIET = (
    "【收尾】前两章都收在一句话上。这一章的 ending_hook 不再收在谁说的话、谁问的话上：收在主角自己做的一件事，一样东西变了样子，"
    "或者他没有说出口的主意上；地方和人也换一换。"
)
_SPOKEN = re.compile(r"[“「『][^”」』]{2,}[”」』][^“「『，。；]{0,6}$|[：:][^：:。；]{2,}$|[？?][”」』]?$")
_CLAUSE = re.compile(r"[^，、；;。：:！？\n]+")


def ends_on_words(route: dict[str, Any]) -> bool:
    """Whether the last thing in the chapter is somebody's line."""
    return bool(_SPOKEN.search(str(route.get("ending_hook", "") or "").strip().rstrip("。")))


def ending_wish(routes: list[dict[str, Any]]) -> str:
    """What to ask of the next route when the chapters in front of it stop alike; ``""`` when they do not."""
    last = routes[-IN_A_ROW:]
    return QUIET if len(last) == IN_A_ROW and all(ends_on_words(route) for route in last) else ""


def check_last_chapter(route: dict[str, Any], names: list[str]) -> None:
    """Raises when the turn of the last chapter is not the lead's own doing."""
    turn = str(route.get("turning_point", "") or "")
    if names and not any(clause.strip().startswith(tuple(names)) for clause in _CLAUSE.findall(turn)):
        raise ValueError(
            f"全书最后一章的转折写的是别人（{turn[:40]}），不是主角：goal、conflict、turning_point 换成主角自己最后做的那件事和拿定的主意，别人的去处写进 must_keep"
        )
