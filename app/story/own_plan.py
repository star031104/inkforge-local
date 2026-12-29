"""The plan an author has made or changed himself is the one the chapter is written from.

He can stop the writing before a chapter, say on the page what he wants of it
and have it planned, or change a line of the plan and keep it.  When he let
the director go on, the chapter was planned anew, and what he had wanted was
gone without a word about it.
"""
from __future__ import annotations

import re
from typing import Any

# Put into the plan by the page: ``after`` how many chapters before it were written then, ``edited``, ``wish``.
MARK = "by_author"
WISH_CHARS = 2000
WISH_LINES, WISH_LINE, FEWEST_CHARS, HEADING = 6, 240, 4, 16
# What the director puts before the wish when he hands it on, and what the page and he say when there is none.
SAID_BY_HIM = "作者对这一章的要求："
_NOT_HIS = ("自动导演模式", "严格执行本章计划", "严格承接正文最后一句")
# Numbers, and words that say where and how: they name nothing.
_PLAIN = frozenset("零一二两三四五六七八九十百千万半第初的了在是把被他她它我你您这那哪个没不有到从和跟与就也都还着过上下里中来去出进回说叫让给对向为以及而但再又很更最只要")


def _mark(chapter: dict[str, Any]) -> dict[str, Any]:
    plan = chapter.get("plan")
    mark = plan.get(MARK) if isinstance(plan, dict) else None
    return mark if isinstance(mark, dict) else {}


def stands(project: dict[str, Any], index: int) -> bool:
    """Whether the chapter is to be written from the plan it has.

    What he changed by hand counts whenever he did it.  What he only had
    planned counts when nothing was written in between; from an earlier one
    his wish is taken along.
    """
    chapter = project["chapters"][index]
    mark = _mark(chapter)
    if not mark or chapter.get("plan_stale") or str(chapter.get("content", "") or "").strip() or not str(chapter["plan"].get("goal", "") or "").strip():
        return False
    return bool(mark.get("edited")) or mark.get("after") == index


def changed_by_hand(chapter: dict[str, Any]) -> bool:
    """Whether its plan has lines of his own: what he decided for a chapter is not planned over for him."""
    return bool(_mark(chapter).get("edited"))


def wish_of(chapter: dict[str, Any]) -> str:
    """What the author asked for when he had the chapter planned."""
    return str(_mark(chapter).get("wish", "") or "").strip()[:WISH_CHARS]


def with_his_wish(plan: dict[str, Any], chapter: dict[str, Any]) -> dict[str, Any]:
    """A new plan that still knows what he asked for, should it have to be made once more."""
    return {**plan, MARK: {"wish": wish}} if (wish := wish_of(chapter)) else plan


def said_of(project: dict[str, Any], index: int) -> str:
    """The line for the list of events."""
    mark = _mark(project["chapters"][index])
    after = mark.get("after")
    since = index - after if isinstance(after, int) and 0 <= after < index else 0
    return (
        f"第 {index + 1} 章：照你{'改过' if mark.get('edited') else '自己排'}的计划写，不重排"
        + (f"（改的时候前面写到第 {after} 章，后来又写了 {since} 章，写完留意一下接不接得上）" if since else "")
    )


def his_words(instruction: str) -> str:
    """What of an instruction for the planner the author himself has said."""
    said = str(instruction or "").strip()
    if SAID_BY_HIM in said:
        return said.partition(SAID_BY_HIM)[2].strip()
    return "" if said.startswith(_NOT_HIS) else said


def wish_lines(chapter: dict[str, Any]) -> list[str]:
    """What he asked for, one thing to a line; the words above a list are not one of them."""
    lines = [line.strip() for line in wish_of(chapter).splitlines()]
    return [line[:WISH_LINE] for line in lines if len(line) >= FEWEST_CHARS and not (len(line) <= HEADING and line[-1] in "：:")][:WISH_LINES]


def naming_pairs(text: str) -> set[str]:
    return {
        run[at:at + 2] for run in re.findall(r"[\u3400-\u9fff]+", str(text or "")) for at in range(len(run) - 1)
        if not _PLAIN & set(run[at:at + 2])
    }


def naming_chars(text: str) -> set[str]:
    """The characters of ``text`` that are neither a number nor say where and how."""
    return set(re.findall(r"[\u3400-\u9fff]", str(text or ""))) - _PLAIN


def names_in_wish(wish: str, before: str, after: str) -> set[str]:
    """What the author has asked for by name and a rewritten line no longer has.

    He wanted the white lamp hung up again at the end of the book.  The check
    of the plan found a lamp that was broken, and took his out of every line.
    """
    return (naming_pairs(before) - naming_pairs(after)) & naming_pairs(wish) if wish else set()
