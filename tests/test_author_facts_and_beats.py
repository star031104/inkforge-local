"""The author's own words through opening, volume planning and the prompts."""
from __future__ import annotations

import asyncio
import re

from app.planning.author_facts import (
    author_units,
    drop_conflicts,
    fallback_author_facts,
    merge_author_text,
    normalize_author_facts,
    numbered_units,
    person_lines,
    required_people,
    rule_entries,
)
from app.planning.beats import (
    chapter_beat_text,
    complete_beats,
    normalize_beats,
    plan_volume_beats,
    render_beats,
    review_beats,
    settle_climax,
    volume_duties,
)
from app.planning.opening import (
    align_cast,
    author_anchors,
    with_opening_day,
    author_member,
    create_opening_steps,
    merge_book_rules,
    merge_world_entries,
    missing_people,
    mystery_threads,
)
from app.planning.rolling_replan import rolling_replan
from app.planning.route_validation import guarded_outcomes, volume_beat
from app.review.focused_critics import block_cap
from app.storage.schema.project import ensure_project_defaults
from app.story.authority_text import NOT_NAMED, SHORT_OF_ROOM, render_people
from app.story.calendar import countdown_lines, days_between, parse_story_dates, runs_backwards
from app.story.epistemics import pick_ledger

SEED = """【主角】
宋九：二十三岁，望潮台潮房书手，欠四十贯赌债。他其实是三十七岁的水文观测员孟川，这件事谁也不知道。
【其他人物】
钟四娘：二十九岁，宇字塘段长，不识字，用绳结记六十二户的工。
崔守拙：六十四岁，左眼失明，看见了推人的人，很晚才说。
【世界规则】
1. 潮历由司潮监每年颁布，私自推算叫私潮，杖八十。
2. 夜里不敲鼓，挂红灯是涨，挂白灯是落。
【谜团】
是谁把宋九推下望潮台？
官定大潮在八月十八未时三刻，真正的大潮早一个时辰。"""


def _ids(units: list[dict], fragment: str) -> list[int]:
    return [item["id"] for item in units if fragment in item["text"]]


def _facts() -> dict:
    units = author_units(SEED)
    return normalize_author_facts({
        "people": [
            {"name": "宋九", "aliases": ["孟川", "不存在的人"], "on_stage": True, "ids": [],
             "hidden_ids": _ids(units, "孟川")},
            {"name": "钟四娘", "aliases": [], "on_stage": True, "ids": []},
            {"name": "赵捕头", "aliases": [], "on_stage": True, "ids": [1]},
        ],
        "rules": [{"title": "潮历", "category": "制度", "keys": ["潮历", "私潮", "火药"], "ids": _ids(units, "潮历")}],
        "mysteries": [{"question": "是谁推了宋九", "ids": _ids(units, "是谁把宋九")}],
        "dates": [{"date": "八月十八", "event": "官定大潮", "ids": _ids(units, "八月十八")},
                  {"date": "九月初九", "event": "编的", "ids": _ids(units, "八月十八")}],
    }, units)


# -- the author's sentences -------------------------------------------------

def test_sentences_keep_their_heading_owner_and_wording():
    units = author_units(SEED)
    assert units[0] == {"id": 1, "section": "主角", "owner": "宋九", "text": "宋九：二十三岁，望潮台潮房书手，欠四十贯赌债。"}
    assert next(item for item in units if "潮历" in item["text"])["text"].startswith("潮历由司潮监")
    assert "（钟四娘）" not in numbered_units(units) and "〔世界规则〕" in numbered_units(units)


def test_grouping_comes_from_the_model_but_the_text_from_the_author():
    facts = _facts()
    assert [item["name"] for item in facts["people"]] == ["宋九", "钟四娘", "崔守拙"], "nobody the author did not name"
    lead = facts["people"][0]
    assert lead["aliases"] == ["孟川"]
    public, hidden = person_lines(facts, lead)
    assert "".join(public) == "二十三岁，望潮台潮房书手，欠四十贯赌债。" and "三十七岁的水文观测员" in "".join(hidden)
    titles = {item["title"]: item for item in rule_entries(facts)}
    assert titles["潮历"]["keys"] == ["潮历", "私潮"] and "杖八十" in titles["潮历"]["content"]
    assert "红灯是涨" in titles["世界规则"]["content"], "a rule the model skipped still becomes a setting"
    assert [item["date"] for item in facts["dates"]] == ["八月十八"]


def test_the_day_the_story_begins_is_one_of_its_dates():
    """The sorting left 五月初三 out as no event at all, and the tables of the whole book began with the day a debt was due."""
    told = "【时间】故事从定波七年五月初三开始，写到八月十八大潮当天和之后几天结束。\n【旧事】定波四年八月十七也出过一次决口。\n欠赌坊的账六月三十到期。"
    units = author_units(told)
    due = {"date": "六月三十", "event": "还债", "ids": _ids(units, "六月三十")}
    assert [item["date"] for item in normalize_author_facts({"dates": [due]}, units)["dates"]] == ["定波七年五月初三", "六月三十"]
    given = {"date": "五月初三", "event": "醒来", "ids": _ids(units, "五月初三")}
    assert [item["event"] for item in normalize_author_facts({"dates": [given, due]}, units)["dates"]] == ["醒来", "还债"], "named once"
    project = {"production_spec": told, "planning": {"fixed_dates": [{"date": "六月三十", "event": "还债"}], "volumes": []}}
    named = with_opening_day(project)
    assert named["planning"]["fixed_dates"][0] == {"date": "定波七年五月初三", "event": "故事开始"} and with_opening_day(named) is named
    assert len(project["planning"]["fixed_dates"]) == 1
    for other in ("没有写日子。", "欠赌坊的账从三月初五开始算利息。"):
        assert with_opening_day({**project, "production_spec": other})["planning"] == project["planning"]


def test_headings_decide_when_the_model_fails():
    facts = fallback_author_facts(author_units(SEED))
    assert {"宋九", "钟四娘", "崔守拙"} == {item["name"] for item in required_people(facts)}


def test_model_text_may_add_but_not_contradict():
    merged = merge_author_text(["二十九岁，不识字。"], "她今年已经三十五岁了。她爱唱号子，嗓门很大。她手下管着八百户人家。", 200)
    assert merged == "二十九岁，不识字。她爱唱号子，嗓门很大。"
    believes = "他相信说出真相朝廷就会停掉修塘银子，死的人会更多。"
    half_new = merge_author_text([believes], f"{believes[:-1]}；三年前压数是他亲手签的字。", 200, "三年前压下死亡人数")
    assert half_new == f"{believes}三年前压数是他亲手签的字。", "the half the author has said is not said twice"
    assert drop_conflicts("脸上有疤，约四十岁，走路快。", "二十九岁") == "脸上有疤，走路快。"
    assert drop_conflicts("手下有三千民夫。", "二十九岁", "三千民夫修塘") == "手下有三千民夫。"


def test_cast_uses_the_authors_names_and_nobody_is_left_out():
    facts = _facts()
    cast = align_cast([{"name": "钟四娘", "role": "段长"}, {"name": "孟川", "role": "主角"}, {"name": "宋九", "role": "重复"}], facts)
    assert [item["name"] for item in cast] == ["宋九", "钟四娘"]
    missing = missing_people(cast, facts)
    assert [item["name"] for item in missing] == ["崔守拙"]
    assert author_member(facts, missing[0])["role"] == "六十四岁"


def test_world_and_rules_put_the_author_first():
    written = rule_entries(_facts())
    merged = merge_world_entries(written, [
        {"title": "潮历", "content": "重复的条目"},
        {"title": "工钱", "content": "民夫一日四十文，欠四十贯的人要做三年。"},
        {"title": "空的", "content": ""},
    ], SEED)
    assert merged[0]["source"] == "author" and [item["title"] for item in merged].count("潮历") == 1
    assert merged[-1] == {"title": "工钱", "content": "民夫一日四十文，欠四十贯的人要做三年。"}
    rules = merge_book_rules("1. 不写系统和法术\n- 手伤慢慢好", ["不写系统和法术。", "官话和土话要分开"]).splitlines()
    assert rules == ["不写系统和法术", "手伤慢慢好", "官话和土话要分开"]


def test_mysteries_and_anchors_are_kept_in_the_authors_words():
    threads = mystery_threads(_facts(), lambda: "t1")
    assert threads[0]["source"] == "author" and threads[0]["stakeholders"] == ["宋九"]
    project = {"production_spec": SEED + "补充。" * 40}
    anchors = author_anchors([
        {"text": "宋九是水文观测员孟川", "words": ["孟川", "外星人"]}, {"text": "编的", "words": ["飞船"]}, {"text": "", "words": ["孟川"]},
    ], project)
    assert anchors == [{"text": "宋九是水文观测员孟川", "words": ["孟川"]}]


def test_opening_steps_carry_the_authors_text_and_survive_a_bad_reply():
    seen: list[str] = []

    async def completion(_settings, messages, **options):
        text = messages[-1]["content"]
        seen.append(text)
        if "按句编号的作者设定" in text:
            raise ValueError("不是 JSON")
        if "必须收入名单" in text:
            return {"characters": [{"name": "宋九", "role": "主角", "narrative_function": "a", "relationship_seed": "b",
                                    "core_conflict": "c"}]}, []
        result = {"name": "改了名", "role": "别的", "description": "他四十岁。他夜里常醒。", "secrets": "", "personality": "寡言",
                  "aliases": []}
        return result, []

    steps = create_opening_steps(completion)
    project, config = ensure_project_defaults({"id": "p", "title": "潮信"}), {"seed": SEED, "preferences": "不写法术"}
    facts, warnings = asyncio.run(steps.author_facts(project, config))
    assert warnings and {item["name"] for item in facts["people"]} >= {"宋九", "钟四娘"}
    cast, _warnings = asyncio.run(steps.seed_cast(project, config, {}, facts))
    assert {"宋九", "钟四娘", "崔守拙"} <= {item["name"] for item in cast["characters"]}
    card, _warnings = asyncio.run(steps.character_card(project, config, {}, cast["characters"], cast["characters"][0], facts))
    assert card["name"] == "宋九" and card["description"].startswith("二十三岁") and "四十岁" not in card["description"]
    assert all("作者原文（最高依据" in text for text in seen[1:])


def test_the_first_page_leaves_open_what_the_author_leaves_open():
    """Written in one breath it named the culprit and the man behind him, and cards, bible and ending took them over."""
    seen: list[tuple[str, str, str]] = []

    async def completion(_settings, messages, **options):
        seen.append((messages[0]["content"], messages[1]["content"], options.get("think", "")))
        return {"title": "潮信"}, []

    steps = create_opening_steps(completion)
    project, config = ensure_project_defaults({"id": "p", "title": "潮信"}), {"seed": SEED, "target_chapters": 30}
    asyncio.run(steps.seed_brief(project, config, {"mysteries": [{"question": "是谁推的宋九？", "ids": [1]}]}))
    asyncio.run(steps.seed_brief(project, config, {"mysteries": []}))
    system, told, think = seen[0]
    assert "【作者留着没有说的（后面有一步专门想答案，这里不写答案）】\n- 是谁推的宋九？" in told and think
    assert "不新起一个人来当答案" in system and "作者留着没有说的" not in seen[1][1]


# -- calendar ---------------------------------------------------------------

def test_story_dates_are_compared_across_years_and_eras():
    first, second = parse_story_dates("定波七年五月初三至八月十八")
    assert (first.year, first.month, first.day, second.month, second.day) == (7, 5, 3, 8, 18)
    assert days_between("五月初三", "五月廿三") == 20 and days_between("定波六年腊月三十", "定波七年正月初一") == 1
    assert days_between("腊月二十", "正月初五") == 15 and runs_backwards("五月初十", "五月初二")
    assert days_between("定波七年五月初三", "永和元年五月初三") is None and parse_story_dates("三个月后") == []
    assert countdown_lines("五月初三", [{"date": "八月十八", "event": "大潮"}]) == ["八月十八（大潮）：还有约 105 天"]
    assert countdown_lines("五月初三", [{"date": "定波四年八月十七", "event": "旧灾"}]) == []


# -- beat sheet -------------------------------------------------------------

def _book() -> dict:
    volumes = [
        {"id": "v1", "number": 1, "title": "上卷", "chapter_start": 1, "chapter_end": 4, "time_span": "定波七年五月",
         "goal": "站稳脚跟", "turning_points": ["钥匙易手"], "subplots": [], "chapters": [],
         "beats": [{"number": 4, "date": "定波七年五月二十", "event": "宋九当众报出第一次潮时", "turns": [], "duties": []}]},
        {"id": "v2", "number": 2, "title": "下卷", "chapter_start": 5, "chapter_end": 14, "goal": "石塘保住", "conflict": "提前开塘",
         "ending_state": "大潮过去，他留在塘上", "irreversible_change": "一百一十八人的名字刻上石碑", "bridge_to_next": "",
         "turning_points": ["说出私潮", "大潮早到"], "subplots": ["廖三的债：到期来讨"], "chapters": []},
    ]
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "planning": {
            "volumes": volumes, "fixed_dates": [{"date": "八月十八", "event": "官定大潮"}],
            "master": {"mystery_answers": [{"question": "谁推的人", "truth": "监工推的", "reveal": "下卷中段"}]},
        },
        "characters": [{"id": "a", "name": "宋九", "role": "书手"}, {"id": "b", "name": "廖三", "role": "放债人"}],
    })


def _beat(number: int, date: str, event: str, **extra) -> dict:
    return {"number": number, "date": date, "scene": "塘上正在下雨", "event": event, "method": f"办法{number}", "covers": [], "reader_learns": "读者知道他为什么着急",
            "climax": False, **extra}


EVENTS = [
    "廖三上门讨债，宋九当掉棉袄换十天", "钟四娘带他下塘摸石缝", "宋九对塘务通判说出私潮", "豆子夜里走丢，全塘举灯去找",
    "崔守拙承认看见推人的手", "民夫罢工，宋九替他们垫了工钱", "知府限他三天拿出凭据", "大潮提前压上石塘，众人堵口",
    "退潮后清点死伤和缺口", "一百一十八个名字刻上石碑",
]


def test_beat_sheet_problems_are_named():
    duties = [{"code": "T1", "kind": "T", "text": "说出私潮"}, {"code": "D1", "kind": "D", "text": "八月十八：官定大潮"}]
    beats = [
        _beat(5, "五月二十五", EVENTS[0], method="当面求人"),
        _beat(6, "五月十五", EVENTS[0], method="当面求人"),
        _beat(7, "", "短", method="当面求人"),
        *[_beat(number, "六月初一", EVENTS[number - 5]) for number in range(8, 15)],
    ]
    text = "；".join(review_beats(beats, duties, span=(5, 14), final=True, before="定波七年五月二十", earlier=[EVENTS[4]]))
    for part in ("第 7 章没有写出具体事件", "T1 说出私潮", "第 6 章的日期", "第 7 章没有写清日期", "第 6 章和第 5 章写的是同一件事",
                 "第 9 章重复了前面各卷", "连续用“当面求人”推进", "高潮要放在第"):
        assert part in text, part


def test_code_places_what_the_model_left_out_and_leaves_room_for_an_ending():
    beats = [_beat(number, f"七月初{number - 4}", EVENTS[number - 5]) for number in range(5, 15)]
    beats[-1]["date"] = "八月二十"
    duties = [{"code": "T1", "kind": "T", "text": "说出私潮"}, {"code": "T2", "kind": "T", "text": "大潮早到"},
              {"code": "D1", "kind": "D", "text": "八月十八：官定大潮"}, {"code": "E1", "kind": "E", "text": "结局"}]
    complete_beats(beats, duties, span=(5, 14), final=True)
    placed = {code: item["number"] for item in beats for code in item["covers"]}
    assert set(placed) == {"T1", "T2", "D1", "E1"} and placed["D1"] == placed["E1"] == 14 and placed["T1"] < placed["T2"] < 14
    settle_climax(beats, span=(5, 14), final=True)
    climax = [item["number"] for item in beats if item["climax"]]
    assert len(climax) == 1 and 10 <= climax[0] < 14


def test_volume_beats_are_dated_and_survive_a_bad_model():
    project = _book()
    volume = project["planning"]["volumes"][1]
    assert {item["kind"] for item in volume_duties(project, volume)} >= {"T", "S", "D"}

    async def good(_settings, messages, **_options):
        rows = [_beat(number, f"{'六七八'[(number - 5) // 4]}月初{number - 4 if number < 14 else 9}", EVENTS[number - 5]) for number in range(5, 15)]
        codes = re.findall(r"^\W*([TSDMPE]\d+)", messages[1]["content"], re.M)
        for position, code in enumerate(dict.fromkeys(codes)):
            rows[position % 8]["covers"].append(code)
        rows[7]["climax"] = True
        return {"beats": rows}, []

    beats, _warnings = asyncio.run(plan_volume_beats(project, volume, good))
    assert [item["number"] for item in beats] == list(range(5, 15)) and beats[0]["date"].startswith("定波七年")
    assert sum(item["climax"] for item in beats) == 1 and "说出私潮" in [turn for item in beats for turn in item["turns"]]

    async def broken(*_args, **_options):
        raise ValueError("不是 JSON")

    beats, warnings = asyncio.run(plan_volume_beats(project, volume, broken))
    assert len(beats) == 10 and warnings and {turn for item in beats for turn in item["turns"]} == {"说出私潮", "大潮早到"}


def test_splitting_a_volume_again_keeps_what_is_written():
    project = _book()
    volume = project["planning"]["volumes"][1]
    project["chapters"] = [
        {"id": f"c{number}", "title": f"章{number}", "content": "正文。" * 60 if number < 6 else "",
         "summary": "四娘把半份抄本还给宋九。" if number == 5 else ""} for number in range(1, 9)
    ]
    asked = []

    async def model(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        return {"beats": [_beat(number, "七月初一", EVENTS[number - 5]) for number in range(5, 15)]}, []

    beats, _warnings = asyncio.run(plan_volume_beats(project, volume, model))
    # Neither the happenings nor the sheet may bring back what is already written.
    assert "- 四娘把半份抄本还给宋九。" in asked[0] and "第5章：四娘把半份抄本还给宋九。" in asked[1]
    assert beats[0]["event"] == "四娘把半份抄本还给宋九。" and beats[1]["event"] == EVENTS[1]


def test_only_the_planner_sees_the_truth_and_the_chapter_sees_its_neighbours():
    project = _book()
    volume = project["planning"]["volumes"][1]
    volume["beats"] = [
        {**_beat(number, "七月初一", EVENTS[number - 5]), "turns": [], "duties": ["廖三来讨债"] if number == 6 else []}
        for number in range(5, 15)
    ]
    text = render_beats(volume, 6)
    assert EVENTS[1] in text and EVENTS[0] in text and "必须写到：廖三来讨债" in text and "本章不得写到" in text
    planner = chapter_beat_text(project, volume, 6)
    assert "监工推的" in planner and "现场：塘上正在下雨" in planner and "自己的缘故" not in planner
    project["planning"]["master"]["reasons"] = ["监工：怕停工，工钱都压在他手里", "没有写进谜底的人：不提"]
    whole = chapter_beat_text(project, volume, 6)
    assert "只是不说破）：监工：怕停工，工钱都压在他手里" in whole and "没有写进谜底的人" not in whole, "why he did it steers what he does from the start"
    # The chapter planner sees everything the volume keeps for later, not only the next chapter.
    assert "提前发现" in planner and EVENTS[2] in planner and EVENTS[9] in planner and EVENTS[0] not in planner
    assert volume_beat(volume, 99) == {} and render_beats({"beats": []}, 6) == ""
    assert normalize_beats({"beats": [{"number": "第5章", "event": "x"}, "坏的"]}, [5, 6], set())[1]["event"] == ""


def test_results_are_guarded_until_the_climax():
    volume = {**_book()["planning"]["volumes"][1], "beats": [{"number": 12, "climax": True, "turns": [], "duties": []}]}
    assert "大潮过去，他留在塘上" in guarded_outcomes(volume, 8)
    assert guarded_outcomes(volume, 12) == [] and guarded_outcomes(volume, 14) == []


def test_replanning_knows_the_dates_and_what_is_already_done():
    project = _book()
    volume = project["planning"]["volumes"][1]
    volume["beats"] = [{"number": 7, "date": "七月初三", "event": "豆子夜里走丢", "turns": [], "duties": ["全塘举灯"]}]
    volume["chapters"] = [
        {"id": f"r{number}", "number": number, "title": f"路{number}", "goal": f"目标{number}", "conflict": "难", "turning_point": "转",
         "ending_hook": "钩"} for number in range(5, 9)
    ]
    project["chapters"] = [
        {"id": f"c{number}", "title": f"章{number}", "content": "正文。" * 60 if number < 6 else "", "summary": "交出钥匙。" if number < 6 else "",
         "volume_id": "v2" if number > 4 else "v1", "route_id": f"r{number}" if number > 4 else "",
         "route": dict(volume["chapters"][number - 5]) if number > 4 else {}} for number in range(1, 9)
    ]
    project["memory"]["item_events"] = [{"item": "潮房钥匙", "state": "transferred", "holder": "陈书手", "chapter_number": 5}]
    project["memory"]["timeline"] = [{"time": "七月初一", "event": "钥匙交给陈书手", "chapter_number": 5}]
    seen: list[str] = []

    async def completion(_settings, messages, **_options):
        seen.append(messages[-1]["content"])
        return {"conflicts": []}, []

    asyncio.run(rolling_replan(ensure_project_defaults(project), 4, {}, completion))
    for part in ("第7章｜七月初三：豆子夜里走丢｜必须写到：全塘举灯", "八月十八（官定大潮）", "潮房钥匙", "钥匙交给陈书手"):
        assert part in seen[0], part


# -- what planners and critics read -----------------------------------------

def test_people_of_the_chapter_come_first_and_whole():
    crowd = [{"id": f"x{number}", "name": f"路人{number}号", "role": "闲人", "description": "站在塘边看热闹。" * 20} for number in range(12)]
    project = ensure_project_defaults({"id": "p", "title": "书", "characters": [
        {"id": "a", "name": "宋九", "role": "书手", "description": "右手两指断。", "secrets": "他是孟川。"}, *crowd,
        {"id": "z", "name": "钟四娘", "role": "段长", "description": "不识字。", "last_state_chapter_number": 9, "state": "已经离开"},
    ]})
    text = render_people(project, "钟四娘拦住宋九", 5, 1500, secrets=True)
    assert text.index("【宋九】") < text.index("【钟四娘】") < text.index("路人0号") and "不识字。" in text and "他是孟川" in text
    assert "已经离开" not in text and "来自后面的第 9 章" in text and len(text) <= 1500
    assert "他是孟川" not in render_people(project, "钟四娘拦住宋九", 5, 1500)


def test_nobody_in_the_scene_loses_his_card_and_who_has_least_to_do_gets_the_short_one():
    """She was told who he is, and the step that worked out how she takes it had the guard's card and not hers."""
    def person(name: str, **extra) -> dict:
        return {
            "id": name, "name": name, "role": "塘上的人", "description": f"{name}在塘上过了二十年，识得水。" * 14, "voice": f"{name}说话短",
            "personality": f"{name}不肯轻信", "goal": f"{name}要守住塘", "secrets": f"{name}藏着一页纸",
            "knowledge_ledger": [{"text": f"{name}听说过第{number}件事" * 3, "chapter_number": number} for number in (1, 2, 3)], **extra,
        }

    project = ensure_project_defaults({"id": "p", "title": "书", "characters": [
        person("宋九"), person("闸官"), person("塘丁"), person("钟四娘"), person("路人"),
    ]})
    scene = "塘丁坐在门槛上，闸官走了。钟四娘拦住宋九，钟四娘问他，钟四娘不信，塘丁探头看"

    def cards(limit: int) -> dict[str, str]:
        text = render_people(project, scene, 5, limit, secrets=True)
        assert len(text) <= limit
        return {part[1:].split("】")[0]: part for part in text.split("\n\n") if part.startswith("【")} | {"": text}

    whole = cards(9000)
    assert list(whole)[:4] == ["宋九", "钟四娘", "塘丁", "闸官"] and all("后来得知" in whole[name] for name in list(whole)[:4])
    tight = cards(1450)
    assert list(tight)[:4] == ["宋九", "钟四娘", "塘丁", "闸官"], "nobody the scene names is left out"
    assert "后来得知" in tight["宋九"] and "后来得知" in tight["钟四娘"] and "后来得知" not in tight["闸官"]
    for kept in ("闸官说话短", "闸官不肯轻信", "闸官要守住塘", "闸官藏着一页纸"):
        assert kept in tight["闸官"], kept
    assert "识得水\n" in tight["闸官"], "cut where a clause ends"
    narrow = cards(900)[""]
    short, absent = narrow.index(SHORT_OF_ROOM), narrow.find(NOT_NAMED)
    assert short < narrow.index("- 闸官：塘上的人") and (absent < 0 or narrow.index("- 闸官：塘上的人") < absent), "he is in the chapter"


def test_knowledge_is_picked_by_the_scene_and_the_latest():
    ledger = [{"text": f"第{number}件小事", "chapter_number": number} for number in range(1, 30)]
    ledger.insert(2, {"text": "裴让之在收旧潮簿", "chapter_number": 2})
    picked = [item["text"] for item in pick_ledger(ledger, "裴让之来问旧潮簿", 6)]
    assert "裴让之在收旧潮簿" in picked and "第29件小事" in picked and len(picked) == 6


def test_cloud_critics_read_more_than_local_ones():
    assert block_cap("characters", roomy=True) > block_cap("characters") > block_cap("characters", merged=True)
