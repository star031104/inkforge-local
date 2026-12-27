"""One person under two names, memory with all its ledgers, and mistakes that stay in their chapter."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

import app.director.service as director_runtime
from app.api import container
from app.review.memory_settlement import _apply_director_memory
from app.storage.project_store import ProjectStore
from app.storage.schema.project import ensure_project_defaults
from app.story.cast import card_name, card_names, use_card_names, who_is_who
from app.story.matters import render_reckoning
from app.story.memory_extraction import build_stage_inputs
from app.story.standing_errors import note_standing_errors, render_standing_errors, standing_errors
from app.story.temporal_context import chapter_context
from app.writing.requests import ChapterActionRequest

CAST = [
    {"id": "a", "name": "孟川", "aliases": ["宋九", "书手"], "role": "水文观测员", "goal": "活下来"},
    {"id": "b", "name": "钟四娘", "aliases": ["四娘", "段长"], "role": "段长"},
    {"id": "c", "name": "陈段长", "aliases": ["段长", "书手"], "role": "另一处的段长"},
]
TEXT = "宋九把半块潮牌塞进衣襟，右手缠着的布又渗出血来。四娘看着他，没有再赶他走，只把灯往他那边推了推。" * 3


def _project(**extra) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "潮", "characters": deepcopy(CAST),
        "chapters": [{"id": f"c{n}", "title": f"第{n}章", "content": ""} for n in range(1, 8)], **extra,
    })


# --- one person, several names --------------------------------------------------

def test_every_name_leads_to_the_card_unless_two_people_share_it():
    names = card_names({"characters": CAST})
    assert [card_name(names, text) for text in ("宋九", "孟川", "宋九（孟川）", "孟川/宋九", " 四娘 ")] == ["孟川"] * 4 + ["钟四娘"]
    assert [card_name(names, text) for text in ("段长", "书手", "豆子", "", "孟川、钟四娘")] == [""] * 5
    assert who_is_who({"characters": CAST}) == "孟川（也叫 宋九、书手）、钟四娘（也叫 四娘、段长）、陈段长（也叫 段长、书手）"
    result = {
        "timeline": [{"participants": ["宋九", "孟川", "豆子"]}], "matters": [{"who": "宋九", "to": "赌坊"}],
        "plot_threads": [{"stakeholders": ["四娘", "段长"]}, "坏"], "character_updates": None,
    }
    use_card_names({"characters": CAST}, result)
    assert result["timeline"][0]["participants"] == ["孟川", "豆子"] and result["matters"][0] == {"who": "孟川", "to": "赌坊"}
    assert result["plot_threads"][0]["stakeholders"] == ["钟四娘", "段长"]


def test_what_happens_to_the_false_name_is_kept_on_the_card():
    project = _project()
    chapter = project["chapters"][0]
    chapter["content"] = TEXT
    _apply_director_memory(project, chapter, {
        "summary": "宋九收起潮牌。", "facts": [],
        "character_updates": [{"name": "宋九", "state": "右手渗血", "evidence": "右手缠着的布又渗出血来"}],
        "relationship_updates": [{"left": "宋九", "right": "四娘", "state": "不再赶他走", "evidence": "没有再赶他走"}],
        "item_updates": [{"item": "半块潮牌", "state": "active", "holder": "宋九", "evidence": "宋九把半块潮牌塞进衣襟"}],
        "injury_updates": [{"character": "宋九", "injury": "右手伤", "state": "fresh", "severity": "medium", "evidence": "右手缠着的布又渗出血来"}],
    })
    assert project["characters"][0]["state"] == "右手渗血"
    [relation] = project["memory"]["relationships"]
    assert {relation.get("left"), relation.get("right")} == {"孟川", "钟四娘"} and relation["state"] == "不再赶他走"
    later = chapter_context(project, 1)
    assert later["characters"][0]["state"] == "右手渗血"
    known = "\n".join(build_stage_inputs(project, 1, TEXT)[1].values())
    assert "孟川" in known and "半块潮牌" in known


# --- memory is asked with everything it has to keep apart ---------------------------

def test_extraction_reads_open_matters_people_without_a_card_and_core_facts(monkeypatch):
    project = _project(planning={"master": {"core_facts": [{"line": "大潮比官历早", "wrong": "大潮比官历晚"}]}})
    project["chapters"][0].update(content=TEXT, story_date="五月初三")
    project["memory"]["matters"] = [{
        "code": "K1", "what": "还赌坊四十贯", "status": "open", "chapter_number": 1, "source_chapter_id": "c1",
    }]
    project["memory"]["minor_people"] = [{"name": "李观保", "who": "盐户", "chapter_number": 1, "source_chapter_id": "c1"}]
    asked = {}

    async def staged(_settings, shared, blocks, **_kwargs):
        asked.update(blocks, shared=shared)
        return {"summary": "宋九来还钱。", "facts": []}

    monkeypatch.setattr("app.review.memory_service.extract_staged_memory", staged)
    asyncio.run(container.chapter_memory(ChapterActionRequest(project=project, chapter_id="c2", draft=TEXT + "李观保也来了。")))
    assert "[K1] 还赌坊四十贯" in asked["matters"] and "李观保" in asked["minor_people"]
    assert "大潮比官历早" in asked["facts"] and "孟川（也叫 宋九" in asked["shared"] and "括号前的名字" in asked["shared"]


# --- mistakes that stay in the book ----------------------------------------------------

WRONG = {
    "severity": "high", "checker": "world", "category": "设定", "message": "夜里不该敲鼓（P3-S1、P4-S2），正文写了鼓声",
    "authority_evidence": "夜间不敲鼓，涨挂红灯落挂白灯", "evidence_verified": True,
    "evidence": [{"id": "P3-S1", "quote": "夜里三声鼓响，潮涨上来了。"}],
}


def test_an_uncorrected_mistake_is_told_to_the_next_chapters_only():
    project = _project()
    project["chapters"][2]["content"] = "夜里三声鼓响，潮涨上来了。"
    note_standing_errors(project["chapters"][2], [WRONG])
    line = render_standing_errors(project, 3)
    assert line == "- 第3章：夜里不该敲鼓，正文写了鼓声（写的是“夜里三声鼓响，潮涨上来了。”）；应当以这句为准：夜间不敲鼓，涨挂红灯落挂白灯"
    assert "写错、还没有改的地方" in render_reckoning(project, 3) and line in render_reckoning(project, 3)
    assert render_standing_errors(project, 2) == "" and render_standing_errors(project, 7) == ""
    shared, _blocks = build_stage_inputs(project, 2, project["chapters"][2]["content"])
    assert "审校确认本章写错的地方" in shared and "夜间不敲鼓" in shared
    project["chapters"][2]["content"] = "夜里挂起红灯，潮涨上来了。"
    assert standing_errors(project["chapters"][2]) == [] and render_reckoning(project, 3) == ""
    note_standing_errors(project["chapters"][2], [])
    assert "standing_errors" not in project["chapters"][2]
    # What was only told twice has no right side to hold on to: 应当以这句为准 would be the sentence of the chapter before.
    note_standing_errors(project["chapters"][2], [{**WRONG, "message": "又来一遍：挂灯的经过和上一章一样"}])
    assert "standing_errors" not in project["chapters"][2]


@pytest.fixture
def book(monkeypatch, tmp_path):
    store = ProjectStore(tmp_path / "errors.db")
    monkeypatch.setattr(container, "store", store)
    monkeypatch.setattr(container, "_launch_director", lambda _task_id: None)
    project = store.create("潮")
    project["settings"].update(target_words=900, rolling_replan=False)
    project["characters"] = deepcopy(CAST)
    project["chapters"] = [
        {"id": f"c{n}", "title": f"第{n}章", "content": "", "route": {"goal": f"守第{n}夜", "ending_hook": "天亮"}} for n in (1, 2)
    ]
    return store, store.save(project["id"], project, reason="fixture")


def test_the_director_hands_the_mistakes_on(book, monkeypatch):
    store, project = book
    written, extracted = [], []

    async def plan(_body):
        return {"goal": "守夜"}

    async def audit(body):
        issues = [deepcopy(WRONG)] if body.chapter_id == "c1" else []
        return {"score": 60 if issues else 95, "verdict": "revise" if issues else "pass", "requires_review": False,
                "issues": issues, "local_checks": {"score": 100, "verdict": "pass", "issues": []}}

    async def staged(_settings, shared, _blocks, **_kwargs):
        extracted.append(shared)
        return {"summary": "守了一夜。", "facts": []}

    async def stream(_settings, messages, **kwargs):
        written.append("\n".join(str(item["content"]) for item in messages))
        yield "\n\n".join(["夜里三声鼓响，潮涨上来了。", *(f"第{n}更，宋九记下一笔，灯芯又短了{n}分。" for n in range(1, 40)), "天亮了。"])
        kwargs["outcome"].observe({"choices": [{"finish_reason": "stop"}]})

    monkeypatch.setattr(container, "chapter_plan", plan)
    monkeypatch.setattr(container, "chapter_audit", audit)
    monkeypatch.setattr(director_runtime, "chat_stream", stream)
    monkeypatch.setattr(director_runtime, "_director_candidate_gate_failures", lambda *_a: [])
    monkeypatch.setattr("app.review.memory_service.extract_staged_memory", staged)
    task = store.create_director_task(project["id"], {
        "phase": "chapters", "chapter_index": 0, "status": "queued", "task_type": "writing",
        "config": {"quality_threshold": 78, "max_revision_attempts": 0, "target_words": 900, "continue_on_quality_debt": True},
    })
    asyncio.run(container._run_auto_director(task["id"]))
    saved = store.get(project["id"])
    assert standing_errors(saved["chapters"][0])[0]["right"] == "夜间不敲鼓，涨挂红灯落挂白灯"
    assert "审校确认本章写错的地方" in extracted[0] and "审校确认本章写错的地方" not in extracted[1]
    assert "第1章：夜里不该敲鼓" in written[-1] and "第1章：夜里不该敲鼓" not in written[0]
