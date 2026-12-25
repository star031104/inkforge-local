"""What the reader should be reminded of: premise, danger, deadline.

A long book drifts into its current errand, and ten chapters can pass without
a word about who the hero really is or what is coming.  The story bible names
a few anchors with the words that mark them on the page.  An anchor that has
been quiet for a while is handed to the planner and the writer as something to
bring back in a line or two; it never blocks a chapter.
"""
from __future__ import annotations

from typing import Any

STALE_AFTER = 3
MAX_REMINDERS = 2


def _names(project: dict[str, Any]) -> set[str]:
    return {
        str(item.get("name", "")).strip() for item in project.get("characters", []) if isinstance(item, dict)
    }


def quiet_anchors(project: dict[str, Any], index: int) -> list[dict[str, Any]]:
    """Anchors off the page for ``STALE_AFTER`` chapters before chapter ``index``.

    ``last_chapter`` is 0 for one the prose has never mentioned; those come
    first, then the ones quiet for longest.
    """
    if index <= 0:
        return []
    names = _names(project)
    chapters = project.get("chapters", [])[:index]
    quiet = []
    for anchor in project.get("planning", {}).get("master", {}).get("reader_anchors", []):
        # A name on stage in every chapter says nothing about the anchor.
        words = [word for word in anchor["words"] if word not in names]
        if not words:
            continue
        last = max(
            (number for number, chapter in enumerate(chapters, start=1)
             if any(word in str(chapter.get("content", "")) for word in words)),
            default=0,
        )
        if last == 0 or index - last >= STALE_AFTER:
            quiet.append({"text": anchor["text"], "last_chapter": last})
    return sorted(quiet, key=lambda item: item["last_chapter"])


def reminders(project: dict[str, Any], index: int) -> list[str]:
    return [item["text"] for item in quiet_anchors(project, index)[:MAX_REMINDERS]]


def render_quiet_anchors(project: dict[str, Any], index: int) -> str:
    return "\n".join(
        f"- {item['text']}（" + (f"第{item['last_chapter']}章以后没再提" if item["last_chapter"] else "正文还没写到过") + "）"
        for item in quiet_anchors(project, index)[:MAX_REMINDERS]
    )
