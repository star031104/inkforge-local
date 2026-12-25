"""Keep the better draft and accept it on one consistent audit standard."""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Awaitable, Callable

from app.review.editorial_policy import _refinement_candidate_passes
from app.story.memory_integrity import chapter_content_hash
from app.writing.candidate_selection import pairwise_judge
from app.writing.requests import ChapterActionRequest

# Two audits of the same text routinely differ by several points, so a smaller
# gap says nothing about which draft reads better.
CLOSE_SCORE_GAP = 6

Audit = Callable[[ChapterActionRequest], Awaitable[dict[str, Any]]]


def average_audit_score(audit: dict[str, Any], earlier_score: Any) -> dict[str, Any]:
    """Score one text by the mean of two readings; findings stay those of ``audit``."""
    try:
        earlier = max(0, min(100, int(earlier_score)))
    except (TypeError, ValueError):
        return audit
    merged = deepcopy(audit)
    latest = int(merged.get("score", 0) or 0)
    merged["score"] = round((latest + earlier) / 2)
    merged["score_readings"] = [earlier, latest]
    return merged


async def confirm_revision_audit(
    chapter_audit: Audit, body: ChapterActionRequest, audit: dict[str, Any], threshold: int
) -> dict[str, Any]:
    """Re-read a draft in full when it passed only on a revision check.

    A revision check looks at the old findings and the changed sentences.  The
    next audit of the accepted chapter is a full one, so accepting on the check
    alone let chapters pass here and fail there with not one word changed.
    """
    if audit.get("audit_mode") != "verify" or not _refinement_candidate_passes(audit, {}, threshold):
        return audit
    full = await chapter_audit(
        body.model_copy(update={"config": {**body.config, "force_full_audit": True}})
    )
    if full.get("fallback"):
        return audit  # the model was unavailable: keep the completed check
    return average_audit_score(full, audit.get("score"))


async def revision_is_better(
    old: dict[str, Any], new: dict[str, Any], *,
    plan_brief: str, settings: dict[str, Any], completion: Callable[..., Any],
) -> tuple[bool, str]:
    """``(new wins, reason)`` for two ``{"draft", "rank"}`` candidates.

    Rank decides first (passing, then hard findings).  Only a close score is
    settled by a blind side-by-side reading; a tie keeps the old draft.
    """
    if old["draft"] == new["draft"]:
        return new["rank"] > old["rank"], ""
    if old["rank"][:2] != new["rank"][:2]:
        return new["rank"] > old["rank"], ""
    gap = new["rank"][2] - old["rank"][2]
    if abs(gap) >= CLOSE_SCORE_GAP:
        return gap > 0, ""
    try:
        verdict = await pairwise_judge(old["draft"], new["draft"], plan_brief, settings, completion)
    except Exception:  # noqa: BLE001 - the comparison is optional; scores decide
        return gap > 0, ""
    return verdict["winner"] == "right", "；".join(verdict.get("reasons", [])[:2])


def what_went_wrong(kept: dict[str, Any], refused: dict[str, Any], reason: str = "") -> list[str]:
    """What the refused revision still had wrong, and what it broke, for whoever tries next."""
    known = {str(item.get("message", "")) for item in _serious_findings(kept)}
    lines = []
    for item in _serious_findings(refused):
        message, quotes = str(item.get("message", ""))[:100], item.get("evidence")
        first = quotes[0] if isinstance(quotes, list) and quotes else ""
        quote = str(first.get("quote", "") if isinstance(first, dict) else first)[:60]
        if message and (item.get("verification") or str(item.get("message", "")) in known):
            note = str(item.get("verification_note", "") or "")
            lines.append(f"这一条没有改掉：{message}" + (f"（{note}）" if note else ""))
        elif message:
            lines.append(f"改出了新毛病：{message}" + (f"，写的是“{quote}”" if quote else ""))
    return [*lines[:6], *([f"两版放在一起读，旧稿更好：{reason[:120]}"] if reason else [])]


def _serious_findings(audit: dict[str, Any]) -> list[dict[str, Any]]:
    local = audit.get("local_checks")
    listed = [*((local.get("issues") or []) if isinstance(local, dict) else []), *(audit.get("issues") or [])]
    return [
        item for item in listed
        if isinstance(item, dict) and str(item.get("severity", "")).lower() in {"high", "medium"}
    ]


def retry_note(attempt: int, best_attempt: int) -> str:
    """Ask for another approach when the last revision was discarded.

    The note also makes the request distinct: an identical request would replay
    the discarded revision from its saved stream instead of writing a new one.
    """
    if attempt == best_attempt:
        return ""
    return f"\n（第 {attempt} 版修订没有变好，已放弃。请换一种改法，重新处理上述问题。）"


def chapter_plan_brief(chapter: dict[str, Any]) -> str:
    route = chapter.get("route") if isinstance(chapter.get("route"), dict) else {}
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    return "\n".join(
        f"{label}：{route.get(key) or plan.get(key)}"
        for key, label in (
            ("goal", "目标"), ("conflict", "阻力"), ("turning_point", "转折"), ("ending_hook", "收束"),
        )
        if route.get(key) or plan.get(key)
    )


def keep_first_draft(chapter: dict[str, Any], first: str, first_score: int, final: str, final_score: int) -> None:
    """Remember the untouched first draft so the author can compare blind.

    Only the author's choice can show whether revising made the chapter better;
    scores from the same critics cannot.
    """
    if not first.strip() or first.strip() == final.strip():
        return
    earlier = chapter.get("blind_trial")
    if isinstance(earlier, dict) and str(earlier.get("first", "")).strip():
        first, first_score = earlier["first"], int(earlier.get("first_score", 0) or 0)
    chapter["blind_trial"] = {
        "first": first[:30000], "first_score": first_score, "final_score": final_score,
        "final_hash": chapter_content_hash(final), "choice": "",
    }
