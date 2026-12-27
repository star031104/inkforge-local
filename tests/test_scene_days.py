"""昨夜 is counted from the day of the scene that says it, not from the day the chapter is dated by."""
import asyncio

import pytest
from test_days_and_matters import _chapter, _project

from app.planning.plan_facts import check_plan_facts, plan_rows, yesterday_rows
from app.story.bare_days import days_named
from app.story.day_count import YESTERDAY, day_names
from app.story.matters import CAME_OF_IT, render_reckoning, yesterday_line
from app.story.scene_days import names_in_scenes, scene_days

TWELFTH, FOURTEENTH = "定波七年八月十二", "定波七年八月十四"


def _book(plan):
    return _project(
        [_chapter(1, TWELFTH, "天黑以后，塘丁隔着门问屋里谁在说话。" * 20), _chapter(2, FOURTEENTH, "", route={"goal": "取签"}, plan=plan)],
        settings={"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
    )


def _plan(*whens, **fields):
    return {"goal": "取签", "scenes": [{"when": when, "place": "门槛", "choice": "他答念潮簿", "outcome": "塘丁记下"} for when in whens], **fields}


@pytest.mark.parametrize(("line", "days"), [
    ("八月十三傍晚", ["八月十三"]), ("八月初二入夜至初三午时", ["八月初二", "八月初三"]), ("定波七年七月廿九夜到八月初一清早", ["定波七年七月廿九", "八月初一"]),
    ("七月廿九夜到初一清早", ["七月廿九", "八月初一"]), ("八月十四辰时初刻", ["八月十四"]), ("八月十三夜到十四清早", ["八月十三", "八月十四"]),
    ("当夜", []), ("初三清早", []), ("", []),
])
def test_the_days_a_scene_names(line, days):
    assert days_named(line) == days


def test_a_scene_without_a_date_goes_on_from_the_one_before():
    assert scene_days(_plan("八月十三傍晚", "当夜", "次日辰时", "午后"), FOURTEENTH) == [["八月十三"], ["八月十三"], ["八月十四"], ["八月十四"]]
    assert scene_days(_plan("清早", "巳时"), FOURTEENTH) == [[FOURTEENTH], [FOURTEENTH]]
    assert scene_days(None, FOURTEENTH) == scene_days({"scenes": [None]}, FOURTEENTH)[1:] == []


def test_each_scene_counts_its_yesterdays_from_its_own_day():
    """十四 is the day of the chapter; the guard who asks on the evening of the thirteenth means the night the last chapter ended on."""
    said = yesterday_line(_book(_plan("八月十三傍晚", "八月十四辰时", "八月十四巳时")), 1)
    assert said.splitlines() == [
        "这一章不在同一天里，“昨天”“昨夜”照那一场的日子算：",
        f"- 第1场在八月十三：“昨天”“昨夜”说的就是上一章（第1章，{TWELFTH}）那一天，不叫“前天”“前夜”。",
        f"- 第2、3场在八月十四：“昨天”“昨夜”说的是八月十三；上一章（第1章，{TWELFTH}）是前天，那天夜里叫“前夜”。",
    ]
    assert said in render_reckoning(_book(_plan("八月十三傍晚", "八月十四辰时", "八月十四巳时")), 1, "")


def test_a_chapter_on_one_day_is_told_as_before():
    one = day_names(FOURTEENTH, TWELFTH, "第1章")
    assert yesterday_line(_book(_plan("八月十四辰时", "八月十四巳时")), 1) == yesterday_line(_book(_plan("辰时")), 1) == one
    # Nothing planned yet: whoever plans may put a scene on the day between.
    assert yesterday_line(_book({}), 1) == f"{one}要是有一场排在八月十三，那一场里的“昨天”“昨夜”说的才是上一章那天。"
    assert yesterday_line(_book({}), 0) == ""


def test_a_scene_on_the_very_day_of_the_last_chapter():
    rows = names_in_scenes(_plan("八月初二入夜至初三午时", "八月初四辰时"), "定波七年八月初四", "定波七年八月初二", "第18章")
    assert [(day, numbers) for day, numbers, _said in rows] == [("八月初二", [1]), ("八月初三", [1]), ("八月初四", [2])]
    assert rows[0][2] == "和上一章（第18章，定波七年八月初二）是同一天，那一章的事不叫“昨天”“昨夜”。" and "不叫“前天”" in rows[1][2]
    # The chapter only says 八月初; its scene knows the day.
    assert "说的是八月初三" in names_in_scenes(_plan("八月初四辰时"), "八月初", "八月初二", "第18章")[0][2]
    assert names_in_scenes(_plan("辰时"), "八月初", "八月初二", "第18章") == []


def test_the_checker_is_shown_each_line_under_its_own_day():
    plan = _plan(
        "八月十三傍晚", "八月十四辰时", opening_beat="塘丁问昨夜屋里谁说话", must_keep=["前夜屋里有过人声", "签还在柜里"], stake="取不到签",
    )
    plan["scenes"][1]["want"] = "昨日缺了一回潮，他要补上"
    plan["scenes"][0]["place"] = "目前天色不亮的门槛"
    rows = yesterday_rows(_book(plan), 1, plan, plan_rows(plan)).splitlines()
    assert [row.partition("，")[0] for row in rows] == ["[opening_beat]：在八月十三", "[scene2.want]：在八月十四", f"[keep1]：照{FOURTEENTH}说"]
    assert "说的就是上一章" in rows[0] and "说的是八月十三" in rows[1] and "说的是八月十三" in rows[2]
    assert yesterday_rows(_book(plan), 1, plan, [("goal", "目标", "取签")]) == yesterday_rows(_book(plan), 0, plan, plan_rows(plan)) == ""


def test_the_right_question_is_left_alone():
    plan, seen = _plan("八月十三傍晚", "八月十四辰时", opening_beat="塘丁问昨夜屋里谁说话"), []

    async def reader(_settings, messages, **_options):
        seen.append(messages[-1]["content"])
        return {"conflicts": []}, []

    checked = asyncio.run(check_plan_facts(_book(plan), 1, plan, reader))
    assert "叫对了的不动）】\n[opening_beat]：在八月十三，“昨天”“昨夜”说的就是上一章" in seen[0] and checked["opening_beat"] == plan["opening_beat"]


@pytest.mark.parametrize(("text", "says"), [
    ("昨夜谁在", True), ("前夜屋里谁说话", True), ("前天来过", True), ("前日塘丁点数", True), ("目前天色还暗", False), ("他站在跟前日头底下", False),
    ("眼前夜色", False), ("前后两回", False),
])
def test_what_counts_as_yesterday(text, says):
    assert bool(YESTERDAY.search(text)) is says


def test_a_day_missed_has_to_cost_what_was_agreed():
    assert "写没办成，约好的后果就跟着来" in CAME_OF_IT
