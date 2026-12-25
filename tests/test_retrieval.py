"""A chapter is reminded of a few memories of every kind, each once, and of the right stretch of an old page."""
from __future__ import annotations

import asyncio

from app.planning.service import build_planning_handlers
from app.storage.project_store import ProjectStore
from app.storage.schema.project import default_project
from app.story.epistemics import render_epistemic_context
from app.story.knowledge import render_knowledge_context
from app.story.retrieval import EXCERPT_CHARS, excerpt, render_memories, retrieve_memories
from app.writing.requests import ChapterActionRequest

PLAIN = "老周在柜台后面拨算盘，伙计把门板一块一块卸下来，街上的人来来往往。"
KEY = "老周把铜钥匙挂回后屋的钉子上，说没有掌柜点头谁也不许开那只药箱。"
WEATHER = (
    "雪压断了巷口的槐枝", "暑气把青石板晒得发白", "梅雨下得墙根长出绿苔", "北风卷着沙子扑上招牌",
    "大雾里只听得见驴铃", "霜在瓦上结了薄薄一层", "雷声从城西滚到城东", "桂花落了满满一院子",
)


def _page(place: int, special: str = "") -> str:
    lines = [f"{PLAIN if row % 2 else ''}{WEATHER[place - 1]}，这是第{row}回，老周照旧把账本翻到新的一页。" for row in range(14)]
    lines.insert(9, special)
    return "\n".join(line for line in lines if line)


def _book() -> dict:
    project = default_project("p", "药铺", "2026-01-01T00:00:00Z")
    project["chapters"] = [
        {"id": f"c{number}", "title": f"第{number}天", "summary": f"老周第{number}天开门，伙计卸下门板。", "content": _page(number, KEY if number == 2 else "")}
        for number in range(1, 9)
    ] + [{"id": "c9", "title": "开箱", "summary": "", "content": ""}]
    project["memory"]["facts"] = [
        {"id": "f1", "text": "药箱的铜钥匙挂在后屋钉子上", "importance": 3},
        {"id": "f2", "text": "老周和伙计每天一早卸下门板开门", "importance": 3},
        {"id": "f3", "text": "掌柜姓何", "importance": 5},
    ]
    project["memory"]["timeline"] = [{
        "id": "t1", "time": "第二天", "location": "后屋", "event": "老周把钥匙挂回钉子上", "participants": ["老周"], "effects": ["药箱锁着"],
    }]
    project["memory"]["relationships"] = [{"id": "r1", "left": "老周", "right": "伙计", "state": "老周信得过伙计，钥匙的事只告诉了他"}]
    return project


def _indexed(project: dict) -> list[dict]:
    pages = [
        {"source_id": f"{chapter['id']}:passage:{part}", "kind": "passage", "title": f"{chapter['title']}·正文片段{part + 1}",
         "content": chapter["content"], "chapter_number": number}
        for number, chapter in enumerate(project["chapters"][:8], 1) for part in range(3)
    ]
    return [
        *pages,
        {"source_id": "c2:summary", "kind": "chapter", "title": "第2天", "content": project["chapters"][1]["summary"], "chapter_number": 2},
        {"source_id": "t1", "kind": "timeline", "title": "时间线", "content": "第二天｜后屋：老周把钥匙挂回钉子上", "chapter_number": 2},
        {"source_id": "f1", "kind": "fact", "title": "事实", "content": "药箱的铜钥匙挂在后屋钉子上", "chapter_number": 2},
    ]


QUERY = "老周要打开药箱，先得去后屋取铜钥匙，伙计在旁边看着。"


def test_every_kind_takes_its_turn_and_nothing_comes_twice():
    project = _book()
    hits = retrieve_memories(project, QUERY, 8, 12, indexed_hits=_indexed(project))
    kinds = [hit.kind for hit in hits]
    assert len(hits) == 12 and kinds[:2] == ["fact", "passage"]
    assert kinds.count("fact") == 3 and kinds.count("timeline") == 1 and kinds.count("relationship") == 1 and kinds.count("chapter") >= 1
    assert len({(hit.kind, hit.source_id) for hit in hits}) == 12, "the index knows the summary under another name"
    assert "后果：药箱锁着" in next(hit.content for hit in hits if hit.kind == "timeline"), "the fuller record stays"
    assert max([hit.source_id.split(":")[0] for hit in hits if hit.kind == "passage"].count(f"c{number}") for number in range(1, 9)) <= 2


def test_a_rare_word_counts_more_than_the_names_on_every_page():
    project = _book()
    hits = retrieve_memories(project, QUERY, 8, 3, indexed_hits=_indexed(project))
    assert hits[0].source_id == "f1" and hits[1].source_id.startswith("c2:"), "the only page with the key"
    assert KEY in hits[1].content and len(hits[1].content) <= EXCERPT_CHARS + 4 and hits[1].title.startswith("第2章·")


def test_what_the_prompt_shows_leaves_its_place_to_something_else():
    project = _book()
    shown = "已确认事实：\n- 药铺｜章节事实｜药箱的铜钥匙挂在后屋钉子上\n- 第2天：老周第2天开门，伙计卸下门板。"
    hits = retrieve_memories(project, QUERY, 8, 12, indexed_hits=_indexed(project), shown=shown)
    ids = {hit.source_id for hit in hits}
    assert "f1" not in ids and "c2" not in ids and "f2" in ids
    assert any(hit.kind == "passage" and KEY in hit.content for hit in hits), "a page is not in the prompt because its summary is"


def test_later_chapters_and_ended_facts_stay_out():
    project = _book()
    project["memory"]["facts"] += [
        {"id": "f8", "text": "药箱在第三天换了铜锁", "valid_from_chapter": 5}, {"id": "f9", "text": "药箱没有上锁", "valid_until_chapter": 1},
        {"id": "f7", "text": "药箱的钥匙被人配过", "confidence": "suspected", "visibility": "private"},
    ]
    hits = retrieve_memories(project, QUERY, 2, 12, indexed_hits=_indexed(project))
    assert {hit.source_id for hit in hits}.isdisjoint({"f8", "f9"})
    assert all(int(hit.title[1]) <= 2 for hit in hits if hit.kind in {"chapter", "passage"})
    text = render_memories(hits)
    assert "- 【事实】[未证实推测，不得写成客观真相][私密事实，不代表其他人物知情]药箱的钥匙被人配过" in text and "【前文原文】第2章·" in text


def test_an_excerpt_is_cut_at_sentences():
    text = _page(1, KEY)
    cut = excerpt(text, {"钥匙": 3.0, "药箱": 3.0})
    assert KEY in cut and cut.startswith("……") and cut.endswith("……") and len(cut) <= EXCERPT_CHARS + 4
    assert all(line.startswith(("老周", "雪")) for line in cut.strip("…").splitlines()) and not cut.strip("…").endswith(KEY)
    assert excerpt("短短一句。", {}) == "短短一句。"


def test_the_index_is_asked_for_the_words_that_lead_somewhere(tmp_path):
    store = ProjectStore(tmp_path / "p.db", tmp_path / "s.db")
    project = store.create("药铺")
    project["chapters"] = _book()["chapters"]
    project = store.save(project["id"], project)
    standing = "".join(chr(0x4E00 + number) for number in range(400, 900))  # a long instruction the book never uses
    found = store.search_project(project["id"], standing + PLAIN + "后屋的钉子上挂着铜钥匙", 9, 3)
    assert found and found[0]["source_id"].startswith("c2:passage")
    assert store.search_project(project["id"], standing, 9, 3) == []


def test_the_planner_sees_the_whole_book_so_far():
    project = _book()
    project["chapters"][8]["route"] = {"goal": "老周去后屋取铜钥匙开药箱"}
    project["characters"] = [{"id": "a", "name": "老周", "importance": "supporting", "knowledge": "知道钥匙挂在哪里"}]
    asked, looked_up = [], []

    async def completion(_settings, messages, **_options):
        asked.append(str(messages[-1]["content"]))
        raise ValueError("模型没有回答")

    def indexed(_project, query, _index, _limit):
        looked_up.append(query)
        return _indexed(project)

    handlers = build_planning_handlers(
        find_chapter_callback=lambda book, chapter_id: next((place, item) for place, item in enumerate(book["chapters"]) if item["id"] == chapter_id),
        indexed_retrieval_callback=indexed, structured_completion_callback=completion,
    )
    asyncio.run(handlers.chapter_plan(ChapterActionRequest(project=project, chapter_id="c9", instruction="")))
    text = asked[0]
    assert "老周去后屋取铜钥匙开药箱" in looked_up[0], "the search is about this chapter, not about the instruction"
    assert "【更早的章节" in text and "第1章·第1天：老周第1天开门" in text and text.count("老周第2天开门，伙计卸下门板。") == 1
    assert "药箱的铜钥匙挂在后屋钉子上" in text and KEY in text and "知道钥匙挂在哪里" in text


def test_a_fact_stands_once_among_the_hard_facts_and_what_the_reader_knows():
    project = _book()
    project["characters"] = [{"id": "a", "name": "老周", "importance": "main"}, {"id": "b", "name": "伙计", "importance": "supporting"}]
    facts = [
        {"id": f"g{number}", "text": f"第{number}件旧事说的是{WEATHER[number % 8]}", "reader_known": True, "source_chapter_id": "c1", "visibility": "private"}
        for number in range(8)
    ]
    secret = {"id": "s", "text": "老周偷偷配过一把药箱的铜钥匙", "reader_known": True, "source_chapter_id": "c3", "visibility": "private"}
    project["memory"]["facts"] = [*facts, secret]
    text = render_epistemic_context(project, 8, QUERY, {"伙计"})
    forbidden = next(line for line in text.splitlines() if line.startswith("明确不可知"))
    assert forbidden.split("：", 1)[1].startswith(secret["text"]), "what the chapter could let slip comes first"
    assert text.count(secret["text"]) == 2
    assert render_epistemic_context(project, 8, QUERY, {"伙计"}, shown=f"- 老周｜章节事实｜{secret['text']}").count(secret["text"]) == 1


def test_the_source_of_a_fact_is_a_chapter_number():
    project = _book()
    project["knowledge"] = {"facts": [{"subject": "老周", "predicate": "章节事实", "object": "药箱锁着", "source_ref": "chapter:c3", "evidence": "药箱锁着"}]}
    text, _names = render_knowledge_context(project, QUERY, ["老周"])
    assert "｜来源=第3章｜证据=药箱锁着" in text and "chapter:" not in text
