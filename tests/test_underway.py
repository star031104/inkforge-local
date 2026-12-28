"""Whoever does something of his own while the others quarrel gets steps for it, and not a sentence."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.llm.structured_output import PLAN
from app.planning.plan_facts import held_back
from app.planning.reader_tasks import scene_lengths
from app.planning.standoff import own_moves, rounds_note
from app.planning.underway import AT_ONCE, LASTS, MOST, UNDERWAY_SYSTEM, done_before, own_steps, settle_underway, underway
from app.story.chapter_contract import STEP_BY_STEP, build_contract
from tests.test_standoff import MOVES, SCENES, SETTLED, _plan, _project

ROLL = "把四十二户的欠数一户一户念给满院的人听，好叫韩敬斋当众销掉"
STAGED = [SCENES[0] | {"want": f"邬书手要{ROLL}；孟川要把半块旧牌留在自己手里"}, *SCENES[1:]]
# Read out once before, in the kitchen and to nobody who could do anything about it.
KITCHEN = "\n".join((
    "邬书手把门带上。", "“第一户，柳家。”他翻过一页，“欠三石。”", "灶下没有人出声。", "“第二户，陆家。”", "陆家的媳妇把头低下去，“是我公公借的。”",
    "“第三户，何家。”", "“第四户，何家二房。”他停住，把册子合上。", "柴火塌了一下。",
))
CARD = {"name": "邬书手", "secrets": "第九户是他自己家，他从没对人说过；知府三天后要来查仓"}
STEPS = [
    {"after": 0, "does": "邬书手站上石阶，念头一户柳家，欠三石，念完抬头等一声应", "back": "柳家老汉在人堆里应了半声", "names": ["柳家", "三石"]},
    {"after": 3, "does": "塘丁来夺册子，他把册子按在胸口，背着往下念到第四户何家二房", "back": "何家二房的孩子替大人答了一声在", "names": ["何家二房"]},
    {"after": 5, "does": "轮到第九户，他顿住，说这一户姓邬，是我自己家", "back": "韩敬斋的手停在茶盏上，没有端起来", "names": ["第九户"]},
    {"after": 7, "does": "韩敬斋叫他停，他翻过一页，念到末一户才把册子合上", "back": "院门口的人往里让出一条道", "names": []},
]
ANSWER = {"lasts": LASTS, "before": "那一回关着门念，只念到第四户；这一回韩敬斋坐在面前", "steps": STEPS}


def _told(plan: dict | None = None) -> dict:
    project = _project({"id": "one", "title": "灶下", "content": KITCHEN}, plan=plan or _plan(STAGED, rounds=[deepcopy(SETTLED)]))
    project["characters"] = [CARD if item["name"] == "邬书手" else item for item in project["characters"]]
    return project


def _settle(*answers: dict, plan: dict | None = None, **chapter) -> tuple[dict, list]:
    asked, left = [], list(answers)
    project = _told(plan)
    project["chapters"][1] |= chapter

    async def completion(_settings, messages, *, validate=None, **options):
        asked.append({"user": messages[1]["content"], **options})
        fault = ""
        while left:
            answer = left.pop(0)
            try:
                validate(answer)
                return answer, []
            except ValueError as exc:
                fault = str(exc)
                asked[-1]["fault"] = fault
        raise ValueError(fault or "没有回答")

    return asyncio.run(settle_underway(project, 1, project["chapters"][1]["plan"], completion)), asked


@pytest.mark.parametrize(("want", "blocks", "who"), [
    (STAGED[0]["want"], "韩敬斋", "邬书手"),
    ("孟川要把半块旧牌留在自己手里", "韩敬斋", ""),  # he has his moves
    ("裴让之想把登记簿上的字一行一行核完", "韩敬斋", ""),  # the fourth move is his
    (STAGED[0]["want"], "韩敬斋、邬书手", ""),  # he is in the way himself
    ("要把欠数念完", "韩敬斋", ""),  # nobody is named
    ("", "韩敬斋", ""),
])
def test_whose_business_goes_on_beside_the_quarrel(want, blocks, who):
    plan = _plan([STAGED[0] | {"want": want}, *STAGED[1:]], rounds=[SETTLED | {"blocks": blocks}])
    found = underway(_told(), plan)
    assert found.get("who", "") == who and (not who or found["deed"] == ROLL)
    assert underway(_told(), _plan(STAGED)) == {}, "without an exchange there is nothing beside it"


def test_the_page_on_which_it_was_done_before_is_found_by_what_was_counted_off():
    project = _told()
    number, page = done_before(project, 1, "邬书手", ROLL)
    assert number == 1 and "第一户，柳家" in page and "第四户，何家二房" in page
    assert done_before(project, 1, "裴让之", ROLL) == (0, ""), "somebody else did it"
    assert done_before(project, 0, "邬书手", ROLL) == (0, "")
    assert done_before(project, 1, "邬书手", "把院墙上的字一笔一笔铲掉") == (0, "")


def test_he_gets_steps_between_the_moves():
    settled, asked = _settle(ANSWER)
    assert settled["rounds"][0]["underway"] == {"who": "邬书手", "deed": ROLL, "before": ANSWER["before"], "steps": STEPS}
    assert settled["rounds"][0]["moves"] == MOVES and asked[0]["think"] == PLAN
    user = asked[0]["user"]
    assert user.endswith(f"【要排的事】第 1 场里，邬书手{ROLL}。两边一共 6 手，拦的人停手以后，after 写 7")
    assert "1. 韩敬斋：要他把牌交出来" in user and "【前文做过的那一回，第1章的原文，读者看过】" in user and "第二户，陆家" in user
    assert "【邬书手一直没有对人说过的】\n第九户是他自己家，他从没对人说过；知府三天后要来查仓" in user


def test_what_a_later_chapter_is_to_bring_out_he_is_not_offered():
    _settled, asked = _settle(ANSWER, plan=_plan(STAGED, rounds=[deepcopy(SETTLED)], reserved=["第 5 章才写到：知府三天后要来查仓"]))
    assert "【邬书手一直没有对人说过的】\n第九户是他自己家，他从没对人说过\n" in asked[0]["user"]


@pytest.mark.parametrize(("steps", "fault"), [
    (STEPS[:2], "steps 要 3 到 5 步"),
    ([STEPS[1], STEPS[0], *STEPS[2:]], "after 从小到大"),
    ([*STEPS[:3], STEPS[3] | {"after": 8}], "只能是 0 到 7"),
    ([STEPS[0], *(step | {"after": 7} for step in STEPS[1:])], "至少有一步接在当中的某一手后面"),
    ([STEPS[0] | {"names": ["丁二狗"]}, *STEPS[1:]], "“丁二狗”资料里没有"),
    ([STEPS[0] | {"back": "底下站着五十七人"}, *STEPS[1:]], "“五十七人”资料里没有"),
    ([*STEPS[:2], STEPS[1] | {"after": 5}, STEPS[3]], "把前面一步又做了一遍"),
    ([STEPS[0], STEPS[1] | {"does": MOVES[2]["does"]}, *STEPS[2:]], "是两边争的一手，不是邬书手自己这件事"),
    ([STEPS[0], STEPS[1] | {"back": "陆家的媳妇说“是我公公借的。”"}, *STEPS[2:]], "“是我公公借的。”前文那一回已经说过"),
    ([STEPS[0] | {"does": "念名"}, *STEPS[1:]], "does 写 20 到 60 字"),
])
def test_what_does_not_hold_goes_back(steps, fault):
    settled, asked = _settle({**ANSWER, "steps": steps}, ANSWER)
    assert fault in asked[0]["fault"] and settled["rounds"][0]["underway"]["steps"] == STEPS


def test_how_far_he_has_come_is_his_own_reckoning():
    far = [*STEPS[:2], STEPS[2] | {"names": ["第三十九户"], "does": "念到第三十九户，他顿住，说这一户姓邬，是我自己家"}, STEPS[3]]
    settled, asked = _settle({**ANSWER, "steps": far})
    assert "fault" not in asked[0] and settled["rounds"][0]["underway"]["steps"] == far


def test_what_is_done_with_one_movement_of_the_hand_needs_no_steps():
    settled, asked = _settle({"lasts": AT_ONCE, "before": "", "steps": []})
    assert len(asked) == 1 and "underway" not in settled["rounds"][0] and "warnings" not in settled


def test_the_exchange_is_written_without_them_when_nothing_holds():
    settled, _asked = _settle({"lasts": LASTS, "steps": []})
    assert settled["rounds"] == [SETTLED] and "争的时候邬书手在做的事没有排出步子" in settled["warnings"][-1]
    untouched, asked = _settle(ANSWER, plan=_plan(rounds=[deepcopy(SETTLED)]))
    assert not asked and untouched["rounds"] == [SETTLED]


def test_the_writer_the_rehearsal_and_the_contract_get_them():
    plan, _asked = _settle(ANSWER)
    note = rounds_note(plan, 1)
    assert "- 头一手以前：邬书手站上石阶" in note and "- 第 3 手以后：塘丁来夺册子" in note and "- 韩敬斋停手以后：韩敬斋叫他停" in note
    assert note.index(MOVES[5]["does"]) < note.index("还有一件事从头到尾在做") < note.index("这里写的是意思") and ANSWER["before"] in note
    assert "还有一件事" not in rounds_note(_plan(rounds=[SETTLED]), 1)
    assert own_moves(plan, ["邬书手"]) == own_steps(plan["rounds"][0], ["邬书手"]) == [step["does"] for step in STEPS]
    assert own_moves(plan, ["孟川"]) == [MOVES[1]["does"], MOVES[5]["does"]]
    task = next(item for item in build_contract({"plan": plan})["tasks"] if item["kind"] == STEP_BY_STEP)
    assert task["text"].startswith(f"邬书手{ROLL}，当着众人做了一阵子") and STEPS[2]["does"] in task["text"]
    assert STEP_BY_STEP not in {item["kind"] for item in build_contract({"plan": _plan(rounds=[SETTLED])})["tasks"]}


def test_a_scene_in_which_two_things_go_on_is_longer_and_so_is_the_chapter():
    plan, project = _settle(ANSWER)[0], _told()

    def lengths(staged: dict) -> list[int]:
        return scene_lengths(project, 1, {**project["chapters"][1], "plan": staged}, staged["scenes"], 3000)

    with_it, without = lengths(plan), lengths(_plan(STAGED, rounds=[SETTLED]))
    assert with_it[0] > without[0] and sum(with_it) > sum(without)


def test_what_is_kept_for_later_does_not_come_out_in_a_step(monkeypatch):
    from app.planning import plan_facts

    monkeypatch.setattr(plan_facts, "left_out", lambda text, _kept: str(text or "").replace("，说这一户姓邬，是我自己家", ""))
    plan = held_back(_settle(ANSWER)[0], [])
    assert plan["rounds"][0]["underway"]["steps"][2]["does"] == "轮到第九户，他顿住" and plan["rounds"][0]["moves"] == MOVES


def test_the_question_names_nothing_out_of_a_book():
    assert f"3 到 {MOST} 步" in UNDERWAY_SYSTEM and '"after":0' in UNDERWAY_SYSTEM
    assert not [word for word in "潮 塘 书手 盐户 宋九 鼓 账 绳 结头 知府 孟川 名册 韩 牌 签 档 锣 香 灯 祭 念名 皇帝 哑 诏 证据 调查 证物 算法".split() if word in UNDERWAY_SYSTEM]
