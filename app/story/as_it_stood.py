"""What many chapters wrote on, as it stood in front of one of them.

A question of the book is one row, and so is how two people stand to each
other: every chapter that moves it writes its own words over the last ones.
Whoever went back to correct the eighth chapter was shown no row at all, for
the last word on each was from the twenty-second, and what comes later is not
known there.  So the chapter opened the old questions once more, under new
names.  After seventeen chapters the copies held the places on the list of
eight that the sealed roll and the debt had held before.

Each chapter keeps in its settlement what it wrote itself, and the row is put
together again from the chapters in front.  An older book has kept nothing:
there a question stands as it was first asked, and of two people nothing is
said, as before.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

THREADS, RELATIONS = "thread_updates", "relation_updates"
_FIELDS = {
    THREADS: ("status", "latest", "knowledge_holders", "evidence"),
    RELATIONS: ("state", "tension", "trust", "knowledge_gap", "evidence"),
}
_LONGEST = 400
# Who said it last before a chapter: the number of that chapter, its id, and what it wrote.
Said = tuple[int, str, dict[str, Any]]


def update_of(kind: str, row: dict[str, Any], values: dict[str, Any] | None = None) -> dict[str, Any]:
    """What a chapter has just made of ``row``, for its settlement; ``values`` where the row itself stays as it is."""
    source = row if values is None else values
    return {
        "id": str(row.get("id", "")),
        **{key: value[:_LONGEST] if isinstance(value, str) else value for key in _FIELDS[kind] if (value := source.get(key))},
    }


def last_said(
    front: Iterable[tuple[int, dict[str, Any]]], kind: str, stands: Callable[[dict[str, Any], dict[str, Any]], bool]
) -> dict[str, Said]:
    """``{row id: the last word on it}`` in these chapters; ``stands`` tells whether a chapter still has the sentence it rests on."""
    said: dict[str, Said] = {}
    for number, chapter in front:
        updates = (chapter.get("settlement") or {}).get(kind)
        for update in updates if isinstance(updates, list) else []:
            if isinstance(update, dict) and update.get("id") and stands(chapter, update):
                said[str(update["id"])] = (number, str(chapter.get("id", "")), update)
    return said


def thread_then(thread: dict[str, Any], opened: int, said: Said | None) -> dict[str, Any] | None:
    """The question as the chapters in front left it, the last of them in ``said``; it was asked in chapter ``opened``."""
    if thread.get("merged_into"):
        return None
    number, chapter_id, words = said or (opened, str(thread.get("chapter_id") or ""), {})
    first = str(thread.get("setup") or "") if opened else ""
    return {
        **{key: value for key, value in thread.items() if key not in ("evidence_log", "repaired_by_ai")},
        "status": words.get("status") or "open", "latest": words.get("latest") or first,
        "knowledge_holders": words.get("knowledge_holders") or [], "payoff": "", "closed_chapter_number": 0,
        "last_advanced_chapter": number, "last_chapter_id": chapter_id,
        "evidence": words.get("evidence", ""), "evidence_verified": bool(words.get("evidence")),
    }


def relation_then(relation: dict[str, Any], said: Said | None) -> dict[str, Any] | None:
    """How the two stood to each other then, or ``None`` when no chapter in front has kept it."""
    if not said:
        return None
    number, chapter_id, words = said
    return {
        **relation, **{key: words.get(key, "") for key in _FIELDS[RELATIONS]},
        "evidence_verified": bool(words.get("evidence")), "source_chapter_id": chapter_id, "last_chapter_number": number,
    }
