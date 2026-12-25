"""质量债清单: note small problems, keep writing, settle them arc by arc.

Findings that did not fail an accepted chapter used to disappear with its
audit.  They are kept here.  A problem that returns in several chapters becomes
advice for the next one; fixing old text stays the author's decision.
"""
from __future__ import annotations

from collections.abc import Iterable
from copy import deepcopy
from typing import Any

from app.core.clock import utc_now
from app.review.editorial_workflow import enqueue_repair, issue_key
from app.story.evidence import _compact
from app.story.story_digest import arc_ranges

SOURCE = "质量债"
MAX_ITEMS = 600
RECENT_CHAPTERS = 10
REPEATED_IN = 3
STATUSES = ("open", "queued", "fixed", "dismissed")


def small_issues(project: dict[str, Any]) -> list[dict[str, Any]]:
    items = project.get("small_issues")
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _quote(issue: dict[str, Any]) -> str:
    evidence = issue.get("evidence")
    if isinstance(evidence, list):
        evidence = next((item for item in evidence if str(item).strip()), "")
    if isinstance(evidence, dict):
        evidence = evidence.get("quote", "")
    return str(evidence or "").strip()[:160]


def record_small_issues(project: dict[str, Any], index: int) -> int:
    """Store the leftover findings of one accepted chapter, in place.

    Chapters that failed are already in the repair queue and are skipped.
    """
    chapter = project["chapters"][index]
    execution = chapter.get("execution") if isinstance(chapter.get("execution"), dict) else {}
    if execution.get("status") != "accepted":
        return 0
    chapter_id = str(chapter.get("id", ""))
    known = {str(item.get("id", "")): item for item in small_issues(project)}
    # A new version of the chapter replaces what was open about the old one.
    kept = [
        item for item in known.values()
        if str(item.get("chapter_id", "")) != chapter_id or item.get("status") != "open"
    ]
    kept_ids = {str(item.get("id", "")) for item in kept}
    added = 0
    for issue in execution.get("issues", []) if isinstance(execution.get("issues"), list) else []:
        if not isinstance(issue, dict) or str(issue.get("severity", "")).lower() == "high":
            continue
        message = str(issue.get("message", "") or "").strip()
        category = str(issue.get("category", "") or "质量问题")
        key = issue_key(chapter_id, category, message)
        if not message or key in kept_ids:
            continue
        kept_ids.add(key)
        added += 1
        kept.append({
            "id": key, "chapter_id": chapter_id, "category": category,
            "severity": str(issue.get("severity", "low")).lower(), "message": message[:300],
            "suggestion": str(issue.get("suggestion", "") or "")[:300], "quote": _quote(issue),
            "status": "open", "created_at": utc_now(),
        })
    project["small_issues"] = kept[-MAX_ITEMS:]
    return added


def refresh_small_issues(project: dict[str, Any]) -> None:
    """Close entries whose quoted sentence is gone from the chapter, in place."""
    texts = {
        str(item.get("id", "")): _compact(item.get("content", ""))
        for item in project.get("chapters", []) if isinstance(item, dict)
    }
    for item in small_issues(project):
        if item.get("status") not in {"open", "queued"}:
            continue
        chapter_id = str(item.get("chapter_id", ""))
        quote = _compact(item.get("quote", ""))
        if chapter_id not in texts or (quote and quote not in texts[chapter_id]):
            item["status"] = "fixed"


def recurring_advice(project: dict[str, Any], index: int) -> str:
    """Kinds of small problems seen in at least three of the last ten chapters."""
    chapters = project.get("chapters", [])
    recent = {
        str(item.get("id", "")): number
        for number, item in enumerate(chapters[max(0, index - RECENT_CHAPTERS):index], start=max(0, index - RECENT_CHAPTERS) + 1)
        if isinstance(item, dict)
    }
    seen: dict[str, dict[int, dict[str, Any]]] = {}
    for item in small_issues(project):
        number = recent.get(str(item.get("chapter_id", "")))
        if number and item.get("status") != "dismissed":
            seen.setdefault(str(item.get("category", "")), {})[number] = item
    rows = sorted(((len(found), category, found) for category, found in seen.items()), reverse=True, key=lambda row: row[0])
    lines = []
    for count, category, found in rows[:3]:
        if count < REPEATED_IN:
            break
        latest = found[max(found)]
        # The example belongs to an earlier chapter; it shows the kind of slip, not a task.
        lines.append(
            f"- {category}：最近 {count} 章都出现过。写本章时避免同类问题，"
            f"不要去改前文（例：第 {max(found)} 章，{str(latest.get('message', ''))[:80]}）"
        )
    return "\n".join(lines)


def small_issue_board(project: dict[str, Any]) -> dict[str, Any]:
    working = deepcopy(project)
    refresh_small_issues(working)
    numbers = {
        str(item.get("id", "")): (number, str(item.get("title", "")))
        for number, item in enumerate(working.get("chapters", []), start=1) if isinstance(item, dict)
    }
    arcs = arc_ranges(working)
    groups: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for item in small_issues(working):
        if item.get("status") not in {"open", "queued"}:
            continue
        number, title = numbers.get(str(item.get("chapter_id", "")), (0, ""))
        if number:
            arc = next((pair for pair in arcs if pair[0] <= number <= pair[1]), (number, number))
            groups.setdefault(arc, []).append({**item, "chapter_number": number, "chapter_title": title})
    counts = {status: sum(1 for item in small_issues(working) if item.get("status") == status) for status in STATUSES}
    written = [number for number, item in enumerate(working.get("chapters", []), start=1) if str(item.get("content", "")).strip()]
    return {
        "arcs": [
            {"start": start, "end": end, "items": sorted(items, key=lambda item: (item["chapter_number"], item["category"]))}
            for (start, end), items in sorted(groups.items(), reverse=True)
        ],
        "counts": counts,
        "recurring": recurring_advice(working, max(written, default=0)),
    }


def settle_small_issues(project: dict[str, Any], ids: Iterable[str], action: str) -> tuple[dict[str, Any], int]:
    """Queue the chosen entries for refinement, or dismiss them; returns a copy."""
    if action not in {"queue", "dismiss"}:
        raise ValueError("不支持的操作")
    updated = deepcopy(project)
    refresh_small_issues(updated)
    wanted = {str(item) for item in ids}
    chapters = {str(item.get("id", "")): item for item in updated.get("chapters", []) if isinstance(item, dict)}
    changed = 0
    for item in small_issues(updated):
        if str(item.get("id", "")) not in wanted or item.get("status") != "open":
            continue
        chapter = chapters.get(str(item.get("chapter_id", "")))
        if action == "queue" and chapter is not None:
            repair, _existing = enqueue_repair(
                updated, chapter,
                {**{key: item.get(key, "") for key in ("category", "severity", "message", "suggestion")},
                 "evidence": [item["quote"]] if item.get("quote") else []},
                source=SOURCE,
            )
            repair["status"] = "queued"
            item["status"] = "queued"
        else:
            item["status"] = "dismissed"
        changed += 1
    return updated, changed
