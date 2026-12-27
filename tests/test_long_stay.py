"""One visit that the plan spreads over a whole day gets one hour."""
from __future__ import annotations

import asyncio

from app.planning.long_stay import NEXT, long_stay, one_visit, when_and_where
from app.planning.plan_review import ALL_DAY, improve_plan, review_plan


def _scene(when: str, place: str, obstacle: str, choice: str, outcome: str, **more) -> dict:
    return {
        "when": when, "place": place, "want": "许澄想问出当年的数目", "obstacle": obstacle, "choice": choice, "outcome": outcome,
        "by": "听她亲口说", "starts": "许澄", "cost": "", "size": "普通", "tells": "", **more,
    }


def _scenes(*whens: str) -> list[dict]:
    return [
        _scene(whens[0], "账房后窗", "陈娘子踩着泥水从后窗翻进来，先问数目", "许澄不瞒她，说还差三笔", "陈娘子把口袋按在桌上"),
        _scene(whens[1], "账房里间", "陈娘子不信纸上的数", "许澄说出自己替人瞒过一回", "陈娘子答应去问那三家", size="重头戏"),
        _scene(whens[2], "账房后窗外", "更夫快到了，陈娘子不能走正门", "许澄替她支开更夫", "陈娘子钻出后窗，回了河边"),
    ]


def _project() -> dict:
    return {
        "settings": {}, "memory": {}, "planning": {"volumes": []},
        "characters": [{"name": "许澄", "importance": "main"}, {"name": "陈娘子"}, {"name": "更夫老周"}],
        "chapters": [{"id": "c1", "title": "第一章", "content": ""}],
    }


SPREAD = ("三月初五清早", "三月初五午后", "三月初五入夜")


def test_a_visit_from_morning_to_night_is_noticed():
    assert long_stay(_project(), _scenes(*SPREAD)) == ("陈娘子", 1, 3)
    message = next(item["message"] for item in review_plan(_project(), 0, {"scenes": _scenes(*SPREAD), "key_choice": "说出瞒过的事"}, 2500) if item["kind"] == ALL_DAY)
    assert "第 1 场（三月初五清早）" in message and "第 3 场（三月初五入夜）" in message and "1.when" in message
    assert message.endswith("opening_beat 一并改"), "nothing else speaks of an hour"


def test_the_lines_that_speak_of_the_old_hour_are_named():
    """Moved to the afternoon, she still went home 当夜."""
    scenes = _scenes(*SPREAD)
    scenes[1]["obstacle"], scenes[2]["tells"] = "陈娘子等到晌午，不信纸上的数", "读者知道陈娘子当夜回了河边，三笔要在午时以前对完"
    message = next(item["message"] for item in review_plan(_project(), 0, {"scenes": scenes, "key_choice": "说出瞒过的事"}, 2500) if item["kind"] == ALL_DAY)
    assert message.endswith("；2.obstacle 的“晌午”、3.tells 的“当夜”，和新定的时候对不上的也一并改")


def test_scenes_that_follow_at_once_or_soon_are_one_visit_already():
    project = _project()
    for whens in (("三月初五入夜", f"三月初五，{NEXT}", "紧接着"), ("三月初五傍晚", "三月初五天黑后", "三月初五入夜"), ("三月初五", "三月初五", "三月初五")):
        assert long_stay(project, _scenes(*whens)) is None


def test_whoever_left_or_came_again_or_was_there_all_along_is_left_alone():
    project = _project()
    left = _scenes(*SPREAD)
    left[0]["outcome"] = "陈娘子听完就离开了，说晌午以后见"
    again = _scenes(*SPREAD)
    again[1]["obstacle"] = "陈娘子又来敲窗，还是不信纸上的数"
    again[2]["when"] = "三月初五下午"
    elsewhere = _scenes(*SPREAD)
    elsewhere[1]["place"], elsewhere[2]["place"] = "河堤", "码头"
    lives_there = _scenes(*SPREAD)
    lives_there[0]["obstacle"] = "陈娘子守着柜台不让他翻"
    he_comes_himself = _scenes(*SPREAD)
    he_comes_himself[0]["obstacle"] = "许澄推门进来，陈娘子守着柜台"
    for scenes in (left, again, elsewhere, lives_there, he_comes_himself):
        assert long_stay(project, scenes) is None


def test_the_hour_is_changed_and_nothing_else():
    scenes = _scenes(*SPREAD)
    moved = one_visit(scenes, 1, 3, "三月初五入夜")
    assert [scene["when"] for scene in moved] == ["三月初五入夜", f"三月初五入夜，{NEXT}", f"三月初五入夜，{NEXT}"]
    assert [{**scene, "when": ""} for scene in moved] == [{**scene, "when": ""} for scene in scenes]
    assert one_visit(scenes, 1, 3, "天擦黑")[0]["when"] == "三月初五天擦黑", "the day is the one it had"
    assert one_visit(scenes, 1, 3, "三月初六入夜") is None and one_visit(scenes, 1, 3, "她来的那个时候") is None
    assert long_stay(_project(), moved) is None
    assert when_and_where(moved, "永昌三年三月初五清早至入夜，账房") == "永昌三年三月初五入夜，账房后窗、账房里间、账房后窗外"


def test_by_day_nobody_goes_home_that_night():
    """The model was told that 当夜 no longer holds and left it, three times of three."""
    scenes = _scenes(*SPREAD)
    scenes[1]["obstacle"] = "陈娘子问当晚账房里还有谁"
    scenes[2]["tells"], scenes[2]["outcome"] = "读者知道陈娘子当夜回塘", "陈娘子当晚从缺口走，没有人看见"
    moved = one_visit(scenes, 1, 3, "三月初五未时初")
    assert (moved[2]["tells"], moved[2]["outcome"]) == ("读者知道陈娘子当天回塘", "陈娘子当天从缺口走，没有人看见")
    assert moved[1]["obstacle"] == scenes[1]["obstacle"], "the night she asks about is another one"
    assert one_visit(scenes, 1, 3, "三月初五戌时三刻")[2]["tells"] == "读者知道陈娘子当夜回塘"


def test_the_scenes_of_a_day_stay_in_order():
    before = _scene("三月初五午后", "河堤", "水深", "许澄下水去量", "水到膝盖")
    after = _scene("三月初五傍晚", "码头", "船要开了", "许澄喊住船家", "船家等他一刻")
    scenes = [before, *_scenes("三月初五午后", "三月初五傍晚", "三月初五半夜"), after]
    assert one_visit(scenes, 2, 4, "三月初五清早") is None, "it would begin before the scene in front of it"
    assert one_visit(scenes, 2, 4, "三月初五半夜") is None, "it would end after the one behind it"
    assert one_visit(scenes, 2, 4, "三月初五傍晚")


def _improved(changes: list[dict]) -> tuple[dict, list[str]]:
    seen: list[str] = []

    async def completion(_settings, messages, **_more):
        seen.append(messages[-1]["content"])
        return {"changes": changes}, []

    plan = {
        "scenes": _scenes(*SPREAD), "key_choice": "许澄说出替人瞒过一回", "opening_beat": "清早，许澄在账房里数铜钱。",
        "time_location": "永昌三年三月初五清早至入夜，账房",
    }
    return asyncio.run(improve_plan(_project(), 0, plan, 2500, completion)), seen


def test_the_review_may_change_the_hour_of_this_one_scene():
    plan, seen = _improved([
        {"problem": 1, "code": "1.when", "rewrite": "三月初五入夜"},
        {"problem": 1, "code": "opening_beat", "rewrite": "入夜，许澄在账房里数铜钱。"},
        {"problem": 1, "code": "2.when", "rewrite": "三月初六"},
    ])
    assert "[1.when] 时候：三月初五清早" in seen[0] and "[2.when]" not in seen[0]
    assert [scene["when"] for scene in plan["scenes"]] == ["三月初五入夜", f"三月初五入夜，{NEXT}", f"三月初五入夜，{NEXT}"]
    assert plan["time_location"].startswith("永昌三年三月初五入夜，") and plan["opening_beat"].startswith("入夜")
    assert plan["scene_beats"][1].startswith("三月初五入夜")
    assert plan["review"]["revised"] and ALL_DAY not in [item["kind"] for item in plan["review"]["findings"]]


def test_another_day_is_not_taken():
    plan, _seen = _improved([{"problem": 1, "code": "1.when", "rewrite": "三月初七入夜"}])
    assert [scene["when"] for scene in plan["scenes"]] == list(SPREAD) and not plan["review"]["revised"]
