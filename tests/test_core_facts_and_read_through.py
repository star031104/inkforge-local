"""Facts that must not be turned around, and a volume read from first to last chapter."""
from __future__ import annotations

import asyncio
from copy import deepcopy

from app.planning.conflicts import accepted_conflicts
from app.planning.core_facts import bible_rows, rewrite_bible, settle_core_facts, usable_core_facts
from app.planning.model import normalize_master_plan
from app.planning.opening import author_block
from app.planning.read_through import (
    ROUNDS,
    Reading,
    beat_rows,
    program_doubts,
    read_routes,
    read_through,
    route_rows,
    with_line,
)
from app.review.focused_critics import BLOCK_LABELS, CHECKERS, checker_messages
from app.storage.schema.planning import normalize_core_facts
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_contract import build_contract, render_contract
from app.story.core_facts import chapter_core_facts, render_core_facts, told_in
from app.story.memory_extraction import build_stage_inputs

AUTHOR = (
    "官历写着八月十八未时三刻大潮，真正的大潮要早一个多时辰到。绳上一百一十八个结，一个结是一条人命。"
    "崔守拙看见了是谁把宋九推下望潮台。塘上有三千民夫。"
)
TIDE = {"line": "真正的大潮比官历早一个多时辰", "wrong": "大潮比官历晚", "secret": False}
KNOTS = {"line": "一百一十八个结是死去的人", "wrong": "是要撤走的盐户名单", "secret": False}
PUSHER = {"line": "推宋九下台的是书吏冯七", "wrong": "是韩敬斋", "secret": True}
ANSWER = {"question": "是谁推宋九下望潮台", "truth": "书吏冯七推宋九下台，踩断他的手指", "reveal": "", "reveal_chapter": 21}


def _bible(**extra) -> dict:
    return {
        "theme": "一个数字背后有人命", "central_conflict": "大潮会比官历晚到。官府只认官历！",
        "story_engine": "他一站一站地量水。", "ending_state": "一百一十八个结变成了撤离名单，盐户都走了。塘保住了一半。",
        "main_plot": "", "theme_progression": "", "subplots": ["钟四娘的绳结", "豆子点灯"], "mystery_answers": [dict(ANSWER)], **extra,
    }


def _project(**extra) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "production_spec": AUTHOR, "book_rules": "数字前后一致。",
        "settings": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
        "characters": [{"id": name, "name": name, "role": "人物", "description": ""} for name in ("宋九", "崔守拙", "钟四娘")],
        "planning": {
            "master": {"core_facts": [dict(TIDE), dict(KNOTS), dict(PUSHER)], "mystery_answers": [dict(ANSWER)]},
            "volumes": [{"id": "v1", "number": 1, "title": "上卷", "chapter_start": 1, "chapter_end": 6, "chapters": []}],
        },
        **extra,
    })


# -- naming the facts --------------------------------------------------------

def test_a_fact_needs_a_quote_and_what_only_the_answers_say_is_secret():
    raw = {"facts": [
        {"line": TIDE["line"], "wrong": TIDE["wrong"], "quote": "真正的大潮要早一个多时辰到"},
        {"line": TIDE["line"], "wrong": TIDE["wrong"], "quote": "真正的大潮要早一个多时辰到"},
        {"line": "推他的是书吏冯七", "wrong": "是韩敬斋", "quote": "书吏冯七推宋九下台"},
        {"line": "塘上有五千民夫", "wrong": "三千", "quote": "塘上有五千名官军"}, "坏的", {"line": "短", "quote": "三千民夫"},
    ]}
    facts = usable_core_facts(raw, AUTHOR, "- 是谁推宋九下望潮台书吏冯七推宋九下台，踩断他的手指")
    assert [(item["line"], item["secret"]) for item in facts] == [(TIDE["line"], False), ("推他的是书吏冯七", True)]
    assert usable_core_facts(None, AUTHOR, "") == [] and usable_core_facts({"facts": "无"}, AUTHOR, "") == []
    assert normalize_core_facts([{"line": " 甲 ", "wrong": None}, {"line": ""}, "坏的"]) == [{"line": "甲", "wrong": "", "secret": False}]


def test_the_bible_is_read_against_the_author_sentence_by_sentence():
    asked = []

    async def model(_settings, messages, **options):
        asked.append(messages[1]["content"])
        if "facts" in options["schema"]["properties"]:
            return {"facts": [{"line": TIDE["line"], "wrong": TIDE["wrong"], "quote": "真正的大潮要早一个多时辰到", "secret": False}]}, []
        return {"conflicts": [
            {"code": "central_conflict.1", "quote": "大潮会比官历晚到", "fact": "真正的大潮要早一个多时辰到", "rewrite": "大潮会比官历早到一个多时辰"},
            {"code": "ending_state.1", "quote": "变成了撤离名单", "fact": "一个结是一条人命", "rewrite": "一百一十八个死者的名字刻上了塘碑，盐户都走了"},
            {"code": "subplots.2", "quote": "没有这句话", "fact": "一个结是一条人命", "rewrite": "豆子不点灯了"},
            {"code": "answer1.truth", "quote": "书吏冯七推宋九下台", "fact": "正文里没有的一句依据", "rewrite": "韩敬斋推宋九下台"},
        ]}, []

    bible, notes = asyncio.run(settle_core_facts(_project(), _bible(), model))
    assert [item["line"] for item in bible["core_facts"]] == [TIDE["line"]]
    assert bible["central_conflict"] == "大潮会比官历早到一个多时辰。官府只认官历！"
    assert bible["ending_state"] == "一百一十八个死者的名字刻上了塘碑，盐户都走了。塘保住了一半。"
    assert bible["subplots"] == ["钟四娘的绳结", "豆子点灯"] and bible["mystery_answers"][0]["truth"] == ANSWER["truth"]
    assert "有 2 句和作者原文相反" in notes[0]
    assert "【不能写反的底】" in asked[1] and "[ending_state.2] 塘保住了一半。" in asked[1]
    volume = {"title": "上卷", "synopsis": "他量水。", "goal": "量水", "chapter_count": 6}
    assert normalize_master_plan({**bible, "volumes": [volume]}, 6)["master"]["core_facts"][0]["line"] == TIDE["line"]

    async def broken(*_args, **_options):
        raise ValueError("没有回答")

    same, notes = asyncio.run(settle_core_facts(_project(), _bible(), broken))
    assert same == _bible() and len(notes) == 2
    changed = rewrite_bible(_bible(), [{"code": "answer1.truth", "after": "冯七推的"}, {"code": "subplots.1", "after": "绳结是死者"}])
    assert changed["mystery_answers"][0]["truth"] == "冯七推的" and changed["subplots"][0] == "绳结是死者"
    assert ("answer1.truth", "谜底", ANSWER["truth"]) in bible_rows(_bible())


# -- who reads them ----------------------------------------------------------

def test_a_secret_is_marked_until_the_chapter_that_tells_it():
    project = _project()
    assert told_in(project, PUSHER) == 21 and told_in(project, TIDE) == 0
    planning = render_core_facts(project)
    assert "（写反的样子：大潮比官历晚）" in planning and "第 21 章揭开之前读者和人物都不知道" in planning
    assert "不能说破" in render_core_facts(project, 20) and "不能说破" not in render_core_facts(project, 21)
    early, late = chapter_core_facts(project, "宋九问是谁推他下台", 5), chapter_core_facts(project, "宋九问是谁推他下台", 21)
    assert len(early) == 2 and not any("冯七" in text for text in early) and any("冯七" in text for text in late)
    assert "【不能写反的底】" in author_block(project, AUTHOR)
    assert chapter_core_facts(ensure_project_defaults({"title": "没有底的书"}), "任何事", 1) == []


def test_writer_critics_and_memory_read_the_same_facts():
    project = _project(chapters=[{"id": "c1", "title": "一", "content": "", "plan": {
        "goal": "量水", "grounds": ["真正的大潮比官历早一个多时辰（写反的样子：大潮比官历晚）"]}}])
    contract = render_contract(project["chapters"][0])
    assert "全书的底，写到时不能反过来（没写到不算缺失）：\n- 真正的大潮比官历早" in contract
    assert build_contract({"plan": {"goal": "量水"}})["grounds"] == []
    facts = next(checker for checker in CHECKERS if checker.key == "facts")
    asked = checker_messages(facts, {"grounds": render_core_facts(project, 1)}, "[P1-S1] 潮晚了三刻。", roomy=True)
    assert "grounds" in BLOCK_LABELS and "【不能写反的底】\n- 真正的大潮比官历早一个多时辰" in asked[-1]["content"]
    _shared, blocks = build_stage_inputs(project, 0, "正文")
    assert "正文里和它相反的说法是写错了，不要记成事实" in blocks["facts"]


# -- reading the plan --------------------------------------------------------

def _beat(number: int, event: str, date: str = "", **extra) -> dict:
    return {"number": number, "date": date, "scene": "塘上", "event": event, "covers": [], "method": "动手做成", **extra}


def _route(number: int, goal: str, **extra) -> dict:
    return {
        "number": number, "title": f"第{number}日", "goal": goal, "conflict": "没人信他", "turning_point": "水先到了",
        "ending_hook": "他记下一笔", "must_keep": ["右手两指不能使力"], "must_avoid": [], **extra,
    }


def test_the_program_points_at_what_it_finds_suspicious():
    names: set[str] = set()
    rows = route_rows([
        _route(1, "宋九第一次对钟四娘说出自己的来历"), _route(2, "他把抄本交给韩敬斋", title="验簿"),
        _route(4, "韩敬斋收走抄本，限他三日内补全"), _route(5, "期限只剩五天，他取回抄本", title="验簿"),
        _route(6, "宋九第一次对崔守拙说出自己的来历"),
    ])
    dates = {1: "六月初一", 2: "六月初三", 4: "六月初十", 5: "六月十二", 6: "六月十四"}
    text = "\n".join(program_doubts(rows, dates, [("八月十八", "大潮")], names))
    assert "都说是第一次，只能留一处" in text and "“抄本”在第 2、4、5 章都被交出、收走或取回" in text
    assert "第5章（六月十二）写“期限只剩五天”" in text and "第 5 章和第 2 章的章名一样" in text
    assert program_doubts(route_rows([_route(1, "量水"), _route(2, "修灯")]), {}, [], names) == []


def _reading(**extra) -> Reading:
    return Reading(**{"what": "第 1 卷的节拍表", "rows": lambda rows: beat_rows(rows, {"T1": "豆子落水"}), "faults": lambda rows: 0, **extra})


def test_a_reading_changes_only_proven_lines_that_do_no_harm():
    beats = [
        _beat(1, "宋九把抄本交给韩敬斋", "五月初三"), _beat(2, "豆子落水，宋九跳下去", "五月初五", covers=["T1"]),
        _beat(3, "宋九又把抄本交给韩敬斋", "五月初七"), _beat(4, "廖三上门收债", "五月初九"),
    ]
    asked = []

    async def model(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        if len(asked) > 1:
            return {"conflicts": []}, []
        return {"conflicts": [
            {"code": "3.event", "quote": "又把抄本交给韩敬斋", "fact": "宋九把抄本交给韩敬斋", "rewrite": "韩敬斋当面烧掉抄本的一页"},
            {"code": "4.event", "quote": "廖三上门收债", "fact": "豆子落水，宋九跳下去", "rewrite": "坏的改写会添出毛病"},
            {"code": "1.event", "quote": "正文里没有的话", "fact": "豆子落水，宋九跳下去", "rewrite": "宋九不交抄本了"},
        ]}, []

    faults = lambda rows: sum("坏的" in item["event"] for item in rows)  # noqa: E731
    fixed, notes = asyncio.run(read_through(_project(), beats, _reading(faults=faults, before="第0章：前情"), model))
    assert [item["event"] for item in fixed] == [
        "宋九把抄本交给韩敬斋", "豆子落水，宋九跳下去", "韩敬斋当面烧掉抄本的一页", "廖三上门收债",
    ]
    assert beats[2]["event"] == "宋九又把抄本交给韩敬斋", "the plan handed in is not touched"
    assert len(asked) == ROUNDS and "改正 1 处前后打架或重复" in notes[0]
    assert "[2.event] 第2章事件（五月初五；这一章必须写成：豆子落水）" in asked[0]
    assert "【前面已经定下，不能改】\n第0章：前情" in asked[0] and "【不能写反的底】" in asked[0] and "数字前后一致。" in asked[0]


def test_a_reading_that_fails_or_has_no_room_leaves_the_plan_alone():
    beats = [_beat(1, "宋九量水"), _beat(2, "宋九修灯")]

    async def broken(*_args, **_options):
        raise ValueError("超时")

    same, notes = asyncio.run(read_through(_project(), beats, _reading(), broken))
    assert same == beats and "没有通读完，照原计划继续：超时" in notes[0]
    local = _project(settings={"base_url": "http://127.0.0.1:11434/v1", "model": "qwen"})
    assert asyncio.run(read_through(local, beats, _reading(), broken)) == (beats, [])
    assert asyncio.run(read_through(_project(), beats, _reading(kept=frozenset({1, 2})), broken)) == (beats, [])


def test_written_and_locked_chapters_are_read_but_not_rewritten():
    routes = [_route(number, f"宋九做第{number}件事") for number in range(1, 7)]
    chapters = [{"id": f"c{number}", "title": f"第{number}日", "content": "", "route": deepcopy(routes[number - 1])} for number in range(1, 7)]
    chapters[0]["content"] = "已经写好的正文。"
    chapters[1]["route"]["locked"] = True
    project = _project(chapters=chapters)
    volume = project["planning"]["volumes"][0]
    volume["chapters"] = deepcopy(routes)
    asked = []

    async def model(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        return {"conflicts": [{
            "code": "5.goal", "quote": "宋九做第5件事", "fact": "宋九做第4件事", "rewrite": "宋九带豆子去看宇字塘",
        }] if len(asked) == 1 else []}, []

    fixed, notes = asyncio.run(read_routes(project, volume, routes, model))
    assert "[1.goal]" not in asked[0] and "[2.goal]" not in asked[0] and "[3.goal]" in asked[0]
    assert "第1章：宋九做第1件事" in asked[0] and fixed[4]["goal"] == "宋九带豆子去看宇字塘" and "逐章路线" in notes[0]
    assert with_line(routes, "2.keep1", "新的底线")[1]["must_keep"] == ["新的底线"] and routes[1]["must_keep"] == ["右手两指不能使力"]
    assert accepted_conflicts({}, route_rows(routes), "") == []
