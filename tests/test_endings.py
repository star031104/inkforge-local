"""Chapters stop in different ways, and the last one of the book is about its lead."""
from __future__ import annotations

import asyncio
import json

import pytest

from app.planning import director_planning
from app.planning.endings import LAST_CHAPTER, QUIET, check_last_chapter, ending_wish, ends_on_words
from app.storage.schema.project import ensure_project_defaults

ASKED = {"ending_hook": "檐下条凳上多坐了一个塘丁，隔着门问他：方才台阶上灯灭了，谁在台上？"}
CALLED = {"ending_hook": "钟四娘转身从缺口回塘；檐下塘丁探头问：“谁在屋里说话？”"}
DONE = {"ending_hook": "他说“出屋先报我”；宋九左手仍攥着半块牌。"}


def test_a_chapter_that_stops_on_somebodys_words():
    assert ends_on_words(ASKED) and ends_on_words(CALLED) and not ends_on_words(DONE) and not ends_on_words({})
    assert ends_on_words({"ending_hook": "差役把账页折进怀里，说：“我照实回通判。”转身走了。"}), "a step or two behind it changes nothing"
    assert not ends_on_words({"ending_hook": "崔守拙说“明晚来”；豆子抹了把脸，吹了一声口哨"})


def test_two_alike_in_a_row_and_the_next_one_is_asked_to_stop_otherwise():
    assert ending_wish([DONE, ASKED, CALLED]) == QUIET
    assert ending_wish([ASKED, DONE]) == ending_wish([CALLED]) == ending_wish([]) == ""


def test_the_turn_of_the_last_chapter_is_his_own():
    check_last_chapter({"turning_point": "差役催他走，宋九抬起左手扶正那盏白灯，拿定到配所照旧记潮。"}, ["孟川", "宋九"])
    check_last_chapter({"turning_point": "书手认出笔迹。"}, [])
    with pytest.raises(ValueError, match="最后一章的转折写的是别人"):
        check_last_chapter({"turning_point": "书手摸到欠据背面的押记，改口说只保账不垫钱，不替宋九垫。"}, ["孟川", "宋九"])


def test_it_turns_on_what_the_last_chapter_gives_him_to_do():
    event = "廖三把欠账挂起，找书手作保。押过望潮台脚，宋九披枷用左手扶正白灯，数到第四十一级，拿定到配所照旧记潮。崔守拙照旧守灯"
    check_last_chapter({"turning_point": "差役催他走，宋九抬起左手扶正那盏白灯，拿定到配所照旧记潮。"}, ["孟川", "宋九"], event, ["廖三", "崔守拙"])
    with pytest.raises(ValueError, match="没有落在主角最后做的事上：节拍里他做的是“宋九披枷用左手扶正白灯，数到第四十一级，拿定到配所照旧记潮”"):
        check_last_chapter({"turning_point": "宋九看见纸角“公凑”二字，松口应下核账改到配所。"}, ["孟川", "宋九"], event, ["廖三", "崔守拙"])
    for short in ("", "崔守拙照旧守灯", "宋九走了"):
        check_last_chapter({"turning_point": "宋九看见纸角“公凑”二字，松口应下核账。"}, ["孟川", "宋九"], short, ["崔守拙"])


SHEET = [
    {"number": 1, "date": "定波七年八月十八", "event": "潮头午时初刻到，祭台冲走，宋九当众认私潮。", "turns": [], "duties": []},
    {"number": 2, "date": "定波七年八月十九", "event": "钟四娘在旧闸口点名，韩敬斋低头认数。", "turns": [], "duties": []},
    {"number": 3, "date": "定波七年八月二十", "event": "宋九当堂受杖，判了刺配，旧契封签入库。", "turns": [], "duties": []},
    {"number": 4, "date": "定波七年八月廿一", "event": "廖三把欠账挂起，找值房书手作保；差役押宋九过望潮台，他用左手扶正白灯，拿定到配所照旧记潮。", "turns": [], "duties": []},
]
SURETY = {
    "number": 4, "title": "旧押记", "goal": "廖三把未清的三十六贯挂账，值房书手只保账不垫钱，债不转给旁人。",
    "conflict": "值房书手不肯替刺配的人作保，廖三把旧铺保拍在欠据上逼他画押。",
    "turning_point": "书手摸到欠据背面的旧押记，认出自己当年的笔迹，改口只保账。", "ending_hook": "差役押着人拐过塘脚，阶下白灯还亮着。",
    "must_keep": ["宋九只能用左手"], "must_avoid": ["宋九不当场脱枷"],
}
LAMP = {
    **SURETY, "title": "扶正的白灯", "goal": "宋九披枷过望潮台脚，用左手扶正白灯，拿定到配所照旧记潮。",
    "conflict": "差役催他赶路，拽着枷绳不许他站住；他把脚抵在第一级台阶上不走。",
    "turning_point": "宋九抬起左手扶正歪了的白灯，数到第四十一级，拿定到了配所照旧记潮。",
}
STAFF = {
    **SURETY, "number": 3, "title": "长凳上的八十杖", "goal": "宋九在府衙堂前挨完八十杖，判了刺配，潮房差事革去，旧契和麻绳一并封签入库。",
    "conflict": "知府命书吏照旧契录供，宋九咬着袖口不肯改口，书吏把笔悬在“三十一”上等他点头。",
    "turning_point": "宋九在长凳上看见旧契手印压着“三十一人”，明白数目是在这张契上压下去的。", "ending_hook": "差役回头喊：“架走！”",
}
FIRST = {
    **SURETY, "number": 1, "title": "香尽潮到", "goal": "知府在塘前下令敲锣撤祭典，三千民夫退上高坡，潮头当场冲走祭台。",
    "conflict": "韩敬斋按着官历不许撤，喝令塘丁把报潮的人拖下去。", "turning_point": "知府低头看见水已经漫过石脚。", **ASKED,
}
SECOND = {
    **SURETY, "number": 2, "title": "末一个结", "goal": "韩敬斋在旧闸口认下一百一十八人，解下铜牌交印待勘。",
    "conflict": "他喝令别念了，钟四娘照着绳结一户一户往下点。", "turning_point": "韩敬斋看见绳结和名字一一合上，伸手去解铜牌。", **CALLED,
}


def _lay_out(monkeypatch, number: int, routes: list[dict], answers: list[dict]) -> tuple[dict, list[str]]:
    project = ensure_project_defaults({
        "id": "p", "title": "潮信", "genre": "历史穿越架空小说", "settings": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
        "characters": [{"name": "孟川", "aliases": ["宋九"], "importance": "main"}, {"name": "廖三"}],
        "planning": {"master": {}, "volumes": [
            {"id": "v1", "number": 1, "title": "白灯", "chapter_start": 1, "chapter_end": 4, "goal": "宋九报准大潮", "conflict": "通判压数", "beats": SHEET},
        ]},
    })
    asked: list[str] = []

    async def completion(_settings, messages, **_options):
        asked.append(json.dumps([item["content"] for item in messages], ensure_ascii=False))
        return {"route": answers[min(len(asked), len(answers)) - 1]}, []

    service = director_planning.create_director_planning_service(completion)
    route, _warnings = asyncio.run(service.plan_chapter_route(project, project["planning"]["volumes"][0], number, routes))
    return route, asked


def test_a_last_chapter_about_somebody_else_is_laid_out_again(monkeypatch):
    route, asked = _lay_out(monkeypatch, 4, [FIRST, SECOND, STAFF], [SURETY, LAMP])
    assert route["title"] == LAMP["title"] and LAST_CHAPTER in asked[0] and QUIET not in asked[0]
    assert len(asked) == 2 and "转折写的是别人" in asked[1]


def test_a_third_line_of_dialogue_is_sent_back_once(monkeypatch):
    route, asked = _lay_out(monkeypatch, 3, [FIRST, SECOND], [STAFF])
    assert QUIET in asked[0] and "这一章又收在一句话上" in asked[1] and len(asked) == 2, "asked for once; a chapter may still have to end so"
    assert route["ending_hook"] == STAFF["ending_hook"]
    silent = {**STAFF, "ending_hook": "差役把他架起来，长凳上留着一道没有擦的血印。"}
    assert len(_lay_out(monkeypatch, 3, [FIRST, SECOND], [silent])[1]) == 1
    _route, asked = _lay_out(monkeypatch, 3, [FIRST, {**SECOND, **DONE}], [STAFF])
    assert QUIET not in asked[0] and len(asked) == 1
