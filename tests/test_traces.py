"""One thing followed at a time through a plan: deadlines, what a route lost of its beat, names, and what is held up too often."""
from __future__ import annotations

import asyncio

import pytest

from app.planning.carried import STILL_OWED, carry_over, lost_clauses
from app.planning.conflicts import SENTENCE, accepted_conflicts
from app.planning.doubts import beat_rows, program_doubts, route_rows
from app.planning.prompts import (
    CHAPTER_PLAN_PROMPT,
    DIRECTOR_CHAPTER_ROUTE_PROMPT,
    DIRECTOR_READ_THROUGH_PROMPT,
    DIRECTOR_TRACE_PROMPT,
)
from app.planning.read_through import Reading, read_routes, read_through
from app.planning.rolling_replan import REPLAN_SYSTEM
from app.planning.traces import _check, one_name, rename
from app.planning.validation import character_name_bigrams
from app.story.deadlines import unanswered

PEOPLE = [["孟川", "宋九"], ["廖三", "三哥"], ["裴让之", "裴巡使"], ["豆子"]]


def _project() -> dict:
    return {
        "title": "潮信", "premise": "孟川以宋九的身份在潮房当差。", "characters": [{"name": names[0], "aliases": names[1:]} for names in PEOPLE],
        "settings": {"base_url": "https://api.deepseek.com/v1"}, "chapters": [], "planning": {"volumes": []},
    }


def _route(number: int, date: str = "", **fields) -> dict:
    return {
        "number": number, "title": f"第{number}夜", "goal": "", "conflict": "", "turning_point": "", "ending_hook": "",
        "must_keep": [], "must_avoid": [], "story_date": date, **fields,
    }


# -- deadlines ---------------------------------------------------------------

def test_the_day_a_deadline_falls_due_says_what_became_of_it():
    owed = [(20, "定波七年七月十八", "廖三把借据期限从八月十八改到八月十五，要宋九按手印"), (23, "定波七年八月初三", "裴让之限他八月十五前给准数")]
    after = [(26, "定波七年八月十五", "豆子摸黑上台挂灯。廖三的事不兑现期限结果"), (27, "定波七年八月十八", "三千民夫站在塘上")]
    first, second = unanswered([*owed, *after], PEOPLE)
    assert first.startswith("第20章写着“廖三把借据期限") and "八月十五到期；到了那天的第26章（定波七年八月十五）没有写结果" in first
    assert second.startswith("第23章写着“裴让之限他八月十五前给准数”")
    # Paid on the day, or the chapter after it, or given a new day in time.
    paid = [(26, "定波七年八月十五", "三哥上门收借据，宋九当面还清；裴巡使来要准数，宋九写给他一个时辰")]
    assert unanswered([*owed, *paid], PEOPLE) == []
    longer = (25, "定波七年八月十四", "廖三看了伤手，把借据宽限到八月二十")
    assert [item[:4] for item in unanswered([*owed, longer, *after], PEOPLE)] == ["第23章"]
    assert unanswered([*owed, *after], PEOPLE, first=28) == [], "only the chapters being read are asked"
    assert unanswered(owed, PEOPLE) == [], "the day has not come yet"


def test_a_deadline_counted_in_days_needs_an_answer_too():
    rows = [(18, "七月初五", "韩敬斋改口，要宋九三日内写一份疏散条陈"), (19, "七月十二", "钟四娘摔绳认结，盐户散了")]
    assert "第18章" in unanswered(rows, PEOPLE)[0] and "七月初八到期" in unanswered(rows, PEOPLE)[0]
    assert unanswered([rows[0], (19, "七月十二", "疏散条陈写成交上去，韩敬斋当众念了")], PEOPLE) == []


def test_a_deadline_of_the_volume_in_front_falls_due_in_this_one():
    rows = route_rows([_route(16, "定波七年八月十五", goal="豆子摸黑上台挂灯"), _route(17, "定波七年八月十八", goal="三千民夫站在塘上")])
    dates = {16: "定波七年八月十五", 17: "定波七年八月十八"}
    past = [(14, "定波七年六月三十", "廖三收下抵账凭据，余账暂缓到八月十五")]
    assert any("第14章写着" in text and "第16章" in text for text in program_doubts(rows, dates, [], set(), _project(), past))
    assert program_doubts(rows, dates, [], set(), _project()) == []


# -- what a route lost of its beat -------------------------------------------

def test_a_route_gets_back_what_it_lost_of_its_beat():
    event = "裴让之封册上奏，豆子数台阶挂灯，廖三收清余账；宋九取出早先从封存前旧簿夹层取回的半块牌，与闸官对牌"
    told = "裴让之把缺页封册上奏；宋九取出半块牌，与闸官对牌"
    assert lost_clauses(event, told, PEOPLE) == ["豆子数台阶挂灯", "廖三收清余账", "宋九取出早先从封存前旧簿夹层取回的半块牌"]
    assert lost_clauses("裴让之封册上奏，三哥来了", "裴巡使封册上奏，廖三来了", PEOPLE) == [], "an alias is the same person"
    beats = [{"number": 1, "event": event}, {"number": 2, "event": "廖三收清余账"}, {"number": 3, "event": "豆子挂灯"}]
    routes = [_route(1, goal=told, must_keep=["牌是木头的"]), _route(2, goal="廖三收清余账"), _route(3, goal="宋九量水")]
    first, second, third = carry_over(routes, beats, PEOPLE, kept={3})
    assert first["must_keep"] == ["牌是木头的", f"{STILL_OWED}豆子数台阶挂灯；廖三收清余账；宋九取出早先从封存前旧簿夹层取回的半块牌"]
    assert second == routes[1] and third is routes[2], "complete, or written already"
    assert carry_over([first], beats, PEOPLE) == [first], "asked once"
    changed = [{"number": 1, "event": "裴让之封册上奏；宋九取出半块牌，与闸官对牌"}]
    assert carry_over([first], changed, PEOPLE)[0]["must_keep"] == ["牌是木头的"], "the beat has moved on"


# -- the same thing, the same name -------------------------------------------

def test_chapters_that_stop_at_the_same_spot_are_doubted():
    names = character_name_bigrams(_project())
    endings = {
        1: "信号定了，可望潮台归崔守拙管，午时前挂红灯敲三通鼓，得有人上台阶去办",
        2: "望潮台已有人看守，豆子提不动灯杆，午时前挂红灯敲三通鼓没有着落",
        3: "民夫把板车抬开，路让出来了",
        4: "石阶已有人守，午时前挂红灯敲三通鼓只能靠豆子",
        9: "午时前挂红灯敲三通鼓，得有人上台阶去办",
    }
    routes = [_route(number, ending_hook=text) for number, text in endings.items()]
    doubts = [text for text in program_doubts(route_rows(routes), {}, [], names, _project()) if "停在同一处" in text]
    assert len(doubts) == 1
    assert doubts[0].startswith("第 1、2、4 章的章末停在同一处（“午时前挂红灯敲三通鼓"), "chapter 9 is far away, chapter 3 moved on"


def test_two_chapters_cannot_both_hold_the_first_piece():
    names = character_name_bigrams(_project())
    routes = [_route(1, goal="宋九暗记下第一笔潮时"), _route(6, turning_point="宋九手里有了第一笔实测时刻"), _route(7, goal="钟四娘交来第一份工单")]
    text = "\n".join(program_doubts(route_rows(routes), {}, [], names, _project()))
    assert "第 6 章“第一笔实测时刻”和第 1 章“第一笔潮时”都说是第一笔" in text
    assert "第一份" not in text


def test_one_thing_held_up_in_every_chapter_and_two_like_titles_are_doubted():
    names = character_name_bigrams(_project())
    routes = [
        _route(1, title="一百一十八个结", turning_point="宋九摊开那卷麻绳结"), _route(2, title="塘埂上的一百一十八个结", ending_hook="那卷麻绳结压在案上"),
        *(_route(number, goal="盐户认出那卷麻绳结") for number in (3, 4, 5)), _route(6, goal="宋九量水"),
    ]
    text = "\n".join(program_doubts(route_rows(routes), {}, [], names, _project()))
    assert "“那卷麻绳结”在第 1、2、3、4、5 章的转折、章末里都拿出来用" in text
    assert "第 2 章和第 1 章的章名里都有“一百一十八个结”，换掉一个" in text
    assert program_doubts(route_rows(routes[2:5]), {}, [], names, _project()) == []


def test_a_minor_person_keeps_one_name():
    rows = beat_rows([{"number": 1, "event": "老周不肯走"}, {"number": 2, "event": "周老六堵着门"}, {"number": 3, "event": "老周和陈阿满抬石"}], {})
    same = [{"names": ["老周", "周老六"], "use": "周老六"}]
    assert one_name(same, rows, "", []) == {"老周": "周老六"}
    assert one_name(same, rows, "第0章：老周借过船", []) == {"周老六": "老周"}, "what is written already stays"
    assert one_name(same, rows, "", ["老周"]) == {}, "people with a card are left alone"
    assert one_name([{"names": ["老周", "陈阿满"], "use": "老周"}], rows, "", []) == {}, "they stand side by side"
    assert one_name([{"names": ["老周", "周大"], "use": "老周"}], rows, "", []) == {} == one_name("老周", rows, "", [])
    plan = {"number": 1, "event": "老六劝周老六", "covers": ["老六"], "id": "老六"}
    assert rename(plan, {"老六": "周老六"}) == {"number": 1, "event": "周老六劝周老六", "covers": ["周老六"], "id": "老六"}


# -- the reading -------------------------------------------------------------

def _answer(asked: list[str], first: dict):
    async def model(_settings, messages, **options):
        fields = options["schema"]["properties"]
        if "pairs" in fields:
            return {"pairs": []}, []
        if "traces" not in fields:
            return {"checked": [], "conflicts": []}, []
        asked.append(messages[1]["content"])
        reply = first if len(asked) == 1 else {"traces": [{"what": "半块牌", "path": "第1章：在旧簿里", "broken": "无"}], "conflicts": []}
        options["validate"](reply)
        return reply, []
    return model


def test_the_missing_step_is_put_in_and_the_second_name_goes():
    beats = [
        {"number": 1, "event": "宋九把半块牌藏进旧簿夹层，老周在门外等着", "gain": "老周信了他"},
        {"number": 2, "event": "差役封走全部旧簿，周老六拦不住"}, {"number": 3, "event": "宋九从衣缝里拿出半块牌"},
    ]
    first = {
        "traces": [{"what": "半块牌", "path": "第1章：在旧簿里；第2章：没写；第3章：在衣缝里", "broken": "谁把它从旧簿里取出来"}],
        "conflicts": [{
            "code": "2.event", "quote": "差役封走全部旧簿", "fact": "宋九把半块牌藏进旧簿夹层",
            "rewrite": "差役封走全部旧簿之前，宋九抢先抽出半块牌缝进衣里，周老六拦不住",
        }],
        "same_person": [{"names": ["老周", "周老六"], "use": "周老六"}],
    }
    asked: list[str] = []
    reading = Reading(what="第 1 卷的节拍表", rows=lambda rows: beat_rows(rows, {}), faults=lambda rows: 0)
    project = _project()
    project["characters"][1] |= {"hard_limits": "说哪天来就哪天来", "knowledge": "宋九欠四十贯"}
    fixed, notes = asyncio.run(read_through(project, beats, reading, _answer(asked, first)))
    assert fixed[1]["event"] == "差役封走全部旧簿之前，宋九抢先抽出半块牌缝进衣里，周老六拦不住"
    assert fixed[0] == {"number": 1, "event": "宋九把半块牌藏进旧簿夹层，周老六在门外等着", "gain": "周老六信了他"}
    assert reading.renamed == {"老周": "周老六"} and "同一个人的名字“老周”改成“周老六”" in notes[0]
    assert len(asked) == 2 and "[2.event] 第2章事件：差役封走全部旧簿" in asked[0]
    assert "【各人的底线，和开书时知道的事】\n- 廖三｜绝不会做：说哪天来就哪天来；知道：宋九欠四十贯\n" in asked[0]


def test_a_missing_step_may_make_a_line_a_sentence_longer():
    rows = beat_rows([{"number": 7, "event": "裴让之逐册贴封，只点数，不翻内页，宋九照封册簿记下编号"}], {})
    fact = "宋九把半块牌藏进旧簿夹层，回了值房"
    clash = {"code": "7.event", "quote": "宋九照封册簿记下编号", "fact": fact}
    longer = "裴让之逐册贴封，只点数，不翻内页；宋九趁他点数别册的空当，从旧簿夹层里把半块刻着字的木牌摸出来，塞回衣夹层，照封册簿记下编号"
    assert accepted_conflicts({"conflicts": [{**clash, "rewrite": longer}]}, rows, fact, SENTENCE)[0]["after"] == longer
    assert accepted_conflicts({"conflicts": [{**clash, "rewrite": longer * 3}]}, rows, fact, SENTENCE) == [], "a line stays a line"


def test_a_clash_in_a_line_that_was_just_rewritten_is_looked_at_again():
    beats = [
        {"number": 1, "event": "廖三在赌坊门口逼宋九还债，宋九说再等三天"}, {"number": 2, "event": "豆子摸黑上台挂灯，崔守拙在下面数台阶"},
        {"number": 3, "event": "廖三在赌坊门口逼宋九还债，宋九说再等三天，廖三走了"},
    ]
    doubts: list[str] = []
    new = "渡船翻在闸口，廖三下水拖人，宋九撑竹篙把他勾上岸"

    async def model(_settings, messages, **options):
        fields = options["schema"]["properties"]
        if "traces" in fields:
            return {"traces": [{"what": "债", "path": "第1章：欠着", "broken": "无"}], "conflicts": []}, []
        if "pairs" in fields:
            same = {"both": "廖三在赌坊门口逼债", "same": True, "chapter": 3, "rewrite": {"event": new}}
            return {"pairs": [{"number": number, **same} for number in range(1, 13)]}, []
        doubts.append(messages[1]["content"])
        clash = {"code": "3.event", "quote": "宋九说再等三天，廖三走了", "fact": "豆子摸黑上台挂灯", "rewrite": "廖三第二回来，宋九当场交出两贯"}
        return {"checked": [{"number": number, "real": False} for number in range(1, 9)], "conflicts": [clash] if len(doubts) == 1 else []}, []

    reading = Reading(what="第 1 卷的节拍表", rows=lambda rows: beat_rows(rows, {}), faults=lambda rows: 0)
    fixed, _notes = asyncio.run(read_through(_project(), beats, reading, model))
    assert fixed[2]["event"] == new
    assert "[3.event] 和“豆子摸黑上台挂灯”打架，本来要改成“廖三第二回来，宋九当场交出两贯”" in doubts[1]


def test_a_break_that_is_seen_has_to_be_mended():
    seen = {"what": "余账", "path": "第1章：定了八月十五；第3章：没写", "broken": "到期那天没有结果"}
    with pytest.raises(ValueError, match="余账 断在哪里"):
        _check({"traces": [seen], "conflicts": []})
    with pytest.raises(ValueError, match="traces 是空的"):
        _check({"traces": [], "conflicts": []})
    _check({"traces": [{**seen, "broken": "无。"}], "conflicts": []})


def test_what_is_hidden_is_not_taken_out_in_front_of_whom_it_is_hidden_from():
    """The officer who has the other half of the token walked in, and then the lead took his half out of the lining."""
    for rules in (CHAPTER_PLAN_PROMPT, DIRECTOR_CHAPTER_ROUTE_PROMPT, DIRECTOR_READ_THROUGH_PROMPT, DIRECTOR_TRACE_PROMPT, REPLAN_SYSTEM):
        [said] = [line for line in rules.split("。") if "藏着瞒人的" in line]
        assert "要瞒的那个人" in said or "那个人在不在场" in said
    assert "当着要瞒的人拿出来的，只换先后" in DIRECTOR_TRACE_PROMPT


def test_a_sentence_put_into_the_beat_reaches_the_route():
    volume = {"number": 1, "chapter_start": 1, "chapter_end": 2, "beats": [
        {"number": 1, "event": "韩敬斋要宋九写疏散条陈"}, {"number": 2, "event": "盐户在塘埂堵住钟四娘"},
    ]}
    routes = [_route(1, goal="韩敬斋要宋九写疏散条陈"), _route(2, goal="盐户在塘埂堵住钟四娘", must_keep=["绳结是命"])]
    first = {"traces": [{"what": "条陈", "path": "第1章：要写；第2章：没写", "broken": "没有下文"}], "conflicts": [{
        "code": "2.event", "quote": "盐户在塘埂堵住钟四娘", "fact": "韩敬斋要宋九写疏散条陈",
        "rewrite": "宋九递上的疏散条陈被府衙压下未批；盐户在塘埂堵住钟四娘",
    }]}
    project = _project()
    project["planning"]["volumes"] = [volume]
    fixed, beats, _notes = asyncio.run(read_routes(project, volume, routes, _answer([], first)))
    assert beats[1]["event"].startswith("宋九递上的疏散条陈被府衙压下未批")
    assert fixed[1]["must_keep"] == ["绳结是命", f"{STILL_OWED}宋九递上的疏散条陈被府衙压下未批"]


def test_routes_and_their_beats_take_the_same_name():
    volume = {"number": 1, "chapter_start": 1, "chapter_end": 2, "beats": [
        {"number": 1, "event": "老周不肯走", "reader_learns": "老周怕什么"}, {"number": 2, "event": "周老六堵着门"},
    ]}
    routes = [_route(1, goal="老周不肯走"), _route(2, goal="周老六堵着门，不让人过")]
    first = {
        "traces": [{"what": "老周", "path": "第1章叫老周；第2章叫周老六", "broken": "名字变了"}], "conflicts": [],
        "same_person": [{"names": ["老周", "周老六"], "use": "周老六"}],
    }
    project = _project()
    project["planning"]["volumes"] = [volume]
    fixed, beats, _notes = asyncio.run(read_routes(project, volume, routes, _answer([], first)))
    assert fixed[0]["goal"] == "周老六不肯走"
    assert beats[0]["event"] == "周老六不肯走" and beats[0]["reader_learns"] == "周老六怕什么"
