"""A volume needs things that happen, answers at their time, and nothing told twice."""
from __future__ import annotations

import asyncio
import json

from app.planning.beats import (
    chapter_beat_text,
    complete_beats,
    plan_volume_beats,
    render_beats,
    reserved_notes,
    review_beats,
    saved_beats,
    volume_duties,
)
from app.planning.director_planning import create_director_planning_service
from app.planning.incidents import incident_count, usable_incidents
from app.planning.plan_facts import check_plan_facts
from app.planning.prompts import DIRECTOR_VOLUME_BEATS_PROMPT
from app.planning.retelling import retold, told_sentences, trim_retelling, without_retelling
from app.planning.reveals import known_words, leaks, reveal_chapter, schedule_text, split_answers
from app.planning.schedule import consequences, told_too_early
from app.planning.volume_checks import record_notes, volume_scope, without_leaks
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_contract import render_contract
from app.story.chapter_moves import MOVE_KINDS, about_records

WHO = {
    "question": "是谁把宋九推下望潮台？", "reveal": "崔守拙开口", "reveal_chapter": 21,
    "truth": "韩敬斋手下的塘务书吏冯七。他拿着另一半潮牌约宋九上台，逼他交出夹层里的东西，宋九不给，被他推下台踩断手指。",
}
AUTHOR = "宋九是潮房书手，右手两指被踩断。崔守拙守望潮台，看见了是谁推的宋九。宋九衣服夹层里有半块木潮牌。韩敬斋是塘务通判，清廉。"


def _project(**planning) -> dict:
    people = ("宋九", "崔守拙", "韩敬斋", "廖三", "钟四娘")
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "production_spec": AUTHOR,
        "settings": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
        "characters": [{"id": name, "name": name, "role": "人物", "description": ""} for name in people],
        "planning": {
            "master": {"mystery_answers": [dict(WHO)]},
            "volumes": [
                {"id": "v1", "number": 1, "title": "上卷", "chapter_start": 1, "chapter_end": 15, "turning_points": [], "chapters": []},
                {"id": "v2", "number": 2, "title": "下卷", "chapter_start": 16, "chapter_end": 30, "turning_points": [], "chapters": []},
            ],
            **planning,
        },
    })


def _beat(number: int, event: str, method: str = "动手做成", **extra) -> dict:
    return {
        "number": number, "date": f"五月初{'一二三四五六七八九'[number - 1]}", "scene": "塘上正在打桩", "event": event, "method": method,
        "covers": [], "gain": "", "reader_learns": "他是谁，为什么着急", "climax": False, **extra,
    }


# -- events that turn on documents ------------------------------------------

def test_a_chapter_about_records_is_told_from_one_that_only_mentions_them():
    assert about_records("他翻检旧潮簿，发现决口那天的记录缺了三页") and about_records("裴让之收走三册旧簿")
    assert not about_records("他借核对潮簿之名登上望潮台，听老人敲鼓") and not about_records("皇帝册封她为妃")
    assert "应付意外" in MOVE_KINDS


def test_the_review_asks_for_happenings_instead_of_paperwork():
    paper = [_beat(number, f"他在第{number}本旧簿里找到第{number}份记录，换掉夹页", "查阅文书账目") for number in range(1, 6)]
    active = [_beat(6, "塘脚塌了一角，他跳下去拉人"), _beat(7, "豆子走丢，全塘举灯去找"), _beat(8, "廖三堵在门口，他当掉棉袄", scene="")]
    text = "；".join(review_beats([*paper, *active], [], span=(1, 8), final=False))
    assert "第 1、2、3、4、5 章都围着簿册、记录、抄件打转，最多 3 章" in text
    assert "都是坐下来说话或看文书，合起来最多 4 章" in text and "第 8 章没有写 scene" in text
    assert "簿册" not in "；".join(review_beats(active, [], span=(6, 8), final=False))
    assert record_notes(["账册里查出缺页", "他跳进塘里救人"], "转折") == []
    assert "有 2 处" in record_notes(["账册里查出缺页", "抄本和存根对上了"], "转折")[0]


def test_happenings_are_distinct_new_and_not_paperwork():
    raw = {"incidents": [
        {"event": "打桩的民夫砸伤了脚，工头要扣他半月工钱", "forces": "逼宋九当众替他说话"},
        {"event": "打桩的民夫砸伤了脚，工头要扣他一月工钱"}, {"event": "他在旧簿的夹页里找到一张字据"},
        {"event": "盐户的灶棚夜里起火，孩子还在里面"}, {"event": "短"}, "坏的", {"event": "廖三带人搬走他的床板抵债"},
    ]}
    lines = usable_incidents(raw, ["廖三带人搬走了宋九的床板抵债"])
    assert lines == ["打桩的民夫砸伤了脚，工头要扣他半月工钱（逼宋九当众替他说话）", "盐户的灶棚夜里起火，孩子还在里面"]
    assert usable_incidents(None, []) == [] and incident_count(4) == 6 and incident_count(60) == 16


def test_the_sheet_is_planned_from_the_happenings_and_repaired_until_it_moves():
    project = _project()
    volume = project["planning"]["volumes"][0]
    volume["chapter_end"] = 4
    sheets = []

    async def model(_settings, messages, **options):
        if "incidents" in options["schema"]["properties"]:
            return {"incidents": [{"event": "盐户的灶棚夜里起火，孩子还在里面", "forces": "逼他先救人"}]}, []
        if "conflicts" in options["schema"]["properties"]:
            return {"conflicts": []}, []
        sheets.append(messages)
        paper = [_beat(number, f"他把第{number}册旧簿的记录抄了一遍") for number in range(1, 5)]
        if len(sheets) == 1:
            return {"beats": paper}, []
        return {"beats": [
            _beat(1, "他在潮房醒来，手指已经断了", covers=["M1"]),
            _beat(2, "灶棚起火，他用左手把孩子拖出来", "救人照料", covers=["P1", "P2"], gain="用左手把孩子拖出火场"),
            _beat(3, "钟四娘拦住他，问他图什么", "谈心交底"), _beat(4, "廖三上门，他当掉棉袄", "应付意外"),
        ]}, []

    beats, warnings = asyncio.run(plan_volume_beats(project, volume, model))
    assert "1. 盐户的灶棚夜里起火，孩子还在里面（逼他先救人）" in sheets[0][1]["content"]
    assert len(sheets) == 2 and "都围着簿册、记录、抄件打转" in sheets[1][-1]["content"]
    assert [item["method"] for item in beats] == ["动手做成", "救人照料", "谈心交底", "应付意外"] and not warnings
    assert beats[1]["scene"] == "塘上正在打桩" and "现场：塘上正在打桩" in chapter_beat_text(project, {**volume, "beats": beats}, 2)


def _losing(beats: list[dict]) -> list[str]:
    return [text for text in review_beats(beats, [], span=(1, len(beats)), final=False) if "靠自己办成一件事" in text]


def test_a_lead_who_only_takes_blows_is_sent_back_to_bring_something_off():
    beats = [_beat(number, f"第{number}天又有人来催他，他挨了一顿训") for number in range(1, 10)]
    assert _losing(beats)[0].startswith("第 1-9 章主角接连没有靠自己办成一件事")
    beats[3].update(event="他看准潮头，喊住三条要下水的船", gain="喊住三条要下水的船")
    beats[7].update(event="他修好铜漏，周书吏当众改了口", gain="修好铜漏")
    assert _losing(beats) == [], "three quiet chapters in a row are allowed"
    beats[7]["gain"] = "替钟四娘保住了灶棚"
    assert _losing(beats)[0].startswith("第 5-9 章"), "a success the event does not tell is none"
    assert _losing(beats[:3]) == []


def test_the_success_reaches_the_route_unless_the_event_moved_on():
    won = _beat(4, "他看准潮头，喊住三条要下水的船", gain="喊住三条要下水的船")
    lost = _beat(5, "他去河滩送信，路上遇见豆子", gain="修好铜漏")
    beats = saved_beats([won, lost], [])
    assert [item["gain"] for item in beats] == ["喊住三条要下水的船", ""]
    volume = {"number": 1, "beats": beats}
    assert "主角这一章靠自己当场办成：喊住三条要下水的船" in render_beats(volume, 4)
    assert "靠自己当场办成" not in render_beats(volume, 5) and "15-40字" in DIRECTOR_VOLUME_BEATS_PROMPT


def test_a_turn_the_model_left_out_replaces_an_idle_chapter_in_order():
    duties = [{"code": f"T{number}", "kind": "T", "text": f"第{number}个转折"} for number in (1, 2, 3)]
    beats = [_beat(number, f"第{number}天的事") for number in range(1, 10)]
    beats[1]["covers"], beats[7]["covers"] = ["T1"], ["T3"]
    beats[4]["covers"] = ["S1"]
    complete_beats(beats, duties, span=(1, 9), final=False)
    placed = next(item for item in beats if "T2" in item["covers"])
    assert 2 < placed["number"] < 8 and placed["event"] == "第2个转折", "it gets a chapter of its own, between its neighbours"
    assert beats[4]["event"] == "第5天的事"


# -- answers at their time ---------------------------------------------------

def test_the_chapter_of_an_answer_is_read_from_the_bible():
    assert reveal_chapter({"reveal_chapter": 21}, 30) == 21 and reveal_chapter({"reveal": "约第二十四章"}, 30) == 24
    assert reveal_chapter({"reveal": "全书约三分之二处"}, 30) == 20 and reveal_chapter({"reveal": "全书六成处"}, 30) == 18
    assert reveal_chapter({"reveal": "大潮之后"}, 30) == 30 and reveal_chapter({"reveal_chapter": 99}, 30) == 30
    due, kept, told = split_answers([WHO], 1, 15, 30)
    assert not due and kept and not told and split_answers([WHO], 16, 30, 30)[0] and split_answers([WHO], 25, 30, 30)[2]
    assert "本卷不得揭开" in schedule_text([WHO], 1, 15, 30) and "前面已经揭开" in schedule_text([WHO], 25, 30, 30)


def test_only_the_secret_itself_counts_as_a_leak():
    known = known_words(_project())
    kept = [dict(WHO)]
    assert leaks(["崔守拙说出推宋九下台的是韩敬斋手下的塘务书吏冯七，潮牌对上。"], kept, known)
    assert not leaks(["崔守拙看见了是谁推的宋九，却不肯说。", "宋九摸到夹层里的半块木潮牌。"], kept, known)
    # What somebody will choose is the plot, not a secret.
    choice = {"question": "他会不会说出老梁的事？", "truth": "会，他在大潮前一夜对钟四娘说出那二十分钟，说完就去敲鼓。", "reveal_chapter": 27}
    assert not leaks([choice["truth"]], [choice], known)


def test_a_line_that_names_the_culprit_is_struck_before_the_answer_is_moved():
    """One subplot too open, and the two answers the second half lived on came out in the middle of the book."""
    who = {**WHO, "newcomers": [{"name": "冯七", "identity": "塘务书吏"}]}
    scope = volume_scope(_project(), [who], SPECS[0], 30, [])
    assert not scope.leaks(["塘务书吏冯七来催宋九交旧簿，把他的左手字拿走一张。"]), "he has to be met before he is unmasked"
    open_line = "冯七拿着另一半潮牌约宋九上台，逼他交出夹层里的东西"
    details = {"turning_points": ["塌方", "逼债", open_line], "subplots": [open_line, "豆子学会看潮"], "must_keep": ["右手握不了笔", "四十一级台阶"]}
    kept, notes = without_leaks(details, scope)
    assert kept["subplots"] == ["豆子学会看潮"] and kept["turning_points"] == details["turning_points"], "three turning points have to stay"
    assert len(notes) == 1 and "提前说出谜底" in notes[0] and details["subplots"][0] == open_line


def test_a_sheet_may_not_answer_before_its_time_and_not_twice():
    project = _project()
    first, second = project["planning"]["volumes"]
    clue = volume_duties(project, first)[0]
    assert "只留一条具体线索" in clue["text"]
    sheet = [_beat(1, "崔守拙说出推宋九的是韩敬斋手下的塘务书吏冯七"), _beat(2, "塘脚塌了，他下去拉人", covers=["M1"])]
    assert "第 1 章把谜团“是谁把宋九推下望潮台？”的答案写出来了" in "；".join(
        review_beats(sheet, [clue], span=(1, 2), final=False, known=known_words(project))
    )
    assert "本卷揭开（约第 21 章）" in next(item["text"] for item in volume_duties(project, second) if item["kind"] == "M")
    project["planning"]["master"]["mystery_answers"][0]["reveal_chapter"] = 15
    assert not [item for item in volume_duties(project, second) if item["kind"] == "M"], "already answered in volume one"


# -- nothing twice ------------------------------------------------------------

def test_an_earlier_result_is_recognised_in_other_words():
    told = told_sentences([{
        "synopsis": "廖三六月三十按期上门，宋九以潮房旧簿抵账。他把误差缩到两刻以内。",
        "turning_points": ["裴让之收走部分旧簿，私下留了缺页的那一册"], "beats": [{"event": "钟四娘按下第二个手印"}],
    }])
    names: set[str] = {"宋九", "廖三", "裴让", "让之", "钟四", "四娘"}
    found = retold(["误差缩到两刻以内，宋九连夜上台。廖三以暗账要挟，宋九以潮房旧簿抵清。", "大潮漫过第一道石塘。"], told, names)
    assert found == ["误差缩到两刻以内，宋九连夜上台", "宋九以潮房旧簿抵清"]
    assert retold(["误差缩到两刻以内"], [], names) == []
    kept, dropped = without_retelling(["裴让之收走旧簿，私下留了缺页的一册。", "大潮早到"], told, names, 0)
    assert kept == ["大潮早到"] and dropped and without_retelling(["裴让之收走旧簿，私下留了缺页的一册。"], told, names, 1)[1] == []
    text = "裴让之收走旧簿，私下留了缺页的一册。大潮漫过第一道石塘，三千民夫往高处跑。"
    assert trim_retelling(text, told, names, 10) == "大潮漫过第一道石塘，三千民夫往高处跑。" and trim_retelling(text, told, names, 40) == text


def _contract(number: int, **changes) -> dict:
    return {"contract": {
        "number": number, "title": f"卷{number}", "goal": f"第{number}卷里宋九要在大潮前守住第{number}段石塘", "conflict": "塘上缺人，官府又不许他说话",
        "ending_state": f"第{number}段石塘守住了，宋九的手能握锹", "bridge_to_next": "潮水提前", "theme_test": f"第{number}次开口",
        "primary_arena": f"第{number}段石塘与盐灶", "time_span": "五月到六月", "irreversible_change": f"第{number}个朋友离开了他",
        "character_choice": "留下还是逃走", "new_story_question": "谁会信他", **changes,
    }}


def _service(replies: list[dict], asked: list[str]):
    async def completion(_settings, messages, **options):
        asked.append(messages[-1]["content"])
        reply = json.loads(json.dumps(replies[min(len(asked), len(replies)) - 1]))
        options["validate"](reply)
        return reply, []
    return create_director_planning_service(completion)


SPECS = [
    {"number": 1, "chapter_start": 1, "chapter_end": 15, "chapter_count": 15},
    {"number": 2, "chapter_start": 16, "chapter_end": 30, "chapter_count": 15},
]


def test_a_contract_that_spends_a_later_answer_is_asked_again():
    project, asked = _project(), []
    early = _contract(1, ending_state="崔守拙说出推宋九下台的是韩敬斋手下的塘务书吏冯七")
    bible = {"mystery_answers": [dict(WHO)]}
    contract, warnings = asyncio.run(_service([early, _contract(1)], asked).master_contract(project, bible, SPECS, 0, []))
    assert "本卷不得揭开" in asked[0] and "要到第 21 章才揭开" in asked[1]
    assert "冯七" not in contract["ending_state"] and bible["mystery_answers"][0]["reveal_chapter"] == 21 and not warnings
    # A plan that insists is followed, and the later volume does not answer it again.
    contract, warnings = asyncio.run(_service([early], asked := []).master_contract(project, bible, SPECS, 0, []))
    assert len(asked) == 2 and bible["mystery_answers"][0]["reveal_chapter"] == 15 and "改在第 1 卷揭开" in warnings[0]


def test_details_drop_what_the_first_volume_already_finished():
    project, asked = _project(), []
    first = {"title": "卷1", "synopsis": "廖三六月三十按期上门，宋九以潮房旧簿抵清赌债。", "turning_points": [], "subplots": []}
    details = {"volume_details": {
        "turning_points": ["大潮漫过第一道石塘", "钟四娘带人堵口", "韩敬斋撤下祭台"], "character_arcs": ["宋九：敢开口", "钟四娘：肯信人"],
        "subplots": ["廖三按期上门，宋九以潮房旧簿抵清赌债", "豆子学会看潮"], "must_keep": [], "must_avoid": [],
    }}
    contracts = [_contract(1)["contract"], _contract(2)["contract"]]
    result, warnings = asyncio.run(_service([details], asked).master_volume_details(
        project, {"mystery_answers": []}, contracts, SPECS, 1, {"synopsis": "大潮来了"}, [first]
    ))
    assert len(asked) == 2 and "前面各卷已经写过这些" in asked[1]
    assert result["subplots"] == ["豆子学会看潮"] and len(result["turning_points"]) == 3 and "去掉一条" in warnings[-1]


def test_a_thread_that_goes_on_is_no_repetition():
    """旧案缺页线 of volume two was struck out for sounding like that of volume one, and with it the end of the matter."""
    before = "旧案缺页线：宋九翻旧潮簿发现定波四年八月缺三页，钟四娘绳结与周怀安藏页并进，本卷确认缺页但不知内容与去向。"
    after = "旧案缺页线：钟四娘绳结与周怀安藏页并进，崔守拙指认后周怀安交出藏页，旧案重审。"
    names = {"宋九", "钟四", "四娘", "崔守", "守拙"}
    assert without_retelling([after], told_sentences([{"subplots": [before]}]), names, 0)[0] == []
    assert without_retelling([after], told_sentences([{"subplots": [before]}]), names, 0, share=0.85)[0] == [after]
    assert without_retelling([before], told_sentences([{"subplots": [before]}]), names, 0, share=0.85)[0] == []


def test_what_only_the_climax_brings_about_is_kept_out_of_the_way_there():
    project, asked = _project(fixed_dates=[{"date": "八月十八", "event": "大潮"}]), []
    bible = {
        "ending_state": "八月十八大潮早到，塘塌了半截。韩敬斋去职，把压下的三页旧潮簿交到案上。宋九戴枷上路。", "mystery_answers": [],
    }
    before = "七月里宋九在塘外量水，被闸官拦在外头，只好夜里上台守着铜漏。钟四娘替他挡住差役，自己挨了一扁担，还把他藏进灶棚，一连三天给他送饭。"
    after = (
        "八月十八午前，宋九上台敲鼓，盐户扶老携幼往高处走，差役拦不住，祭台上的人也跟着跑。大潮漫过塘顶，天字塘塌了半截，塘上已经没有人。"
        "知府当堂问罪，宋九不辩一句，只求把那天的潮时写进官簿。钟四娘站在堂外数人，一户一户地喊名字，喊到最后一户才肯坐下。"
    )

    def core(synopsis: str) -> dict:
        return {"volume_core": {
            "title": "卷2", "goal": "大潮前把人撤下来", "conflict": "官府不许他说话", "synopsis": synopsis,
            "ending_state": "塘塌了半截，人都在", "bridge_to_next": "全书收束",
        }}

    early = core(before + "韩敬斋低头认了，交出三页旧潮簿。" + after)
    contracts = [_contract(1)["contract"], _contract(2)["contract"]]
    result, _warnings = asyncio.run(
        _service([early, core(before + "韩敬斋把他的折子压在砚台底下。" + after)], asked).master_volume_core(project, bible, contracts, SPECS, 1, [])
    )
    assert "【高潮以后才发生的事（在那之前一件也不能先发生、先办完，只能铺垫）】\n- 韩敬斋去职，把压下的三页旧潮簿交到案上。" in asked[0]
    assert len(asked) == 2 and "这些是八月十八以后才发生的事，写到了那一天前面" in asked[1] and "“交出三页旧潮簿”" in asked[1]
    assert "压在砚台底下" in result["synopsis"]
    # The first volume is not told how the book ends, and a day that is only spoken of is not the day itself.
    asyncio.run(_service([core(before + after)], asked := []).master_volume_core(project, bible, contracts, SPECS, 0, []))
    assert "高潮以后才发生的事" not in asked[0]
    later = consequences(bible["ending_state"], ["宋九", "韩敬斋"])
    assert told_too_early("他算出八月十八大潮早到。韩敬斋认了，交出三页旧潮簿。八月十八，他上了台。", "八月十八", later) == ["韩敬斋认了，交出三页旧潮簿"]
    assert told_too_early("他上了台。韩敬斋认了，交出三页旧潮簿。", "八月十八", later) == []


# -- kept for later -----------------------------------------------------------

def test_a_chapter_is_told_which_of_its_things_belong_to_a_later_one():
    project = _project()
    volume = project["planning"]["volumes"][0]
    volume["beats"] = [
        _beat(1, "宋九在潮房醒来，发现右手断了两指"), _beat(2, "宋九下塘替人打桩"),
        _beat(3, "宋九在衣服夹层里摸到半块木潮牌，明白自己是被人约上台的"),
        _beat(4, "崔守拙说出推宋九的是韩敬斋手下的塘务书吏冯七，那人踩断他手指逼他交出夹层里的东西"),
    ]
    stage = AUTHOR + "他被人踩断手指，那人逼他交出夹层里的东西。塘务书吏站在门口。"
    notes = reserved_notes(project, volume, 1, stage)
    # A later answer is named by its question: the writer must not learn it here.
    assert set(notes) == {"宋九在衣服夹层里摸到半块木潮牌，明白自己是被人约上台的", "“是谁把宋九推下望潮台？”的答案"}
    assert "冯七" not in "".join(notes) and reserved_notes(project, volume, 4, stage) == []
    card = render_contract({"plan": {"goal": "醒来", "reserved": notes}})
    assert "后面的章才发生，本章不能提前写到" in card and notes[0] in card


def test_the_first_chapter_is_checked_against_what_comes_later():
    project = _project()
    project["chapters"] = [{"id": "c1", "title": "醒来", "content": ""}]
    seen = []

    async def model(_settings, messages, **_options):
        seen.append(messages[1]["content"])
        return {"conflicts": [{
            "code": "scene1.outcome", "quote": "他摸到夹层里的半块潮牌", "fact": "宋九在衣服夹层里摸到半块木潮牌",
            "rewrite": "他觉得衣襟比平时硬，没顾上细看",
        }]}, []

    plan = {"goal": "宋九醒来", "scenes": [{"place": "潮房", "choice": "解开衣襟", "outcome": "他摸到夹层里的半块潮牌"}]}
    later = ["第7章（五月二十）：宋九在衣服夹层里摸到半块木潮牌"]
    fixed = asyncio.run(check_plan_facts(project, 0, plan, model, later))
    assert "【留给后面各章的事】\n第7章" in seen[0]
    assert fixed["scenes"][0]["outcome"] == "他觉得衣襟比平时硬，没顾上细看" and fixed["review"]["facts"]
    assert asyncio.run(check_plan_facts(project, 0, plan, model)) is plan and len(seen) == 1
