"""He speaks up at last in front of everybody and against somebody who stands there; what he once said of it was not so."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.planning.confided import (
    CONFIDED_SYSTEM, FIRST_TIME, HOLDS, NOT_OF_IT, ONCE_SYSTEM, WAS_NOT_SO, confided_note, course_of, in_the_way, own_part, settle_confidences,
)
from app.planning.scenes import normalize_scenes
from app.planning.standoff import OUT_WITH_IT, STANDOFF_SYSTEM, settle_rounds
from app.review.memory_settlement import _apply_director_memory
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_contract import render_contract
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


def test_the_odd_moves_are_his_and_nobody_is_sent_away():
    row = _settle(_project(), TOLD | OWN)[0]["confided"][0]
    moves = course_of(row, SCENE["obstacle"], "顾文清", "顾文清、阿桃")
    assert len(moves) == 10 and all(move.startswith("沈行首") for move in moves[::2])
    assert row["what"] in moves[3] and "支开" not in "".join(moves) and OWN["then"] in moves[7]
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
    project = _project((2, f"老魏对顾文清说：{BEFORE}"), (3, "老魏对阿桃说：灯油要省着点"), (3, "老魏对顾文清说：阶上滑，走慢些"))
    items = [{"n": 1, "words": "", "verdict": NOT_OF_IT}, {"n": 2, "words": "没看清是谁解的缆绳", "verdict": WAS_NOT_SO}]
    plan, asked = _settle(project, once=items)
    assert asked[1]["system"] == ONCE_SYSTEM and "阿桃" not in asked[1]["user"], "she is not there to remember it"
    assert "2. 第 2 章对顾文清说：" in asked[1]["user"], "what is nearest to it comes last"
    once = plan["confided"][0]["once"]
    assert once == {"chapter": 2, "to": "顾文清", "words": "没看清是谁解的缆绳"}
    note = confided_note(plan, 2)
    assert "老魏第2章对顾文清说的是“没看清是谁解的缆绳”" in note and "只有顾文清听过" in note and "不把人支开" in note
    assert any("自己认下来" in line for line in own_part(plan, ["老魏"])) and any("你记得，老魏第2章" in line for line in own_part(plan, ["顾文清"]))
    assert "和它对不上是有意的" in render_contract({"plan": plan})


@pytest.mark.parametrize("items", [
    [{"n": 1, "words": "没看清是谁解的缆绳", "verdict": HOLDS}], [{"n": 1, "words": "他亲口说看清了", "verdict": WAS_NOT_SO}], [{"n": 1, "words": "没", "verdict": WAS_NOT_SO}], [],
])
def test_only_his_own_words_count(items):
    assert "once" not in _settle(_project((2, f"老魏对顾文清说：{BEFORE}")), once=items)[0]["confided"][0]


def test_whoever_never_spoke_of_it_is_not_asked():
    assert len(_settle(_project())[1]) == 1
    assert len(_settle(_project((2, "老魏对阿桃说：灯油要省着点")))[1]) == 1


def test_from_then_on_the_book_has_it_that_he_took_it_back():
    project = _project((2, f"老魏对顾文清说：{BEFORE}"))
    project["chapters"][4]["plan"] = _settle(project, once=[{"n": 1, "words": "没看清", "verdict": WAS_NOT_SO}])[0]
    project["chapters"][4]["content"] = "老魏站在石阶下，说是沈行首解的缆绳。"
    card = next(item for item in project["characters"] if item["name"] == "老魏")
    _apply_director_memory(project, project["chapters"][4], {"summary": "老魏开口。"})
    assert "第5章他已经认下" in claims_of(project["memory"], card, 6)[0]
    assert "认下" not in claims_of(project["memory"], card, 5)[0], "not before he did"
    project["chapters"][4]["plan"]["confided"][0].pop("once")
    _apply_director_memory(project, project["chapters"][4], {"summary": "老魏开口。"})
    assert "认下" not in claims_of(project["memory"], card, 6)[0], "the chapter was written again without it"
