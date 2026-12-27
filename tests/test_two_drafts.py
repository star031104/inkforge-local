"""Which of two drafts stays, and what is known about it afterwards."""
from __future__ import annotations

import asyncio

import pytest

from app.director.draft_choice import (
    IN_BOTH,
    corrected_from,
    revision_is_better,
    what_went_wrong,
    with_what_both_have,
)
from app.review.page_reading import BY_THE_EDIT, WAS_THERE

OLD = "\n".join([
    "豆子从阶上下来，说四十一。", "鼓响了三通。", "他点上香，插进石缝里。", "香还差两指才烧到头。",
    "他把刻数记在纸角。", "崔守拙挑了挑灯。", "两个人都没有说话。", "他下了台。",
])
# The second draft: the first one with one sentence put right.
NEW = OLD.replace("豆子从阶上下来，说四十一。", "豆子数着阶上来，说四十一。")


def _finding(number: int, *ids: str, severity: str = "medium", **extra) -> dict:
    return {"issue_id": f"I{number}", "checker": "timeline", "category": f"第{number}类", "severity": severity,
            "message": f"第{number}处写错了", "evidence_ids": list(ids), "evidence": [{"id": unit_id} for unit_id in ids], **extra}


def _candidate(draft: str, score: int, *issues: dict) -> dict:
    return {"draft": draft, "rank": (score >= 85, 0, score), "audit": {"score": score, "issues": list(issues)}}


def test_a_corrected_draft_is_known_by_the_sentences_it_kept():
    assert corrected_from(OLD, NEW) and corrected_from(OLD, OLD.replace("\n", "\n\n"))
    assert not corrected_from(OLD, "他没有点香。\n台上没有人。\n鼓没有响。") and not corrected_from("", OLD)


@pytest.mark.parametrize("old, new, better", [
    ((80, 2), (81, 2), True), ((80, 2), (80, 1), True), ((80, 2), (80, 2), False), ((81, 1), (80, 0), False),
])
def test_of_a_text_corrected_in_places_the_findings_say_which_is_better(old, new, better):
    """Eight sentences had been put right, and both drafts were laid before somebody who names the first one he is shown."""
    async def judge(*_args, **_kwargs):
        raise AssertionError("a corrected draft is not compared side by side")

    candidates = (_candidate(text, score, *(_finding(number, "P1-S1") for number in range(found)))
                  for text, (score, found) in ((OLD, old), (NEW, new)))
    assert asyncio.run(revision_is_better(*candidates, plan_brief="", settings={}, completion=judge)) == (better, "")


def test_what_the_second_reading_found_in_both_drafts_is_a_fault_of_both():
    kept = _candidate(OLD, 84, _finding(1, "P8-S1"))
    stick, moved = _finding(4, "P4-S1"), _finding(5, "P1-S1", severity="high")
    audit = with_what_both_have(kept, _candidate(NEW, 82, stick, moved, _finding(1, "P8-S1")))
    assert [(item["issue_id"], item.get(IN_BOTH, False)) for item in audit["issues"]] == [("I1", False), ("I4", True)]
    assert audit["score"] == 76, "a medium finding more, and it costs what it always costs"
    assert audit["issues"][1]["evidence"][0]["quote"] == "香还差两指才烧到头。"
    assert kept["audit"]["score"] == 84 and len(kept["audit"]["issues"]) == 1, "the audit passed in stays as it was"
    # The proof-reader of a corrected chapter calls it a fault of the correction; in the old draft it was there before.
    late = with_what_both_have(kept, _candidate(NEW, 82, {**stick, "category": BY_THE_EDIT}))
    assert late["issues"][1]["category"] == WAS_THERE and late["score"] == 84
    assert with_what_both_have(kept, _candidate(NEW, 82, moved)) is kept["audit"]


def test_a_shorter_draft_keeps_its_places():
    """What stands in both drafts is found where it stands in the one that stays, not where the other one had it."""
    longer = NEW.replace("鼓响了三通。", "风停了。\n鼓响了三通。")
    audit = with_what_both_have(_candidate(OLD, 90), _candidate(longer, 82, _finding(2, "P6-S1")))
    assert audit["issues"][0]["evidence_ids"] == ["P5-S1"] and audit["issues"][0]["evidence"][0]["quote"] == "他把刻数记在纸角。"


def test_nobody_is_blamed_for_what_he_had_not_been_asked_to_mend():
    refused = {"score": 70, "issues": [_finding(4, "P4-S1"), _finding(6, "P1-S1")]}
    kept = with_what_both_have(_candidate(OLD, 84), {"draft": NEW, "audit": {"issues": [_finding(4, "P4-S1")]}})
    assert what_went_wrong(kept, refused) == ["改出了新毛病：第6处写错了"]
