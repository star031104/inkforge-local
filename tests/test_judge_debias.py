"""Pairwise judging shows equal-length excerpts and reports bias risks."""
from __future__ import annotations

import asyncio

from app.llm.structured_output import CHECK
from app.review.calibration import calibration_stats, pair_agreement
from app.writing.candidate_selection import equal_length_excerpts, model_family_name, pairwise_judge


def test_excerpts_are_cut_to_the_shorter_draft():
    short, long = "短" * 800, "长" * 5000
    first, second = equal_length_excerpts(short, long)
    assert len(first) == 800 and abs(len(second) - len(first)) < 20


def test_pairwise_reports_length_ratio_and_same_family():
    prompts, thinking = [], []

    async def completion(settings, messages, **kwargs):
        prompts.append(messages[-1]["content"])
        thinking.append(kwargs.get("think"))
        return {"winner": "A" if "长" in messages[-1]["content"].split("【候选A】")[1][:5] else "B",
                "scores": {"A": 40, "B": 30}, "reasons": ["更完整"]}, []

    verdict = asyncio.run(pairwise_judge(
        "长" * 3000, "短" * 1000, "目标", {"model": "deepseek-v4-flash"}, completion,
    ))
    assert "篇幅差异不是评判依据" in prompts[0]
    assert thinking == [CHECK, CHECK], "asked for a letter at once, he named the first draft 28 times out of 28"
    assert verdict["winner"] == "left" and verdict["length_ratio"] == 3.0
    assert any("同一家族" in item for item in verdict["judge_warnings"])
    assert any("明显更长" in item for item in verdict["judge_warnings"])
    assert model_family_name("Qwen/qwen3-32b") == "qwen"


def test_pair_agreement_flags_unreliable_scores():
    agreeing = [{"human_score": 50 + 5 * i, "ai_score": 40 + 5 * i} for i in range(6)]
    assert pair_agreement(agreeing)["agreement"] == 1.0 and pair_agreement(agreeing)["reliable"] is True
    reversed_ = [{"human_score": 50 + 5 * i, "ai_score": 90 - 5 * i} for i in range(6)]
    assert pair_agreement(reversed_)["reliable"] is False
    stats = calibration_stats([
        {"chapter_id": f"c{i}", "draft_hash": f"h{i}", "human_score": 50 + 5 * i, "ai_score": 40 + 5 * i, "issues": []}
        for i in range(6)
    ])
    assert stats["judge_reliability"]["pairs"] == 15
