"""Thread board: the whole ledger grouped by what the author can do next.

Pure functions over the project.  The board is read-only; ``apply_action``
returns a changed copy, and the browser saves it like any other edit.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.story.memory import normalize_thread_status, normalize_thread_timing, thread_lifecycle
from app.story.thread_ledger import fold_thread, open_threads, same_thread, thread_tier

GROUPS = {
    "ready": "可以回收",
    "stalled": "停滞",
    "active": "进行中",
    "deferred": "有意延后",
    "closed": "已回收",
}
ACTIONS = ("merge", "close", "defer", "reopen", "tier", "window")


def next_chapter_index(project: dict[str, Any]) -> int:
    """Index of the chapter after the last written one."""
    written = [
        index for index, chapter in enumerate(project.get("chapters", []))
        if isinstance(chapter, dict) and str(chapter.get("content", "")).strip()
    ]
    return written[-1] + 1 if written else 0


def _group(lifecycle: dict[str, Any]) -> str:
    if lifecycle["status"] in {"closed", "deferred"}:
        return lifecycle["status"]
    if lifecycle["status"] == "ready":
        return "ready"
    if lifecycle["stale"]:
        return "stalled"
    return "ready" if lifecycle["action"] == "eligible_resolve" else "active"


def thread_board(project: dict[str, Any]) -> dict[str, Any]:
    index = next_chapter_index(project)
    items = []
    for thread in project.get("memory", {}).get("plot_threads", []):
        if not isinstance(thread, dict) or not str(thread.get("title", "")).strip():
            continue
        lifecycle = thread_lifecycle(project, thread, index)
        items.append({
            "id": str(thread.get("id", "")),
            "title": str(thread.get("title", "")),
            "group": _group(lifecycle),
            "tier": thread_tier(thread),
            "window": lifecycle["timing"],
            "created_chapter": lifecycle["created_chapter"],
            "last_advanced_chapter": lifecycle["last_advanced_chapter"],
            "dormancy": lifecycle["dormancy"],
            "latest": str(thread.get("latest", "") or thread.get("setup", "") or ""),
            "expected_payoff": str(thread.get("expected_payoff", "") or ""),
            "payoff": str(thread.get("payoff", "") or thread.get("deferred_reason", "") or ""),
            "merged_into": str(thread.get("merged_into", "") or ""),
        })
    items.sort(key=lambda item: (item["tier"] != "main", -item["dormancy"], item["created_chapter"]))
    active = open_threads(project.get("memory", {}).get("plot_threads", []))
    duplicates = [
        {"keep": str(left.get("id", "")), "drop": str(right.get("id", "")),
         "keep_title": str(left.get("title", "")), "drop_title": str(right.get("title", ""))}
        for position, left in enumerate(active)
        for right in active[position + 1:]
        if same_thread(left, right)
    ]
    return {
        "next_chapter": index + 1,
        "groups": [
            {"key": key, "label": label, "items": [item for item in items if item["group"] == key]}
            for key, label in GROUPS.items()
        ],
        "duplicates": duplicates[:20],
        "open_count": len(active),
    }


def apply_action(
    project: dict[str, Any], action: str, thread_id: str, *, target_id: str = "", value: str = ""
) -> dict[str, Any]:
    """One author decision about a thread, on a copy of the project."""
    if action not in ACTIONS:
        raise ValueError("不支持的伏笔操作")
    updated = deepcopy(project)
    by_id = {
        str(item.get("id", "")): item
        for item in updated.get("memory", {}).get("plot_threads", []) if isinstance(item, dict)
    }
    thread = by_id.get(thread_id)
    if not thread_id or thread is None:
        raise KeyError(thread_id)
    note = str(value or "").strip()[:300]
    if action == "merge":
        target = by_id.get(target_id)
        if target is None:
            raise KeyError(target_id)
        if target is thread:
            raise ValueError("不能把伏笔并入它自己")
        if normalize_thread_status(target.get("status")) == "closed":
            raise ValueError("目标伏笔已经回收，请先重新打开它")
        fold_thread(target, thread)
    elif action == "close":
        thread["status"] = "closed"
        thread["payoff"] = note or str(thread.get("payoff", "") or "") or "作者确认已经回收"
    elif action == "defer":
        thread["status"] = "deferred"
        thread["deferred_reason"] = note or "作者决定延后"
    elif action == "reopen":
        thread["status"] = "progressing"
        for key in ("merged_into", "deferred_reason", "payoff"):
            thread.pop(key, None)
    elif action == "tier":
        if note not in {"main", "minor"}:
            raise ValueError("伏笔只能标为主线或支线")
        thread["tier"] = note
    else:
        thread["target_window"] = normalize_thread_timing(note)
    thread["author_edited"] = True
    return updated
