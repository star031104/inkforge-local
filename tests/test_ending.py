"""Bible, volumes and beat sheet agree on one ending, and no answer is told twice or held back on its own day."""
from __future__ import annotations

import asyncio
import json

import pytest

from app.planning import beats as beats_module
from app.planning.beat_review import owed_cut, review_beats
from app.planning.beats import plan_volume_beats, volume_duties
from app.planning.ending import settle_ending, settled_ending
from app.planning.milestones import unplaced_goals
from app.planning.model import normalize_master_plan
from app.planning.reveals import with_reveals
from app.planning.schedule import Finale
from app.storage.schema.project import ensure_project_defaults
from app.story.core_facts import render_core_facts

ASKED = "是谁把宋九推下望潮台？"
TRUTH = "韩敬斋用宇十七半块潮牌约宋九上望潮台，把他推下；崔守拙看见，大潮前说出。"
WRITTEN = (
    "八月十八大潮涌到天字塘，宋九敲乱鼓，三千民夫大半撤上高地。事后宋九杖八十刺配岭南；他把最后一笔工钱托豆子交给廖三，廖三收下，把余债的账页撕了。"
    "韩敬斋被革职锁拿，仍先带人堵住缺口。崔守拙在望潮台上说出看见韩敬斋推宋九。豆子夜里数台阶挂上红灯。"
)
AGREED = (
    "八月十八大潮涌到天字塘，宋九敲乱鼓，三千民夫大半撤上高地；事后宋九杖八十刺配岭南，他把最后一笔工钱托豆子交给廖三，廖三收下记在账上，余债未清。"
    "韩敬斋被革职锁拿，仍先带人堵住缺口；崔守拙在望潮台上说出看见韩敬斋推宋九；当夜豆子照实测的时刻数台阶挂上红灯，此后换灯先看实测。"
)
TURNS = ["八月十七，崔守拙在望潮台当众说，他看见韩敬斋约宋九上台，把人推下。", "八月十八，宋九当众敲乱鼓，三千民夫撤上高地。"]
GOAL = "连测十五夜，算清真潮比官历早多少；在大典前把缺页、绳结和证词并成一案，最终当众敲乱鼓，使三千民夫大半撤上高地，事后杖八十刺配岭南"


def _project() -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "书", "premise": "宋九是潮房书手，醒来时躺在望潮台下，崔守拙看见了，没有说。",
        "characters": [{"name": name, "aliases": aliases} for name, aliases in (
            ("孟川", ["宋九"]), ("崔守拙", []), ("韩敬斋", []), ("廖三", []), ("豆子", []),
        )],
        "chapters": [],
        "planning": {
            "master": {
                "ending_state": WRITTEN,
                "mystery_answers": [{"question": ASKED, "truth": TRUTH, "reveal": "", "reveal_chapter": 16, "newcomers": []}],
                "core_facts": [{"line": "韩敬斋用半块潮牌约宋九上望潮台，把他推下", "wrong": "", "secret": True}],
            },
            "fixed_dates": [{"date": "定波七年八月十八", "event": "大潮"}],
            "volumes": [
                {"id": "a", "number": 1, "title": "一", "chapter_count": 10, "chapter_start": 1, "chapter_end": 10,
                 "time_span": "定波七年五月初三至六月三十"},
                {"id": "b", "number": 2, "title": "二", "chapter_count": 10, "chapter_start": 11, "chapter_end": 20, "goal": GOAL,
                 "time_span": "定波七年七月初一至八月末", "ending_state": AGREED, "turning_points": TURNS},
            ],
        },
    })


def _beat(number: int, event: str, **more) -> dict:
    return {"number": number, "date": "", "scene": "", "method": "动手做成", "gain": "", "reader_learns": "", "climax": False, "covers": [], "event": event, **more}


def test_the_ending_the_volumes_agreed_on_without_what_is_already_told():
    project = _project()
    volume = project["planning"]["volumes"][1]
    text = settled_ending(project, volume, 19)
    day, *later = text.rstrip("。").split("。")
    assert day.startswith("八月十八大潮涌到天字塘") and day.endswith("当夜豆子照实测的时刻数台阶挂上红灯，此后换灯先看实测"), "one day, one sentence"
    assert later == [
        "事后宋九杖八十刺配岭南，他把最后一笔工钱托豆子交给廖三，廖三收下记在账上，余债未清", "韩敬斋被革职锁拿，仍先带人堵住缺口",
    ], "the corrected debt, and the secret stays with the day before the climax"
    settle_ending(project, volume, 19)
    assert project["planning"]["master"]["ending_state"] == volume["ending_state"] == text and settled_ending(project, volume, 19) == text


@pytest.mark.parametrize("change, told", [
    ({"reveal_chapter": 20}, True), ({"truth": "廖三把他推下去的，没有人看见。"}, True), ({}, False),
])
def test_only_an_answer_that_came_out_before_is_left_out(change, told):
    project = _project()
    project["planning"]["master"]["mystery_answers"][0].update(change)
    assert ("看见韩敬斋推宋九" in settled_ending(project, project["planning"]["volumes"][1], 19)) is told


def test_a_volume_that_only_hints_at_the_end_leaves_the_bible_its_word():
    project = _project()
    volume = {**project["planning"]["volumes"][1], "ending_state": "大潮过去，众人各有去处。"}
    assert "把余债的账页撕了" in settled_ending(project, volume, 19)
    assert settled_ending({"planning": {"master": {}}}, {}, 19) == ""


def test_a_goal_is_handed_out_without_what_other_chapters_already_do():
    project = _project()
    volume = project["planning"]["volumes"][1]
    settle_ending(project, volume, 19)
    goals = [item["part"] for item in volume_duties(project, volume) if item["kind"] == "G"]
    assert goals == ["连测十五夜，算清真潮比官历早多少", "在大典前把缺页、绳结和证词并成一案"], "not the climax and the sentence behind it"
    assert unplaced_goals({"goal": "并让旧案当众开匣核账。"}, [], set()) == ["让旧案当众开匣核账"]


def test_what_is_to_be_done_by_the_climax_is_not_left_for_the_last_chapter():
    finale = Finale("定波七年八月十八", "大潮", 18, (19, 20))
    duty = {"code": "G1", "kind": "G", "text": "本卷要做成的事：把缺页、绳结和证词并成一案", "part": "把缺页、绳结和证词并成一案"}
    late = [_beat(17, "他等着"), _beat(18, "大潮来了"), _beat(20, "旧案已了，缺页、绳结和证词并成一案", covers=["G1"])]
    checks = {"span": (11, 20), "final": True, "finale": finale}
    assert any("G1 排到了第 20 章，已经是高潮以后" in text for text in review_beats(late, [duty], **checks))
    late[0]["covers"], late[2]["covers"] = ["G1"], []
    assert not any("已经是高潮以后" in text for text in review_beats(late, [duty], **checks))


@pytest.mark.parametrize("event, held_back", [
    ("崔守拙当众说，他看见有人用半块潮牌约宋九上台，只说到这里便住口，没有说出是谁。", True),
    ("崔守拙起先不肯说出是谁，裴让之又问一遍，他当众指认韩敬斋。", False),
    ("崔守拙当众说，他看见韩敬斋把宋九推下望潮台。", False),
])
def test_the_chapter_of_an_answer_does_not_stop_before_it(event, held_back):
    project = _project()
    volume = project["planning"]["volumes"][1]
    [duty] = [item for item in volume_duties(project, volume) if item["kind"] == "M"]
    problems = review_beats([_beat(16, event, covers=[duty["code"]])], [duty], span=(11, 20), final=True)
    assert any(f"第 16 章该揭开谜团“{ASKED}”，event 却写成没有说出来" in text for text in problems) is held_back


def test_a_correction_may_not_take_one_mans_fate_out_of_the_ending():
    part = "事后宋九杖八十刺配岭南，他把最后一笔工钱托豆子交给廖三，廖三收下，把余债的账页当面撕了，韩敬斋被革职锁拿，仍先带人堵住天字塘缺口"
    duty = {"code": "E2", "kind": "E", "text": part, "part": part}
    laid = [_beat(19, part, covers=["E2"])]
    kept = [{**laid[0], "event": part.replace("最后一笔工钱", "剩下的工钱")}]
    gone = [{**laid[0], "event": part.replace("把余债的账页当面撕了", "记了一笔，铜锁仍押着")}]
    assert not owed_cut(kept, laid, [duty], 0) and owed_cut(gone, laid, [duty], 0)


def test_the_reader_of_the_sheet_knows_the_chapter_the_sheet_has_given_an_answer(monkeypatch):
    """推人 stood in chapter 24 and in the bible as 26: he took it out, 揭开之前不能说破, and nobody ever told it."""
    project = _project()
    assert "第 16 章揭开之前" in render_core_facts(project)
    assert "第 14 章揭开之前" in render_core_facts(with_reveals(project, {ASKED: 14})) and project["planning"]["master"]["mystery_answers"][0]["reveal_chapter"] == 16
    seen = {}

    async def reader(book, rows, reading, _completion):
        seen.update(book=book, secrets=reading.secrets)
        return rows, []

    async def completion(_settings, messages, **_options):
        code = next((line for line in messages[1]["content"].splitlines() if ASKED in line and "揭开" in line), "")
        return {"beats": [_beat(number, f"第{number}天的事各不相同", covers=[code.strip("-[ ")[:2]] if number == 14 else []) for number in range(11, 21)]}, []

    monkeypatch.setattr(beats_module, "read_through", reader)
    asyncio.run(plan_volume_beats(project, project["planning"]["volumes"][1], completion))
    assert [item["reveal_chapter"] for item in seen["secrets"]] == [14]
    assert "第 14 章揭开之前" in render_core_facts(seen["book"]) and json.dumps(seen["book"], ensure_ascii=False)


def test_a_volume_names_days_as_the_calendar_knows_them():
    raw = {"volumes": [{"title": "一", "goal": "七月初十一以前补出缺页", "turning_points": ["七月初十一，宋九当众补出三页", "五月初十二更，灯灭了"]}]}
    [volume] = normalize_master_plan(raw, 6)["volumes"]
    assert volume["goal"] == "七月十一以前补出缺页"
    assert volume["turning_points"] == ["七月十一，宋九当众补出三页", "五月初十二更，灯灭了"], "the second watch of the tenth stays"
