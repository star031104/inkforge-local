"""A consistency finding needs a prior assertion and no bridging sentence."""
from __future__ import annotations

from app.story.evidence import apply_contradiction_conditions


def test_finding_with_prior_and_no_transition_stays_high():
    issue = {"checker": "facts", "severity": "high", "authority_evidence": "第2章：青霜剑已沉江", "transition": "无"}
    assert apply_contradiction_conditions(issue)["severity"] == "high"
    assert "needs_review" not in issue


def test_bridging_sentence_turns_finding_into_review_note():
    issue = {"checker": "character", "severity": "high", "authority_evidence": "第5章：左臂骨折",
             "transition": "养伤三月后，她已能提剑"}
    apply_contradiction_conditions(issue)
    assert issue["severity"] == "low" and issue["needs_review"] and issue["original_severity"] == "high"


def test_missing_prior_caps_high_at_medium():
    issue = {"checker": "timeline", "severity": "high", "message": "时间顺序可疑"}
    apply_contradiction_conditions(issue)
    assert issue["severity"] == "medium" and issue["needs_review"]


def test_pov_and_style_findings_are_untouched():
    issue = {"checker": "pov", "severity": "high"}
    assert apply_contradiction_conditions(issue) == {"checker": "pov", "severity": "high"}
