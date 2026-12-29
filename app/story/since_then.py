"""What the chapters have written of a thing after the last change that was put on record for it.

The record of a thing is made once, by whoever settles a chapter, and stays until somebody makes another.  The rope of a lamp was
handed to the keeper in the eighteenth chapter; in the nineteenth the boy stood at the top of the steps with it, and twelve chapters
later the record had it still in the keeper's hands.  And what is broken or lost is one thing, not its kind.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

GONE = {"lost", "destroyed"}
LONGEST_QUOTE = 44
# 另取一盏红灯点上, 换了一把锁, 新打的一口刀, 新据: another of its kind is at hand.
_FETCHED = "取拿点换找买借领打做备置抄写糊扎开挂配添寻挑捡抽摸搬"
_ANOTHER = re.compile(rf"(?:另外?|又|再|重新?)(?=[{_FETCHED}])|换[了上过成一]|新(?=的|[{_FETCHED}]|[一两几]?[把盏支枝张本件口条只册根块])|(?P<new>新)")
# So many characters behind the word the thing itself is named, and behind a bare 新 at once.
REACH, AT_ONCE = 12, 2
# 帕子, 石头: what says the thing stands before these.  盏, 张, 页 count things as well as naming them.
_ENDINGS, _COUNTS = "子儿头", "盏张页册本把只条根块枚支封件片口卷份"
_HANDLES = re.compile(r"[抱拿攥握捏揣掏摸捧托拎夹塞搁放收系缠挂背扛接递取抽按掖解披戴套捡拾拽扯牵举端]")
_SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?")
_CLAUSE = re.compile(r"[^，；：。！？!?“”\n]+")


def _pages(project: dict[str, Any], first: int, last: int) -> list[tuple[int, str]]:
    chapters = project.get("chapters", [])
    return [(number, str(chapters[number - 1].get("content", "") or "")) for number in range(max(1, first), min(last, len(chapters)) + 1)]


def _quoted(sentence: str, at: int, onward: bool = False) -> str:
    """The clause at ``at`` with as many of its neighbours as a line has room for, ``onward`` only of those behind it."""
    clauses = [(found.start(), found.end()) for found in _CLAUSE.finditer(sentence)]
    here = next((place for place, (start, end) in enumerate(clauses) if start <= at < end), None)
    if here is None:
        return sentence.strip()[:LONGEST_QUOTE]
    first = last = here
    while True:
        wider = [
            (one, two) for one, two in ((first, last + 1), (first - 1, last))
            if one >= (here if onward else 0) and two < len(clauses) and clauses[two][1] - clauses[one][0] <= LONGEST_QUOTE
        ]
        if not wider:
            break
        first, last = wider[0]
    return sentence[clauses[first][0]:clauses[last][1]].strip(" “”，；：")[:LONGEST_QUOTE]


def written_since(project: dict[str, Any], state: dict[str, Any], current_index: int, head: str) -> tuple[int, str] | None:
    """``(chapter, its words)`` for the last time a chapter after the record has named the thing."""
    if len(head) < 2:
        return None
    for number, text in reversed(_pages(project, int(state.get("chapter_number", 0) or 0) + 1, current_index)):
        if (at := text.rfind(head)) >= 0:
            sentence = next(found for found in _SENTENCE.finditer(text) if found.start() <= at < found.end())
            return number, _quoted(sentence[0], at - sentence.start())
    return None


def _called(head: str) -> set[str]:
    """The characters that name the kind: 灯 and 盏 of 灯盏, 匙 of 钥匙, 帕 of 帕子."""
    core = head.rstrip(_ENDINGS) or head
    return set(core[-2:] if core[-1] in _COUNTS else core[-1:])


def another_in(text: str, head: str, start: int = 0) -> str:
    """The words with which ``text`` takes up another of the kind, from ``start`` on; ``""`` where it does not."""
    kind = _called(head)
    for sentence in _SENTENCE.finditer(text, start):
        for found in _ANOTHER.finditer(sentence[0]):
            behind = sentence[0][found.end():found.end() + (AT_ONCE if found["new"] else REACH)]
            if kind & set(re.split(r"[，；。：“”]", behind)[0]):
                return _quoted(sentence[0], found.start(), onward=True)
    return ""


def another_since(project: dict[str, Any], state: dict[str, Any], current_index: int, head: str) -> tuple[int, str] | None:
    """``(chapter, its words)`` where another of the kind was taken up after this one was broken or lost."""
    number = int(state.get("chapter_number", 0) or 0)
    for page, text in _pages(project, number, current_index):
        # In the chapter itself only what comes after it.
        start = max(0, text.find(str(state.get("evidence", "") or "")[:20])) if page == number else 0
        if words := another_in(text, head, start):
            return page, words
    return None


def handled_by(words: str, head: str, people: Iterable[str]) -> str:
    """Whoever of ``people`` has the thing in his hands in ``words``: 小满抱着缰绳, and not 小满想起那根缰绳."""
    clause = next((part for part in _CLAUSE.findall(words) if head in part), "")
    return next((person for person in people if person in clause and _HANDLES.search(clause)), "")
