"""Three readings of a first draft, so one critic's mood cannot decide.

Off by default because it triples the cost of the first audit.  A finding needs
two of three readings to count; a finding only one reading made stays visible
as a reminder.  The score is the median.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from copy import deepcopy
from difflib import SequenceMatcher
from statistics import median
from typing import Any

from app.story.evidence import _compact, _evidence_values, issue_category

Audit = Callable[[Any], Awaitable[dict[str, Any]]]

SAME_MESSAGE = 0.6
MIN_SHARED_QUOTE = 8
SINGLE_VOTE_NOTE = "三次审校中只有一次提出，仅作提醒"


def same_finding(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """Same quoted passage, or same category with nearly the same message."""
    for first, _place in _evidence_values(left):
        for second, _place in _evidence_values(right):
            short, long = sorted((_compact(first), _compact(second)), key=len)
            if len(short) >= MIN_SHARED_QUOTE and short in long:
                return True
    if issue_category(left) != issue_category(right):
        return False
    return SequenceMatcher(
        None, _compact(left.get("message", "")), _compact(right.get("message", ""))
    ).ratio() >= SAME_MESSAGE


def _serious(audit: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        item for item in audit.get("issues", [])
        if isinstance(item, dict) and str(item.get("severity", "")).lower() in {"high", "medium"}
    ]


def merge_votes(readings: list[dict[str, Any]]) -> dict[str, Any]:
    """The first reading, corrected by what the others agree on."""
    base, others = deepcopy(readings[0]), readings[1:]
    for issue in _serious(base):
        votes = 1 + sum(any(same_finding(issue, item) for item in _serious(other)) for other in others)
        issue["votes"] = votes
        if votes < 2:
            issue["severity"] = "low"
            issue["vote_note"] = SINGLE_VOTE_NOTE
    # A problem the first reading missed counts when the other two both saw it.
    if len(others) >= 2:
        for issue in _serious(others[0]):
            if any(same_finding(issue, item) for item in base.get("issues", []) if isinstance(item, dict)):
                continue
            if any(same_finding(issue, item) for item in _serious(others[1])):
                base.setdefault("issues", []).append({**deepcopy(issue), "votes": 2})
    scores = [int(item.get("score", 0) or 0) for item in readings]
    base["score"] = round(median(scores))
    base["score_readings"] = scores
    return base


async def voted_audit(chapter_audit: Audit, body: Any, votes: int) -> dict[str, Any]:
    """Audit once, or three times with a vote.  Failed extra readings are left out."""
    if votes < 3:
        return await chapter_audit(body)

    async def extra() -> dict[str, Any] | None:
        copy = body.model_copy(deep=True, update={"config": {**body.config, "force_full_audit": True}})
        try:
            result = await chapter_audit(copy)
        except Exception:  # noqa: BLE001 - the main reading alone is still a valid audit
            return None
        return None if result.get("fallback") or result.get("requires_review") else result

    others = [item for item in await asyncio.gather(*(extra() for _ in range(votes - 1))) if item]
    # Last, so the follow-up check after a revision starts from this reading.
    first = await chapter_audit(body)
    if first.get("fallback") or len(others) < 2:
        return first
    return merge_votes([first, *others])
