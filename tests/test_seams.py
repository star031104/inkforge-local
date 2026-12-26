"""What a local correction does to the sentences around it, which nobody touched."""
from __future__ import annotations

import asyncio

import pytest

from app.planning.prompts import CHAPTER_PLAN_PROMPT
from app.review import focused_critics
from app.review.chapter_edits import EDIT_SYSTEM
from app.review.focused_critics import BLOCK_LABELS, beside_changed, removed_units, run_focused_critics
from app.story.evidence import number_draft

CLOUD = {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"}
LOCAL = {"base_url": "http://127.0.0.1:8080/v1", "model": "local"}
ASKED, SILENT = "“守门的周老？”", "老人抬了抬眼，没应，也没否认。"
TOLD = "老人开口：“我姓周，周守门，守了三十年。”"
LINES = [*(f"伙计点第{number}盏灯。" for number in range(1, 13)), ASKED, SILENT, *(f"他又数到第{number}级。" for number in range(1, 25))]
DRAFT = "\n\n".join(LINES)
MENDED = DRAFT.replace(ASKED, TOLD)
READER = "改动的地方前后读不读得顺"
BLOCKS = {key: "权威上下文" for key in BLOCK_LABELS if key != "near"}
UNKNOWN = {"checker": "facts", "severity": "medium", "message": "老人是谁没有写明", "evidence_ids": ["P13-S1"], "authority_evidence": "守门人姓周"}
BROKEN = {
    "severity": "medium", "message": "读不通：老人刚报了姓名，下一句又写他没应", "evidence_ids": ["P14-S1"],
    "authority_evidence": SILENT, "suggestion": "让伙计叫他一声周老", "transition": "无",
}


@pytest.fixture(autouse=True)
def _clear():
    focused_critics._last_runs.clear()
    yield
    focused_critics._last_runs.clear()


def _read(settings, draft, seam=None):
    """One audit of ``draft``; ``(result, warnings, what the seam reader was asked)``."""
    asked: list[str] = []

    async def completion(_settings, messages, **_options):
        last = messages[-1]["content"]
        if READER in last:
            asked.append(last)
            if isinstance(seam, Exception):
                raise seam
            return {"issues": seam or []}, []
        if "修订复核" in last:
            return {"results": [{"id": "I1", "status": "resolved"}]}, []
        return {"issues": [UNKNOWN] if draft == DRAFT and "合并审计" in last else []}, []

    result, warnings = asyncio.run(run_focused_critics(
        settings, BLOCKS, number_draft(draft), completion=completion, audit_key="p:c", draft=draft, budget="merged", escalate_on=(),
    ))
    return result, warnings, asked


def test_a_correction_is_read_together_with_the_sentences_that_stayed():
    first, _warnings, asked = _read(CLOUD, DRAFT)
    assert first["audit_mode"] == "full" and not asked, "nothing was corrected yet"
    result, _warnings, [task] = _read(CLOUD, MENDED, [BROKEN])
    assert result["audit_mode"] == "verify" and f"[P13-S1]{TOLD}" in task and SILENT not in task.split("你是头一次")[0]
    [issue] = result["issues"]
    assert issue["checker"] == "near" and issue["severity"] == "medium" and issue["authority_evidence"] == SILENT
    assert {"checker": "seam", "status": "completed", "issues": 1} in result["checkers"] and result["critic_calls"] == 3


def test_only_what_stands_beside_a_correction_counts():
    _read(CLOUD, DRAFT)
    result, _warnings, _asked = _read(CLOUD, MENDED, [{**BROKEN, "evidence_ids": ["P30-S1"]}])
    assert result["issues"] == []
    order = [f"P1-S{number}" for number in range(1, 31)]
    assert beside_changed({"evidence_ids": ["P1-S18"]}, order, {"P1-S13"}) and not beside_changed({"evidence_ids": ["P1-S19"]}, order, {"P1-S13"})
    assert not beside_changed({"evidence_ids": []}, order, {"P1-S13"}) and not beside_changed({"evidence_ids": ["P9-S1"]}, order, {"P1-S13"})


def test_a_sentence_taken_out_leaves_a_seam_too():
    without = "\n\n".join(line for line in LINES if line != ASKED)
    assert removed_units(DRAFT, without) == [("P13-S1", ASKED)]
    assert removed_units(DRAFT, MENDED) == [] == removed_units(DRAFT, "") and removed_units("一。二。三。", "一。二。") == [("P1-S2", "三。")]
    _read(CLOUD, DRAFT)
    _result, _warnings, [task] = _read(CLOUD, without)
    assert f"[P13-S1]的前面删去了：{ASKED}" in task


def test_the_audit_stands_without_this_reader():
    _read(CLOUD, DRAFT)
    result, warnings, _asked = _read(CLOUD, MENDED, ValueError("没有写完"))
    assert result["audit_mode"] == "verify" and result["verdict"] == "pass" and any("改动前后的通读未完成" in text for text in warnings)
    focused_critics._last_runs.clear()
    _read(LOCAL, DRAFT)
    result, _warnings, asked = _read(LOCAL, MENDED, [BROKEN])
    assert not asked and result["issues"] == [], "a local model answers one call after the other"


def test_nobody_stands_up_and_tells_who_he_is():
    assert "不让他自己站出来报姓名、报来历" in EDIT_SYSTEM and "前后各三句连起来读一遍" in EDIT_SYSTEM
    assert "离开以前要写到这件事怎么样了" in CHAPTER_PLAN_PROMPT and "还不知道信不信得过的人" in CHAPTER_PLAN_PROMPT
