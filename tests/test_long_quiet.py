"""What was asked about somebody long ago comes up when he speaks up at last, and near the end of the book."""
from __future__ import annotations

from copy import deepcopy

import pytest

from app.planning.reader_tasks import reader_tasks, unplaced
from app.planning.scenes import normalize_scenes
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_contract import build_contract
from app.story.long_quiet import ASKED_AT_MOST, LONG_ASKED, QUIET, turn_to_answer

QUESTION = "贺平为何每晚把后门留一道缝？"
THREAD = {"id": "t1", "title": QUESTION, "status": "progressing", "created_chapter_number": 2, "last_advanced_chapter": 3, "target_window": "near"}
SPEAKS = {"goal": "山门前，贺平当着众人说出那一夜开门的是他", "conflict": "沈渡不肯信", "must_keep": ["不写贺平下山"]}


def _project(*threads: dict, chapters: int = 30, target: int = 40) -> dict:
    return ensure_project_defaults({
        "title": "山门", "narrative": {"target_chapters": target},
        "characters": [{"name": "沈渡", "importance": "main"}, {"name": "贺平", "aliases": ["大师兄"]}, {"name": "顾霜"}],
        "chapters": [{"id": f"c{number}", "title": str(number), "content": "正文。", "plan": {}} for number in range(1, chapters + 1)],
        "memory": {"plot_threads": list(threads) or [deepcopy(THREAD)]},
    })


def test_the_day_he_speaks_up_is_the_day_for_it():
    line = turn_to_answer(_project(), 13, SPEAKS)
    assert line.startswith(f"{LONG_ASKED}，“{QUESTION}”：第2章问起，隔了11章没有再提。贺平这一章在场")
    assert "一两句就够" in line and "不添新的旧事" in line
    assert turn_to_answer(_project(), 13, {"goal": "大师兄承认门是他开的"}).startswith(LONG_ASKED), "by any of his names"


@pytest.mark.parametrize("change, index, route", [
    ({}, 3 + QUIET - 2, SPEAKS),
    ({"status": "closed", "payoff": "留给迷路的人"}, 13, SPEAKS),
    ({"title": "贺平每晚留门"}, 13, SPEAKS),
    ({"title": "沈渡为何不肯下山？"}, 13, {"goal": "沈渡说出他不肯下山的缘故"}),
    ({}, 13, {"goal": "贺平守着后门，一夜没有合眼"}),
    ({}, 13, {"goal": "顾霜说出那一夜开门的是她"}),
    ({}, 13, {}),
])
def test_until_then_it_rests(change, index, route):
    assert turn_to_answer(_project(THREAD | change), index, route) == ""


def test_a_question_with_a_chapter_of_its_own_waits_for_that():
    project = _project()
    project["planning"]["master"] = {"mystery_answers": [{"question": QUESTION, "answer": "留给迷路的人", "reveal_chapter": 20}]}
    assert turn_to_answer(project, 13, SPEAKS) == ""


def test_at_the_end_of_the_book_it_is_enough_that_he_is_there():
    there = {"goal": "贺平守着后门，一夜没有合眼"}
    assert turn_to_answer(_project(target=16), 13, there) and not turn_to_answer(_project(target=16), 12, there)


def test_it_is_asked_for_twice_at_most():
    project = _project()
    line = turn_to_answer(project, 13, SPEAKS)
    for number in range(ASKED_AT_MOST):
        assert turn_to_answer(project, 13, SPEAKS)
        project["chapters"][number + 9]["plan"] = {"owed": [line]}
    assert turn_to_answer(project, 13, SPEAKS) == ""


def test_two_questions_about_one_man_are_answered_in_one_breath():
    other = THREAD | {"id": "t2", "title": "贺平为什么从来不进藏经楼？", "created_chapter_number": 5, "last_advanced_chapter": 5}
    third = THREAD | {"id": "t3", "title": "顾霜为何夜里磨刀？", "last_advanced_chapter": 4}
    line = turn_to_answer(_project(THREAD, other, third), 15, {**SPEAKS, "turning_point": "顾霜说出她磨刀的缘故"})
    assert line.startswith(f"{LONG_ASKED}，“{QUESTION}”“贺平为什么从来不进藏经楼？”：第2、5章问起") and "顾霜" not in line, "one man at a time"


def test_a_scene_has_it_and_the_contract_asks_for_it():
    project = _project()
    line = turn_to_answer(project, 13, SPEAKS)
    scene = {"when": "夜里", "place": "山门", "want": "拦住沈渡", "obstacle": "沈渡要下山", "outcome": "沈渡不走了", "starts": "贺平"}
    without = {"owed": [line], "scenes": normalize_scenes([scene | {"choice": "贺平横过一条腿"}, scene | {"choice": "贺平说出门是他开的"}])}
    assert unplaced(project, 13, without) == [line]
    having = {"owed": [line], "scenes": normalize_scenes([scene | {"choice": "贺平横过一条腿"}, scene | {"choice": "贺平说每晚把后门留一道缝，是等一个人回来"}])}
    assert unplaced(project, 13, having) == []
    [task] = [task for task in reader_tasks(project, 13, {"plan": having}) if task.text == line]
    assert task.told("“后门每晚留一道缝，是等他回来。”贺平说。") and not task.told("贺平把门关上了。")
    owed = [item["text"] for item in build_contract({"plan": {"owed": ["上一章留下的事", line, "收租：昨天到期"]}})["tasks"]]
    assert owed == ["上一章留下的事", line, "收租：昨天到期"]
