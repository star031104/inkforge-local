"""What somebody finds out himself comes one step after the other, and nobody else says it for him."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.director.prose import scene_instruction
from app.planning.found_out import (
    FOUND_SYSTEM,
    HEARD_OF_IT,
    NOBODY_TO_HIDE_FROM,
    NOT_YET,
    SEEN_HIMSELF,
    STOPPED,
    SUSPECTS,
    found_in,
    found_line,
    found_note,
    settle_findings,
)
from app.planning.price import main_scene
from app.planning.scenes import normalize_scenes
from app.planning.standoff import _in_a_heap, settle_rounds
from app.storage.schema.project import ensure_project_defaults
from app.story.cast import card_names
from app.story.chapter_contract import build_contract, render_contract


def _scene(choice: str, **extra: str) -> dict:
    return {
        "when": "八月十四上午", "place": "档柜前", "want": "查清另外半块牌在谁手里", "obstacle": "书吏不许他翻牌账", "choice": choice,
        "outcome": "收存签归裴让之", "by": "", "starts": "孟川", "cost": "书吏要去报信", "size": "普通", "tells": "", **extra,
    }


SCENES = normalize_scenes([
    _scene("孟川把豆子夜里看见的事说给裴让之", place="潮房门槛"),
    _scene("孟川拿半块牌按到收存签的牌形上，把签交给裴让之收下", obstacle="书吏挡在柜前，伸手来夺", outcome="牌形相合，收存人一栏写着韩敬斋", size="重头戏"),
])
LESSON = "另外半块牌是废闸闸官的，收存人韩敬斋"
PLAN = {
    "goal": "查出另外半块牌由韩敬斋收存", "chapter_type": "revelation", "scenes": SCENES, "pov_character": "孟川", "must_avoid": [],
    "ending_hook": "书吏把柜子重新锁上。",
}
PASSED_ON = {"scene": 1, "who": "孟川", "to": "裴让之", "lead": True, "own": False, "what": "豆子看见韩敬斋夜里拿木头对纸签"}
STEPS = {
    "guess": "疑心过韩敬斋，可是说不出凭什么", "first": "半块牌按到签上的墨线里，缺口一处一处合上",
    "last": "指腹顺着墨迹往下移，在收存人一栏里认出韩敬斋", "shows": "断过的那两根手指压在末一个字上，没有挪开",
    "hides": "书吏", "after": "把签交给裴让之收下",
}
FOUND = {"how": SEEN_HIMSELF, "scene": 2, "who": "宋九", "answer": "另外半块牌由韩敬斋收着", "key": "韩敬斋", **STEPS}
ROW = {key: value for key, value in FOUND.items() if key != "how"} | {"who": "孟川"}


def _project(plan: dict | None = None, answered: int = 1, **card) -> dict:
    return ensure_project_defaults({
        "title": "对牌", "premise": "孟川借了宋九的名字，一直在找另外半块牌。", "settings": {"target_words": 3000},
        "characters": [
            {"name": "孟川", "aliases": ["宋九"], "importance": "main", "role": "书手", **card},
            {"name": "裴让之", "role": "巡使"}, {"name": "韩敬斋", "role": "通判"}, {"name": "书吏", "role": "看柜的"},
        ],
        "chapters": [{"id": "one", "title": "收存人", "content": "", "plan": plan or deepcopy(PLAN)}, {"id": "two", "title": "台上", "content": "", "plan": {}}],
        "planning": {"master": {"mystery_answers": [
            {"question": "另外半块牌在谁手里？", "truth": "在韩敬斋手里。", "reveal_chapter": answered},
            {"question": "是谁把宋九推下望潮台？", "truth": "韩敬斋。", "reveal_chapter": 2},
        ]}},
    })


def _settled(*answers: dict, plan: dict = PLAN, project: dict | None = None, lesson: str = LESSON) -> tuple[dict, list[dict]]:
    """``plan["found"]`` after these answers, one after the other, and what was asked."""
    asked, left = [], list(answers)

    async def completion(_settings, messages, *, validate=None, **options):
        asked.append({"system": messages[0]["content"], "user": messages[1]["content"], "faults": [], **options})
        while left:
            try:
                validate(answer := left.pop(0))
            except ValueError as exc:
                asked[-1]["faults"].append(str(exc))
            else:
                return answer, []
        raise ValueError("nobody answers")

    return asyncio.run(settle_findings(project or _project(), 0, plan, completion, lesson))["found"], asked


def test_the_order_is_settled_with_the_words_of_the_plan():
    found, [asked] = _settled({"found": FOUND})
    assert found == ROW, "by the name on the card"
    assert asked["system"] == FOUND_SYSTEM and asked["workload"] == "planning" and asked["think"]
    assert "第 2 场：" in asked["user"] and "【我们跟着谁看】孟川" in asked["user"]
    assert asked["user"].endswith(f"【读者一直等着的问题】\n另外半块牌在谁手里？\n\n【这一章要让读者明白的】\n{LESSON}"), "and not what the next chapter answers"
    for hides, kept in ((NOBODY_TO_HIDE_FROM, ""), ("书吏，拿袖子遮住", "书吏"), ("崔守拙", ""), ("孟川自己", "")):
        assert _settled({"found": {**FOUND, "hides": hides}})[0]["hides"] == kept, "who is there in the scene, by name and no more"


@pytest.mark.parametrize("how", [SUSPECTS, STOPPED, HEARD_OF_IT, NOT_YET, ""])
def test_a_suspicion_a_closed_door_and_what_he_is_told_are_no_discovery(how):
    """牌账一时核不了 came out as the answer of the seventeenth chapter, and 韩敬斋 five chapters early."""
    found, [asked] = _settled({"found": {**FOUND, "how": how}})
    assert found == {} and asked["faults"] == []


@pytest.mark.parametrize(("change", "fault"), [
    ({"first": "先看见韩敬斋的押，再去对牌形"}, "first 里已经有“韩敬斋”"),
    ({"last": "目光顺着墨迹往下移，停在收存人一栏"}, "last 里没有“韩敬斋”"),
    ({"last": "书吏念出收存人一栏的三个字：韩敬斋"}, "last 是别人“念出”的：换成孟川自己看见"),
    ({"key": "裴让之", "last": "认出裴让之的押"}, "key“裴让之”不是【这一章要让读者明白的】里连着的几个字"),
    ({"key": "韩”“敬斋"}, "不带引号"), ({"guess": ""}, "guess 没有写"),
    ({"guess": "以为藏在六十二户手里"}, "“六十二户”资料里没有"), ({"answer": ""}, "answer 或者 key 没有写"),
])
def test_an_order_that_gives_it_away_or_has_another_say_it_goes_back(change, fault):
    found, [asked] = _settled({"found": {**FOUND, **change}}, {"found": FOUND})
    assert len(asked["faults"]) == 1 and fault in asked["faults"][0] and found == ROW
    assert _settled({"found": {**FOUND, **change}}, {"found": {**FOUND, **change}})[0] == {}, "and without a better one the scene is written as planned"


@pytest.mark.parametrize(("change", "fault", "kept"), [
    ({"shows": "他瞳孔一缩，手停在半空"}, "shows 里的“瞳孔”哪本书里都有", {"shows": ""}),
    ({"shows": ""}, "shows 没有写", {"shows": ""}),
    ({"shows": "撕到一半的空白角翘在指下，人停住"}, "shows 里的“撕”是认出来以后才做的", {"shows": ""}),
    ({"after": "当面直问裴让之是谁派来的"}, "计划的这一场里没有", {"after": ""}),
    ({"last": "指腹摸到收存人三字：韩敬斋"}, "last 里的字是写在纸上的，摸不出来", {}),
    ({"last": "半块牌按到签上的墨线里，缺口一处一处合上，韩敬斋"}, "last 把 first 又做了一遍", {}),
])
def test_what_is_only_a_blemish_is_asked_for_once_more_and_then_left_out(change, fault, kept):
    slight = {**FOUND, **change}
    found, [asked] = _settled({"found": slight}, {"found": FOUND})
    assert len(asked["faults"]) == 1 and fault in asked["faults"][0] and found == ROW
    assert _settled({"found": slight}, {"found": slight})[0] == ROW | change | kept
    assert _settled({"found": slight}, {"found": {**FOUND, "key": "谁"}})[0] == ROW | change | kept, "a worse one does not take the place of a good one"
    assert _settled({"found": slight}, {"found": {"how": SUSPECTS}})[0] == {}, "looking again, he has only a suspicion"


def test_what_is_cut_into_a_thing_can_be_felt():
    felt = {**FOUND, "last": "指腹摸到背面刻的三个字：韩敬斋"}
    assert _settled({"found": felt})[0]["last"] == felt["last"]


@pytest.mark.parametrize(("until", "touched"), [(2, True), (1, False)])
def test_what_later_chapters_open_is_not_touched(until, touched):
    """The chapter that opens it may speak of it; one before that may not."""
    thing = "原来的宋九是被人推下望潮台的"
    project = _project(learns_later=[thing], kept_from=[{"text": thing, "until": until}])
    early = {**FOUND, "last": "认出韩敬斋，原来的宋九是被人推下望潮台的"}
    found, [asked] = _settled({"found": early}, {"found": FOUND}, project=project)
    assert bool(asked["faults"]) is touched and (found["last"] == STEPS["last"]) is touched
    assert not touched or f"孟川还不知道“{thing}”，后面的章才揭开" in asked["faults"][0]


@pytest.mark.parametrize("answer", [{"how": NOT_YET}, {**FOUND, "scene": 7}, {**FOUND, "scene": "2"}, {**FOUND, "who": "裴让之"}, {}])
def test_where_nobody_finds_it_or_not_the_one_we_look_on_with_nothing_is_laid_down(answer):
    found, [asked] = _settled({"found": answer})
    assert found == {} and asked["faults"] == []


def test_a_scene_in_which_he_is_told_is_none_in_which_he_finds_it():
    told = {"scene": 2, "who": "裴让之", "to": "孟川", "lead": False, "own": False, "what": "另外半块牌在韩敬斋手里"}
    assert _settled({"found": FOUND}, plan={**PLAN, "confided": [told]})[0] == {}
    assert _settled({"found": FOUND}, plan={**PLAN, "confided": [PASSED_ON]})[0] == ROW, "what he passes on elsewhere is another matter"


@pytest.mark.parametrize("plan", [
    {**PLAN, "scenes": []}, {**PLAN, "debate": {"question": "牌归谁管"}},
    {**PLAN, "confided": [{**PASSED_ON, "own": True, "what": "他不是原来的宋九"}]},
])
def test_only_a_chapter_that_answers_something_is_asked(plan):
    found, asked = _settled({"found": FOUND}, plan=plan)
    assert found == {} and asked == []


def test_a_question_that_is_paid_off_counts_whatever_the_chapter_is_called():
    plan = {**PLAN, "chapter_type": "escalation", "thread_actions": ["另外半块牌在谁手里：payoff + 收存人是韩敬斋", "赌债：advance"]}
    found, [asked] = _settled({"found": FOUND}, plan=plan, project=_project(answered=2), lesson="")
    assert found == ROW and asked["user"].endswith("【这一章要让读者明白的】\n另外半块牌在谁手里：payoff + 收存人是韩敬斋")
    assert "【读者一直等着的问题】" not in asked["user"]
    assert _settled({"found": FOUND}, project=_project(answered=2)) == ({}, []), "a revelation by name that answers nothing anybody has asked"
    assert _settled({"found": FOUND}, lesson="")[1][0]["user"].endswith("查出另外半块牌由韩敬斋收存\n"), "nobody has said what the chapter is to tell"


def test_a_model_that_fails_costs_nothing():
    async def completion(*_args, **_options):
        raise TimeoutError

    assert asyncio.run(settle_findings(_project(), 0, PLAN, completion))["found"] == {}


def test_what_the_boy_saw_does_not_take_the_room_of_the_name_on_the_slip():
    """The lead told the inspector of it at the door: that became the main scene, and the slip was read out like a list."""
    assert main_scene(SCENES, {**PLAN, "confided": [PASSED_ON]}) == 2
    assert main_scene(SCENES, {**PLAN, "confided": [{**PASSED_ON, "own": True}]}) == 1


def test_the_writer_and_the_critics_are_told_the_order():
    plan = {**deepcopy(PLAN), "found": ROW}
    note = found_note(plan, 2)
    assert note in scene_instruction("写", SCENES, 2, plan=plan) and note not in scene_instruction("写", SCENES, 1, plan=plan)
    steps = [note.index(text) for text in (STEPS["guess"], STEPS["first"], STEPS["last"], STEPS["shows"], STEPS["hides"], STEPS["after"])]
    assert steps == sorted(steps) and "“韩敬斋”由他自己看见，不由旁人替他报" in note and "这一场里不出现“韩敬斋”" in note
    bare = found_note({**plan, "found": {**ROW, "hides": "", "shows": "", "after": ""}}, 2)
    assert "不能看出" not in bare and "停一停：只写看得见的" in bare and "他接着做的" not in bare
    assert found_note(plan, 1) == "" and found_note({}, 1) == "" and found_in({"found": []}, 2) == {}
    [task] = [task for task in build_contract({"plan": plan})["tasks"] if task["kind"] == "自己弄明白"]
    assert "孟川自己弄明白的这件事" in task["text"] and "不由旁人或者旁白先报出来" in task["text"] and task["text"] in render_contract({"plan": plan})
    assert not [task for task in build_contract({"plan": PLAN})["tasks"] if task["kind"] == "自己弄明白"]


def test_the_exchange_around_it_keeps_to_the_order():
    heard = []

    async def completion(_settings, messages, **_options):
        heard.append(messages[1]["content"])
        raise RuntimeError

    asyncio.run(settle_rounds(_project(), 0, {**deepcopy(PLAN), "confided": [PASSED_ON], "found": ROW}, completion))
    assert found_line({"found": ROW}, 2) in heard[0] and "认出“韩敬斋”的那一下单独占孟川的一手" in heard[0]
    assert found_line({"found": ROW}, 1) == ""


def test_the_name_has_a_move_of_its_own():
    """见牌号，牌形缺口朝里；按半牌合缺口，摸到收存人三字韩敬斋，压签撕角，书吏手到纸边 was one move out of six."""
    def moves(*lines: tuple[str, str]) -> list[dict[str, str]]:
        return [{"who": who, "does": does, "with": ""} for who, does in lines]

    alone = moves(("书吏", "挡在柜前，说通判只准开抄目柜"), ("宋九", "半块牌合上墨线，看见收存人一栏写着韩敬斋，手停住"), ("书吏", "伸手来夺"))
    names = card_names(_project())
    assert _in_a_heap(alone, ROW, names) == [] and _in_a_heap(alone, {}, names) == [], "by any of his names"
    crowded = moves(("书吏", "伸手来夺"), ("宋九", "见牌号，按半牌合缺口，看见韩敬斋三个字，压住签，撕下一角"))
    assert "一手里挤了好几件事" in _in_a_heap(crowded, ROW, names)[0]
    assert "由书吏先说出来了" in _in_a_heap(moves(("书吏", "说韩敬斋只准开抄目柜"), ("宋九", "认出韩敬斋")), ROW, names)[0]
    assert "没有哪一手写孟川认出“韩敬斋”" in _in_a_heap(moves(("宋九", "看清了那三个字")), ROW, names)[0]


def test_the_question_names_nobody_and_nothing_of_any_book():
    assert not any(word in FOUND_SYSTEM for word in ("塘", "潮", "宋九", "孟川", "韩", "牌", "签", "水", "调查", "证据", "证物", "算法", "档"))
