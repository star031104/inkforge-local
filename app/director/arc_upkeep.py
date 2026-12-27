"""Housekeeping between chapters: cards for new regulars, an arc's digest, the thread ledger."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from copy import deepcopy
from typing import Any

from app.director.digests import write_digest
from app.director.recurring_people import add_recurring_person
from app.review.manuscript_quality import memory_integrity_issues
from app.review.thread_repair import repair_plot_threads, summarize_thread_repair
from app.story.memory_integrity import derive_story_so_far
from app.story.story_digest import arc_ranges, pending_digests, store_digest
from app.story.thread_ledger import merge_duplicate_threads

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# An old book may lack several digests; the rest follow after later chapters.
MAX_DIGESTS_PER_CALL = 3


async def run_arc_upkeep(
    project: dict[str, Any], index: int, completion: Completion
) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """Return ``(project copy, [(level, message)])`` after chapter ``index``.

    Every step is optional: a failed one leaves the story state as it was.
    """
    working = deepcopy(project)
    notes: list[tuple[str, str]] = []
    if working.get("memory", {}).get("stale_from_chapter"):
        return working, notes  # summaries are being rebuilt; digest them afterwards
    try:
        if note := await add_recurring_person(working, index, completion):
            notes.append(note)
    except Exception as exc:  # noqa: BLE001 - asked again after the next chapter they are in
        notes.append(("warning", f"反复出场的配角没有补成人物卡：{str(exc)[:120]}"))
    for start, end in pending_digests(working, index + 1)[:MAX_DIGESTS_PER_CALL]:
        try:
            text, corrected = await write_digest(working, start, end, completion)
            store_digest(working, start, end, text)
            checked = f"（和各章摘要逐句对过，改正 {corrected} 句）" if corrected else ""
            notes.append(("success", f"第 {start}-{end} 章已整理成剧情概要，后文不会再丢掉中段情节{checked}"))
        except Exception as exc:  # noqa: BLE001 - shortened chapter summaries stand in
            notes.append(("warning", f"第 {start}-{end} 章剧情概要未写成，暂用各章短摘要：{str(exc)[:120]}"))
            break
    working["memory"]["story_so_far"] = derive_story_so_far(working)
    if index + 1 not in {end for _start, end in arc_ranges(working)}:
        return working, notes
    merged = merge_duplicate_threads(working.get("memory", {}).get("plot_threads", []))
    if merged:
        notes.append(("info", "合并重复伏笔：" + "；".join(f"“{old}”并入“{kept}”" for old, kept in merged[:5])))
    issues = memory_integrity_issues(working)
    try:
        working, report = await repair_plot_threads(working, issues, completion)
        if report["checked"]:
            notes.append(("info", summarize_thread_repair(report)))
    except Exception as exc:  # noqa: BLE001 - the ledger stays as it was
        notes.append(("warning", f"伏笔清点未完成：{str(exc)[:120]}"))
    return working, notes
