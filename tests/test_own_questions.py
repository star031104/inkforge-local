"""The day everything runs towards comes in front of the reader, and the book does not close without its lead."""
from __future__ import annotations

import asyncio
import re

from app.planning.beats import sheet_reading, volume_duties
from app.planning.chapter_questions import question_chapters
from app.planning.doubts import beat_rows
from app.planning.own_questions import CROWDED, awaited, crowded, exposed, left_out, own_questions
from app.planning.read_through import Reading
from app.planning.schedule import Finale
from app.storage.schema.project import ensure_project_defaults

CLOUD = {"base_url": "https://api.example.test/v1", "api_key": "k", "model": "m"}
FINALE = Finale("八月十八", "大潮与祭潮大典", 8, (9, 10))


def _beat(number: int, date: str, event: str, **extra) -> dict:
    return {
        "number": number, "date": f"定波七年{date}", "scene": "塘上", "event": event, "method": "", "covers": [],
        "gain": "", "reader_learns": "", "climax": number == 8, **extra,
    }


SHEET = [
    _beat(7, "八月十六", "崔守拙说出推人的是谁"),
    _beat(8, "八月十八", "宋九当众报午时初刻，知府喝叉，裴让之作证，知府改口撤祭典，民夫百姓避开", reader_learns="大潮午时初刻到"),
    _beat(9, "八月二十", "宋九被杖八十、判刺配"),
    _beat(10, "八月廿一", "廖三见宋九已判刺配，把欠据挂账，不替宋九垫；崔守拙照旧敲鼓"),
]


def _project() -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "t", "settings": CLOUD, "production_spec": "【主角】观测员孟川，醒来时成了潮房书手宋九。",
        "characters": [{"name": "孟川", "aliases": ["宋九"], "importance": "main"}, {"name": "廖三"}],
        "planning": {"master": {}, "fixed_dates": [{"date": "五月初三", "event": "故事开始"}, {"date": "八月十八", "event": "大潮与祭潮大典"}], "volumes": [
            {"id": "v1", "number": 1, "title": "上", "chapter_start": 1, "chapter_end": 6, "chapters": [], "time_span": "定波七年五月初三至七月廿六", "turning_points": []},
            {"id": "v2", "number": 2, "title": "下", "chapter_start": 7, "chapter_end": 16, "chapters": [], "time_span": "定波七年七月廿七至八月廿一", "turning_points": []},
        ]},
    })


def _hear(*turns, asks, items=None, kept=frozenset()):
    asked, waiting = [], list(turns)

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return (waiting.pop(0) if waiting else {"questions": []}), []

    reading = Reading(
        what="第 2 卷的节拍表", rows=lambda rows: beat_rows(rows, {}), faults=lambda _rows: 0, aims="目标：八月十八大潮按宋九算的午时初刻到。",
        asks=asks, kept=kept,
    )
    found, notes = asyncio.run(question_chapters(_project(), items or [dict(item) for item in SHEET], reading, completion))
    return found, notes, asked


def _answer(number: int, *edits: tuple[str, str, str], settled: str = "", answer: str = "潮头照他说的时辰到了。") -> dict:
    return {
        "number": number, "settled": settled, "answer": "" if settled else answer,
        "edits": [{"code": code, "quote": quote, "rewrite": rewrite} for code, quote, rewrite in edits],
    }


def test_the_program_asks_what_came_of_the_last_fixed_day_and_where_the_lead_is():
    question = awaited(SHEET, FINALE)
    assert question["code"] == question["within"] == "8.event" and question["ask"].startswith("八月十八（大潮与祭潮大典）是全书一直在等的那一天")
    assert SHEET[1]["event"].startswith(question["quote"])
    asked = left_out(SHEET, 10, ["孟川", "宋九"])
    assert asked["code"] == "10.event" and "没有宋九自己做的事" in asked["ask"] and "孟川" not in asked["ask"], "the name the sheet uses"
    there = [*SHEET[:3], _beat(10, "八月廿一", "差役押宋九出城，宋九在台阶下替豆子点亮白灯，崔守拙照旧敲鼓")]
    assert left_out(there, 10, ["孟川", "宋九"]) is None
    assert awaited(SHEET[:1], FINALE) is None and left_out(SHEET[:3], 10, ["宋九"]) is None and left_out(SHEET, 10, []) is None


WHO = {
    "code": "M1", "kind": "M", "revealed": "yes", "question": "是谁把宋九推下望潮台？",
    "truth": "韩敬斋用另半块潮牌约宋九上台，趁崔守拙背过身推下。",
}


def test_whoever_has_been_named_is_somewhere_until_he_comes_back():
    named = {**SHEET[0], "covers": ["M1"]}
    judged = [named, SHEET[1], _beat(9, "八月十九", "韩敬斋低头认数，交印待勘"), SHEET[3]]
    question = exposed(judged, [WHO], ["崔守拙", "韩敬斋"])
    assert question["code"] == "7.event" and "within" not in question
    assert question["ask"].startswith("第7章说破了“是谁把宋九推下望潮台？”，是韩敬斋。到第9章韩敬斋再出场")
    assert exposed([named, *SHEET[1:]], [WHO], ["崔守拙", "韩敬斋"]) is None, "nobody meets him again"
    for other in ({"revealed": ""}, {"kind": "T"}, {"question": "另外半块潮牌在谁手里？"}, {"question": "裴让之替谁做事？"}, {"question": "决口死了多少人？"}):
        assert exposed(judged, [{**WHO, **other}], ["韩敬斋"]) is None


def test_only_the_last_volume_is_asked_about_them():
    project = _project()
    first, second = project["planning"]["volumes"]
    asks = [sheet_reading(project, volume, [], volume_duties(project, volume))[1].asks for volume in (first, second)]
    opening = [_beat(number, "五月初三", "裴让之封存缺页") for number in range(1, 7)]
    closing = [_beat(number, "八月十八", "裴让之封存缺页") for number in range(7, 17)]
    assert asks[0](opening) == [] and [item["code"] for item in asks[1](closing)] == ["14.event", "16.event"]


def test_what_only_the_aim_of_the_volume_says_is_no_answer():
    """八月十八大潮按宋九算的午时初刻到 is what the volume wants; the chapter still has to show it."""
    came = "宋九当众报午时初刻，知府改口撤祭典，民夫百姓避开；午时初刻潮头拍上空塘，卷走祭台"
    items, notes, asked = _hear(
        {"questions": []}, {"answers": [_answer(1, settled="八月十八大潮按宋九算的午时初刻到")]},
        {"questions": []}, {"answers": [_answer(1, ("8.event", "知府改口撤祭典", came))]},
        asks=own_questions({"characters": []}, [], FINALE, 0),
    )
    assert items[1]["event"] == came and len(asked) == 4 and len(notes) == 1
    assert "1. 八月十八（大潮与祭潮大典）是全书一直在等的那一天" in asked[1] and "答复还没有写进去，先不用再问" in asked[2]
    assert "这一章的“事件”里却找不到写明它的那半句" in asked[3]


def test_an_answer_beside_the_chapter_or_none_at_all_leaves_it_open():
    beside = _answer(1, ("8.reader_learns", "大潮午时初刻到", "大潮午时初刻到，空塘上没有一个人"))
    items, notes, asked = _hear(
        {"questions": []}, {"answers": [beside]}, {"questions": []}, {"answers": []}, asks=own_questions({"characters": []}, [], FINALE, 0),
    )
    assert items[1]["reader_learns"].endswith("没有一个人") and len(asked) == 5, "put a last time when the listener has gone"
    assert notes[-1].startswith("第 2 卷的节拍表还有 1 处问出来了、没有写进去：八月十八（大潮与祭潮大典）")
    _items, _notes, asked = _hear({"questions": []}, {"answers": []}, asks=own_questions({"characters": []}, [], FINALE, 0))
    assert "是全书一直在等的那一天" in asked[1] and len(asked) == 5, "a question nobody answered is put again"


def test_what_is_told_already_is_left_alone():
    told = [*SHEET[:1], {**SHEET[1], "event": "宋九当众报午时初刻，知府撤祭典；午时初刻潮头拍上空塘，卷走祭台"}, *SHEET[2:]]
    items, notes, asked = _hear(
        {"questions": []}, {"answers": [_answer(1, settled="午时初刻潮头拍上空塘")]}, asks=own_questions({"characters": []}, [], FINALE, 0), items=told,
    )
    assert items == told and notes == [] and len(asked) == 2
    _items, _notes, asked = _hear(asks=own_questions({"characters": []}, [], FINALE, 0), kept=frozenset({8}))
    assert len(asked) == 1, "a chapter that is written already is not asked about"


LONG = "；".join([
    "六月十六，宋九借了钟四娘的沙漏在旧闸口的石阶上一刻一刻划记水痕，记到第十五天，算出误差半个时辰",
    "豆子在台阶上替他望风，听见有人来就吹一声短哨，他把纸塞进衣里贴着那半块牌",
    "韩敬斋来查灯油的账目，问他夜里在外面做什么，他说右手疼得睡不着，到水边冷一冷",
    "崔守拙敲过鼓下来，看见石阶上的划痕，什么也没有说，用鞋底把它们一道一道蹭掉",
    "廖三的人在闸口外面等着，要他月底先还六贯，他答应替人抄三天书，拿工钱来抵这一笔",
    "钟四娘来讨沙漏，看见纸上的刻数，问他替谁算这个，他没有答，只说大潮那天别让人上塘",
])


def test_a_chapter_with_six_errands_keeps_what_it_can_play_out():
    """Every reading ties one more thread to the chapter where it fits, and none of them takes one off."""
    full = [*SHEET[:2], _beat(9, "八月二十", LONG), SHEET[3]]
    question, = crowded(full)
    assert len(LONG) > CROWDED and question["code"] == question["within"] == question["anew"] == "9.event" and crowded(SHEET) == []
    short = "宋九在旧闸口的石阶上记满十五天，误差半个时辰；崔守拙看见划痕，用鞋底一道一道蹭掉"
    moved = "廖三见宋九已判刺配，把欠据挂账，不替宋九垫；崔守拙照旧敲鼓；钟四娘来讨沙漏"
    items, notes, asked = _hear(
        {"questions": []}, {"answers": [_answer(1, ("9.event", "崔守拙敲过鼓下来", short), ("10.event", "崔守拙照旧敲鼓", moved))]},
        asks=crowded, items=full,
    )
    assert (items[2]["event"], items[3]["event"]) == (short, moved), "what comes back is the whole line and no piece of it"
    assert "这一条不受" in asked[1] and len(asked) == 3 and len(notes) == 1
    still = LONG.replace("宋九", "他")
    items, _notes, asked = _hear(
        {"questions": []}, {"answers": [_answer(1, ("9.event", "崔守拙敲过鼓下来", still))]}, {"questions": []},
        {"answers": [_answer(1, ("9.event", "崔守拙敲过鼓下来", short))]}, asks=crowded, items=full,
    )
    assert "这一行还是一长串" in asked[3] and items[2]["event"] == short and len(asked) == 4


def test_a_chapter_the_answers_have_filled_is_asked_about_as_well():
    full = [*SHEET[:2], _beat(9, "八月二十", LONG[:150]), SHEET[3]]
    who = {"code": "9.event", "quote": "记到第十五天", "ask": "他记了十五天，头几天准不准，是拿什么对出来的？", "why": "没有讲。"}
    _items, _notes, asked = _hear(
        {"questions": [who]}, {"answers": [_answer(1, ("9.event", "记到第十五天", LONG[:CROWDED + 20]))]}, {"questions": []}, asks=crowded, items=full,
    )
    assert "排了一长串事" not in asked[1] and "第9章这一行排了一长串事" in asked[3]


def test_the_questions_name_no_book():
    texts = "".join(
        text for question in (
            awaited([_beat(8, "", "甲")], Finale("", "", 8, ())), left_out([_beat(10, "", "乙")], 10, ["丙"]),
            exposed([_beat(7, "", "丁", covers=["M1"]), _beat(9, "", "戊己")], [{**WHO, "question": "是谁？", "truth": "戊己"}], ["戊己"]),
            *crowded([_beat(7, "", "丁" * (CROWDED + 1))]),
        ) for text in question.values()
    )
    assert not re.search("潮|塘|鼓|知府|书手|账|调查|证据|证物", texts)
