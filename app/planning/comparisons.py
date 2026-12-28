"""The comparisons an author states: 早来一个多时辰, 晚了二十分钟, 一个结是一条命.

One such line turned around spoils the book.  They are found in the author's
text, and recognised again in what a model has written about them.
"""
from __future__ import annotations

import re
from itertools import count
from typing import Any

from app.planning.validation import _chinese_bigrams

MAX_WANTED = 4
# How much of an author's clause a line must repeat to stand for it.
COVERED = 0.5
# A shorter sentence may well come twice.
SAID_AGAIN = 6
SENTENCES = re.compile(r"[^。！？；\n]+[。！？；]?")
ENDS = "。！？；"
_CLAUSE = re.compile(r"[^，。！？；：\n]+")
NUMERALS = "\\d零一二两三四五六七八九十百千半几多整"
# 真正的大潮会早来一个多时辰, 晚了二十分钟, 一个结是一条命: turned around, they spoil the book.
_DIRECTION = re.compile(
    r"(?:真正|实际|其实)[^，。！？；：\n]{0,12}?(?P<real>早|晚|多|少|高|低|先|后)"
    rf"|(?P<time>早|晚|提前|推迟)(?:来|到|了|出)?[{NUMERALS}]"
    r"|比[^，。！？；：\n]{1,14}?(?P<than>早|晚|多|少|高|低|大|小|长|短)"
    r"|一个[^，。！？；：\n]{1,4}就?是(?P<each>一[条个户年天人])"
)
# 迟报二十分钟 says the same as 晚了二十分钟.
_SAME_WAY = (("早", "提前"), ("晚", "迟", "推迟"))


def with_sentences(text: Any, wanted: dict[int, str]) -> str:
    """The text with some of its sentences, counted from one, written anew in one go.

    One after another they miss: a rewrite with a semicolon in it makes two
    sentences of one, every later number points one sentence too far on, and
    what stood there is gone.
    """
    counted = count(1)

    def one(found: re.Match[str]) -> str:
        sentence, end = wanted.get(next(counted)), found[0].strip()[-1:]
        if sentence is None:
            return found[0]
        return sentence if sentence[-1:] in ENDS or end not in ENDS else sentence + end

    return said_once(SENTENCES.sub(one, str(text or ""))) if wanted else str(text or "")


def said_once(text: str) -> str:
    """The text without a sentence that only says again what the one beside it says.

    Two readings, one after the other, put 话到“那碗药”便停住，未说全 behind the same line: the first addition had become a line of
    its own, and the second reader was shown the line before it.
    """
    kept: list[str] = []
    for sentence in SENTENCES.findall(text):
        core, before = sentence.strip().rstrip(ENDS), kept[-1].strip().rstrip(ENDS) if kept else ""
        if len(core) >= SAID_AGAIN and core in before:
            # The end of the later one stands: …；缘由本卷不揭。
            kept[-1] = kept[-1].rstrip().rstrip(ENDS) + sentence.strip()[len(core):]
            continue
        if len(before) >= SAID_AGAIN and before in core:
            kept.pop()
        kept.append(sentence)
    return "".join(kept) if len(kept) < len(SENTENCES.findall(text)) else text


def same_way(direction: str) -> tuple[str, ...]:
    """The words that say the same as ``direction``."""
    return next((words for words in _SAME_WAY if direction in words), (direction,))


def direction_lines(author: str) -> list[tuple[str, str, str]]:
    """``(sentence, clause, direction)`` for the comparisons the author states."""
    found = []
    for sentence in SENTENCES.findall(author):
        for clause in _CLAUSE.findall(sentence):
            if match := _DIRECTION.search(clause):
                word = next(value for value in match.groupdict().values() if value)
                found.append((sentence.strip(), clause.strip(), word))
    return found


def stands_for(line: str, clause: str, direction: str) -> bool:
    """Whether a line says what the author's clause says, the same way round."""
    wanted = _chinese_bigrams(clause)
    return any(word in line for word in same_way(direction)) and len(wanted & _chinese_bigrams(line)) >= COVERED * len(wanted)


def closing_words(project: dict[str, Any]) -> set[str]:
    """The words of the author's last fixed day, the one everything runs towards."""
    fixed = project.get("planning", {}).get("fixed_dates", [])
    return _chinese_bigrams(str(fixed[-1].get("event", ""))) if fixed else set()


def wanted_lines(project: dict[str, Any], author: str) -> list[tuple[str, str, str]]:
    """The author's comparisons a book must not turn around, those of its last fixed day first."""
    day = closing_words(project)
    lines = {clause: (sentence, clause, word) for sentence, clause, word in direction_lines(author)}
    return sorted(lines.values(), key=lambda row: not day & _chinese_bigrams(row[1]))[:MAX_WANTED]
