"""Somebody is told at last what was kept from him: he takes it up before anybody speaks of anything else."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.director.prose import scene_instruction
from app.planning.confided import ASKS_HIM, CONFIDED_SYSTEM, FIRST_TIME, KNOWN, NEWS, PLEDGE, UNSAID, confided_in, confided_note, course_of, others_there, own_part, settle_confidences
from app.planning.scenes import normalize_scenes
from app.planning.standoff import COURSES, HEARD_SYSTEM, KNOWN_SYSTEM, OUT_WITH_IT, STANDOFF_SYSTEM, contested, settle_rounds
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_contract import build_contract, render_contract
from app.writing.dialogue_rehearsal import rehearse_dialogue


def _scene(choice: str, **extra: str) -> dict:
    return {
        "when": "入夜", "place": "值房", "want": "请钟四娘带人提前上墩", "obstacle": "钟四娘不肯听一个书手的", "choice": choice,
        "outcome": "钟四娘答应十八那天上墩", "by": "", "starts": "钟四娘", "cost": "把柄交到她手里", "size": "重头戏", "tells": "", **extra,
    }


SCENES = normalize_scenes([
    _scene("孟川不出院，守着铜漏", obstacle="塘丁坐在门槛上", want="守准这一回潮时", outcome="记下一回", size="过场", cost=""),
    _scene("孟川对她说出自己不是原来的宋九，也说出老梁的事"),
])
PLAN = {"goal": "钟四娘答应上墩", "scenes": SCENES, "pov_character": "孟川", "must_avoid": [], "ending_hook": "钟四娘走到门外回头说：报晚了，我绳上添结。"}
TOLD = {
    "scene": 2, "what": "他不是原来的宋九，六年前报晚了，老梁没有回来", "takes": "当他是替宋九顶名逃命的人",
    "asks": "老梁叫什么、家里还有谁，有没有人替他记过", "answer": "没有人记，只有他自己记得", "after": "她不再叫他书手，把绳头递到他手边",
}
SPOKEN = {"scene": 2, "who": "宋九", "to": "钟四娘", "quote": "说出自己不是原来的宋九", "kind": FIRST_TIME}
ROW = {"scene": 2, "who": "孟川", "to": "钟四娘", "lead": True, "own": True, **{key: value for key, value in TOLD.items() if key != "scene"}}
TWO = {
    "what": "他不是原来的宋九", "asks": "原来那个宋九到哪里去了", "answer": "从台上摔下来的那一夜就没有醒，醒来的是他",
    "then": "六年前他报晚了，老梁没有回来", "cue": "一塘的人命压在她绳上，他一个外头来的替谁担惊受怕",
    "then_asks": "晚了多久，够不够一个人从塘脚跑上来", "then_answer": "一刻多，跑得上来，是他没有喊",
}


def _project(plan: dict | None = None) -> dict:
    return ensure_project_defaults({
        "title": "说破", "premise": "孟川借了宋九的名字，六年来没有对人说过老梁的事。", "settings": {"target_words": 3000},
        "characters": [
            {"name": "孟川", "aliases": ["宋九"], "importance": "main", "role": "书手"},
            {"name": "钟四娘", "role": "段长"}, {"name": "塘丁", "role": "看门的"},
        ],
        "chapters": [{"id": "one", "title": "夜话", "content": "", "plan": plan or deepcopy(PLAN)}],
    })


def _settled(*answers: dict, plan: dict = PLAN, project: dict | None = None) -> tuple[list[dict], list[dict]]:
    asked, left = [], list(answers)

    async def completion(_settings, messages, *, validate=None, **options):
        asked.append({"system": messages[0]["content"], "user": messages[1]["content"], **options})
        for place, answer in enumerate(left):
            try:
                validate(answer)
            except ValueError as exc:
                asked[-1].setdefault("faults", []).append(str(exc))
                if place:
                    raise
            else:
                return answer, []
        raise RuntimeError("nobody answers")

    return asyncio.run(settle_confidences(project or _project(), 0, plan, completion))["confided"], asked


def test_how_it_is_taken_is_settled_with_the_words_of_the_plan():
    rows, asked = _settled({"scenes": [SPOKEN], "told": [TOLD]})
    assert rows == [ROW], "by the names on the cards"
    assert asked[0]["system"] == CONFIDED_SYSTEM and "think" in asked[0], "what she makes of it has to be thought up"
    assert "【要答的】第 2 场" in asked[0]["user"], "nobody speaks up in the first scene"
    quiet = {**PLAN, "scenes": [SCENES[0]]}
    assert _settled(plan=quiet) == ([], []), "and nobody is asked where nobody says anything"


def test_in_a_chapter_that_answers_something_every_scene_is_asked_about():
    held_out = _scene("孟川抽出那一页按在案上，指给她看", outcome="钟四娘坐下来听完")
    plain = {**PLAN, "scenes": normalize_scenes([_scene("孟川说这些年报潮的是他自己", outcome="钟四娘坐下来听完"), held_out])}
    assert _settled(plan=plain)[1] == [], "somebody says something in every chapter"
    for answers in ({"chapter_type": "revelation"}, {"means_kind": "谈心交底"}, {"thread_actions": ["谁在报潮：payoff 他自己说了"]}):
        assert "【要答的】第 1、2 场" in _settled(plan={**plain, **answers})[1][0]["user"], "whatever words the plan has for it"
    heard = {**PLAN, "scenes": normalize_scenes([{**held_out, "by": "钟四娘听他亲口承认"}])}
    assert "【要答的】第 1 场" in _settled(plan=heard)[1][0]["user"], "where she knows it from says it as well"


@pytest.mark.parametrize("change", [
    {"kind": KNOWN}, {"kind": NEWS}, {"kind": ASKS_HIM}, {"kind": PLEDGE}, {"kind": UNSAID}, {"quote": "说他是京里来的人"}, {"to": "孟川"}, {"to": "过路的客人"},
])
def test_only_what_really_comes_out_for_the_first_time_counts(change):
    assert _settled({"scenes": [SPOKEN | change], "told": [TOLD]})[0] == []


@pytest.mark.parametrize("answer, fault", [
    ({"scenes": [], "told": []}, "第 2 场没有答"),
    ({"scenes": [SPOKEN], "told": []}, "第 2 场的 what、takes、asks、answer、after 没有写"),
    ({"scenes": [SPOKEN], "told": [TOLD | {"asks": "谁？"}]}, "第 2 场的 asks 没有写"),
    ({"scenes": [SPOKEN], "told": [TOLD | {"after": "她在绳上给老梁添了三十个结，三十户都看见"}]}, "“三十户”资料里没有"),
    ({"scenes": [SPOKEN], "told": [TOLD | TWO | {"then_answer": ""}]}, "第 2 场的 then_answer 没有写"),
    ({"scenes": [SPOKEN | {"quote": "我姓孟，老梁是我害的，你信不信都随你"}], "told": [TOLD]}, "第 2 场的 quote 计划里没有"),
])
def test_half_an_answer_goes_back(answer, fault):
    rows, asked = _settled(answer, {"scenes": [SPOKEN], "told": [TOLD]})
    assert fault in asked[0]["faults"][0] and rows == [ROW]
    assert _settled(answer)[0] == [], "and without a better one the scene is written as planned"


def test_what_he_stops_the_lead_with_is_no_secret_coming_out():
    """朝廷的银子只认太平账 is his reason; what he has kept quiet he owns up to in the chapter after this one."""
    argued = {**PLAN, "scenes": normalize_scenes([_scene("孟川把私记摊开", obstacle="钟四娘当面说“报实了，来年没有人给我们修塘”")])}
    says = {"scene": 1, "who": "钟四娘", "to": "孟川", "quote": "报实了，来年没有人给我们修塘", "kind": FIRST_TIME}
    told = {**TOLD, "scene": 1, "what": "报实了，来年没有人修塘", "asks": "那压着不报，死的人就少了吗"}
    argued["thread_actions"] = ["谁在报潮：payoff 他自己说了"]
    owed = "他自己的道理，钟四娘：他拦了这么久，说出口的都是规矩和数目，读者还没有听他说过自己顾着什么。这一章他又在拦，借眼前这件事让他用自己的话当面说出一句"
    rows, asked = _settled({"scenes": [says], "told": [told]}, plan={**argued, "owed": ["别的一件", owed]})
    assert rows == [] and "【还没有到说破的时候】钟四娘：" in asked[0]["user"] and "faults" not in asked[0]
    owns = "他自己的道理，钟四娘：读者还没有听他说过为什么（怕来年没有人修塘）。这一章他认下来，让他自己把这个缘故说出口"
    for line in (owns, "他自己的道理，塘丁：他拦了这么久"):
        rows, asked = _settled({"scenes": [says], "told": [told]}, plan={**argued, "owed": [line]})
        assert [row["who"] for row in rows] == ["钟四娘"] and ("【还没有到说破的时候】" in asked[0]["user"]) is (line != owns)


def test_the_second_thing_is_not_out_with_the_first():
    early = TOLD | TWO | {"answer": "六年前报晚了的是他，老梁没有回来的也是因为他"}
    rows, asked = _settled({"scenes": [SPOKEN], "told": [early]}, {"scenes": [SPOKEN], "told": [TOLD | TWO]})
    assert "第二件（六年前他报晚了，老梁没有回来）前面已经说出来了" in asked[0]["faults"][0] and rows[0]["answer"] == TWO["answer"]


def test_only_who_is_named_in_the_scene_can_overhear_it():
    project = _project()
    project["characters"].append({"name": "邬书手", "role": "管收页的书手"})
    guarded = normalize_scenes([_scene("孟川说出自己是谁", obstacle="塘丁坐在门槛上，钟四娘不信一个书手")])
    assert others_there(project, guarded, 1, ROW) == "塘丁", "any clerk is not 邬书手"
    assert others_there(project, SCENES, 1, ROW) == "塘丁"


def test_whoever_was_there_a_moment_ago_is_there_still():
    """The guard was on the threshold before and after; nobody asked how he was not to hear what came between."""
    guard, told = _scene("孟川不出院", obstacle="塘丁坐在门槛上"), _scene("孟川说出自己是谁")
    scenes = normalize_scenes([guard, told | {"when": "入夜，紧接着上一场"}, _scene("孟川送她出去", when="四更")])
    assert others_there(_project(), scenes, 2, ROW) == "塘丁"
    assert others_there(_project(), normalize_scenes([told, guard | {"when": "紧接着上一场"}]), 1, ROW) == "塘丁", "who sits there afterwards has not just come"
    for elsewhere in ({"place": "闸口"}, {"when": "次日清早"}):
        assert others_there(_project(), normalize_scenes([guard, told | elsewhere]), 2, ROW) == "", elsewhere


def _woke_up_as_another(plan: dict | None = None) -> dict:
    return {**_project(plan), "premise": "孟川醒来成了书手宋九，六年来没有对人说过老梁的事。"}


def test_how_he_came_by_this_life_he_cannot_explain():
    """醒来就在这身子里, he said by the way, and she went on about the calendar."""
    strange = TOLD | {"answer": "醒来就在这身子里，原来的宋九怎么了他不知道"}
    plain = TOLD | {"answer": "睁开眼就在值房里，人人叫他宋九，再往前的他没有见过"}
    rows, asked = _settled({"scenes": [SPOKEN], "told": [strange]}, {"scenes": [SPOKEN], "told": [plain]}, project=_woke_up_as_another())
    assert "【孟川要是说起自己的来历】怎么会成了宋九，他自己也讲不清" in asked[0]["user"]
    assert "第 2 场的 answer 里有“这身子”：钟四娘没有听说过这种事，接不住" in asked[0]["faults"][0] and rows[0]["answer"] == plain["answer"]
    knowing = TOLD | {"asks": "这副身子怎么落到他手里"}
    _rows, asked = _settled({"scenes": [SPOKEN], "told": [knowing]}, {"scenes": [SPOKEN], "told": [plain]}, project=_woke_up_as_another())
    assert "第 2 场的 asks 里有“这副身子”：钟四娘没有听说过这种事，孟川也没有这样说过" in asked[0]["faults"][0]
    taken = TOLD | {"takes": "当他是撞了邪、叫水鬼附了身"}
    assert "faults" not in _settled({"scenes": [SPOKEN], "told": [taken]}, project=_woke_up_as_another())[1][0], "what she makes of it is her own"


def test_a_plan_that_wants_it_explained_and_a_man_with_one_life_are_left_alone():
    strange = {"scenes": [SPOKEN], "told": [TOLD | {"answer": "醒来就在这身子里，原来的宋九怎么了他不知道"}]}
    plan = deepcopy(PLAN)
    plan["scenes"][1]["choice"] += "，说自己是借尸还魂"
    assert "faults" not in _settled(strange, plan=plan, project=_woke_up_as_another(plan))[1][0]
    rows, asked = _settled(strange)
    assert "faults" not in asked[0] and "要是说起自己的来历" not in asked[0]["user"] and rows[0]["answer"].startswith("醒来就在这身子里")


def test_the_words_of_the_plan_may_be_put_into_his_mouth():
    assert _settled({"scenes": [SPOKEN | {"quote": "我不是原来的宋九"}], "told": [TOLD]})[0] == [ROW], "说出自己不是原来的宋九"


def test_to_go_on_demanding_proof_is_not_to_have_heard_it():
    for demand in ("官历写着未时，凭什么叫她信他算的", "她不肯听一个书手的，为什么要带人提前上墩"):
        rows, asked = _settled({"scenes": [SPOKEN], "told": [TOLD | {"asks": demand}]}, {"scenes": [SPOKEN], "told": [TOLD]})
        assert "是他先前就拿来拦人的话" in asked[0]["faults"][0] and rows == [ROW]
    stubborn, _asked = _settled({"scenes": [SPOKEN], "told": [TOLD | {"asks": demand}]})
    assert stubborn[0]["takes"] == TOLD["takes"], "what she takes it for is worth having all the same"


def test_two_things_do_not_come_out_in_one_breath():
    rows, _asked = _settled({"scenes": [SPOKEN], "told": [TOLD | TWO]})
    row = rows[0]
    assert {key: row[key] for key in TWO} == TWO
    hers = course_of(row, SCENES[1]["obstacle"], "孟川", "塘丁")
    assert len(hers) == 10 and "塘丁这时候要是在跟前听得见，先有一件看得见的事把人支开" in hers[3] and TWO["asks"] in hers[4]
    assert "谁是躲着塘丁进来的，就不能叫塘丁看见，更不去支使他" in hers[3]
    assert "答完不往下讲" in hers[5] and hers[6].startswith("钟四娘") and TWO["cue"] in hers[6], "she makes him say it"
    assert TWO["then"] in hers[7] and TWO["then"] not in "".join(hers[:7]) and TWO["then_asks"] in hers[8] and TWO["then_answer"] in hers[9]
    his = course_of({**row, "who": "钟四娘", "to": "孟川"}, "钟四娘不肯说", "孟川")
    assert len(his) == 10 and his[6].startswith("钟四娘答") and TWO["cue"] in his[7] and TWO["then"] in his[8] and TWO["then_asks"] in his[9]
    plan = {**deepcopy(PLAN), "confided": rows}
    note = confided_note(plan, 2)
    assert "两件不要一口气说完" in note and "钟四娘没有听过这件事，问话里不能先提到它" in note and "两件" not in confided_note({**PLAN, "confided": [ROW]}, 2)
    hears, says = own_part(plan, ["钟四娘"])[0], own_part(plan, ["孟川"])[0]
    assert TWO["cue"] in hears and TWO["then_asks"] in hears and TWO["cue"] in says and TWO["then_answer"] in says
    assert "他不是原来的宋九；六年前他报晚了" in render_contract({"plan": plan})


@pytest.mark.parametrize("change, fault", [
    ({"cue": ""}, "没有写 cue：钟四娘哪一句话逼得孟川把第二件也说出来"),
    ({"cue": "那老梁没有回来，是不是也怪他"}, "的 cue 里有“老梁没有”，这时候钟四娘还没有听孟川说起第二件"),
    ({"then_answer": "是他想再核一遍，老梁没有回来"}, "的 then_answer 又说了一遍“老梁没有回来”"),
    ({"then": "六年前他晚报二十分钟，老梁没有回来", "then_asks": "一个数怎么就要了一条命"}, "“二十分钟”钟四娘听不懂：孟川一出口就换成钟四娘的说法（说成“一刻多”）"),
])
def test_the_second_thing_is_drawn_out_of_him_and_told_once(change, fault):
    """为什么非再核一遍不可, she asked, before he had said that he ever checked anything twice."""
    project = _project()
    project["premise"] += "一个时辰分八刻，二十分钟是一刻多。"
    rows, asked = _settled({"scenes": [SPOKEN], "told": [TOLD | TWO | change]}, project=project)
    said = "；".join(asked[0]["faults"])
    assert fault in said and rows and rows[0]["then_asks"] == (TWO | change)["then_asks"], "it is worth having all the same"
    assert not _settled({"scenes": [SPOKEN], "told": [TOLD | TWO]}, project=project)[1][0].get("faults")


def test_without_what_draws_it_out_it_comes_after_a_pause():
    row = {**ROW, **TWO, "cue": ""}
    hers = course_of(row, SCENES[1]["obstacle"], "孟川")
    assert len(hers) == 8 and "停一停，才说出第二件" in hers[5] and TWO["then_asks"] in hers[6]
    assert len(course_of({**row, "who": "钟四娘", "to": "孟川"}, "钟四娘不肯说", "孟川")) == 8
    assert "答完停一停" in confided_note({**PLAN, "confided": [row]}, 2)


def test_he_says_it_her_way_from_the_start():
    """How long 二十分钟 is was all she asked about a man who had died of it."""
    project = _project()
    project["premise"] += "一个时辰分八刻，二十分钟是一刻多。"
    late = {"then": "六年前他晚报二十分钟，老梁没有回来", "then_asks": "二十分钟是多久，够不够跑上来"}
    rows, asked = _settled({"scenes": [SPOKEN], "told": [TOLD | TWO | late]}, project=project)
    assert "也就不用问这是多久，追问这件事本身" in asked[0]["faults"][0] and rows, "asked about once, and tolerated"
    hers = late | {"then": "六年前他晚报了一刻多，老梁没有回来", "then_asks": "他当时为什么没有先喊人"}
    assert not _settled({"scenes": [SPOKEN], "told": [TOLD | TWO | hers]}, project=project)[1][0].get("faults")


def test_the_one_in_the_way_is_not_to_wave_it_aside():
    hers = course_of(ROW, SCENES[1]["obstacle"], "孟川")
    assert len(hers) == 6 and "说出了口" in hers[3] and "支开" not in hers[3] and hers[4].startswith("钟四娘先接这件事本身") and TOLD["asks"] in hers[4] and TOLD["answer"] in hers[5]
    his = course_of({**ROW, "who": "钟四娘", "to": "孟川"}, "钟四娘不肯说", "孟川")
    assert his[4].startswith("钟四娘把一直瞒着的事说出了口") and his[5].startswith("孟川先接这件事本身"), "whoever stands in the way has the odd moves"


def test_what_is_left_of_the_minutes_the_program_puts_into_quarters():
    """潮来得快，慢一步人就撤不下来, he answered, and how long 二十分钟 is she still did not know."""
    project = _project()
    project["premise"] += "一个时辰分八刻，二十分钟是一刻多。"
    late = TOLD | TWO | {"then": "六年前他晚报二十分钟，老梁没有回来"}
    asked_how_long, not_asked = late | {"then_asks": "二十分钟是多久，够不够跑上来", "then_answer": "跑得上来，是他没有喊"}, late | {"then_asks": "老梁家里还有谁"}
    row = _settled({"scenes": [SPOKEN], "told": [asked_how_long]}, project=project)[0][0]
    assert row["then_answer"] == "那工夫照这里的说法是一刻多；跑得上来，是他没有喊" and "二十分钟" in row["then"]
    row = _settled({"scenes": [SPOKEN], "told": [not_asked]}, project=project)[0][0]
    assert row["then"] == "六年前他晚报一刻多，老梁没有回来"


def test_what_the_minutes_come_to_stands_in_the_question():
    plan = {**PLAN, "scenes": normalize_scenes([_scene("孟川说出自己不是原来的宋九，六年前晚报二十分钟")])}
    project = _project()
    assert "【时长换算】" not in _settled(plan=plan, project=project)[1][0]["user"], "a book without 时辰 has minutes of its own"
    project["world_entries"].append({"id": "s", "title": "尺度", "content": "一个时辰：八刻；一支线香燃半个时辰，合四刻。", "source": "scales", "enabled": True})
    assert "二十分钟＝一刻多（一支线香烧掉三分之一的工夫）" in _settled(plan=plan, project=project)[1][0]["user"]
    (row,), _asked = _settled({"scenes": [SPOKEN | {"scene": 1}], "told": [TOLD | TWO | {"scene": 1}]}, plan=plan, project=project)
    note = confided_note({**plan, "confided": [row]}, 1)
    assert "照钟四娘的说法：二十分钟＝一刻多" in note and "不说出口" in note, "whoever writes the scene has them before him"
    assert "的说法：" not in confided_note({**PLAN, "confided": [ROW]}, 2)


def test_what_he_tells_her_answers_what_she_had_asked():
    """凭什么信你, and he told her how a man had died."""
    demands = {"cue": "你一个外头来的，凭什么叫一塘的人听你的"}
    back = {"back": "这一回他没有等到十足把握，先来告诉她，错了他去挨板子"}
    rows, asked = _settled({"scenes": [SPOKEN], "told": [TOLD | TWO | demands]}, {"scenes": [SPOKEN], "told": [TOLD | TWO | demands | back]})
    assert "还没有答上：写 back" in asked[0]["faults"][0] and rows[0]["back"] == back["back"]
    assert not _settled({"scenes": [SPOKEN], "told": [TOLD | TWO]})[1][0].get("faults"), "whatever else draws it out of him it is an answer to"
    twice = {"back": "六年前他报晚了，老梁没有回来，他记到如今"}
    assert "back 又说了一遍" in _settled({"scenes": [SPOKEN], "told": [TOLD | TWO | demands | twice]})[1][0]["faults"][0]
    plan = {**PLAN, "confided": rows}
    last = course_of(rows[0], SCENES[1]["obstacle"], "孟川")[-1]
    assert back["back"] in last and back["back"] in confided_note(plan, 2)
    assert "接回" not in confided_note({**PLAN, "confided": [{**ROW, **TWO}]}, 2)
    assert back["back"] in own_part(plan, ["孟川"])[0] and "有过那一回" not in CONFIDED_SYSTEM, "seven of eight answers began with it"


def test_the_exchange_is_worked_out_around_it():
    moves = [
        {"who": "钟四娘", "does": "说官历写着未时，她凭什么听一个书手的", "with": "官历"},
        {"who": "孟川", "does": "翻开册子，说前两回都对得上", "with": "册子"},
        {"who": "钟四娘", "does": "不看册子，问他从前不会量潮，怎么忽然会了", "with": "认得宋九"},
        {"who": "孟川", "does": "压低声音说自己不是原来的宋九，六年前报晚了，老梁没有回来", "with": "老梁的事"},
        {"who": "钟四娘", "does": "问老梁家里还有谁，有没有人替他记过", "with": "她绳上的结"},
        {"who": "孟川", "does": "答没有人记，只有他自己记得，把册子推到她手边", "with": "册子"},
    ]
    seen = []

    async def completion(_settings, messages, *, validate=None, **_options):
        system = messages[0]["content"]
        seen.append((system, messages[1]["content"]))
        if system == STANDOFF_SYSTEM:
            unsaid = [{"kind": "身份来历", "who": "孟川", "before": "塘丁", "what": "他不是原来的宋九，六年前报晚了"}]
            validate(answer := {"scenes": [{"scene": 2, "blocks": "钟四娘", "unsaid": unsaid, "moves": moves, "yields": "她也有一根绳子记着没有人记的人，塘丁就在外头，不能再问下去"}]})
            return answer, []
        if system == HEARD_SYSTEM:
            validate(answer := {"pairs": [{"n": number, "hears": "", "verdict": "听不出"} for number in range(1, 4)]})
            return answer, []
        assert system == KNOWN_SYSTEM
        return {}, []

    plan = asyncio.run(settle_rounds(_project(), 0, {**deepcopy(PLAN), "confided": [ROW]}, completion))
    steps = seen[0][1].split("【走法】\n")[1]
    assert "第 5 手，钟四娘先接这件事本身" in steps and not any(line in steps for line in COURSES["亮得晚"][3:]) and "【要排的】第 2 场" in steps
    assert plan["rounds"][0]["course"] == OUT_WITH_IT and len(plan["rounds"][0]["moves"]) == 6, "what he says to her alone is no slip before the guard"


MOVES = [
    {"who": "钟四娘", "does": "说官历写着未时，她凭什么听一个书手的", "with": "官历"}, {"who": "孟川", "does": "翻开册子，说前两回都对得上", "with": "册子"},
    {"who": "钟四娘", "does": "不看册子，问他从前不会量潮，怎么忽然会了", "with": "认得宋九"},
    {"who": "孟川", "does": "压低声音说自己不是原来的宋九，六年前晚报一刻多，老梁没有回来", "with": "老梁的事"},
    {"who": "钟四娘", "does": "问老梁家里还有谁，有没有人替他记过", "with": "她绳上的结"}, {"who": "孟川", "does": "答没有人记，只有他自己记得，把册子推到她手边", "with": "册子"},
]


def test_the_guard_on_the_threshold_does_not_take_her_place():
    """The guard got every odd move, and she one of ten; nobody made him speak of the dead man."""
    scenes = normalize_scenes([SCENES[0], _scene("孟川对她说出自己不是原来的宋九，也说出老梁的事", obstacle="钟四娘只认绳结；塘丁坐在门槛上")])
    row = {**ROW, "lengths": "二十分钟＝一刻多"}
    minutes = [move | {"does": move["does"].replace("一刻多", "二十分钟")} for move in MOVES]
    asked = []

    def exchange(moves: list[dict], blocks: str = "塘丁") -> dict:
        return {"scenes": [{"scene": 1, "blocks": blocks, "unsaid": [], "moves": moves, "yields": "她也有一根绳子记着没有人记的人，不能再问下去"}]}

    def settle(*answers: dict) -> dict:
        left = list(answers)

        async def completion(_settings, messages, *, validate=None, **_options):
            asked.append(messages[1]["content"])
            while True:
                try:
                    validate(answer := left.pop(0))
                    return answer, []
                except ValueError as exc:
                    asked.append(str(exc))
                    if not left:
                        raise

        return asyncio.run(settle_rounds(_project(), 0, {**deepcopy(PLAN), "scenes": scenes, "confided": [row]}, completion))

    plan = settle(exchange(MOVES))
    assert "【拦的人】钟四娘：blocks 就写这个名字" in asked[0] and "【时长换算】说给钟四娘听的，照这个说：二十分钟＝一刻多" in asked[0]
    assert plan["rounds"][0]["blocks"] == "钟四娘" and plan["rounds"][0]["scene"] == 2, "one scene was asked for, whatever number stands on it"
    guards = [move | {"who": "塘丁"} if place in (0, 4) else move for place, move in enumerate(MOVES)]
    asked.clear()
    assert settle(exchange(guards), exchange(MOVES, "钟四娘"))["rounds"] and "手是钟四娘" in asked[1]
    asked.clear()
    assert settle(exchange(minutes), exchange(minutes))["rounds"][0]["moves"] == minutes and "“二十分钟”钟四娘听不懂" in asked[1], "asked about once"


def test_the_scene_in_which_it_comes_out_is_the_one_to_work_out():
    scenes = normalize_scenes([_scene("孟川翻开册子给她看"), _scene("孟川对她说出自己不是原来的宋九", size="普通", cost="")])
    plan = {**PLAN, "scenes": scenes}
    assert contested(plan)[0] == 1 and contested({**plan, "confided": [ROW]})[0] == 2
    assert contested({**plan, "confided": [{**ROW, "lead": False}]})[0] == 1, "what the boy has seen does not push the chapter aside"
    assert contested({**plan, "confided": [{**ROW, "own": False}]})[0] == 1, "nor what the lead passes on of it"
    old = {key: value for key, value in ROW.items() if key != "own"}
    assert contested({**plan, "confided": [old]})[0] == 2, "a plan that was made before the question was asked"


@pytest.mark.parametrize(("what", "own"), [
    ("他不是原来的宋九，六年前报晚了", True), ("自己六年前报晚了，老梁没有回来", True), ("六年前报晚了二十分钟", True),
    ("钟四娘夜里从后门进过签厅", False), ("塘丁昨夜睡着了，宋九替他守着", True),
])
def test_his_own_secret_is_one_thing_and_what_he_passes_on_another(what, own):
    row = {**TOLD, "what": what, "answer": "是，没有别的"}
    rows, _asked = _settled({"scenes": [SPOKEN], "told": [row]}, {"scenes": [SPOKEN], "told": [row]})
    assert [found["own"] for found in rows] == [own]


def test_the_writer_the_critics_and_both_of_them_know_of_it():
    plan = {**deepcopy(PLAN), "confided": [ROW]}
    note = confided_note(plan, 2)
    assert note in scene_instruction("写", SCENES, 2, plan=plan) and "追问的：老梁叫什么" in note and "钟四娘听完，先给一下反应" in note and "从这一刻起待孟川" in note
    assert confided_note(plan, 1) == "" and confided_in({"confided": None}, 2) == {}
    tasks = [task for task in build_contract({"plan": plan})["tasks"] if task["kind"] == "说破以后"]
    assert len(tasks) == 1 and "钟四娘头一回听孟川说出这件事" in tasks[0]["text"] and tasks[0]["text"] in render_contract({"plan": plan})
    assert own_part(plan, ["钟四娘"])[0].startswith("头一回听孟川说") and own_part(plan, ["孟川", "宋九"])[0].startswith("把一直瞒着的事说给钟四娘")
    assert own_part(plan, ["塘丁"]) == []


def test_nobody_rehearses_the_last_words_of_another():
    heard = {}

    async def completion(_settings, messages, **_options):
        user = messages[1]["content"]
        heard[user.split("【你是】")[1][:3]] = user
        return {"intent": "过这一关", "lines": ["你听我说。"], "actions": []}, []

    asyncio.run(rehearse_dialogue(_project({**deepcopy(PLAN), "confided": [ROW]}), 0, {}, completion))
    assert "收束：钟四娘走到门外回头说" in heard["钟四娘"] and "头一回听孟川说" in heard["钟四娘"]
    assert "收束" not in heard["孟川（"] and "本场目标" in heard["孟川（"], "told of it he says it before she does"
