"""Correct a chapter where it stands: what is still wrong, missing or told in circles.

A chapter passes on its score, so one wrong fact among good pages used to be
locked in, stored in memory and repeated by every later chapter, and a task of
its contract that was never written stayed unwritten.  A chapter that reports
the same few things over and over passes as well, and tires the reader.  Such
a chapter is corrected in place, and once more for what that pass left or
broke; a corrected draft counts only when it still passes and has fewer of
these points left than before.

The small slips the critics quoted go with them: 每页一行 and, two lines on,
今日这一页记了两行.  Each costs hardly a point and is seen by every reader.

Whoever reads the lines around a correction finds slips that were there before
it.  They never speak against the correction, and are what the second pass is
for when nothing else is left.  What the correction broke itself does speak
against it, and is mended before the whole pass is thrown away: five places put
right are worth the sixth.  A place that still will not come right goes back to
what it was, alone.

What a finding says of sentences no correction has touched is true of the draft
from before as well, whoever reports it and however heavy he thinks it.  Of
seven corrections, one line went from 十五日 to 十六日 and back; the reader of
that change thought the old line newly broken, and all seven were lost.

A chapter that does not pass after its revisions is worked on in the same way.
Nine of its twelve faults were gone, the lamp was lit too early now, and the
whole of it was thrown away for that one: here every step stays that leaves it
nearer to passing than it was.

One that has passed is not worked on for ever.  A stick of incense burned
twice as long as it can, which lay in the plan and in no sentence: three passes
tried to mend it, and after the chapter had been made shorter three more tried
the same again.  Forty minutes, and not a word of them was kept.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.review.chapter_edits import ChapterEdit, places_of
from app.review.editorial_policy import _refinement_candidate_passes, accepted_contradictions, hard_findings
from app.review.local_quality import TOLD_AGAIN
from app.review.page_reading import as_it_was, by_the_edit, taken_back, was_there
from app.review.tightening import Tighter
from app.review.weighing import Weighed
from app.story.chapter_contract import unfinished_items
from app.story.echoes import PLAYED_TWICE
from app.story.evidence import CONTRADICTION_CHECKERS, split_draft_units
from app.story.told_often import CIRCLING

Candidate = dict[str, Any]

# A pass may break something itself: 断口毛糙, and two sentences on, put in by it, 断口齐整.
# So a chapter that has passed is corrected once, and once more for that; one that has not may be worth a third.
ROUNDS = 3
ROUNDS_ONCE_SOUND = 2
# How often a line is tried that shows what his choice costs him.
LINES_TRIED = 2


# Twenty minutes went into the last seven points of a chapter without one word on the screen.
MENDING, READING, CUTTING, WEIGHING = "还剩下的毛病正在一处一处改", "改过的地方正在复查", "正在删讲了两遍的话", "正在看关键选择写出分量没有"


def with_word(say: Callable[[str], None], line: str, step: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    """The step, and before it a word of what is being done for whoever looks on."""
    async def run(*given: Any) -> Any:
        say(line)
        return await step(*given)

    return run


def _missing(audit: dict[str, Any]) -> list[dict[str, Any]]:
    """Contract tasks that are not on the page yet, in the shape of findings."""
    return [{"issue_id": line, "message": line} for line in unfinished_items(audit.get("contract_report"))]


def _repeating(audit: dict[str, Any]) -> list[dict[str, Any]]:
    """What the program found told twice, played twice or told in circles."""
    local = audit.get("local_checks")
    found = local.get("issues") if isinstance(local, dict) else None
    return [
        {"issue_id": f"{item['category']}{number or ''}", "message": str(item.get("message", ""))}
        for category in (CIRCLING, PLAYED_TWICE, TOLD_AGAIN)
        for number, item in enumerate(
            row for row in (found if isinstance(found, list) else []) if isinstance(row, dict) and row.get("category") == category
        )
    ]


def _points(audit: dict[str, Any]) -> list[dict[str, Any]]:
    return [*accepted_contradictions(audit), *_missing(audit), *_repeating(audit)]


def small_slips(audit: dict[str, Any]) -> list[dict[str, Any]]:
    """Slips of fact the critics quoted from the page and thought too small to matter."""
    issues = audit.get("issues")
    return [
        item for item in (issues if isinstance(issues, list) else [])
        if isinstance(item, dict) and str(item.get("severity", "")).lower() == "low"
        and str(item.get("checker", "")) in CONTRADICTION_CHECKERS
        and item.get("evidence_verified") and not item.get("needs_review") and not item.get("self_cleared")
    ]


def _in_both(best: Candidate, candidate: Candidate, item: dict[str, Any]) -> bool:
    """Whether a finding is about sentences that stand in the draft it is measured against just the same, unweighed there."""
    draft, before = candidate["draft"], best["draft"]
    old_ids = as_it_was(before, draft, places_of(draft, split_draft_units(draft), item), item)
    weighed = {unit_id for known in _points(best["audit"]) for unit_id in places_of(before, split_draft_units(before), known)}
    return bool(old_ids) and not weighed & set(old_ids)


def _brought(best: Candidate, candidate: Candidate) -> list[dict[str, Any]]:
    """What speaks against a correction: real contradictions and breaks that came in with it."""
    contradictions = accepted_contradictions(candidate["audit"])
    known = {item.get("issue_id") for item in _points(best["audit"])}
    return [
        item for item in [*contradictions, *(item for item in by_the_edit(candidate["audit"]) if item not in contradictions)]
        if item.get("issue_id") not in known and not _in_both(best, candidate, item)
    ]


def _passes(candidate: Candidate, threshold: int) -> bool:
    return _refinement_candidate_passes(candidate["audit"], candidate["contract"], threshold)


def _nearer(best: Candidate, candidate: Candidate) -> bool:
    """Of two drafts that do not pass, the one with fewer hard findings; then the higher score, then fewer points."""
    def place(one: Candidate) -> tuple[int, int, int]:
        audit = one["audit"]
        return -len(hard_findings(audit)), int(audit.get("score", 0) or 0), -len(_points(audit)) - len(small_slips(audit))

    return place(candidate) > place(best)


def _improved(best: Candidate, candidate: Candidate, threshold: int) -> bool:
    """Fewer real points, or as many as before and fewer small slips; and nothing that weighs more than what is gone."""
    if not _passes(best, threshold):
        return _passes(candidate, threshold) or _nearer(best, candidate)
    points, slips = _points(best["audit"]), small_slips(best["audit"])
    left = [item for item in _points(candidate["audit"]) if not _in_both(best, candidate, item)]
    contradictions = [item for item in accepted_contradictions(candidate["audit"]) if not _in_both(best, candidate, item)]
    known = {item.get("issue_id") for item in slips}
    small = [item for item in small_slips(candidate["audit"]) if not was_there(item) or item.get("issue_id") in known]
    return (
        (len(left) < len(points) or (len(left) == len(points) and len(small) < len(slips)))
        and len(contradictions) <= len(accepted_contradictions(best["audit"]))
        and _passes(candidate, threshold)
    )


def _without_the_break(first: Candidate, spoiled: Candidate) -> str:
    """The corrected draft with only the places put back that its corrections broke."""
    draft = spoiled["draft"]
    units = split_draft_units(draft)
    broken = [item for item in _brought(first, spoiled) if str(item.get("severity", "")).lower() != "low"]
    return taken_back(first["draft"], draft, {unit_id for item in broken for unit_id in places_of(draft, units, item)})


async def correct_in_place(
    best: Candidate,
    threshold: int,
    *,
    mend: Callable[[str, dict[str, Any]], Awaitable[ChapterEdit]],
    read: Callable[[str], Awaitable[Candidate]],
) -> tuple[Candidate, list[dict[str, Any]], list[dict[str, Any]]]:
    """``(draft to keep, points corrected, points left)``."""
    corrected: list[dict[str, Any]] = []
    first = at_work = best

    def keep(candidate: Candidate) -> bool:
        nonlocal best, corrected
        if not _improved(best, candidate, threshold):
            return False
        remaining = {item.get("issue_id") for item in [*_points(candidate["audit"]), *small_slips(candidate["audit"])]}
        corrected += [
            item for item in [*_points(best["audit"]), *small_slips(best["audit"])]
            if item.get("issue_id") not in remaining and item not in by_the_edit(best["audit"])
        ]
        best = candidate
        return True

    for number in range(ROUNDS_ONCE_SOUND if _passes(best, threshold) else ROUNDS):
        points, slips = _points(at_work["audit"]), small_slips(at_work["audit"])
        if _passes(at_work, threshold) and not points and not (slips if number == 0 else [item for item in slips if was_there(item)]):
            break
        mended = await mend(at_work["draft"], at_work["audit"])
        if not mended.changed:
            break
        candidate = await read(mended.draft)
        kept = keep(candidate)
        at_work = candidate
        if not kept and not _brought(best, candidate):
            break
    # What would not come right goes back to what it was, and the other corrections stay.
    whole = _without_the_break(first, at_work)
    if whole not in {at_work["draft"], best["draft"], first["draft"]}:
        keep(await read(whole))
    return best, corrected, _points(best["audit"])


def _as_sound(best: Candidate, candidate: Candidate, threshold: int) -> bool:
    """Whether a passed chapter that was changed for its style is as right as it was before."""
    real = [item for item in _points(candidate["audit"]) if not _in_both(best, candidate, item)]
    broken = [item for item in _brought(best, candidate) if str(item.get("severity", "")).lower() != "low"]
    return not broken and len(real) <= len(_points(best["audit"])) and _passes(candidate, threshold)


async def tightened_draft(
    best: Candidate,
    threshold: int,
    *,
    tighten: Callable[[str], Awaitable[Tighter]],
    read: Callable[[str], Awaitable[Candidate]],
) -> tuple[Candidate, list[dict[str, Any]]]:
    """``(draft to keep, cuts that stayed)``: a sound chapter without what it says twice, or as it was.

    A sentence that is gone can be missed.  The new text is read like one that
    was corrected; a cut that breaks something is put back, and a chapter that
    is no longer sound is not kept for being shorter.  Nothing is mended here:
    what was left over from the corrections had its turn there.
    """
    shorter = await tighten(best["draft"])
    if not shorter.changed:
        return best, []
    candidate = await read(shorter.draft)
    if not _as_sound(best, candidate, threshold):
        whole = _without_the_break(best, candidate)
        if whole in {candidate["draft"], best["draft"]}:
            return best, []
        candidate = await read(whole)
        if not _as_sound(best, candidate, threshold):
            return best, []
    return candidate, [row for row in shorter.kept if row["old"].strip() not in candidate["draft"]]


async def weighed_draft(
    best: Candidate,
    threshold: int,
    *,
    weigh: Callable[[str, list[str]], Awaitable[Weighed]],
    read: Callable[[str], Awaitable[Candidate]],
) -> tuple[Candidate, Weighed]:
    """``(draft to keep, where he weighs his choice)``: a sound chapter in which the reader sees what the choice costs.

    A line that is at odds with the pages around it is tried once more, with what was wrong with it.
    """
    refused: list[str] = []
    for _attempt in range(LINES_TRIED):
        shown = await weigh(best["draft"], refused)
        if not shown.added:
            return best, shown
        candidate = await read(shown.draft)
        if _as_sound(best, candidate, threshold):
            return candidate, shown
        why = "；".join(str(item.get("message", "")) for item in _brought(best, candidate)[:2]) or "放进去以后和前后文对不上"
        refused.append(f"“{shown.added}”：{why}")
    return best, Weighed(best["draft"])


def weighed_event(number: int, shown: Weighed) -> tuple[str, str]:
    return f"第 {number} 章：主角做关键选择以前补了一笔他舍不得什么：{shown.added}", "success"


def tightened_event(number: int, cuts: list[dict[str, Any]]) -> tuple[str, str]:
    gone = sum(len(row["old"]) - len(row["new"]) for row in cuts)
    return (
        f"第 {number} 章删去 {len(cuts)} 处讲了两遍或替读者说破的话，共 {gone} 字（" + "；".join(row["why"][:30] for row in cuts[:3]) + "）",
        "success",
    )


def step_event(number: int, before: Candidate, after: Candidate, passed: bool) -> tuple[str, str]:
    """What going on from the best draft has done for a chapter that did not pass."""
    was, now = (int(one["audit"].get("score", 0) or 0) for one in (before, after))
    return (
        f"第 {number} 章接着一处一处改：{was} 分改到 {now} 分，" + ("过审了" if passed else "还没有过线，改好的几处都留下"),
        "success" if passed else "warning",
    )


def correction_event(number: int, corrected: list[dict[str, Any]], left: list[dict[str, Any]]) -> tuple[str, str]:
    def shown(items: list[dict[str, Any]]) -> str:
        return "；".join(str(item.get("message", ""))[:50] for item in items[:2])

    if corrected:
        return (
            f"第 {number} 章已过审，又改好了 {len(corrected)} 处写错、漏写或来回说的地方（{shown(corrected)}）"
            + (f"；还有 {len(left)} 处没改好，已留作提醒" if left else ""),
            "warning" if left else "success",
        )
    return f"第 {number} 章已过审，但有 {len(left)} 处写错、漏写或来回说，改过一次没有改好，已留作提醒（{shown(left)}）", "warning"
