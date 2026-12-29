"""What the reader has known from the start that it costs is not over in half a sentence when it comes."""
from __future__ import annotations

import asyncio
import re
from copy import deepcopy

import pytest

from app.director.prose import scene_instruction
from app.llm.structured_output import PLAN
from app.planning.penalty import PENALTY_SYSTEM, comes_down, comes_due, costs_of, penalty_note, settle_penalty, struck_apart, struck_in, undergone
from app.planning.plan_facts import held_back
from app.planning.reader_tasks import STEPS_ROOM, scene_lengths
from app.planning.scenes import normalize_scenes, one_more
from app.planning.standoff import contested, settle_rounds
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


QUARREL = {
    "when": "巳时", "place": "马棚前", "want": "曹驿丞要问出还有谁看过军报", "obstacle": "曹驿丞拦着陆七问，文书只管往下记", "choice": "陆七认下是自己拆的，别的不说",
    "outcome": "曹驿丞判陆七鞭四十、逐出驿站；军报重新封好", "by": "陆七听见曹驿丞念木牌上的字", "starts": "曹驿丞",
    "cost": "陆七当众挨了四十鞭，肩上的刀伤裂开；老葛赔了一匹马", "size": "重头戏", "tells": "",
}
MOVES = [
    {"who": "曹驿丞", "does": "把拆开的军报搁在槽沿上，问还有谁看过", "with": "拆开的军报"},
    {"who": "陆七", "does": "把号牌推到槽沿那一头，说只有自己", "with": "号牌"},
    {"who": "曹驿丞", "does": "说号牌上有两个人的油印，叫他往下说", "with": "号牌上的油印"},
    {"who": "陆七", "does": "说油印是喂马时蹭上去的，转头去看那匹马", "with": "天天喂马"},
    {"who": "曹驿丞", "does": "指着墙上的木牌，叫他把那一行字自己念出来", "with": "墙上的木牌"},
    {"who": "陆七", "does": "把那一行字念完，说自己认，别的没有了", "with": "木牌上的字"},
]


def _quarrel(**last) -> dict:
    return _project(scenes=[SCENES[0], QUARREL, SCENES[0] | {"when": "午时"}], **last)


@pytest.mark.parametrize(("text", "clause"), [
    ("罪名坐实，陆七当众挨了四十鞭，被架走", "陆七当众挨了四十鞭"),
    ("当堂受鞭四十、逐出驿站并判永不叙用", "当堂受鞭四十"),
    ("鞭四十毕，两个人把他架走", "鞭四十毕"),
    ("曹驿丞判陆七鞭四十、逐出驿站", ""),  # pronounced
    ("曹驿丞要他领鞭四十，挨完才开门", ""),  # he is to
    ("陆七挨了二十鞭", ""),
    ("陆七接过逐出驿站的文书", ""),  # over with the word that says so
])
def test_he_is_under_it_or_only_sentenced_to_it(text, clause):
    assert undergone(text, costs_of({"rule": RULE})) == clause


def test_it_is_no_part_of_the_quarrel_over_it():
    """杖八十 among the costs of the scene in which the two are at each other: the last move took them, and nobody saw it."""
    project = _quarrel(arrival={"scene": 3}, found={"scene": 1}, confided=[{"scene": 3}, {"scene": 2}], answer_scene=3)
    plan = project["chapters"][8]["plan"]
    apart = struck_apart(project, 8, plan, 2)
    assert [scene["outcome"] for scene in apart["scenes"]][1:3] == ["曹驿丞判陆七鞭四十、逐出驿站；军报重新封好", "陆七当众挨了四十鞭，肩上的刀伤裂开"]
    assert [scene["cost"] for scene in apart["scenes"]][1:3] == ["老葛赔了一匹马", ""] and apart["scenes"][2]["when"] == "巳时，紧接着"
    assert len(apart["scenes"]) == len(apart["scene_beats"]) == 4
    assert contested({key: value for key, value in apart.items() if key != "answer_scene"})[0] == 2, "what they quarrel over is still there"
    assert (apart["arrival"], apart["found"], apart["confided"], apart["answer_scene"]) == ({"scene": 4}, {"scene": 1}, [{"scene": 4}, {"scene": 2}], 4)
    assert len(plan["scenes"]) == 3 and plan["arrival"] == {"scene": 3}, "the plan it was given stays as it is"
    due = comes_due({**project, "chapters": [*project["chapters"][:8], {**project["chapters"][8], "plan": apart}]}, 8, apart)
    assert due["scenes"] == [2, 3] and struck_in(due, apart["scenes"]) == 3
    assert struck_apart(project, 8, apart, 2) == apart, "and it stands there once"


def test_what_the_scene_comes_to_after_it_goes_with_it():
    project = _quarrel()
    plan = project["chapters"][8]["plan"]
    plan["scenes"][1] = QUARREL | {"cost": "", "outcome": "陆七认下私拆军报，当众挨了四十鞭，站不起来；老葛把他扶到草堆上"}
    apart = struck_apart(project, 8, plan, 2)["scenes"]
    assert (apart[1]["outcome"], apart[2]["outcome"]) == ("陆七认下私拆军报", "当众挨了四十鞭，站不起来；老葛把他扶到草堆上")
    plan["scenes"][1] = QUARREL | {"cost": "", "outcome": "陆七当众挨了四十鞭；老葛把他扶到草堆上"}
    assert struck_apart(project, 8, plan, 2) is plan, "the scene is nothing else"
    plan["scenes"][1] = QUARREL | {"cost": ""}
    assert struck_apart(project, 8, plan, 2) is plan and struck_apart(project, 8, plan, 1) is plan, "it is only spoken of"


def test_a_scene_more_is_counted_by_whatever_names_a_later_one():
    plan = {"scenes": normalize_scenes([QUARREL, QUARREL]), "rounds": [{"scene": 1}, {"scene": 2}], "penalty": {"scene": 2}, "found": {}, "goal": "离开"}
    more = one_more(plan, 1, {"choice": "他走了", "outcome": "他走了"})
    assert [scene["outcome"] for scene in more["scenes"]][1] == "他走了" and "他走了" in more["scene_beats"][1]
    assert (more["rounds"], more["penalty"], more["found"], more["goal"]) == ([{"scene": 1}, {"scene": 3}], {"scene": 3}, {}, "离开")


def test_the_moves_end_where_it_is_pronounced():
    """孟川画押受杖八十 was the sixth of six moves, and in the steps for it he pushed the same book across the table again."""
    project, asked = _quarrel(), []
    plan = struck_apart(project, 8, project["chapters"][8]["plan"], 2)
    row = {"scene": 2, "blocks": "曹驿丞", "unsaid": [], "moves": MOVES, "yields": "上头三天后就要来查驿站，他要一个认罪的人，也要这件事到此为止"}
    left = [[*MOVES[:5], MOVES[5] | {"does": "把那一行字念完，当众挨了四十鞭"}], MOVES]

    async def completion(_settings, messages, *, validate=None, **_options):
        asked.append({"user": messages[1]["content"]})
        while left:
            try:
                validate(answer := {"scenes": [row | {"moves": left.pop(0)}]})
                return answer, []
            except ValueError as exc:
                asked[-1]["fault"] = str(exc)
        raise ValueError("没有回答")

    settled = asyncio.run(settle_rounds(project, 8, plan, completion))
    assert "“当众挨了四十鞭”另外排了：这一手停在判下来、认下来" in asked[0]["fault"]
    assert "【另外排的】罚怎样落到他身上，在第 3 场里另外排" in asked[0]["user"] and settled["rounds"][0]["moves"] == MOVES
    project["chapters"][8]["plan"] = settled
    again = [STEPS[0] | {"does": "他把号牌推到槽沿那一头，左手在衣摆上蹭了蹭"}, *STEPS[1:]]
    kept, told = _settle({**ANSWER, "steps": again}, ANSWER, project=project)
    assert "“他把号牌推到槽沿那一头”两边争的那几手里已经做过了（“把号牌推到槽沿那一头”）" in told[0]["fault"]
    assert "【第 2 场里两边的几手，已经定了】" in told[0]["user"] and (kept["penalty"]["scene"], kept["penalty"]["steps"]) == (3, STEPS)
    _kept, told = _settle({**ANSWER, "quote": "曹驿丞判陆七鞭四十"}, ANSWER, project=project)
    assert "要从写到这个罚的那一场里逐字照抄" in told[0]["fault"], "there it is only pronounced"


def test_the_question_names_nothing_of_any_book():
    assert not re.search(r"潮|塘|书手|盐|宋|鼓|账|绳结|知府|水缸|孟川|韩|牌|签|香|案|灯|祭|鞭|驿|杖|板子|皇帝|哑|手语|诏", PENALTY_SYSTEM)
