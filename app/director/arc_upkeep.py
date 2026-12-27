"""Housekeeping between chapters: cards for new regulars, an arc's digest, the thread ledger."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from copy import deepcopy
from typing import Any

from app.director.recurring_people import add_recurring_person
from app.llm.json_schemas import object_schema
from app.review.manuscript_quality import memory_integrity_issues
from app.review.thread_repair import repair_plot_threads, summarize_thread_repair
from app.story.memory_integrity import derive_story_so_far
from app.story.story_digest import arc_ranges, digest_sources, pending_digests, store_digest
from app.story.thread_ledger import merge_duplicate_threads

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# An old book may lack several digests; the rest follow after later chapters.
MAX_DIGESTS_PER_CALL = 3
DIGEST_SCHEMA = object_schema({"digest": {"type": "string"}}, ["digest"])
DIGEST_SYSTEM = """把下面几章的摘要压缩成一段剧情概要，供后面的章节使用。长短照要求，写不下就只留后面还用得着的，不逐章复述。
按因果顺序写：主要人物想做什么、做了什么选择、付出什么代价、局面因此变成怎样。
必须保留：仍然有效的承诺和约定、人物关系的改变、重要物品现在在谁手里、还没有回答的问题、不能写错的数字。
只写摘要里有的内容，不推测，不评价。
只输出 JSON：{"digest":"..."}"""


async def _write_digest(
    project: dict[str, Any], start: int, end: int, completion: Completion
) -> str:
    volume = (start, end) not in arc_ranges(project)
    asked = "\n".join([*digest_sources(project, start, end), "", f"【长短】{'300 到 500' if volume else '200 到 350'} 字，写成一段"])
    result, _warnings = await completion(
        project.get("settings", {}),
        [{"role": "system", "content": DIGEST_SYSTEM}, {"role": "user", "content": asked}],
        temperature=0.2,
        max_tokens=1200 if volume else 800,
        timeout_seconds=150,
        workload="extraction",
        schema=DIGEST_SCHEMA,
    )
    text = str(result.get("digest", "") or "").strip()
    if len(text) < 40:
        raise ValueError("模型没有返回完整的剧情概要")
    return text[:900]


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
            store_digest(working, start, end, await _write_digest(working, start, end, completion))
            notes.append(("success", f"第 {start}-{end} 章已整理成剧情概要，后文不会再丢掉中段情节"))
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
