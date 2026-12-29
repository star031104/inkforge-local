"""The one who knows who he is sees him once more before the book closes.

In the twenty-fourth chapter the lead tells 钟四娘 what he has told nobody, and from then on she calls him by his own name when they
are alone.  In the plan of the last chapter he goes out of the town in a cangue, past the keeper of the tower, the boy and the man
he owes money; her it named once, as somebody the debt was not to go to.  Whoever read the plan had asked where the lead himself is
when the book closes and what becomes of the others, and nobody whether those two see each other again.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.story.cast import card_names, names_of
from app.story.lead_names import lead_of, narrated_name

LAST_MEETING = "最后一面"
# With her name in so many lines of the page she is there, and not only spoken of.
THERE = 2
# Something goes from one to the other: 把那截绳头塞进他手里, 交给他, 替他系在腕上.
_HANDED = re.compile(r"递|塞|接[过下]|(?:交|送|还|留|分|借)给|[放搁交系别揣披戴挂按压][^，。；]{0,10}(?:手里|手上|手心|掌心|怀里|衣襟|袖|腰|肩|腕|身上|包袱)")


# 报晚了，结我自己添: said between them before, and nobody else would know what it means.
_BETWEEN_THEM = re.compile(r"“[^“”]{4,}”")
# Her name opens the clause, or somebody turns to her; 债不转给她 only speaks of her.
_BEFORE_HER = r"(?:^|[，。；：、“”（）\s见对向跟和同与朝陪扶拉迎等遇])"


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
        f"{who}自己来，或者在{lead}要经过的地方等着；有一样就够：一两句只有他们两个人懂的话，或者前面写过的一样东西递到手里，临时捡来的不算。"
        f"话不说满，也不说给旁人听；不抢{lead}最后自己做的那件事。人来不了的，写{who}托人带来的那一样"
    )


def met(line: str, text: str) -> float:
    """How much of it stands in ``text``: whether the one the line is about is there."""
    who = line.partition("，")[2].partition("：")[0]
    return min(1.0, sum(who in part for part in text.split("\n")) / THERE) if who else 0.0


def only_business(project: dict[str, Any], index: int, scenes: Sequence[dict[str, str]]) -> str:
    """What is wrong with the last meeting as it is planned; ``""`` where something passes from one to the other.

    She stood in the street, he asked whether the old bond was in the file,
    she said it was and went home: the clerk of the court could have told him.
    The scene looked at is the one she is in: a debt that was not to go to her
    named her more often than the scene in which she came.
    """
    who = last_meeting(project, index).partition("，")[2].partition("：")[0]
    said = ["。".join(str(scene.get(key, "") or "") for key in ("choice", "outcome", "cost", "tells")) for scene in scenes]
    there = [len(re.findall(_BEFORE_HER + re.escape(who), text)) if who else 0 for text in said]
    if not any(there) or any(count and (_HANDED.search(text) or _BETWEEN_THEM.search(text)) for count, text in zip(there, said, strict=True)):
        return ""
    number = max(range(1, len(scenes) + 1), key=lambda place: (there[place - 1], place))
    return (
        f"第 {number} 场是{who}在这本书里的{LAST_MEETING}，写的只是“{str(scenes[number - 1].get('outcome', '') or '')[:80]}”："
        "问一句公事，答一句公事，换了谁来答都一样"
    )
