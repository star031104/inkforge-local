"""What can be reckoned is not left to the model: how long twenty minutes are to somebody without a clock, and how far two tables lie apart on a day."""
from __future__ import annotations

import pytest

from app.planning.amounts import figures
from app.storage.schema.project import ensure_project_defaults
from app.story.fact_slips import check_fact_slips, slip_lines
from app.story.gap_slips import gap_slips, gaps_named
from app.story.time_words import conversions, in_old_words

TABLE = (
    "一个时辰：八刻；线香计时：一支线香燃半个时辰，合四刻；涨潮：八月十八在午时初刻，每天往后推三刻，一昼夜两回；"
    "官颁潮历比实际晚：六月三十是三刻，一天天变到八月十八的十一刻。"
)
TODAY = "定波七年八月十二"


@pytest.mark.parametrize("said, called", [
    ("二十分钟", ["一刻多", "一支线香烧掉三分之一的工夫"]), ("半个小时", ["两刻", "一支线香烧掉一半的工夫"]), ("十分钟", ["不到一刻"]),
    ("二十八分钟", ["快两刻", "一支线香烧掉一半的工夫"]), ("一个半小时", ["六刻"]), ("三个钟头", ["一个半时辰"]), ("两小时", ["一个时辰"]),
    ("几分钟", []), ("一刻钟", []),
])
def test_a_modern_length_in_the_words_of_the_book(said, called):
    assert in_old_words(said, TABLE) == called


def test_only_what_is_said_is_converted():
    assert conversions("六年前晚报二十分钟，等了几分钟", TABLE) == "二十分钟＝一刻多（一支线香烧掉三分之一的工夫）"
    assert conversions("晚了二十分钟", "") == "二十分钟＝一刻多" and conversions("晚了一刻多", TABLE) == ""


def test_the_day_is_no_part_of_the_number_behind_it():
    assert figures("拿七月初十和八月十一两回实测都差十刻") == ["十刻"], "八月十一, twice; a scene was lost for its 十一两"
    assert figures("八月十三五册抄本") == ["五册"] and figures("赔他十一两银子") == ["十一两"]
    assert figures("他三两句就把话说完了") == []


@pytest.mark.parametrize("text, days", [
    ("拿七月初十和八月十一两回实测都差十刻，说官历对不上", ["七月初十"]),
    ("七月初十那天我量过，官历比实际晚九刻。", ["七月初十"]),
    ("今日官历晚了三刻。", [TODAY]),
])
def test_a_distance_of_another_day_is_found(text, days):
    found = gap_slips(text, TABLE, TODAY)
    assert [item["day"] for item in found] == days and all(item["fact"].endswith(item["right"]) for item in found)


@pytest.mark.parametrize("text", [
    "七月初十潮漫过石槛，比官历早五刻。",
    "七月初十我报酉时四刻，潮在酉时六刻漫过石槛，晚我报的两刻，比官历早五刻。",
    "七月初十他量出来的误差还有两刻，官历的事先不提。",
    "八月十一的潮比昨日晚三刻，官历上照旧那么写。",
    "定波四年八月十七，官历晚三刻，没有人说。",
    "官历比实际晚三刻，那是从前的事。",
    "八月十一官历晚了九刻上下。",
])
def test_any_other_distance_is_left_alone(text):
    assert gap_slips(text, TABLE, TODAY) == []


def test_the_plan_and_the_page_are_told_the_right_one():
    project = ensure_project_defaults({
        "title": "潮", "chapters": [{"id": "one", "title": "一", "content": "", "story_date": TODAY}],
        "world_entries": [{"id": "s", "title": "尺度", "content": TABLE, "source": "scales", "enabled": True}],
    })
    line = "[1.choice] 选择：拿七月初十和八月十一两回实测都差十刻，说官历对不上"
    assert any("七月初十官颁潮历比实际晚五刻，不是差十刻" in fact for fact in slip_lines(project, 0, line))
    issue = next(item for item in check_fact_slips(project, 0, "“七月初十和今日两回实测，都差十刻。”孟川说。") if "尺度表" in item["message"])
    assert issue["severity"] == "medium" and "差数改成五刻" in issue["suggestion"]


def test_two_days_in_one_breath_are_told_apart_beforehand():
    """凭两回实测差十刻: without the days nobody can tell which of the two it is wrong for."""
    plan = "八月十二，值房。孟川拿七月初十、八月十一两回实测给她看，要她八月十八以前上墩；定波四年八月十七的旧事他不提。"
    assert gaps_named(plan, TABLE, TODAY) == "官颁潮历比实际晚：七月初十是五刻，八月十一是十刻，八月十二是十刻，八月十八是十一刻"
    assert gaps_named("八月十一量过，八月十二再量", TABLE, TODAY) == "", "alike on both days"
    assert gaps_named(plan, "一个时辰：八刻", TODAY) == ""
