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
    IN_REACH,
    NOT_HERE,
    SAFE,
    STEPS,
    WITH_IT,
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
COMES = {
    "kind": BY_ITSELF, "results": [BEFORE, BEFORE, WITH_IT, BEFORE], "when": "午时初刻", "over": "潮头退后",
    "stands": [
        {"who": "孟川", "where": "塘后的高坡上，左臂还被差役架着", "reach": SAFE},
        {"who": "知府、裴让之", "where": "坡顶的石栏边，看得见整段塘面", "reach": SAFE}, {"who": "韩敬斋", "where": "坡道半腰，走在最后一个", "reach": SAFE},
    ],
    "does": "不去看韩敬斋，只盯着案上那只铜漏的浮箭", "far": "先是坡下的狗不叫了，豆子头一个转过脸去",
    "near": "塘面的浮土自己跳起来，祭台上的烛火齐齐往里倒", "here": "潮头比石塘还高出半截，眨眼就从塘那头压到了祭台跟前",
    "strikes": "头一个撞上的是祭台的石脚，闷响从脚底传上来，牙根发麻", "takes": "官历先被掀到半空，翻了两页落进浑水里，再没有浮上来",
    "left": "石案剩了三条腿，水从阶上一级一级往回流，知府头一个往下走",
}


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


def _settle(*answers: dict, plan: dict = PLAN, project: dict | None = None, index: int = 10) -> tuple[dict, list[dict]]:
    """The plan after these answers, one after the other, and what was asked."""
    asked, left = [], list(answers)

    async def completion(_settings, messages, *, validate=None, **options):
        asked.append({"system": messages[0]["content"], "user": messages[1]["content"], "faults": [], **options})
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
    assert "【这一场里的事】\n1. 知府喝令敲锣\n2. 民夫退尽，六十二户上高墩\n3. 大潮午时初刻到，只冲走祭器\n4. 他做的：把铜漏的浮箭指给裴让之看" in asked["user"]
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


@pytest.mark.parametrize("kind", [BY_HANDS, NOT_HERE, ""])
def test_what_people_bring_about_themselves_is_left_to_the_exchange(kind):
    plan, [asked] = _settle({**COMES, "kind": kind})
    assert plan == {**PLAN, "arrival": {}} and asked["faults"] == []


def test_a_scene_with_nothing_else_in_it_stays_one_and_gets_its_order():
    alone = {**PLAN, "scenes": normalize_scenes([{**ORDER, "outcome": "大潮午时初刻到，只冲走祭器"}, CONFESSES])}
    plan, _asked = _settle({**COMES, "results": [WITH_IT, WITH_IT, WITH_IT]}, plan=alone)
    assert plan["scenes"] == alone["scenes"] and plan["arrival"]["scene"] == 1
    assert results_of("大潮午时初刻到，只冲走祭器。") == ["大潮午时初刻到", "只冲走祭器"] and results_of("") == []


FLOOD = {
    "when": "八月十八午时初刻至潮退", "place": "祭台前湿沙", "want": "当众认下私潮", "obstacle": "知府没有应声", "starts": "孟川", "cost": "罪名落实", "size": "普通",
    "choice": "潮头冲走祭器后，他把左手按在湿沙上，说午时初刻是宋九推的，私潮宋九认", "outcome": "潮头午时初刻到，只冲走祭器；知府见与所报相合，没应声，只叫两名差役站到他两边",
    "by": "孟川看铜漏的浮箭正指午时初刻；知府看见潮头与所报相合", "tells": "知府不认功，宋九当众认下私潮",
}


def test_what_he_does_when_it_has_passed_is_a_scene_after_it():
    alone = {**PLAN, "scenes": normalize_scenes([{**ORDER, "outcome": "知府喝令敲锣；民夫退尽，六十二户上高墩"}, FLOOD])}
    stands = [*COMES["stands"], {"who": "钟四娘", "where": "内高墩上", "reach": SAFE}]
    plan, [asked] = _settle({**COMES, "results": [WITH_IT, AFTER, AFTER], "stands": stands}, plan=alone)
    order, tide, confession = plan["scenes"]
    assert plan["arrival"]["scene"] == 2 and order == alone["scenes"][0] and not asked["faults"]
    assert tide["outcome"] == "潮头午时初刻到，只冲走祭器" and tide["choice"].startswith("孟川不去看韩敬斋") and tide["by"] == "孟川看铜漏的浮箭正指午时初刻"
    assert (confession["when"], confession["cost"], confession["choice"]) == ("潮头退后", "罪名落实", FLOOD["choice"])
    assert confession["outcome"] == "知府见与所报相合，没应声，只叫两名差役站到他两边" and confession["by"] == "知府看见潮头与所报相合" and confession["tells"] == FLOOD["tells"]
    both = {**PLAN, "scenes": normalize_scenes([{**FLOOD, "outcome": f"知府喝令敲锣；{FLOOD['outcome']}"}])}
    order, tide, confession = _settle({**COMES, "results": [BEFORE, WITH_IT, AFTER, AFTER]}, plan=both)[0]["scenes"]
    assert order["choice"] == order["outcome"] == "知府喝令敲锣" and tide["outcome"] == "潮头午时初刻到，只冲走祭器" and confession["choice"] == FLOOD["choice"]


def test_a_last_line_of_the_flood_makes_no_scene_of_its_own():
    alone = {**PLAN, "scenes": normalize_scenes([{**ORDER, "outcome": "大潮午时初刻到，只冲走祭器；知府没有作声"}, CONFESSES])}
    plan, _asked = _settle({**COMES, "results": [WITH_IT, AFTER, WITH_IT]}, plan=alone)
    assert plan["scenes"] == alone["scenes"] and plan["arrival"]["scene"] == 1
    plan, _asked = _settle({**COMES, "results": [BEFORE, BEFORE, WITH_IT, AFTER]})
    assert [scene["outcome"] for scene in plan["scenes"][:2]] == ["知府喝令敲锣；民夫退尽，六十二户上高墩", "大潮午时初刻到，只冲走祭器"], "nothing comes of the deed after it"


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
    ({"results": [BEFORE, WITH_IT]}, "results 要正好 4 个词"),
    ({"results": [BEFORE, BEFORE, BEFORE, BEFORE]}, "第 3 条“大潮午时初刻到，只冲走祭器”写的就是它到了"),
    ({"results": [BEFORE, BEFORE, AFTER, AFTER]}, "第 3 条“大潮午时初刻到，只冲走祭器”写的就是它到了"),
    ({"stands": COMES["stands"][:2]}, "stands 里没有韩敬斋"), ({"stands": []}, "stands 里没有孟川、裴让之、韩敬斋"),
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
    ({"here": "潮头从塘那头压过来，快得像有人一把扯走案上的铺布"}, "“像有人一把扯走案上”是个比方"),
    ({"stands": [*COMES["stands"][:2], {"who": "韩敬斋", "where": "祭台侧，没有退", "reach": IN_REACH}]}, "韩敬斋还在它够得着的地方"),
])
def test_what_is_only_a_blemish_is_asked_for_once_more(change, fault):
    slight = {**COMES, **change}
    plan, [asked] = _settle(slight, COMES)
    assert len(asked["faults"]) == 1 and fault in asked["faults"][0] and plan["arrival"]["here"] == COMES["here"]
    [(key, given)] = change.items()
    for second in (slight, {**COMES, "far": ""}):
        kept = _settle(slight, second)[0]["arrival"][key]
        assert (kept[-1] == given[-1]) if key == "stands" else (kept == given)


def test_one_may_stay_behind_and_a_crowd_with_reasons_may_not():
    crowd = [{"who": who, "where": f"祭台前，为主持祭典没有退，{who}只湿了脚", "reach": IN_REACH} for who in ("孟川", "裴让之", "韩敬斋")]
    kept = _settle({**COMES, "stands": crowd}, {**COMES, "stands": crowd})[0]["arrival"]["stands"]
    assert {item["where"] for item in kept} == {"已经退到它够不着的地方"}
    kept = _settle({**COMES, "stands": [COMES["stands"][0], *crowd[1:]]}, {**COMES, "stands": [COMES["stands"][0], *crowd[1:]]})[0]["arrival"]["stands"]
    assert [item["where"] for item in kept] == [COMES["stands"][0]["where"]] * 3 and {item["reach"] for item in kept} == {SAFE}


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
        assert word not in ARRIVAL_SYSTEM, word
