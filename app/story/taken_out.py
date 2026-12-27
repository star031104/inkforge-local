"""What was taken out of a chapter on request stays out.

The review of a volume wanted a memory gone that broke into a quarrel, and the
editor took it out.  The plan of the chapter went on asking for it, the critic
found it missing, and the next editor put it back two pages earlier, in the
middle of somebody else's accounts, where it was worse; and since the old words
were gone, the entry was ticked off.

So what has left a chapter is kept with it.  Whoever works on the chapter reads
that it is not missing, the tasks of the plan that ask for it say so, and the
list is ticked off only when it has not come back in other words.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

from app.story.evidence import split_draft_units

# A clause of so many characters says something by itself, and so much of it in another sentence is told there.
CLAUSE, TOLD = 5, 0.6
# So many of its clauses told by somebody else: he speaks of the same matter.
SAME_MATTER = 2
KEPT, KEPT_CHARS = 6, 300
_APART = re.compile(r"[^\u3400-\u9fff0-9A-Za-z]+")


def _pairs(text: str) -> set[str]:
    packed = _APART.sub("", text)
    return {packed[place:place + 2] for place in range(len(packed) - 1)}


def _clauses(text: str) -> list[set[str]]:
    return [_pairs(piece) for piece in _APART.split(text) if len(piece) >= CLAUSE]


def _sentences(text: str) -> list[str]:
    return [sentence for _id, _start, sentence in split_draft_units(text)]


def _told(clause: set[str], said: Iterable[set[str]]) -> bool:
    return any(len(clause & sentence) >= TOLD * len(clause) for sentence in said)


def what_left(was: Iterable[str], draft: str) -> str:
    """The sentences of ``was`` whose matter ``draft`` tells nowhere any more; empty when a second telling went."""
    said = [_pairs(sentence) for sentence in _sentences(draft)]
    gone = []
    for sentence in (sentence for text in was for sentence in _sentences(text)):
        clauses = _clauses(sentence)
        if clauses and 2 * sum(not _told(clause, said) for clause in clauses) > len(clauses):
            gone.append(sentence)
    return "".join(gone)[:KEPT_CHARS]


def speaks_of(text: str, passage: str) -> bool:
    """Whether ``text`` tells what ``passage`` told, in words of its own."""
    clauses, said = _clauses(passage), [_pairs(sentence) for sentence in _sentences(text)]
    return bool(clauses) and sum(_told(clause, said) for clause in clauses) >= min(SAME_MATTER, len(clauses))


def came_back(was: Iterable[str], draft: str, final: str) -> str:
    """The sentence of ``final`` that tells again what had left ``draft``, or nothing."""
    passage = what_left(was, draft)
    fresh = [sentence for sentence in _sentences(final) if sentence not in draft]
    if not passage or not speaks_of("\n".join(fresh), passage):
        return ""
    clauses = _clauses(passage)
    return max(fresh, key=lambda sentence: sum(_told(clause, [_pairs(sentence)]) for clause in clauses))
