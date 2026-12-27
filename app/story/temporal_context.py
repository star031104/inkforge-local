"""Read-only, chapter-relative projections. Never persist a context projection."""
from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
import hashlib
from typing import Any

from app.story.as_it_stood import RELATIONS, THREADS, last_said, relation_then, thread_then
from app.story.cast import card_name, card_names
from app.story.evidence import verify_quote
from app.story.memory_integrity import derive_story_so_far, memory_key, memory_outdated, words_hash
from app.story.story_systems import rebuild_narrative_state

DYNAMIC_FIELDS = ("state", "location", "items", "emotion", "appearance_state")
LATER_FIELDS = ("knowledge", "knowledge_baseline", "relationships", "goal")
# One row for the whole story, written on by many chapters: not to be lost over a sentence of the last one.
GROWN_OVER_CHAPTERS = {"plot_threads", "relationships"}


def _stands(text: str, quote: Any) -> bool:
    if isinstance(quote, list):
        quote = next((item for item in quote if str(item or "").strip()), "")
    key = memory_key(quote)
    return not key or key in memory_key(text) or bool(verify_quote(text, quote, aside=True).get("verified"))


def _as_it_stood(
    front: list[tuple[int, dict[str, Any]]], numbers: dict[str, int], number: int, edited: dict[str, str]
) -> Callable[[str, dict[str, Any]], dict[str, Any] | None]:
    """How a row that a later chapter has written on looked before chapter ``number``; ``None`` where it was not there yet."""
    def stands(chapter: dict[str, Any], update: dict[str, Any]) -> bool:
        own = str(chapter.get("id", ""))
        return own not in edited or _stands(edited[own], update.get("evidence"))

    threads, relations = (last_said(front, kind, stands) for kind in (THREADS, RELATIONS))
    places = {place for place, _chapter in front}

    def then(key: str, row: dict[str, Any]) -> dict[str, Any] | None:
        said = (threads if key == "plot_threads" else relations).get(str(row.get("id", "")))
        if key != "plot_threads":
            return relation_then(row, said)
        # Asked in a chapter that is gone, it is gone with it; from the author it was there before the first.
        own = str(row.get("chapter_id") or "")
        opened = numbers.get(own, number) if own else int(row.get("created_chapter_number", 0) or 0)
        return thread_then(row, opened, said) if not opened or opened in places else None

    return then


def chapter_context(project: dict[str, Any], index: int) -> dict[str, Any]:
    view = deepcopy(project)
    chapters = view.get("chapters", [])
    number = index + 1
    numbers = {str(c.get("id", "")): i + 1 for i, c in enumerate(chapters)}
    stale_from = int(project.get("memory", {}).get("stale_from_chapter", 0) or 0)
    # Chapters edited since they were settled: what rests on a sentence that is gone is not remembered.
    edited = {str(c.get("id", "")): str(c.get("content", "")) for c in chapters[:index] if memory_outdated(c)}

    def quoted(item: dict[str, Any]) -> bool:
        source = str(item.get("source_chapter_id") or item.get("chapter_id") or str(item.get("source_ref", ""))[8:])
        return source not in edited or _stands(edited[source], item.get("evidence"))

    def available(item: dict[str, Any]) -> bool:
        refs = [item.get(k) for k in ("source_chapter_id", "chapter_id", "last_chapter_id")]
        ref = str(item.get("source_ref", ""))
        if ref.startswith("chapter:"):
            refs.append(ref[8:])
        if any(ref and str(ref) not in numbers for ref in refs):
            return False
        source = max([numbers.get(str(ref), 0) for ref in refs] + [
            int(item.get(k, 0) or 0) for k in ("chapter_number", "last_advanced_chapter", "last_chapter_number")
        ])
        if source >= number or (stale_from and source >= stale_from):
            return False
        start = int(item.get("valid_from_chapter", 0) or 0)
        end = int(item.get("valid_until_chapter", 0) or 0)
        return not ((start and start > number) or (end and end < index) or item.get("stale"))

    memory = view.setdefault("memory", {})
    history = [c for i, c in enumerate(chapters[:index]) if not stale_from or i + 1 < stale_from]
    earlier = _as_it_stood([(numbers[str(c.get("id", ""))], c) for c in history], numbers, number, edited)
    for key in ("facts", "relationships", "timeline", "plot_threads", "continuity_notes", "description_ledger", "item_events", "injury_events", "matters", "minor_people"):
        rows = [x for x in memory.get(key, []) if isinstance(x, dict)]
        memory[key] = [x for x in rows if available(x) and quoted(x)] if key not in GROWN_OVER_CHAPTERS else [
            then for x in rows if (then := x if available(x) else earlier(key, x))
        ]
    for fact in memory["facts"]:
        if not fact.get("active", True) and int(fact.get("valid_until_chapter", 0) or 0) >= max(1, index):
            fact["active"] = True
            # The superseding event has not happened at the beginning of this chapter.
            fact["valid_until_chapter"] = 0
    memory["story_so_far"] = derive_story_so_far({
        # Digests of ranges beyond this point fail their source check and are ignored.
        "chapters": history, "planning": project.get("planning", {}),
        "memory": {"digests": memory.get("digests", [])},
    })
    memory.pop("story_digest_candidate", None)
    for key in ("facts", "relations"):
        knowledge = view.setdefault("knowledge", {})
        knowledge[key] = [x for x in knowledge.get(key, []) if isinstance(x, dict) and available(x) and quoted(x)]
        selected_ids = {x.get("id") for x in knowledge[key]}
        for item in knowledge[key]:
            if item.get("status") == "superseded" and item.get("superseded_by") and item["superseded_by"] not in selected_ids:
                item["status"] = "confirmed"

    names = card_names(view)
    for character in view.get("characters", []):
        if int(character.get("since_chapter", 0) or 0) >= number:
            # A card made from the text later on: who they are stays, what they had learned does not.
            character.update({field: "" for field in LATER_FIELDS})
        character["knowledge_ledger"] = [x for x in character.get("knowledge_ledger", []) if available(x) and quoted(x)]
        last = int(character.get("last_state_chapter_number", 0) or 0)
        # Older projects may not have a baseline. Unknown is safer than a future state.
        if last >= number or (stale_from and last >= stale_from) or str(character.get("last_state_chapter_id", "")) in edited:
            baseline = character.get("state_baseline", {})
            for field in DYNAMIC_FIELDS:
                character[field] = baseline.get(field, "")
            for source_chapter in history:
                for delta in source_chapter.get("settlement", {}).get("character_updates", []):
                    if card_name(names, delta.get("name")) != str(character.get("name", "")).strip():
                        continue
                    evidence = delta.get("evidence", "")
                    if isinstance(evidence, list):
                        evidence = next((q if isinstance(q, str) else q.get("quote", "") for q in evidence), "")
                    if not isinstance(evidence, str) or not evidence or evidence not in source_chapter.get("content", ""):
                        continue
                    for field in DYNAMIC_FIELDS:
                        if delta.get(field):
                            character[field] = delta[field]

    state = view.setdefault("narrative_state", {})
    state["events"] = [x for x in state.get("events", []) if isinstance(x, dict) and available(x)]
    rebuild_narrative_state(view)
    for i, chapter in enumerate(chapters):
        if i > index:
            chapter["content"] = ""
        if i >= index or (stale_from and i + 1 >= stale_from):
            chapter["summary"] = ""
            chapter["settlement"] = {}
    view["_context_boundary"] = {"before_chapter": number, "stale_from_chapter": stale_from}
    return view


def invalidate_changed_manuscript(previous: dict[str, Any], current: dict[str, Any]) -> None:
    """Keep prose intact, but prevent stale derived state from becoming authority.

    An edited chapter answers for itself: every entry of the memory rests on a
    sentence of the chapter it was taken from, and the chapters behind it have
    not moved.  ``memory_outdated`` tells it, and the director reads it again
    before it writes on.  Only where chapters were moved, taken out or put in
    do the numbers behind them no longer hold.  Correcting a word in chapter
    three used to switch off the memory of everything after it, for good.
    """
    old_chapters = previous.get("chapters", [])
    old = {str(c.get("id")): c for c in old_chapters}
    chapters = current.get("chapters", [])
    current_ids = {str(c.get("id")) for c in chapters}
    for chapter in chapters:
        before = old.get(str(chapter.get("id")), {})
        if before.get("content") == chapter.get("content"):
            continue
        _unlock_changed(chapter)
        settlement = chapter.get("settlement") or {}
        if settlement and settlement == before.get("settlement") and not settlement.get("content_hash"):
            # Settled in an old version, or not to the end: note which text it was taken from.
            settlement.setdefault("words_hash", words_hash(before.get("content", "")))
    moved = []
    for i, (before, after) in enumerate(zip(old_chapters, chapters), 1):
        if before.get("id") != after.get("id"):
            if any(c.get("settlement") or c.get("locked_content_hash") for c in old_chapters[i - 1:]):
                moved.append(i)
            break
    moved.extend(i for i, c in enumerate(old_chapters, 1) if str(c.get("id")) not in current_ids and c.get("content"))
    if not moved or min(moved) > len(chapters):
        return
    memory = current.setdefault("memory", {})
    boundary = min(moved + ([int(memory["stale_from_chapter"])] if memory.get("stale_from_chapter") else []))
    behind = [(i, c) for i, c in enumerate(chapters, 1) if i >= boundary and str(c.get("content", "")).strip()]
    if not behind:
        return
    memory["stale_from_chapter"] = behind[0][0]
    for _number, chapter in behind:
        chapter["memory_stale"] = True
        _unlock_changed(chapter)
        chapter.setdefault("execution", {})["memory_warning"] = "前面的章节增删或调过次序，这一章的记忆要按顺序重新提取"


def _unlock_changed(chapter: dict[str, Any]) -> None:
    """A lock stands for the words it was put on."""
    digest = hashlib.sha256(str(chapter.get("content", "")).strip().encode()).hexdigest()
    if chapter.get("authority_state") == "locked" and chapter.get("locked_content_hash") != digest:
        chapter["authority_state"] = "state_degraded"


def prepare_memory_rebuild(project: dict[str, Any], chapter: dict[str, Any]) -> None:
    """Discard derived deltas from the invalidated suffix before replaying it."""
    memory = project.setdefault("memory", {})
    boundary = int(memory.get("stale_from_chapter", 0) or 0)
    if not boundary:
        return
    index = next(i for i, c in enumerate(project["chapters"]) if c["id"] == chapter["id"])
    if index + 1 < boundary:
        return  # in front of what was moved
    if index + 1 != boundary:
        raise ValueError(f"请先从第 {boundary} 章按顺序重新结算记忆")
    view = chapter_context(project, index)
    for key in ("facts", "relationships", "timeline", "plot_threads", "continuity_notes", "description_ledger", "item_events", "injury_events", "matters", "minor_people"):
        memory[key] = view["memory"][key]
    for original, projected in zip(project.get("characters", []), view.get("characters", [])):
        for field in DYNAMIC_FIELDS:
            original[field] = projected.get(field, "")
        original["knowledge_ledger"] = projected.get("knowledge_ledger", [])
        original["last_state_chapter_number"] = index
    project["knowledge"] = view["knowledge"]
    project["narrative_state"] = view["narrative_state"]


def finish_memory_rebuild(project: dict[str, Any], chapter: dict[str, Any]) -> None:
    chapter.pop("memory_stale", None)
    chapter.get("execution", {}).pop("memory_warning", None)
    pending = [i for i, c in enumerate(project.get("chapters", []), 1) if c.get("memory_stale")]
    memory = project.setdefault("memory", {})
    if pending:
        memory["stale_from_chapter"] = min(pending)
    else:
        memory.pop("stale_from_chapter", None)
