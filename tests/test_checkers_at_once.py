"""How many readings an audit takes, and which of them run together."""
from __future__ import annotations

import asyncio

import pytest

from app.review.focused_critics import choose_budget, run_focused_critics
from app.story.evidence import number_draft

BLOCKS = {
    "characters": "宋九：书手", "epistemic": "宋九不知道推他的人", "facts": "宋九右手两指断了", "narrative": "视角：第三人称",
    "route": "目标：量水", "threads": "潮牌在谁手里", "rules": "没有钟表", "world": "望潮台四十一级",
}
DRAFT = "[P1-S1] 宋九蹲在滩边量水。"
CLOUD = {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"}
LOCAL = {"base_url": "http://127.0.0.1:8080/v1", "model": "qwen"}


def _watch(broken: int = 0, error: Exception | None = None):
    state = {"open": 0, "most": 0, "asked": 0, "alone": True}

    async def completion(_settings, _messages, **_options):
        state["asked"] += 1
        number = state["asked"]
        state["open"] += 1
        state["most"] = max(state["most"], state["open"])
        if number == 2:
            state["alone"] = state["open"] == 1
        await asyncio.sleep(0.01)
        state["open"] -= 1
        if number == broken:
            raise error or ValueError("模型没有回答")
        return {"issues": []}, []

    return state, completion


def _run(settings: dict, completion) -> dict:
    return asyncio.run(run_focused_critics(settings, BLOCKS, DRAFT, completion=completion, budget="full"))[0]


def test_the_first_checker_fills_the_cache_for_the_others():
    state, completion = _watch()
    result = _run(CLOUD, completion)
    assert state["asked"] >= 4 and state["most"] == state["asked"] - 1 and state["alone"], "the first one had ended"
    assert [item["status"] for item in result["checkers"]].count("completed") == state["asked"]
    state, completion = _watch()
    _run(LOCAL, completion)
    assert state["most"] == 1


def test_one_checker_without_an_answer_does_not_sink_the_others():
    for settings in (CLOUD, LOCAL):
        state, completion = _watch(broken=3)
        result = _run(settings, completion)
        states = [item["status"] for item in result["checkers"]]
        assert states.count("failed") == 1 and states.count("completed") == state["asked"] - 1
        state, completion = _watch(broken=3, error=RuntimeError("程序自己的错"))
        with pytest.raises(RuntimeError):
            _run(settings, completion)
        assert state["open"] == 0, "nothing is left running"


def test_one_reading_that_reasons_stands_for_all_five():
    risky, plain = {"level": "high"}, {**CLOUD, "think_checks": False}
    assert [choose_budget("auto", risky, settings) for settings in (CLOUD, plain, LOCAL)] == ["merged", "full", "full"]
    assert choose_budget("full", None, CLOUD) == "full" and choose_budget("auto", {"level": "low"}, plain) == "merged"
    slip = {"checker": "facts", "severity": "high", "message": "左右手写反", "evidence_ids": ["P1-S1"], "authority_evidence": "宋九右手两指断了"}
    asked: list[str] = []

    async def completion(_settings, _messages, **options):
        asked.append(options["think"])
        return {"issues": [slip]}, []

    def calls(settings: dict) -> int:
        asked.clear()
        asyncio.run(run_focused_critics(
            settings, BLOCKS, DRAFT, completion=completion, budget="merged", escalate_on=("high",), draft="宋九用右手提着桶。",
        ))
        return len(asked)

    assert calls(CLOUD) == 2 and asked == ["think_checks"] * 2, "beside it one goes through the page"
    assert calls(plain) == 7 and calls(LOCAL) == 6


def test_a_revision_is_verified_and_its_new_lines_read_at_the_same_time():
    first = "宋九蹲在滩边量水。潮水漫过第二道木桩。豆子在台上数着台阶。崔守拙敲了三通鼓。钟四娘牵着绳子站在塘上。"
    second = first.replace("宋九蹲在滩边量水。", "宋九左手扶着竿子，在滩边量水。")
    slip = {"checker": "facts", "severity": "medium", "message": "没有写左手", "evidence_ids": ["P1-S1"], "authority_evidence": "宋九右手两指断了"}
    for settings, most in ((CLOUD, 3), (LOCAL, 1)):
        state = {"open": 0, "most": 0}

        async def completion(_settings, messages, state=state, **_options):
            state["open"] += 1
            state["most"] = max(state["most"], state["open"])
            await asyncio.sleep(0.01)
            state["open"] -= 1
            verify, checks = ("上一轮问题清单" in messages[-1]["content"]), ("一句一句校读" not in messages[-1]["content"])
            seen = checks and "宋九蹲在滩边量水" in messages[1]["content"]
            return ({"results": [{"id": "I1", "status": "resolved"}]} if verify else {"issues": [slip] if seen else []}), []

        def audit(text: str, settings=settings, completion=completion) -> dict:
            return asyncio.run(run_focused_critics(
                settings, BLOCKS, number_draft(text), completion=completion, budget="merged", draft=text, audit_key=f"at-once-{most}",
            ))[0]

        audit(first)
        state["most"] = 0
        result = audit(second)
        assert result["audit_mode"] == "verify" and state["most"] == most
        assert [item["issue_id"] for item in result["resolved_issues"]] == ["I1"]
