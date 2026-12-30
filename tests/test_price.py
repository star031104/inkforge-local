"""Getting through a scene costs something, somebody sets it going, and one scene is the chapter's own."""
from __future__ import annotations

import asyncio

import pytest

from app.director.prose import scene_instruction
from app.planning.plan_review import improve_plan, review_plan
from app.planning.price import main_scene, render_owed
from app.planning.reader_tasks import scene_lengths
from app.planning.scenes import normalize_scenes
from app.story.cast import on_stage

PEOPLE = [{"name": "孟川", "aliases": ["宋九"]}, {"name": "廖三"}, {"name": "韩敬斋"}]


def _scene(outcome: str, **extra) -> dict:
    return {"when": "近午", "place": "值房", "want": "稳住廖三", "obstacle": "廖三要当众按印", "choice": f"{outcome}以前先开口", "outcome": outcome, **extra}


SCENES = [
    _scene("箭杆慢了半道", starts="小陈", size="过场", obstacle="漏壶冻住了"),
    _scene("廖三收下欠条", starts="廖三", size="重头戏", cost="四十贯当着同僚认下，周书办记住了他的左手印"),
    _scene("名册对过", starts="周有德", size="普通", cost="无", obstacle="名册缺了两页"),
]


def _project(*chapters: dict) -> dict:
    return {"characters": PEOPLE, "planning": {"volumes": []}, "memory": {}, "chapters": [*chapters, {"id": "now", "content": "", "plan": {}}]}


def _plan(scenes: list[dict] = SCENES, **extra) -> dict:
    return {"goal": "认下欠账", "key_choice": "当众按下手印认账", "turning_point": "廖三收下欠条", "scenes": normalize_scenes(scenes), **extra}


def _kinds(plan: dict, project: dict | None = None) -> set[str]:
    return {item["kind"] for item in review_plan(project or _project(), 0, plan, 3000)}


def test_a_chapter_that_costs_nothing_and_only_answers_is_staged_again():
    free = [SCENES[0], SCENES[1] | {"cost": "无"}, SCENES[2]]
    assert {"太顺", "一直在应付"} <= _kinds(_plan(free)), "somebody is in the way and gets nothing for it, and nobody but others moves first"
    better = [SCENES[0] | {"starts": "宋九"}, *SCENES[1:]]
    assert not {"太顺", "一直在应付"} & _kinds(_plan(better)), "he pays where it matters, and not in every other scene"
    windy = [scene | {"obstacle": "风大，香点不着", "starts": "宋九"} for scene in free]
    assert "太顺" not in _kinds(_plan(windy)), "the wind takes nothing for letting him pass"
    assert "一直在应付" not in _kinds(_plan(pov_character="廖三")), "through the eyes of another he need not move first"
    bare = [{key: value for key, value in scene.items() if key not in {"starts", "cost", "size"}} for scene in SCENES]
    assert not {"太顺", "一直在应付"} & _kinds(_plan(bare)), "a plan without these fields is the author's own"


def _gives_way(*choices: str) -> dict:
    """A written chapter in which he met whoever stopped him like this."""
    return {"id": "".join(choices), "content": "写成的正文。", "plan": {"goal": "过关", "scenes": [_scene("过了关", choice=choice) for choice in choices]}}


def test_a_lead_who_gives_way_chapter_after_chapter_has_to_stand_for_once():
    softly = [_gives_way("宋九不辩，左手把纸收了"), _gives_way("不争香位，改在台口听"), _gives_way("先问一句", "不再争，退到门外")]
    plan = _plan([SCENES[0], {**SCENES[1], "choice": "孟川不辩旧账，认下补不齐"}, SCENES[2]])

    def found(chapters: list[dict], staged: dict = plan) -> list[str]:
        project = _project(*chapters)
        return [item["message"] for item in review_plan(project, len(chapters), staged, 3000) if item["kind"] == "总在让"]

    (message,) = found(softly)
    assert message.startswith("第 2 场") and "孟川不辩旧账" in message and "第 1、2、3 章" in message
    assert not found(softly[:2]), "twice is his way of being careful"
    assert not found(softly, _plan()), "this time he does not give way"
    assert not found([*softly[:2], {**softly[2], "content": ""}]), "a chapter nobody has read has not happened"
    assert not found([*softly, *(_gives_way("当面把价钱说死") for _ in range(4))]), "long ago"
    assert not found(softly, {**plan, "pov_character": "廖三"}), "that is how another one deals with it"


def test_one_scene_in_which_he_stands_is_enough():
    softly = [_gives_way("宋九不辩，左手把纸收了"), _gives_way("不争香位，改在台口听"), _gives_way("不再争，退到门外")]
    first = {**SCENES[0], "starts": "宋九", "choice": "宋九不争进塘，站在界石外", "cost": "在场的都看见他没进去"}
    plan = _plan([first, {**SCENES[1], "choice": "孟川不辩旧账，认下补不齐"}, SCENES[2]])
    project = _project(*softly)
    stands = [
        {"problem": 1, "code": "2.choice", "rewrite": "孟川把册子按住：“少一册，今天就不画押。”"},
        {"problem": 1, "code": "2.cost", "rewrite": "廖三记下他今天不肯画押，下回带人来"},
    ]

    def improved(*changes: dict) -> dict:
        async def completion(_settings, messages, **_options):
            assert "第 1、2 场都是这样，只改这一场" in messages[1]["content"]
            return {"changes": list(changes)}, []

        return asyncio.run(improve_plan(project, 3, plan, 3000, completion))

    better = improved(*stands)
    assert better["stands"] == 2 and "不画押" in better["scenes"][1]["choice"] and "带人来" in better["scenes"][1]["cost"]
    assert better["scenes"][0] == plan["scenes"][0] and not better["review"]["findings"], "the other scene may stay as it is"
    # What another line spoils does not cost him the price that belongs to his choice.
    better = improved(*stands, {"code": "3.outcome", "rewrite": plan["scenes"][1]["outcome"]})
    assert better["stands"] == 2 and "带人来" in better["scenes"][1]["cost"] and better["scenes"][2]["outcome"] == "名册对过"
    soft = improved({"problem": 1, "code": "2.choice", "rewrite": "孟川不去争，只把册子收好"})
    assert "stands" not in soft and soft["review"]["findings"]


def test_who_begins_a_scene_the_author_has_described_begins_it():
    """She was to come and say it; so that one scene should begin with the lead, he had to ask her for it."""
    plan = _plan([SCENES[0], {**SCENES[1], "cost": "认下了账"}, {**SCENES[2], "cost": "少睡一夜"}])
    asked, changes = [], [
        {"problem": 1, "code": "2.starts", "rewrite": "孟川"}, {"problem": 1, "code": "2.choice", "rewrite": "孟川先开口，叫廖三把欠条拿出来"},
        {"problem": 1, "code": "3.starts", "rewrite": "孟川"},
    ]

    def improved(wish: str, changes: list[dict]) -> dict:
        async def completion(_settings, messages, **_options):
            asked.append(messages[1]["content"])
            return {"changes": changes}, []

        return asyncio.run(improve_plan(_project(), 0, {**plan, **({"by_author": {"wish": wish}} if wish else {})}, 3000, completion))

    assert improved("", changes[:2])["scenes"][1]["starts"] == "孟川" and "作者交代" not in asked[0]
    wish = "廖三自己找上门来讨债，不用孟川去问。\n周有德不说话。"
    kept = improved(wish, changes)
    assert kept["scenes"] == plan["scenes"] and [item["kind"] for item in kept["review"]["findings"]] == ["一直在应付"]
    assert "作者交代：廖三自己找上门来讨债，不用孟川去问。\n作者交代：周有德不说话。" in asked[1].partition("【当前场景安排】")[0]
    other = improved(wish, [*changes[:2], {"problem": 1, "code": "1.starts", "rewrite": "孟川"}])
    assert other["scenes"] == [{**plan["scenes"][0], "starts": "孟川"}, *plan["scenes"][1:]], "he may begin the one nothing was said about"


@pytest.mark.parametrize(("sizes", "main"), [
    (("过场", "重头戏", "普通"), 2), (("普通", "普通", "普通"), 2), (("重头戏", "重头戏", "普通"), 2), (("", "", ""), 0),
])
def test_one_scene_is_the_chapters_own(sizes, main):
    scenes = normalize_scenes([{**scene, "size": size} for scene, size in zip(SCENES, sizes, strict=True)])
    assert main_scene(scenes, _plan()) == main


def test_the_main_scene_gets_the_room_and_a_passage_is_kept_short():
    plan = _plan()
    first, main, last = scene_lengths(_project(), 0, {"plan": plan}, plan["scenes"], 3000)
    assert main > 1500 and first < last < main
    told = [scene_instruction("照计划写", plan["scenes"], number, "前文。", "", plan) for number in (1, 2, 3)]
    assert "这一场是过场，写短" in told[0] and "重头戏" not in told[0]
    assert "挡他的人至少再拦一次" in told[1] and "代价：四十贯当着同僚认下" in told[1]
    assert "重头戏" not in told[2] and "过场" not in told[2]


def test_a_price_is_paid_on_the_page_and_not_read_out_by_the_narrator():
    paid, free = (scene_instruction("照计划写", normalize_scenes(SCENES), number) for number in (2, 3))
    assert "旁白不出来归纳" in paid and "当场付出来" in paid
    assert "旁白不出来归纳" not in free, "代价：无 costs nothing"


def test_what_a_chapter_cost_is_laid_before_the_next_ones_when_it_was_written():
    plan = _plan([*SCENES, _scene("老吴起疑", cost="老吴扣下了他抄坏的那张纸")])
    text = "他当着同僚认下四十贯，周书办盯着那枚左手印看了半天，记住了。"
    project = _project({"id": "c1", "content": text, "plan": plan}, *({"id": f"c{n}", "content": "", "plan": {}} for n in (2, 3)))
    assert render_owed(project, 1) == "- 第1章：四十贯当着同僚认下，周书办记住了他的左手印", "the sheet was never written about"
    assert render_owed(project, 3) and not render_owed({**project, "chapters": [*project["chapters"], {}]}, 4)


def test_a_hold_somebody_far_away_has_on_him_brings_nobody_on_stage():
    plan = _plan([SCENES[0] | {"cost": "韩敬斋那边记下了他的名字"}, SCENES[1]])
    assert on_stage(_project(), {"plan": plan}) == {"廖三"}
