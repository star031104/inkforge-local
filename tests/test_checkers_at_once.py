"""A cloud endpoint gets the first checker alone and the others together; a local model takes them in turn."""
from __future__ import annotations

import asyncio

import pytest

from app.review.focused_critics import run_focused_critics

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
