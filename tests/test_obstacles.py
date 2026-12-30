"""What makes a chapter hard, by kind: somebody in the way, chapter after chapter, is one chapter many times over."""
from __future__ import annotations

import asyncio

import pytest

from app.planning import prompts
from app.planning.doubts import program_doubts, route_rows
from app.planning.plan_review import HELD, REVIEW_SYSTEM, improve_plan, review_plan
from app.planning.scenes import normalize_scenes, room_note, scene_capacity
from app.story.chapter_moves import render_recent_moves
from app.story.obstacles import GUARDED, OTHERWISE, PRESSED, another_trouble, kinds_of, runs_of_it

GUARD, WIND = "两个保安拦在门口，不让他进去", "风转了向，浓烟灌进车间，机器停了"


@pytest.mark.parametrize("line, kinds", [
    (GUARD, [GUARDED]), ("看守锁了柜子，一步一跟", [GUARDED]), ("债主带人上门，限他三天还清", [PRESSED]), ("总编要他当场交稿", [PRESSED]),
    ("家丁堵着门，逼他把信交出来", [GUARDED, PRESSED]), ("仇家追杀，他带着伤", [PRESSED]),
    (WIND, []), ("大雪封门，三天没有人进得来", []), ("山石堵住了路", []), ("孩子发烧，钱只够抓一副药", []), ("工期只剩三天，人手不够", []),
    ("她误会他偷了钱，几天不同他说话", []), ("老周不同意，觉得太冒险", []), ("他自己拿不定主意", []), ("两处都等着他去，他只顾得上一头", []), ("", []),
])
def test_somebody_in_the_way_is_told_from_everything_else(line, kinds):
    assert kinds_of(line) == kinds


def test_the_next_route_hears_of_it_once_most_of_the_last_ones_were_hard_for_that():
    before = [(4, WIND), (5, GUARD), (6, "债主逼他还钱"), (7, GUARD)]
    note = another_trouble(before)
    assert note.startswith("第5、6、7章都难在有人守着、拦着、逼着他，这一章换一种难处") and OTHERWISE in note
    assert another_trouble([*before[:2], (6, WIND), (7, GUARD)]) == "" == another_trouble([])
    assert another_trouble([*before, (8, "")]) == note, "what nobody has written down tells nothing"
    assert "除了路线写明的那一处" in another_trouble(before, settled=True), "the trouble of the chapter itself is fixed when its scenes are laid out"
    assert runs_of_it([(1, GUARD), (2, GUARD), (3, WIND), (4, GUARD), (5, GUARD), (6, GUARD)]) == [[4, 5, 6]]


def test_whoever_reads_the_volume_through_is_shown_the_run():
    def routes(*conflicts: str) -> list[dict]:
        return [{"number": number, "title": f"章{number}", "conflict": line} for number, line in enumerate(conflicts, start=1)]

    doubts = program_doubts(route_rows(routes(GUARD, GUARD, "债主逼他还钱", WIND)), {}, [], set())
    [found] = [line for line in doubts if "章章一样" in line]
    assert found.startswith("第 1、2、3 章的“阻力”都是有人守着") and "隔一章换掉一章" in found
    assert not [line for line in program_doubts(route_rows(routes(GUARD, GUARD, WIND, GUARD)), {}, [], set()) if "章章一样" in line]


def _scene(obstacle: str, size: str = "普通", **extra) -> dict:
    return {
        "when": "巳时", "place": f"车间{len(obstacle)}号门", "want": "把图纸送进去", "obstacle": obstacle, "choice": f"绕到后窗，{obstacle[:6]}", "outcome": f"图纸送到了，{obstacle[:8]}",
        "by": "", "starts": "林工", "cost": "扯破了袖子" if size == "重头戏" else "", "size": size, "tells": "", **extra,
    }


def _project(*conflicts: str) -> dict:
    return {"characters": [{"name": "林工", "importance": "main"}], "planning": {"volumes": []}, "memory": {}, "settings": {}, "chapters": [
        *({"id": f"c{number}", "summary": f"第{number}件事办成了。", "content": "正文。", "route": {"conflict": line}} for number, line in enumerate(conflicts, start=1)),
        {"id": "now", "content": "", "plan": {}},
    ]}


def _plan(*scenes: dict, conflict: str = "") -> dict:
    return {"goal": "图纸送到", "key_choice": "把自己的证件押下", "conflict": conflict, "scenes": normalize_scenes(list(scenes))}


def _held(plan: dict) -> list[str]:
    return [item["message"] for item in review_plan(_project(), 0, plan, 3000) if item["kind"] == HELD]


def test_one_scene_of_a_chapter_may_have_somebody_in_the_way():
    big = _scene("厂长当众逼他交出图纸", "重头戏")
    assert _held(_plan(_scene(WIND), big, conflict="厂长逼他交出图纸")) == []
    [message] = _held(_plan(_scene(GUARD), big, conflict="厂长逼他交出图纸"))
    assert message.startswith(f"留第 2 场，第 1 场（“{GUARD}”）又是有人拦着") and "写“无”" in message
    # The route has a fire in the workshop, and the plan has put a guard at the door besides.
    [message] = _held(_plan(_scene(GUARD), _scene(WIND, "重头戏"), conflict="车间起火，他只来得及救一样东西"))
    assert message.startswith("路线写的难处是“车间起火，他只来得及救一样东西”，没有写有人拦；第 1 场")
    # Two of them and neither the main one: the one the route speaks of stays.
    [message] = _held(_plan(_scene(GUARD), _scene("厂长追问图纸是谁给的"), _scene(WIND, "重头戏"), conflict="厂长追问图纸从哪里来，逼他说出名字"))
    assert message.startswith("留第 2 场，第 1 场")
    assert _held(_plan(_scene(GUARD, ""), _scene(GUARD, ""))) == [], "the author's own plan, without sizes"
    assert f"说“{HELD}”的" in REVIEW_SYSTEM


def test_the_editor_may_take_the_guard_away_and_leave_nothing_in_his_place():
    plan = _plan(_scene(GUARD), _scene("厂长当众逼他交出图纸", "重头戏"), conflict="厂长逼他交出图纸")

    async def editor(_settings, messages, **_options):
        number = next(line for line in messages[1]["content"].splitlines() if HELD in line).partition(".")[0]
        return {"changes": [{"problem": int(number), "code": "1.obstacle", "rewrite": "无"}, {"problem": int(number), "code": "1.choice", "rewrite": "先把湿了的图纸摊在炉边烤干"}]}, []

    better = asyncio.run(improve_plan(_project(), 0, plan, 3000, editor))
    assert better["scenes"][0]["obstacle"] == "" and better["scenes"][0]["choice"] == "先把湿了的图纸摊在炉边烤干"
    assert better["review"]["revised"] and "受阻于" not in better["scene_beats"][0]


def test_whoever_lays_out_the_scenes_is_told_as_well():
    note = render_recent_moves(_project(GUARD, "债主逼他还钱", GUARD), 3)
    assert "第1、2、3章都难在有人守着、拦着、逼着他。这一章除了路线写明的那一处" in note
    assert render_recent_moves(_project(GUARD, WIND, GUARD), 3) == "" == render_recent_moves(_project(), 0)
    # A chapter without a route is known by what the settlement found in its way.
    project = _project(GUARD, GUARD, "")
    project["chapters"][2]["settlement"] = {"moves": {"obstacle": GUARD}}
    assert "第1、2、3章都难在" in render_recent_moves(project, 3)


def test_the_planner_hears_how_much_room_there_is():
    """Nobody told it how long the chapter would be: three scenes of eight hundred characters each, and a plan a third as long."""
    assert scene_capacity(3000) == 3 and scene_capacity(1200) == 2 and scene_capacity(9000) == 6
    assert room_note(3000).startswith("约 3000 字：写 2 场，最多 3 场，多出来的只能是过场") and room_note(2000).startswith("约 2000 字：写 2 场。")
    assert "场数照【篇幅】写" in prompts.CHAPTER_PLAN_PROMPT


def test_no_prompt_asks_for_somebody_in_every_scene_any_more():
    route, plan = prompts.DIRECTOR_CHAPTER_ROUTE_PROMPT, prompts.CHAPTER_PLAN_PROMPT
    assert "具体人物采取什么行动阻止" not in route and "节拍里没有人拦，就不另外安排一个人来拦他" in route
    assert "一章里至多一场是有人拦他、逼他" in plan and "一半的场次有 cost" not in plan
