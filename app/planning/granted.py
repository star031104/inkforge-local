"""What one scene of a chapter has granted is not held back in the next.

At the end of the first scene of a day in court the judge has the cupboard opened and the old deed fetched, 命书吏开抄目柜取旧契.  In
the second, an hour later, rope and deed have to wait until the verdict is written, 绳结旧契仍得压后, and three of the six moves went
into it.  It stood in both plans made for that day.  The check holds the lines of a plan against each other and had nothing against
either: whether one line takes back another is what a small model does not see.

So the program looks for a clause that holds something back, for an earlier result of the same chapter that gives it, and for a word
which both name and which is nobody's name.  Whoever has taken it back in between may hold it.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

from app.story.clauses import pairs

_CLAUSES = re.compile(r"[，。；：]")
_KEEPS = re.compile(
    r"[压押]后|往后[放压推]|再说|先不|不[准许让给开取放]|不肯[^，。；]{0,3}[给开取放交让]|等[^，。；]{1,10}[再才]|待[^，。；]{1,6}再|扣[着下住]"
)
_GIVES = re.compile(
    r"(?:命|叫|准|令|许|让|答应|同意|点头|改口)[^，。；]{0,12}?[取开拆数念查放给交还]|当[堂众场面][^，。；]{0,4}[取开拆数念查放给交还]|[取开拆放交还]出?了"
)
_NOT_SO = re.compile("[不没未]")
# These say how, when and to whom, and two sentences that share them need not speak of one thing.
_LITTLE = set("的了着过不也又再就还在是有把被给和与跟到去来上下里外出入这那他她它一二三四五六七八九十个只要说人当堂众场面先后命叫让准令许开取拆数念查放交")


def _named(clause: str, persons: Iterable[str]) -> set[str]:
    """The pairs of characters in it that may name a thing."""
    whose = {pair for name in persons for pair in pairs(name)}
    return {pair for pair in pairs(clause) if pair not in whose and not set(pair) & _LITTLE}


def granted_before(text: str, results: list[str], persons: Iterable[str]) -> tuple[str, int, str]:
    """``(clause, scene, result)`` where ``text`` holds back what one of the earlier ``results`` gives; ``("", 0, "")`` otherwise."""
    persons = [*persons]
    for clause in _CLAUSES.split(text):
        things = _named(clause, persons) if _KEEPS.search(clause) else set()
        for place in range(len(results), 0, -1):
            parts = [part for part in _CLAUSES.split(results[place - 1]) if things & pairs(part)]
            if any(_KEEPS.search(part) for part in parts):
                break
            if given := next((part for part in parts if _GIVES.search(part) and not _NOT_SO.search(part)), ""):
                return clause.strip(), place, given.strip()
    return "", 0, ""
