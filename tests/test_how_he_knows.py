"""Whoever finds something out knows it from something, and a word given has a sequel."""
from __future__ import annotations

import asyncio

import pytest

from app.director.prose import HANDS_NOTE, scene_instruction
from app.planning.plan_facts import check_plan_facts
from app.planning.plan_review import GROUNDLESS, OPEN, OUT_OF_SIGHT, UNSTAGED, improve_plan, review_plan
from app.planning.scenes import normalize_scenes, scene_beat
from tests.test_plan_facts_and_second_look import _plan, _project

TIDE = {"when": "半夜", "place": "石墩旁", "want": "量准这一回", "obstacle": "风把香吹偏", "choice": "左手记下两样数", "outcome": "量得子时初刻水到，记差三刻"}
BET = {
    "when": "第二天午后", "place": "旧闸口", "want": "让她信一回", "obstacle": "她要一样押头", "choice": "报出酉时四刻",
    "outcome": "她让人撤下滩，说晚一刻就把条子贴上闸柱",
}
LAMP = "漏箭指着初刻，台上换了灯"
CAME = {"when": "黄昏", "place": "旧闸口", "want": "等水来", "obstacle": "她不肯先开口", "choice": "站着不走", "outcome": "水比他报的晚两刻漫过石槛"}


def _findings(*scenes: dict, kind: str = GROUNDLESS) -> list[str]:
    plan = _plan(scenes=normalize_scenes(list(scenes)))
    return [item["message"] for item in review_plan(_project(), 4, plan, 3000) if item["kind"] == kind]


def test_a_scene_says_by_what_he_knows_it():
    scene, bare = normalize_scenes([{**TIDE, "by": "台上换了灯"}, TIDE])
    assert scene["by"] == "台上换了灯" and bare["by"] == ""
    assert "结果：量得子时初刻水到，记差三刻；他凭什么知道：台上换了灯" in scene_beat(scene) and "凭什么" not in scene_beat(bare)


@pytest.mark.parametrize(("outcome", "asked"), [
    ("量得子时初刻水到，记差三刻", True), ("他认出那是自己的字", True), ("水在子时初刻漫过石槛", True),
    ("约好第二天酉时三刻再来", False), ("掌柜收下欠条，走了", False), ("他认出来那人，先让到一边", False),
])
def test_a_result_nobody_could_know_is_asked_about(outcome, asked):
    found = _findings({**TIDE, "outcome": outcome}, BET)
    assert bool(found) is asked
    assert not asked or found[0].startswith("第 1 场的结果是“") and "1.by 却空着" in found[0]
    assert _findings({**TIDE, "outcome": outcome, "by": LAMP}, BET) == []


def test_that_it_came_is_not_the_hour_it_came():
    # 钟四娘 has a card in this project: the 钟 of a name strikes no hour.
    assert _findings({**TIDE, "by": "看见水漫过石墩，钟四娘喊了一声"}, BET) == ["第 1 场的结果写着“量得子时初刻水到，记差三刻”，1.by 只说得出它来了（“看见水漫过石墩，钟四娘喊了一声”），说不出是几刻"]
    assert _findings({**TIDE, "outcome": "水漫过石墩", "by": "看见水漫过石墩"}, BET) == [], "nobody named an hour"


def test_a_word_given_for_a_case_is_asked_after():
    assert _findings(TIDE, BET, CAME, kind=OPEN) == ["第 2 场讲定了“她让人撤下滩，说晚一刻就把条子贴上闸柱”，后面哪一场也没有写那个情况来了没有、谁照着做了"]
    assert _findings(TIDE, BET, {**CAME, "outcome": "水晚两刻漫过石槛，她把条子贴上闸柱"}, kind=OPEN) == []
    assert _findings(TIDE, CAME, BET, kind=OPEN) == [], "what the last scene arranges belongs to later chapters"
    assert _findings({**TIDE, "outcome": "掌柜限他三日还清，否则扣下箱子"}, CAME, kind=OPEN) == [], "a day that has not come yet"


def test_what_the_chapter_does_for_a_thread_is_done_in_a_scene():
    def found(*actions: str, scenes: tuple = (TIDE, BET), ending: str = "") -> list[str]:
        plan = _plan(scenes=normalize_scenes(list(scenes)), thread_actions=list(actions), **({"ending_hook": ending} if ending else {}))
        return [item["message"] for item in review_plan(_project(), 4, plan, 3000) if item["kind"] == UNSTAGED]

    (nowhere,) = found("谁撕了那三页？：advance + 掌柜问起旧箱子的下落，他说早已上了锁")
    assert nowhere.startswith("这一章要办的“掌柜问起旧箱子的下落，他说早已上了锁”，没有哪一场写谁在哪里把它做出来")
    asked = {**TIDE, "outcome": "掌柜问起旧箱子，他说箱子早上了锁"}
    assert found("谁撕了那三页？：advance + 掌柜问起旧箱子的下落，他说早已上了锁", scenes=(asked, BET)) == []
    assert found("谁撕了那三页？：advance + 他回头说旧箱子还锁着", ending="他走到门口，回头说旧箱子还锁着。") == [], "said once, as the chapter ends"
    assert found("水来得早不早？：advance——子时初刻水到，记差三刻") == [], "however the planner joins the two"
    assert found("水来得早不早？", "谁撕了那三页？：payoff") == [], "nothing is said of what is to be done"
    plan = _plan(scenes=[], thread_actions=["谁撕了那三页？：advance + 掌柜问起旧箱子的下落，他说早已上了锁"])
    assert UNSTAGED not in {item["kind"] for item in review_plan(_project(), 4, plan, 3000)}, "a plan without scenes has another fault first"


def test_the_chapter_closes_on_something_he_can_still_see():
    """印留在闸桩石上，没人收, and by then he stood in front of the yamen on the other side of the town."""
    def found(place: str, ending: str) -> list[str]:
        plan = _plan(scenes=normalize_scenes([TIDE, {**CAME, "place": place}]), ending_hook=ending)
        return [item["message"] for item in review_plan(_project(), 4, plan, 3000) if item["kind"] == OUT_OF_SIGHT]

    left_behind = "书童抱箱上马；旧箱子留在石墩上，没有人去搬"
    (gone,) = found("渡口石墩边、县衙门前", left_behind)
    assert gone.startswith("最后一场先在“渡口石墩边”，后来到了“县衙门前”，章末却停在“旧箱子留在石墩上，没有人去搬”") and "就停在“渡口石墩边”" in gone
    assert found("渡口石墩边", left_behind) == [] and found("县衙门前、渡口石墩边", left_behind) == []
    assert found("渡口石墩边、县衙门前", "他在县衙门前站住，箱子留在石墩上") == [], "the place he is in now is part of it"
    assert found("渡口石墩边、县衙门前", "谁也没有说话") == [] and found("", left_behind) == []


def test_the_missing_ground_is_put_into_its_own_line():
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages)
        return {"changes": [{"problem": 1, "code": "1.by", "rewrite": LAMP}, {"problem": 1, "code": "2.by", "rewrite": "无"}]}, []

    plan = _plan(scenes=normalize_scenes([TIDE, BET]))
    better = asyncio.run(improve_plan(_project(), 4, plan, 3000, completion))
    assert "[1.by] 凭什么知道：（空）" in asked[0][1]["content"] and "说“没有来由”的，补那一场的 by" in asked[0][0]["content"]
    assert [scene["by"] for scene in better["scenes"]] == [LAMP, ""] and f"他凭什么知道：{LAMP}" in better["scene_beats"][0]


def test_what_cannot_be_seen_from_there_is_changed_and_a_word_given_has_a_sequel():
    project = _project()
    project["production_spec"] = "这座城有一条老规矩：半夜不敲钟，只在台上换灯。"
    sent = []

    async def completion(_settings, messages, **_options):
        sent.append(messages)
        return {"conflicts": [
            {"code": "scene1.by", "quote": "听见钟响了三下", "fact": "半夜不敲钟，只在台上换灯", "rewrite": "抬头看见台上换了灯"},
            {"code": "scene3.outcome", "quote": "水比他报的晚两刻漫过石槛", "fact": "说晚一刻就把条子贴上闸柱",
             "rewrite": "水比他报的晚两刻漫过石槛；她把条子贴上闸柱，自己又揭了下来"},
        ]}, []

    plan = _plan(scenes=normalize_scenes([{**TIDE, "by": "听见钟响了三下"}, BET, CAME]))
    fixed = asyncio.run(check_plan_facts(project, 4, plan, completion))
    assert "[scene1.by] 第1场凭什么知道：听见钟响了三下" in sent[0][1]["content"] and "8. 话没有下文" in sent[0][0]["content"]
    assert fixed["scenes"][0]["by"] == "抬头看见台上换了灯" and "他凭什么知道：抬头看见台上换了灯" in fixed["scene_beats"][0]
    assert fixed["scenes"][2]["outcome"].endswith("自己又揭了下来"), "what proves it stands in an earlier scene of the plan"


def test_the_writer_is_told_what_nobody_knows_yet():
    scenes = normalize_scenes([{**TIDE, "by": "台上换了灯"}, BET, CAME])
    first = scene_instruction("写这一章。", scenes, 1)
    assert "他凭什么知道：台上换了灯" in first and "他还不知道）：" in first and "也不要让他心里先知道" in first
    assert "还不知道）：" not in scene_instruction("写这一章。", scenes, 3, "前文。"), "the last scene has nothing after it"
    assert "正文里就要有告诉他的那一样" in HANDS_NOTE
