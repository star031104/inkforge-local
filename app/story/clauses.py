"""Whether one text tells what another one tells, clause by clause, in words of its own."""
from __future__ import annotations

import re
from collections.abc import Iterable

from app.story.evidence import split_draft_units

# A clause of so many characters says something by itself, and so much of it in another sentence is told there.
CLAUSE, TOLD = 5, 0.6
_APART = re.compile(r"[^\u3400-\u9fff0-9A-Za-z]+")


def pairs(text: str) -> set[str]:
    """Every two neighbouring characters, punctuation left out."""
    packed = _APART.sub("", text)
    return {packed[place:place + 2] for place in range(len(packed) - 1)}


def clauses(text: str) -> list[set[str]]:
    """The clauses that say something by themselves, as ``pairs``."""
    return [pairs(piece) for piece in _APART.split(text) if len(piece) >= CLAUSE]


def sentences(text: str) -> list[str]:
    """The sentences of ``text`` in order."""
    return [sentence for _id, _start, sentence in split_draft_units(text)]


def told(clause: set[str], said: Iterable[set[str]], share: float = TOLD) -> bool:
    """Whether one of the texts in ``said``, as ``pairs``, tells the clause."""
    return any(len(clause & text) >= share * len(clause) for text in said)
