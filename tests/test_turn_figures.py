"""A figure corrected in a chapter is corrected in the turning point the chapter carries."""
from __future__ import annotations

from app.planning.turn_figures import follow_figures

TURN = "六月三十，廖三收走左手欠据，重定欠三十六贯，每月抄账十五册并核两册抵一贯"
OTHER = "七月初十，宋九劝六十二户停工避小潮"
DUTIES = [{"code": "T1", "kind": "T", "text": TURN}, {"code": "T2", "kind": "T", "text": OTHER}, {"code": "S1", "kind": "S", "text": "每月抄账十五册"}]


def _row(number: int, event: str, *covers: str, gain: str = "") -> dict:
    return {"number": number, "date": "定波七年六月三十", "scene": "潮房", "event": event, "gain": gain, "reader_learns": "", "covers": list(covers)}


BEFORE = [_row(9, "廖三重定欠三十六贯，每月交十五册并核两册抵一贯", "T1", "S1"), _row(10, "六十二户停工半日", "T2")]


def _follow(*after: dict, before=BEFORE):
    duties, volume = [dict(duty) for duty in DUTIES], {"turning_points": [TURN, OTHER]}
    project = {"outline": f"第1卷\n关键转折：{TURN}；{OTHER}", "planning": {"master": {"full_outline": "作者自己改写过的大纲"}, "volumes": [volume]}}
    notes = follow_figures(project, volume, list(before), list(after), duties)
    return project, volume, duties, notes


def test_the_turning_point_counts_as_its_chapter_does():
    """廖三 asked for fifteen ledgers in the outline and for five in every line of the chapter."""
    project, volume, duties, notes = _follow(_row(9, "廖三重定欠三十六贯，议定每月五册并核两册抵一贯", "T1", "S1"), BEFORE[1])
    wanted = TURN.replace("十五册", "五册")
    assert volume["turning_points"] == [wanted, OTHER] and duties[0]["text"] == wanted
    assert project["outline"] == f"第1卷\n关键转折：{wanted}；{OTHER}"
    assert project["planning"]["master"]["full_outline"] == "作者自己改写过的大纲"
    assert notes == ["第 9 章的“十五册”改成了“五册”，大纲里写着它的那条转折一起改了"]


def test_what_the_chapter_still_says_somewhere_stays():
    for after in (
        BEFORE[0],  # nothing has changed
        _row(9, "廖三说每月五册就够", "T1", gain="从每月交十五册减到五册"),
        _row(9, "廖三重定欠三十六贯，头一个月五册，往后每月八册", "T1"),  # which of the two is it?
        _row(9, "廖三收走左手欠据，拍案走了", "T1"),  # the figure is gone and nothing has taken its place
    ):
        _project, volume, duties, notes = _follow(after, BEFORE[1])
        assert volume["turning_points"] == [TURN, OTHER] and duties == DUTIES and notes == []


def test_days_and_hours_are_left_to_the_steps_that_settle_them():
    turn = "八月十五，宋九连测十五日，误差收到三刻"
    before, after = _row(9, "宋九连测十五日，误差收到三刻", "T1"), _row(9, "宋九连测十二日，误差收到两刻", "T1")
    volume = {"turning_points": [turn]}
    assert follow_figures({}, volume, [before], [after], [{"code": "T1", "kind": "T", "text": turn}]) == []
    assert volume["turning_points"] == [turn]


def test_a_longer_number_is_not_cut_into():
    turn = "宋九交出五册，廖三说二十五册才算数"
    before, after = _row(9, "宋九交出五册", "T1"), _row(9, "宋九交出七册", "T1")
    volume = {"turning_points": [turn]}
    follow_figures({}, volume, [before], [after], [{"code": "T1", "kind": "T", "text": turn}])
    assert volume["turning_points"] == ["宋九交出七册，廖三说二十五册才算数"]
