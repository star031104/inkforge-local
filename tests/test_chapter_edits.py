"""Findings are corrected with the whole chapter in view."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.director.draft_choice import what_went_wrong
from app.director.final_fixes import _in_both, correct_in_place
from app.review import focused_critics
from app.review.chapter_edits import (
    MAX_FINDINGS,
    ChapterEdit,
    apply_edits,
    edit_chapter,
    edit_event,
    edit_messages,
    findings_to_mend,
    needs_new_text,
)
from app.review.focused_critics import plan_verification, remember_run, run_focused_critics
from app.review.local_quality import local_quality_check
from app.review.page_reading import BY_THE_EDIT, PROOF, WAS_THERE
from app.story.evidence import number_draft, split_draft_units
from app.story.fact_slips import SLIPS

DRAFT = """宋九把白灯挂上桅杆。潮还在涨。

豆子数着台阶。他一声也不吭。

“宋九。潮房书手，今夜来对鼓点。”廖三把门推开，“你倒是来得早。”

“灯不对。”宋九说。

他摘下白灯，换上红灯。远处有人喊了一声。"""


def _finding(message: str, *ids: str, severity: str = "medium", **extra) -> dict:
    return {
        "severity": severity, "category": "设定", "message": message, "suggestion": "照规矩写", "checker": "world",
        "evidence_verified": True, "evidence": [{"id": item, "quote": ""} for item in ids],
        "authority_evidence": "涨潮挂红灯，落潮挂白灯", **extra,
    }


def _audit(*issues: dict, local: list | None = None, **extra) -> dict:
    return {"score": 80, "verdict": "revise", "issues": list(issues), "local_checks": {"issues": local or []}, **extra}


def _edit(start: str, text: str, end: str = "", *numbers: int) -> dict:
    return {"n": list(numbers) or [1], "from": start, "to": end or start, "text": text}


def _answering(*answers: dict):
    """A model that gives ``answers`` in turn and retries like the real one."""
    asked: list[list[dict]] = []

    async def completion(_settings, messages, *, validate, **_options):
        for number, answer in enumerate(answers):
            asked.append(messages)
            try:
                validate(answer)
                return answer, []
            except ValueError as exc:
                if number + 1 == len(answers):
                    raise
                messages = [*messages, {"role": "user", "content": str(exc)}]
        raise AssertionError("no answer left")

    return completion, asked


def _mend(audit: dict, *answers: dict, draft: str = DRAFT, **extra) -> tuple[ChapterEdit, list]:
    completion, asked = _answering(*answers)
    return asyncio.run(edit_chapter("验灯", draft, audit, settings={}, completion=completion, **extra)), asked


# --- putting edits in -----------------------------------------------------------

def test_edits_change_only_the_sentences_they_name():
    text, applied, problems = apply_edits(DRAFT, [_edit("P1-S1", "宋九把红灯挂上桅杆。"), _edit("P5-S1", "他把红灯的灯芯剪短。")])
    assert problems == [] and len(applied) == 2
    assert text == DRAFT.replace("宋九把白灯挂上桅杆。", "宋九把红灯挂上桅杆。").replace(
        "他摘下白灯，换上红灯。", "他把红灯的灯芯剪短。"
    )


def test_a_copy_of_the_neighbouring_sentence_is_taken_out_again():
    # The cut went through a line of dialogue, and the other half was written as well.
    text, applied, _problems = apply_edits(DRAFT, [_edit("P3-S1", "“宋九，记档的。潮房书手，今夜来对鼓点。”廖三把门推开，“你倒是来得早。”")])
    assert applied and text.count("潮房书手，今夜来对鼓点。") == 1 and "“宋九，记档的。潮房书手" in text
    text, applied, _problems = apply_edits(DRAFT, [_edit("P5-S2", "他摘下白灯，换上红灯。远处鼓响了一声。")])
    assert applied and text.count("他摘下白灯，换上红灯。") == 1 and text.endswith("远处鼓响了一声。")
    # Also when the sentence before was replaced in the same answer.
    text, applied, _problems = apply_edits(DRAFT, [
        _edit("P5-S1", "他把红灯的灯芯剪短。"), _edit("P5-S2", "他把红灯的灯芯剪短。远处鼓响了一声。"),
    ])
    assert len(applied) == 2 and text.count("灯芯剪短") == 1


def test_an_edit_that_repeats_an_untouched_sentence_in_other_words_is_refused():
    text, applied, problems = apply_edits(DRAFT, [_edit("P5-S1", "远处有人喊了一声，他没理会，把红灯挂稳。")])
    assert text == DRAFT and applied == [] and "P5-S2 又写了一遍" in problems[0]


def test_quotation_marks_must_stay_even():
    text, applied, problems = apply_edits(DRAFT, [_edit("P4-S1", "“灯不对，得换红的。宋九说。"), _edit("P1-S2", "潮正往上涨。")])
    assert [row["name"] for row in applied] == ["P1-S2"] and "引号不成对" in problems[0]
    assert "“灯不对。”宋九说。" in text and "潮正往上涨。" in text


@pytest.mark.parametrize(("place", "text", "stands"), [
    # The speech goes on in the next sentence, or began in the one before.
    ("P3-S1", "“宋九。”", "“宋九。潮房书手，今夜来对鼓点。”廖三"),
    ("P3-S1", "“宋九兄弟。”", "“宋九兄弟。潮房书手，今夜来对鼓点。”廖三"),
    ("P3-S2", "“潮房书手，今夜来点灯。”廖三把门推开，“你倒是来得早。”", "“宋九。潮房书手，今夜来点灯。”廖三把门推开"),
    ("P3-S2", "潮房书手，今夜来点灯。”廖三把门推开，“你倒是来得早。", "点灯。”廖三把门推开，“你倒是来得早。”\n"),
])
def test_a_speech_begins_and_ends_where_it_did(place, text, stands):
    changed, rows, problems = apply_edits(DRAFT, [_edit(place, text)])
    assert stands in changed and problems == [] and len(rows) == (0 if changed == DRAFT else 1)


@pytest.mark.parametrize("before,after,stands", [
    # The answer to a question came back bare, and nobody on the page had said it.
    ("“石槛上头，闸柱脚。”", "石槛下头，闸柱脚。", "“石槛下头，闸柱脚。”"),
    # Two speeches and a gesture between them: the outer marks were gone, as many opened as closed.
    ("“今日水到石槛，记一个。”她把细绳系回腰里，“一户对不上，你别再来。”",
     "今日水到石槛下头，记一个。”她把细绳系回腰里，“一户对不上，你别再来。", "“今日水到石槛下头，记一个。”她把细绳系回腰里，“一户对不上，你别再来。”"),
    ("她低声说：“开。”", "她低声说：开了。", "她低声说：“开了。”"),
    ("「石檻上頭，閘柱腳。」", "石檻下頭，閘柱腳。", "「石檻下頭，閘柱腳。」"),
    # What takes the place of a speech, and a word that only stood in marks, stay as they came.
    ("“石槛上头，闸柱脚。”", "她没有答话。", "她没有答话。"),
    ("他把“宇十七”三个字看了一遍。", "他把那三个字看了一遍。", "他把那三个字看了一遍。"),
])
def test_a_speech_whose_marks_were_left_out_is_still_a_speech(before, after, stands):
    around = ("塘丁立在板两头，只准桶搁上去，手一伸进来就被闩头磕回去。水从底下那道缝顶上来。", "闸外滩上的桶一个接一个往板边递，没有人再开口。")
    draft = f"{around[0]}\n\n{before}\n\n{around[1]}"
    last = [unit_id for unit_id, _start, _sentence in split_draft_units(draft) if unit_id.startswith("P2-")][-1]
    mended, applied, problems = apply_edits(draft, [_edit("P2-S1", after, last)])
    assert mended == f"{around[0]}\n\n{stands}\n\n{around[1]}" and applied and not problems


def test_a_speech_that_goes_on_after_the_edit_gets_only_its_beginning_back():
    rest = "今日这一回，私记上空一行，谁来问都是这一句。”"
    draft = f"“辰时鼓响，我在街上走。”他说，“漏在台根，香没点。{rest}\n\n她把绳头在指间捻了一圈，没有走。"
    mended, _applied, problems = apply_edits(draft, [_edit("P1-S1", "辰时一刻鼓响，我在街上走。”他说，“漏在台根，香没点。")])
    assert mended.startswith(f"“辰时一刻鼓响，我在街上走。”他说，“漏在台根，香没点。{rest}\n") and not problems


def test_what_came_from_the_middle_of_a_speech_does_not_go_back_as_a_whole_one():
    said = "“下月照旧。五册，核两册。”廖三把界石上的六册拢到一处，“哪天补齐，哪天记。账房抄账的还躺着，我催得也慢。”"
    draft = f"塘丁立在板两头，只准桶搁上去，手一伸进来就被闩头磕回去。\n\n{said}\n\n闸外滩上的桶一个接一个往板边递，没有人再开口。"
    moved = "“五册，核两册。”廖三把闸板上的六册拢到一处，“哪天补齐，哪天记。”"
    text, applied, problems = apply_edits(draft, [_edit("P2-S2", moved)])
    assert said.replace("界石", "闸板") in text and applied and not problems
    # A single sentence from inside a speech.
    text, _applied, _problems = apply_edits(draft, [_edit("P2-S3", "“账房抄账的还病着，我催得也慢。”")])
    assert "哪天记。账房抄账的还病着，我催得也慢。”\n" in text


def test_a_speech_that_begins_again_before_it_has_ended_is_a_fault_the_program_finds():
    broken = DRAFT.replace("“宋九。潮房书手，今夜来对鼓点。”", "“宋九。“潮房书手，今夜来对鼓点。”")
    found = [item for item in local_quality_check(broken)["issues"] if "又开了一个前引号" in item["message"]]
    assert found and "“宋九。“潮房书手" in found[0]["evidence"][0]["quote"]
    quoted = DRAFT.replace("今夜来对鼓点。", "他说“不去”，我就没去。")
    assert not [item for item in local_quality_check(quoted)["issues"] if "又开了" in item["message"]], "somebody's words inside a speech"


def test_a_paragraph_that_closes_a_speech_before_it_opens_one_is_a_fault_the_program_finds():
    broken = DRAFT.replace("“宋九。潮房书手，今夜来对鼓点。”廖三把门推开，“你倒是来得早。”", "宋九。潮房书手，今夜来对鼓点。”廖三把门推开，“你倒是来得早。")
    found = [item for item in local_quality_check(broken)["issues"] if item["category"] == "标点未闭合"]
    assert [item["severity"] for item in found] == ["high"] and "前引号" in found[0]["message"]
    assert findings_to_mend(broken, _audit(local=found))[0]["ids"] == ["P3-S1"]
    assert not [item for item in local_quality_check(DRAFT)["issues"] if item["category"] == "标点未闭合"]


def test_an_edit_that_fell_out_of_the_second_answer_comes_back_from_the_first():
    audit = _audit(_finding("灯色反了", "P1-S1"), _finding("豆子数出声了", "P2-S1"), _finding("换灯写了两回", "P5-S1"))
    first = {"places": [{"n": 1, "ids": ["P1-S1", "P5-S1"]}], "edits": [_edit("P1-S1", "宋九把红灯挂上桅杆。"), _edit("P2-S1", "豆子数出了声。", "", 2)], "left": []}
    second = {"edits": [_edit("P1-S1", "宋九把红灯挂上桅杆。"), _edit("P5-S1", "他擦了擦灯罩。", "", 3), _edit("P9-S9", "豆子数出了声。", "", 2)], "left": []}
    better, asked = _mend(audit, first, second)
    assert len(asked) == 2 and "豆子数出了声。" in better.draft and "他擦了擦灯罩。" in better.draft and better.changed == 3
    left = {**second, "left": [{"n": 2, "why": "数台阶本来就有声"}]}
    better, _asked = _mend(audit, first, left)
    assert "豆子数着台阶。" in better.draft, "he has thought better of it"
    over = {"edits": [_edit("P1-S1", "宋九把红灯挂上桅杆。", "P2-S2"), _edit("P5-S1", "他擦了擦灯罩。", "", 3)], "left": []}
    better, _asked = _mend(audit, first, over)
    assert "豆子数出了声。" not in better.draft and "豆子数着台阶" not in better.draft, "the sentence is gone in the newer answer"


def test_overlapping_unknown_and_oversized_edits_are_named():
    _text, applied, problems = apply_edits(DRAFT, [
        _edit("P1-S1", "宋九把红灯挂上桅杆。潮还在涨。", "P1-S2"), _edit("P1-S2", "潮在涨。"), _edit("P9-S1", "无。"), "坏",
    ])
    assert len(applied) == 1 and len(problems) == 3
    assert any("合成一条" in item for item in problems) and any("不存在" in item for item in problems)
    text, applied, problems = apply_edits(DRAFT, [_edit("P1-S1", "全改了。", "P4-S1")])
    assert text == DRAFT and applied == [] and "一半" in problems[-1]


def test_a_sentence_is_not_taken_out_when_its_new_place_was_refused():
    draft = "“几时？”她问。\n\n他低声说：“初九。”\n\n他起身，把通里屋的门掩上，门轴吱了一声。她的手停住了。\n\n“我不是他。”他说。"
    out = {"n": [1], "from": "P3-S1", "to": "P3-S1", "text": ""}
    into = {"n": [1], "from": "P2-S1", "to": "P2-S1", "text": "他起身，把通里屋的门掩上，门轴吱了一声，低声说：“初九。”"}
    text, rows, problems = apply_edits(draft, [out, into])
    assert len(rows) == 2 and not problems and text.count("把通里屋的门掩上") == 1 and text.index("掩上") < text.index("初九")
    # The quotation mark that is missing keeps the one from being used, and with it goes the other.
    text, rows, problems = apply_edits(draft, [out, {**into, "text": into["text"].replace("“", "")}, {"n": [2], "from": "P4-S1", "to": "P4-S1", "text": "“我不姓陆。”他说。"}])
    assert [row["name"] for row in rows] == ["P4-S1"] and "他起身，把通里屋的门掩上" in text
    assert any("P3-S1 和 P2-S1 是把“他起身，把通里屋的门掩上" in problem and "两处要一起改" in problem for problem in problems)


def test_a_removed_paragraph_leaves_no_hole():
    text, applied, _problems = apply_edits(DRAFT, [_edit("P4-S1", "")])
    assert applied and "灯不对" not in text and "\n\n\n" not in text
    single = DRAFT.replace("\n\n", "\n")
    text, _applied, _problems = apply_edits(single, [_edit("P4-S1", "")])
    assert "\n\n" not in text


def test_new_paragraphs_stand_as_far_apart_as_the_old_ones():
    edit = _edit("P5-S2", "远处有人喊了一声。\n“谁在台上？”\n　　没有人应。")
    text, _applied, _problems = apply_edits(DRAFT, [edit])
    assert text.endswith("远处有人喊了一声。\n\n“谁在台上？”\n\n　　没有人应。")
    single = DRAFT.replace("\n\n", "\n")
    assert "\n\n" not in apply_edits(single, [edit])[0]


# --- what is asked ----------------------------------------------------------------

def test_findings_carry_their_places_and_what_is_right():
    audit = _audit(
        _finding("涨潮时挂了白灯", "P1-S1", severity="high"), _finding("没有依据的话", "P2-S1", evidence_verified=False),
        _finding("小事", "P2-S2", severity="low"), _finding("要复核的小事", "P2-S2", severity="low", needs_review=True),
        local=[
            {"severity": "medium", "category": "长度", "message": "太短"},
            {"severity": "low", "category": "口癖", "message": "常用词多"},
            {"severity": "medium", "category": "时辰", "message": "时辰算错", "source": SLIPS, "evidence": [{"quote": "潮还在涨。"}]},
        ],
        contract_report=[{"id": "C2", "kind": "伏笔", "text": "提到老梁", "status": "missing"},
                         {"id": "C1", "kind": "目标", "text": "验灯", "status": "done"}],
    )
    found = findings_to_mend(DRAFT, audit)
    assert [(row["severity"], row["message"][:6]) for row in found] == [
        ("high", "涨潮时挂了白"), ("medium", "时辰算错"), ("medium", "伏笔“提到老"), ("low", "小事"),
    ]
    assert found[0]["ids"] == ["P1-S1"] and found[1]["ids"] == ["P1-S2"]
    sent = edit_messages("验灯", DRAFT, found, "C1 目标：验灯", ["改出了新毛病：灯换了两次"])[1]["content"]
    assert "以此为准：涨潮挂红灯，落潮挂白灯" in sent and "审校指出的位置：P1-S1" in sent
    assert "C1 目标：验灯" in sent and "灯换了两次" in sent and "[P5-S1]他摘下白灯" in sent


def test_an_unclosed_quotation_is_located_by_the_program():
    broken = DRAFT.replace("“灯不对。”宋九说。", "“灯不对。宋九说。")
    found = findings_to_mend(broken, _audit(local=[{"severity": "high", "category": "标点未闭合", "message": "引号不成对"}]))
    assert found[0]["ids"] == ["P4-S1"]


def test_only_a_chapter_wrong_nearly_everywhere_is_written_again():
    assert not needs_new_text(_audit(*(_finding(str(n), "P1-S1") for n in range(MAX_FINDINGS))))
    assert needs_new_text(_audit(*(_finding(str(n), "P1-S1") for n in range(MAX_FINDINGS + 1))))
    small = [{**_finding(str(n), "P1-S1"), "category": PROOF} for n in range(MAX_FINDINGS + 1)]
    assert not needs_new_text(_audit(*small)), "a proof-reader's remark is one sentence, however many there are"


# --- one call for the whole chapter -------------------------------------------------

LAMPS = _finding("涨潮时挂了白灯", "P1-S1", severity="high")
BOTH = {
    "places": [{"n": 1, "ids": ["P1-S1", "P5-S1"]}],
    "edits": [_edit("P1-S1", "宋九把红灯挂上桅杆。"), _edit("P5-S1", "他把红灯的灯芯剪短。")],
}


def test_a_place_the_model_saw_but_did_not_change_is_asked_for_again():
    mended, asked = _mend(_audit(LAMPS), {**BOTH, "edits": BOTH["edits"][:1]}, BOTH)
    assert mended.changed == 2 and "白灯" not in mended.draft
    assert "第 1 条问题在 P5-S1 也有" in asked[1][-1]["content"]
    assert edit_event(mended) == "对照全章改了 2 处，其余文字没有动"


@pytest.mark.parametrize("text, asked_again", [
    ("宋九把清页抄好，压在案角。", True), ("午时，宋九把清页抄好，压在案角。", False),
    ("宋九把清页抄好，午时已过。", False), ("", False),
])
def test_the_hour_a_scene_begins_on_is_put_right_and_not_cut(text, asked_again):
    """巳时前 clashed with another place and was cut: from one paragraph to the next the chapter was in another house."""
    draft = DRAFT + "\n\n巳时前，宋九把清页抄好，压在案角。他等人来收。"
    finding = _finding("时辰对不上", "P6-S1")
    mended, asked = _mend(_audit(finding), *[{"places": [], "edits": [_edit("P6-S1", text)]}] * (1 + asked_again), draft=draft)
    assert len(asked) == 1 + asked_again and mended.changed == 1, "said twice, the answer is used as it is"
    if asked_again:
        assert "P6-S1 开头的“巳时”是告诉读者换到了什么时候的" in asked[1][-1]["content"]
    # In the middle of a paragraph an hour is one word among others.
    mended, asked = _mend(_audit(_finding("时辰对不上", "P1-S2")), {"places": [], "edits": [_edit("P1-S2", "潮在涨。")]},
                          draft=DRAFT.replace("潮还在涨", "午时潮还在涨"))
    assert len(asked) == 1 and mended.changed == 1


def test_the_sentence_next_to_a_mended_one_need_not_change_too():
    """五根竹片并着。五根都在。: the second one said where the other four were, and a second answer was asked for."""
    twice = DRAFT.replace("他摘下白灯", "白灯还亮着。他摘下白灯", 1)
    one = {"places": [{"n": 1, "ids": ["P1-S1", "P5-S1", "P5-S2"]}],
           "edits": [_edit("P1-S1", "宋九把红灯挂上桅杆。"), _edit("P5-S2", "他摘下来的却是红灯。")]}
    completion, asked = _answering(one, one)
    mended = asyncio.run(edit_chapter("验灯", twice, _audit(LAMPS), settings={}, completion=completion))
    assert mended.changed == 2 and len(asked) == 1


def test_a_finding_that_was_passed_over_is_asked_for_again():
    second = _finding("鼓点不对", "P3-S1")
    mended, asked = _mend(_audit(LAMPS, second), BOTH, {**BOTH, "left": [{"n": 2, "why": "原文没有写错"}]})
    assert "第 2 条问题既没有改动，也没有写进 left" in asked[1][-1]["content"]
    assert mended.changed == 2 and mended.left == ["鼓点不对：原文没有写错"] and "原文没有写错" in edit_event(mended)


@pytest.mark.parametrize("numbers", [[], [1], [7]])
def test_a_change_nobody_asked_for_is_not_made(numbers):
    """昨日交到第四十张 was right; it came back as 上一次写到定波七年六月十三，第三十一张, and belonged to no finding.

    Asked which one it was for, the editor wrote the number of another: 晚了一刻多 became the 二十分钟 of the plan
    because a page had been turned twice.
    """
    own = {"n": numbers, "from": "P2-S1", "to": "P2-S1", "text": "豆子数着账房的脚步。"}
    mended, asked = _mend(_audit(LAMPS), {**BOTH, "edits": [*BOTH["edits"], own]})
    assert len(asked) == 1 and mended.changed == 2 and mended.idle == 1
    assert "豆子数着台阶。" in mended.draft and "账房" not in mended.draft and "1 处和这些问题不相干" in edit_event(mended)


@pytest.mark.parametrize("own, listed, stays", [
    # It says what the finding is about, or what was changed for it elsewhere; without a number it gets that one.
    (_edit("P2-S1", "豆子数着涨潮的鼓点。"), [], True), ({**_edit("P2-S1", "豆子数着剪下的灯芯。"), "n": []}, [], True),
    # Where the editor himself saw it before anybody asked.
    (_edit("P2-S1", "豆子把手拢进袖口。"), ["P2-S1"], True), (_edit("P2-S1", "豆子把手拢进袖口。"), [], False),
])
def test_what_follows_from_a_finding_further_on_is_changed_with_it(own, listed, stays):
    places = [{"n": 1, "ids": ["P1-S1", "P5-S1", *listed]}]
    mended, _asked = _mend(_audit(LAMPS), {"places": places, "edits": [BOTH["edits"][0], own, BOTH["edits"][1]]})
    assert (mended.changed, mended.idle) == ((3, 0) if stays else (2, 1))


READ_BEFORE = "灯油洒了半级台阶，他一声也不吭，拿袖口去擦。"


@pytest.mark.parametrize("message", ["又来一遍：擦灯油的手势和上一章一样", "同一句话：不吭声和上一章几乎同句", "又说一遍：刚写过他不吭声"])
def test_what_the_reader_has_had_already_is_no_pattern(message):
    """Under 以此为准 stood the sentence of the chapter before, and the editor wrote it down word for word."""
    again = _finding(message, "P2-S2", severity="low", authority_evidence=READ_BEFORE)
    sent = edit_messages("验灯", DRAFT, findings_to_mend(DRAFT, _audit(again)))[1]["content"]
    assert "以此为准" not in sent and f"不把它的字句搬过来）：{READ_BEFORE}" in sent
    assert "以此为准：涨潮挂红灯" in edit_messages("验灯", DRAFT, findings_to_mend(DRAFT, _audit(LAMPS)))[1]["content"]
    copied = {"places": [], "edits": [_edit("P2-S2", "他一声也不吭，拿袖口去擦。")]}
    mended, asked = _mend(_audit(again), copied, {"places": [], "edits": [_edit("P2-S2", "他把脸转开了。")]})
    assert "搬了过来" in asked[1][-1]["content"] and "他把脸转开了。" in mended.draft
    mended, _asked = _mend(_audit(again), copied, copied)
    assert mended.draft == DRAFT, "the sentence as it was is better than the other one twice"


def test_the_sound_edits_of_a_poor_answer_are_still_used():
    half = {**BOTH, "edits": [BOTH["edits"][0], _edit("P4-S1", "“灯不对。宋九说。")]}
    mended, asked = _mend(_audit(LAMPS), half, {"edits": []})
    assert len(asked) == 2 and mended.changed == 1 and "宋九把红灯挂上桅杆。" in mended.draft


def test_no_usable_answer_leaves_the_draft_alone():
    mended, _asked = _mend(_audit(LAMPS), {"edits": []}, {"edits": [_edit("P1-S1", "宋九把白灯挂上桅杆。")]})
    assert mended == ChapterEdit(DRAFT)
    mended, asked = _mend(_audit(), BOTH)
    assert mended == ChapterEdit(DRAFT) and asked == []


def test_a_real_fault_is_not_swallowed():
    async def broken(*_args, **_kwargs):
        raise AttributeError("bug")

    with pytest.raises(AttributeError):
        asyncio.run(edit_chapter("验灯", DRAFT, _audit(LAMPS), settings={}, completion=broken))


# --- after a refused revision ---------------------------------------------------------

def test_the_next_attempt_is_told_what_went_wrong():
    kept = _audit(LAMPS)
    refused = _audit(
        {**LAMPS, "verification": "unresolved", "verification_note": "第五段还是白灯"},
        _finding("灯换了两次", "P5-S1", evidence=[{"id": "P5-S1", "quote": "他又换上红灯。"}]),
        _finding("小事", "P2-S1", severity="low"),
    )
    lines = what_went_wrong(kept, refused, "旧稿节奏更稳")
    assert lines == [
        "这一条没有改掉：涨潮时挂了白灯（第五段还是白灯）",
        "改出了新毛病：灯换了两次，写的是“他又换上红灯。”",
        "两版放在一起读，旧稿更好：旧稿节奏更稳",
    ]


# --- a chapter that passed with a task unwritten ----------------------------------------

def _passed(**extra) -> dict:
    return {"draft": DRAFT, "audit": {**_audit(**extra), "score": 92, "verdict": "pass"}, "contract": {"passed": True}}


@pytest.mark.parametrize(("status", "kept"), [("done", True), ("partial", False)])
def test_an_unwritten_task_of_a_passed_chapter_is_added(status, kept):
    task = {"id": "C2", "kind": "伏笔", "text": "提到老梁"}
    best = _passed(contract_report=[{**task, "status": "missing"}])

    async def mend(text, _audit_found):
        return ChapterEdit(text + "老梁要是在，会骂他。", 1)

    async def read(text):
        return {**_passed(contract_report=[{**task, "status": status}]), "draft": text}

    chosen, corrected, left = asyncio.run(correct_in_place(best, 85, mend=mend, read=read))
    assert ("老梁" in chosen["draft"]) is kept and bool(corrected) is kept and bool(left) is not kept


def _slip(name: str, category: str = "校读") -> dict:
    return {**_finding(f"读不通：{name}", "P2-S1", severity="low"), "checker": "near", "category": category, "issue_id": name}


def _correct(best: dict, *readings: dict) -> tuple[dict, list, list, int]:
    """``readings`` are the audits of the drafts one correction after the other brings."""
    read_so_far: list[str] = []

    async def mend(text, _audit_found):
        return ChapterEdit(f"{text}改{len(read_so_far) + 1}。", 1)

    async def read(text):
        read_so_far.append(text)
        return {**readings[len(read_so_far) - 1], "draft": text}

    chosen, corrected, left = asyncio.run(correct_in_place(best, 85, mend=mend, read=read))
    return chosen, corrected, left, len(read_so_far)


def _with(*slips: dict) -> dict:
    return {"draft": DRAFT, "audit": {**_audit(*slips), "score": 95, "verdict": "pass"}, "contract": {"passed": True}}


def test_slips_that_were_there_before_never_speak_against_a_correction():
    old, seen = _slip("a"), [_slip("b", WAS_THERE), _slip("c", WAS_THERE)]
    chosen, corrected, left, rounds = _correct(_with(old), _with(*seen), _with())
    assert chosen["draft"].endswith("改2。") and [item["issue_id"] for item in corrected] == ["a", "b", "c"] and left == [] and rounds == 2
    chosen, corrected, _left, rounds = _correct(_with(old), _with(*seen), _with(*seen))
    assert chosen["draft"].endswith("改1。") and rounds == 2, "the second one mended nothing"
    chosen, _corrected, _left, rounds = _correct(_with(old), _with(_slip("d", BY_THE_EDIT)))
    assert chosen["draft"] == DRAFT and rounds == 1, "one slip in the place of another is no correction"
    broken = {**_finding("改坏了：下一句还在等他回答", "P5-S3"), "checker": "near", "category": BY_THE_EDIT, "issue_id": "x"}
    chosen, corrected, _left, rounds = _correct(_with(old, _slip("e")), _with(broken), _with())
    assert chosen["draft"].endswith("改1。改2。") and [item["issue_id"] for item in corrected] == ["a", "e"] and rounds == 2, "what it broke is mended first"
    chosen, corrected, _left, rounds = _correct(_with(old), _with(broken), _with(broken), _with(broken))
    assert chosen["draft"] == DRAFT and corrected == [] and rounds == 2, "a chapter that has passed is not worked on for ever"
    chosen, _corrected, _left, rounds = _correct(_with(old, _slip("e")), _with(_slip("e")), _with())
    assert chosen["draft"].endswith("改1。") and rounds == 1, "what an earlier reading had seen and one pass left alone is no reason for a second"


def _corrected_and_read(broken, *, again=None):
    """Two slips put right in one pass; ``broken`` says which finding the reader of a draft brings, ``again`` how the draft is mended."""
    right = DRAFT.replace("他一声也不吭。", "他一声也没有吭。").replace("他摘下白灯，换上红灯。", "他换上红灯，白灯还挂着。")
    asked, read_so_far = [], []

    async def mend(text, found):
        asked.append([item["message"] for item in found["issues"]])
        return ChapterEdit(right, 1) if text == DRAFT else ChapterEdit(again or text, int(bool(again)))

    async def read(text):
        read_so_far.append(text)
        return {**_with(*broken(text)), "draft": text}

    return right, asked, read_so_far, asyncio.run(correct_in_place(_with(_slip("a"), _slip("b")), 85, mend=mend, read=read))


def test_the_place_a_correction_broke_goes_back_alone():
    both = {**_finding("改坏了：红灯挂上了，白灯怎么还在", "P5-S1"), "category": "事实细节", "also_found_by": [BY_THE_EDIT], "issue_id": "x"}
    right, asked, read_so_far, (chosen, corrected, _left) = _corrected_and_read(lambda text: [both] if "白灯还挂着" in text else [_slip("b")])
    assert len(asked) == 2 and read_so_far == [right, chosen["draft"]], "nothing came of the second attempt"
    assert "他一声也没有吭。" in chosen["draft"] and "他摘下白灯，换上红灯。" in chosen["draft"]
    assert [item["issue_id"] for item in corrected] == ["a"]
    # Whoever finds it: what a rewritten line gets wrong came in with it, and what the old one got wrong did not.
    _right, _asked, read_so_far, (chosen, corrected, left) = _corrected_and_read(lambda _text: [_finding("灯不对", "P5-S1")])
    assert "他一声也没有吭。" in chosen["draft"] and "他摘下白灯，换上红灯。" in chosen["draft"] and len(read_so_far) == 2
    assert [item["issue_id"] for item in corrected] == ["a", "b"] and [item["message"] for item in left] == ["灯不对"]


# One line goes from fifteen to sixteen and back; the reader of the change thinks the old line newly broken.
COUNTED = """连测定的是十五日，今天第十一回，还差五天。他把香插好。

鼓响三通，一通接一通。风还在响。

第十一笔，他记在心里。潮退下去了。"""
SIXTEEN, SHORTER = ("连测定的是十五日", "连测定的是十六日"), ("鼓响三通，一通接一通。", "鼓响三通。")


def test_what_an_untouched_line_gets_wrong_is_no_ground_to_lose_the_other_corrections():
    task = {"id": "C3", "kind": "读者要知道", "text": "潮来的时候人还在塘上"}
    first = COUNTED.replace(*SIXTEEN).replace(*SHORTER) + "人正站满塘。"
    second = first.replace(*reversed(SIXTEEN))
    texts, seen = iter([first, second, second.replace("第十一笔", "第十一回")]), []
    changed = {**_finding("十五日写成了十六日", "P1-S1", severity="high"), "issue_id": "I7"}
    count = {**_finding("改坏了：十一加五是十六，和十五日对不上", "P1-S1", "P3-S1"), "checker": "near", "category": BY_THE_EDIT, "issue_id": "I10"}
    best = {**_with(_slip("a")), "draft": COUNTED}
    best["audit"]["contract_report"] = [{**task, "status": "partial"}]

    async def mend(_text, _found):
        return ChapterEdit(next(texts), 1)

    async def read(text):
        seen.append(text)
        return {**_with(changed if "十六日" in text else count), "draft": text}

    chosen, corrected, left = asyncio.run(correct_in_place(best, 85, mend=mend, read=read))
    assert chosen["draft"] == second and seen[:2] == [first, second]
    assert len(corrected) == 2 and [item["issue_id"] for item in left] == ["I10"], "still named, and nothing else is lost over it"
    assert _in_both(best, {**_with(count), "draft": second}, count)
    # Not when the line beside it was rewritten, or when it clashes with what a correction brought in.
    assert not _in_both(best, {**_with(count), "draft": second.replace("他把香插好。", "他插香。")}, count)
    assert not _in_both(best, {**_with(count), "draft": second}, {**count, "authority_evidence": "人正站满塘。"})
    assert not _in_both(best, {**_with(count), "draft": second}, {**count, "message": "和 P2-S1 对不上"})


# --- checking a corrected draft ------------------------------------------------------------

BLOCKS = {
    "characters": "宋九", "facts": "f", "world": "w", "narrative": "n",
    "route": "要完成的事（评审会逐项核对）：\nC1 目标：把灯挂对\nC2 伏笔：提到老梁",
}


@pytest.fixture
def runs():
    focused_critics._last_runs.clear()
    yield focused_critics._last_runs
    focused_critics._last_runs.clear()


def test_a_check_after_correction_still_knows_the_unwritten_tasks(runs):
    # Two sentences more at the front: the ids of everything behind them move.
    long = DRAFT + "\n\n" + "\n\n".join(f"第{n}级台阶上有水。他扶着墙走。" for n in range(12))
    remember_run("k", long, [], BLOCKS, contract_status=[
        {"id": "C1", "status": "done", "evidence_ids": ["P5-S1"]}, {"id": "C2", "status": "missing", "evidence_ids": []},
    ])
    fresh = "老梁要是在，会骂他。\n\n" + long
    sent = []

    async def completion(_settings, messages, **_options):
        sent.append(messages[-1]["content"])
        if "修订复核" in sent[-1]:
            return {"results": [{"id": "C2", "status": "resolved", "evidence_ids": ["P1-S1"]}]}, []
        return {"issues": []}, []

    result, _warnings = asyncio.run(run_focused_critics(
        {}, BLOCKS, number_draft(fresh), completion=completion, audit_key="k", draft=fresh,
    ))
    assert result["audit_mode"] == "verify" and any("C2" in text and "伏笔：提到老梁" in text for text in sent)
    ids = {unit_id: sentence for unit_id, _start, sentence in split_draft_units(fresh)}
    assert [(item["id"], item["status"]) for item in result["contract_status"]] == [("C1", "done"), ("C2", "done")]
    assert ids[result["contract_status"][0]["evidence_ids"][0]] == "他摘下白灯，换上红灯。"
    assert runs["k"]["contract_status"] == result["contract_status"]


def test_the_closest_audited_draft_is_compared(runs):
    base = "\n\n".join(f"第{n}级台阶上有水，他扶着墙慢慢往下走。" for n in range(20))
    refused = base.replace("第3级", "第三级").replace("第4级", "第四级")
    remember_run("k", base, [], BLOCKS, issues=[_finding("台阶数不对", "P1-S1")])
    remember_run("k", refused, [], BLOCKS, issues=[_finding("改坏了", "P4-S1")])
    plan = plan_verification("k", base.replace("第9级", "第九级"), BLOCKS)
    assert plan["previous"]["draft"] == base and len(plan["changed"]) == 1
    assert "earlier" not in deepcopy(runs["k"]["earlier"][0])


def test_a_corrected_sentence_against_one_that_stayed_is_reported(runs):
    base = "\n\n".join([DRAFT, *(f"第{n}级台阶上有水，他扶着墙慢慢往下走。" for n in range(12))])
    remember_run("k", base, [], BLOCKS, issues=[_finding("涨潮时挂了白灯", "P1-S1")])
    fresh = base.replace("宋九把白灯挂上桅杆。", "宋九把红灯挂上桅杆。")

    async def completion(_settings, messages, **_options):
        if "修订复核" in messages[-1]["content"]:
            return {"results": [{"id": "", "status": "resolved"}]}, []
        return {"issues": [
            {"checker": "facts", "severity": "medium", "message": "先挂红灯，后面又从白灯换成红灯", "evidence_ids": ["P1-S1", "P5-S1"]},
            {"checker": "facts", "severity": "medium", "message": "和改动无关", "evidence_ids": ["P2-S1"]},
        ]}, []

    result, _warnings = asyncio.run(run_focused_critics(
        {}, BLOCKS, number_draft(fresh), completion=completion, audit_key="k", draft=fresh,
    ))
    assert "先挂红灯，后面又从白灯换成红灯" in [item["message"] for item in result["issues"]]
    assert result["out_of_scope_dropped"] == 1


# --- reading the answer ---------------------------------------------------------------------

def test_quotation_marks_inside_a_sound_answer_are_left_alone():
    from app.llm.structured_output import parse_json_response

    text = parse_json_response('{"edits": [{"text": "他说: “灯不对。” , 又说: “换红的。”"}]}')["edits"][0]["text"]
    assert text == "他说: “灯不对。” , 又说: “换红的。”"
    assert parse_json_response('{“left”: [“一”,], “n”: 1}') == {"left": ["一"], "n": 1}
    assert parse_json_response('{"text": "第一段。\n第二段。"}') == {"text": "第一段。\n第二段。"}


# --- what somebody cannot know ----------------------------------------------------

SECRET = "他相信报出实数朝廷就会停掉修塘银子，死的人会更多"
THOUGHT = """廖三没有说话，把账册合上了。

宋九明白过来：约他对账，是要他交出那一页。对上了，廖三的修塘银子就断。

他把手收回来。"""


def _leak(**extra) -> dict:
    return _finding(
        "宋九心里写廖三的修塘银子会断，廖三从没有说过，宋九无来源", "P2-S2", category="视角与语气", checker="pov", authority_evidence=SECRET,
        suggestion="改成不含银子的说法", **extra,
    )


def test_the_editor_is_not_told_to_go_by_a_secret():
    """Under 以此为准 stood what the other one believes, and the editor wrote it down word for word."""
    [row] = findings_to_mend(THOUGHT, _audit(_leak()))
    assert row["beyond"]
    shown = edit_messages("对账", THOUGHT, [row])[1]["content"]
    assert f"正文里不写出来，也不换一种说法写出来，多半删掉那半句就行）：{SECRET}" in shown and "以此为准" not in shown
    [other] = findings_to_mend(DRAFT, _audit(_finding("灯挂反了", "P1-S1")))
    assert not other["beyond"] and "以此为准：涨潮挂红灯" in edit_messages("验灯", DRAFT, [other])[1]["content"]
    knows = _finding("宋九第5章就知道灯不对，这里却说不知道", "P1-S1", authority_evidence="第5章：宋九看出灯不对")
    assert not findings_to_mend(DRAFT, _audit(knows))[0]["beyond"], "that he does know it is what to go by"


def test_a_secret_put_in_by_the_mending_is_taken_out_again():
    better = "对上了，廖三就压不住旧账。"
    copied = _edit("P2-S2", f"{better}{SECRET.replace('实数', '实数，')}。")
    mended, asked = _mend(_audit(_leak()), {"edits": [copied]}, draft=THOUGHT)
    assert len(asked) == 1 and mended.draft == THOUGHT.replace("对上了，廖三的修塘银子就断。", better)
    only = _edit("P2-S2", f"廖三信的是：{SECRET[2:]}。")
    mended, asked = _mend(_audit(_leak()), {"edits": [only]}, {"edits": [_edit("P2-S2", better)]}, draft=THOUGHT)
    assert len(asked) == 2 and "第 1 条说的是他还不知道这件事，P2-S2 却把它写了出来" in asked[1][-1]["content"] and better in mended.draft


# --- a scene of an earlier chapter is what to go by, not what to write ---------------

SLATE = """周水根念完，钟四娘跟着解了一结。

第六行，又是半字。瘦高盐户凑过来，磕磕巴巴补念：“……顺，王二顺。”念完直起腰，等她动。"""
CALLED = """“吴二狗。”第四结。

“王二顺。”第五结。

“赵大。”第六结。

风从海面上推过来，草绳晃了晃。绳外站着六十二户的人，没有人出声，塘丁手里的炭条举在半空，半天没有落下去。"""
AMISS = _finding(
    "王二顺排在第五结，前文第2章写他是第六行，结序错位", "P2-S1", category="事实细节", checker="facts",
    authority_evidence="第六行，又是半字。瘦高盐户凑过来，磕磕巴巴补念：“……顺，王二顺", suggestion="赵大改第五结，王二顺改第六结",
)
SWAPPED = [_edit("P2-S1", "“赵大。”第五结。"), _edit("P3-S1", "“王二顺。”第六结。")]
LEANED_OVER = _edit("P3-S1", "第六结。瘦高盐户在绳外凑过来，磕磕巴巴补念：“……顺，王二顺。”")


def test_the_editor_is_told_that_the_line_he_goes_by_is_a_scene_the_reader_has_had():
    [row] = findings_to_mend(CALLED, _audit(AMISS), ["第一章没有这件事。", SLATE])
    assert row["page"] == 2
    shown = edit_messages("数结", CALLED, [row])[1]["content"]
    assert "以此为准（第2章写过，读者看过了：只拿来对次序、名字、数目" in shown and "不把那时候的动作和话搬过来再演一遍" in shown
    [bare] = findings_to_mend(CALLED, _audit(AMISS))
    assert "page" not in bare and "以此为准：第六行" in edit_messages("数结", CALLED, [bare])[1]["content"]


def test_what_a_card_says_is_no_scene():
    card = _finding("他右手能握笔了", "P1-S1", authority_evidence="右手食指中指两指骨折，写不了字，左手抄写")
    assert "page" not in findings_to_mend(CALLED, _audit(card), [SLATE])[0]
    promise = _finding("约的是辰时", "P1-S1", authority_evidence="他说：“明日辰时，带着那两册账到闸口来，一个人来，不要带灯。”")
    assert "page" not in findings_to_mend(CALLED, _audit(promise), ["他说：“明日辰时，带着那两册账到闸口来，一个人来，不要带灯。”"])[0], "his words may be quoted"


def test_two_names_change_places_and_nobody_leans_over_the_slate_again():
    """Told that 王二顺 was the sixth line, the editor let the tall man read him out letter by letter as eight chapters before."""
    mended, asked = _mend(
        _audit(AMISS), {"edits": [SWAPPED[0], LEANED_OVER]}, {"edits": SWAPPED}, draft=CALLED, earlier=["", SLATE],
    )
    assert len(asked) == 2 and "只要照第2章把错的那一点改对，P3-S1 却把那一章的“凑过来，磕磕巴巴补念：" in asked[1][-1]["content"]
    assert mended.draft.startswith("“吴二狗。”第四结。\n\n“赵大。”第五结。\n\n“王二顺。”第六结。\n\n风从海面上")


def test_the_second_answer_is_taken_as_it_is():
    mended, asked = _mend(
        _audit(AMISS), {"edits": [SWAPPED[0], LEANED_OVER]}, {"edits": [SWAPPED[0], LEANED_OVER]}, draft=CALLED, earlier=["", SLATE],
    )
    assert len(asked) == 2 and "第六结。瘦高盐户在绳外凑过来" in mended.draft, "the order is right in it, and that was the mistake"


def test_what_already_stood_in_the_sentence_is_no_scene_played_over():
    leaning = CALLED.replace("“赵大。”第六结。", "瘦高盐户凑过来，磕磕巴巴补念：“赵大。”第六结。")
    renamed = _edit("P3-S1", "瘦高盐户凑过来，磕磕巴巴补念：“王二顺。”第六结。")
    mended, asked = _mend(_audit(AMISS), {"edits": [SWAPPED[0], renamed]}, draft=leaning, earlier=["", SLATE])
    assert len(asked) == 1 and "补念：“王二顺。”第六结。" in mended.draft
