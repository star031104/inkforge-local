"""The one who knows who he is sees him once more before the book closes.

In the twenty-fourth chapter the lead tells 钟四娘 what he has told nobody, and from then on she calls him by his own name when they
are alone.  In the plan of the last chapter he goes out of the town in a cangue, past the keeper of the tower, the boy and the man
he owes money; her it named once, as somebody the debt was not to go to.  Whoever read the plan had asked where the lead himself is
when the book closes and what becomes of the others, and nobody whether those two see each other again.
"""
from __future__ import annotations

from typing import Any

from app.story.cast import card_names, names_of
from app.story.lead_names import lead_of, narrated_name

LAST_MEETING = "最后一面"
# With her name in so many lines of the page she is there, and not only spoken of.
THERE = 2


def whom_he_told(project: dict[str, Any], index: int) -> tuple[str, int]:
    """``(name, chapter)`` of the first one the lead has told what he had kept back about himself; ``("", 0)`` where nobody was."""
    known = set(card_names(project).values())
    return next((
        (str(row["to"]), number)
        for number, chapter in enumerate(project.get("chapters", [])[:index], start=1)
        for row in (chapter.get("plan") or {}).get("confided") or []
        if isinstance(row, dict) and row.get("lead") and row.get("own", True) and row.get("to") in known
    ), ("", 0))


def last_meeting(project: dict[str, Any], index: int) -> str:
    """The line for the planner of the book's last chapter; ``""`` for every other, and where nobody knows more of him than all do."""
    target = int(project.get("narrative", {}).get("target_chapters", 0) or 0)
    if not target or index + 1 != target:
        return ""
    who, number = whom_he_told(project, index)
    if not who:
        return ""
    lead = narrated_name(project, index) or next(iter(names_of(lead_of(project))), "")
    return (
        f"{LAST_MEETING}，{who}：{lead}没有对人说过的那件事，头一个说给了{who}（第{number}章）。合上书以前，两个人再照一回面："
        f"{who}自己来，或者在{lead}要经过的地方等着；一两句话、一样递到手里的东西就够，东西从前面写过的里头来。"
        f"话不说满，也不说给旁人听；不抢{lead}最后自己做的那件事。人来不了的，写{who}托人带来的那一样"
    )


def met(line: str, text: str) -> float:
    """How much of it stands in ``text``: whether the one the line is about is there."""
    who = line.partition("，")[2].partition("：")[0]
    return min(1.0, sum(who in part for part in text.split("\n")) / THERE) if who else 0.0
