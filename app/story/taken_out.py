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

from collections.abc import Iterable

from app.story.clauses import clauses, pairs, sentences, told

# So many of its clauses told by somebody else: he speaks of the same matter.
SAME_MATTER = 2
KEPT, KEPT_CHARS = 6, 300


def what_left(was: Iterable[str], draft: str) -> str:
    """The sentences of ``was`` whose matter ``draft`` tells nowhere any more; empty when a second telling went."""
    said = [pairs(sentence) for sentence in sentences(draft)]
    gone = []
    for sentence in (sentence for text in was for sentence in sentences(text)):
        parts = clauses(sentence)
        if parts and 2 * sum(not told(clause, said) for clause in parts) > len(parts):
            gone.append(sentence)
    return "".join(gone)[:KEPT_CHARS]


def speaks_of(text: str, passage: str) -> bool:
    """Whether ``text`` tells what ``passage`` told, in words of its own."""
    parts, said = clauses(passage), [pairs(sentence) for sentence in sentences(text)]
    return bool(parts) and sum(told(clause, said) for clause in parts) >= min(SAME_MATTER, len(parts))


def came_back(was: Iterable[str], draft: str, final: str) -> str:
    """The sentence of ``final`` that tells again what had left ``draft``, or nothing."""
    passage = what_left(was, draft)
    fresh = [sentence for sentence in sentences(final) if sentence not in draft]
    if not passage or not speaks_of("\n".join(fresh), passage):
        return ""
    parts = clauses(passage)
    return max(fresh, key=lambda sentence: sum(told(clause, [pairs(sentence)]) for clause in parts))
