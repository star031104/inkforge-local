"""Correct confirmed contradictions in a chapter that already passes.

A chapter passes on its score, so one wrong fact among good pages used to be
locked in, stored in memory and repeated by every later chapter.  Such a fact
is corrected in place once; the corrected draft counts only when it still
passes and holds fewer contradictions than before.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.review.editorial_policy import _refinement_candidate_passes, accepted_contradictions

Candidate = dict[str, Any]


async def correct_passed_draft(
    best: Candidate,
    threshold: int,
    *,
    patch: Callable[[str, dict[str, Any]], Awaitable[str]],
    read: Callable[[str], Awaitable[Candidate]],
) -> tuple[Candidate, list[dict[str, Any]], list[dict[str, Any]]]:
    """``(draft to keep, contradictions corrected, contradictions left)``."""
    wrong = accepted_contradictions(best["audit"])
    if not wrong:
        return best, [], []
    patched = await patch(best["draft"], {"issues": wrong})
    if patched == best["draft"]:
        return best, [], wrong
    candidate = await read(patched)
    left = accepted_contradictions(candidate["audit"])
    if len(left) >= len(wrong) or not _refinement_candidate_passes(candidate["audit"], candidate["contract"], threshold):
        return best, [], wrong
    remaining = {item.get("issue_id") for item in left}
    return candidate, [item for item in wrong if item.get("issue_id") not in remaining], left


def correction_event(number: int, corrected: list[dict[str, Any]], left: list[dict[str, Any]]) -> tuple[str, str]:
    def shown(items: list[dict[str, Any]]) -> str:
        return "；".join(str(item.get("message", ""))[:50] for item in items[:2])

    if corrected:
        return (
            f"第 {number} 章已过审，又改正了 {len(corrected)} 处和前文对不上的地方（{shown(corrected)}）"
            + (f"；还有 {len(left)} 处没改好，已留作提醒" if left else ""),
            "warning" if left else "success",
        )
    return f"第 {number} 章已过审，但有 {len(left)} 处和前文对不上，改过一次没有改好，已留作提醒（{shown(left)}）", "warning"
