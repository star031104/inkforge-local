"""Facts that must not be turned around, and a volume read from first to last chapter."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.planning.answers import settle_answers, titles, unnamed_people, with_fates
from app.planning.beat_review import complete_beats, owed_cut, owed_route_cut, review_beats
from app.planning.beats import volume_duties
from app.planning.comparisons import direction_lines, wanted_lines
from app.planning.conflicts import accepted_conflicts
from app.planning.sides import cleared_people
from app.planning.core_facts import (
    agree_with_author,
    bible_rows,
    project_rows,
    rewrite_bible,
    settle_bible,
    settle_core_facts,
    usable_core_facts,
    with_wanted,
)
from app.planning.doubts import beat_rows, by_chapter, program_doubts, route_rows
from app.planning.model import ending_known, normalize_master_plan, render_planning_context
from app.planning.opening import author_block
from app.planning.read_through import (
    ROUNDS,
    Reading,
    read_routes,
    read_through,
    with_line,
)
from app.planning.schedule import chapter_days, day_of_chapter
from app.review.focused_critics import BLOCK_LABELS, CHECKERS, checker_messages
from app.storage.schema.planning import normalize_core_facts
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_contract import build_contract, render_contract
from app.story.core_facts import chapter_core_facts, render_core_facts, told_in
from app.story.memory_extraction import build_stage_inputs
from app.writing.context_builder import build_prompt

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


def _checked(options: dict, result: dict) -> tuple[dict, list]:
    """What the app's own completion does with a reply: the caller's check comes first."""
    if options.get("validate"):
        options["validate"](result)
    return result, []


def test_the_authors_own_comparisons_are_always_on_the_list():
    lines = [(clause, word) for _sentence, clause, word in direction_lines(AUTHOR)]
    assert lines == [("真正的大潮要早一个多时辰到", "早"), ("一个结是一条人命", "一条")]
    project = _project()
    project["planning"]["fixed_dates"] = [{"date": "五月初三", "event": "开头"}, {"date": "八月十八", "event": "大潮"}]
    wanted = wanted_lines(project, "他晚了二十分钟才报。" + AUTHOR)
    assert [row[1] for row in wanted] == ["真正的大潮要早一个多时辰到", "晚了二十分钟才报", "一个结是一条人命"] or wanted[0][2] == "早"
    # A list without the tide gets the author's sentence, and what decides the last day comes first.
    facts = with_wanted(project, [dict(KNOTS), {**TIDE, "line": "真正的大潮比官历晚一个多时辰到"}], wanted)
    assert facts[0]["line"] == "官历写着八月十八未时三刻大潮，真正的大潮要早一个多时辰到" and facts[0]["secret"] is False
    assert with_wanted(project, [dict(KNOTS), dict(TIDE)], wanted[:1])[0] == TIDE
    asked = []

    async def model(_settings, messages, **options):
        asked.append(messages[1]["content"])
        return _checked(options, {"facts": [{"line": "崔守拙看见了推人的人", "wrong": "没看见", "quote": "崔守拙看见了是谁把宋九推下望潮台"}]})

    bible, notes = asyncio.run(settle_core_facts(project, _bible(), model))
    assert "【必须写进来的句子】\n- 官历写着八月十八未时三刻大潮" in asked[0] and notes == []
    assert len(bible["core_facts"]) == 3 and "早一个多时辰" in bible["core_facts"][0]["line"], "the refused list still counts"


CAST = [
    {"id": "a", "name": "宋九", "aliases": ["孟川"], "role": "潮房书手", "description": ""},
    {"id": "b", "name": "钟四娘", "role": "宇字塘段长，管六十二户", "description": "宇字塘段长，二十九岁"},
    {"id": "c", "name": "豆子", "role": "十一岁，夜里挂灯", "description": ""},
    {"id": "d", "name": "老赵", "role": "盐户，话少", "description": ""}, {"id": "e", "name": "老钱", "role": "盐户", "description": ""},
    {"id": "f", "name": "老孙", "role": "过塘盐户，独居", "description": ""},
]
WRONGED = "三年前钟四娘被逼着按了手印，认下是盐户偷工"


def _sides(**told) -> dict:
    """What the model says about everyone but the lead; unsaid without an entry in ``told``."""
    return {"people": [
        {"name": item["name"], "side": told.get(item["name"], ("不明", ""))[0], "quote": told.get(item["name"], ("不明", ""))[1]}
        for item in CAST[1:]
    ]}


def test_the_author_decides_who_cannot_be_guilty():
    project = _project(characters=CAST, production_spec=AUTHOR + WRONGED + "。老孙跟着宋九量水。")
    assert titles(project) == {"潮房书手": ["宋九", "孟川"], "宇字塘段长": ["钟四娘"], "过塘盐户": ["老孙"]}
    assert unnamed_people(project, "推他的是宇字塘段长。宇字塘段长钟四娘不在场") == ["“宇字塘段长”就是钟四娘"]
    asked = []

    async def model(_settings, messages, **options):
        asked.append(messages[1]["content"])
        with pytest.raises(ValueError, match="没有写豆子、老赵"):
            options["validate"]({"people": [{"name": name, "side": "不明", "quote": ""} for name in ("钟四娘", "老钱", "老孙")]})
        return _checked(options, _sides(钟四娘=("受害", WRONGED), 老孙=("同伴", "老孙跟着宋九量水"), 老赵=("同伴", "老赵是他的救命恩人")))

    cleared = asyncio.run(cleared_people(project, model))
    assert cleared == {"钟四娘": {"side": "受害", "quote": WRONGED}, "老孙": {"side": "同伴", "quote": "老孙跟着宋九量水"}}
    assert "宋九是主角，不用判断" in asked[0] and "推宋九" not in asked[0].split("【人物表")[1], "no answer is shown before"
    assert asyncio.run(cleared_people(_project(characters=CAST[:1]), model)) == {}

    async def with_aliases(_settings, _messages, **options):
        rows = _sides(钟四娘=("受害", WRONGED))["people"]
        return _checked(options, {"people": [{**row, "name": f"{row['name']}／四娘" if row["name"] == "钟四娘" else row["name"]} for row in rows]})

    known = [{**item, "aliases": ["四娘"]} if item["name"] == "钟四娘" else item for item in CAST]
    assert list(asyncio.run(cleared_people(_project(characters=known, production_spec=AUTHOR + WRONGED), with_aliases))) == ["钟四娘"]


def test_an_earlier_plan_says_nothing_about_a_new_one():
    """Its core facts would stand among the author's words, and the old culprit with them."""
    project = _project(characters=CAST, production_spec=AUTHOR + WRONGED)
    project["planning"]["master"]["core_facts"] = [{"line": "宇字塘段长与闸官合谋推宋九", "wrong": "", "secret": True}]
    assert "宇字塘段长与闸官合谋" in author_block(project, AUTHOR)
    asked = []

    async def model(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        raise ValueError("没有回答")

    asyncio.run(settle_bible(project, _bible(), model))
    assert len(asked) >= 4 and not any("宇字塘段长与闸官合谋" in text for text in asked)
    assert project["planning"]["master"]["core_facts"], "the saved plan is left alone"


def test_an_answer_names_people_and_accuses_nobody_the_author_clears():
    project = _project(characters=CAST, production_spec=AUTHOR + WRONGED)
    accused = {**ANSWER, "truth": "宇字塘段长与闸官约宋九上望潮台，怕他查缺页，把他推下去"}
    right = {
        "number": 1, "people": [
            {"name": "闸官冯七", "identity": "宇字塘的闸官", "harm": True, "why": "怕缺页的事露出来"},
            {"name": "老梁", "identity": "宋九从前的同事", "harm": False, "why": "没有回来"},
        ],
        "problem": "钟四娘是受害的人", "truth": "冯七约宋九上望潮台，怕他查缺页，把他推下去，老梁并不知情", "reveal": "崔守拙说出来",
    }
    guilty = {"name": "钟四娘", "identity": "宇字塘段长", "harm": True, "why": "怕连累盐户"}
    together = {**right, "truth": "钟四娘与冯七合谋约宋九上望潮台，把他推下去"}
    replies = [
        {"answers": [{**right, "truth": accused["truth"]}]},
        {"answers": [{**together, "people": [guilty, *right["people"]]}]},
        {"answers": [{**together, "people": [{**guilty, "harm": False}, *right["people"]]}]},
        {"answers": [{**right, "truth": "冯七怕钟四娘翻案，约宋九上望潮台，把他推下去"}]},
        {"answers": []}, {"answers": [right]},
    ]
    asked, refused = [], []

    async def model(_settings, messages, **options):
        asked.append((messages[1]["content"], options["think"]))
        if "people" in options["schema"]["properties"]:
            return _checked(options, _sides(钟四娘=("受害", WRONGED)))
        for reply in replies:
            try:
                return _checked(options, reply)
            except ValueError as exc:
                refused.append(str(exc))
        raise ValueError("没有可用的回答")

    bible, notes = asyncio.run(settle_answers(project, _bible(mystery_answers=[accused]), model))
    answer = bible["mystery_answers"][0]
    assert answer["truth"] == right["truth"] and answer["reveal_chapter"] == 21 and "谜底“是谁推宋九下望潮台”改过" in notes[0]
    assert answer["newcomers"] == [{"name": "冯七", "identity": "宇字塘的闸官"}], "an office is not part of a name"
    assert len(asked) == 2 and all(think for _content, think in asked) and "【人物表】\n- 宋九／孟川：潮房书手" in asked[1][0]
    assert f"【作者写明清白的人】\n- 钟四娘：被害、被逼的人。依据：“{WRONGED}”" in asked[1][0]
    assert "第 1 条写的“宇字塘段长”是钟四娘的职务，写的时候没有认出来" in asked[1][0]
    assert [marker in text for marker, text in zip(
        ("就是钟四娘", "被写成了做这件事的人", "被写成了做这件事的人", "没有写他在这件事里做了什么", "没有给出结论"), refused, strict=True,
    )] == [True] * 5
    # Nothing usable twice: the first answers stand, and the author is told what is doubtful about them.
    replies.pop()
    same, notes = asyncio.run(settle_answers(project, _bible(mystery_answers=[accused]), model))
    assert same["mystery_answers"] == [accused] and "谜底没有逐条核对" in notes[0] and "请留意：第 1 条写的“宇字塘段长”" in notes[1]
    assert "【上一次的结论没有通过检查】\n没有可用的回答" in asked[-1][0]


def test_an_answer_is_dated_so_that_the_plot_tells_it_on_the_same_day():
    """Chapter eighteen in the list of answers and 六月三十 in the plot, which is chapter fifteen: the volume went by the day."""
    fixed = [{"date": "定波七年五月初三", "event": "醒来"}, {"date": "六月三十", "event": "债到期"}, {"date": "八月十八", "event": "大潮"}]
    assert chapter_days(fixed, 30).startswith("第1章 五月初三；第5章 五月十九；") and chapter_days(fixed, 30).endswith("第27章 八月十八")
    assert "第15章 六月三十" in chapter_days(fixed, 30) and day_of_chapter(fixed, 30, 29) == "八月十八"
    assert chapter_days(fixed[:1], 30) == "" and chapter_days([{"date": "初夏"}, {"date": "秋天"}], 30) == ""
    asked: list[str] = []

    async def model(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        return {"conflicts": []}, []

    project = {**_project(), "narrative": {"target_chapters": 30}}
    project["planning"]["fixed_dates"] = fixed
    asyncio.run(agree_with_author(project, _bible(mystery_answers=[dict(ANSWER)]), model))
    assert "踩断他的手指（第 21 章，大约七月廿四，才揭开）" in asked[0]


def test_the_bible_is_read_against_the_author_sentence_by_sentence():
    asked = []

    async def model(_settings, messages, **options):
        if "people" in options["schema"]["properties"]:
            return _checked(options, {"people": [{"name": name, "side": "不明", "quote": ""} for name in ("崔守拙", "钟四娘")]})
        asked.append(messages[1]["content"])
        if "answers" in options["schema"]["properties"]:
            return _checked(options, {"answers": [{"number": 1, "people": [], "truth": ANSWER["truth"], "reveal": ""}]})
        if "facts" in options["schema"]["properties"]:
            return _checked(options, {"facts": [
                {"line": TIDE["line"], "wrong": TIDE["wrong"], "quote": "真正的大潮要早一个多时辰到", "secret": False},
                {"line": "一个结是一条人命", "wrong": "一个结是一户人家", "quote": "一个结是一条人命", "secret": False},
            ]})
        if "【全书规划】" in asked[-1] and "[central_conflict.1] 大潮会比官历早到" in asked[-1]:
            return {"conflicts": []}, []
        return {"conflicts": [
            {"code": "central_conflict.1", "quote": "大潮会比官历晚到", "fact": "真正的大潮要早一个多时辰到", "rewrite": "大潮会比官历早到一个多时辰"},
            {"code": "ending_state.1", "quote": "变成了撤离名单", "fact": "一个结是一条人命", "rewrite": "一百一十八个死者的名字刻上了塘碑，盐户都走了"},
            {"code": "subplots.2", "quote": "没有这句话", "fact": "一个结是一条人命", "rewrite": "豆子不点灯了"},
            {"code": "answer1.truth", "quote": "书吏冯七推宋九下台", "fact": "正文里没有的一句依据", "rewrite": "韩敬斋推宋九下台"},
        ]}, []

    bible, notes = asyncio.run(settle_bible(_project(), _bible(), model))
    assert [item["line"] for item in bible["core_facts"]] == [TIDE["line"], "一个结是一条人命"]
    assert bible["central_conflict"] == "大潮会比官历早到一个多时辰。官府只认官历！"
    assert bible["ending_state"] == "一百一十八个死者的名字刻上了塘碑，盐户都走了。塘保住了一半。"
    assert bible["subplots"] == ["钟四娘的绳结", "豆子点灯"] and bible["mystery_answers"][0]["truth"] == ANSWER["truth"]
    assert "有 2 句和作者原文或谜底相反" in notes[0] and len(asked) == 4
    assert "【不能写反的底】" in asked[2] and "[ending_state.2] 塘保住了一半。" in asked[2]
    assert "【已经定下的谜底，和各在什么时候揭开】\n- 是谁推宋九下望潮台书吏冯七推宋九下台" in asked[2] and "[answer1.truth]" not in asked[2]
    volume = {"title": "上卷", "synopsis": "他量水。", "goal": "量水", "chapter_count": 6}
    assert normalize_master_plan({**bible, "volumes": [volume]}, 6)["master"]["core_facts"][0]["line"] == TIDE["line"]

    async def broken(*_args, **_options):
        raise ValueError("没有回答")

    same, notes = asyncio.run(settle_bible(_project(), _bible(), broken))
    assert {**same, "core_facts": []} == {**_bible(), "core_facts": []} and len(notes) == 4
    assert "早一个多时辰" in same["core_facts"][0]["line"], "the author's own sentences need no model"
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


def test_only_the_last_part_of_the_book_is_told_how_it_ends():
    """推宋九的人被拿问 stood before the writer in every chapter from the first, and beside it the ending the first step had guessed."""
    volumes = [
        {"id": "v1", "number": 1, "title": "上卷", "chapter_start": 1, "chapter_end": 6, "chapters": []},
        {"id": "v2", "number": 2, "title": "下卷", "chapter_start": 7, "chapter_end": 10, "chapters": []},
    ]
    chapters = [{"id": f"c{number}", "title": f"第{number}章", "content": "", "plan": {}} for number in range(1, 11)]
    project = _project(chapters=chapters, narrative={"target_chapters": 10, "ending_direction": "钟四娘的弟弟被拿问"}, planning={
        "master": {"ending_state": "推宋九的冯七被拿问", "mystery_answers": [dict(ANSWER)]}, "volumes": volumes,
    })

    def told(number: int) -> str:
        return "".join(message["content"] for message in build_prompt(project, {"chapter_id": f"c{number}", "instruction": "写"}).messages)

    assert "被拿问" not in told(1) and "被拿问" not in told(6)
    assert "终局状态：推宋九的冯七被拿问" in told(7) and "钟四娘的弟弟" not in told(7)
    assert "推宋九的冯七被拿问" in render_planning_context(project, 0), "the planner of a chapter has to know"
    project["planning"]["volumes"] = volumes[:1]
    assert not ending_known(project, 5) and ending_known(project, 6), "one volume: the last part of the book"
    project["planning"]["master"] = {}
    assert "结局方向：钟四娘的弟弟被拿问" in told(1), "a book without a plan has the ending its author wrote down"


def test_writer_critics_and_memory_read_the_same_facts():
    project = _project(chapters=[{"id": "c1", "title": "一", "content": "", "plan": {
        "goal": "量水", "grounds": ["真正的大潮比官历早一个多时辰（写反的样子：大潮比官历晚）"]}}])
    contract = render_contract(project["chapters"][0])
    assert "全书的底，写到时不能反过来（没写到不算缺失）：\nF1 真正的大潮比官历早" in contract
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


NOTHING_BROKEN = {"traces": [{"what": "抄本", "path": "第1章：在韩敬斋手里", "broken": "无"}], "conflicts": []}


def _reading(**extra) -> Reading:
    return Reading(**{"what": "第 1 卷的节拍表", "rows": lambda rows: beat_rows(rows, {"T1": "豆子落水"}), "faults": lambda rows: 0, **extra})


def test_a_reading_changes_only_proven_lines_that_do_no_harm():
    beats = [
        _beat(1, "宋九把抄本交给韩敬斋", "五月初三"), _beat(2, "豆子落水，宋九跳下去", "五月初五", covers=["T1"]),
        _beat(3, "宋九又把抄本交给韩敬斋", "五月初七"), _beat(4, "廖三上门收债", "五月初九"),
    ]
    asked = []

    async def model(_settings, messages, **options):
        if "pairs" in options["schema"]["properties"]:
            return _checked(options, {"pairs": [{"number": number, "both": "无", "same": False} for number in range(1, 13)]})
        if "traces" in options["schema"]["properties"]:
            return NOTHING_BROKEN, []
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
    assert "[4.event] 和“豆子落水，宋九跳下去”打架，上一次改成“坏的改写会添出毛病”" in asked[1] and "打架，上一次改成" not in asked[0]
    assert "[2.event] 第2章事件（五月初五；这一章必须写成：豆子落水）" in asked[0]
    assert "【前面已经定下，不能改】\n第0章：前情" in asked[0] and "【不能写反的底】" in asked[0] and "数字前后一致。" in asked[0]


def test_a_proven_clash_that_was_badly_rewritten_gets_one_more_reading():
    asked = []

    async def model(_settings, messages, **options):
        if "pairs" in options["schema"]["properties"]:
            return {"pairs": []}, []
        if "traces" in options["schema"]["properties"]:
            return NOTHING_BROKEN, []
        asked.append(messages[1]["content"])
        rewrite = "绳结记着三年前的死者，摊给韩敬斋看" if len(asked) > ROUNDS else f"第{len(asked)}次没改好"
        clash = {"code": "2.event", "quote": "绳结和今天的尸首对上了数", "fact": "三年前决口，死了一百一十八人", "rewrite": rewrite}
        return {"checked": [{"number": 1, "real": True}], "conflicts": [clash]}, []

    beats = [_beat(1, "三年前决口，死了一百一十八人"), _beat(2, "绳结和今天的尸首对上了数")]
    reading = _reading(faults=lambda rows: sum("没改好" in item["event"] for item in rows))
    fixed, notes = asyncio.run(read_through(_project(), beats, reading, model))
    assert fixed[1]["event"] == "绳结记着三年前的死者，摊给韩敬斋看" and len(asked) == ROUNDS + 1 and "改正 1 处" in notes[0]
    assert "上一次改成“第2次没改好”" in asked[ROUNDS]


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
    asked, pairs = [], []

    async def model(_settings, messages, **options):
        if "pairs" in options["schema"]["properties"]:
            pairs.append(messages[1]["content"])
            return {"pairs": []}, []
        asked.append(messages[1]["content"])
        return {"conflicts": [{
            "code": "5.goal", "quote": "宋九做第5件事", "fact": "宋九做第4件事", "rewrite": "宋九带豆子去看宇字塘",
        }] if len(asked) == 1 else []}, []

    fixed, _beats, notes = asyncio.run(read_routes(project, volume, routes, model))
    assert "[1.goal]" not in asked[0] and "[2.goal]" not in asked[0] and "[3.goal]" in asked[0]
    assert "第1章：宋九做第1件事" in asked[0] and fixed[4]["goal"] == "宋九带豆子去看宇字塘" and "逐章路线" in notes[0]
    assert with_line(routes, "2.keep1", "新的底线")[1]["must_keep"] == ["新的底线"] and routes[1]["must_keep"] == ["右手两指不能使力"]
    assert accepted_conflicts({}, route_rows(routes), "") == []


def test_what_a_chapter_may_not_tell_is_read_but_is_no_event_of_it():
    routes = [_route(1, "闸官冯七一眼认出木牌", must_avoid=["不得让冯七留意木牌", "不得写缺页的去向"]), _route(2, "宋九修灯")]
    rows = route_rows(routes)
    assert ("1.avoid1", "第1章不能写", "不得让冯七留意木牌") in rows
    assert "一眼认出木牌" in by_chapter(rows)[1] and "缺页的去向" not in by_chapter(rows)[1]
    fixed = with_line(routes, "1.avoid1", "不得让冯七承认推人")
    assert fixed[0]["must_avoid"] == ["不得让冯七承认推人", "不得写缺页的去向"] and fixed[0]["must_keep"] == routes[0]["must_keep"]


def test_no_correction_takes_away_what_a_chapter_is_there_for():
    told = "宋九在望潮台上敲鼓，用左手写下实测的潮时，韩敬斋下令撤人，钟四娘带盐户往高处走，大潮提前到了"
    laid = [
        _beat(24, "崔守拙把宋九拉到台后，说出推他下台的是书吏冯七", covers=["M1"]), _beat(25, "宋九量水", covers=["S1"]),
        _beat(26, "宋九对钟四娘说自己不是原来的宋九，又讲迟报二十分钟、老梁没能撤下来的事", covers=["T4"]), _beat(27, told),
    ]
    duties = [
        {"code": "T4", "kind": "T", "text": "八月十七夜，宋九说出自己不是宋九，并讲了六年前迟报二十分钟、老梁没能撤下来的事"},
        {"code": "M1", "kind": "M", "text": "", "question": ANSWER["question"], "truth": ANSWER["truth"], "revealed": "yes"},
        {"code": "S1", "kind": "S", "text": "量水支线：宋九每天量水"},
    ]

    def cut(number: int, event: str) -> int:
        return owed_cut([{**item, "event": event} if item["number"] == number else item for item in laid], laid, duties, 27)

    assert cut(27, "钟四娘带盐户往高处走，大潮提前到了") and not cut(27, told.replace("提前到了", "比官历早一个多时辰到"))
    assert cut(26, "宋九对钟四娘说自己不是原来的宋九，只说心里压着一件旧事，没有讲明"), "the turn itself is gone"
    assert not cut(26, "宋九在台阶下拦住钟四娘，说自己不是原来的宋九，又讲迟报二十分钟、老梁没能撤下来的事")
    assert cut(24, "崔守拙把宋九拉到台后，什么也不肯说") and not cut(25, "豆子点灯") and not owed_cut(laid, laid, duties, 0)

    volume = {"beats": [{"number": 26, "event": laid[2]["event"], "turns": [duties[0]["text"]], "duties": []}, {"number": 27, "event": told, "climax": True}]}
    routes = [_route(25, "宋九量水"), _route(26, laid[2]["event"]), _route(27, told)]
    assert owed_route_cut([routes[0], _route(26, "宋九只说心里压着一件旧事"), routes[2]], routes, volume)
    assert owed_route_cut([*routes[:2], _route(27, "豆子点灯")], routes, volume)
    assert not owed_route_cut([_route(25, "豆子点灯"), *routes[1:]], routes, volume) and not owed_route_cut(routes, routes, {})
    kept = [{**route, "must_keep": [duties[0]["text"]]} for route in routes]
    assert not owed_route_cut([kept[0], {**kept[1], "goal": "宋九把藏了六年的那件事说给钟四娘听"}, kept[2]], kept, volume), \
        "what the writer must keep need not stand in the goal as well"


def test_a_culprit_has_an_end_and_an_answer_the_chapter_that_fits_it():
    project = _project(characters=CAST, narrative={"target_chapters": 30}, production_spec=f"{AUTHOR}夹层里有半块牌。另外半块在谁手里，就是谁约他上的台。")
    project["planning"]["fixed_dates"] = [{"date": "八月十八", "event": "大潮"}]
    ending = "八月十八大潮早到，盐户都撤了。宋九戴枷上路。"
    row = {
        "number": 1, "truth": "冯七约宋九上望潮台，怕他查缺页，把他推下去", "reveal": "堂上清点旧物时露出来", "chapter": 28, "problem": "",
        "people": [{"name": "冯七", "identity": "宇字塘闸官", "harm": True, "why": "怕缺页", "fate": "被收进府牢，推人和扣银两件事并案"}],
    }
    asked = []

    async def model(_settings, messages, **options):
        asked.append(messages[1]["content"])
        if "people" in options["schema"]["properties"]:
            return _checked(options, _sides())
        return _checked(options, {"answers": [row]})

    def settled(**changes) -> dict:
        row.update(changes)
        return asyncio.run(settle_answers(project, _bible(ending_state=ending), model))[0]

    bible = settled()
    assert bible["mystery_answers"][0]["reveal_chapter"] == 28 and "初定在第 21 章揭开" in asked[1]
    # 牌遗落台上被守台人捡到: by the author's own sentence the old man would have asked him up there.
    assert "作者给了认人的记号：“另外半块在谁手里，就是谁约他上的台”" in asked[1]
    assert "全书 30 章，八月十八（大潮）大约在第 27 章" in asked[1] and f"结局：{ending}" in asked[1]
    assert bible["ending_state"] == "八月十八大潮早到，盐户都撤了。冯七被收进府牢，推人和扣银两件事并案。宋九戴枷上路。"
    assert settled(chapter=31)["mystery_answers"][0]["reveal_chapter"] == 21, "a chapter the book does not have"
    row["people"][0]["fate"] = ""
    assert "冯七为自己做过的事受到追究。" in settled()["ending_state"]
    # Whoever the ending speaks of, under any of his names, needs nothing more.
    assert with_fates(ending, [(["孟川", "宋九"], "宋九走了")]) == ending and with_fates("", []) == ""
    # A plan made before answers carried a fate gets the sentence when its last volume is laid out.
    old = _project(planning={
        "master": {"ending_state": ending, "mystery_answers": [{**ANSWER, "newcomers": [{"name": "冯七", "identity": "书吏"}]}]},
        "volumes": [{"id": "v1", "number": 1, "title": "上卷", "chapter_start": 1, "chapter_end": 6, "chapters": []}],
    })
    parts = [item["part"] for item in volume_duties(old, old["planning"]["volumes"][0]) if item["kind"] == "E"]
    assert sum("冯七为自己做过的事受到追究" in part for part in parts) == 1


def test_what_the_lead_keeps_to_himself_is_not_told_in_the_first_half():
    """Whether he will ever say it is what the reader waits for; told in chapter nine of thirty, nothing is left to wait for."""
    project = _project(characters=[{"name": "孟川", "aliases": ["宋九"], "role": "主角"}, *CAST[1:]], narrative={"target_chapters": 30})
    asked = []

    def told(question: str, chapter: int) -> str:
        async def model(_settings, messages, **options):
            if "people" in options["schema"]["properties"]:
                return _checked(options, _sides())
            asked.append(messages[1]["content"])
            raise RuntimeError("524")
        answer = {"question": question, "truth": "他在大潮以前把老梁的事说给钟四娘听", "reveal": "他自己开口", "reveal_chapter": chapter}
        asyncio.run(settle_answers(project, _bible(mystery_answers=[answer]), model))
        return asked[-1]

    early = "- 第 1 条问的是主角自己肯不肯的事，初定在第 9 章，全书 30 章，太早"
    assert early in told("宋九会说出老梁的事吗？", 9)
    assert "太早" not in told("宋九会说出老梁的事吗？", 25) and "太早" not in told("缺的三页写着什么？", 9) and "太早" not in told("韩敬斋会认账吗？", 9)


def test_an_answer_stays_near_the_chapter_the_bible_keeps_for_it():
    duties = [{"code": "M1", "kind": "M", "text": "", "question": "死了多少人", "truth": "一百一十八人", "revealed": "yes", "chapter": "29"}]
    beats = [_beat(number, f"第{number}件事", f"8月{number - 19}日") for number in range(20, 31)]
    beats[0]["covers"] = ["M1"]
    early = [text for text in review_beats(beats, duties, span=(20, 30), final=False) if "定在第 29 章前后揭开" in text]
    assert early and "现在排到了第 20 章" in early[0]
    beats[0]["covers"], beats[7]["covers"] = [], ["M1"]
    assert not any("前后揭开" in text for text in review_beats(beats, duties, span=(20, 30), final=False))
    beats[7]["covers"] = []
    assert [item["number"] for item in complete_beats(beats, duties, span=(20, 30), final=False) if "M1" in item["covers"]] == [29]


def test_what_the_first_step_wrote_is_read_against_the_author_too():
    project = _project(premise="塘上有三千民夫。他要说服官府。", author_intent="写一个关于开口的故事。三年前他迟报二十分钟，这次他要提前开口。")
    rows = project_rows(project, {})
    assert ("author_intent.2", "author_intent", "三年前他迟报二十分钟，这次他要提前开口。") in rows
    assert not any("三千民夫" in text for _code, _label, text in rows), "the author's own sentence is not up for correction"
    assert project_rows({**project, "production_spec": ""}, {}) == [], "without a seed the author wrote these fields himself"
    fixed = rewrite_bible(_bible(), [{"code": "author_intent.2", "after": "六年前他迟报二十分钟，这次他要提前开口"}], project)
    assert fixed["project_text"] == {"author_intent": "写一个关于开口的故事。六年前他迟报二十分钟，这次他要提前开口。"}
    fixed = rewrite_bible(fixed, [{"code": "author_intent.1", "after": "写一个关于担责的故事"}], project)
    assert fixed["project_text"]["author_intent"].startswith("写一个关于担责的故事。六年前"), "the second round builds on the first"
    assert project_rows(project, fixed)[-1][2].startswith("六年前") and "三年前" in project["author_intent"]


def test_one_fact_is_not_listed_in_two_wordings():
    seed = "六年前他想再核一遍，晚了二十分钟，同事老梁没能撤下来。"
    project = _project(production_spec=seed)
    wanted = wanted_lines(project, seed)
    told = {"line": "六年前迟报二十分钟，老梁没能撤下来", "wrong": "他早报了二十分钟", "secret": True}
    assert with_wanted(project, [told], wanted) == [told], "迟报 and 晚了 say the same"
    assert len(with_wanted(project, [{**told, "line": "六年前早报二十分钟"}], wanted)) == 2
    project["characters"][0]["secrets"] = seed
    assert with_wanted(project, [], wanted)[0]["secret"] is True, "what a card keeps secret stays secret"
