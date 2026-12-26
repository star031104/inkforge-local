"""The day everything runs towards comes in front of the reader, and the book does not close without its lead."""
from __future__ import annotations

import asyncio
import re

from app.planning.beats import sheet_reading, volume_duties
from app.planning.chapter_questions import question_chapters
from app.planning.doubts import beat_rows
from app.planning.own_questions import (
    acts,
    aftermath,
    awaited,
    came,
    exposed,
    foretold,
    growing,
    left_out,
    others,
    own_deed,
    own_questions,
    remnant,
    taken_for,
)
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
    led = [_beat(10, "八月廿一", "廖三把欠账挂起；差役押宋九过望潮台脚，他披枷用左手扶正白灯，仰头数到第四十一级")]
    assert left_out(led, 10, ["孟川", "宋九"]) is None and left_out([_beat(10, "八月廿一", "廖三来了，他找书手作保")], 10, ["宋九"])
    assert awaited(SHEET[:1], FINALE) is None and left_out(SHEET[:3], 10, ["宋九"]) is None and left_out(SHEET, 10, []) is None


SURETY = (
    "解差从班房提出宋九，押到潮房门口；廖三把未清三十六贯挂账，找书手作保，不垫钱，抄完带回再抵，债不转钟四娘。"
    "押过望潮台脚，宋九披枷用左手扶正白灯，数到第四十一级，拿定到配所照旧记潮。崔守拙照旧守灯；祭典已撤，潮退白灯还亮"
)


def test_what_somebody_does_himself_ends_where_the_text_turns_to_another():
    place, deed = own_deed(SURETY, ["孟川", "宋九"], ["廖三", "崔守拙"])
    assert SURETY[place:].startswith(deed) and deed == "宋九披枷用左手扶正白灯，数到第四十一级，拿定到配所照旧记潮"
    assert own_deed(SURETY, ["宋九"])[1].endswith("潮退白灯还亮"), "nobody to turn to"
    assert own_deed("差役押宋九过台脚，他扶正白灯。豆子挂灯", ["宋九"], ["豆子"]) == (9, "他扶正白灯")
    assert own_deed("廖三来了，他找书手作保", ["宋九"]) == own_deed("", ["宋九"]) == (-1, "")
    assert acts("宋九扶正白灯", ["宋九"]) and not acts("书手认出宋九的笔迹", ["宋九"])


def test_the_last_chapter_does_not_begin_with_everybody_elses_business():
    asked = left_out([_beat(10, "八月廿一", SURETY)], 10, ["孟川", "宋九"], ["廖三", "崔守拙"])
    assert asked["code"] == asked["within"] == "10.event" and "一上来讲的却是“解差从班房提出宋九" in asked["ask"]
    assert "宋九自己做的事（“宋九披枷用左手扶正白灯" in asked["ask"] and "崔守拙" not in asked["ask"]
    turned = "差役催他赶路，宋九披枷用左手扶正白灯，拿定到配所照旧记潮。廖三把欠账挂起，崔守拙照旧守灯"
    assert left_out([_beat(10, "八月廿一", turned)], 10, ["宋九"], ["廖三", "崔守拙"]) is None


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


def test_a_book_does_not_close_without_a_word_about_whoever_did_it():
    people, reasons = ["崔守拙", "韩敬斋"], ["崔守拙：怕丢了差事。", "韩敬斋：报实了会停修塘银子，塘不修下次死更多，他签字压数。"]
    sheet = [_beat(7, "八月十六", "崔守拙说出是韩敬斋推的"), _beat(8, "八月十九", "韩敬斋低头认数，交印待勘"), _beat(9, "八月二十", "宋九受杖"), SHEET[3]]
    asked = aftermath(sheet, [WHO], people, reasons, 10)
    assert asked["code"] == "8.event" and "within" not in asked, "the answer belongs into a later chapter"
    assert asked["ask"].startswith("第8章以后再没有写到韩敬斋") and "“报实了会停修塘银子，塘不修下次死更多，他签字压数。”" in asked["ask"]
    assert "怕的那件事" not in aftermath(sheet, [WHO], people, [], 10)["ask"], "nobody has said why he did it"
    there = [*sheet[:3], _beat(10, "八月廿一", "宋九披枷过台脚，韩敬斋站在塘上看水")]
    assert aftermath(there, [WHO], people, reasons, 10) is None
    assert aftermath(sheet, [{**WHO, "question": "决口死了多少人？"}], people, reasons, 10) is None and aftermath(sheet, [], people, reasons, 10) is None
    assert aftermath(sheet[2:], [WHO], people, reasons, 10) is None, "he is in another volume"


def test_everybody_but_the_lead():
    cast = [{"name": "孟川", "aliases": ["宋九"], "importance": "main"}, {"name": "韩敬斋"}, {"name": "廖三", "aliases": ["三"]}, "junk"]
    assert others({"characters": cast}) == ["韩敬斋", "廖三"]


SMALL = [
    _beat(5, "七月初十", "七月初三那回钟四娘见水痕比官历早，才信他。宋九劝六十二户停工避小潮，钟四娘宁白停半日，当场照做，事后交旧闸水痕"),
    _beat(6, "七月十三", "廖三来取抄账，宋九交了六册"),
    _beat(7, "八月十二", "宋九劝钟四娘八月十八带六十二户上高墩，避开大潮，她应下"),
    _beat(8, "八月十八", "宋九劝知府撤祭典避大潮，潮头午时初刻到"),
]


def test_whatever_he_warned_them_of_comes_or_stays_away_in_front_of_the_reader():
    """The listener missed the small tide once in three hearings, and once he asked for the rubbing instead."""
    question, = foretold(SMALL, "八月十八")
    assert question["code"] == "5.event" and question["since"] == "5" and "那件事到底来了没有" in question["ask"], "the great tide is asked about in its own chapter"
    assert [item["code"] for item in foretold(SMALL)] == ["5.event", "7.event"], "what is said while a volume closes belongs to the next one"
    for event in ("宋九劝盐户先退一步，廖三看他没躲债", "韩敬斋警告宋九别碰旧事", "豆子躲在台阶下，劝不动"):
        assert foretold([_beat(5, "七月初十", event), SMALL[1]]) == [], event
    rows = beat_rows(SMALL, {})
    for said in ("当场照做，事后交旧闸水痕", "钟四娘宁白停半日，当场照做", "见水痕比官历早，才信他", "潮照他说的时辰来了", ""):
        assert not came(question, said, [], rows), said
    told = [{**SMALL[0], "event": f"{SMALL[0]['event']}；申时二刻潮漫上旧闸"}, *SMALL[1:]]
    assert came(question, "申时二刻潮漫上旧闸", [], beat_rows(told, {}))


def test_the_question_is_put_until_the_chapter_tells_what_came():
    small, ending = SMALL[:3], "，申时二刻潮漫上旧闸，塘上一个人也没有，事后交旧闸水痕"
    items, notes, asked = _hear(
        {"questions": []}, {"answers": [_answer(1, settled="当场照做，事后交旧闸水痕")]},
        {"questions": []}, {"answers": [_answer(1, ("5.event", "当场照做，事后交旧闸水痕", f"{small[0]['event'].split('，事后')[0]}{ending}"))]},
        asks=own_questions({"characters": []}, [], None, 0), items=[dict(item) for item in small],
    )
    assert items[0]["event"].endswith(f"当场照做{ending}") and len(asked) == 4 and len(notes) == 1
    assert "没有一句写到那件事来没来" in asked[3] and "“事件”里却找不到" not in asked[3]


STUBS = _beat(12, "七月二十", "宋九对着纸茬上‘十七’‘涨’几个残字，只认出收尸点数页残迹，数目不全，当场写出残文")
NAMES = _beat(19, "八月初四", "宋九绕进废闸；钟四娘听他逐字念残页前半，三十一个名字，一个结一个结对上")


def test_a_torn_paper_yields_later_what_could_be_read_of_it():
    """Asked where things come from, a listener left this one out in three hearings of three."""
    other = _beat(13, "七月廿三", "崔守拙按住鼓槌不让他碰")
    turn = "八月初五，宋九把收尸页残迹摆到钟四娘面前，对出实死一百一十八人"
    question = remnant([STUBS, other], [], ["八月初二，塘脚塌了", turn])
    assert question["code"] == question["within"] == "12.event"
    assert question["ask"].startswith(f"“{STUBS['event']}”：当场认出来的，到底是哪几个字")
    assert "（“宋九把收尸页残迹摆到钟四娘面前，对出实死一百一十八人”）" in question["ask"]
    assert "钟四娘听他逐字念残页前半" in remnant([STUBS, NAMES], [], [])["ask"], "a later chapter of the same volume"
    assert remnant([STUBS, other], [], ["八月初二，塘脚塌了"]) is None, "nothing leans on it"
    copied = _beat(17, "七月廿九", "裴让之把留底的残文抄件摊开，准宋九另抄一份")
    assert remnant([copied, other], [STUBS["event"]], [])["code"] == "17.event"
    used = remnant([copied, NAMES, {**NAMES, "number": 20}], ["书手夺笔", STUBS["event"]], [])
    assert used["code"] == "19.event" and "within" not in used
    assert used["ask"].startswith(f"“钟四娘听他逐字念残页前半，三十一个名字，一个结一个结对上”：这样东西得来的时候写的是“{STUBS['event']}”")
    assert remnant([other], [STUBS["event"]], [turn]) is remnant([NAMES], ["书手夺笔"], []) is remnant([], [], []) is None


def test_the_earlier_volume_is_understood_in_any_words():
    """只余 and 不能定数 had taken the place of 只认出 and 不全, and the next volume was not asked."""
    said = "宋九从纸茬对出收尸页残迹（十一行姓字，七姓四名半边）；数目只余‘三’‘十’，不能定数"
    letter = "廖三捡到半封密信，信上没有落款"
    for before in ([said, letter], [letter, said]):
        assert f"得来的时候写的是“{said}”" in remnant([NAMES], before, [])["ask"], "the one of the same name"
    ask = remnant([NAMES], [f"{said}。{'他吹灯以前，又把日子数了一回，' * 12}"], [])["ask"]
    assert f"“{said}。他吹灯以前，" in ask and "他吹灯以前”。这一章用上的名字" in ask, "a long one ends where a clause ends"


def test_not_everything_torn_or_half_is_a_paper():
    for event in ("墨污半页，他换纸重抄", "灯下只看得清他半张脸", "他蘸着残墨记了一笔", "残雪未化，路断了半里"):
        assert remnant([NAMES], [event], []) is remnant([_beat(12, "七月二十", event)], [], [NAMES["event"]]) is None
    for event in ("他拾起半张药方", "壁上只剩半幅旧画", "盒里压着几页残稿"):
        assert remnant([NAMES], [event], [])["code"] == "19.event"


def test_the_others_see_in_him_the_man_he_has_become():
    """说原宋九没再醒, and called him 宋九 in the same breath."""
    crossed = {"lead": "孟川", "name": "宋九", "line": "孟川醒来时成了宋九"}
    woke = _beat(1, "五月初三", "孟川被浪卷下，再睁眼在潮房值房，衙里人叫他宋九，说原宋九没再醒")
    question = taken_for([woke, SHEET[0]], crossed)
    assert question["code"] == question["within"] == "1.event" and question["ask"].startswith("在旁人眼里，醒过来的这个还是宋九")
    assert "只有孟川自己心里明白" in question["why"]
    assert taken_for([woke], None) is taken_for([SHEET[0]], crossed) is None
    assert taken_for([_beat(1, "五月初三", "书手骂宋九写歪了字")], crossed) is None, "that he has to wake up at all is said by the sheet"
    asks = own_questions(_project(), [], None, 0)
    assert [item["key"] for item in asks([woke, _beat(2, "五月初五", "豆子挂灯")])] == ["taken_for"]


TABLE = "一个时辰：八刻；涨潮：八月十八在午时初刻，每天往后推三刻，一昼夜两回；官颁潮历比实际晚：六月三十是三刻，一天天变到八月十八的十一刻。"
SUMMER = [
    _beat(3, "五月十三", "他翻旧簿，见历年官历比实潮渐晚"),
    _beat(8, "六月廿三", "他拿铜漏和线香双记，误差比头回小"),
    _beat(9, "六月三十", "廖三来收四十贯"),
    _beat(10, "七月初十", "水比官历早，比他说的晚两刻"),
]


def test_somebody_sees_that_two_tables_drift_apart():
    """The calendar was one quarter late in May and eleven in August, and nobody in thirty chapters noticed it grow."""
    asked = growing(SUMMER, TABLE, "八月十八")
    assert asked["key"] == "growing" and asked["code"] == "9.event" and "within" not in asked, "two quarters are nothing to stumble over"
    assert "“官颁潮历比实际晚”天天在变：五月十三是一刻，到第9章这一天是三刻（往后第10章五刻），到八月十八是十一刻" in asked["ask"]
    for said in ("他把五月和六月的数一比，官历一天比一天晚", "两本越往后差得越多", "他看出差数在变大"):
        assert growing([*SUMMER[:3], _beat(10, "七月初十", said)], TABLE, "八月十八") is None, said
        assert growing(SUMMER[2:], TABLE, "八月十八", [_beat(3, "五月十三", "", reader_learns=said)]) is None, "told in the volume before"
    for beside in ("误差越来越小", "差役越来越多", "他逐日补齐实测的日子", "每天早晚多测一回"):
        assert growing([*SUMMER[:3], _beat(10, "七月初十", beside)], TABLE, "八月十八"), beside
    assert growing(SUMMER[:2], TABLE) is None and growing([], TABLE) is None and growing(SUMMER, "一个时辰：八刻") is None
    assert growing(SUMMER, TABLE.replace("六月三十是三刻，一天天变到八月十八的十一刻", "天天都是八刻")) is None, "nothing grows"


def test_the_next_volume_is_asked_when_the_first_has_not_told_it():
    project = _project()
    project["world_entries"] = [{"id": "w", "title": "尺度", "content": TABLE, "source": "scales", "enabled": True}]
    first, second = project["planning"]["volumes"]
    asks = sheet_reading(project, second, [], volume_duties(project, second))[1].asks
    rows = [_beat(7, "八月初一", "塘脚塌了"), _beat(8, "八月初二", "裴让之封存缺页")]
    first["beats"] = [_beat(1, "五月初三", "他醒来")]
    assert [(item["key"], item["code"]) for item in asks(rows)] == [("growing", "7.event")]
    first["beats"].append(_beat(6, "七月廿六", "他看出官历一天比一天晚"))
    assert asks(rows) == []


def test_the_volumes_around_are_looked_at():
    project = _project()
    first, second = project["planning"]["volumes"]
    first["beats"], second["turning_points"] = [{**STUBS, "number": 4}], ["八月初五，宋九摆出收尸页残迹"]
    asks = own_questions(project, [], None, 0)
    assert [item["code"] for item in asks([{**STUBS, "number": 4}, _beat(5, "七月廿三", "崔守拙按住鼓槌")])] == ["4.event"]
    assert [item["code"] for item in asks([_beat(7, "八月初二", "塘脚塌了"), {**NAMES, "number": 8}])] == ["8.event"]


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


def test_the_questions_name_no_book():
    texts = "".join(
        text for question in (
            awaited([_beat(8, "", "甲")], Finale("", "", 8, ())), left_out([_beat(10, "", "乙")], 10, ["丙"]),
            left_out([_beat(10, "", "乙" * 50 + "，丙笑")], 10, ["丙"]),
            aftermath([_beat(7, "", "戊己")], [{**WHO, "question": "是谁？", "truth": "戊己"}], ["戊己"], ["戊己：怕"], 10),
            exposed([_beat(7, "", "丁", covers=["M1"]), _beat(9, "", "戊己")], [{**WHO, "question": "是谁？", "truth": "戊己"}], ["戊己"]),
            *foretold([_beat(5, "", "庚劝辛躲"), _beat(6, "", "壬")]), remnant([_beat(5, "", "只认出残字"), _beat(6, "", "念残文")], [], []),
            remnant([_beat(6, "", "念残文")], ["只认出残字"], []),
            taken_for([_beat(1, "", "庚醒来")], {"lead": "庚", "name": "辛", "line": ""}),
            growing([_beat(1, "五月初三", "甲"), _beat(2, "六月初三", "乙")], "甲表比乙表晚：五月初三是一刻，一天天变到六月初三的九刻", "六月初三"),
        ) for text in question.values()
    )
    assert not re.search("潮|塘|鼓|知府|书手|账|调查|证据|证物", texts)
