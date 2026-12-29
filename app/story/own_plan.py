"""The plan an author has made or changed himself is the one the chapter is written from.

He can stop the writing before a chapter, say on the page what he wants of it
and have it planned, or change a line of the plan and keep it.  When he let
the director go on, the chapter was planned anew, and what he had wanted was
gone without a word about it.
"""
from __future__ import annotations

from typing import Any

# Put into the plan by the page: ``after`` how many chapters before it were written then, ``edited``, ``wish``.
MARK = "by_author"
WISH_CHARS = 2000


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
