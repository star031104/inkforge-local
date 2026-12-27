"""Series support: sequels that start from the previous book's final state.

A series is a set of projects sharing ``project.series.id``.  Creating a
sequel copies the parts of book N that remain true at its end — characters'
stable core and final state, world-book entries, rules and governance, facts
still valid, unresolved threads and the latest relationships — into book N+1
as *prior* knowledge.  Every chapter reference is cleared and chapter numbers
set to 0, so the new book's temporal filters treat them as established before
chapter 1 instead of as "later chapters".  A compact recap of book N is kept
for the writing prompt.

Synchronisation later pulls stable character traits and new or unedited
world-book entries from the previous book without touching local edits.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from copy import deepcopy
from typing import Any

from app.story.epistemics import not_yet_known
from app.story.temporal_context import chapter_context

CHAPTER_REF_KEYS = (
    "source_chapter_id", "chapter_id", "last_chapter_id", "source_ref",
)
CHAPTER_NUMBER_KEYS = (
    "chapter_number", "last_advanced_chapter", "last_chapter_number",
    "valid_from_chapter", "valid_until_chapter", "planted_chapter", "payoff_by",
)
STABLE_CHARACTER_KEYS = (
    "role", "personality", "values", "goal", "hard_limits", "voice", "voice_samples",
    "appearance", "abilities", "aliases", "background",
)
CARRIED_SECTIONS = (
    "genre", "story_mode", "book_rules", "production_spec", "style", "governance",
    "narrative", "fanfic", "canon",
)
MAX_FACTS = 120
RECAP_CHARS = 3200


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _as_prior(item: dict[str, Any], source_title: str) -> dict[str, Any]:
    clean = deepcopy(item)
    for key in CHAPTER_REF_KEYS:
        clean.pop(key, None)
    for key in CHAPTER_NUMBER_KEYS:
        if key in clean:
            clean[key] = 0
    clean["series_from"] = source_title
    return clean


def series_info(project: dict[str, Any]) -> dict[str, Any]:
    info = project.get("series", {})
    return info if isinstance(info, dict) else {}


def series_recap(project: dict[str, Any], limit: int = RECAP_CHARS) -> str:
    """Chapter summaries (and unresolved threads) of a finished book."""
    lines = [f"《{project.get('title', '前作')}》梗概："]
    for number, chapter in enumerate(project.get("chapters", []) or [], start=1):
        if isinstance(chapter, dict) and str(chapter.get("summary", "")).strip():
            lines.append(f"{number}. {str(chapter['summary']).strip()[:120]}")
    open_threads = [
        str(item.get("title") or item.get("description") or "")
        for item in project.get("memory", {}).get("plot_threads", []) or []
        if isinstance(item, dict) and str(item.get("status", "open")) not in {"resolved", "closed", "paid", "abandoned"}
    ]
    if open_threads:
        lines.append("前作未回收的线索：" + "；".join(item for item in open_threads[:12] if item))
    text = "\n".join(lines)
    if len(text) > limit:
        head = text[: int(limit * 0.35)]
        tail = text[-int(limit * 0.6):]
        text = head + "\n……\n" + tail
    return text


def build_sequel(source: dict[str, Any], title: str, new_project: dict[str, Any]) -> dict[str, Any]:
    """Fill ``new_project`` (a fresh default project) as book N+1 of ``source``."""
    final = chapter_context(source, len(source.get("chapters", []) or []))
    source_title = str(source.get("title", "前作"))
    info = series_info(source)
    series_id = str(info.get("id") or uuid.uuid4())
    order = int(info.get("order", 1) or 1)
    sequel = deepcopy(new_project)
    sequel["title"] = title or f"{source_title}·续"
    for key in CARRIED_SECTIONS:
        if key in source:
            sequel[key] = deepcopy(source[key])
    sequel["settings"] = deepcopy(source.get("settings", sequel.get("settings", {})))
    sequel["author_intent"] = str(source.get("author_intent", ""))
    characters = []
    for character in final.get("characters", []) or []:
        if not isinstance(character, dict):
            continue
        item = deepcopy(character)
        item["last_state_chapter_number"] = 0
        # What he had learned by the end of that book he knows from the first page of this one.
        item["learns_later"] = not_yet_known(item, len(source.get("chapters", []) or []) + 1)
        item["kept_from"], item["learned_upto"] = [], 0
        item["knowledge_ledger"] = [
            _as_prior(entry, source_title) for entry in item.get("knowledge_ledger", []) or [] if isinstance(entry, dict)
        ][-24:]
        item["series_origin"] = {"project_id": source.get("id", ""), "digest": _digest({k: item.get(k) for k in STABLE_CHARACTER_KEYS})}
        characters.append(item)
    sequel["characters"] = characters
    sequel["world_entries"] = [
        {**deepcopy(entry), "series_origin": {"project_id": source.get("id", ""), "id": entry.get("id", ""), "digest": _digest(entry)}}
        for entry in source.get("world_entries", []) or []
        if isinstance(entry, dict)
    ]
    memory = sequel.setdefault("memory", {})
    source_memory = final.get("memory", {}) if isinstance(final.get("memory"), dict) else {}
    facts = [
        item for item in source_memory.get("facts", []) or []
        if isinstance(item, dict) and not item.get("superseded_by") and not int(item.get("valid_until_chapter", 0) or 0)
    ]
    memory["facts"] = [_as_prior(item, source_title) for item in facts[-MAX_FACTS:]]
    memory["relationships"] = [_as_prior(item, source_title) for item in source_memory.get("relationships", []) or [] if isinstance(item, dict)][-60:]
    memory["plot_threads"] = [
        _as_prior(item, source_title)
        for item in source_memory.get("plot_threads", []) or []
        if isinstance(item, dict) and str(item.get("status", "open")) not in {"resolved", "closed", "paid", "abandoned"}
    ][-30:]
    sequel["series"] = {
        "id": series_id,
        "name": str(info.get("name") or source_title),
        "order": order + 1,
        "previous_project_id": str(source.get("id", "")),
        "previous_title": source_title,
        "recap": series_recap(source),
    }
    return sequel


def mark_series_start(project: dict[str, Any], series_id: str) -> dict[str, Any]:
    info = series_info(project)
    if not info.get("id"):
        project["series"] = {**info, "id": series_id, "name": str(info.get("name") or project.get("title", "")), "order": int(info.get("order", 1) or 1)}
    return project


def sync_from_previous(target: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    """Pull stable traits and world entries from the previous book.

    Characters matched by name take the source's stable core fields unless
    the author edited them in this book (tracked by the import digest).  New
    world entries are added; imported entries are refreshed only while they
    are unedited here.  Returns a report; ``target`` is changed in place.
    """
    report = {"characters_updated": [], "characters_added": [], "entries_added": [], "entries_updated": [], "kept_local": []}
    by_name = {str(c.get("name", "")): c for c in target.get("characters", []) or [] if isinstance(c, dict)}
    for character in source.get("characters", []) or []:
        if not isinstance(character, dict) or not character.get("name"):
            continue
        name = str(character["name"])
        stable = {key: deepcopy(character.get(key)) for key in STABLE_CHARACTER_KEYS if character.get(key) not in (None, "", [])}
        local = by_name.get(name)
        if local is None:
            item = deepcopy(character)
            item["last_state_chapter_number"] = 0
            item["knowledge_ledger"] = []
            item["series_origin"] = {"project_id": source.get("id", ""), "digest": _digest({k: item.get(k) for k in STABLE_CHARACTER_KEYS})}
            target.setdefault("characters", []).append(item)
            report["characters_added"].append(name)
            continue
        origin = local.get("series_origin", {}) if isinstance(local.get("series_origin"), dict) else {}
        current_digest = _digest({k: local.get(k) for k in STABLE_CHARACTER_KEYS})
        if origin.get("digest") and origin.get("digest") != current_digest:
            report["kept_local"].append(name)
            continue
        if any(local.get(key) != value for key, value in stable.items()):
            local.update(stable)
            local["series_origin"] = {"project_id": source.get("id", ""), "digest": _digest({k: local.get(k) for k in STABLE_CHARACTER_KEYS})}
            report["characters_updated"].append(name)
    entries = target.setdefault("world_entries", [])
    imported = {
        str(entry.get("series_origin", {}).get("id", "")): entry
        for entry in entries
        if isinstance(entry, dict) and isinstance(entry.get("series_origin"), dict)
    }
    titles = {str(entry.get("title", "")) for entry in entries if isinstance(entry, dict)}
    for entry in source.get("world_entries", []) or []:
        if not isinstance(entry, dict):
            continue
        source_id = str(entry.get("id", ""))
        fresh = {**deepcopy(entry), "series_origin": {"project_id": source.get("id", ""), "id": source_id, "digest": _digest(entry)}}
        local = imported.get(source_id)
        if local is None:
            if str(entry.get("title", "")) in titles:
                continue
            entries.append(fresh)
            report["entries_added"].append(str(entry.get("title", "")))
            continue
        local_body = {key: value for key, value in local.items() if key != "series_origin"}
        if _digest(local_body) != local["series_origin"].get("digest"):
            report["kept_local"].append(str(entry.get("title", "")))
        elif local["series_origin"].get("digest") != _digest(entry):
            local.clear()
            local.update(fresh)
            report["entries_updated"].append(str(entry.get("title", "")))
    return report
