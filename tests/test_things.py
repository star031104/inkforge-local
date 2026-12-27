"""Two notebooks that look alike stay two: what is which is settled before the chapter is written."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.planning.plan_facts import PLAN_FACTS_SYSTEM
from app.planning.scenes import normalize_scenes
from app.planning.service import build_planning_handlers
from app.planning.things import GIVEN, NOTHING, OWN, THINGS_SYSTEM, mixed_up, tell_apart, thing_lines
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_contract import render_contract
from app.writing.requests import ChapterActionRequest


def _scene(place: str, **change: str) -> dict:
    return {
        "when": "午后", "place": place, "want": "量出这一回的潮时", "obstacle": "风把香吹歪", "choice": "在作废那页上画叉，写明缘由",
        "outcome": "这一回不记", "by": "", "starts": "孟川", "cost": "白烧一支香", "size": "普通", "tells": "", **change,
    }


SCENES = normalize_scenes([
    _scene("后檐"),
    _scene("值房", want="让廖三点清五册抄本", obstacle="廖三翻到画叉那页，按住问是不是拿作废的糊弄", choice="把缘由念给他听", outcome="廖三合上册子，说十三来取"),
])
PLAN = {"goal": "量准潮时，应付过廖三", "scenes": SCENES, "must_avoid": ["不写钟四娘来问撤户"]}
NOTES = {"name": "孟川私记的册子", "holds": "他逐日量的潮时", "words": [
    {"code": "scene1.choice", "said": "作废那页"}, {"code": "scene2.obstacle", "said": "画叉那页"},
]}
COPIES = {"name": "五册抄本", "holds": "替廖三抄的旧账", "words": [
    {"code": "scene2.want", "said": "五册抄本"}, {"code": "scene2.outcome", "said": "册子"},
]}
OPENS = {"code": "scene2.obstacle", "who": "廖三", "thing": NOTES["name"], "how": OWN, "came_for": COPIES["name"]}
COUNTS = {"code": "scene2.want", "who": "廖三", "thing": COPIES["name"], "how": OWN, "came_for": COPIES["name"]}
LISTED = {"things": [NOTES, COPIES], "uses": [COUNTS, OPENS]}
CONFLICT = {
    "code": "scene2.obstacle", "quote": "廖三翻到画叉那页，按住问是不是拿作废的糊弄", "fact": "这是两样东西，“孟川私记的册子”不在“五册抄本”里",
    "rewrite": "廖三翻到第三册一处涂改，按住问是不是拿抄错的糊弄",
}


def _project(plan: dict | None = None, **route) -> dict:
    return ensure_project_defaults({
        "title": "两本册子", "premise": "书手孟川替廖三抄旧账抵债，自己私记潮时。", "settings": {"target_words": 3000},
        "characters": [{"name": "孟川", "importance": "main"}, {"name": "廖三"}],
        "chapters": [
            {"id": "before", "title": "昨夜", "content": "孟川把册子塞回衣里。"},
            {"id": "now", "title": "点册", "content": "", "plan": plan or {}, "route": route},
        ],
    })


def _answering(*answers: dict):
    """A model that gives these lists one after the other, and is asked again when one does not hold."""
    asked, left = [], list(answers)

    async def completion(_settings, messages, *, validate=None, **options):
        while left:
            asked.append({"messages": messages, **options})
            try:
                validate(answer := left.pop(0))
                return answer, []
            except ValueError as exc:
                asked[-1]["fault"] = str(exc)
        raise ValueError("没有答好")

    return completion, asked


def _listing(*answers: dict) -> tuple[dict, list[dict]]:
    completion, asked = _answering(*answers)
    return asyncio.run(tell_apart(_project(PLAN), 1, PLAN, completion)), asked


def test_every_thing_is_told_by_name_and_place():
    listing, asked = _listing(LISTED)
    assert listing == LISTED
    system, user = (message["content"] for message in asked[0]["messages"])
    assert system == THINGS_SYSTEM and "[scene2.obstacle] 第2场受阻：廖三翻到画叉那页" in user and "孟川把册子塞回衣里" in user
    loose = deepcopy(LISTED)
    loose["things"][0]["words"] += [{"code": "scene1.choice", "said": "那一整本"}, {"code": "scene9.want", "said": "册子"}]
    loose["uses"] += [{**OPENS, "code": "scene9.want"}, {**OPENS, "who": ""}]
    assert _listing(loose)[0] == LISTED, "only what stands in the plan"
    assert _listing()[0] == {"things": [], "uses": []}, "a plan nobody sorted is still a plan"


@pytest.mark.parametrize("change, fault", [
    ({"things": [NOTES, COPIES | {"name": NOTES["name"]}]}, "两样东西不能同名"),
    ({"things": [NOTES, COPIES | {"holds": ""}]}, "holds 要写里面是什么"),
    ({"things": [NOTES, COPIES | {"words": [{"code": "scene2.want", "said": "账本"}]}]}, "words 要照抄原话"),
    ({"uses": [OPENS | {"came_for": "账本"}]}, "“账本”不在 things 里"),
])
def test_a_list_that_does_not_hold_goes_back(change, fault):
    listing, asked = _listing(LISTED | change, LISTED)
    assert fault in asked[0]["fault"] and listing == LISTED


def test_he_who_came_for_one_does_not_open_the_other():
    (line,) = mixed_up(PLAN, LISTED)
    assert line.startswith("廖三是冲着“五册抄本”（替廖三抄的旧账）来的，第2场受阻却写他自己翻到、拿到了“孟川私记的册子”") and "按住问是不是拿作废的糊弄" in line

    def none(**change: str) -> bool:
        return mixed_up(PLAN, {**LISTED, "uses": [OPENS | change]}) == []

    assert none(how=GIVEN), "what its owner hands him he may read"
    assert none(came_for=NOTHING) and none(came_for="") and none(thing=COPIES["name"])


def test_the_writer_is_told_what_the_words_of_the_plan_stand_for():
    lines = thing_lines(PLAN, LISTED)
    assert lines == ["孟川私记的册子：他逐日量的潮时（计划里说的“作废那页”“画叉那页”就是它）", "五册抄本：替廖三抄的旧账（计划里说的“册子”就是它）"]
    contract = render_contract({"plan": {**PLAN, "things": lines}})
    assert "各是各的" in contract and f"F1 {lines[0]}" in contract
    assert thing_lines(PLAN, {"things": [NOTES], "uses": []}) == [], "one alone cannot be taken for another"
    other = {**PLAN, "scenes": [SCENES[0], {**SCENES[1], "obstacle": "廖三嫌字丑"}]}
    assert "画叉那页" not in thing_lines(other, LISTED)[0], "the plan no longer says so"


def _planned(answers: list[dict], corrections: list[dict], **config) -> tuple[dict, list[str]]:
    route = {"goal": PLAN["goal"], "conflict": "廖三来点册子", "turning_point": "香歪了", "ending_hook": "廖三说十三来取", "must_avoid": PLAN["must_avoid"]}
    asked = []

    async def completion(_settings, messages, *, validate=None, **_options):
        asked.append(f"{messages[0]['content'][:20]}\n{messages[1]['content']}")
        if messages[0]["content"] == THINGS_SYSTEM:
            validate(answer := answers.pop(0))
            return answer, []
        if messages[0]["content"] == PLAN_FACTS_SYSTEM:
            return {"conflicts": corrections, "figures": []}, []
        return {**PLAN, **route, "must_keep": []}, []

    handlers = build_planning_handlers(
        find_chapter_callback=lambda book, _id: (1, book["chapters"][1]), indexed_retrieval_callback=lambda *_args: [],
        structured_completion_callback=completion,
    )
    config = {"plan_review": False, "standoffs": False, **config}
    body = ChapterActionRequest(project=_project(**route), chapter_id="now", instruction="", config=config)
    return asyncio.run(handlers.chapter_plan(body)), asked


def test_the_plan_is_put_right_before_it_is_written():
    after = {"things": [NOTES | {"words": NOTES["words"][:1]}, COPIES], "uses": [COUNTS]}
    plan, asked = _planned([LISTED, after], [CONFLICT])
    assert plan["scenes"][1]["obstacle"] == CONFLICT["rewrite"] and plan["must_avoid"] == PLAN["must_avoid"]
    facts = next(text for text in asked if text.startswith(PLAN_FACTS_SYSTEM[:20]))
    assert "【两样东西混成了一样（程序对出来的，说到它的每一行都改正）】\n廖三是冲着“五册抄本”" in facts
    assert plan["things"][0].startswith("五册抄本：") and "画叉那页" not in plan["things"][1]
    assert not any("混在一起" in warning for warning in plan["warnings"])


def test_what_stays_mixed_up_may_not_happen_on_the_page():
    plan, _asked = _planned([deepcopy(LISTED), deepcopy(LISTED)], [])
    assert plan["must_avoid"] == ["廖三不翻看“孟川私记的册子”，他来要的是“五册抄本”", *PLAN["must_avoid"]]
    assert any("两样东西还是混在一起" in warning for warning in plan["warnings"])


def test_nobody_is_asked_twice_about_a_plan_in_order_or_at_all_when_the_author_says_no():
    clean = {**LISTED, "uses": [COUNTS]}
    plan, asked = _planned([clean], [])
    assert len(plan["things"]) == 2 and sum(text.startswith(THINGS_SYSTEM[:20]) for text in asked) == 1
    plan, asked = _planned([], [CONFLICT], tell_apart=False)
    assert "things" not in plan and not any(text.startswith(THINGS_SYSTEM[:20]) for text in asked)
