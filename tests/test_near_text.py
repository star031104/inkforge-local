"""Planner and writer go on from the last two chapters themselves, not from their closing lines and a summary."""
from __future__ import annotations

import asyncio

from app.planning.service import build_planning_handlers
from app.review.audit_service import _near_block
from app.review.focused_critics import BLOCK_LABELS, NEAR_CHECKER, NOTHING_BEFORE, run_focused_critics
from app.review.second_look import second_look
from app.storage.schema.project import default_project
from app.story.chapter_boundary import PREVIOUS_ENDING_TITLE
from app.story.near_text import NEAR_CHARS, NEAR_TITLE, copied_from, near_chapters, render_near
from app.writing.context_builder import build_prompt
from app.writing.prompts import NEAR_TEXT_RULE
from app.writing.requests import ChapterActionRequest

SAID = {
    1: "何掌柜说，欠的三吊钱端午前还清，不然铺子归他。",
    2: "伙计把那只碗扣在桌上，说从今往后不再替人尝药。",
    3: "老周没有应声，只把门闩轻轻插上。",
}


def _page(number: int, size: int = 1200) -> str:
    line = f"第{number}天的雨从檐口落下来，药铺里没有人说话。"
    return "\n\n".join([line, SAID[number], *[line] * (size // len(line))])


def _book(budget: int = 64000) -> dict:
    project = default_project("p", "药铺", "2026-01-01T00:00:00Z")
    project["settings"].update(context_budget=budget, base_url="https://api.deepseek.com", model="deepseek-chat")
    project["characters"] = [{"id": "a", "name": "老周", "importance": "main"}, {"id": "b", "name": "伙计", "importance": "supporting"}]
    project["chapters"] = [
        {"id": f"c{number}", "title": f"第{number}天", "summary": f"摘要里说第{number}天有雨。", "content": _page(number)} for number in SAID
    ] + [{"id": "c4", "title": "还钱", "summary": "", "content": "", "route": {"goal": "老周去还那三吊钱"}}]
    return project


def _writer(project: dict, **request) -> dict[str, str]:
    build = build_prompt(project, {"chapter_id": "c4", "mode": "instruction", "instruction": "写这一章。", "target_words": 1200, **request})
    return {"all": "\n".join(item["content"] for item in build.messages), "memories": "\n".join(hit.content for hit in build.retrieved_memories)}


def test_the_last_two_chapters_as_long_as_they_fit():
    project = _book()
    assert near_chapters(project, 3) == [2, 3] and near_chapters(project, 1) == [1] and near_chapters(project, 0) == []
    text = render_near(project, 3)
    assert text.startswith("第2章《第2天》\n") and "\n\n第3章《第3天》\n" in text and SAID[2] in text and SAID[3] in text and SAID[1] not in text
    project["chapters"][1]["content"] = _page(2, NEAR_CHARS)
    assert near_chapters(project, 3) == [3], "the nearest one always, the one before it only whole"
    project["chapters"][2]["content"] = _page(3, NEAR_CHARS * 2)
    text = render_near(project, 3)
    assert SAID[3] not in text and len(text) <= NEAR_CHARS + 20 and text.splitlines()[1].startswith("第3天的雨"), "its end, from a paragraph on"
    project["chapters"][2]["content"] = ""
    assert near_chapters(project, 3) == [], "nothing reaches over a chapter that is not written"
    assert near_chapters(_book(24000), 3) == [], "a small window has no room for them"


def test_the_writer_reads_them_whole_and_their_summaries_no_more():
    project = _book()
    indexed = [
        {"source_id": f"c{number}:passage:0", "kind": "passage", "title": f"第{number}天·正文片段1", "content": _page(number, 300), "chapter_number": number}
        for number in SAID
    ]
    shown = _writer(project, _indexed_memory_hits=indexed)
    assert NEAR_TITLE in shown["all"] and NEAR_TEXT_RULE in shown["all"] and SAID[2] in shown["all"] and SAID[3] in shown["all"]
    assert shown["all"].index(f"## {NEAR_TITLE}") < shown["all"].index("## 章节合同") < shown["all"].index("写这一章。")
    summaries = shown["all"].split("## 最近章节摘要", 1)[1].split("\n## ", 1)[0]
    assert "摘要里说第1天有雨" in summaries and "摘要里说第2天有雨" not in shown["all"] and "摘要里说第3天有雨" not in summaries
    assert SAID[1] in shown["memories"] and SAID[2] not in shown["memories"] and SAID[3] not in shown["memories"], "an older page gets the place"


def test_a_passage_to_mend_a_small_window_and_the_switch_do_without():
    project = _book()
    project["chapters"][3]["content"] = "老周数了数铜钱。"
    assert NEAR_TITLE not in _writer(project, mode="rewrite", selection="老周数了数铜钱。")["all"]
    assert NEAR_TITLE in _writer(project, mode="rewrite", selection="老周数了数铜钱。", _full_chapter_rewrite=True)["all"]
    for other in (_book(24000), _book()):
        if other["settings"]["context_budget"] > 24000:
            other["settings"]["near_text"] = False
        text = _writer(other)["all"]
        assert NEAR_TITLE not in text and "摘要里说第3天有雨" in text


def test_the_planner_goes_on_from_them_too():
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(str(messages[-1]["content"]))
        raise ValueError("模型没有回答")

    handlers = build_planning_handlers(
        find_chapter_callback=lambda book, chapter_id: next((place, item) for place, item in enumerate(book["chapters"]) if item["id"] == chapter_id),
        indexed_retrieval_callback=lambda *_args: [], structured_completion_callback=completion,
    )
    for switch in (True, False):
        asyncio.run(handlers.chapter_plan(ChapterActionRequest(project=_book(), chapter_id="c4", instruction="", config={"near_text": switch})))
    with_pages, without = asked[0], asked[-1]
    assert f"【{NEAR_TITLE}】" in with_pages and SAID[2] in with_pages and SAID[3] in with_pages and with_pages.count("摘要里说第3天有雨") == 0
    assert with_pages.index(NEAR_TITLE) < with_pages.index(PREVIOUS_ENDING_TITLE)
    assert NEAR_TITLE not in without and SAID[2] not in without and "摘要里说第3天有雨" in without


def test_the_sentences_a_draft_has_from_the_chapter_before():
    near = "他摸到灯架东头，把红灯挂上去。灯晃了两晃，稳了。崔叔没有回头。"
    draft = "豆子一路数到顶，摸到灯架东头，把红灯挂上去，灯晃了两晃，稳了。崔叔没说话。灯架东头空着。"
    assert copied_from(near, draft) == ["摸到灯架东头把红灯挂上去灯晃了两晃稳了崔叔没"], "marks do not hide it"
    assert copied_from(near, "他把灯挂在东头，稳了。") == [] == copied_from("", draft) == copied_from(near, "")
    project = _book()
    block = _near_block(project, 3, f"新的一天。{SAID[3]}老周出门去了。")
    assert block.startswith("【草稿里和原文一字不差的几处") and "老周没有应声只把门闩轻轻插上" in block.split("\n")[1] and SAID[2] in block
    assert _near_block(project, 3, "他带上三吊钱出门去了。") == render_near(project, 3)


READER = "你是记性最好的那种读者"
BLOCKS = {**{key: "权威上下文" for key in BLOCK_LABELS}, "near": f"第3章《第三天》\n{SAID[3]}"}
AGAIN = {
    "severity": "medium", "category": "又来一遍", "confidence": 0.9, "evidence_ids": ["P1-S1"], "evidence": "老周没有应声，只把门闩轻轻插上。",
    "message": "又来一遍：老周插门闩在上一章刚写过", "authority_evidence": SAID[3], "suggestion": "删掉这一句",
}


def _critics(near_answer, asked: list):
    async def completion(_settings, messages, **_options):
        asked.append(messages)
        if READER not in messages[-1]["content"]:
            return {"issues": []}, []
        if isinstance(near_answer, Exception):
            raise near_answer
        return near_answer, []
    return completion


def _audit(near_answer, blocks=None, **options):
    asked: list = []
    draft = f"{SAID[3]}他等了一阵，转身去还那三吊钱。"
    result, warnings = asyncio.run(run_focused_critics(
        {}, blocks or BLOCKS, f"[P1-S1]{SAID[3]}[P1-S2]他等了一阵，转身去还那三吊钱。", completion=_critics(near_answer, asked), draft=draft, **options,
    ))
    return result, warnings, asked


def test_a_reader_with_the_last_chapters_in_mind_reads_beside_the_others():
    result, _warnings, asked = _audit({"issues": [AGAIN]}, budget="merged")
    near = [messages for messages in asked if READER in messages[-1]["content"]]
    assert len(near) == 1 and len(asked) == 2 and SAID[3] in near[0][-1]["content"] and result["critic_calls"] == 2
    [issue] = result["issues"]
    assert issue["checker"] == "near" and issue["authority_evidence"] == SAID[3]
    assert {"checker": "near", "status": "completed", "issues": 1} in result["checkers"]
    _result, _warnings, asked = _audit({"issues": []}, blocks={**BLOCKS, "near": ""}, budget="merged")
    assert len(asked) == 1, "a small window has no room for such a reader"


def test_the_first_chapter_is_read_for_what_makes_no_sense():
    unclear = {
        **AGAIN, "category": "读不通", "message": "读不通：门闩在老周手里，说话的却是伙计", "authority_evidence": "他等了一阵，转身去还那三吊钱。",
    }
    assert _near_block(_book(), 0, "开头。") == NOTHING_BEFORE
    result, _warnings, asked = _audit({"issues": [unclear]}, blocks={**BLOCKS, "near": NOTHING_BEFORE}, budget="merged")
    [task] = [messages[-1]["content"] for messages in asked if READER in messages[-1]["content"]]
    assert NOTHING_BEFORE in task and "读不通" in task and [item["message"] for item in result["issues"]] == [unclear["message"]]


def test_when_he_fails_the_audit_still_counts():
    result, warnings, _asked = _audit(ValueError("没有写完"), budget="merged")
    assert result["issues"] == [] and result["verdict"] == "pass" and any(NEAR_CHECKER.label in text for text in warnings)
    assert {"checker": "near", "status": "failed"} in result["checkers"]


def test_what_is_told_again_is_judged_by_what_the_reader_gets_out_of_it():
    asked = []

    async def judge(_settings, messages, **_options):
        asked.append(messages)
        return {"results": []}, []

    asyncio.run(second_look(
        {}, [{**AGAIN, "checker": "near", "issue_id": "I1"}], BLOCKS, f"[P1-S1]{SAID[3]}", draft=SAID[3], system="", completion=judge, prepare=None,
    ))
    assert asked and "又来一遍" in str(asked) and SAID[3] in str(asked), "the second reader has the same two chapters"
