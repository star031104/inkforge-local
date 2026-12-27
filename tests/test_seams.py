"""A chapter read sentence by sentence: the whole first draft, and later the places where a correction meets the rest."""
from __future__ import annotations

import asyncio

import pytest

from app.director.final_fixes import small_slips
from app.director.prose import HANDS_NOTE, scene_instruction
from app.planning.prompts import CHAPTER_PLAN_PROMPT
from app.review import focused_critics
from app.review.chapter_edits import EDIT_SYSTEM
from app.review.focused_critics import BLOCK_LABELS, beside_changed, run_focused_critics
from app.review.moved import moved
from app.review.page_reading import (
    BY_THE_EDIT, PAGE_CHARS, PROOF, WAS_THERE, Change, by_the_edit, changes, page_ranges, proof_findings, taken_back, was_there,
)
from app.story.evidence import bind_evidence, number_draft, penalty_total, split_draft_units

CLOUD = {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"}
LOCAL = {"base_url": "http://127.0.0.1:8080/v1", "model": "local"}
ASKED, SILENT = "“守门的周老？”", "老人抬了抬眼，没应，也没否认。"
TOLD = "老人开口：“我姓周，周守门，守了三十年。”"
LINES = [*(f"伙计点第{number}盏灯。" for number in range(1, 13)), ASKED, SILENT, *(f"他又数到第{number}级。" for number in range(1, 25))]
DRAFT = "\n\n".join(LINES)
MENDED = DRAFT.replace(ASKED, TOLD)
SEAM, PAGE = "改动的地方前后读不读得顺", "一句一句校读"
BLOCKS = {key: "权威上下文" for key in BLOCK_LABELS if key != "near"}
UNKNOWN = {"checker": "facts", "severity": "medium", "message": "老人是谁没有写明", "evidence_ids": ["P13-S1"], "authority_evidence": "守门人姓周"}
BROKEN = {
    "severity": "medium", "message": "改坏了：老人刚报了姓名，下一句又写他没应", "evidence_ids": ["P14-S1"],
    "authority_evidence": SILENT, "suggestion": "让伙计叫他一声周老", "transition": "无",
}
LAMPS = {
    "severity": "medium", "message": "读不通：第三盏灯前面已经点过", "evidence_ids": ["P11-S1"], "authority_evidence": "伙计点第3盏灯。",
    "suggestion": "删掉", "transition": "无",
}


@pytest.fixture(autouse=True)
def _clear():
    focused_critics._last_runs.clear()
    yield
    focused_critics._last_runs.clear()


def _read(settings, draft, seam=None, page=None, **options):
    """One audit of ``draft``; ``(result, warnings, what the seam reader was asked, what the page readers were asked)``."""
    asked: dict[str, list[str]] = {SEAM: [], PAGE: []}
    answers = {SEAM: seam, PAGE: page}

    async def completion(_settings, messages, **_options):
        last = messages[-1]["content"]
        for name, answer in answers.items():
            if name in last:
                asked[name].append(last)
                if isinstance(answer, Exception):
                    raise answer
                return {"issues": answer or []}, []
        if "修订复核" in last:
            return {"results": [{"id": "I1", "status": "resolved"}]}, []
        return {"issues": [UNKNOWN] if draft == DRAFT and "合并审计" in last else []}, []

    result, warnings = asyncio.run(run_focused_critics(
        settings, BLOCKS, number_draft(draft), completion=completion, audit_key="p:c", draft=draft, budget="merged", escalate_on=(), **options,
    ))
    return result, warnings, asked[SEAM], asked[PAGE]


def test_a_draft_is_dealt_out_in_stretches_that_end_with_a_paragraph():
    assert page_ranges(DRAFT) == [("P1-S1", f"P{len(LINES)}-S1")] and page_ranges("") == []
    long = "\n\n".join("他把门闩插上，又去看了一回灯。雨还没有停。" * 5 for _number in range(30))
    ranges, ids = page_ranges(long), [unit_id for unit_id, _start, _sentence in split_draft_units(long)]
    assert len(ranges) == round(len(long) / PAGE_CHARS) == 3 and ranges[0][0] == ids[0] and ranges[-1][1] == ids[-1]
    for (_first, last), (following, _end) in zip(ranges, ranges[1:]):
        assert ids.index(following) == ids.index(last) + 1 and following.endswith("-S1"), "nothing is left out and nobody begins in the middle"
    assert len(page_ranges(long * 9)) == 6


def test_every_stretch_of_a_first_draft_has_a_reader_of_its_own():
    result, _warnings, seams, [task] = _read(CLOUD, DRAFT, page=[LAMPS])
    assert not seams and "从 P1-S1 起一句一句往下读" in task and "最多5个" in task
    found = next(item for item in result["issues"] if item["category"] == PROOF)
    assert found["severity"] == "low" and found["checker"] == "near" and {"checker": "pages", "status": "completed", "issues": 1} in result["checkers"]
    [slip] = small_slips({"issues": [bind_evidence(DRAFT, found)]})
    assert slip["message"] == LAMPS["message"], "it is mended like a proof, whether the chapter passes or not"
    assert result["critic_calls"] == 3, "the lists, what may be wrong, and the page itself"
    assert _read(CLOUD, DRAFT, page=[LAMPS], force_full=True)[3] == [], "what passed its corrections is not read from the start again"
    assert _read(CLOUD, DRAFT, proof=False)[3] == [] == _read(LOCAL, DRAFT)[3]


def test_what_nobody_mended_stays_open_in_the_last_reading():
    _read(CLOUD, DRAFT, page=[LAMPS])
    result, _warnings, _seams, pages = _read(CLOUD, DRAFT, force_full=True)
    assert not pages and [item["message"] for item in result["issues"] if item["category"] == PROOF] == [LAMPS["message"]]
    other, _warnings, _seams, _pages = _read(CLOUD, MENDED, force_full=True)
    assert not [item for item in other["issues"] if item["category"] == PROOF], "another draft was not read"


def test_a_reader_of_a_page_who_fails_costs_nothing_else():
    result, warnings, _seams, _pages = _read(CLOUD, DRAFT, page=ValueError("没有写完"))
    assert [item["message"] for item in result["issues"]] == [UNKNOWN["message"]] and any("校读有一段没有读完" in text for text in warnings)
    assert _read(CLOUD, MENDED)[0]["audit_mode"] == "verify", "the audit itself was whole"


def test_a_correction_is_read_together_with_the_sentences_that_stayed():
    first, _warnings, seams, _pages = _read(CLOUD, DRAFT)
    assert first["audit_mode"] == "full" and not seams, "nothing was corrected yet"
    result, _warnings, [task], pages = _read(CLOUD, MENDED, [BROKEN])
    assert result["audit_mode"] == "verify" and not pages
    assert f"[P13-S1] 现在写的是：{TOLD}\n  原来写的是：{ASKED}" in task and SILENT not in task.split("你是头一次")[0]
    [issue] = result["issues"]
    assert issue["category"] == BY_THE_EDIT and issue["severity"] == "medium" and issue["authority_evidence"] == SILENT
    assert {"checker": "seam", "status": "completed", "issues": 1} in result["checkers"] and result["critic_calls"] == 3


def test_a_slip_that_was_there_before_is_mended_and_costs_nothing():
    _read(CLOUD, DRAFT)
    old = {**BROKEN, "message": "读不通：前面数到第十二盏，这里又从第一级数起"}
    result, _warnings, _seams, _pages = _read(CLOUD, MENDED, [old])
    [issue] = result["issues"]
    assert issue["severity"] == "low" and issue["category"] == WAS_THERE and was_there(issue) and result["score"] == 100 and result["verdict"] == "pass"
    assert penalty_total([issue, {**issue, "category": BY_THE_EDIT, "severity": "medium"}]) == 8
    page, seam = (proof_findings({"issues": [{"message": "又说一遍：两句都说灯灭了", "severity": "medium"}, "坏的"]}, checker="near", seam=seam) for seam in (False, True))
    assert [item["severity"] for item in [*page, *seam]] == ["low", "low"] and [item["category"] for item in [*page, *seam]] == [PROOF, BY_THE_EDIT]


def test_only_what_stands_beside_a_correction_counts():
    _read(CLOUD, DRAFT)
    result = _read(CLOUD, MENDED, [{**BROKEN, "evidence_ids": ["P30-S1"]}])[0]
    assert result["issues"] == []
    order = [f"P1-S{number}" for number in range(1, 31)]
    assert beside_changed({"evidence_ids": ["P1-S18"]}, order, {"P1-S13"}) and not beside_changed({"evidence_ids": ["P1-S19"]}, order, {"P1-S13"})
    assert not beside_changed({"evidence_ids": []}, order, {"P1-S13"}) and not beside_changed({"evidence_ids": ["P9-S1"]}, order, {"P1-S13"})


def test_a_sentence_taken_out_leaves_a_seam_too():
    without = "\n\n".join(line for line in LINES if line != ASKED)
    assert changes(DRAFT, without) == [Change(("P13-S1",), "", ASKED)] and changes(DRAFT, MENDED) == [Change(("P13-S1",), TOLD, ASKED)]
    assert changes(DRAFT, "") == [] == changes(DRAFT, DRAFT) and changes("一。二。三。", "一。二。") == [Change(("P1-S2",), "", "三。")]
    _read(CLOUD, DRAFT)
    _result, _warnings, [task], _pages = _read(CLOUD, without)
    assert f"[P13-S1] 的前面删去了：{ASKED}" in task


def test_the_audit_stands_without_this_reader():
    _read(CLOUD, DRAFT)
    result, warnings, _seams, _pages = _read(CLOUD, MENDED, ValueError("没有写完"))
    assert result["audit_mode"] == "verify" and result["verdict"] == "pass" and any("校读有一段没有读完" in text for text in warnings)
    focused_critics._last_runs.clear()
    _read(LOCAL, DRAFT)
    result, _warnings, seams, _pages = _read(LOCAL, MENDED, [BROKEN])
    assert not seams and result["issues"] == [], "a local model answers one call after the other"


def test_whoever_writes_a_scene_first_thinks_of_who_holds_what():
    scenes = [{"purpose": f"第{number}场", "conflict": "对方不肯", "outcome": "他拿到了钥匙"} for number in (1, 2)]
    for number in (1, 2):
        assert HANDS_NOTE in scene_instruction("写这一章。", scenes, number, "他把钥匙挂回墙上。")
    assert "用不着的收起、放下就不写" in HANDS_NOTE, "it is no call for more handling of things"


def test_nobody_stands_up_and_tells_who_he_is():
    assert "不让他自己站出来报姓名、报来历" in EDIT_SYSTEM and "前后各三句连起来读一遍" in EDIT_SYSTEM
    assert "离开以前要写到这件事怎么样了" in CHAPTER_PLAN_PROMPT and "还不知道信不信得过的人" in CHAPTER_PLAN_PROMPT


def test_one_correction_is_taken_back_and_the_others_stay():
    old = "他把门闩插上。\n\n雨还没有停。他去看了一回灯。\n\n“谁？”外头没有人应。"
    new = "他把门闩插上，又推了推。\n\n雨停了。他去看了一回灯。\n\n“谁？”老周应了一声。"
    ids = {sentence: unit_id for unit_id, _start, sentence in split_draft_units(new)}
    [broken] = [unit_id for sentence, unit_id in ids.items() if "雨停了" in sentence]
    assert taken_back(old, new, {broken}) == new.replace("雨停了。", "雨还没有停。")
    assert taken_back(old, new, set()) == new and taken_back(old, new, set(ids.values())) == old
    # A sentence put in goes, one taken out comes back, each with the space it had.
    added = old.replace("雨还没有停。", "雨还没有停。风也大了。")
    [place] = [unit_id for unit_id, _start, sentence in split_draft_units(added) if "风也大了" in sentence]
    assert taken_back(old, added, {place}) == old
    cut = old.replace("雨还没有停。", "")
    [beside] = [unit_id for unit_id, _start, sentence in split_draft_units(cut) if "看了一回灯" in sentence]
    assert taken_back(old, cut, {beside}) == old


def test_of_a_sentence_that_was_moved_both_ends_go_back():
    shut = "他起身，把通里屋的门掩上，门轴吱了一声。"
    old = f"“几时？”她问。\n\n他低声说：“初九。”\n\n她想了想。\n\n他先朝外头看。{shut}她的手停住了。\n\n“我不是他。”他说。"
    new = f"“几时？”她问。\n\n{shut[:-1]}，又坐回去，低声说：“初九。”\n\n她想了想。\n\n他先往门那边听。她的手停住了。\n\n“我不姓陆。”他说。"
    ids = {sentence.strip(): unit_id for unit_id, _start, sentence in split_draft_units(new)}
    here = next(unit_id for sentence, unit_id in ids.items() if "又坐回去" in sentence)
    there = next(unit_id for sentence, unit_id in ids.items() if "往门那边听" in sentence)
    for broken in (here, there):
        whole = taken_back(old, new, {broken})
        assert whole.count("把通里屋的门掩上") == 1 and "又坐回去" not in whole and whole.endswith("“我不姓陆。”他说。"), broken
    assert moved((shut, ""), ("“初九。”", "“初九。”")) == "" and moved(("他没有答。", ""), ("", "他没有答。")) == "", "that stands on every page"
    assert moved((shut, shut), ("", shut)) == "", "it never left"


def test_a_break_two_readers_saw_is_still_the_correction_s():
    seam = {**BROKEN, "checker": "facts", "category": "事实细节", "also_found_by": ["人物", BY_THE_EDIT]}
    assert by_the_edit({"issues": [UNKNOWN, seam, "坏"]}) == [seam] and by_the_edit({"issues": [UNKNOWN]}) == [] and by_the_edit({}) == []


def test_whose_head_the_page_is_in_is_read_for_as_well():
    _result, _warnings, _seam, [asked] = _read(CLOUD, DRAFT)
    assert "忽然写出了别人心里怎么想" in asked


def test_what_a_body_cannot_do_is_read_for_as_well():
    """“他右手指头就去摸那两根断指”: they are on that very hand, and five readers passed over it."""
    _result, _warnings, _seams, pages = _read(CLOUD, DRAFT)
    assert pages and all("一只手去按它自己" in asked and "照字面做不出来的动作" in asked for asked in pages)


def test_the_sky_and_the_way_things_lie_are_read_for_as_well():
    """The sun went down over a sea that lies to the east, and it took fifteen minutes from the afternoon to dusk."""
    _result, _warnings, _seams, pages = _read(CLOUD, DRAFT)
    assert pages and all("早晨的日头在东，傍晚在西" in asked and "天色却过了大半天" in asked for asked in pages)


def test_the_plan_says_what_he_is_really_after():
    """He asked for the errand to the very tower he had been pushed from, and no reader was told why."""
    assert "为的是哪一件放不下的事" in CHAPTER_PLAN_PROMPT and "want 里写明图什么" in CHAPTER_PLAN_PROMPT
    assert "这个缘故读者还不知道的，在那一场的 tells 里写明" in CHAPTER_PLAN_PROMPT and "想起什么、忍住了什么" in CHAPTER_PLAN_PROMPT
