"""A chapter that reports the same things over and over is noticed while it is written and mended when it is done."""
from __future__ import annotations

import asyncio

import pytest

from app.director.final_fixes import correct_passed_draft, correction_event
from app.director.prose import already_told, scene_instruction
from app.review.chapter_edits import ChapterEdit, findings_to_mend, needs_new_text
from app.review.local_quality import local_quality_check
from app.story.told_often import CIRCLING, IN_CIRCLES, clauses_with, sentences_with, told_often

ROUND = """孟川翻开册子，八月十七到十八，缺三页，断口齐整。簿子早随裴大人的箱子走了。

他往回走，心里又过了一遍：八月十七到十八，缺三页，断口齐整。要查这一夜，只能先找值守册。

老周说，四年那册随裴大人的箱子走了。前一页是一百七十七，后一页是一百八十一。

孟川记着一百七十七，也记着一百八十一。簿子是随裴大人的箱子走的，八月十七到十八那几页也回不来了。

他摊开纸，写下一百七十七，再写一百八十一。要查这一夜，只能先找值守册，老周管着钥匙。"""
PLAIN = """孟川把铜漏搁在石上，塞子拔开，水一滴一滴往下落。

豆子蹲在旁边数，数到四十就忘了。“你数到哪儿了？”

“四十。”

“四十往上呢？”豆子挠头，把灯往怀里挪了挪。潮线爬过第一道刻痕，铜漏里的水浅下去一指。"""


def test_what_stands_in_sentence_after_sentence_is_found():
    runs = told_often(ROUND)
    assert "八月十七到十八" in runs and "一百七十七" in runs and "要查这一夜只能先找值守册" in runs
    assert any("随裴大人的箱子" in run for run in runs) and len(runs) >= IN_CIRCLES
    # A run is not listed again as a piece of one that stands before it.
    assert not any(run in earlier for place, run in enumerate(runs) for earlier in runs[:place])
    assert all("一百七十七" in line for line in sentences_with(ROUND, ["一百七十七"])) and len(sentences_with(ROUND, ["一百七十七"])) == 3


@pytest.mark.parametrize("text", [PLAIN, "", "The lamp was there. The lamp was there again. The lamp was still there."])
def test_a_thing_named_often_and_another_script_are_no_circles(text):
    assert told_often(text) == [] and already_told(text) == ""


def test_the_next_scene_hears_what_the_reader_already_knows():
    scenes = [{"place": "潮房", "event": "翻簿"}, {"place": "廊下", "event": "问老周"}]
    note = scene_instruction("写", scenes, 2, ROUND)
    assert "读者都记得的" in note and "“写下一百七十七”" in note
    assert "读者都记得的" not in scene_instruction("写", scenes, 1) + scene_instruction("写", scenes, 2, PLAIN)


def test_a_run_is_shown_as_a_whole_clause_and_a_day_is_none():
    text = "他保住了值夜的名分，也保住了差事。\n定波四年八月十八那夜，值夜的名分也还在。\n定波七年八月十八大潮，值夜的名分也跟着没了。\n五年八月十八也写着。"
    assert not any("八月" in run for run in told_often(text))
    assert clauses_with(text, ["值夜的名分也"]) == ["值夜的名分也还在"]
    assert "“值夜的名分也还在”" in already_told(text) or "“他保住了值夜的名分”" in already_told(text)


def test_the_finding_hardly_counts_but_is_mended():
    checks = local_quality_check(ROUND, target_words=300)
    found = next(item for item in checks["issues"] if item["category"] == CIRCLING)
    assert found["severity"] == "low" and not any(item["category"] == CIRCLING for item in local_quality_check(PLAIN)["issues"])
    audit = {"score": 95, "issues": [], "local_checks": {"issues": [found]}}
    row = findings_to_mend(ROUND, audit)[0]
    # The editor leaves small remarks alone when they touch several places; this one has to be done.
    assert row["severity"] == "medium" and len(row["ids"]) > 3 and not needs_new_text(audit)


@pytest.mark.parametrize("better", [True, False])
def test_a_chapter_that_passed_is_mended_once_and_read_again(better):
    def candidate(text):
        checks = local_quality_check(text, target_words=300)
        checks["issues"] = [item for item in checks["issues"] if item["category"] == CIRCLING]
        return {"draft": text, "contract": {"passed": True}, "audit": {
            "score": 95, "verdict": "pass", "issues": [], "local_checks": checks, "contract_report": [],
        }}

    async def mend(text, _audit):
        return ChapterEdit(PLAIN if better else text + "\n\n他又想了一遍一百七十七。", 1)

    async def read(text):
        return candidate(text)

    chosen, corrected, left = asyncio.run(correct_passed_draft(candidate(ROUND), 85, mend=mend, read=read))
    assert (chosen["draft"] == PLAIN) is better and bool(corrected) is better and bool(left) is not better
    assert "来回说" in correction_event(5, corrected, left)[0]
