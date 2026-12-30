"""Item ledger, plan check, second look, reader anchors and worn gestures."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.director.final_fixes import correct_in_place, correction_event
from app.director.prose import scene_instruction
from app.review.chapter_edits import ChapterEdit, edit_messages, findings_to_mend
from app.planning.plan_facts import (
    _renamed,
    accepted_conflicts,
    check_plan_facts,
    plan_facts_events,
    plan_rows,
    route_changes,
)
from app.planning.plan_review import review_plan
from app.review.editorial_policy import accepted_contradictions
from app.review.focused_critics import carry_prior_issue, run_focused_critics, verification_messages, _last_runs, _memory_issue
from app.review.second_look import CONFIRMED, MISSING_ARGUMENT, second_look
from app.storage.schema.project import ensure_project_defaults
from app.story.anchors import quiet_anchors, reminders, render_quiet_anchors
from app.story.authority_text import render_events, render_settled
from app.story.chapter_contract import build_contract, render_contract
from app.story.chapter_moves import move_kind, normalize_moves, overused_means, plan_means
from app.story.continuity_state import (
    apply_continuity_updates,
    crowded_items_note,
    item_states,
    render_continuity_state,
    render_items,
)
from app.story.debate import left_unsaid
from app.story.evidence import number_draft
from app.story.memory_extraction import MEMORY_STAGES
from app.writing.worn_words import another_end, ends_on_an_entry, light_touches, silences_so_far, worn_words, worn_words_note

DRAFT = (
    "天刚亮，宋九走进潮房。\n他把铜钥匙交给陈书手。\n陈书手当面写了收据，两人各按了手印。\n"
    "宋九说，八月十八的大潮会早一个时辰。\n陈书手没有信他，把门关上了。"
)


def _item(name: str, chapter: int, **extra) -> dict:
    return {"id": f"{name}-{chapter}", "item": name, "state": "active", "holder": "", "place": "", "access": "",
            "note": "", "chapter_number": chapter, "source_chapter_id": f"c{chapter}", "evidence": "原句", **extra}


def _project(count: int = 4, **memory) -> dict:
    chapters = [
        {"id": f"c{number}", "title": f"章{number}", "summary": f"第{number}章的摘要。",
         "content": f"第{number}章正文，宋九守着潮房。" * 20,
         "plan": {"time_location": f"五月初{number}，潮房"},
         "settlement": {"closing_state": f"第{number}章末，宋九离开潮房。"}}
        for number in range(1, count + 1)
    ]
    chapters.append({"id": "next", "title": "下一章", "content": "", "route": {
        "id": "r-next", "goal": "宋九把潮房钥匙交给陈书手", "conflict": "陈书手不肯收", "turning_point": "他说出大潮的日子",
        "ending_hook": "宋九离开潮房", "must_keep": ["右手两指不能使力"]}, "route_id": "r-next"})
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "chapters": chapters, "memory": memory,
        "characters": [
            {"id": "a", "name": "宋九", "role": "潮房书手", "description": "二十三岁，右手食指中指夹断。"},
            {"id": "b", "name": "钟四娘", "role": "段长", "description": "不识字，靠绳结记数。"},
        ],
    })


def _plan(**extra) -> dict:
    scenes = [
        {"place": "潮房", "want": "交出钥匙", "obstacle": "陈书手推辞", "choice": "宋九把钥匙放在桌上", "outcome": "陈书手收下钥匙"},
        {"place": "塘上", "want": "看水", "obstacle": "天黑", "choice": "他点了红灯", "outcome": "豆子跟着他走"},
    ]
    return {
        "goal": "宋九把潮房钥匙交给陈书手", "conflict": "陈书手不肯收", "turning_point": "他说出大潮的日子",
        "ending_hook": "宋九离开潮房", "exit_state": "宋九离开潮房", "must_keep": ["右手两指不能使力"],
        "must_avoid": [], "scenes": scenes, "scene_beats": ["旧拍一", "旧拍二"], "hard_facts": [], **extra,
    }


# -- item ledger ------------------------------------------------------------

def test_ledger_says_where_a_thing_is_and_how_to_get_it_back():
    project = _project()
    chapter = project["chapters"][2]
    chapter["content"] = "他把半份抄本塞进石角暗格，工房的灰浆随即灌了进去。"
    apply_continuity_updates(project["memory"], chapter, 3, {"item_updates": [{
        "item": "抄本（后半）", "state": "active", "holder": "无", "place": "第三级石阶的暗格",
        "access": "撬开灰浆", "evidence": "他把半份抄本塞进石角暗格",
    }]}, lambda quote: (quote, True))
    state = item_states(project["memory"], 9)["抄本（后半）"]
    assert state["place"] == "第三级石阶的暗格" and state["access"] == "撬开灰浆"
    line = render_items(project, 4)
    assert "放在：第三级石阶的暗格" in line and "再拿到它要先：撬开灰浆" in line and "在谁手里" not in line


def test_ledger_shows_what_the_scene_is_about_first_and_warns_when_crowded():
    events = [_item(f"旧信{number}", number % 4 + 1, holder="钟四娘") for number in range(12)]
    project = _project(item_events=[_item("潮房钥匙", 1, holder="陈书手"), *events])
    assert render_items(project, 4, "宋九要拿潮房钥匙开门").splitlines()[0].startswith("- 【潮房钥匙】")
    assert "13 件" in crowded_items_note(project, 4)
    assert crowded_items_note(_project(item_events=[_item("潮房钥匙", 1)]), 4) == ""
    assert "不会自己回到谁手里" in render_continuity_state(project, 4)


def test_every_extraction_stage_renders_its_schema():
    for stage in MEMORY_STAGES:
        text = stage.schema.format(kinds="甲/乙", **stage.caps)
        assert "{{" not in text and "{kinds}" not in text
    objects = next(stage for stage in MEMORY_STAGES if stage.name == "objects")
    assert '"place"' in objects.schema and '"access"' in objects.schema


# -- plan against settled facts ---------------------------------------------

def _facts_project() -> dict:
    return _project(
        item_events=[_item("潮房钥匙", 3, holder="陈书手", state="transferred")],
        timeline=[
            {"time": "五月初三夜", "event": "陈书手奉命取走潮房钥匙", "effects": "宋九不能再进潮房", "chapter_number": 3},
        ],
        facts=[{"id": "f1", "text": "钟四娘的绳上有一百一十八个结，是水里死的人", "valid_from_chapter": 2, "active": True}],
    )


def test_settled_text_holds_everything_a_plan_can_contradict():
    text = render_settled(_facts_project(), "宋九 钟四娘 潮房钥匙", 4)
    for wanted in ("不识字，靠绳结记数", "潮房钥匙", "陈书手奉命取走潮房钥匙", "一百一十八个结", "五月初4，潮房", "第4章末"):
        assert wanted in text


def test_older_events_are_listed_only_when_related():
    rows = [{"time": f"初{number}", "event": f"第{number}天修塘", "chapter_number": number} for number in range(1, 9)]
    project = _project(8, timeline=[*rows, {"time": "旧", "event": "钟四娘按下手印", "chapter_number": 1}])
    text = render_events(project, "钟四娘再按一次手印", 8, 4000)
    assert "钟四娘按下手印" in text and "第8天修塘" in text and text.index("手印") < text.index("第8天")
    assert "手印" not in render_events(project, "豆子点灯", 8, 4000)


def test_conflict_needs_both_quotes_and_a_usable_rewrite():
    plan, settled = _plan(), "- 第3章｜五月初三夜：陈书手奉命取走潮房钥匙"
    rows = plan_rows(plan)
    good = {"code": "[goal]", "quote": "潮房钥匙交给陈书手", "fact": "陈书手奉命取走潮房钥匙", "rewrite": "宋九向陈书手讨回进潮房的机会"}
    bad = [
        {**good, "code": "scene9.want"},
        {**good, "quote": "他把银子还给廖三"},
        {**good, "fact": "知府下令封了塘门"},
        {**good, "rewrite": "宋九" * 60},
        {**good, "rewrite": plan["goal"]},
    ]
    assert accepted_conflicts({"conflicts": bad}, rows, settled) == []
    accepted = accepted_conflicts({"conflicts": [good, good]}, rows, settled)
    assert len(accepted) == 1 and accepted[0]["before"] == plan["goal"] and accepted[0]["label"] == "目标"
    assert accepted_conflicts({"conflicts": "无"}, rows, settled) == [] and accepted_conflicts(None, rows, settled) == []


def test_small_slips_of_form_do_not_lose_a_correction():
    rows = [
        ("12.scene", "第12章现场", "望潮台，崔守拙敲鼓时左眼一阵发黑"),
        ("12.event", "第12章事件（六月初五）", "崔守拙硬撑着敲完，豆子跑上去扶他；宋九从豆子口中问出夜里挂灯的规矩"),
        ("13.event", "第13章事件", "崔守拙敲鼓时左眼一阵发黑，又停了一回"),
    ]
    settled = "崔守拙：六十四岁，左眼瞎。宋九早就知道夜里挂灯的规矩"
    eye = {"code": "12", "quote": "敲鼓时左眼一阵发黑", "fact": "六十四岁，左眼瞎", "rewrite": "第12章现场：望潮台，崔守拙敲鼓时右眼一阵发黑"}
    # The code lost its field and the rewrite kept the label: the quote still finds the line.
    accepted = accepted_conflicts({"conflicts": [eye]}, rows, settled)
    assert [(item["code"], item["after"]) for item in accepted] == [("12.scene", "望潮台，崔守拙敲鼓时右眼一阵发黑")]
    assert accepted_conflicts({"conflicts": [{**eye, "code": "12.event"}]}, rows, settled)[0]["code"] == "12.scene"
    assert accepted_conflicts({"conflicts": [{**eye, "code": "14"}, {**eye, "code": "那一章"}]}, rows, settled) == []
    # Only the quoted half was rewritten: the other half stays in the line.
    half = {
        "code": "12.event", "quote": "宋九从豆子口中问出夜里挂灯的规矩", "fact": "宋九早就知道夜里挂灯的规矩",
        "rewrite": "第12章事件（六月初五）：宋九从豆子口中问出右眼的事。",
    }
    accepted = accepted_conflicts({"conflicts": [half]}, rows, settled)
    assert accepted[0]["after"] == "崔守拙硬撑着敲完，豆子跑上去扶他；宋九从豆子口中问出右眼的事"
    whole = {**half, "rewrite": "崔守拙敲到一半停了手，豆子跑上去扶他；宋九这才看出他右眼也不行了"}
    assert accepted_conflicts({"conflicts": [whole]}, rows, settled)[0]["after"] == whole["rewrite"]
    for shown in ("（六月初五）", "六月初五：", "(六月初五)："):  # the date stands next to the line, not in it
        assert accepted_conflicts({"conflicts": [{**whole, "rewrite": shown + whole["rewrite"]}]}, rows, settled)[0]["after"] == whole["rewrite"]
    dated = {**whole, "rewrite": "六月初五那天" + whole["rewrite"]}
    assert accepted_conflicts({"conflicts": [dated]}, rows, settled)[0]["after"] == dated["rewrite"]


def test_the_bracket_a_line_is_shown_with_does_not_lose_its_correction():
    """Every fifth rewrite of one plan began with it, and seven complaints were made of nothing else."""
    bound = "七月初八，宋九从纸茬（装订线上的）认出三页，韩敬斋来查历"
    label = f"第12章事件（定波七年七月初八；这一章必须写成：{bound}）"
    line, better = "宋九对着纸茬认出三页，韩敬斋来查历，翻了翻就走", "宋九对着纸茬认出三页，韩敬斋来查历，翻到那一叠废纸，问是谁写的"
    rows, settled = [("12.scene", "第12章现场", "潮房"), ("12.event", label, line)], "韩敬斋做事仔细，见纸必问是谁写的"
    good = {"code": "12.event", "quote": "翻了翻就走", "fact": "见纸必问是谁写的", "rewrite": better}
    shown = (
        f"{label}：", f"（定波七年七月初八；这一章必须写成：{bound}）：", f"（{bound}）：", f"第12章要发生的事（定波七年七月初八）：{label}：",
        f"定波七年七月初八；这一章必须写成：{bound}）：",  # without the sign that opens it: this one stood in the plan of a volume
        "定波七年七月初八，", "七月初八，", "",
    )
    for front in shown:
        accepted, = accepted_conflicts({"conflicts": [{**good, "rewrite": front + better}]}, rows, settled)
        assert accepted["after"] == better, front
    aside = f"（{'他心里明白这话不能说'}）：{better}"
    assert accepted_conflicts({"conflicts": [{**good, "rewrite": aside}]}, rows, settled)[0]["after"] == aside, "a bracket of his own is his"
    dated = [("12.event", label, f"七月初八，{line}")]
    assert accepted_conflicts({"conflicts": [{**good, "rewrite": f"七月初八，{better}"}]}, dated, settled)[0]["after"] == f"七月初八，{better}"
    # What he quotes stands in the bracket: the whole line was written anew, or nothing was.
    quoted = {**good, "quote": "宋九从纸茬（装订线上的）认出三页"}
    accepted, = accepted_conflicts({"conflicts": [quoted]}, rows, settled)
    assert (accepted["code"], accepted["before"], accepted["after"]) == ("12.event", line, better)
    assert accepted_conflicts({"conflicts": [{**quoted, "rewrite": "崔守拙敲过鼓，下了望潮台"}]}, rows, settled) == []


def test_contradicting_lines_are_corrected_and_the_rest_stays():
    project, sent = _facts_project(), []

    async def completion(_settings, messages, **options):
        sent.append((messages[-1]["content"], options))
        fact = "陈书手奉命取走潮房钥匙"
        return {"conflicts": [
            {"code": "goal", "quote": "把潮房钥匙交给陈书手", "fact": fact, "rewrite": "宋九说服陈书手开门让他看水尺"},
            {"code": "scene1.want", "quote": "交出钥匙", "fact": fact, "rewrite": "让陈书手开门"},
            {"code": "ending_hook", "quote": "宋九离开潮房", "fact": "宋九不能再进潮房", "rewrite": "陈书手把门关上，宋九留在门外"},
        ]}, []

    plan = _plan()
    before = deepcopy(plan)
    fixed = asyncio.run(check_plan_facts(project, 4, plan, completion))
    assert plan == before, "the plan passed in is not changed"
    assert fixed["goal"] == "宋九说服陈书手开门让他看水尺" and fixed["scenes"][0]["want"] == "让陈书手开门"
    assert fixed["exit_state"] == fixed["ending_hook"] == "陈书手把门关上，宋九留在门外"
    assert fixed["scene_beats"][0].startswith("潮房——想要让陈书手开门")
    assert fixed["scenes"][1] == before["scenes"][1] and fixed["turning_point"] == before["turning_point"]
    assert route_changes(fixed)["goal"] == {"before": before["goal"], "after": fixed["goal"]}
    assert "[scene1.want] 第1场想要：交出钥匙" in sent[0][0] and "东西现在在哪" in sent[0][0]
    message, level = plan_facts_events(fixed["review"], 5)[0]
    assert "第 5 章写前核对" in message and "3 处" in message and level == "success"


def _page_plan() -> dict:
    """The page he shows her is named by its hour in two scenes, in the conflict, in the turning point and among the things."""
    plan = _plan(
        conflict="钟四娘不信，宋九翻出潮簿五月初五那页，逼她定夺", turning_point="她见他左手按在潮簿五月初五那页上",
        must_avoid=["不得提前说出五月初五那场大潮"], things=["潮簿：实测的潮时（“五月初五那页”写在它里面）"],
    )
    plan["scenes"][0] |= {"choice": "把潮簿翻到五月初五那页，念给她听", "outcome": "钟四娘看着那页不作声"}
    plan["scenes"][1] |= {"by": "见他左手按在潮簿五月初五那页上，认定他肯担责"}
    return plan


def _page_corrected(*codes: str, project: dict | None = None) -> dict:
    rewrites = {
        "scene1.choice": "把潮簿翻到五月初三那页，念给她听，口说大潮的日子", "scene2.by": "见他左手按在潮簿五月初三那页上，认定他肯担责",
    }

    async def completion(*_args, **_kwargs):
        return {"conflicts": [
            {"code": code, "quote": "潮簿翻到五月初五那页" if "choice" in code else "潮簿五月初五那页", "fact": "陈书手奉命取走潮房钥匙", "rewrite": rewrites[code]}
            for code in codes
        ]}, []

    return asyncio.run(check_plan_facts(project or _facts_project(), 4, _page_plan(), completion))


def test_what_no_scene_calls_by_its_old_hour_is_called_so_nowhere():
    """Both scenes had the right page; the conflict and the turning point sent the writer back to the other one."""
    fixed = _page_corrected("scene1.choice", "scene2.by")
    assert fixed["conflict"] == "钟四娘不信，宋九翻出潮簿五月初三那页，逼她定夺" and fixed["turning_point"] == "她见他左手按在潮簿五月初三那页上"
    assert fixed["things"] == ["潮簿：实测的潮时（“五月初三那页”写在它里面）"]
    assert fixed["must_avoid"] == ["不得提前说出五月初五那场大潮"], "another thing with that date in it"
    assert route_changes(fixed)["conflict"]["after"] == fixed["conflict"], "and the route is told"
    assert "4 处" in plan_facts_events(fixed["review"], 5)[0][0]


def test_an_hour_that_still_stands_in_a_scene_stays_where_it_is():
    half = _page_corrected("scene1.choice")
    assert half["conflict"] == _page_plan()["conflict"] and half["things"] == _page_plan()["things"], "he turns two pages, for all the program knows"
    project = _facts_project()
    project["chapters"][4]["route"]["author_locked"] = True
    locked = _page_corrected("scene1.choice", "scene2.by", project=project)
    assert locked["conflict"] == _page_plan()["conflict"] and route_changes(locked) == {}, "the author's own line"


@pytest.mark.parametrize("before, after", [
    ("念出官历上的未时三刻，叫她撤", "念出量到的午时初刻，叫她撤"),
    ("只知全页已誊未送", "只知全页还没有送"),
    ("翻到五月初五那页和五月初七那页", "翻到五月初三那页"),
])
def test_only_what_goes_by_its_hour_is_followed_through_the_plan(before, after):
    """What the calendar says and what the water does are two hours, and the plan needs both."""
    assert _renamed(_plan(), [{"code": "scene1.choice", "before": before, "after": after, "fact": "事实"}]) == {}


def test_the_plan_check_is_told_which_scene_misses_its_hour(monkeypatch):
    sent = []

    async def completion(_settings, messages, **_options):
        sent.append(messages[-1]["content"])
        return {"conflicts": []}, []

    asyncio.run(check_plan_facts(_facts_project(), 4, _plan(), completion))
    monkeypatch.setattr("app.planning.plan_facts.missed_hours", lambda *_args: ["第2场写在“入夜后”，碰不上"])
    asyncio.run(check_plan_facts(_facts_project(), 4, _plan(), completion))
    asyncio.run(check_plan_facts(_facts_project(), 0, _plan(), completion))
    block = "【钟点（程序照尺度表和设定算的）】\n第2场写在“入夜后”，碰不上"
    assert [block in text for text in sent] == [False, True, True], "in the first chapter as well"


def test_locked_route_lines_are_reported_but_not_changed():
    project = _facts_project()
    project["chapters"][4]["route"]["author_locked"] = True

    async def completion(*_args, **_kwargs):
        fact = "陈书手奉命取走潮房钥匙"
        return {"conflicts": [
            {"code": "goal", "quote": "潮房钥匙交给陈书手", "fact": fact, "rewrite": "宋九说服陈书手开门"},
            {"code": "scene1.want", "quote": "交出钥匙", "fact": fact, "rewrite": "让陈书手开门"},
        ]}, []

    fixed = asyncio.run(check_plan_facts(project, 4, _plan(), completion))
    assert fixed["goal"] == _plan()["goal"] and fixed["scenes"][0]["want"] == "让陈书手开门"
    assert [item["code"] for item in fixed["review"]["facts_locked"]] == ["goal"] and route_changes(fixed) == {}
    assert any(level == "warning" and "你锁定的路线" in text for text, level in plan_facts_events(fixed["review"], 5))


def test_plan_check_never_stops_a_chapter():
    async def broken(*_args, **_kwargs):
        raise ValueError("模型没有返回 JSON")

    plan = _plan(review={"revised": False, "findings": []})
    kept = asyncio.run(check_plan_facts(_facts_project(), 4, plan, broken))
    assert kept["goal"] == plan["goal"] and "没有返回" in kept["review"]["facts_error"]
    assert "没有完成" in plan_facts_events(kept["review"], 5)[0][0]
    # Nothing happened before the first chapter.
    assert asyncio.run(check_plan_facts(_facts_project(), 0, plan, broken)) is plan


# -- how chapters move ------------------------------------------------------

def test_kind_of_a_chapter_does_not_depend_on_its_wording():
    project = _project(5)
    for chapter in project["chapters"][:5]:
        chapter["settlement"]["moves"] = {"kind": "查阅文书账目", "means": "翻册逐行往下看"}
    assert overused_means(project, 5) == {"查阅文书账目": [1, 2, 3, 4, 5]}
    assert normalize_moves({"kind": "别的", "means": "求人"}) == {"means": "求人"}
    assert move_kind("主要是动手做成") == "动手做成"
    assert plan_means({"means_kind": "谈心交底"}, "两人在灯下核对") == {"谈心交底"}
    # Naming another kind does not hide a chapter full of paperwork.
    assert "查阅文书账目" in plan_means({"means_kind": "谈心交底"}, "核对账册，翻抄本，比照旧簿")
    scenes = [{"place": "库房", "want": "a", "obstacle": "b", "choice": "求库吏放行", "outcome": "门开了"},
              {"place": "河边", "want": "a", "obstacle": "b", "choice": "下水救人", "outcome": "人活了"}]
    plan = {"goal": "g", "key_choice": "k", "scenes": scenes, "means_kind": "查阅文书账目"}
    assert "手段重复" in {item["kind"] for item in review_plan(project, 5, plan, 1200)}
    assert "手段重复" not in {item["kind"] for item in review_plan(project, 5, {**plan, "means_kind": "救人照料"}, 1200)}


# -- reader anchors ---------------------------------------------------------

def _anchored(count: int = 5) -> dict:
    project = _project(count)
    project["planning"]["master"]["reader_anchors"] = [
        {"text": "宋九其实是水文观测员孟川", "words": ["孟川", "潮位站", "宋九"]},
        {"text": "八月十八的大潮会冲垮石塘", "words": ["八月十八"]},
        {"text": "他欠着廖三的债", "words": ["廖三"]},
    ]
    return project


def test_anchor_is_quiet_when_the_page_forgot_it():
    project = _anchored()
    assert quiet_anchors(project, 0) == []
    project["chapters"][1]["content"] += "孟川想起潮位站的灯。"
    project["chapters"][3]["content"] += "离八月十八还有三个月。"
    quiet = quiet_anchors(project, 5)
    assert [(item["text"][:2], item["last_chapter"]) for item in quiet] == [("他欠", 0), ("宋九", 2)]
    assert "正文还没写到过" in render_quiet_anchors(project, 5) and "第2章以后没再提" in render_quiet_anchors(project, 5)
    assert len(reminders(project, 5)) == 2


def test_reminders_reach_the_contract_without_becoming_tasks():
    chapter = {"plan": {"goal": "看水", "reminders": ["他欠着廖三的债"]}, "route": {}}
    assert [item["kind"] for item in build_contract(chapter)["tasks"]] == ["目标"]
    text = render_contract(chapter)
    assert "他欠着廖三的债" in text and "没写到不算缺失" in text


# -- second look ------------------------------------------------------------

BLOCKS = {
    "route": "C1 目标：宋九把钥匙交给陈书手", "facts": "- 第2章：潮房钥匙一直在宋九手里",
    "characters": "【钟四娘】段长\n设定（不可改写）：不识字，靠绳结记数。",
}


def _issue(number: int, **extra) -> dict:
    return {"issue_id": f"I{number}", "checker": "facts", "category": "事实细节", "severity": "high",
            "message": "钥匙归属矛盾", "suggestion": "改正", "evidence_ids": ["P2-S1"],
            "authority_evidence": "潮房钥匙一直在宋九手里", "transition": "无", **extra}


def _look(issues: list[dict], results, **options) -> tuple[dict, list]:
    calls = []

    async def completion(settings, messages, **_kwargs):
        calls.append((settings, messages))
        if isinstance(results, Exception):
            raise results
        return {"results": results}, []

    outcome = asyncio.run(second_look(
        {}, issues, BLOCKS, number_draft(DRAFT), draft=DRAFT, system="审校", completion=completion, **options))
    return outcome, calls


def test_second_look_dismisses_kept_and_unanswered_findings():
    outcome, calls = _look([_issue(1), _issue(2), _issue(3, severity="low"), _issue(4)], [
        {"id": "I1", "verdict": "reject", "check": "正文写了当面交接"},
        {"id": "[i2]", "verdict": "keep", "check": "对不上", "authority": "潮房钥匙一直在宋九手里"},
    ])
    assert [item["issue_id"] for item in outcome["kept"]] == ["I2", "I3", "I4"]
    assert outcome["kept"][0]["second_look"] == CONFIRMED and "second_look" not in outcome["kept"][2]
    assert outcome["dismissed"][0]["reason"] == "正文写了当面交接" and outcome["calls"] == 1
    prompt = calls[0][1][-1]["content"]
    assert "P2-S1「他把铜钥匙交给陈书手。」" in prompt and "潮房钥匙一直在宋九手里" in prompt and "[I3]" not in prompt
    assert calls[0][0]["_critic_budget"] == "second_look"


def test_a_gap_that_several_have_stumbled_over_is_mended_even_when_it_is_no_contradiction():
    """He wrote on the sheet on the stone, and two lines later took it out of his sleeve: 中间只是未写收起，读完接得上."""
    left_out = {"verdict": "reject", "check": "中间只是未写收起，读完接得上"}
    two = _issue(1, severity="medium", also_found_by=["和前两章接不接"])
    outcome, _calls = _look([two, _issue(2, severity="medium"), _issue(3, also_found_by=["校读"])], [
        {"id": "I1", **left_out}, {"id": "I2", **left_out}, {"id": "I3", "verdict": "reject", "check": "说的是另一把钥匙"},
    ])
    (kept,) = outcome["kept"]
    assert kept["issue_id"] == "I1" and (kept["severity"], kept["original_severity"]) == ("low", "medium") and "补半句" in kept["second_look_note"]
    assert [item["issue_id"] for item in outcome["dismissed"]] == ["I2", "I3"]


def test_contradiction_confirmed_without_any_source_is_left_to_the_author():
    nowhere = {"id": "I1", "verdict": "keep", "authority": "知府昨日已经罢官"}
    outcome, _calls = _look([_issue(1, authority_evidence="钥匙上月就交给了知府的师爷")], [nowhere])
    assert outcome["kept"][0]["severity"] == "medium" and outcome["kept"][0]["needs_review"]
    # “正文只写他进了门，没有写钥匙” is a reason; the line the finding itself was held against is still there.
    [kept] = _look([_issue(1)], [nowhere])[0]["kept"]
    assert kept["severity"] == "high" and not kept.get("needs_review") and kept["authority_evidence"] == "潮房钥匙一直在宋九手里"
    # A point-of-view slip has no authority line to quote.
    outcome, _calls = _look([_issue(1, checker="pov")], [{"id": "I1", "verdict": "keep"}])
    assert outcome["kept"][0]["severity"] == "high"


def test_two_facts_cited_in_one_line_are_a_ground():
    """一支线香燃半个时辰，合四刻；六月初三涨潮未时七刻: true, both of it, and in no source as one line.

    Confirmed by a second reader, it was laid aside for the author, and the
    chapter went out with the fault in it.
    """
    both = {"id": "I1", "verdict": "keep", "check": "对不上", "authority": "“不识字，靠绳结记数”；潮房钥匙一直在宋九手里。"}
    [kept] = _look([_issue(1, authority_evidence="钥匙上月就交给了知府的师爷")], [both])[0]["kept"]
    assert not kept.get("needs_review") and kept["authority_evidence"] == "不识字，靠绳结记数；潮房钥匙一直在宋九手里"
    # Half of it is made up: the half that is there will do.  A whole line of the finding goes before that.
    half = {**both, "authority": "知府昨日已经罢官；潮房钥匙一直在宋九手里"}
    [kept] = _look([_issue(1, authority_evidence="钥匙上月就交给了知府的师爷")], [half])[0]["kept"]
    assert not kept.get("needs_review") and kept["authority_evidence"] == "潮房钥匙一直在宋九手里"
    [kept] = _look([_issue(1, authority_evidence="不识字，靠绳结记数")], [half])[0]["kept"]
    assert kept["authority_evidence"] == "不识字，靠绳结记数"
    # Whoever judges it is shown both lines.
    _outcome, calls = _look([_issue(1, message="两处", authority_evidence="不识字，靠绳结记数；潮房钥匙一直在宋九手里")], [both])
    shown = calls[0][1][-1]["content"].partition("资料原文：")[2]
    assert "第2章：潮房钥匙一直在宋九手里" in shown and "设定（不可改写）：不识字，靠绳结记数。" in shown


def test_what_was_for_the_author_to_look_at_does_not_turn_into_a_proven_fault():
    remembered = _memory_issue(DRAFT, {**_issue(1), "needs_review": True})
    carried = carry_prior_issue(remembered, {"status": "unresolved", "evidence_ids": ["P2-S1"]}, DRAFT, ["P2-S1"])
    assert carried["needs_review"] is True and "needs_review" not in _memory_issue(DRAFT, _issue(1))


def test_what_turns_the_ground_of_the_book_around_is_never_a_medium_finding(monkeypatch):
    monkeypatch.setitem(BLOCKS, "grounds", "- 真正的大潮比官历早一个多时辰（写反的样子：大潮比官历晚）")
    keep = {"id": "I1", "verdict": "keep", "check": "写成了晚", "authority": "真正的大潮比官历早一个多时辰"}
    outcome, _calls = _look([_issue(1, severity="medium")], [keep])
    assert outcome["kept"][0]["severity"] == "high" and outcome["kept"][0]["original_severity"] == "medium"
    outcome, _calls = _look([_issue(1, severity="medium")], [{**keep, "authority": "潮房钥匙一直在宋九手里"}])
    assert outcome["kept"][0]["severity"] == "medium"


def test_second_look_is_skipped_or_harmless():
    outcome, calls = _look([_issue(1, severity="low"), _issue(2, second_look=CONFIRMED)], [])
    assert len(outcome["kept"]) == 2 and calls == []
    outcome, _calls = _look([_issue(1)], ValueError("模型输出不是 JSON"))
    assert len(outcome["kept"]) == 1 and "复判未完成" in outcome["warnings"][0]


def _appeal(answer, base_url: str = "https://api.example.com/v1") -> tuple[dict, list]:
    """The first finding is withdrawn with an excuse, the second is kept; ``answer`` is what the third reader says to the excuse."""
    asked = []

    async def completion(settings, messages, **_kwargs):
        asked.append((settings["_critic_budget"], messages[-1]["content"]))
        if len(asked) == 1:
            return {"results": [
                {"id": "I1", "verdict": "reject", "check": "可以指另一把钥匙"},
                {"id": "I2", "verdict": "keep", "check": "对不上", "authority": "潮房钥匙一直在宋九手里"},
            ]}, []
        if isinstance(answer, Exception):
            raise answer
        return {"results": answer}, []

    outcome = asyncio.run(second_look(
        {"base_url": base_url}, [_issue(1), _issue(2)], BLOCKS, number_draft(DRAFT), draft=DRAFT, system="审校", completion=completion,
    ))
    return outcome, asked


def test_an_excuse_is_judged_by_somebody_who_did_not_make_it():
    """Two readers had it that two nights in a row the water may come at the same hour, and a real mistake went into the book."""
    outcome, asked = _appeal([{"id": "[I1]", "verdict": "keep", "check": "全书只有一把", "authority": "潮房钥匙一直在宋九手里"}])
    assert [item["issue_id"] for item in outcome["kept"]] == ["I1", "I2"] and outcome["dismissed"] == [] and outcome["calls"] == 2
    assert outcome["kept"][0]["second_look"] == CONFIRMED and outcome["kept"][0]["second_look_note"] == "全书只有一把"
    label, prompt = asked[1]
    assert label == "appeal" and "撤回的理由：可以指另一把钥匙" in prompt and "撤回的复核" in prompt
    assert "[I2]" not in prompt and "撤回的理由：" not in asked[0][1], "only what was withdrawn, and only the third reader sees why"


def test_what_is_confirmed_goes_on_in_the_words_it_was_confirmed_in():
    """第一行那个李阿六 stood against 第三行，李阿六; the finding guessed that he belonged below the eighth, and in the end he was moved there."""
    guess = _issue(1, message="钥匙一处在宋九手里一处在陈书手手里，照理应在柜上", suggestion="改成一直挂在柜上")
    keep = {"id": "I1", "verdict": "keep", "check": "第二句说钥匙在陈书手那里，和前文不能同时成立", "authority": "潮房钥匙一直在宋九手里", "fix": "第二句改成宋九从自己腰上解下钥匙"}
    outcome, calls = _look([guess], [keep])
    found = outcome["kept"][0]
    assert found["suggestion"] == keep["fix"] and found["second_look_note"] == keep["check"] and "判 keep 的再写 fix" in calls[0][1][-1]["content"]
    audit = {"issues": [{**found, "evidence_verified": True}], "local_checks": {"issues": []}}
    asked = edit_messages("钥匙", DRAFT, findings_to_mend(DRAFT, audit))[-1]["content"]
    assert f"复判认定：{keep['check']}" in asked and f"建议：{keep['fix']}" in asked and "挂在柜上" not in asked
    checked = verification_messages([_memory_issue(DRAFT, found)], number_draft(DRAFT))[-1]["content"]
    assert f"复判认定：{keep['check']}；建议：{keep['fix']}" in checked and "只看它认定的那一处改好了没有" in checked
    outcome, _calls = _look([guess], [{**keep, "fix": ""}])
    assert outcome["kept"][0]["suggestion"] == "改成一直挂在柜上", "without anything better the first advice stands"


@pytest.mark.parametrize("cited", ["第2章：潮房钥匙一直……在宋九手里。", "F7：潮房钥匙一直在宋九手里", "“潮房钥匙一直在宋九手里”"])
def test_a_quotation_that_says_where_it_is_from_is_still_one(cited):
    """第19章：第三行，李阿……李阿六 was not found on any page, so the last mistake of a chapter was left for the author to look at."""
    outcome, _calls = _look([_issue(1, checker="near", authority_evidence=cited)], [{"id": "I1", "verdict": "keep", "check": "对不上", "authority": cited}])
    assert "潮房钥匙一直" in outcome["kept"][0]["authority_evidence"] and "needs_review" not in outcome["kept"][0]


def test_notes_taken_after_a_chapter_do_not_outweigh_its_pages():
    """The notes said 初三改用线香, the pages that he had burnt them for weeks, and who saw it was told that the notes say so."""
    blocks = {
        "facts": "- 第2章：潮房钥匙初三起改由宋九收着", "near": "昨夜他把潮房钥匙挂回陈书手腰上。", "rules": "- 潮房钥匙只有一把",
    }
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return {"results": [{"id": "I1", "verdict": "reject", "check": "资料里就是这样记的"}]}, []

    finding = _issue(1, message="潮房钥匙初三起并没有改由宋九收着", authority_evidence="昨夜他把潮房钥匙挂回陈书手腰上")
    asyncio.run(second_look(
        {"base_url": "https://api.example.com/v1"}, [finding], blocks, number_draft(DRAFT), draft=DRAFT, system="审校", completion=completion))
    for prompt in asked:
        assert "（书里原话）昨夜他把潮房钥匙挂回陈书手腰上" in prompt and "（后来记的）第2章：潮房钥匙初三起改由宋九收着" in prompt
        assert "｜潮房钥匙只有一把" in prompt, "a rule of the book is neither"
    assert "以书里原话为准" in asked[0] and "笔记是写完以后归纳的，会记错" in asked[1]


def test_whoever_judges_an_hour_gets_the_hours_counted():
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return {"results": [{"id": "I1", "verdict": "keep", "check": "对不上"}]}, []

    finding = _issue(1, message="香未时初刻点上，酉时初刻还没烧完")
    for issue in (finding, _issue(1)):
        asyncio.run(second_look({}, [issue], BLOCKS, number_draft(DRAFT), draft=DRAFT, system="审校", completion=completion))
    assert "钟点隔多久（程序算好的）：" in asked[0] and "\n  钟点隔多久（程序算好的）：" not in asked[1]


def test_what_everybody_knows_has_to_be_done_needs_no_rule():
    """“里头蜡烛没点”, and the lamp shone all the same: withdrawn twice, since no rule of the book says a lamp has to be lit."""
    _outcome, [(_first, second_look_prompt), (_second, appeal_prompt)] = _appeal([])
    assert "“规矩里没有写要这样做”“也许后来才做”" in second_look_prompt and "没有生火却端出热饭" in second_look_prompt
    assert "照常理人人都知道少了这一步事情就不成" in appeal_prompt


@pytest.mark.parametrize("answer", [[{"id": "I1", "verdict": "reject", "check": "正文写了两把"}], [], ValueError("模型输出不是 JSON")])
def test_a_withdrawal_stands_unless_somebody_says_otherwise(answer):
    outcome, _asked = _appeal(answer)
    assert [item["issue_id"] for item in outcome["kept"]] == ["I2"]
    assert outcome["dismissed"][0]["reason"] == "可以指另一把钥匙"
    assert bool(outcome["warnings"]) is isinstance(answer, Exception)


def test_a_local_model_is_asked_only_once():
    outcome, asked = _appeal([{"id": "I1", "verdict": "keep"}], "http://127.0.0.1:1234/v1")
    assert len(asked) == 1 and outcome["calls"] == 1 and len(outcome["dismissed"]) == 1


def test_audit_counts_only_what_survives_the_second_look():
    _last_runs.clear()

    async def completion(settings, messages, **_kwargs):
        if settings.get("_critic_budget") == "second_look":
            return {"results": [{"id": "I1", "verdict": "reject", "check": "当面交接，写清楚了"}]}, []
        if "本轮只负责：事实细节" in messages[-1]["content"]:
            return {"issues": [{key: value for key, value in _issue(1).items() if key != "issue_id"}]}, []
        return {"issues": []}, []

    async def run(recheck: bool) -> dict:
        result, _warnings = await run_focused_critics(
            {}, BLOCKS, number_draft(DRAFT), completion=completion, draft=DRAFT, recheck=recheck)
        return result

    assert asyncio.run(run(False))["verdict"] == "revise"
    result = asyncio.run(run(True))
    assert result["issues"] == [] and result["verdict"] == "pass" and result["dismissed_issues"][0]["issue_id"] == "I1"


def test_contradiction_keeps_its_authority_through_a_revision_check():
    remembered = _memory_issue(DRAFT, {**_issue(1), "second_look": CONFIRMED})
    carried = carry_prior_issue(remembered, {"status": "unresolved", "evidence_ids": ["P2-S1"]}, DRAFT, ["P2-S1"])
    assert carried["authority_evidence"] == "潮房钥匙一直在宋九手里" and carried["second_look"] == CONFIRMED


# -- contradictions in a chapter that passes --------------------------------

def _audit(*issues: dict, score: int = 90) -> dict:
    return {"score": score, "verdict": "pass", "issues": list(issues), "local_checks": {"issues": []}}


def _found(number: int = 1, **extra) -> dict:
    return _issue(number, severity="medium", evidence_verified=True, evidence=[{"quote": "他把铜钥匙交给陈书手。", "start": 12}], **extra)


def test_only_quoted_contradictions_are_corrected_after_passing():
    keep = [_found(1)]
    skip = [_found(2, needs_review=True), _found(3, checker="pov"), _found(4, authority_evidence=""),
            {**_found(5), "evidence_verified": False}, {**_found(6), "severity": "low"}]
    assert [item["issue_id"] for item in accepted_contradictions(_audit(*keep, *skip))] == ["I1"]


@pytest.mark.parametrize(("after", "expected"), [
    (_audit(), "新稿"),                                  # corrected
    (_audit(_found(1)), "旧稿"),                         # still wrong
    (_audit(score=60), "旧稿"),                          # corrected but no longer passes
])
def test_corrected_draft_counts_only_when_it_is_better(after, expected):
    best = {"draft": "旧稿", "audit": _audit(_found(1)), "contract": {"passed": True}}

    async def mend(_text, found):
        assert [item["issue_id"] for item in found["issues"]] == ["I1"]
        return ChapterEdit("新稿", 1)

    async def read(text):
        return {"draft": text, "audit": after, "contract": {"passed": True}}

    chosen, corrected, left = asyncio.run(correct_in_place(best, 80, mend=mend, read=read))
    assert chosen["draft"] == expected
    text, level = correction_event(3, corrected, left)
    assert ("又改好了 1 处" in text and level == "success") if expected == "新稿" else (not corrected and level == "warning")


def test_clean_chapter_costs_no_extra_call():
    async def never(*_args):
        raise AssertionError("no call expected")

    best = {"draft": "稿", "audit": _audit(), "contract": {"passed": True}}
    assert asyncio.run(correct_in_place(best, 80, mend=never, read=never)) == (best, [], [])


# -- worn gestures ----------------------------------------------------------

def test_worn_gestures_and_silences_are_named_with_their_counts():
    project = _project(3)
    for chapter in project["chapters"][:3]:
        chapter["content"] = "他用左手拿起笔，写了一行字，又放下。对面的人没答，天慢慢黑了下来，远处有人在喊潮。" * 12
    worn, silences = worn_words(project, 3)
    assert worn == [("左手", 36)] and silences == 36
    note = worn_words_note(project, 3)
    assert "“左手”36次" in note and "36 次" in note
    assert "动作词" not in worn_words_note(_project(3), 3) and "代替反应" not in worn_words_note(_project(3), 3)
    # What somebody does not do is counted however it is put; 没动静 is something else.
    for chapter in project["chapters"][:3]:
        chapter["content"] = "他把灯放下。她没动。台上没动静，他没回头，也没搭话，风把灯吹得一晃一晃，天慢慢黑了下来。" * 12
    assert worn_words(project, 3) == ([], 108)


def test_the_scenes_of_one_chapter_count_their_silences_too():
    """Ten people in one chapter did not look up, did not move, did not answer; the chapter before had been in measure."""
    quiet = "她没抬头。灯晃了晃，他没动。“你没答我。”她把灯绳绕在手上。"
    scenes = [{"choice": f"他走第{number}步", "outcome": f"到了第{number}处"} for number in (1, 2, 3)]
    assert silences_so_far(quiet) == "" and "已经有 4 处" in silences_so_far(quiet * 2), "what is said aloud does not count"
    assert "只留最要紧的一处" in scene_instruction("写这一章。", scenes, 3, quiet * 2)
    assert "代替反应" not in scene_instruction("写这一章。", scenes, 2, quiet)


def test_not_every_chapter_stops_on_an_entry_in_somebodys_notebook():
    """A guard wrote one line on his slip and sat down again, four chapters running."""
    entry = "豆子数到四十一，吹了一声口哨。" * 20 + "塘丁在窄条上添了一行，坐回原处。"
    for text in (entry, "他把纸摊开。笔尖在纸上落定，人往正闸那头跑。", "册子翻到廿九，左手落两个字：未量。", "写完把窄条卷起，塞进襟里。"):
        assert ends_on_an_entry(text), text
    for text in ("", "他把册子塞回衣里，往闸口走。", entry + "他站了很久，水退下去，露出一截石头。" * 12, "“我记下了一笔，写在册上。”他说完就走。", "她把绳头掖进腰里，写着字的那张没有要。"):
        assert not ends_on_an_entry(text), text
    project = _project(5)
    for chapter, text in zip(project["chapters"], (entry, "他走了。", entry, entry, "")):
        chapter["content"] = text
    assert another_end(project, 4, "", True).startswith("第3、4章都停在有人提笔写一行上，这一场的末了换一样")
    assert another_end(project, 4, "她走了。", False) == "", "in the middle of a chapter nobody shuts the book"
    assert another_end(project, 4, entry, False).startswith("上一场就停在有人提笔写一行上")
    assert another_end(project, 2, "", True) == "", "once is no habit"
    assert another_end(project, 1, "", True) == another_end(project, 0, "", True) == ""


def test_movements_that_only_fill_a_pause_are_counted_outside_speech():
    project = _project(3)
    for chapter in project["chapters"][:3]:
        chapter["content"] = "他顿了一下，把门推开，外面的雨已经停了，巷子里没有人走动。“你看了一眼就知道？”她应了一声，转身去取灯。" * 6
    assert light_touches(project, 3) == (36, ["顿了一下", "应了一声"])
    assert "垫场的小动作写了 36 次，比如“顿了一下”“应了一声”" in worn_words_note(project, 3)
    project["chapters"][0]["content"] = project["chapters"][1]["content"] = "他把门推开，外面的雨已经停了，巷子里没有人走动。" * 120
    assert light_touches(project, 3) == (0, [])


DEBATE = "辩题：撤不撤人\n对手最强论点1：历书由京城颁下，地方只许照抄\n对手最强论点2：陈书手右手两指断了，左手字歪；实测误差还有两刻未归零\n主角论点：连测十五日"
DISPUTE = "“历书只许照抄。”通判说。\n\n他把右手垂在身侧，两指还弯不了，左手的字歪着。\n\n“香尽就到。”"


def _dispute(draft: str, verdict: str = "reject"):
    finding = _issue(
        1, checker="debate", message="断指、字歪、误差两刻没有人拿来压他", authority_evidence="对手最强论点2：陈书手右手两指断了，左手字歪；实测误差还有两刻未归零",
        evidence_ids=["P1-S1"],
    )

    async def completion(_settings, _messages, **_options):
        return {"results": [{"id": "I1", "verdict": verdict, "check": "断指见P2"}]}, []

    return asyncio.run(second_look(
        {}, [finding], {**BLOCKS, "debate": DEBATE}, number_draft(draft), draft=draft, system="审校", completion=completion))


def test_an_argument_nobody_speaks_out_is_not_excused_by_what_the_narrator_says():
    assert left_unsaid(DEBATE, DISPUTE) == ["陈书手右手两指断了，左手字歪；实测误差还有两刻未归零"]
    outcome = _dispute(DISPUTE)
    kept = outcome["kept"][0]
    assert outcome["calls"] == 0 and not outcome["dismissed"] and kept["second_look"] == CONFIRMED and "没有一个人把这一条说出口" in kept["second_look_note"]


def test_two_people_saying_half_of_it_each_have_not_said_it():
    halves = "“差两刻，照报。”孟川说。\n\n“还没归零。”塘丁说。\n\n“实测的事，回头再说。”"
    assert left_unsaid(DEBATE, halves)[-1].startswith("陈书手右手两指断了")
    assert left_unsaid(DEBATE, halves + "\n\n“你实测的误差，”通判说，“还有两刻。”") == ["历书由京城颁下，地方只许照抄"], "in one breath, whatever he does between the words"


def test_whoever_judges_a_missing_argument_is_not_asked_for_a_contradiction():
    seen = []

    async def completion(_settings, messages, **_options):
        seen.append(messages[-1]["content"])
        return {"results": [{"id": "I1", "verdict": "keep", "authority": "历书由京城颁下", "check": "没有人说"}]}, []

    def look(blocks: dict) -> None:
        asyncio.run(second_look({}, [_issue(1, message="他没有动手")], blocks, number_draft(DISPUTE), draft=DISPUTE, system="审校", completion=completion))

    look({**BLOCKS, "debate": DEBATE})
    look(BLOCKS)
    assert MISSING_ARGUMENT in seen[0] and MISSING_ARGUMENT not in seen[1]
    merged = _issue(1, checker="merged", message="对手未提误差两刻未归零、右手两指断了这一软肋", authority_evidence="对手最强论点2", evidence_ids=["P1-S1"])
    kept = asyncio.run(second_look({}, [merged], {**BLOCKS, "debate": DEBATE}, number_draft(DISPUTE), draft=DISPUTE, system="审校", completion=completion))["kept"][0]
    assert kept["second_look"] == CONFIRMED and len(seen) == 2, "whichever of the critics has found it"


def test_an_argument_that_was_brought_up_is_judged_like_any_other():
    said = DISPUTE.replace("“香尽就到。”", "“他右手两指断了，字都写歪。”通判说。")
    assert left_unsaid(DEBATE, said) == []
    outcome = _dispute(said)
    assert outcome["calls"] == 1 and [item["issue_id"] for item in outcome["dismissed"]] == ["I1"]
