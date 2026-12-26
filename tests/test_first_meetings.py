"""Whoever hides something about the lead shows one thing of it when the two first meet, and the page does not say why."""
from __future__ import annotations

import asyncio
import json

from app.planning import unspoken
from app.planning.reader_tasks import reader_note
from app.planning.service import build_planning_handlers
from app.planning.unspoken import meeting_note, unspoken_lines
from app.story.chapter_contract import build_contract, render_contract
from app.writing.dialogue_rehearsal import rehearse_dialogue
from app.writing.requests import ChapterActionRequest
from tests.test_plan_facts_and_second_look import _plan

SPEC = "孟川醒来时成了书手宋九。原来的宋九欠赌坊四十贯。"
HIDES = "他亲眼看见有人把宋九从台上推下去。他怕说出来连累豆子"
SIGN = "接簿的手停了一下，问了一句“摔得不轻”"
UNKNOWING = "见到他的那一下，手上或者话上有一点看得见的不一样，在场的人当成了别的缘故"


def _scene(choice: str, outcome: str) -> dict:
    return {"when": "清早", "place": "望潮台", "want": "", "obstacle": "", "choice": choice, "outcome": outcome, "tells": ""}


PLAN = {"scenes": [
    _scene("宋九在桥头等船，廖三报出数目", "廖三走了"),
    _scene("宋九上台去还簿，崔守拙拦在门口", "崔守拙收下簿子"),
    _scene("宋九下台，回头又看见崔守拙", "他没有问"),
]}


def _project(*earlier: dict) -> dict:
    return {
        "production_spec": SPEC, "memory": {"timeline": []}, "planning": {"volumes": []}, "settings": {},
        "characters": [
            {"id": "a", "name": "孟川", "aliases": ["宋九"], "role": "主角，水文观测员", "secrets": "他不是宋九"},
            {"id": "b", "name": "崔守拙", "role": "望潮台守台人", "secrets": HIDES},
            {"id": "c", "name": "廖三", "role": "赌坊收账的", "secrets": "他自己也欠着上头的钱"},
        ],
        "chapters": [*earlier, {"id": "now", "title": "上台", "content": "", "plan": PLAN}],
    }


def test_the_planner_hears_who_hides_something_about_the_lead():
    note = meeting_note(_project(), 0, "宋九上台还簿，崔守拙拦着；廖三也来了")
    assert "- 崔守拙：他亲眼看见有人把宋九从台上推下去" in note and '"unspoken"' in note
    assert "廖三" not in note and "豆子" not in note, "his own debts are no matter between the two, and one sentence is enough"
    assert meeting_note(_project(), 0, "宋九在桥头等船") == "", "he is not in this chapter"
    met = {"id": "before", "content": "崔守拙坐在台上。崔守拙没有抬头。风大，崔守拙把门掩了。"}
    assert meeting_note(_project(met), 1, "崔守拙拦在门口") == "" and unspoken_lines(_project(met), 1, PLAN, [f"崔守拙：{SIGN}"]) == []


def test_the_sign_is_what_the_planner_chose_unless_it_tells_the_secret():
    [line] = unspoken_lines(_project(), 0, PLAN, [f"崔守拙：{SIGN}。", "廖三：把日子又说了一遍"])
    assert line == f"崔守拙头一次和孟川碰面，心里有一件和他有关的事没有说：{SIGN}（只写看得见、听得见的，不说缘故）"
    for answer in (["崔守拙：想起亲眼看见有人把他从台上推下去"], ["崔守拙：愣住"], [], None, "崔守拙", [None]):
        assert UNKNOWING in unspoken_lines(_project(), 0, PLAN, answer)[0], answer
    alone = {"scenes": [_scene("崔守拙在台上换灯", "灯亮了")]}
    assert unspoken_lines(_project(), 0, alone, [f"崔守拙：{SIGN}"]) == [], "the two do not meet"


def test_the_plan_of_the_chapter_keeps_the_sign_it_was_asked_for():
    project = _project()
    project["chapters"][0] |= {"plan": {}, "route": {"goal": "宋九上台还簿，崔守拙拦在门口"}}
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(str(messages[-1]["content"]))
        return {**_plan(), "scenes": PLAN["scenes"], "unspoken": [f"崔守拙：{SIGN}"]}, []

    handlers = build_planning_handlers(
        find_chapter_callback=lambda _book, _id: (0, _book["chapters"][0]),
        indexed_retrieval_callback=lambda *_args: [], structured_completion_callback=completion,
    )
    plan = asyncio.run(handlers.chapter_plan(ChapterActionRequest(
        project=project, chapter_id="now", instruction="", config={"plan_review": False, "plan_facts": False},
    )))
    assert "- 崔守拙：他亲眼看见有人把宋九从台上推下去" in asked[0] and '"unspoken"' in asked[0]
    assert [SIGN in line for line in plan["unspoken"]] == [True]


def test_the_chapter_owes_the_sign_and_the_scene_they_meet_in_is_told():
    project = _project()
    chapter = project["chapters"][0]
    chapter["plan"] = {**PLAN, "unspoken": unspoken_lines(project, 0, PLAN, [f"崔守拙：{SIGN}"])}
    [task] = [task for task in build_contract(chapter)["tasks"] if task["kind"] == "不说破"]
    assert SIGN in task["text"] and HIDES[:12] not in render_contract(chapter) and "缘故不写" in render_contract(chapter)
    told = [SIGN in reader_note(project, 0, chapter, PLAN["scenes"], number) for number in (1, 2, 3)]
    assert told == [False, True, False], "once, where he first sees him"
    asks_the_way = [{**PLAN["scenes"][0], "want": "打听崔守拙今天在不在台上"}, *PLAN["scenes"][1:]]
    chapter["plan"]["scenes"] = asks_the_way
    assert [SIGN in reader_note(project, 0, chapter, asks_the_way, number) for number in (1, 2, 3)] == told, "asked for is not met"


def test_he_rehearses_with_it():
    project = _project()
    project["chapters"][0]["plan"] = {**PLAN, "unspoken": unspoken_lines(project, 0, PLAN, [f"崔守拙：{SIGN}"])}
    asked: list[str] = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return {"lines": [], "actions": []}, []

    asyncio.run(rehearse_dialogue(project, 0, {}, completion))
    with_it = [text for text in asked if "这一场你会露出来的一点" in text]
    assert len(asked) >= 2 and len(with_it) == 1 and SIGN in with_it[0] and "崔守拙" in with_it[0]


def test_the_note_names_nothing_of_any_book():
    project = _project()
    project["characters"][1]["secrets"], project["characters"][1]["name"] = "他认得宋九", "甲"
    note = meeting_note(project, 0, "甲") + json.dumps(unspoken_lines(project, 0, {"scenes": [_scene("宋九和甲说话", "")]}, []), ensure_ascii=False)
    assert note.count("甲") >= 2 and not any(word in note for word in ("推", "台上", "潮", "灯", "鼓"))
    assert unspoken.AT_MOST == 2
