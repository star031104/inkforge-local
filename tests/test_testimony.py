"""He speaks up at last in front of everybody and against somebody who stands there; what he once said of it was not so."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.planning.confided import (
    CONFIDED_SYSTEM, FIRST_TIME, HOLDS, NOT_OF_IT, ONCE_SYSTEM, WAS_NOT_SO, confided_note, course_of, in_the_way, own_part, passed_on,
    settle_confidences,
)
from app.planning.price import main_scene
from app.planning.scenes import normalize_scenes
from app.planning.standoff import OUT_WITH_IT, STANDOFF_SYSTEM, contested, settle_rounds
from app.review.memory_settlement import _apply_director_memory
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_contract import plan_itself, render_contract
from app.story.epistemics import claims_of

SCENE = {
    "when": "酉时", "place": "码头石阶下", "want": "顾文清要船行认账", "obstacle": "沈行首以老魏眼睛不好、夜里看不清为由不认，命人收走账本",
    "choice": "老魏当众说出那晚看见沈行首解开缆绳", "outcome": "巡检只记待查，沈行首仍命顾文清明早去船坞", "by": "", "starts": "沈行首", "cost": "账本被收走",
    "size": "重头戏", "tells": "",
}
PLAN = {"goal": "老魏开口", "scenes": normalize_scenes([{**SCENE, "size": "过场", "choice": "顾文清把账本摊开", "outcome": "围过来几个人", "cost": ""}, SCENE]), "pov_character": "顾文清"}
SPOKEN = {"scene": 2, "who": "老魏", "to": "巡检", "quote": "说出那晚看见沈行首解开缆绳", "kind": FIRST_TIME}
TOLD = {
    "scene": 2, "what": "那晚是沈行首解开了缆绳", "takes": "当他是替顾文清出头", "asks": "隔着多远看见的，那晚有没有月亮",
    "answer": "隔着两条船，看见的是他腰上那串钥匙", "after": "他把笔重新蘸了墨，叫老魏站到跟前来",
}
OWN = {"then": "他一直没有说，是怕连累孙女", "cue": "为什么隔了三年才来说", "then_asks": "孙女如今在哪里做活", "then_answer": "在船行里洗衣裳"}
BEFORE = "那晚码头上有两个人，没看清是谁解的缆绳"


def _project(*facts: tuple[int, str]) -> dict:
    return ensure_project_defaults({
        "title": "缆绳", "premise": "三年前一条船在夜里漂走。", "settings": {"target_words": 3000},
        "characters": [
            {"name": "顾文清", "aliases": ["顾先生"], "importance": "main"}, {"name": "老魏", "role": "守码头的"},
            {"name": "巡检", "role": "衙门来的"}, {"name": "沈行首", "role": "船行管事"}, {"name": "阿桃", "role": "老魏的孙女"},
        ],
        "chapters": [
            *({"id": f"c{n}", "title": f"第{n}章", "content": "码头上照旧装船。"} for n in range(1, 5)),
            {"id": "c5", "title": "石阶下", "content": "", "plan": deepcopy(PLAN)},
        ],
        "memory": {"facts": [{"id": f"f{n}-{text[:4]}", "text": text, "valid_from_chapter": n, "active": True} for n, text in facts]},
    })


def _settle(project: dict, told: dict = TOLD, once: list | None = None, spoken: dict = SPOKEN, plan: dict = PLAN) -> tuple[dict, list[dict]]:
    asked = []

    async def completion(_settings, messages, *, validate=None, **_options):
        asked.append({"system": messages[0]["content"], "user": messages[1]["content"]})
        answer = {"scenes": [spoken], "told": [told]} if messages[0]["content"] == CONFIDED_SYSTEM else {"items": once or []}
        try:
            validate(answer)
        except ValueError as exc:
            asked[-1]["fault"] = str(exc)
            raise
        return answer, []

    return asyncio.run(settle_confidences(project, 4, deepcopy(plan), completion)), asked


def test_who_holds_out_there_is_the_third():
    row = _settle(_project())[0]["confided"][0]
    assert row["against"] == "沈行首" and in_the_way(row, SCENE["obstacle"], "顾文清") == "沈行首"
    hearer = {**PLAN, "scenes": normalize_scenes([{**SCENE, "obstacle": "巡检不肯听一个看门的"}, SCENE])}
    first = _settle(_project(), {**TOLD, "scene": 1}, spoken={**SPOKEN, "scene": 1}, plan=hearer)[0]["confided"][0]
    assert "against" not in first, "the one he tells it to holds out himself"


@pytest.mark.parametrize("obstacle", [
    "沈行首带人赶到，以他眼睛不好为由不认；老魏怕连累孙女，不敢开口", "老魏怕连累孙女，不敢开口，沈行首说他眼睛不好",
])
def test_the_one_it_is_said_against_is_in_the_way_though_he_is_afraid_himself(obstacle):
    """崔自己怕连累豆子 made the witness hold out against himself, and the man he speaks against stood by."""
    plan = {**PLAN, "scenes": normalize_scenes([PLAN["scenes"][0], {**SCENE, "obstacle": obstacle}])}
    assert _settle(_project(), plan=plan)[0]["confided"][0]["against"] == "沈行首"
    nobody = {**TOLD, "what": "那晚的缆绳是他自己没有系牢", "answer": "隔着两条船，看见它松开了"}
    assert "against" not in _settle(_project(), nobody, plan=plan)[0]["confided"][0], "nobody is accused, and he is in his own way"


LAID_OPEN = {"scene": 1, "who": "顾文清", "to": "沈行首", "quote": "顾文清把账本摊开", "kind": FIRST_TIME}
OPENED = {**TOLD, "scene": 1, "what": "他这几个月一直自己记着账"}


def _both(project: dict, plan: dict = PLAN, once: tuple = ()) -> tuple[dict, list[dict]]:
    asked = []

    async def completion(_settings, messages, *, validate=None, **_options):
        asked.append(messages[1]["content"])
        answer = {"scenes": [LAID_OPEN, SPOKEN], "told": [OPENED, TOLD]} if messages[0]["content"] == CONFIDED_SYSTEM else {"items": list(once)}
        validate(answer)
        return answer, []

    return asyncio.run(settle_confidences(project, 4, deepcopy(plan), completion)), asked


def test_what_he_tells_the_man_it_is_said_against_is_no_confidence():
    plan, _asked = _both(_project())
    assert [(row["scene"], row["who"]) for row in plan["confided"]] == [(2, "老魏")] and main_scene(plan["scenes"], plan) == 2


def test_the_scene_of_the_witness_is_the_main_one_when_the_plan_says_so():
    told = [{"scene": 1, "lead": True, "own": True}, {"scene": 2, "against": "沈行首"}]
    assert main_scene(PLAN["scenes"], {**PLAN, "confided": told}) == 2
    small = [PLAN["scenes"][0], {**PLAN["scenes"][1], "size": "普通"}]
    assert main_scene(small, {**PLAN, "confided": told}) == 1, "the plan has given it no room"
    assert main_scene(PLAN["scenes"], {**PLAN, "confided": told[:1]}) == 1


def test_the_lead_owns_up_only_to_the_one_he_told_it():
    """He had told the guard that he had been reading aloud; nobody makes him say to the magistrate that it was not so."""
    plan = {**PLAN, "scenes": normalize_scenes([{**SCENE, "choice": "顾文清把账本摊开，说明这几个月的账都是他自己记的", "obstacle": "巡检嫌一本私账不能作数"}])}
    spoken, told = {**LAID_OPEN, "to": "巡检", "quote": "说明这几个月的账都是他自己记的"}, {**OPENED, "answer": "逐日记的，每晚睡前记一笔"}
    first, asked = _settle(_project((2, "顾文清对沈行首说：这几个月没有记过账"), (3, "顾文清对老魏说：夜里只是在念书")), told, spoken=spoken, plan=plan)
    assert first["confided"][0]["lead"] and len(asked) == 1, "neither of them is the one he speaks to now"
    plan, asked = _settle(_project((2, "顾文清对巡检说：这几个月没有记过账")), told, once=[{"n": 1, "verdict": WAS_NOT_SO}], spoken=spoken, plan=plan)
    assert asked[1]["user"].endswith("1. 这几个月没有记过账") and plan["confided"][0]["once"]["words"] == "这几个月没有记过账"


NAMED = {**TOLD, "what": "那晚是沈行首解开了缆绳", "takes": "当他是受了顾文清的指使", "asks": "他那时候站在哪里", "after": "他不再叫他老魏，只叫看门的"}


def _settle_twice(first: tuple[dict, dict], second: tuple[dict, dict], plan: dict = PLAN) -> tuple[dict, list[str]]:
    faults, left = [], [first, second]

    async def completion(_settings, messages, *, validate=None, **_options):
        if messages[0]["content"] != CONFIDED_SYSTEM:
            return {"items": []}, []
        while True:
            spoken, told = left.pop(0)
            answer = {"scenes": [spoken], "told": [told]}
            try:
                validate(answer)
                return answer, []
            except ValueError as exc:
                faults.append(str(exc))
                if not left:
                    raise

    return asyncio.run(settle_confidences(_project(), 4, deepcopy(plan), completion)), faults


def test_the_man_who_has_done_it_does_not_hear_it_for_the_first_time():
    """推宋九的人是韩敬斋 was told to 韩敬斋: nobody else took it up, and the exchange went to another scene."""
    to_him = {**SPOKEN, "to": "沈行首"}
    plan, faults = _settle_twice((to_him, NAMED), (SPOKEN, TOLD))
    assert "第 2 场说破的正是沈行首自己做过的事，他早就知道，算不上听见" in faults[0] and "巡检" in faults[0].split("听见这件事的人")[1]
    assert plan["confided"][0]["to"] == "巡检" and plan["confided"][0]["against"] == "沈行首"
    plan, faults = _settle_twice((to_him, NAMED), (to_him, NAMED))
    [row] = plan["confided"]
    assert len(faults) == 2 and row["against"] == row["to"] == "沈行首", "what there is of it is kept, and he is in the way"
    assert main_scene(plan["scenes"], plan) == 2 and in_the_way(row, SCENE["obstacle"], "顾文清") == "沈行首"
    steps = course_of(row, SCENE["obstacle"], "顾文清", "巡检")
    assert len(steps) == 6 and steps[4].startswith("沈行首先接这件事本身") and "支开" not in "".join(steps)


@pytest.mark.parametrize(("what", "obstacle"), [
    ("沈行首的船那晚是空的", SCENE["obstacle"]), ("他三年来一直瞒着沈行首", SCENE["obstacle"]), ("那晚是沈行首解开了缆绳", "巡检不肯听一个看门的"),
])
def test_what_is_his_or_was_done_to_him_is_news_to_him(what, obstacle):
    plan = {**PLAN, "scenes": normalize_scenes([PLAN["scenes"][0], {**SCENE, "obstacle": obstacle}])}
    settled, faults = _settle_twice(({**SPOKEN, "to": "沈行首"}, {**NAMED, "what": what}), (SPOKEN, TOLD), plan)
    assert not faults and settled["confided"][0]["to"] == "沈行首"


def test_what_the_lead_only_passes_on_is_no_confession():
    """What the errand boy had seen at night put the inspector in the way, and the clerk who held the sheet stood by."""
    row = {"scene": 2, "who": "顾文清", "to": "巡检", "lead": True, "own": False, **{key: text for key, text in TOLD.items() if key != "scene"}}
    assert passed_on(row) and not passed_on({**row, "against": "沈行首"}) and not passed_on({**row, "own": True}) and not passed_on({**row, "lead": False})
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        raise RuntimeError("enough")

    asyncio.run(settle_rounds(_project(), 4, {**deepcopy(PLAN), "confided": [row]}, completion))
    asyncio.run(settle_rounds(_project(), 4, {**deepcopy(PLAN), "confided": [{**row, "own": True}]}, completion))
    assert "【拦的人】" not in asked[0] and "瞒着的事说出了口" not in asked[0]
    assert "【拦的人】巡检" in asked[1] and "瞒着的事说出了口" in asked[1]


DEBATE = {"topic": "一个看门的话能不能作数", "opponent_strongest_arguments": ["夜里隔着两条船，看不清人", "衙门没有验过缆绳"], "opponent_counterattack": "他孙女在船行做活，欠着船行的情"}


def test_a_debate_in_which_somebody_speaks_up_at_last_is_worked_out_move_by_move():
    plan, _asked = _both(_project(), {**PLAN, "debate": DEBATE})
    assert "debate" not in plan and plan["pleas"] == [*DEBATE["opponent_strongest_arguments"], DEBATE["opponent_counterattack"]]
    assert contested(plan)[0] == 2 and "pleas" not in plan_itself(plan)
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        raise RuntimeError("enough")

    asyncio.run(settle_rounds(_project(), 4, plan, completion))
    assert "【拦的人站得住的几条理由" in asked[0] and "- 衙门没有验过缆绳" in asked[0]


def test_other_debates_stay_as_they_are():
    news = {**SPOKEN, "kind": "报信回话"}
    plan, asked = _settle(_project(), spoken=news, plan={**PLAN, "debate": DEBATE})
    assert plan["debate"] == DEBATE and plan["confided"] == [] and "pleas" not in plan and len(asked) == 1
    wanted = _project()
    wanted["chapters"][4]["route"] = {"goal": "老魏开口", "debate": DEBATE}
    plan, asked = _settle(wanted, plan={**PLAN, "debate": DEBATE})
    assert plan["debate"] == DEBATE and plan["confided"] == [] and not asked, "the route wants a debate"


def test_the_odd_moves_are_his_and_nobody_is_sent_away():
    row = _settle(_project(), TOLD | OWN)[0]["confided"][0]
    moves = course_of(row, SCENE["obstacle"], "顾文清", "顾文清、阿桃")
    assert len(moves) == 10 and all(move.startswith("沈行首") for move in moves[::2])
    assert row["what"] in moves[3] and "支开" not in "".join(moves) and OWN["then"] in moves[7]
    assert "第 3 手他要收走的东西、要带走的人，到底收没收走" in moves[8], "the book was to be taken away, and nobody ever read whether it was"
    assert len(course_of(_settle(_project())[0]["confided"][0], SCENE["obstacle"], "顾文清")) == 8


def test_the_moves_are_asked_for_with_his_name():
    plan = _settle(_project())[0]
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        raise RuntimeError("enough")

    asyncio.run(settle_rounds(_project(), 4, plan, completion))
    assert "【拦的人】沈行首：" in asked[0] and "正好 8 手" in asked[0] and STANDOFF_SYSTEM and OUT_WITH_IT


def test_what_he_once_said_is_laid_beside_what_he_says_today():
    project = _project((2, f"老魏对顾文清说：{BEFORE}"), (3, "老魏对阿桃说：灯油要省着点"), (3, "老魏对顾文清说：阶上滑得很，走慢些"))
    project["chapters"][1]["content"] = "他等船走远了才开口。“那晚码头上有两个人。”他把烟袋磕了磕，“缆绳是谁解的，我没看清。”"
    items = [{"n": 1, "verdict": HOLDS}, {"n": 2, "verdict": WAS_NOT_SO}, {"n": 3, "verdict": NOT_OF_IT}]
    plan, asked = _settle(project, once=items)
    assert asked[1]["system"] == ONCE_SYSTEM and "阿桃" not in asked[1]["user"], "she is not there to remember it"
    assert asked[1]["user"].endswith(
        "第 2 章对顾文清说：\n1. 那晚码头上有两个人\n2. 没看清是谁解的缆绳\n第 3 章对顾文清说：\n3. 阶上滑得很"
    ), "piece by piece: shown the whole sentence a model takes the half that was true"
    once = plan["confided"][0]["once"]
    assert once == {"chapter": 2, "to": "顾文清", "words": "没看清是谁解的缆绳", "spoken": "缆绳是谁解的，我没看清"}
    note = confided_note(plan, 2)
    assert "老魏第2章对顾文清说的是“缆绳是谁解的，我没看清”" in note and "只有顾文清听过" in note and "不把人支开" in note
    assert any("自己认下来" in line for line in own_part(plan, ["老魏"])) and any("你记得，老魏第2章" in line for line in own_part(plan, ["顾文清"]))
    assert "和它对不上是有意的" in render_contract({"plan": plan})


@pytest.mark.parametrize("items", [[{"n": 1, "verdict": HOLDS}, {"n": 2, "verdict": NOT_OF_IT}], [{"n": 2, "verdict": WAS_NOT_SO}], []])
def test_only_a_whole_answer_counts(items):
    assert "once" not in _settle(_project((2, f"老魏对顾文清说：{BEFORE}")), once=items)[0]["confided"][0]


def test_whoever_never_spoke_of_it_is_not_asked():
    assert len(_settle(_project())[1]) == 1
    assert len(_settle(_project((2, "老魏对阿桃说：灯油要省着点")))[1]) == 1


def test_from_then_on_the_book_has_it_that_he_took_it_back():
    project = _project((2, f"老魏对顾文清说：{BEFORE}"))
    project["chapters"][4]["plan"] = _settle(project, once=[{"n": 1, "verdict": HOLDS}, {"n": 2, "verdict": WAS_NOT_SO}])[0]
    project["chapters"][4]["content"] = "老魏站在石阶下，说是沈行首解的缆绳。"
    card = next(item for item in project["characters"] if item["name"] == "老魏")
    _apply_director_memory(project, project["chapters"][4], {"summary": "老魏开口。"})
    assert "第5章他已经认下" in claims_of(project["memory"], card, 6)[0]
    assert "认下" not in claims_of(project["memory"], card, 5)[0], "not before he did"
    project["chapters"][4]["plan"]["confided"][0].pop("once")
    _apply_director_memory(project, project["chapters"][4], {"summary": "老魏开口。"})
    assert "认下" not in claims_of(project["memory"], card, 6)[0], "the chapter was written again without it"
