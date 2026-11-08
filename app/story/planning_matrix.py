"""Chapter × character / thread matrix (read-only planning view).

Novelcrafter's grid and matrix views make one thing visible at a glance: who
or what has been absent too long.  Every cell here is derived from data the
book already has — chapter prose and route cards for characters, settled
thread lifecycles and route ``thread_actions`` for threads, and the hook
ledger for ending hooks — so the view never needs its own storage.
"""
from __future__ import annotations

from typing import Any

from app.story.hook_ledger import hook_state, _positions
from app.story.memory import normalize_thread_status

ABSENCE_ALERT = {"main": 5, "protagonist": 5, "major": 6, "supporting": 10}
THREAD_SILENCE_ALERT = 12
CLOSED = {"resolved", "closed", "paid", "abandoned", "cancelled"}


def _names(character: dict[str, Any]) -> list[str]:
    names = [str(character.get("name", "")).strip()]
    names += [str(item).strip() for item in character.get("aliases", []) or []]
    return [name for name in names if len(name) >= 2]


def _route(chapter: dict[str, Any]) -> dict[str, Any]:
    route = chapter.get("route") if isinstance(chapter.get("route"), dict) else {}
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    return {**plan, **route}


def _route_text(chapter: dict[str, Any]) -> str:
    route = _route(chapter)
    parts = [str(route.get(key, "")) for key in ("goal", "conflict", "turning_point", "ending_hook", "pov_character")]
    parts += [str(item) for item in route.get("must_keep", []) or []]
    parts += [str(item) for item in route.get("thread_actions", []) or []]
    return " ".join(parts) + " " + str(chapter.get("scene_goal", ""))


def build_planning_matrix(project: dict[str, Any]) -> dict[str, Any]:
    chapters = [item for item in project.get("chapters", []) or [] if isinstance(item, dict)]
    numbers = {str(item.get("id", "")): index for index, item in enumerate(chapters, start=1)}
    written_upto = max((index for index, item in enumerate(chapters, start=1) if str(item.get("content", "")).strip()), default=0)
    rows = [
        {"number": index, "id": str(item.get("id", "")), "title": str(item.get("title", "")),
         "written": bool(str(item.get("content", "")).strip()), "hook": str(_route(item).get("ending_hook", ""))[:60]}
        for index, item in enumerate(chapters, start=1)
    ]

    characters = []
    for character in project.get("characters", []) or []:
        if not isinstance(character, dict) or not character.get("name"):
            continue
        names = _names(character)
        cells: dict[int, str] = {}
        for index, chapter in enumerate(chapters, start=1):
            content = str(chapter.get("content", ""))
            if content and any(name in content for name in names):
                cells[index] = "written"
            elif any(name in _route_text(chapter) for name in names):
                cells[index] = "planned"
        seen = [number for number, state in cells.items() if state == "written"]
        last = max(seen, default=0)
        importance = str(character.get("importance", "supporting") or "supporting")
        limit = ABSENCE_ALERT.get(importance, 10)
        absent = written_upto - last if last else 0
        characters.append({
            "name": str(character["name"]), "importance": importance,
            "cells": {str(number): state for number, state in sorted(cells.items())},
            "appearances": len(seen), "last_seen": last,
            "absent_chapters": absent,
            "alert": bool(last and character.get("active", True) is not False and absent > limit),
        })
    characters.sort(key=lambda item: (-item["appearances"], item["name"]))

    threads = []
    for thread in project.get("memory", {}).get("plot_threads", []) or []:
        if not isinstance(thread, dict):
            continue
        title = str(thread.get("title") or thread.get("description") or "").strip()
        if not title:
            continue
        created = int(thread.get("created_chapter_number", 0) or 0) or numbers.get(
            str(thread.get("chapter_id") or thread.get("source_chapter_id") or ""), 0)
        advanced = int(thread.get("last_advanced_chapter", 0) or 0) or numbers.get(str(thread.get("last_chapter_id") or ""), 0)
        status = normalize_thread_status(thread.get("status"))
        cells: dict[int, str] = {}
        if created:
            cells[created] = "planted"
        if advanced and advanced != created:
            cells[advanced] = "resolved" if status in CLOSED else "advanced"
        key = title[:6]
        for index, chapter in enumerate(chapters, start=1):
            actions = " ".join(str(item) for item in _route(chapter).get("thread_actions", []) or [])
            if key and key in actions and index not in cells:
                cells[index] = "planned"
        last_activity = max([number for number, state in cells.items() if state != "planned"], default=created)
        silent = written_upto - last_activity if last_activity and status not in CLOSED else 0
        threads.append({
            "title": title[:40], "status": status,
            "cells": {str(number): state for number, state in sorted(cells.items())},
            "silent_chapters": silent, "alert": silent > THREAD_SILENCE_ALERT,
        })
    threads.sort(key=lambda item: (not item["alert"], -item["silent_chapters"]))

    hooks = []
    positions = _positions(project)
    for record in project.get("memory", {}).get("hook_ledger", []) or []:
        if isinstance(record, dict):
            state = hook_state(record, written_upto + 1, positions)
            hooks.append({"origin_chapter": state["origin_chapter"], "text": str(state["text"])[:60],
                          "status": state["status"], "closed_at": state["closed_at"]})
    return {
        "chapters": rows,
        "written_upto": written_upto,
        "characters": characters,
        "threads": threads,
        "hooks": hooks,
        "alerts": {
            "characters": [item["name"] for item in characters if item["alert"]],
            "threads": [item["title"] for item in threads if item["alert"]],
        },
    }
