"""Questions that do not wait for each other are asked at once, wherever the endpoint can take it."""
from __future__ import annotations

import asyncio

import pytest

from app.story.memory_extraction import EVERY_CHAPTER, MEMORY_STAGES, extract_staged_memory

CLOUD = {"base_url": "https://api.example.com/v1"}
HOME = {"base_url": "http://127.0.0.1:8080/v1"}


class Desk:
    """Answers every stage and keeps count of how many were open at the same time."""

    def __init__(self, refuses: str = "") -> None:
        self.refuses, self.open, self.most, self.asked = refuses, 0, 0, []

    async def __call__(self, settings, messages, **_kwargs):
        label = messages[-1]["content"].split("】", 1)[0].removeprefix("【当前阶段：")
        self.asked.append(label)
        self.open += 1
        self.most = max(self.most, self.open)
        for _ in range(5):
            await asyncio.sleep(0)
        self.open -= 1
        if label == self.refuses:
            raise ValueError("坏的 JSON")
        return {"summary": "潮水退了。", "scene_settlement": {"closing_state": "灯还亮着"}, "facts": [{"text": "灯是红的"}]}, []


def test_the_books_are_kept_at_once_after_the_first_stage() -> None:
    desk = Desk()
    result = asyncio.run(extract_staged_memory(CLOUD, "正文", {}, completion=desk))
    assert desk.asked[0] == MEMORY_STAGES[0].label and desk.most == len(EVERY_CHAPTER) - 1
    assert [item["stage"] for item in result["extraction_stages"]] == [stage.name for stage in EVERY_CHAPTER]
    assert result["summary"] == "潮水退了。" and result["facts"] == [{"text": "灯是红的"}] and result["failed_stages"] == []


def test_a_local_model_is_asked_one_thing_after_the_other() -> None:
    desk = Desk()
    asyncio.run(extract_staged_memory(HOME, "正文", {}, completion=desk))
    assert desk.most == 1 and desk.asked == [stage.label for stage in EVERY_CHAPTER]


def test_one_lost_stage_costs_the_others_nothing() -> None:
    lost = next(stage for stage in MEMORY_STAGES if stage.name == "relations")
    result = asyncio.run(extract_staged_memory(CLOUD, "正文", {}, completion=Desk(refuses=lost.label)))
    assert result["failed_stages"] == ["relations"] and result["facts"] == [{"text": "灯是红的"}]


def test_the_first_stage_is_still_the_one_that_must_not_fail() -> None:
    with pytest.raises(ValueError, match="坏的 JSON"):
        asyncio.run(extract_staged_memory(CLOUD, "正文", {}, completion=Desk(refuses=MEMORY_STAGES[0].label)))
