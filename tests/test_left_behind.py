"""What a chapter closes on between two people is taken up by the next one, or it says why nobody speaks of it."""
from __future__ import annotations

import json

import pytest

from app.planning.plan_review import UNTOLD, review_plan
from app.planning.reader_tasks import reader_tasks, unplaced
from app.story.chapter_contract import render_contract
from app.story.matters import LEFT_BEHIND, left_behind

LEAD = {"孟川", "宋九"}
SHOUT = "宋九从石槛水沟进的塘，我记下了！"
BEFORE = "他蹲在石墩边等到潮满，又把灯绳理了一遍。" * 30 + f"塘丁往正闸跑，回头喊：“{SHOUT}”"
ROUTE = {"goal": "韩敬斋带人翻遍铺盖要收半块旧牌，孟川左手攥牌不放", "conflict": "裴让之还没有到", "turning_point": "登记簿上早有这块牌", "ending_hook": "两个塘丁坐上门槛"}


def _matter(what: str, said: str, **more) -> dict:
    return {
        "code": "K9", "what": what, "who": "孟川", "to": "韩敬斋", "due": "", "progress": "", "status": "open", "date": "定波七年八月初五",
        "chapter_number": 2, "set_chapter": 1, "evidence": said, **more,
    }


def _project(*matters: dict, before: str = BEFORE) -> dict:
    return {
        "characters": [{"name": "孟川", "aliases": ["宋九"], "importance": "main"}, {"name": "韩敬斋"}, {"name": "钟四娘"}],
        "chapters": [
            {"id": "c1", "content": "他数完台阶。", "story_date": "定波七年八月初四"},
            {"id": "c2", "content": before, "story_date": "定波七年八月初五"},
            {"id": "c3", "content": "", "story_date": "定波七年八月初七", "route": ROUTE},
        ],
        "memory": {"matters": list(matters)},
    }


BANNED = _matter("无牌不许进塘闸", SHOUT)


def _line(project: dict, route: dict = ROUTE) -> str:
    return left_behind(project, 2, LEAD, json.dumps(route, ensure_ascii=False))


def test_what_was_shouted_last_and_the_route_has_forgotten_is_asked_for():
    line = _line(_project(BANNED))
    assert line.startswith(f"{LEFT_BEHIND}，无牌不许进塘闸：第2章写到“{SHOUT}”") and "韩敬斋知道了没有、怎么处置" in line
    assert "要是有人故意放着不提，也让读者看出来为什么" in line


@pytest.mark.parametrize("matter", [
    {**BANNED, "status": "done"}, {**BANNED, "chapter_number": 1}, {**BANNED, "to": ""}, {**BANNED, "what": "每天照官历抄清页"},
    {**BANNED, "evidence": "他蹲在石墩边等到潮满"}, {**BANNED, "evidence": "这一句哪一章都没有写过"},
])
def test_what_is_settled_older_routine_or_from_the_middle_of_it_is_not(matter):
    assert _line(_project(matter)) == ""


def test_a_route_that_speaks_of_it_needs_no_reminder():
    assert _line(_project(BANNED), {**ROUTE, "conflict": "韩敬斋先问他从石槛水沟进塘的事"}) == ""


def test_what_began_in_the_last_part_of_it_counts_too_and_the_very_last_comes_first():
    """Told before everybody to stop measuring from that day, he measured on, and nobody in the next chapter minded."""
    order = "祭典前把私记交上来。从今日起停测。"
    before = "他蹲在石墩边等到潮满，又把灯绳理了一遍。" * 30 + f"韩敬斋当众说：“{order}”" + "他没有停，照旧写完这一行。" * 12
    stops = _matter("祭典前交私记并停测", order, code="K33", set_chapter=2)
    assert "从今日起停测" in _line(_project(stops, before=before))
    assert _line(_project({**stops, "set_chapter": 1}, before=before)) == "", "an old matter counts only where the chapter breaks off"
    assert SHOUT in _line(_project(stops, BANNED, before=f"{before}塘丁回头喊：“{SHOUT}”"))


def test_whose_errand_it_is_is_asked_how_far_he_got():
    errand = _matter("去衙门请开档柜", "书童抱着箱子往衙那边走", who="裴让之", to="裴让之")
    assert "裴让之办到哪一步了" in _line(_project(errand, before="他数完台阶。" * 60 + "书童抱着箱子往衙那边走。"))


def test_a_plan_without_a_word_of_it_is_asked_again_and_the_writer_is_told():
    project = _project(BANNED)
    scenes = [
        {"when": "巳时", "place": "值房", "want": "保住牌", "obstacle": "韩敬斋叫人翻铺盖", "choice": "孟川攥牌不放", "outcome": "铺盖翻散，牌没收走",
         "by": "", "starts": "韩敬斋", "cost": "手指掰疼", "size": "重头戏", "tells": "牌还在"},
        {"when": "午后", "place": "后檐", "want": "接着测潮", "obstacle": "塘丁坐在门槛上", "choice": "孟川照测", "outcome": "塘丁跟出来记了一笔",
         "by": "", "starts": "塘丁", "cost": "出屋有人跟", "size": "普通", "tells": "他被人看住了"},
    ]
    plan = {**ROUTE, "key_choice": "攥牌不放，担着被人看住", "scenes": scenes, "owed": [_line(project)]}
    assert unplaced(project, 2, plan) == [_line(project)]
    assert [item["message"] for item in review_plan(project, 2, plan, 2000) if item["kind"] == UNTOLD] == [f"没有哪一场让读者弄明白这件事：{_line(project)}"]
    assert SHOUT in render_contract({**project["chapters"][2], "plan": plan})
    scenes[0]["obstacle"] = "韩敬斋说塘丁报他无牌从水沟进塘，这一笔先记着，叫人翻铺盖"
    assert unplaced(project, 2, plan) == []
    task = next(task for task in reader_tasks(project, 2, {**project["chapters"][2], "plan": plan}) if task.text == _line(project))
    assert task.told("“初五你从水沟进的塘，石槛底下。”韩敬斋说，“闸上记着。”") and not task.told("两名塘丁堵在门口，韩敬斋叫人翻铺盖。")
