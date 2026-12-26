"""A plan tells its greatest danger early, brings off what its volumes promise, and lets every reveal move somebody."""
from __future__ import annotations

import asyncio

import pytest

from app.planning.beat_review import _hollow_duties
from app.planning.beats import volume_aims, volume_duties
from app.planning.causes import _check, absences
from app.planning.core_facts import THOUGHTS, greatest_danger, let_him_think, with_danger
from app.planning.doubts import beat_rows
from app.planning.milestones import GOAL_DUTY, tells_goal, unplaced_goals
from app.planning.read_through import Reading, read_routes, read_through
from app.planning.repeats import half_done, told_anew
from app.planning.validation import character_name_bigrams
from app.storage.schema.project import ensure_project_defaults
from app.story.core_facts import is_hidden, told_in

TIDE = {"line": "孟川拿旧潮簿一推，真正的大潮会早来一个多时辰", "wrong": "官历是准的", "secret": True}
PUSHER = {"line": "推宋九下望潮台的是闸官冯七", "wrong": "是韩敬斋", "secret": True}
GRUDGE = {"line": "崔守拙亲眼看见有人推宋九下台却不敢说", "wrong": "他没看见", "secret": True}
ANSWERS = [
    {"question": "是谁推宋九下望潮台", "truth": "闸官冯七怕他查缺页，把他推下去", "reveal": "", "reveal_chapter": 15},
    {"question": "崔守拙会开口吗", "truth": "真正的大潮会早来一个多时辰，崔守拙为它当众开口", "reveal": "", "reveal_chapter": 27},
]
GOAL = "宋九连续实测满十五天，推算出真正的大潮比官历早一个多时辰。查明缺了三页的旧潮簿在谁手里。"


def _project(**extra) -> dict:
    people = [("宋九", "他是六年前误报水位的孟川"), ("崔守拙", "亲眼看见有人推宋九下台，不敢说"), ("钟四娘", ""), ("豆子", "")]
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "production_spec": "宋九在潮房抄历。", "settings": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
        "characters": [{"id": name, "name": name, "role": "人物", "description": "", "secrets": secret} for name, secret in people],
        "planning": {
            "master": {"core_facts": [dict(TIDE), dict(PUSHER), dict(GRUDGE)], "mystery_answers": [dict(item) for item in ANSWERS]},
            "fixed_dates": [{"date": "定波七年五月初三", "event": "开头"}, {"date": "定波七年八月十八", "event": "大潮，祭潮大典"}],
            "volumes": [
                {"id": "v1", "number": 1, "title": "上", "chapter_start": 1, "chapter_end": 6, "chapters": [], "goal": GOAL,
                 "ending_state": "右手仍未痊愈。", "turning_points": ["豆子落水，宋九跳下去救人"], "character_arcs": ["钟四娘从不信到肯听他说水"]},
                {"id": "v2", "number": 2, "title": "下", "chapter_start": 7, "chapter_end": 30, "chapters": []},
            ],
        },
        **extra,
    })


# -- what the reader may know -------------------------------------------------

def test_a_fact_is_secret_only_when_a_mystery_or_somebody_keeps_it():
    project = _project()
    assert not is_hidden(project, TIDE, 1) and not is_hidden(project, TIDE, 0), "what the lead works out himself is no riddle"
    assert told_in(project, TIDE) == 0, "whether somebody will speak up is a choice, not an answer"
    assert is_hidden(project, PUSHER, 14) and not is_hidden(project, PUSHER, 15) and told_in(project, PUSHER) == 15
    assert is_hidden(project, GRUDGE, 0), "somebody else's own secret stays one"
    assert not is_hidden({**project, "characters": project["characters"][:1]}, GRUDGE, 0), "nobody is left who keeps it"
    lead = {"line": "宋九是六年前误报水位的孟川", "wrong": "", "secret": True}
    assert not is_hidden(project, lead, 1), "the lead's own secret is shared with the reader"
    project["planning"]["master"]["mystery_answers"] = []
    assert is_hidden(project, TIDE, 1), "without any answers yet nobody can tell"


def test_the_greatest_danger_is_told_reminded_of_and_not_banned():
    project = _project()
    assert greatest_danger(project) == (TIDE["line"], "真正的大潮会早来一个多时辰", "早")
    master = {**project["planning"]["master"], "reader_anchors": [{"text": "八月十八大潮，官历写未时三刻", "words": ["未时三刻"]}]}
    anchors = with_danger(project, master)
    assert anchors[0] == {"text": TIDE["line"], "words": ["一个多时辰"]} and anchors[1:] == master["reader_anchors"]
    assert with_danger(project, {**master, "reader_anchors": anchors}) == anchors, "once is enough"
    bans = [
        "不得提前写出大潮提前的推算", "不得让宋九当众说破大潮会早来", "不得提前写大潮当天的场面", "不得写豆子已经知道自己夜盲", "不得让大潮的早到成真。",
    ]
    freed = let_him_think(bans, project)
    assert [THOUGHTS in text for text in freed] == [True, False, False, False, True] and freed[4] == f"不得让大潮的早到成真{THOUGHTS}"
    assert let_him_think(freed, project) == freed
    # A danger only a mystery's answer holds is kept, and so is the ban.
    hidden = _project()
    hidden["planning"]["master"]["mystery_answers"].append(
        {"question": "真正的大潮是哪一刻", "truth": "孟川拿旧潮簿一推，真正的大潮会早来一个多时辰", "reveal": "", "reveal_chapter": 20}
    )
    assert greatest_danger(hidden) == ("", "", "") and let_him_think(bans, hidden) == bans
    assert with_danger(hidden, hidden["planning"]["master"]) == []


# -- what a volume promises ---------------------------------------------------

def test_a_goal_no_turning_point_mentions_is_handed_out_too():
    project = _project()
    volume = project["planning"]["volumes"][0]
    duties = volume_duties(project, volume)
    first, danger = [item["text"] for item in duties if item["kind"] == "R"]
    assert "六年前误报水位的孟川" in first and danger.endswith(TIDE["line"]) and "第1-3章" in danger
    goals = [item for item in duties if item["kind"] == "G"]
    assert [item["code"] for item in goals] == ["G1", "G2"] and all(item["text"].startswith(GOAL_DUTY) for item in goals)
    assert goals[0]["part"].startswith("宋九连续实测满十五天") and "右手仍未痊愈" not in "".join(item["text"] for item in goals)
    volume["turning_points"].append("宋九连续实测满十五天，推算出真正的大潮比官历早一个多时辰")
    assert [item["part"] for item in volume_duties(project, volume) if item["kind"] == "G"] == ["查明缺了三页的旧潮簿在谁手里"]
    assert not [item for item in volume_duties(project, project["planning"]["volumes"][1]) if item["kind"] in "RG"]
    assert volume_aims(volume) == f"目标：{GOAL}\n卷末状态：右手仍未痊愈。\n人物的变化：钟四娘从不信到肯听他说水"
    assert unplaced_goals({"goal": "他活着。"}, [], set()) == []
    ending = {"goal": GOAL, "ending_state": "宋九的实测满十五天，推算出大潮早一个多时辰，但那本凭据还只在他自己手里。"}
    assert unplaced_goals(ending, [], character_name_bigrams(project)) == GOAL.rstrip("。").split("。"), "the last state says it again"


def test_a_chapter_that_takes_a_goal_on_has_to_tell_it():
    names = character_name_bigrams(_project())
    goal = "宋九连续实测满十五天，推算出真正的大潮比官历早一个多时辰"
    assert tells_goal("第十五天的潮时记完，连续实测满了十五天", goal, names) and not tells_goal("廖三上门讨债", goal, names)
    assert tells_goal("崔守拙拿四十年的鼓点一条条对过，当场信了他", "必须让至少一个人看见并相信这份读数", names), "no amount to look for"
    duties = [
        {"code": "R2", "kind": "R", "text": "", "part": ""}, {"code": "G1", "kind": "G", "text": "", "part": goal},
    ]
    beats = [
        {"number": 2, "event": "他把手上的伤藏进袖子", "covers": []}, {"number": 4, "event": "他说出大潮会早到", "covers": ["R2"]},
        {"number": 5, "event": "廖三上门讨债", "covers": ["G1"]},
    ]
    late, hollow = _hollow_duties(beats, duties, names)
    assert late.startswith("R2 排到了第 4 章") and "第 5 章的 covers 写了 G1，event 里却没有写到它：宋九连续实测满十五天" in hollow
    beats[0]["covers"], beats[2]["event"] = ["R2"], "连续实测满十五天，他算出大潮要早一个多时辰"
    assert _hollow_duties(beats, duties, names) == []


# -- what comes of a chapter --------------------------------------------------

def _beats() -> list[dict]:
    events = [
        "钟四娘当众骂宋九是骗子", "宋九在滩地量水位", "冯七推人的事被当众说破", "廖三上门讨债", "豆子替韩敬斋送文书",
        "崔守拙把旧簿搬去晒", "裴让之查看闸口", "钟四娘带着盐户去开闸",
    ]
    return [
        {"number": number, "date": f"五月{'初初初初初初初初'[number - 1]}{'三四五六七八九十'[number - 1]}", "scene": "", "event": event,
         "method": "", "reader_learns": "", "covers": []}
        for number, event in enumerate(events, start=1)
    ]


def _links(**changed) -> dict:
    links = [{"number": number, "changed": "事情变了", "next": number + 1, "how": "接着去做"} for number in range(1, 9)]
    for number, following in changed.items():
        links[int(number[1:]) - 1]["next"] = following
    return {"links": links, "conflicts": []}


def test_who_is_gone_for_long_and_which_chapters_lead_nowhere():
    rows = beat_rows(_beats(), {})
    assert absences(rows, [["钟四娘", "四娘"], ["宋九"], ["豆子"]]) == ["钟四娘：第 1 章以后，到第 8 章才又出现"]
    check = _check(list(range(1, 9)))
    check(_links(n7=0, n8=0))  # the end of a volume may leave it to the next one
    with pytest.raises(ValueError, match="第 3 章后面没有人因为它做事"):
        check(_links(n3=0))
    with pytest.raises(ValueError, match="第 3 章后面没有人因为它做事"):
        check(_links(n3=2))
    check({**_links(n3=0), "conflicts": [{"code": "4.event"}]})
    with pytest.raises(ValueError, match="links 里没有第 2、3、4、5、6 章"):
        check({"links": [{"number": 1, "changed": "", "next": "2"}], "conflicts": []})


def _model(asked: list[tuple[str, str]], causes, traces=None):
    async def model(_settings, messages, **options):
        fields = options["schema"]["properties"]
        kind = next((name for name in ("pairs", "links", "traces") if name in fields), "clashes")
        asked.append((kind, messages[1]["content"]))
        if kind == "pairs":
            return {"pairs": []}, []
        if kind == "clashes":
            return {"checked": [], "conflicts": []}, []
        if kind == "traces":
            found = traces if traces and sum(name == "traces" for name, _text in asked) == 1 else []
            return {"traces": [{"what": "旧簿", "path": "第6章：在崔守拙手里", "broken": "无"}], "conflicts": found}, []
        if isinstance(causes, Exception):
            raise causes
        reply = causes if sum(name == "links" for name, _text in asked) == 1 else _links()
        options["validate"](reply)
        return reply, []
    return model


def _reading(**extra) -> Reading:
    return Reading(**{
        "what": "第 1 卷的节拍表", "rows": lambda rows: beat_rows(rows, {}), "faults": lambda rows: 0, "aims": "目标：开闸泄水", **extra,
    })


ACTED = "冯七连夜烧掉闸房的底账，被巡夜的差役撞见；廖三上门讨债"


def test_what_leads_nowhere_is_joined_to_somebody_who_acts():
    asked: list[tuple[str, str]] = []
    joined = {**_links(n3=0), "conflicts": [
        {"code": "4.event", "quote": "廖三上门讨债", "fact": "冯七推人的事被当众说破", "rewrite": ACTED},
        {"code": "5.event", "quote": "豆子替韩敬斋送文书", "fact": "没有这句话", "rewrite": "豆子不去了"},
    ]}
    # The other reader changes the same line; what holds the plot together goes first.
    other = [{"code": "4.event", "quote": "廖三上门讨债", "fact": "宋九在滩地量水位", "rewrite": "廖三没有来"}]
    fixed, notes = asyncio.run(read_through(_project(), _beats(), _reading(), _model(asked, joined, other)))
    assert fixed[3]["event"] == ACTED and fixed[4]["event"] == "豆子替韩敬斋送文书" and "改正 1 处" in notes[0]
    causes = next(text for kind, text in asked if kind == "links")
    assert "【这一卷要达到的目标】\n目标：开闸泄水" in causes and "钟四娘：第 1 章以后，到第 8 章才又出现" in causes
    second = [text for kind, text in asked if kind == "clashes"][1]
    assert "本来要改成“廖三没有来”，这一行刚好换了写法" in second, "it is asked again with the new line in view"


def test_the_question_of_consequences_is_put_only_to_a_sheet_and_may_fail():
    asked: list[tuple[str, str]] = []
    same, notes = asyncio.run(read_through(_project(), _beats(), _reading(aims=""), _model(asked, _links())))
    assert same == _beats() and notes == [] and "links" not in {kind for kind, _text in asked} and "traces" in {kind for kind, _text in asked}
    same, notes = asyncio.run(read_through(_project(), _beats(), _reading(), _model([], ValueError("超时"))))
    assert same == _beats() and notes == ["第 1 卷的节拍表没有查完因果，照原计划继续：超时"]


# -- a repeated chapter that keeps its people and its place ---------------------

BEFORE = {
    "scene": "望潮台四十一级木梯，夜里风大", "event": "豆子提灯上台数到三十九级踩空，宋九伸手拽住他，崔守拙说出孩子夜盲",
    "reader_learns": "豆子夜盲",
}
ANEW = {
    "scene": "望潮台四十一级木梯，木匠在换踏板", "event": "豆子蒙着眼替木匠报出哪一级松动，宋九照他说的画了一张台梯图，木匠当场换掉三块踏板",
}


def test_a_chapter_told_anew_may_keep_its_people_and_its_place():
    names = character_name_bigrams(_project())
    assert told_anew(BEFORE, ANEW, names) and not half_done(BEFORE, ANEW, names)
    assert not told_anew(BEFORE, {"event": "豆子提灯上台数到三十九级踩空，宋九一把拽住他，崔守拙说孩子夜盲"}, names)
    route = {
        "scene": BEFORE["scene"], "event": BEFORE["event"], "goal": "豆子提灯上台，在三十九级踩空", "conflict": "风大灯灭",
        "turning_point": "宋九伸手拽住他", "ending_hook": "崔守拙说出孩子夜盲",
    }
    assert half_done(route, {"goal": "木匠照豆子报的数换掉松动的踏板"}, names), "five lines would still tell of the fall"
    assert not half_done(route, {"goal": "木匠换踏板", "event": ANEW["event"], "turning_point": "画出台梯图", "scene": ANEW["scene"]}, names)
    assert not half_done(route, {"ending_hook": "灯又亮了"}, names) and not told_anew({}, {"title": "换名"}, names)


# -- a route tells the reader what its beat did ---------------------------------

def test_what_the_reader_learns_is_read_with_the_routes_and_stays_in_both():
    project = _project()
    volume = project["planning"]["volumes"][0]
    routes = [{
        "number": number, "title": f"第{number}日", "goal": f"做第{number}件事", "conflict": "没人信他", "turning_point": "水先到了",
        "ending_hook": "他记下一笔", "must_keep": ["右手伤着"], "must_avoid": ["不得提前写出大潮提前的推算"], "reader_learns": learns,
    } for number, learns in enumerate(("", "冯七才是推人的人", "", "", "冯七才是推人的人", ""), start=1)]
    volume["beats"] = [
        {"number": item["number"], "date": "", "scene": "", "event": item["goal"], "reader_learns": item["reader_learns"], "covers": []} for item in routes
    ]
    asked: list[str] = []

    async def model(_settings, messages, **options):
        if "pairs" in options["schema"]["properties"]:
            return {"pairs": []}, []
        asked.append(messages[1]["content"])
        first = {"code": "5.reader_learns", "quote": "冯七才是推人的人", "fact": "冯七才是推人的人", "rewrite": "冯七手里还有另外半页"}
        return {"checked": [], "conflicts": [first] if len(asked) == 1 else []}, []

    fixed, beats, _notes = asyncio.run(read_routes(project, volume, routes, model))
    assert "[5.reader_learns] 第5章读者弄明白" in asked[0]
    assert fixed[4]["reader_learns"] == beats[4]["reader_learns"] == "冯七手里还有另外半页"
    assert fixed[1]["reader_learns"] == "冯七才是推人的人" and "reader_learns" not in fixed[0]
    assert all(item["must_avoid"] == [f"不得提前写出大潮提前的推算{THOUGHTS}"] for item in fixed)
