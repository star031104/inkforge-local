"""Correct what is still wrong or missing in a chapter that already passes.

A chapter passes on its score, so one wrong fact among good pages used to be
locked in, stored in memory and repeated by every later chapter, and a task of
its contract that was never written stayed unwritten.  Such a chapter is
corrected in place once; the corrected draft counts only when it still passes
and has fewer of these points left than before.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.review.chapter_edits import ChapterEdit
from app.review.editorial_policy import _refinement_candidate_passes, accepted_contradictions
from app.story.chapter_contract import unfinished_items

Candidate = dict[str, Any]


def _missing(audit: dict[str, Any]) -> list[dict[str, Any]]:
    """Contract tasks that are not on the page yet, in the shape of findings."""
    return [{"issue_id": line, "message": line} for line in unfinished_items(audit.get("contract_report"))]


async def correct_passed_draft(
    best: Candidate,
    threshold: int,
    *,
    mend: Callable[[str, dict[str, Any]], Awaitable[ChapterEdit]],
    read: Callable[[str], Awaitable[Candidate]],
) -> tuple[Candidate, list[dict[str, Any]], list[dict[str, Any]]]:
    """``(draft to keep, points corrected, points left)``."""
    wrong = accepted_contradictions(best["audit"])
    points = [*wrong, *_missing(best["audit"])]
    if not points:
        return best, [], []
    mended = await mend(best["draft"], best["audit"])
    if not mended.changed:
        return best, [], points
    candidate = await read(mended.draft)
    still_wrong = accepted_contradictions(candidate["audit"])
    left = [*still_wrong, *_missing(candidate["audit"])]
    if (
        len(left) >= len(points) or len(still_wrong) > len(wrong)
        or not _refinement_candidate_passes(candidate["audit"], candidate["contract"], threshold)
    ):
        return best, [], points
    remaining = {item.get("issue_id") for item in left}
    return candidate, [item for item in points if item.get("issue_id") not in remaining], left


def correction_event(number: int, corrected: list[dict[str, Any]], left: list[dict[str, Any]]) -> tuple[str, str]:
    def shown(items: list[dict[str, Any]]) -> str:
        return "；".join(str(item.get("message", ""))[:50] for item in items[:2])

    if corrected:
        return (
            f"第 {number} 章已过审，又改好了 {len(corrected)} 处写错或漏写的地方（{shown(corrected)}）"
            + (f"；还有 {len(left)} 处没改好，已留作提醒" if left else ""),
            "warning" if left else "success",
        )
    return f"第 {number} 章已过审，但有 {len(left)} 处写错或漏写，改过一次没有改好，已留作提醒（{shown(left)}）", "warning"
