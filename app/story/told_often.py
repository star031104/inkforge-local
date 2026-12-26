"""What a chapter tells the reader again and again.

A scene with nothing new in it reports what the scenes before it reported:
which pages are missing, who carried the register off, how the sum came out.
The same run of words standing in one sentence after another gives that away.
A thing that is only named often, a lamp or a rope, comes in ever new sentences
and leaves no such trace.
"""
from __future__ import annotations

import re
from collections import defaultdict

SHORT = 5
# This many characters word for word are a statement: twice is once too often.
LONG = 8
# A chapter with this many of them goes in circles.  Good chapters have three or fewer.
IN_CIRCLES = 6
CIRCLING = "原地打转"
_SENTENCES = re.compile(r"[。！？!?\n]+")
_WORDS = re.compile(r"[^\u3400-\u9fff0-9]+")
_CLAUSES = re.compile(r"[，。！？!?；：、…—“”‘’\n]+")
# 八月十八 or 定波四年八月十七: a day has to be named each time.
_ONE_DAY = re.compile(r"(?:.{0,4}年)?[正冬腊〇一二三四五六七八九十0-9]{0,3}月(?:初|廿)?[〇一二三四五六七八九十0-9]{0,3}[日夜]?")


def _pairs(text: str) -> set[str]:
    return {text[place:place + 2] for place in range(len(text) - 1)}


def told_often(text: str) -> list[str]:
    """Runs of words that stand in three sentences, or eight characters long in two; the most frequent first."""
    sentences = [words for part in _SENTENCES.split(text) if len(words := _WORDS.sub("", part)) >= SHORT]
    where: dict[str, set[int]] = defaultdict(set)
    for number, words in enumerate(sentences):
        for place in range(len(words) - SHORT + 1):
            where[words[place:place + SHORT]].add(number)
    runs: dict[str, int] = {}
    for words in sentences:
        place = 0
        while place + SHORT <= len(words):
            end, shared = place + SHORT, where[words[place:place + SHORT]]
            while end < len(words) and len(shared & where[words[end - SHORT + 1:end + 1]]) > 1:
                shared, end = shared & where[words[end - SHORT + 1:end + 1]], end + 1
            if len(shared) > 2 or (len(shared) > 1 and end - place >= LONG):
                runs[words[place:end]] = len(shared)
                place = end - SHORT + 1
            place += 1
    found: list[str] = []
    for run in sorted((run for run in runs if not _ONE_DAY.fullmatch(run)), key=lambda item: (-runs[item], -len(item))):
        # A piece of a run that is listed already, or the same run with another end.
        if not any(run in other or len(_pairs(run) & _pairs(other)) >= 0.6 * len(_pairs(run)) for other in found):
            found.append(run)
    return found


def clauses_with(text: str, runs: list[str]) -> list[str]:
    """Each run as the shortest clause it stands in, because a run may begin and end in the middle of a phrase."""
    clauses = [(_WORDS.sub("", clause), clause.strip()) for clause in _CLAUSES.split(text)]
    found: list[str] = []
    for run in runs:
        whole = min((clause for words, clause in clauses if run in words), key=len, default=run)
        if not any(whole in other or other in whole for other in found):
            found.append(whole)
    return found


def sentences_with(text: str, runs: list[str]) -> list[str]:
    """The sentences these runs stand in, in the order of the text."""
    return [
        part.strip() for part in re.findall(r"[^。！？!?\n]+[。！？!?]?", text)
        if any(run in _WORDS.sub("", part) for run in runs)
    ]
