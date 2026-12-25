"""The author's last day closes the book, and every fixed day falls in one chapter."""
from __future__ import annotations

from app.planning.beat_review import complete_beats, review_beats, settle_climax
from app.planning.beats import dates_in_volume, volume_duties, volume_finale
from app.planning.plan_review import review_plan
from app.planning.retelling import same_scene
from app.planning.schedule import (
    date_problems,
    ending_chapters,
    ending_parts,
    finale_lines,
    finale_problems,
    plan_finale,
    settle_dates,
    take_fixed_day,
)
from app.storage.schema.project import ensure_project_defaults

TIDE = {"date": "定波七年八月十八", "event": "大潮"}
ENDING = "塘保住了一半。钟四娘带着六十二户回到宇字塘。韩敬斋写下请罪的折子。宋九留在潮房重修潮历。"


def _project() -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "characters": [{"id": "a", "name": "宋九", "role": "书手", "description": ""}],
        "planning": {
            "master": {"ending_state": ENDING},
            "fixed_dates": [{"date": "定波七年五月初三", "event": "开头"}, {"date": "六月三十", "event": "还赌债"}, dict(TIDE)],
            "volumes": [
                {"id": "v1", "number": 1, "title": "上", "chapter_start": 1, "chapter_end": 15, "chapters": [],
                 "time_span": "定波七年五月初三至六月三十"},
                {"id": "v2", "number": 2, "title": "下", "chapter_start": 16, "chapter_end": 30, "chapters": [],
                 "time_span": "定波七年七月初一至八月二十五", "turning_points": ["八月初，崔守拙开口"]},
            ],
        },
    })


def _beat(number: int, date: str = "", covers: list[str] | None = None, event: str = "", **extra) -> dict:
    return {
        "number": number, "date": date, "scene": f"第{number}处塘段正在施工", "event": event or f"他在第{number}处做成一件不同的事",
        "method": "动手做成", "covers": covers or [], "reader_learns": "", "climax": False, **extra,
    }


def _days(first: int, last: int, *dates: str) -> list[dict]:
    return [_beat(number, dates[number - first]) for number in range(first, last + 1)]


def test_the_last_fixed_day_gets_a_chapter_with_an_ending_behind_it():
    finale = plan_finale([TIDE], "定波七年七月初一至八月二十五", 16, 30)
    assert ending_chapters(16, 30) == 3 and (finale.climax, finale.after) == (27, (28, 29, 30))
    assert plan_finale([], "七月至八月", 16, 30) is None and plan_finale([TIDE], "", 1, 4) is None, "too short for an ending"
    assert plan_finale([{"date": "定波七年七月初五", "event": "验簿"}], "定波七年七月初一至八月二十五", 16, 30) is None
    lines = "\n".join(finale_lines(finale, 16, "定波七年六月三十"))
    assert "第 16-26 章：定波七年六月三十之后一直写到定波七年八月十八的前一天" in lines and "第 28-30 章" in lines


def test_the_ending_is_told_in_as_many_parts_as_there_are_chapters():
    parts = ending_parts(ENDING, 4)
    assert len(parts) == 4 and "".join(parts) == ENDING
    assert ending_parts("塘保住了，人散了", 1) == ["塘保住了，人散了"] and ending_parts("", 3) == []
    assert ending_parts("塘保住了一半；六十二户都搬走了", 3) == ["塘保住了一半；", "六十二户都搬走了"]
    project = _project()
    closing = project["planning"]["volumes"][1]
    duties = [item for item in volume_duties(project, closing) if item["kind"] == "E"]
    assert [item["code"] for item in duties] == ["E1", "E2", "E3", "E4"] and "当天的结果" in duties[0]["text"]
    assert [item["event"] for item in dates_in_volume(project, closing)] == ["大潮"], "六月三十 was lived through in volume one"
    assert volume_finale(project, project["planning"]["volumes"][0]) is None


def test_a_day_kept_for_the_last_chapter_moves_up_and_leaves_consequences():
    project = _project()
    volume = project["planning"]["volumes"][1]
    duties, finale = volume_duties(project, volume), volume_finale(project, volume)
    dates = ["七月初一", "七月初四", "七月初八", "七月十二", "七月十五", "七月十九", "七月廿三", "七月廿六", "七月廿九",
             "八月初三", "八月初六", "八月初十", "八月十三", "八月十六", "八月十八"]
    beats = _days(16, 30, *dates)
    beats[9]["covers"], beats[-1]["covers"] = ["T1"], ["D1", "E1", "E2", "E3", "E4"]
    problems = finale_problems(beats, finale)
    assert "把它提前到第 27 章" in problems[0]
    assert any("把它提前到第 27 章" in text for text in review_beats(beats, duties, span=(16, 30), final=True, finale=finale))
    complete_beats(beats, duties, span=(16, 30), final=True, finale=finale)
    settle_climax(beats, span=(16, 30), final=True, finale=finale)
    assert [item["number"] for item in beats] == list(range(16, 31)) and finale_problems(beats, finale) == []
    day = next(item for item in beats if item["climax"])
    assert day["number"] == 27 and "八月十八" in day["date"] and "E1" in day["covers"] and "E2" not in day["covers"]
    assert [item["covers"] for item in beats[-3:]] == [["E2"], ["E3"], ["E4"]]
    assert next(item for item in beats if "T1" in item["covers"])["date"] == "八月初三", "a chapter with a turn is not dropped"


def test_a_chapter_falls_on_the_day_its_duty_names():
    duties = [
        {"code": "T1", "kind": "T", "text": "八月初，崔守拙开口说出实情"},
        {"code": "D1", "kind": "D", "text": "六月三十：还赌债"},
    ]
    beats = [_beat(1, "定波七年六月廿八", ["D1"]), _beat(2, "定波七年七月二十", ["T1"]), _beat(3, "定波七年八月初"), _beat(4, "定波七年八月十八")]
    text = "\n".join(date_problems(beats, duties))
    assert "它落实的 T1 写明是“八月初”" in text and "只能排在那一天的章" in text and "第 3 章的日期没有写到哪一天" in text
    settle_dates(beats, duties)
    assert beats[1]["date"] == "定波七年八月初一" and beats[0]["covers"] == [] and beats[2]["date"] == "定波七年八月初三"
    assert take_fixed_day(beats, "六月三十")["number"] == 1 and beats[0]["date"] == "六月三十"


def test_the_same_scene_is_not_staged_twice():
    first = _beat(2, "五月初五", scene="望潮台四十一级台阶上，豆子夜里挂灯时脚滑，灯绳脱手，红灯摔碎",
                  event="宋九先扶住豆子，再摸黑捡回灯绳，用左手重新挂上红灯，发现当夜涨潮比潮历早")
    again = _beat(8, "五月廿八", scene="望潮台夜里，豆子挂灯踩空一级，灯绳脱手，红灯滚下四十一级台阶摔碎", method="应付意外",
                  event="宋九摸黑下台帮崔守拙捡回灯罩，老人仍不肯把豆子夜盲的事说出去")
    other = _beat(5, "五月十五", event="盐户的灶棚起火，宋九用左手把孩子拖出来", scene="宇字塘外的盐滩")
    text = "\n".join(review_beats([first, other, again], [], span=(1, 8), final=False))
    assert "第 8 章和第 2 章是同一场戏" in text and "第 5 章和" not in text
    assert same_scene("".join((first["scene"], first["event"])), "".join((again["scene"], again["event"])), set())
    outside = review_beats([again], [], span=(8, 8), final=False, scenes=[(2, f"{first['scene']}。{first['event']}")])
    assert any("是同一场戏" in item for item in outside)


def test_a_plan_that_turns_its_scene_into_paperwork_is_sent_back():
    chapter = {"id": "c1", "title": "一", "content": "", "route": {}}
    project = ensure_project_defaults({"id": "p", "title": "潮信", "chapters": [chapter], "planning": {"volumes": [{
        "id": "v1", "number": 1, "chapter_start": 1, "chapter_end": 1, "chapters": [],
        "beats": [_beat(1, "五月初三", event="塘脚塌了一角，他跳下去拉人")],
    }]}})
    plan = {"goal": "查旧簿", "scenes": [
        {"place": "潮房", "want": "翻检旧潮簿", "obstacle": "簿册缺页", "choice": "他抄录记录", "outcome": "抄本藏进夹层"},
        {"place": "潮房", "want": "核对账册", "obstacle": "字据对不上", "choice": "他查阅存根", "outcome": "记录对上了"},
    ]}
    found = "；".join(str(item) for item in review_plan(project, 0, plan, 1500))
    assert "偏离安排" in found
