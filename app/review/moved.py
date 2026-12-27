"""A sentence that was moved left one place and came to another: both of it, or neither.

He shut the door behind the ears of the guard and then told her who he was.
The door had to be shut earlier, before he named the hour; so the sentence was
taken out there and put in here.  What was put in did not go with the page of
the book lying open, and that place alone went back to what it had been.  In
the end nobody shut the door at all, and he told her with the door open.
"""
from __future__ import annotations

from difflib import SequenceMatcher

from app.story.evidence import split_draft_units

# So much of the sentence that was taken out stands in what was put in, in runs of so many characters.
MOVED, RUN = 0.6, 4
# 他没有答 is found on every page.
LEAST = 8

# What a change replaced, and what it put there.
Pair = tuple[str, str]


def _packed(text: str) -> str:
    return "".join(text.split())


def _share(sentence: str, text: str) -> float:
    blocks = SequenceMatcher(None, sentence, _packed(text), autojunk=False).get_matching_blocks()
    return sum(block.size for block in blocks if block.size >= RUN) / len(sentence)


def moved(source: Pair, target: Pair) -> str:
    """The sentence that the change ``source`` took out and the change ``target`` put in; empty when there is none."""
    for _id, _start, sentence in split_draft_units(source[0]):
        words = _packed(sentence)
        if len(words) >= LEAST and _share(words, source[1]) < MOVED and _share(words, target[0]) < MOVED <= _share(words, target[1]):
            return sentence.strip()
    return ""


def go_together(changes: list[Pair], chosen: set[int]) -> set[int]:
    """``chosen`` with the other end of every sentence that one of them moved."""
    together = set(chosen)
    waiting = list(chosen)
    while waiting:
        one = waiting.pop()
        for other in range(len(changes)):
            if other not in together and (moved(changes[one], changes[other]) or moved(changes[other], changes[one])):
                together.add(other)
                waiting.append(other)
    return together
