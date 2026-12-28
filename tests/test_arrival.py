"""What the book has long been running towards comes in a scene of its own, and how it comes is settled beforehand."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.director.prose import scene_instruction
from app.planning.arrival import (
    AFTER,
    ARRIVAL_SYSTEM,
    BEFORE,
    BY_HANDS,
    BY_ITSELF,
    CANNOT_BE,
    HOLDS,
    IN_REACH,
    LEFT_THERE,
    LOST,
    NOT_HERE,
    OUT_OF_REACH,
    REACH_SYSTEM,
    SAFE,
    SHAKEN,
    STEPS,
    WITH_HIM,
    WITH_IT,
    _ground,
    _spot,
    _still_there,
    arrival_note,
    results_of,
    settle_arrival,
)
from app.planning.awaited import awaited, awaited_note
from app.planning.price import main_scene
from app.planning.reader_tasks import scene_lengths
from app.planning.scenes import MAIN, normalize_scenes
from app.planning.standoff import contested
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_contract import build_contract
from app.writing.scene_choice import what_matters

ORDER = {
    "when": "定波七年八月十八午时前一刻至午时初刻", "place": "祭台前", "want": "让知府下令撤人", "obstacle": "知府合着官历不低头，韩敬斋说潮声只是风",
    "choice": "把铜漏的浮箭指给裴让之看", "outcome": "知府喝令敲锣；民夫退尽，六十二户上高墩；大潮午时初刻到，只冲走祭器", "by": "知府低头看见水痕；铜漏的浮箭指到午时初刻",
    "starts": "裴让之", "cost": "官历当众露了差", "size": MAIN, "tells": "知府因水痕才撤典；大潮午时初刻到，只冲走祭器",
}
CONFESSES = {
    "when": "潮头退后", "place": "祭台前湿沙", "want": "当众认下私潮", "obstacle": "知府没有应声", "choice": "左手按在湿沙上，认下私潮",
    "outcome": "知府叫差役站到他两边", "by": "", "starts": "孟川", "cost": "罪名落实", "size": "普通", "tells": "",
}
PLAN = {
    "goal": "祭典在潮头前撤下", "scenes": normalize_scenes([ORDER, CONFESSES]), "pov_character": "孟川",
    "turning_point": "知府低头看见水痕，才合上官历。", "ending_hook": "他把左手按在湿沙上。",
    "thread_actions": ["大潮何时到？：payoff + 八月十八大潮午时初刻到，只冲走祭器。"],
}


def _sorts(*kinds: str) -> list[dict]:
    return [{"no": number, "kind": kind} for number, kind in enumerate(kinds, start=1)]


COMES = {
    "kind": BY_ITSELF, "sorts": _sorts(BEFORE, BEFORE, WITH_IT, BEFORE, BEFORE, BEFORE, BEFORE, BEFORE, WITH_IT, BEFORE, WITH_IT), "when": "午时初刻", "over": "潮头退后",
    "reaches": "祭台连石脚整个没在底下，石案只露一条边；塘后的高坡它上不去",
    "stands": [
        {"who": "孟川", "where": "塘后的高坡上，左臂还被差役架着", "reach": SAFE},
        {"who": "知府、裴让之", "where": "坡顶的石栏边，看得见整段塘面", "reach": SAFE}, {"who": "韩敬斋", "where": "坡道半腰，走在最后一个", "reach": SAFE},
    ],
    "does": "不去看韩敬斋，只盯着案上那只铜漏的浮箭", "far": "先是坡下的狗不叫了，豆子头一个转过脸去",
    "near": "塘面的浮土自己跳起来，祭台上的烛火齐齐往里倒", "here": "潮头比石塘还高出半截，眨眼就从塘那头压到了祭台跟前",
    "strikes": "头一个撞上的是祭台的石脚，闷响从脚底传上来，牙根发麻", "takes": "官历先被掀到半空，翻了两页落进浑水里，再没有浮上来",
    "left": "石案剩了三条腿，水从阶上一级一级往回流，知府头一个往下走",
}
# What somebody finds who only reads the steps: nobody is in its way, and whoever had stayed would be dead.
CLEAR = {"places": [{"n": number, "reach": SAFE} for number in range(1, 5)], "stayed": LOST, "things": []}


def _project(plan: dict | None = None, **card) -> dict:
    chapters = [
        {"id": f"c{number}", "title": "", "content": "官历上八月十八写着未时三刻。" if number == 3 else "天阴着。", "story_date": f"定波七年八月初{'一二三四五六七八九十'[number - 1]}"}
        for number in range(1, 11)
    ]
    return ensure_project_defaults({
        "title": "候潮", "premise": "孟川借了宋九的名字，一直在推算八月十八的大潮。", "settings": {"target_words": 3000},
        "characters": [
            {"name": "孟川", "aliases": ["宋九"], "importance": "main", "role": "书手", "secrets": "六年前晚报了一回，老梁没能撤下来。", **card},
            {"name": "裴让之", "role": "巡使"}, {"name": "韩敬斋", "role": "通判"}, {"name": "钟四娘", "role": "段长"},
        ],
        "chapters": [*chapters, {"id": "c11", "title": "两刻香", "content": "", "story_date": "定波七年八月十八", "plan": plan or deepcopy(PLAN)}],
        "planning": {"fixed_dates": [{"date": "八月十八", "event": "祭潮大典大潮"}], "master": {}},
    })


def _settle(*answers: dict, plan: dict = PLAN, project: dict | None = None, index: int = 10, seen: tuple[dict, ...] = (), looks: list | None = None) -> tuple[dict, list[dict]]:
    """The plan after these answers, one after the other, and what was asked; ``seen`` is what is found in them afterwards."""
    asked, left, found = [], list(answers), list(seen)

    async def completion(_settings, messages, *, validate=None, **options):
        if messages[0]["content"] == REACH_SYSTEM:
            looks.append({"user": messages[1]["content"], **options}) if looks is not None else None
            validate(answer := found.pop(0) if found else CLEAR)
            return answer, []
        asked.append({"system": messages[0]["content"], "user": messages[1]["content"], "more": messages[2:], "faults": [], **options})
        while left:
            try:
                validate(answer := {"arrival": left.pop(0)})
            except ValueError as exc:
                asked[-1]["faults"].append(str(exc))
            else:
                return answer, []
        raise ValueError("nobody answers")

    return asyncio.run(settle_arrival(project or _project(), index, plan, completion)), asked


def test_what_was_half_a_line_of_an_outcome_becomes_a_scene():
    plan, [asked] = _settle(COMES)
    order, tide, confession = plan["scenes"]
    assert order["outcome"] == "知府喝令敲锣；民夫退尽，六十二户上高墩" and order["tells"] == "知府因水痕才撤典" and order["cost"] == ORDER["cost"]
    assert tide["outcome"] == tide["tells"] == "大潮午时初刻到，只冲走祭器" and tide["choice"] == "孟川不去看韩敬斋，只盯着案上那只铜漏的浮箭"
    assert (tide["when"], tide["place"], tide["obstacle"]) == ("午时初刻", "祭台前", "") and confession == PLAN["scenes"][1]
    assert order["when"] == "定波七年八月十八午时前一刻" and order["by"] == "知府低头看见水痕", "in the scene before the clock has not struck yet"
    assert tide["by"] == "铜漏的浮箭指到午时初刻"
    assert len(plan["scene_beats"]) == 3 and "只冲走祭器" in plan["scene_beats"][1] and "只冲走祭器" not in plan["scene_beats"][0]
    row = plan["arrival"]
    assert (row["scene"], row["since"], row["date"], row["who"]) == (2, 3, "八月十八", "孟川") and all(row[key] == COMES[key] for key in STEPS)
    assert [item["who"] for item in row["stands"]] == ["孟川", "知府", "裴让之", "韩敬斋"], "one by one, though they stand together"
    assert asked["system"] == ARRIVAL_SYSTEM and asked["workload"] == "planning" and asked["think"]
    assert "【这一场里的事】\n1. 知府喝令敲锣\n2. 民夫退尽，六十二户上高墩\n3. 大潮午时初刻到，只冲走祭器\n4. 他做的：把铜漏的浮箭指给裴让之看\n5. 他要的：让知府下令撤人" in asked["user"]
    assert "\n9. 凭什么办成：铜漏的浮箭指到午时初刻\n10. 读者弄明白的：知府因水痕才撤典\n11. 读者弄明白的：大潮午时初刻到，只冲走祭器" in asked["user"]
    assert "【在场的人】孟川、裴让之、韩敬斋；" in asked["user"] and "老梁没能撤下来" in asked["user"], "and what he has carried about with him"


def test_the_scene_before_keeps_the_exchange_and_the_new_one_the_weight_of_the_day():
    project = _project()
    plan, _asked = _settle(COMES, project=project)
    scenes = plan["scenes"]
    assert main_scene(scenes, plan) == 1 and contested(plan)[0] == 1 and 2 not in contested(plan)
    assert awaited(project, 10, plan)["scene"] == 2
    chapter = {**project["chapters"][10], "plan": plan}
    talk, tide, confession = scene_lengths(project, 10, chapter, scenes, 3000)
    assert talk > tide > confession
    before = what_matters(project, 10, PLAN)
    assert "来的那一下" in before[0]["moment"] and "知府低头" in before[0]["moment"], "two things to weigh in one scene"
    order, tide = what_matters(project, 10, plan)[:2]
    assert order["moment"] == PLAN["turning_point"] and tide["moment"].startswith("八月十八（祭潮大典大潮）来的那一下") and "知府低头" not in tide["moment"]
    assert order["weight"] == tide["weight"]


def test_the_day_before_is_only_the_way_there_and_the_new_scene_does_not_live_off_the_others():
    project = _project()
    eve = {**ORDER, "when": "定波七年八月十七夜", "place": "潮房后檐", "size": "普通", "cost": ""}
    plan, _asked = _settle(COMES, plan={**PLAN, "scenes": normalize_scenes([eve, *PLAN["scenes"]])}, project=project)
    chapter = {**project["chapters"][10], "plan": plan}
    before, talk, tide, confession = scene_lengths(project, 10, chapter, plan["scenes"], 3000)
    assert 3590 <= before + talk + tide + confession <= 3610 and before < confession < tide < talk
    ordinary = {**plan, "arrival": {}, "scenes": [scene for scene in plan["scenes"] if scene is not plan["scenes"][2]]}
    project["chapters"][10]["story_date"] = "定波七年八月二十"
    elsewhere = [{**scene, "when": scene["when"].replace("八月十八", "八月二十").replace("午时", "申时")} for scene in ordinary["scenes"]]
    assert sum(scene_lengths(project, 10, {**chapter, "plan": {**ordinary, "scenes": elsewhere}}, elsewhere, 3000)) in range(2990, 3011), "any other chapter keeps its length"


@pytest.mark.parametrize("kind", [BY_HANDS, NOT_HERE, ""])
def test_what_people_bring_about_themselves_is_left_to_the_exchange(kind):
    plan, [asked] = _settle({**COMES, "kind": kind})
    assert plan == {**PLAN, "arrival": {}} and asked["faults"] == []


def test_a_scene_with_nothing_else_in_it_stays_one_and_gets_its_order():
    alone = {**PLAN, "scenes": normalize_scenes([{**ORDER, "outcome": "大潮午时初刻到，只冲走祭器"}, CONFESSES])}
    plan, _asked = _settle({**COMES, "sorts": _sorts(WITH_IT, WITH_IT, WITH_IT)}, plan=alone)
    assert plan["scenes"] == alone["scenes"] and plan["arrival"]["scene"] == 1
    assert results_of("大潮午时初刻到，只冲走祭器。") == ["大潮午时初刻到", "只冲走祭器"] and results_of("") == []


FLOOD = {
    "when": "八月十八午时初刻至潮退", "place": "祭台前湿沙", "want": "当众认下私潮", "obstacle": "知府没有应声", "starts": "孟川", "cost": "罪名落实", "size": "普通",
    "choice": "潮头冲走祭器后，他把左手按在湿沙上，说午时初刻是宋九推的，私潮宋九认", "outcome": "潮头午时初刻到，只冲走祭器；知府见与所报相合，没应声，只叫两名差役站到他两边",
    "by": "孟川看铜漏的浮箭正指午时初刻；知府看见潮头与所报相合", "tells": "知府不认功，宋九当众认下私潮",
}


def test_what_he_does_when_it_has_passed_is_a_scene_after_it():
    alone = {**PLAN, "scenes": normalize_scenes([{**ORDER, "outcome": "知府喝令敲锣；民夫退尽，六十二户上高墩"}, FLOOD])}
    plan, [asked] = _settle({**COMES, "sorts": _sorts(WITH_IT, AFTER, AFTER)}, plan=alone)
    order, tide, confession = plan["scenes"]
    assert plan["arrival"]["scene"] == 2 and not asked["faults"]
    assert order == {**alone["scenes"][0], "tells": "知府因水痕才撤典"}, "大潮午时初刻到 is not told in the scene that ends before it"
    assert tide["outcome"] == "潮头午时初刻到，只冲走祭器" and tide["choice"].startswith("孟川不去看韩敬斋") and tide["by"] == "孟川看铜漏的浮箭正指午时初刻"
    assert (confession["when"], confession["cost"], confession["choice"], confession["starts"]) == ("潮头退后", "罪名落实", FLOOD["choice"], "孟川")
    assert confession["outcome"] == "知府见与所报相合，没应声，只叫两名差役站到他两边" and confession["by"] == "知府看见潮头与所报相合" and confession["tells"] == FLOOD["tells"]


def test_old_days_and_what_is_in_his_way_are_not_in_the_air_with_the_flood():
    """Chapter 27 had to tell of 八月十三 while it came, and the lead owned up to it before the flood and once more behind it."""
    before = {**ORDER, "outcome": "知府喝令敲锣，不到一刻退尽", "cost": "孟川当众认私潮；监工记下逃差", "tells": "读者明白大潮午时初刻到与所报合；官历写着未时"}
    comes = {
        **FLOOD, "want": "孟川要确认潮头按午时初刻到，并当众把私潮认在自己身上，不拿功劳求免", "obstacle": "知府没应声，差役围在祭台边",
        "choice": "孟川把左手按在湿沙上，当众认私潮，不求免", "tells": "塘上无人被卷；八月十三当众验牌没有办成，八月十四对上了签", "cost": "被两名差役看住",
    }
    sorts = _sorts(WITH_IT, AFTER, AFTER, WITH_IT, AFTER, WITH_IT, AFTER, WITH_IT, WITH_IT, WITH_IT, WITH_IT)
    plan, [asked] = _settle({**COMES, "sorts": sorts}, plan={**PLAN, "scenes": normalize_scenes([before, comes])})
    first, tide, confession = plan["scenes"]
    assert "孟川要确认潮头按午时初刻到\n" in asked["user"] and "他要的：并当众把私潮认在自己身上，不拿功劳求免" in asked["user"], "two wishes, two lines"
    assert first["cost"] == "监工记下逃差" and first["tells"] == "官历写着未时；八月十三当众验牌没有办成，八月十四对上了签"
    assert (tide["want"], tide["obstacle"], tide["tells"]) == ("孟川要确认潮头按午时初刻到", "", "塘上无人被卷")
    assert confession["want"] == "当众把私潮认在自己身上，不拿功劳求免" and confession["obstacle"] == comes["obstacle"] and confession["choice"] == comes["choice"]


CLEARED = {
    **FLOOD, "when": "八月十八午时初刻前后", "want": "锣响后让人退尽", "obstacle": "百姓挤在坡道口", "starts": "知府", "tells": "三千人都避开了；宋九当众认下私潮",
    "choice": "他把左手按在湿沙上，认下私潮", "outcome": f"三千人退尽，六十二户上高墩；{FLOOD['outcome']}", "cost": "两名差役站到他两边",
}
ALL_THREE = _sorts(BEFORE, WITH_IT, AFTER, AFTER, BEFORE, BEFORE, AFTER, WITH_IT, AFTER, BEFORE, AFTER)


def test_the_last_steps_before_it_belong_to_the_scene_before():
    """不到一刻退尽 was choice and outcome of one small scene, and 两名差役站到他两边 its price, before the flood and again after it."""
    order = {**ORDER, "outcome": "知府喝令敲锣"}
    plan, [asked] = _settle({**COMES, "sorts": ALL_THREE}, plan={**PLAN, "scenes": normalize_scenes([order, CLEARED])})
    first, tide, confession = plan["scenes"]
    assert not asked["faults"] and plan["arrival"]["scene"] == 2
    assert first["outcome"] == "知府喝令敲锣；三千人退尽，六十二户上高墩" and first["choice"] == ORDER["choice"] and first["tells"].endswith("；三千人都避开了")
    assert (tide["want"], tide["obstacle"], tide["cost"]) == ("", "", "") and tide["outcome"] == "潮头午时初刻到，只冲走祭器"
    assert (confession["cost"], confession["obstacle"], confession["tells"]) == ("两名差役站到他两边", "", "宋九当众认下私潮")


def test_without_a_scene_before_it_that_day_they_are_one():
    eve = {**ORDER, "when": "八月十七夜里", "outcome": "知府喝令备锣"}
    plan, _asked = _settle({**COMES, "sorts": ALL_THREE}, plan={**PLAN, "scenes": normalize_scenes([eve, CLEARED])})
    night, cleared, tide, confession = plan["scenes"]
    assert night["outcome"] == "知府喝令备锣" and plan["arrival"]["scene"] == 3
    assert (cleared["when"], cleared["outcome"], cleared["want"], cleared["cost"]) == ("八月十八午时初刻以前", "三千人退尽，六十二户上高墩", "锣响后让人退尽", "")
    assert tide["when"] == "午时初刻" and confession["choice"] == CLEARED["choice"] and confession["starts"] == ""


def test_a_time_of_day_is_a_few_words():
    long = "潮头撞过祭台石脚往坡下泄开，水势一落，人又迈得动步；午时初刻潮到，随即过去"
    alone = {**PLAN, "scenes": normalize_scenes([FLOOD])}
    [_tide, confession] = _settle({**COMES, "sorts": _sorts(WITH_IT, AFTER, AFTER), "over": long}, plan=alone)[0]["scenes"]
    assert confession["when"] == "潮头撞过祭台石脚往坡下泄开"
    [_tide, confession] = _settle({**COMES, "sorts": _sorts(WITH_IT, AFTER, AFTER), "over": long.replace("，", "")}, plan=alone)[0]["scenes"]
    assert confession["when"] == "潮头撞过祭台石脚往坡下泄开水势一落人又迈得动步" or confession["when"] == "午时初刻以后"


def test_a_last_line_of_the_flood_makes_no_scene_of_its_own():
    alone = {**PLAN, "scenes": normalize_scenes([{**ORDER, "outcome": "大潮午时初刻到，只冲走祭器；知府没有作声"}, CONFESSES])}
    plan, _asked = _settle({**COMES, "sorts": _sorts(WITH_IT, AFTER, WITH_IT)}, plan=alone)
    assert plan["scenes"] == alone["scenes"] and plan["arrival"]["scene"] == 1


def test_the_day_is_known_by_the_question_too_and_somebody_looks_at_it_where_no_word_is_shared():
    project = _project()
    asks = {**PLAN, "scenes": normalize_scenes([FLOOD]), "thread_actions": ["八月十八大潮究竟何时到？：payoff + 潮头午时初刻到，官历未时三刻，只冲走祭器。"]}
    day = awaited(project, 10, asks)
    assert day["scene"] == 1 and day["deed"].startswith("潮头午时初刻到")
    silent = {**asks, "thread_actions": [], "scenes": normalize_scenes([{**FLOOD, "outcome": "塘上的人都看见了；知府没应声", "choice": "他把左手按进湿沙，认了", "by": ""}])}
    assert awaited(project, 10, silent) == {} and awaited(project, 10, silent, loosely=True)["scene"] == 1
    assert len(_settle({**COMES, "kind": NOT_HERE}, plan=silent)[1]) == 1
    later = {**silent, "scenes": normalize_scenes([{**FLOOD, "when": "八月十九清早"}])}
    assert awaited(project, 10, later, loosely=True) == {} and not _settle(COMES, plan=later)[1], "but not on another day"


@pytest.mark.parametrize(("change", "fault"), [
    ({"sorts": _sorts(BEFORE, WITH_IT)}, "sorts 里没有第 3、4 条"),
    ({"sorts": _sorts(BEFORE, BEFORE, BEFORE, BEFORE)}, "第 3 条“大潮午时初刻到，只冲走祭器”写的就是它到了"),
    ({"sorts": _sorts(BEFORE, BEFORE, AFTER, AFTER)}, "第 3 条“大潮午时初刻到，只冲走祭器”写的就是它到了"),
    ({"near": ""}, "near 没有写"), ({"does": "看"}, "does 没有写"),
    ({"here": "潮头高出塘面三丈，眨眼就到了祭台跟前"}, "“三丈”资料里没有"),
])
def test_a_coming_that_does_not_hold_goes_back(change, fault):
    plan, [asked] = _settle({**COMES, **change}, COMES)
    assert len(asked["faults"]) == 1 and fault in asked["faults"][0] and plan["arrival"]["here"] == COMES["here"]
    assert _settle({**COMES, **change}, {**COMES, **change})[0] == {**PLAN, "arrival": {}}, "and without a better one the scene is written as planned"


@pytest.mark.parametrize(("change", "fault"), [
    ({"strikes": "水头不高，撞在祭台的石脚上闷响一声"}, "是在说它来得轻"), ({"takes": "祭台上只冲走三只供碗，别的都在原处"}, "是在说它来得轻"),
    ({"here": "潮头如万马奔腾，压到了祭台跟前"}, "“万马奔腾”写哪一回都行"),
    ({"near": "坡下的狗不叫了，豆子转过脸去看"}, "near 把 far 又写了一遍"),
])
def test_what_is_only_a_blemish_is_asked_for_once_more(change, fault):
    slight = {**COMES, **change}
    plan, [asked] = _settle(slight, COMES)
    assert len(asked["faults"]) == 1 and fault in asked["faults"][0] and plan["arrival"]["here"] == COMES["here"]
    [(key, given)] = change.items()
    for second in (slight, {**COMES, "far": ""}):
        assert _settle(slight, second)[0]["arrival"][key] == given


def test_whoever_is_given_no_place_is_out_of_its_way():
    fewer = {**COMES, "stands": COMES["stands"][:2]}
    _plan, [asked] = _settle(fewer, COMES)
    assert "stands 里没有韩敬斋" in asked["faults"][0]
    kept = _settle(fewer, fewer)[0]["arrival"]["stands"]
    assert kept[-1] == {"who": "韩敬斋", "where": OUT_OF_REACH, "reach": SAFE}


def test_everybody_who_was_there_that_day_has_a_place():
    alone = {**PLAN, "scenes": normalize_scenes([ORDER, FLOOD])}
    _plan, [asked] = _settle({**COMES, "sorts": _sorts(WITH_IT, AFTER, AFTER)}, plan=alone)
    assert "【在场的人】孟川、裴让之、韩敬斋；" in asked["user"], "though the scene itself does not speak of them"


def test_nobody_stays_in_its_way_whatever_reason_he_has():
    """要把午时初刻认在自己身上: with two broken fingers he held on to a step under twice his height of water."""
    crowd = [{"who": who, "where": f"祭台前，为主持祭典没有退，{who}只湿了脚", "reach": IN_REACH} for who in ("孟川", "裴让之", "韩敬斋")]
    plan, [asked] = _settle({**COMES, "stands": crowd}, {**COMES, "stands": crowd})
    assert {item["where"] for item in plan["arrival"]["stands"]} == {OUT_OF_REACH} and "还在它够得着的地方，计划里没有写它伤着他" in asked["faults"][0]
    alone = [*COMES["stands"][:2], {"who": "韩敬斋", "where": "祭台石脚前", "reach": IN_REACH}]
    kept = _settle({**COMES, "stands": alone}, {**COMES, "stands": alone})[0]["arrival"]["stands"]
    assert kept[-1] == {"who": "韩敬斋", "where": COMES["stands"][0]["where"], "reach": SAFE}
    buried = {**PLAN, "scenes": normalize_scenes([{**ORDER, "outcome": "知府喝令敲锣；民夫退尽；大潮午时初刻到，卷倒了韩敬斋"}, CONFESSES])}
    plan, [asked] = _settle({**COMES, "stands": alone}, plan=buried)
    assert plan["arrival"]["stands"][-1]["reach"] == IN_REACH and not asked["faults"], "the plan says what becomes of him"


@pytest.mark.parametrize(("given", "kept"), [
    ("潮头高过祭台，白沫先扑上石阶，整面墙似的从海面压到石脚", "潮头高过祭台，白沫先扑上石阶，从海面压到石脚"),
    ("潮头从塘那头压过来，快得像有人一把扯走案上的铺布", "潮头从塘那头压过来"), ("潮头像一堵墙压到祭台跟前", "潮头像一堵墙压到祭台跟前"),
])
def test_a_likeness_that_comes_back_is_taken_out(given, kept):
    plan, [asked] = _settle({**COMES, "here": given}, {**COMES, "here": given})
    assert "是个比方" in asked["faults"][0] and plan["arrival"]["here"] == kept


ON_THE_STEPS = {
    **COMES, "reaches": "石脚没了，石阶还露着", "does": "立在祭台石阶上，盯着铜漏的浮箭，左手按住摊在石阶上的私记",
    "stands": [{"who": who, "where": f"祭台{side}石阶上，看得见塘面", "reach": SAFE} for who, side in (("孟川", ""), ("裴让之", ""), ("韩敬斋", "侧"))],
    "here": "潮头高过石脚，漫上祭台前头的座子", "takes": "座子上那只铜炉整个抬起来，翻过石阶卷进塘里", "left": "祭台前只剩湿沙，铜漏还在原处，孟川头一个走下石阶",
}
REACHED = {"places": [{"n": 1, "reach": IN_REACH}, {"n": 2, "reach": IN_REACH}], "stayed": SHAKEN, "things": [{"n": 1, "after": CANNOT_BE}]}


def test_somebody_else_reads_whether_it_gets_at_them_after_all():
    """它够不着, five times, for five people on the steps the flood 翻过."""
    looks: list[dict] = []
    plan, [first, second] = _settle(ON_THE_STEPS, COMES, seen=(REACHED, CLEAR), looks=looks)
    row = plan["arrival"]
    assert row["here"] == COMES["here"] and row["does"] == COMES["does"] and row["reaches"] == COMES["reaches"] and not first["faults"]
    look = looks[0]
    assert look["user"] == (
        "【它来的几步】\n它到哪里：石脚没了，石阶还露着\n近了：" + COMES["near"] + "\n到跟前：潮头高过石脚，漫上祭台前头的座子\n头一个碰上的：" + COMES["strikes"]
        + "\n带走的：座子上那只铜炉整个抬起来，翻过石阶卷进塘里\n\n【人站的地方】\n1. 祭台石阶上，看得见塘面\n2. 祭台侧石阶上，看得见塘面\n\n【刚撤空的地方】祭台前\n\n"
        "【他这时候】立在祭台石阶上，盯着铜漏的浮箭，左手按住摊在石阶上的私记\n\n【它过去以后】\n1. 铜漏还在原处"
    ), "a place is asked about once, however many stand there, and by nobody's name"
    assert look["think"] and look["workload"] == "planning" and len(looks) == 2 and "【它过去以后】" not in looks[1]["user"]
    before, told = second["more"]
    assert before["role"] == "assistant" and "漫上祭台前头的座子" in before["content"] and told["role"] == "user"
    assert "它还够得着这几处：“祭台石阶上，看得见塘面”（孟川、裴让之）；“祭台侧石阶上，看得见塘面”（韩敬斋）。" in told["content"]
    assert f"没有撤走的人只是{SHAKEN}" in told["content"] and "祭台前整个在它底下" in told["content"] and "“铜漏还在原处”说不通" in told["content"]


def test_where_it_still_gets_at_them_they_are_led_away():
    plan, asked = _settle(ON_THE_STEPS, ON_THE_STEPS, seen=(REACHED, REACHED))
    row = plan["arrival"]
    assert len(asked) == 2 and {(item["where"], item["reach"]) for item in row["stands"]} == {(OUT_OF_REACH, SAFE)}
    assert row["does"] == "盯着铜漏的浮箭" and row["left"] == "祭台前只剩湿沙，孟川头一个走下石阶", "and he holds nothing down on the steps any more"
    half = {**ON_THE_STEPS, "stands": [*ON_THE_STEPS["stands"][:2], {"who": "韩敬斋", "where": "坡顶的石栏边", "reach": SAFE}]}
    seen = {**REACHED, "places": [{"n": 1, "reach": IN_REACH}, {"n": 2, "reach": SAFE}]}
    row = _settle(half, half, seen=(seen, seen))[0]["arrival"]
    assert {item["where"] for item in row["stands"]} == {"坡顶的石栏边"}, "to where somebody is safe already"
    only = {**ON_THE_STEPS, "does": "立在祭台石阶上"}
    assert _settle(only, only, seen=(REACHED, REACHED))[0]["arrival"]["does"] == "望着它来的那一头"


def test_a_second_try_that_is_worse_or_none_at_all_leaves_the_first():
    good = {**REACHED, "stayed": LOST, "things": [{"n": 1, "after": HOLDS}]}
    worse = {**ON_THE_STEPS, "far": "塘外头先有了一阵闷响，豆子转过脸"}
    row = _settle(ON_THE_STEPS, worse, seen=(good, REACHED))[0]["arrival"]
    assert row["far"] == COMES["far"] and "铜漏还在原处" in row["left"] and {item["where"] for item in row["stands"]} == {OUT_OF_REACH}
    assert _settle(ON_THE_STEPS, {**COMES, "kind": NOT_HERE}, seen=(good,))[0]["arrival"]["far"] == COMES["far"]
    away = {**ON_THE_STEPS, "stands": [{**item, "where": f"坡顶第{number}块石头边"} for number, item in enumerate(ON_THE_STEPS["stands"], start=1)]}
    plan, asked = _settle(away, seen=({"places": []},))
    assert plan["arrival"]["stands"] == away["stands"] and len(asked) == 1, "and with nobody to look at it, it is as it was written"


@pytest.mark.parametrize(("where", "place", "ground", "there"), [
    ("退到祭台台基上，铜漏摆在台基边；从那里看得见浮箭", "祭台台基上", "台基", True), ("祭台高处石阶，看得见塘脚", "祭台高处石阶", "石阶", True),
    ("退到祭台左侧台基上", "祭台左侧台基上", "台基", True), ("退到祭台后石脚上，看得见坡道口", "祭台后石脚上", "石脚", True), ("被差役带着退到祭台后高坡，看得见石脚", "祭台后高坡", "高坡", False),
    ("退到祭台右后方的塘坡上", "祭台右后方的塘坡上", "塘坡", False), ("四条坡道口上，拦着不许逆行", "四条坡道口上", "坡道", True),
    ("退到四条坡道口以上的高坡", "四条坡道口以上的高坡", "高坡", False), ("随知府退到内高墩，看得见祭台前", "内高墩", "高墩", False), ("四条坡道外的塘上高处", "四条坡道外的塘上高处", "", False),
])
def test_where_he_stands_and_whether_that_is_what_was_cleared(where, place, ground, there):
    spot = _spot(where)
    assert (spot, _ground(spot), _still_there(spot, "天字塘祭台前与四条坡道口")) == (place, ground, there)


def test_whoever_has_the_same_ground_under_his_feet_goes_with_him():
    """Of five people on the steps the reader names two; and 祭台台基 is a part of what has just been cleared, whatever he says."""
    three = [{"who": who, "where": where, "reach": SAFE} for who, where in (("孟川", "坡脚石阶上"), ("裴让之", "孟川身后石阶"), ("韩敬斋", "坡顶的石栏边"))]
    one = {**CLEAR, "places": [{"n": 1, "reach": "够得着"}, {"n": 2, "reach": "够不着"}, {"n": 3, "reach": "够不着"}]}
    _plan, [_first, second] = _settle({**COMES, "stands": three}, COMES, seen=(one, CLEAR))
    told = second["more"][1]["content"]
    assert "“坡脚石阶上”（孟川）；“孟川身后石阶”（裴让之）。" in told and "坡顶的石栏边" not in told, "with or without 它 in the answer"
    on_it = [{**item, "where": "祭台台基上，看得见塘面"} for item in three]
    for seen in (CLEAR, {"places": []}):
        assert "“祭台台基上，看得见塘面”（孟川、裴让之、韩敬斋）" in _settle({**COMES, "stands": on_it}, COMES, seen=(seen, CLEAR))[1][1]["more"][1]["content"]


def test_what_he_keeps_his_eyes_on_is_with_him():
    """From the slope behind the altar he read the arrow of a clepsydra the flood was over."""
    _plan, [_first, second] = _settle(COMES, COMES, seen=({**CLEAR, "watched": LEFT_THERE}, CLEAR))
    assert "孟川盯着、守着的那样东西还留在它底下的地方" in second["more"][1]["content"]
    for where in (WITH_HIM, "没有这样东西", None):
        assert len(_settle(COMES, seen=({**CLEAR, "watched": where},))[1]) == 1


def test_a_deed_that_says_itself_when_it_is_done_is_done_then():
    """潮头冲走祭器后，他把左手按在湿沙上 was sorted to the flood, and both had one scene again."""
    alone = {**PLAN, "scenes": normalize_scenes([FLOOD])}
    plan, [asked] = _settle({**COMES, "sorts": _sorts(WITH_IT, WITH_IT, WITH_IT)}, plan=alone)
    tide, confession = plan["scenes"]
    assert not asked["faults"] and tide["outcome"] == "潮头午时初刻到，只冲走祭器" and confession["choice"] == FLOOD["choice"] and confession["outcome"].startswith("知府见与所报相合")
    for deed in ("锣响以后，他把左手按在湿沙上，认下私潮", "他把左手按在湿沙上，认下私潮"):
        alone = {**PLAN, "scenes": normalize_scenes([{**FLOOD, "choice": deed}])}
        assert len(_settle({**COMES, "sorts": _sorts(WITH_IT, WITH_IT, WITH_IT)}, plan=alone)[0]["scenes"]) == 1


def test_he_is_not_named_twice():
    assert _settle({**COMES, "does": "孟川他守着案上那只铜漏的浮箭"})[0]["arrival"]["does"] == "守着案上那只铜漏的浮箭"


def test_whom_the_plan_has_hurt_stays_where_it_gets_at_him():
    buried = {**PLAN, "scenes": normalize_scenes([{**ORDER, "outcome": "知府喝令敲锣；民夫退尽；大潮午时初刻到，卷倒了韩敬斋"}, CONFESSES])}
    seen = {"places": [{"n": 1, "reach": SAFE}, {"n": 2, "reach": SAFE}, {"n": 3, "reach": IN_REACH}], "stayed": LOST, "things": []}
    plan, asked = _settle(COMES, plan=buried, seen=(seen,))
    assert len(asked) == 1 and plan["arrival"]["stands"] == [{"who": who, "where": item["where"], "reach": SAFE} for item in COMES["stands"] for who in item["who"].split("、")]


@pytest.mark.parametrize(("line", "found"), [
    ("民夫退尽，六十二户上高墩", True), ("不到一刻退尽，六十二户上高墩", True), ("各段监工领民夫退，百姓上坡", False), ("差役把三千人撤下塘", True), ("镇上的人连夜搬走", True),
    ("疏散全镇老少", True), ("大潮退下去了", False), ("知府撤回呈文", False), ("水退尽，露出旧桩", False), ("他退到阶下", False),
])
def test_the_ground_that_has_just_been_cleared_lies_under_it(line, found):
    alone = {**PLAN, "scenes": normalize_scenes([{**ORDER, "place": "祭台前", "choice": "把浮箭指给裴让之看", "outcome": f"知府喝令敲锣；{line}"}, {**FLOOD, "place": "湿沙上"}])}
    _plan, [asked, *_more] = _settle({**COMES, "sorts": _sorts(WITH_IT, AFTER, AFTER)}, plan=alone)
    assert (f"【刚撤空的地方】祭台前。第 1 场：{line}" in asked["user"]) is found
    assert "【刚撤空的地方】祭台前。第 1 场：民夫退尽，六十二户上高墩" in _settle(COMES)[1][0]["user"]


def test_what_he_is_still_kept_from_does_not_come_with_it():
    knows = _project(kept_from=[{"text": "钟四娘夜里把旧闸的闸板全都卸下来了", "until": 12}], learns_later=["钟四娘夜里把旧闸的闸板全都卸下来了"], learned_upto=10)
    given = {**COMES, "left": "钟四娘夜里把旧闸的闸板全都卸下来了，水从那里退"}
    _plan, [asked] = _settle(given, COMES, project=knows)
    assert "孟川还不知道" in asked["faults"][0]


def test_without_a_day_the_reader_has_waited_for_nobody_is_asked():
    project = _project()
    for chapter in project["chapters"]:
        chapter["content"] = "天阴着。" if chapter["content"] else ""
    plan, asked = _settle(COMES, project=project)
    assert plan == {**PLAN, "arrival": {}} and not asked
    assert _settle(plan=PLAN)[0]["arrival"] == {}, "and when nobody answers the plan is what it was"


def test_once_it_has_come_nobody_waits_for_it_the_day_after():
    project = _project()
    plan, _asked = _settle(COMES, project=project)
    evening = {**PLAN, "scenes": normalize_scenes([{**CONFESSES, "when": "八月十八夜里", "outcome": "知府问起大潮午时初刻到，冲走了哪些祭器"}])}
    project["chapters"].append({"id": "c12", "title": "夜里", "content": "", "story_date": "定波七年八月十八", "plan": evening})
    assert awaited(project, 11, evening)["scene"] == 1, "the plan of the day itself says nothing of a coming"
    project["chapters"][10]["plan"] = plan
    assert awaited(project, 11, evening) == {} and awaited(project, 10, plan)["scene"] == 2
    assert not _settle(COMES, plan=evening, project=project, index=11)[1]


def test_the_writers_of_both_scenes_know_where_everybody_is():
    project = _project()
    plan, _asked = _settle(COMES, project=project)
    day = awaited(project, 10, plan)
    order, tide = arrival_note(day, plan, 1), arrival_note(day, plan, 2)
    assert "这一场它还没有到" in order and "韩敬斋，坡道半腰，走在最后一个" in order and COMES["here"] not in order
    assert "从第 3 章起" in tide and all(COMES[key] in tide for key in STEPS) and "孟川这时候：不去看韩敬斋" in tide and "韩敬斋，坡道半腰" in tide
    assert "它最凶的时候到哪里：祭台连石脚整个没在底下" in tide and "它最凶的时候" not in arrival_note(day, {**plan, "arrival": {**plan["arrival"], "reaches": ""}}, 2)
    after = arrival_note(day, plan, 3)
    assert after.startswith("上一场八月十八的那一下已经过去") and COMES["takes"] in after and COMES["left"] in after and not arrival_note(day, plan, 4)
    assert arrival_note(awaited(project, 10, PLAN), PLAN, 1) == awaited_note(awaited(project, 10, PLAN), 1) != ""
    told = scene_instruction("写", plan["scenes"], 1, "", order, plan)
    assert "下一场才轮到的事" in told and "只冲走祭器" in told.partition("下一场才轮到的事")[2]


def test_the_audit_looks_for_the_day_too():
    project = _project()
    plan, _asked = _settle(COMES, project=project)
    tasks = {item["kind"]: item["text"] for item in build_contract({**project["chapters"][10], "plan": plan})["tasks"]}
    assert COMES["here"] in tasks["等到的这一天"] and "从第 3 章起" in tasks["等到的这一天"]
    assert "等到的这一天" not in {item["kind"] for item in build_contract({**project["chapters"][10], "plan": PLAN})["tasks"]}


def test_the_question_has_nothing_of_any_book_in_it():
    for word in ("潮", "塘", "书手", "盐", "宋九", "鼓", "账", "知府", "孟川", "韩", "牌", "签", "水", "锣", "香", "案", "灯", "祭"):
        assert word not in ARRIVAL_SYSTEM + REACH_SYSTEM, word
