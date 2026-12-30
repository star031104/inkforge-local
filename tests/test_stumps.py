"""What is left of a paragraph after a cut has to belong to something, and a page is searched for what does not."""
from __future__ import annotations

import asyncio
import json

import pytest

from app.review.chapter_edits import edit_findings
from app.review.local_quality import local_quality_check
from app.review.stumps import out_of_nowhere, stumps
from app.review.tightening import marked_cuts

BEFORE = (
    "“排班表贴在门后，自己看。”何平说。\n\n"
    "他在急诊干了十四年。值夜的人要把每一格都填满才肯交班，少写一行也不算交过。护士长说他较真。\n\n"
    "“明天是你跟苏敏。”何平把笔插回胸口，“别迟到。”\n\n林知遥把表看了两遍，记下时间，推门出去。"
)
CUT = BEFORE.replace("值夜的人要把每一格都填满才肯交班，少写一行也不算交过。护士长说他较真。", "")
LONE = "他在急诊干了十四年。"


def test_what_is_left_alone_between_two_speakers_is_found():
    assert stumps(BEFORE, CUT) == [LONE] == out_of_nowhere(CUT)
    assert stumps(BEFORE, BEFORE) == [] == out_of_nowhere(BEFORE)
    assert out_of_nowhere(CUT.replace(LONE, "第八回　十四年辛苦终成泡影")) == [], "that is a heading"


@pytest.mark.parametrize("after", [
    BEFORE.replace("他在急诊干了十四年。值夜的人", "值夜的人"),                                            # most of it stands
    CUT.replace(LONE, "他把排班表折起来。"),                                                      # it belongs to what is around it
    BEFORE.replace("他在急诊干了十四年。值夜的人要把每一格都填满才肯交班，少写一行也不算交过。护士长说他较真。", "隔壁有人在推车。"),  # it needs nothing
    CUT.replace(LONE + "\n\n", ""),                                                          # gone as well
])
def test_a_cut_that_leaves_something_whole_is_left_in_peace(after):
    assert stumps(BEFORE, after) == []


@pytest.mark.parametrize("line", ["他没说话。", "风从走廊那头吹过来。", "“我干了十四年。”他说。", "他在急诊干了十四年，这张排班表也贴了十四年。"])
def test_an_ordinary_short_paragraph_is_none(line):
    assert out_of_nowhere(CUT.replace(LONE, line)) == []


MORE = [f"走廊尽头的灯闪了第{number}回，她把病历夹到胳膊底下，往药房走。" for number in range(1, 25)]


def test_the_finished_chapter_is_told_about_it():
    found = [item for item in local_quality_check("\n\n".join([CUT, *MORE]))["issues"] if item["category"] == "孤零零的一句"]
    assert len(found) == 1 and LONE in found[0]["message"] and found[0]["severity"] == "medium" and found[0]["evidence"][0]["quote"] == LONE


def _answers(*replies: dict):
    asked: list[str] = []
    left = [json.loads(json.dumps(reply)) for reply in replies]

    async def completion(_settings, messages, *, validate=None, **_options):
        while True:
            result = left.pop(0)
            try:
                validate(result)
            except ValueError as error:
                asked.append(str(error))
                if not left:
                    return result, []
                continue
            return result, []
    return completion, asked


def test_whoever_mends_the_page_is_told_at_once_and_asked_again():
    finding = {"message": "这一段讲过两遍", "suggestion": "删掉后两句", "severity": "medium", "category": "重复", "ids": ["P2-S2", "P2-S3"], "authority": "", "confirmed": ""}
    halfway = {"places": [{"n": 1, "ids": ["P2-S2", "P2-S3"]}], "edits": [{"n": [1], "from": "P2-S2", "to": "P2-S3", "text": ""}], "left": []}
    whole = {**halfway, "edits": [{"n": [1], "from": "P2-S1", "to": "P2-S3", "text": ""}]}
    completion, asked = _answers(halfway, whole)
    edit = asyncio.run(edit_findings("夜班", BEFORE, [finding], settings={}, completion=completion))
    assert LONE in asked[0] and "连它一起删掉" in asked[0] and LONE not in edit.draft


def test_an_editor_with_a_red_pencil_does_not_leave_one():
    cut = {"from": "P2-S2", "to": "P2-S3", "why": "前面讲过", "text": ""}
    completion, asked = _answers({"cuts": [cut]}, {"cuts": [cut | {"from": "P2-S1"}]})
    rows = asyncio.run(marked_cuts("夜班", "\n\n".join([BEFORE, *MORE]), settings={}, completion=completion))
    assert LONE in asked[0] and [row["name"] for row in rows] == ["P2-S1～P2-S3"]
