"""Planner and writer go on from the last two chapters themselves, not from their closing lines and a summary."""
from __future__ import annotations

import asyncio

from app.planning.service import build_planning_handlers
from app.storage.schema.project import default_project
from app.story.chapter_boundary import PREVIOUS_ENDING_TITLE
from app.story.near_text import NEAR_CHARS, NEAR_TITLE, near_chapters, render_near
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
