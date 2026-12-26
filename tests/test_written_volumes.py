"""A volume planned after some text exists goes by the text, not by the plan of the chapters in front of it."""
from __future__ import annotations

import asyncio

from app.planning.beats import beats_context, told_before, volume_duties, volume_ledger
from app.planning.read_through import OLDER_LENGTH, read_routes
from app.planning.written import standing, written_events
from app.storage.schema.project import ensure_project_defaults

CLOUD = {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"}
LOCAL = {"base_url": "http://127.0.0.1:11434/v1", "model": "qwen"}
TOLD = {1: "宋九把半块潮牌押给廖三，换来十天。", 2: "韩敬斋收走旧潮簿，锁进签押房。"}


def _route(number: int, goal: str, **extra) -> dict:
    return {
        "id": f"r{number}", "number": number, "title": f"第{number}日", "goal": goal, "conflict": f"第{number}章的阻力",
        "turning_point": f"第{number}章的转折", "ending_hook": f"第{number}章的钩子", "must_keep": [], "must_avoid": [], **extra,
    }


def _project(written: int = 2, settings: dict | None = None) -> dict:
    volumes = [
        {
            "id": f"v{number}", "number": number, "title": f"第{number}卷", "chapter_start": first, "chapter_end": first + 1,
            "time_span": "", "synopsis": "", "goal": "", "conflict": "", "turning_points": [f"第{number}卷的转折"], "subplots": [],
            "ending_state": f"第{number}卷计划里的收尾",
            "chapters": [_route(k, f"原计划第{k}章：宋九把潮牌藏进台基石缝") for k in (first, first + 1)],
            "beats": [
                {"number": k, "date": f"定波七年五月初{k}", "scene": "望潮台上", "event": f"第{k}章宋九从石缝里取出潮牌", "turns": [], "duties": []}
                for k in (first, first + 1)
            ],
        }
        for number, first in ((1, 1), (2, 3))
    ]
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "production_spec": "宋九在潮房抄历。", "settings": settings or CLOUD,
        "characters": [
            {
                "id": "a", "name": "宋九", "role": "书手", "description": "抄历的人", "state": "右手还不能握笔", "location": "潮房",
                "items": ["当票"], "goal": "赎回潮牌", "last_state_chapter_number": 2,
                "knowledge_ledger": [
                    {"text": "官历比实测晚了一个时辰", "chapter_number": 2, "active": True},
                    {"text": "潮房朝东", "chapter_number": 0, "active": True},
                ],
            },
            {"id": "b", "name": "廖三", "role": "债主", "description": "放债", "state": "已经离开临潮府", "last_state_chapter_number": 4},
        ],
        "chapters": [
            {
                "id": f"c{k}", "title": f"第{k}日", "content": "写好的正文。" if k <= written else "", "summary": TOLD.get(k, "") if k <= written else "",
                "story_date": f"定波七年五月初{k}" if k <= written else "",
            } for k in range(1, 5)
        ],
        "memory": {
            "item_events": [{"item": "半块潮牌", "state": "held", "holder": "廖三", "place": "当铺后柜", "chapter_number": 1}] if written else [],
            "matters": [{
                "code": "K1", "what": "赎回半块潮牌", "who": "宋九", "to": "廖三", "due": "定波七年五月十一", "progress": "", "count": 0,
                "status": "open", "set_chapter": 1, "date": "定波七年五月初一", "chapter_number": 1,
            }] if written else [],
        },
        "planning": {"master": {}, "volumes": volumes, "fixed_dates": []},
    })


def test_a_written_volume_is_told_by_its_text():
    project = _project()
    first, second = project["planning"]["volumes"]
    assert written_events(project, 3) == TOLD and written_events(project, 2) == {1: TOLD[1]}
    told = told_before(project, second)
    assert "第1章：宋九把半块潮牌押给廖三" in told and "藏进台基石缝" not in told
    assert "已经写完，各章真正写到的是" in told and "第1卷计划里的收尾" not in told
    half = told_before(_project(written=1), second)
    assert "第1章：宋九把半块潮牌押给廖三" in half and "第2章：原计划第2章" in half and "第1卷计划里的收尾" in half
    assert "原计划第2章" in volume_ledger([first]), "nothing written: the plan is all there is"


def test_how_things_stand_comes_with_the_plan_of_the_next_volume():
    project = _project()
    second = project["planning"]["volumes"][1]
    now = standing(project, 5, "半块潮牌")
    assert now.startswith("【正文写到第 2 章（定波七年五月初2）时的局面")
    assert "- 宋九：右手还不能握笔；人在潮房；身上有当票；想赎回潮牌；后来得知：官历比实测晚了一个时辰（第2章）" in now
    assert "潮房朝东" not in now and "已经离开临潮府" not in now, "known from the start, saved by a later chapter"
    assert "【半块潮牌】" in now and "在谁手里：廖三" in now and "赎回半块潮牌" in now
    assert standing(_project(written=0), 5) == ""
    text = beats_context(project, second, volume_duties(project, second), [3, 4], [], [])
    assert now.splitlines()[0] in text and TOLD[1] in text
    assert "时的局面" not in beats_context(_project(written=0), second, [], [3, 4], [], [])


def test_routes_are_corrected_together_with_the_beats_they_were_made_from():
    project = _project()
    second = project["planning"]["volumes"][1]
    asked = []

    async def model(_settings, messages, **options):
        if "pairs" in options["schema"]["properties"]:
            count = sum(f"【第 {number} 对】" in messages[1]["content"] for number in range(1, 13))
            return {"pairs": [{"number": number, "both": "无", "same": False} for number in range(1, count + 1)]}, []
        asked.append(messages[1]["content"])
        fact = "宋九把半块潮牌押给廖三，换来十天"
        return {"checked": [{"number": number, "real": False} for number in range(1, 15)], "conflicts": [
            {"code": "3.event", "quote": "宋九从石缝里取出潮牌", "fact": fact, "rewrite": "宋九去当铺找廖三，赎不回潮牌"},
            {"code": "3.goal", "quote": "宋九把潮牌藏进台基石缝", "fact": fact, "rewrite": "宋九当掉棉衣，仍差三贯赎不回潮牌"},
        ] if len(asked) == 1 else []}, []

    routes, beats, notes = asyncio.run(read_routes(project, second, second["chapters"], model))
    assert "第1章：" + TOLD[1] in asked[0] and "时的局面" in asked[0] and "[3.event] 第3章要发生的事" in asked[0]
    assert routes[0]["goal"] == "宋九当掉棉衣，仍差三贯赎不回潮牌" and "event" not in routes[0] and "scene" not in routes[0]
    assert beats[0]["event"] == "宋九去当铺找廖三，赎不回潮牌" and beats[0]["date"] == second["beats"][0]["date"]
    assert beats[1] == second["beats"][1] and "改正 2 处" in notes[0]


def test_older_volumes_are_told_in_a_few_words():
    project = _project()
    volumes = project["planning"]["volumes"]
    volumes[0]["chapters"][0]["goal"] = "宋九" + "很" * 200
    volumes.append({**volumes[1], "id": "v3", "number": 3, "chapter_start": 5, "chapter_end": 6, "chapters": [_route(5, "修船"), _route(6, "出海")], "beats": []})
    for chapter in project["chapters"]:
        chapter["content"] = chapter["summary"] = ""
    asked = []

    async def model(_settings, messages, **options):
        if "pairs" not in options["schema"]["properties"]:
            asked.append(messages[1]["content"])
        return {"pairs": [], "conflicts": []}, []

    routes, beats, _notes = asyncio.run(read_routes(project, volumes[2], volumes[2]["chapters"], model))
    line = next(line for line in asked[0].splitlines() if line.startswith("第1章："))
    assert len(line) < OLDER_LENGTH + 10 and "第3章：原计划第3章" in asked[0] and routes == volumes[2]["chapters"] and beats == []


def test_a_planned_chapter_is_told_to_its_end_where_there_is_room():
    """只认出收尸点数页残迹 stood in front of the ninetieth character, 收尸数目不全 behind it."""
    event = "宋九对着纸茬上的几个残字" + "，一行一行往下认" * 12 + "，只认出收尸点数页残迹；收尸数目不全。"
    for settings, whole in ((CLOUD, True), (LOCAL, False)):
        project = _project(written=0, settings=settings)
        first, second = project["planning"]["volumes"]
        first["chapters"], first["beats"][1]["event"] = [], event
        told = told_before(project, second, 3200 if whole else 300)
        assert ("收尸数目不全" in told) is whole and event[:80] in told


def test_a_small_context_gets_a_short_version():
    long, short = (standing(_project(settings=settings), 5) for settings in (CLOUD, LOCAL))
    assert len(short) <= len(long) and "宋九" in short
    second = _project(settings=LOCAL)["planning"]["volumes"][1]
    assert len(told_before(_project(settings=LOCAL), second, 60)) <= 60 + 40
