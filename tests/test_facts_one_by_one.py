"""Every fact a chapter may not write wrong gets its own answer from the critics."""
from __future__ import annotations

import asyncio

from app.review.focused_critics import _last_runs, broken_facts, run_focused_critics
from app.review.same_findings import merge_same
from app.story.chapter_contract import build_contract, render_contract
from app.story.evidence import number_draft

CHAPTER = {
    "id": "c1",
    "plan": {
        "goal": "查看借条", "grounds": ["真正的大潮比官历早"],
        "must_keep": ["宋九右手两指断了", "旧簿十七册锁在箱里"],
        "hard_facts": ["旧簿十七册锁在箱里", "钥匙在裴让之袖中"],
    },
}
DRAFT = "裴让之把箱盖掀开，匣里躺着九册。\n宋九从架上抽出另一册，用左手翻开。\n裴让之合上箱盖，没有说话。"
CLOUD = {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"}


def _blocks() -> dict[str, str]:
    return {"route": render_contract(CHAPTER), "characters": "宋九：书手", "rules": "没有钟表"}


def _audit(answers: list[dict], draft: str = DRAFT, key: str = "") -> tuple[dict, list[dict]]:
    asked: list[dict] = []

    async def completion(_settings, messages, **options):
        asked.append({"text": messages[-1]["content"], **options})
        return answers[min(len(asked), len(answers)) - 1], []

    result, _warnings = asyncio.run(run_focused_critics(
        CLOUD, _blocks(), number_draft(draft), completion=completion, budget="merged", draft=draft, audit_key=key,
    ))
    return result, asked


def test_the_facts_of_a_contract_are_numbered_through():
    text = render_contract(CHAPTER)
    assert "\nF1 真正的大潮比官历早\n" in text and "\nF2 宋九右手两指断了\nF3 旧簿十七册锁在箱里\n" in text
    assert "\nF4 钥匙在裴让之袖中" in text and text.count("旧簿十七册锁在箱里") == 1
    assert [item["id"] for item in build_contract(CHAPTER)["tasks"]] == ["C1"]


def test_only_a_fact_the_draft_tells_differently_is_a_finding():
    states = [
        {"id": "F1", "status": "absent"}, {"id": "F2", "status": "kept", "evidence_ids": ["P2-S1"]},
        {"id": "f3", "draft_says": "匣里躺着九册", "status": "broken", "evidence_ids": ["P1-S1"]},
        {"id": "F9", "draft_says": "没有这一条", "status": "broken", "evidence_ids": ["P1-S1"]},
        {"id": "F4", "status": "broken"}, "坏数据",
    ]
    result, asked = _audit([{"fact_status": states, "issues": []}])
    assert len(asked) == 2 and asked[0]["max_tokens"] == 1600 + 4 * 50, "the facts, and the page itself"
    issue, = result["issues"]
    assert issue["checker"] == "facts" and issue["severity"] == "medium" and issue["evidence_ids"] == ["P1-S1"]
    assert issue["authority_evidence"] == "旧簿十七册锁在箱里" and "匣里躺着九册" in issue["message"]
    assert broken_facts({"fact_status": "坏数据"}, _blocks()) == [] == broken_facts({}, _blocks())


def test_a_mistake_reported_both_ways_counts_once():
    loose = {
        "checker": "facts", "severity": "high", "message": "借条一段里册数少了八册", "evidence_ids": ["P1-S1"],
        "authority_evidence": "旧簿十七册锁在箱里", "transition": "无",
    }
    broken = {"id": "F3", "draft_says": "匣里躺着九册", "status": "broken", "evidence_ids": ["P1-S1"]}
    result, _asked = _audit([{"fact_status": [broken], "issues": [loose]}])
    assert [item["severity"] for item in result["issues"]] == ["high"] and result["issues"][0]["also_found_by"]
    # Without a fact to compare, two remarks about one sentence stay two.
    bare = [{**loose, "authority_evidence": "无"}, {**loose, "authority_evidence": "无", "message": "人物没有理由掀开箱盖"}]
    assert len(merge_same(bare, ["P1-S1"])) == 2


def test_a_correction_is_checked_against_the_facts_too():
    _last_runs.clear()
    first = {"issues": [{"checker": "pov", "severity": "medium", "message": "越界", "evidence_ids": ["P3-S1"]}], "fact_status": []}
    _audit([first], key="k")
    mended = DRAFT.replace("裴让之合上箱盖，没有说话。", "裴让之合上箱盖，把钥匙搁在案上。")
    verdict = {"results": [{"id": "I1", "status": "resolved"}]}
    delta = {"issues": [], "fact_status": [
        {"id": "F3", "draft_says": "九册", "status": "broken", "evidence_ids": ["P1-S1"]},
        {"id": "F4", "draft_says": "钥匙搁在案上", "status": "broken", "evidence_ids": ["P3-S1"]},
    ]}
    result, asked = _audit([verdict, delta, {"issues": []}], draft=mended, key="k")
    assert result["audit_mode"] == "verify" and len(asked) == 3
    assert [item["authority_evidence"] for item in result["issues"]] == ["钥匙在裴让之袖中"], "old sentences were read before"
