"""The scene in which the book gives an answer is the main one, and whoever is named in it is there to deny it."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.planning.answer_scene import answer_scene, told_beside, with_answer_first
from app.planning.plan_facts import check_plan_facts, names_in_full
from app.planning.plan_review import BESIDE, improve_plan, review_plan
from app.planning.price import main_scene
from app.planning.scenes import normalize_scenes
from app.planning.standoff import contested
from app.story.cast import in_full
from app.story.chapter_contract import plan_itself
from app.story.core_facts import render_core_facts
from tests.test_testimony import SCENE, _project

ASKED = "三年前是谁解开了缆绳？"
TRUTH = "沈行首趁夜解开缆绳，让那条装着假货的船漂走，好把亏空算在船工头上"
LAID_OPEN = {**SCENE, "obstacle": "围着的船工嚷着要散", "choice": "顾文清把账本摊开", "outcome": "围过来几个人", "size": "普通", "cost": ""}
SPEAKS = {
    **SCENE, "obstacle": "老魏怕连累孙女，不敢开口", "choice": "老魏说那夜看见沈行首解开缆绳，让装着假货的船漂走",
    "outcome": "巡检记下，亏空原来算在船工头上", "size": "普通", "cost": "", "starts": "顾文清",
}
DENIES = {**SCENE, "obstacle": "沈行首带人赶到，以他眼睛不好为由不认", "choice": "顾文清接下明早去船坞的差事", "outcome": "巡检只记待查，沈行首收走账本"}


def _book(*scenes: dict) -> dict:
    project = _project()
    project["planning"] = {**(project.get("planning") or {}), "master": {"mystery_answers": [
        {"question": ASKED, "truth": TRUTH, "reveal_chapter": 5}, {"question": "老魏会不会开口？", "truth": "他当众说出沈行首解开缆绳", "reveal_chapter": 5},
    ]}}
    project["chapters"][4]["plan"] = {**project["chapters"][4]["plan"], "scenes": normalize_scenes(list(scenes))}
    return project


def _plan_of(project: dict) -> dict:
    return deepcopy(project["chapters"][4]["plan"])


def test_the_scene_that_tells_it_is_found_and_the_other_one_is_not():
    project = _book(LAID_OPEN, SPEAKS, DENIES)
    scenes = _plan_of(project)["scenes"]
    number, answer = answer_scene(project, 4, scenes)
    assert number == 2 and answer["question"] == ASKED, "what somebody will decide is no mystery"
    assert answer_scene(project, 3, scenes) == (0, {}), "it is not due yet"
    assert answer_scene(project, 4, scenes[::2]) == (0, {}), "nobody tells it there"
    repeated = normalize_scenes([LAID_OPEN, {**SPEAKS, "size": "重头戏"}, {**DENIES, "size": "普通", "tells": TRUTH}])
    assert answer_scene(project, 4, repeated)[0] == 2, "what the reader is to understand says it once more"


def test_the_room_is_asked_for_where_it_is_told_and_the_man_it_names_with_it():
    project = _book(LAID_OPEN, SPEAKS, DENIES)
    message = told_beside(project, 4, _plan_of(project)["scenes"])
    assert "第 2 场把它说破，轻重却是“普通”，“重头戏”给了第 3 场" in message and "2.size 写“重头戏”，3.size 写“普通”" in message
    assert "沈行首到第 3 场才来不认：让他在第 2 场就在跟前" in message
    there = [LAID_OPEN, {**SPEAKS, "obstacle": "沈行首冷笑；老魏怕连累孙女"}, DENIES]
    assert "才来不认" not in told_beside(_book(*there), 4, normalize_scenes(there)), "he is there already"
    right = [LAID_OPEN, {**SPEAKS, "size": "重头戏"}, {**DENIES, "size": "普通"}]
    assert told_beside(project, 4, normalize_scenes(right)) == ""
    plain = [{**scene, "size": ""} for scene in (LAID_OPEN, SPEAKS, DENIES)]
    assert told_beside(project, 4, normalize_scenes(plain)) == "", "a plan from before there were sizes"


def test_the_planner_is_asked_and_what_it_leaves_the_program_puts_right():
    project = _book(LAID_OPEN, SPEAKS, DENIES)
    plan, asked = _plan_of(project), []
    [finding] = [item for item in review_plan(project, 4, plan, 3000) if item["kind"] == BESIDE]

    async def editor(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        place = next(line for line in asked[-1].splitlines() if BESIDE in line).partition(".")[0]
        return {"changes": [
            {"problem": int(place), "code": code, "rewrite": text} for code, text in (
                ("2.size", "重头戏"), ("3.size", "普通"), ("2.obstacle", "沈行首就站在阶下，以老魏眼睛不好为由不认"),
            )
        ]}, []

    better = asyncio.run(improve_plan(project, 4, plan, 3000, editor))
    assert finding["message"] in asked[0] and [scene["size"] for scene in better["scenes"]] == ["普通", "重头戏", "普通"]
    assert better["scenes"][1]["obstacle"].startswith("沈行首就站在阶下")

    first = with_answer_first(project, 4, plan)
    assert [scene["size"] for scene in first["scenes"]] == ["普通", "重头戏", "普通"] and first["answer_scene"] == 2
    assert main_scene(first["scenes"], first) == 2 and contested(first)[0] == 2 and "answer_scene" not in plan_itself(first)
    told = {**first, "confided": [{"scene": 1, "lead": True, "own": True}]}
    assert main_scene(told["scenes"], told) == 2, "before what the lead has to say of himself"
    assert with_answer_first(project, 3, plan) is plan


# -- names as they stand on the cards -----------------------------------------

@pytest.mark.parametrize(("written", "full"), [
    ("沈以老魏眼瞎为由不认，魏低头不答", "沈行首以老魏眼瞎为由不认，魏低头不答"), ("沈行首不认，沈的人散开", "沈行首不认，沈行首的人散开"),
    ("沈家的船，沈氏祠堂，老沈，沈大人", "沈家的船，沈氏祠堂，老沈，沈大人"), ("“沈”字灯笼", "“沈”字灯笼"), ("顾把账本摊开", "顾把账本摊开"),
])
def test_a_surname_by_itself_becomes_the_name_where_nobody_else_can_be_meant(written, full):
    assert in_full(_project(), written) == full


def test_two_of_one_surname_are_left_as_they_are_written():
    project = _project()
    project["characters"].append({"name": "沈小满", "role": "学徒"})
    assert in_full(project, "沈以老魏眼瞎为由不认") == "沈以老魏眼瞎为由不认"


def test_the_plan_says_who_it_is_and_the_route_keeps_its_words():
    project = _book(LAID_OPEN, {**SPEAKS, "obstacle": "沈冷笑不认"}, DENIES)
    plan = {**_plan_of(project), "goal": "沈当众认账", "opening_beat": "沈站在阶下"}
    full = names_in_full(project, plan)
    assert full["scenes"][1]["obstacle"] == "沈行首冷笑不认" and "沈行首冷笑不认" in full["scene_beats"][1] and full["opening_beat"] == "沈行首站在阶下"
    assert full["goal"] == "沈当众认账", "the author's route is not ours to touch"
    assert names_in_full(project, full) is full


# -- the chapter in which it comes out ----------------------------------------

def test_over_the_chapter_that_tells_it_nothing_says_that_it_may_not_be_told():
    """第 26 章揭开之前不能说破 stood over the check of chapter 26, and it took the name out of the mouth of the witness."""
    project = _book(LAID_OPEN, SPEAKS, DENIES)
    project["planning"]["master"]["core_facts"] = [{"question": ASKED, "line": f"{TRUTH}", "secret": True, "source": "answer1"}]
    before, now = render_core_facts(project, 4), render_core_facts(project, 5)
    assert "第 5 章揭开之前读者和人物都不知道" in before and "就在这一章揭开" not in before
    assert "就在这一章揭开：该说破的说破" in now and "不能说破" not in now and "揭开" not in render_core_facts(project, 6)
    asked = []

    async def checker(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        return {"conflicts": []}, []

    asyncio.run(check_plan_facts(project, 4, _plan_of(project), checker, []))
    assert "就在这一章揭开" in asked[0] and "揭开之前" not in asked[0]
