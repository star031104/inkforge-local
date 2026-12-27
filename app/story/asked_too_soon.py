"""Nobody asks about what he has not been told yet.

The plan had it in the right order: he says that he once checked a second time
and was late with it, and she asks why he had to.  The writer kept his story for
the answer, and she asked 为什么非再核一遍不可 of somebody who had not said a word
about it.  Every critic knew the plan, so none of them noticed.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.clauses import clauses, pairs, sentences, told

# So much of a clause of her question is her question; what he says is known by less.
ASKED = 0.75
_SPEECH = re.compile(r"“([^”]+)”|「([^」]+)」|『([^』]+)』")


def _speeches(draft: str) -> list[str]:
    return [next(part for part in match.groups() if part) for match in _SPEECH.finditer(draft)]


def _first(speeches: list[str], line: str, share: float) -> tuple[int, str]:
    """The place of the first speech that tells a clause of ``line``, and the sentence of it that does."""
    parts = clauses(line)
    for place, speech in enumerate(speeches):
        hits = [clause for clause in parts if told(clause, [pairs(speech)], share)]
        if hits:
            return place, max(sentences(speech), key=lambda sentence: max(len(clause & pairs(sentence)) for clause in hits))
    return -1, ""


def asked_too_soon(plan: Any, draft: str) -> list[dict[str, str]]:
    """``{"who", "to", "thing", "question", "telling"}`` for everything asked about before it was said, by what the plan has somebody say at last."""
    rows = plan.get("confided") if isinstance(plan, dict) and isinstance(plan.get("confided"), list) else []
    speeches, found = _speeches(draft), []
    for row in rows:
        if not isinstance(row, dict):
            continue
        for thing, question in (("what", "asks"), ("then", "then_asks")):
            if not (row.get(thing) and row.get(question)):
                continue
            said_at, telling = _first(speeches, str(row[thing]), share=0.6)
            asked_at, asking = _first(speeches, str(row[question]), ASKED)
            if 0 <= asked_at < said_at:
                found.append({
                    "who": str(row.get("who", "")), "to": str(row.get("to", "")), "thing": str(row[thing]), "question": asking, "telling": telling,
                })
    return found
