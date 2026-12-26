"""What a short book may not put off until its second volume.

A contract is made for one volume at a time, and it is easy to keep the best
for later.  One first volume of fifteen chapters copied old books, hid a wound
and waited for a debt.  The measuring the whole story stands on was forbidden
there, and the man who stands against the hero was not named once: the reader
would have met both in the middle of the book.  So the first volume is told
what it owes, and what is missing is asked for once more.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.planning.long_work import SHORT_BOOK, needed_work
from app.story.cast import names_of

# More people than this nobody can be made to care for in one volume.
MOST_PEOPLE = 8
ROLE_CHARS = 24
_FORBIDS = re.compile(r"不得|不能|不许|不可|不要|禁止|别让")
# 不得当众公布实测结果 keeps back what comes of it, not the work.
_OUTCOME = re.compile(r"公开|公布|当众|说[出破]|报[出给]|证实|写[成出]|得出|完成|[做测练守]完|告诉|交[给出]|结论|结果")
_CLAUSE = re.compile(r"[^，。；！？\n]+")


def _author(project: dict[str, Any]) -> str:
    return str(project.get("production_spec", "") or project.get("premise", "") or "")


def _short(volumes: int) -> bool:
    # A book of one volume has nothing to put anything off to.
    return 1 < volumes <= SHORT_BOOK


def _people(project: dict[str, Any]) -> list[dict[str, Any]]:
    """The cast without the lead: whoever has a card before the first chapter was named by the author or made for the story."""
    return [
        item for item in (project.get("characters") or [])[1:]
        if isinstance(item, dict) and item.get("active", True) and names_of(item) and str(item.get("importance", "supporting")) != "minor"
    ][:MOST_PEOPLE]


def _doers(project: dict[str, Any], bible: dict[str, Any]) -> list[dict[str, Any]]:
    """Who did what the book is to find out, as far as they have cards."""
    named = {str(line).split("：")[0].strip() for line in bible.get("reasons") or []}
    return [item for item in _people(project) if named & set(names_of(item))]


def _listed(people: Iterable[dict[str, Any]]) -> str:
    return "、".join(f"{names_of(item)[0]}（{str(item.get('role', ''))[:ROLE_CHARS]}）" for item in people)


def _says(done: str, text: str) -> bool:
    return any(done[at:at + 2] in text for at in range(max(1, len(done) - 1)))


def owed_text(project: dict[str, Any], bible: dict[str, Any], index: int, volumes: int) -> str:
    """The block for the request that plans volume ``index``; ``""`` where nothing is owed."""
    if not _short(volumes):
        return ""
    works = [sentence for _done, sentence in needed_work(_author(project))]
    if index:
        return "".join(
            f"\n【第一卷已经动手、还没有做完的事】\n{sentence}\n这一卷接着写做到什么地步、换了什么办法，不写成现在才开始。" for sentence in works
        )
    lines = [f"- 主角正面动手做这件事，到卷末得出头一个结果，哪怕是错的：{sentence}" for sentence in works]
    if doers := _doers(project, bible):
        lines.append(
            f"- 当面挡主角的不能只有讨债的、跑腿的。{_listed(doers)}这一卷就为他自己要保的东西先动手，和主角碰上；他瞒着的事不露出来"
        )
    if people := _people(project):
        lines.append(f"- 这几个人都露面，各有一件自己要办的事（作者写明以后才来的除外）：{_listed(people)}")
    return "\n【第一卷就要让读者看到的（不能整件留给后面的卷，也不能写成“不得发生”）】\n" + "\n".join(lines) if lines else ""


def owed_notes(
    project: dict[str, Any], bible: dict[str, Any], index: int, volumes: int, said: Iterable[Any],
    *, forbidden: Iterable[Any] = (), where: str, everybody: bool = False,
) -> list[str]:
    """What the first volume of a short book still leaves out of ``said``, and what it forbids itself to show."""
    if index or not _short(volumes):
        return []
    text, notes = "\n".join(str(part) for part in said), []
    for done, sentence in needed_work(_author(project)):
        if not _says(done, text):
            notes.append(
                f"{where}里没有写主角动手做这件事：“{sentence}”。读者翻开这本书就是来看它的，第一卷就要开始：写明从哪天做起、怎么做、"
                "到卷末得了什么数、还差在哪里"
            )
        notes += [
            f"must_avoid 里“{clause.strip()[:50]}”把作者写明要做的事挡在了第一卷外面，去掉这半句；要留到后面的是它最后的结果"
            for line in forbidden for clause in _CLAUSE.findall(str(line))
            if _FORBIDS.search(clause) and _says(done, clause) and not _OUTCOME.search(clause)
        ]
    missing = [item for item in (_people(project) if everybody else _doers(project, bible)) if not any(name in text for name in names_of(item))]
    if missing:
        notes.append(
            f"{where}里一次也没有写到：{_listed(missing)}。读者要在平常的场面里先认得他们：每人给一件他自己要办、会碰上主角的事，"
            "是谁先动手、拿什么逼对方写清楚；瞒着的事不露出来"
        )
    return notes
