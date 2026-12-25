"""One mistake several critics report costs the chapter once."""
from __future__ import annotations

import asyncio

from app.review.focused_critics import _unit_ids, run_focused_critics
from app.review.same_findings import cited, merge_same

DRAFT = "宋九从底册夹层里抽出抄件，压在膝上。\n两份抄件写的都是三刻。\n他蹲下去，又从底册夹层里抽出抄件。\n裴让之说十七册都在。"
ORDER = ["P1-S1", "P2-S1", "P3-S1", "P4-S1"]


def _finding(checker: str, severity: str, message: str, *ids: str, **extra) -> dict:
    return {"checker": checker, "category": checker, "severity": severity, "message": message, "evidence_ids": list(ids), **extra}


TWICE = _finding("character", "medium", "同一份抄件从底册夹层抽出两次，动作重复", "P1-S1", "P3-S1")


def test_reports_of_one_mistake_become_one():
    issues = [
        TWICE,
        _finding("facts", "high", "抄件已经抽出，后面又从底册夹层抽出一次", "P1-S1", "P3-S1"),
        _finding("timeline", "low", "先抽出，再抽出，没有放回去", "P1-S1~P3-S1"),
        _finding("facts", "medium", "裴让之说十七册都在，可是只点了十六册", "P4-S1"),
        _finding("pov", "low", "宋九看不到裴让之心里想什么", "P1-S1", "P2-S1"),
    ]
    kept = merge_same(issues, ORDER)
    assert [item["checker"] for item in kept] == ["facts", "timeline", "facts", "pov"], "the order of the report stays"
    assert kept[0]["severity"] == "high" and kept[0]["also_found_by"] == ["character"]
    assert cited(issues[2], ORDER) == {"P1-S1", "P2-S1", "P3-S1"} and cited({"evidence_ids": ["P9-S9"]}, ORDER) == set()
    assert merge_same([{"message": "没有写句子"}, {"message": "没有写句子"}], ORDER) == [{"message": "没有写句子"}] * 2
    # A known finding keeps its number when a later round words it more sharply.
    known = {**TWICE, "issue_id": "I3"}
    merged = merge_same([known, _finding("facts", "high", "抄件从底册夹层抽出两次", "P1-S1", "P3-S1")], ORDER)
    assert len(merged) == 1 and merged[0]["severity"] == "high" and merged[0]["issue_id"] == "I3"
    assert "also_found_by" not in TWICE


def test_the_chapter_pays_once():
    blocks = {key: "资料" for key in ("characters", "epistemic", "facts", "narrative", "route", "threads", "rules", "world")}
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages)
        return {"issues": [{**TWICE, "checker": "", "category": ""}]}, []

    assert _unit_ids(DRAFT) == ORDER
    result, _warnings = asyncio.run(run_focused_critics({}, blocks, DRAFT, completion=completion, draft=DRAFT, budget="full"))
    assert len(asked) == 5 and len(result["issues"]) == 1 and result["score"] == 92
    assert len(result["issues"][0]["also_found_by"]) == 4 and result["issues"][0]["issue_id"] == "I1"
