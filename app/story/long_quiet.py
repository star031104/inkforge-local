"""What was asked about somebody long ago comes up on the day he opens his mouth.

崔守拙为何准宋九明晚自己上台挂灯？ the second chapter asked.  Every planner after
it was shown how long the question had rested, and for sixteen chapters each of
them had something more urgent.  In the twenty-sixth the keeper says at last
what he saw that night: half a sentence more, and whoever has kept the question
since May has his answer.  So it is not the length of time that brings it up
again, but the one it is about: the chapter in which he speaks up is the one for
it, and in the last three of the book any in which he appears.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.cast import card_names, names_of
from app.story.lead_names import lead_of
from app.story.memory import thread_lifecycle

LONG_ASKED = "早先问过的"
# So many chapters without a word about it, and nobody but the reader remembers.
QUIET = 8
LAST_CHAPTERS = 3
AT_ONCE = 2
# Asked for twice and not written, it is left to the check at the end of the book.
ASKED_AT_MOST = 2
_ASKS = re.compile(r"为何|为什么|为啥|怎么会|凭什么|图什么|想(?:干|做)什么|是何|什么(?:打算|用意|缘故)|[？?]$")
_OPENS_UP = r"[^。；！？\n]{0,16}?(?:说出|说破|说明|讲出|道出|开口|坦白|承认|认下|交底|吐露|告诉|供出|招认|松口|作证|亲口)"


def _route_text(route: dict[str, Any]) -> str:
    kept = route.get("must_keep") if isinstance(route.get("must_keep"), list) else []
    return "\n".join(str(line) for line in (*(route.get(key) or "" for key in ("goal", "conflict", "turning_point", "ending_hook", "reader_learns")), *kept))


def turn_to_answer(project: dict[str, Any], index: int, route: dict[str, Any] | None) -> str:
    """The line for the planner of a chapter in which an old question can be answered in passing; ``""`` for most of them."""
    text, names = _route_text(route or {}), card_names(project)
    folded = text.casefold()
    target = int(project.get("narrative", {}).get("target_chapters", 0) or 0)
    last = target > 0 and index + 1 > target - LAST_CHAPTERS
    before = [line for chapter in project.get("chapters", [])[:index] for line in ((chapter.get("plan") or {}).get("owed") or []) if isinstance(line, str)]
    lead = next(iter(names_of(lead_of(project))), "")
    rested: dict[str, list[tuple[int, int, str]]] = {}
    for thread in project.get("memory", {}).get("plot_threads", []) or []:
        title = str(thread.get("title", "") or "").strip() if isinstance(thread, dict) else ""
        if not _ASKS.search(title) or sum(title in line for line in before) >= ASKED_AT_MOST:
            continue
        life = thread_lifecycle(project, thread, index)
        if life["status"] in {"closed", "deferred"} or life["due_chapter"] or life["dormancy"] < QUIET:
            continue
        about = min((alias for alias in names if alias in title.casefold()), key=title.casefold().index, default="")
        who = names.get(about, "")
        if not who or who == lead:
            continue
        called = [alias for alias, name in names.items() if name == who and alias in folded]
        if any(re.search(re.escape(alias) + _OPENS_UP, folded) for alias in called) or last and called:
            rested.setdefault(who, []).append((life["created_chapter"], life["dormancy"], title))
    if not rested:
        return ""
    who = max(rested, key=lambda name: max(gap for _number, gap, _title in rested[name]))
    asked = sorted(rested[who])[:AT_ONCE]
    return (
        f"{LONG_ASKED}，" + "".join(f"“{title}”" for _number, _gap, title in asked)
        + f"：第{'、'.join(map(str, dict.fromkeys(number for number, _gap, _title in asked)))}章问起，隔了{min(gap for _number, gap, _title in asked)}章没有再提。"
        f"{who}这一章在场，借他要说的话、要做的事带出答案（当时为什么、后来怎样），一两句就够；答案从前面写过的事里来，不另开一场，不添新的旧事"
    )
