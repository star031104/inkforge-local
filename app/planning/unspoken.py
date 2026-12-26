"""What somebody who knows more about the lead than he says lets slip when the two first meet.

The keeper of the tower had seen the lead being pushed off it.  Three weeks
later the man stood before him alive, and he asked for the register he had
brought: neither the plan nor the page gave him so much as a look.  A reader
who learns the truth near the end and turns back to that evening finds
nothing.  Whoever hides something about the lead shows one thing at their first
meeting that can be seen or heard, and the page does not say why.

The planner knows the secret and chooses the sign; the writer is given the
sign alone.
"""
from __future__ import annotations

import re
from typing import Any

from app.planning.reader_tasks import FIRST_MEETING, met_before
from app.planning.validation import _chinese_bigrams
from app.story.cast import named_in, names_of, on_stage
from app.story.lead_names import lead_of, narrated_name

AT_MOST = 2
SIGN_CHARS = 120
# Pairs of characters a sign may share with the secret, names left aside: with more it tells it.
TELLS = 4
_SENTENCE = re.compile(r"[^。；;\n]+")


def _hidden(person: dict[str, Any], lead: list[str]) -> str:
    """The first sentence of what he keeps to himself that is about the lead."""
    return next((
        sentence.strip() for sentence in _SENTENCE.findall(str(person.get("secrets", "") or ""))
        if any(name in sentence for name in lead)
    ), "")


def _first_meetings(project: dict[str, Any], index: int) -> list[tuple[dict[str, Any], str]]:
    """``(person, what he hides)`` for everybody the reader has not yet seen before the lead."""
    own = names_of(lead_of(project))
    met = met_before(project, index)
    return [
        (person, hidden) for person in project.get("characters", []) or []
        if (names := names_of(person)) and person.get("active", True) and names[0] != own[0] and names[0] not in met
        and (hidden := _hidden(person, own))
    ] if own else []


def meeting_note(project: dict[str, Any], index: int, planned: str) -> str:
    """For the planner of chapter ``index + 1``: who of those it names has something to hide from the lead."""
    people = [(person["name"], hidden) for person, hidden in _first_meetings(project, index) if named_in(person, planned)]
    if not people:
        return ""
    lead = narrated_name(project, index) or names_of(lead_of(project))[0]
    return (
        f"【心里有一件和{lead}有关的事没有说、书里头一次和他碰面的人】\n"
        + "\n".join(f"- {name}：{hidden[:SIGN_CHARS]}" for name, hidden in people)
        + "\n这一章里真有他们碰面的场次，JSON 里就多写一项 \"unspoken\"：[\"名字：见到他的那一下露出来的一点；在场的人当成了什么缘故\"]，"
        "一人一条，每条不超过60字。露出来的是看得见、听得见的一个动作、半句话，或者一句该问没问的话，要和他瞒着的那件事对得上；"
        "不写他心里怎么想，不说破，也不写成谁都看得出有鬼。他在这一章里说的话、拦人的理由，也要合得上他知道的这件事，不能像头一回听说这个人。"
    )


def _sign(who: list[str], hidden: str, answers: Any, lead: list[str]) -> str:
    """What the planner chose for him, unless it gives the secret away."""
    def plain(text: str) -> set[str]:
        for name in sorted({*who, *lead}, key=len, reverse=True):
            text = text.replace(name, "|")
        return _chinese_bigrams(text)

    for answer in answers if isinstance(answers, list) else []:
        name, _colon, sign = str(answer or "").strip().partition("：")
        sign = sign.strip(" 。；")[:SIGN_CHARS]
        if name.strip() in who and len(sign) >= 6 and len(plain(sign) & plain(hidden)) < TELLS:
            return sign
    return ""


def unspoken_lines(project: dict[str, Any], index: int, plan: dict[str, Any], answers: Any) -> list[str]:
    """One line of the contract for each of them who comes on stage together with the lead in this plan."""
    own = names_of(lead_of(project))
    stage = on_stage(project, {"plan": plan})
    if not own or own[0] not in stage:
        return []
    lead = narrated_name(project, index) or own[0]
    return [
        f"{person['name']}{FIRST_MEETING}{lead}碰面，心里有一件和他有关的事没有说："
        + (_sign(names_of(person), hidden, answers, own) or "见到他的那一下，手上或者话上有一点看得见的不一样，在场的人当成了别的缘故")
        + "（只写看得见、听得见的，不说缘故）"
        for person, hidden in _first_meetings(project, index) if person["name"] in stage
    ][:AT_MOST]
