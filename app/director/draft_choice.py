"""Keep the better draft and accept it on one consistent audit standard.

A draft with eight sentences put right was laid beside the one it was made
from, and whoever compared the two called the first he was shown the better
one, whichever it was.  So the old draft stayed, with all eight mistakes, and
two faults the second reading had found in both of them were forgotten with
the draft that was refused.  Of a text that is corrected line by line the
findings say which one is better; only two different texts are compared side
by side.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from copy import deepcopy
from difflib import SequenceMatcher
from typing import Any

from app.review.chapter_edits import places_of
from app.review.editorial_policy import _refinement_candidate_passes
from app.review.page_reading import BY_THE_EDIT, WAS_THERE, as_it_was
from app.review.same_findings import merge_same, without_the_rest
from app.story.evidence import _resolve_ids, penalty_total, split_draft_units
from app.story.memory_integrity import chapter_content_hash
from app.writing.candidate_selection import pairwise_judge
from app.writing.requests import ChapterActionRequest

# Two audits of different texts routinely differ by several points, so a smaller
# gap says nothing about which draft reads better.
CLOSE_SCORE_GAP = 6
# So many of its sentences word for word, and a draft is the other one corrected.
SAME_TEXT = 0.5
# A finding that came over from the reading of another draft.
IN_BOTH = "stands_in_both"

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


def corrected_from(old: str, new: str) -> bool:
    """Whether ``new`` is ``old`` with some of its sentences changed, and not another text."""
    before, now = (["".join(sentence.split()) for *_place, sentence in split_draft_units(text)] for text in (old, new))
    same = sum(block.size for block in SequenceMatcher(None, before, now, autojunk=False).get_matching_blocks())
    return same >= SAME_TEXT * max(len(before), len(now), 1)


def with_what_both_have(kept: dict[str, Any], other: dict[str, Any], weights: dict[str, Any] | None = None) -> dict[str, Any]:
    """The audit of ``kept`` with what the reading of ``other`` found in sentences that stand in both.

    No reading of a chapter finds everything.  What only the second one saw is
    as old as the sentence it is about: it must not speak against the draft
    that was read later, and it has to be corrected whichever of them stays.
    """
    audit, draft, later = kept["audit"], kept["draft"], other["draft"]
    known = {item.get("issue_id") for item in _listed(audit)} - {None, ""}
    units = split_draft_units(later)
    found = []
    for item in _listed(other["audit"]):
        ids = [] if item.get("issue_id") in known else as_it_was(draft, later, places_of(later, units, item), item)
        if not ids:
            continue
        category = WAS_THERE if item.get("category") == BY_THE_EDIT else item.get("category")
        found.append({**item, "category": category, "evidence_ids": ids, "evidence": _resolve_ids(draft, ids), IN_BOTH: True})
    if not found:
        return audit
    issues = without_the_rest(merge_same(deepcopy([*_listed(audit), *found]), [unit_id for unit_id, *_rest in split_draft_units(draft)]))
    lost = penalty_total(issues, weights) - penalty_total(_listed(audit), weights)
    return {**audit, "issues": issues, "score": max(0, int(audit.get("score", 0) or 0) - max(0, lost))}


async def revision_is_better(
    old: dict[str, Any], new: dict[str, Any], *,
    plan_brief: str, settings: dict[str, Any], completion: Callable[..., Any],
) -> tuple[bool, str]:
    """``(new wins, reason)`` for two ``{"draft", "rank", "audit"}`` candidates.

    Rank decides first (passing, then hard findings).  A draft corrected in
    places is the better one as soon as its audit says so by one point or one
    finding.  Another text that comes close is settled by a blind side-by-side
    reading, and a tie keeps the old draft.
    """
    if old["draft"] == new["draft"]:
        return new["rank"] > old["rank"], ""
    if old["rank"][:2] != new["rank"][:2]:
        return new["rank"] > old["rank"], ""
    gap = new["rank"][2] - old["rank"][2]
    if corrected_from(old["draft"], new["draft"]):
        fewer = len(_listed(new.get("audit"))) < len(_listed(old.get("audit")))
        return gap > 0 or (gap == 0 and fewer), ""
    if abs(gap) >= CLOSE_SCORE_GAP:
        return gap > 0, ""
    try:
        verdict = await pairwise_judge(old["draft"], new["draft"], plan_brief, settings, completion)
    except Exception:  # noqa: BLE001 - the comparison is optional; scores decide
        return gap > 0, ""
    return verdict["winner"] == "right", "；".join(verdict.get("reasons", [])[:2])


def _listed(audit: Any) -> list[dict[str, Any]]:
    issues = audit.get("issues") if isinstance(audit, dict) else None
    return [item for item in (issues if isinstance(issues, list) else []) if isinstance(item, dict)]


def what_went_wrong(kept: dict[str, Any], refused: dict[str, Any], reason: str = "") -> list[str]:
    """What the refused revision still had wrong, and what it broke, for whoever tries next.

    What stands in both drafts is on the list of the kept one by now, and nobody had been asked to mend it.
    """
    known = {str(item.get("message", "")) for item in _serious_findings(kept)}
    both = {str(item.get("message", "")) for item in _listed(kept) if item.get(IN_BOTH)}
    lines = []
    for item in _serious_findings(refused):
        if str(item.get("message", "")) in both:
            continue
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
