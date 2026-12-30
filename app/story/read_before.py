"""Sentences of narration the reader has read before, in an earlier chapter and in nearly the same words.

六年前他也守着一个数，想再核一遍，晚了二十分钟，老梁没撤下来 stood in five chapters of a book, and a reader wrote that by the
third time it no longer hurt.  The clerk came in four times with the same uncut calendars under his arm, and the guard laid
his leg across the same half of the door.  Every chapter had been proof-read, by itself, and there the sentence was good.

Of 1 839 sentences of narration in that book forty-two had stood in an earlier chapter.  In two novels people wrote it was
one of 1 378 and four of 1 074, one of these the words such a chapter always closes with.

Only what the narrator says is looked at.  A line somebody speaks for the second time is often the best of the book, and what
stands in a document stands there whenever it is read out.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from functools import lru_cache
from typing import NamedTuple

from app.story.calendar import find_dates

SPOKEN = re.compile(r"“[^”\n]*”?|「[^」\n]*」?|『[^』\n]*』?|\"[^\"\n]*\"?")
_DIGIT = "〇零一二两三四五六七八九十百千万亿\\d"
# 一眼, 一声 and 半天 count nothing; 一百一十八个 does, and so does an hour with its quarters.
FIGURE = re.compile(
    rf"[子丑寅卯辰巳午未申酉戌亥]时(?:初刻|正刻|[初正末]|[{_DIGIT}]刻)?"
    rf"|(?:[二两三四五六七八九十百千万\d][{_DIGIT}.:：]*|一[{_DIGIT}]+)[\u3400-\u9fff]"
)
_SENTENCE = re.compile(r"[^。！？!?\n“]+")
_WORDS = re.compile(r"[^\u3400-\u9fff0-9A-Za-z]+")
_CHARACTERS = re.compile(r"[^\u3400-\u9fff]+")
# A sentence of so many characters; so much of the shorter one stands in the other, and so many pairs of it are neither a
# name nor a day nor a figure: those have to be told again.
SHORTEST, SHARE, OWN = 12, 0.6, 7
# Two that are nearly the same have so many characters in a row in common somewhere.
RUN = 5
# Nobody remembers the wording of a chapter that lies further back.
BACK = 40


class Before(NamedTuple):
    """A sentence of a text, where it stands in it, and the same one as an earlier chapter had it."""

    chapter: int
    said: str
    place: int
    now: str
    share: float


class _Told(NamedTuple):
    place: int
    text: str
    words: str
    pairs: frozenset[str]
    own: frozenset[str]


def _pairs(text: str) -> frozenset[str]:
    return frozenset(text[place:place + 2] for place in range(len(text) - 1))


def _bare(text: str, names: Sequence[str]) -> str:
    for _date, start, end in find_dates(text):
        text = text[:start] + "　" * (end - start) + text[end:]
    text = FIGURE.sub("　", text)
    for name in names:
        text = text.replace(name, "　")
    return text


@lru_cache(maxsize=1024)
def _narration(text: str, names: tuple[str, ...]) -> tuple[_Told, ...]:
    """The sentences the narrator says; what he puts before and behind a speech is one by itself."""
    rows = []
    for match in _SENTENCE.finditer(SPOKEN.sub(lambda speech: "“" * len(speech[0]), text)):
        if len(words := _WORDS.sub("", match[0])) >= SHORTEST:
            lead = len(match[0]) - len(match[0].lstrip())
            own = frozenset().union(*map(_pairs, _CHARACTERS.split(_bare(match[0], names))))
            rows.append(_Told(match.start() + lead, match[0].strip(), words, _pairs(words), own))
    return tuple(rows)


def read_before_in(texts: Sequence[str], names: Iterable[str] = (), first: int = 1) -> dict[int, list[Before]]:
    """For every chapter from number ``first`` on that has any: its sentences which stood in one of the chapters before it."""
    people = tuple(sorted({name for name in names if name}, key=lambda name: (-len(name), name)))
    met: dict[str, list[tuple[int, _Told]]] = defaultdict(list)
    found: dict[int, list[Before]] = {}
    for number, text in enumerate(texts, start=1):
        rows = _narration(str(text or ""), people)
        for row in rows if number >= first else ():
            near = {
                (chapter, other.place): other for start in range(len(row.words) - RUN + 1)
                for chapter, other in met.get(row.words[start:start + RUN], ()) if number - chapter <= BACK
            }
            shares = {key: len(row.pairs & other.pairs) / min(len(row.pairs), len(other.pairs)) for key, other in near.items()}
            same = max((key for key in near if len(row.own & near[key].own) >= OWN), key=lambda key: (shares[key], key), default=None)
            if same and shares[same] >= SHARE:
                found.setdefault(number, []).append(Before(same[0], near[same].text, row.place, row.text, shares[same]))
        for row in rows:
            for start in range(len(row.words) - RUN + 1):
                met[row.words[start:start + RUN]].append((number, row))
    return found


def read_before(text: str, earlier: Sequence[str], names: Iterable[str] = ()) -> list[Before]:
    """The sentences of ``text`` which stood in one of the chapters before it, in the order of the text."""
    skipped = max(0, len(earlier) - BACK)
    rows = read_before_in([*earlier[skipped:], text], names, len(earlier) - skipped + 1)
    return [row._replace(chapter=row.chapter + skipped) for found in rows.values() for row in found]
