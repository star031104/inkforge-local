"""What the reader has known from the start that it costs is not over in half a sentence when it comes."""
from __future__ import annotations

import asyncio
import re
from copy import deepcopy

import pytest

from app.director.prose import scene_instruction
from app.llm.structured_output import PLAN
from app.planning.penalty import PENALTY_SYSTEM, comes_down, comes_due, penalty_note, settle_penalty
from app.planning.plan_facts import held_back
from app.planning.reader_tasks import STEPS_ROOM, scene_lengths
from app.planning.scenes import normalize_scenes
from app.story.chapter_contract import STEP_BY_STEP, build_contract

RULE = "驿站里谁私拆军报，查实鞭四十，逐出驿站。"
SCENES = [
    {"when": "辰时", "where": "驿站正厅", "who": "陆七、曹驿丞", "want": "曹驿丞要问出军报是谁拆的", "obstacle": "陆七不肯牵连旁人", "choice": "陆七说是自己拆的", "outcome": "曹驿丞照规矩断下来"},
    {"when": "巳时", "where": "马棚前", "who": "陆七、曹驿丞、马夫老葛", "want": "曹驿丞要当众立规矩", "obstacle": "陆七肩上的刀伤没好", "choice": "陆七自己解下号牌", "outcome": "陆七当众挨了四十鞭，号牌摘下"},
]
STEPS = [
    {"does": "曹驿丞叫他把号牌解下来，他左手解了两回，才把绳扣拉开", "back": "马夫老葛把马牵远了两步", "names": ["老葛"]},
    {"does": "头一鞭下来，肩上的刀伤先疼，他抓住了拴马的木桩", "back": "曹驿丞背过脸去看门口", "names": []},
    {"does": "最难熬的一处，他把沿路的站名一个一个往下背，背岔了，又从头背", "back": "门口送信的小卒把帽子摘了下来", "names": []},
    {"does": "停手以后他站不直，天天要牵的那匹马，缰绳递到手里也攥不住", "back": "老葛把缰绳接了过去，没有看他", "names": []},
]
ANSWER = {"quote": "陆七当众挨了四十鞭", "who": "陆七", "holds": "他在心里背沿路的站名，背到哥哥出事的那一站就停住", "steps": STEPS}


def _project(rule: str = RULE, **last) -> dict:
    said = {2: "老葛指着墙上的木牌：“私拆军报，鞭四十。”\n他没有再问。", 5: "曹驿丞说：“四十鞭，你挨得起？”"}
    chapters = [{"id": str(number), "title": f"第{number}程", "content": said.get(number, "天黑以前他把马喂了。")} for number in range(1, 9)]
    chapters.append({"id": "9", "title": "摘牌", "content": "", "plan": {"goal": "陆七当众受鞭，离开驿站", "scenes": deepcopy(SCENES), **last}})
    return {
        "chapters": chapters, "characters": [{"name": name} for name in ("陆七", "曹驿丞", "老葛")], "settings": {}, "memory": {},
        "world_entries": [{"id": "w", "content": rule, "source": "author", "category": "规则", "enabled": True}],
    }


def _settle(*answers: dict, project: dict | None = None) -> tuple[dict, list]:
    asked, left, project = [], list(answers), project or _project()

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

    return asyncio.run(settle_penalty(project, 8, project["chapters"][8]["plan"], completion)), asked


def test_the_scene_that_speaks_of_it_is_found_by_what_the_rule_costs():
    due = comes_due(_project(), 8, _project()["chapters"][8]["plan"])
    assert (due["rule"], due["since"], due["scenes"]) == (RULE, 2, [2])
    assert [number for number, _line in due["heard"]] == [2, 5]


@pytest.mark.parametrize("change", [
    {"rule": "驿站里谁私拆军报，照规矩办。"},  # nobody knows what it would be
    {"rule": "只有陆七知道军报是谁拆的，说出去鞭四十。"},  # a sentence of the author's about who knows
    {"scenes": SCENES[:1]},  # decided, and not yet done
    {"scenes": [SCENES[0], SCENES[1] | {"outcome": "陆七挨了二十鞭"}]},  # another figure: not what he was threatened with
    {"scenes": [SCENES[0], SCENES[1] | {"want": "曹驿丞拿四十鞭吓他", "outcome": "陆七没有松口"}]},  # somebody wants it
])
def test_where_nothing_has_come_due_nobody_is_asked(change):
    project = _project(**change)
    settled, asked = _settle(ANSWER, project=project)
    assert settled is project["chapters"][8]["plan"] and not asked


def test_nobody_waits_for_what_he_heard_the_day_before_or_has_seen_once():
    late = _project()
    late["chapters"][1]["content"] = ""
    assert comes_due(late, 8, late["chapters"][8]["plan"]) == {}, "first heard of in chapter 5"
    again = _project()
    again["chapters"][6]["plan"] = {"penalty": {"rule": RULE, "steps": STEPS}}
    assert comes_due(again, 8, again["chapters"][8]["plan"]) == {}


def test_it_gets_steps_of_its_own():
    settled, asked = _settle(ANSWER)
    assert settled["penalty"] == {
        "scene": 2, "since": 2, "rule": RULE, "what": "鞭四十、逐出", "who": "陆七", "holds": ANSWER["holds"], "steps": STEPS,
    }
    user = asked[0]["user"]
    assert asked[0]["think"] == PLAN and user.endswith("【要排的事】第 2 场写到了这个罚：它当场落到人身上了没有，是怎样落下来的")
    assert f"{RULE}\n- 第2章：老葛指着墙上的木牌：“私拆军报，鞭四十。”\n- 第5章：曹驿丞说：“四十鞭，你挨得起？”" in user


def test_what_is_only_pronounced_leaves_the_plan_alone():
    settled, asked = _settle({"quote": "", "who": "", "holds": "", "steps": []})
    assert "penalty" not in settled and "fault" not in asked[0]


@pytest.mark.parametrize(("change", "fault"), [
    ({"quote": "陆七挨完了鞭子站不起来"}, "要从写到这个罚的那一场里逐字照抄"),
    ({"quote": "陆七自己解下号牌"}, "带上罚的是什么"),
    ({"who": "驿卒"}, "who“驿卒”不在人物名单里"),
    ({"holds": "硬撑"}, "holds 写 10 到 40 字"),
    ({"steps": STEPS[:2]}, "steps 要 3 到 5 步"),
    ({"steps": [*STEPS[:3], STEPS[2]]}, "把前面一步又做了一遍"),
    ({"steps": [*STEPS[:3], STEPS[3] | {"names": ["赵驿卒"]}]}, "“赵驿卒”资料里没有"),
    ({"steps": [STEPS[0], STEPS[1] | {"does": "头一鞭下来，他咬紧牙，一声不吭，手抓住木桩"}, *STEPS[2:]]}, "“咬紧牙”放在谁身上都行"),
])
def test_what_does_not_hold_goes_back(change, fault):
    settled, asked = _settle({**ANSWER, **change}, ANSWER)
    assert fault in asked[0]["fault"] and settled["penalty"]["steps"] == STEPS


def test_he_does_not_clench_the_hand_he_cannot_use():
    """右手断指裹布攥紧，一杖一杖数: by his card two fingers of that hand have not bent since the first chapter."""
    project = _project()
    project["characters"][0]["appearance"] = "二十出头，右手食指中指裹布不能弯，左手写字。"
    others = [STEPS[0] | {"back": "老葛右手抓住缰绳"}, STEPS[1] | {"does": "曹驿丞右手攥着鞭子站到他身后，头一鞭下来，他肩上的刀伤先疼"}, *STEPS[2:]]
    for clenched in ({"holds": "右手断指裹布攥紧，一下一下往下数"}, {"steps": [STEPS[0], STEPS[1] | {"does": "头一鞭下来，他用右手去抓拴马的木桩"}, *STEPS[2:]]}):
        settled, asked = _settle({**ANSWER, **clenched}, {**ANSWER, "steps": others}, project=project)
        assert "陆七的右手使不上，换另一只手" in asked[0]["fault"] and settled["penalty"]["steps"] == others


def test_without_steps_the_chapter_is_written_as_planned():
    settled, _asked = _settle({**ANSWER, "who": "驿卒"})
    assert "penalty" not in settled and "没有排出步子，照计划写" in settled["warnings"][0]


def test_its_writer_gets_the_steps_and_the_room_and_the_check_reads_them():
    settled, _asked = _settle(ANSWER)
    note = penalty_note(settled, 2)
    assert note.startswith("读者从第 2 章起就知道，犯了那一条要鞭四十、逐出。这一场里它落到陆七身上")
    assert f"- {STEPS[0]['does']}；{STEPS[0]['back']}\n" in note and f"他拿这个撑着：{ANSWER['holds']}" in note
    assert penalty_note(settled, 1) == "" and not comes_down(settled, 1) and comes_down(settled, 2)
    scenes = normalize_scenes(settled["scenes"])
    assert note in scene_instruction("写", scenes, 2, "上文。", plan=settled) and note not in scene_instruction("写", scenes, 1, plan=settled)
    tasks = [item["text"] for item in build_contract({"plan": settled})["tasks"] if item["kind"] == STEP_BY_STEP]
    assert len(tasks) == 1 and tasks[0].startswith("鞭四十、逐出落到陆七身上") and STEPS[3]["does"] in tasks[0]
    project = _project()
    before = scene_lengths(project, 8, project["chapters"][8], scenes, 3000)
    after = scene_lengths(project, 8, {**project["chapters"][8], "plan": settled}, scenes, 3000)
    assert after[1] > before[1] and sum(after) > sum(before) and STEPS_ROOM


def test_what_a_later_chapter_is_to_bring_out_is_taken_out_of_the_steps():
    settled, _asked = _settle(ANSWER)
    plan = held_back(settled, [])
    assert plan["penalty"] == settled["penalty"]


def test_the_question_names_nothing_of_any_book():
    assert not re.search(r"潮|塘|书手|盐|宋|鼓|账|绳结|知府|水缸|孟川|韩|牌|签|香|案|灯|祭|鞭|驿|杖|板子|皇帝|哑|手语|诏", PENALTY_SYSTEM)
