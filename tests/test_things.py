"""Two notebooks that look alike stay two: what is which is settled before the chapter is written."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.planning.plan_facts import PLAN_FACTS_SYSTEM, plan_rows
from app.planning.scenes import normalize_scenes
from app.planning.service import build_planning_handlers
from app.planning.things import THINGS_SYSTEM, Listing, keep_apart, mixed_up, tell_apart, thing_lines
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_contract import render_contract
from app.writing.requests import ChapterActionRequest


def _scene(place: str, **change: str) -> dict:
    return {
        "when": "午后", "place": place, "want": "量出这一回的潮时", "obstacle": "风把香吹歪", "choice": "在作废那页上画叉，写明缘由",
        "outcome": "这一回不记进册子", "by": "", "starts": "孟川", "cost": "白烧一支香", "size": "普通", "tells": "", **change,
    }


SCENES = normalize_scenes([
    _scene("后檐"),
    _scene("值房", want="让廖三点清五册抄本", obstacle="廖三翻到画叉那页，按住问是不是拿作废的糊弄", choice="把缘由念给他听", outcome="廖三合上册子，说十三来取", cost="少睡一个时辰"),
])
PLAN = {
    "goal": "量准潮时，在作废那页画叉；应付过廖三", "conflict": "风吹歪了香；廖三翻到画叉那页不肯放", "scenes": SCENES,
    "must_avoid": ["不写钟四娘来问撤户", "不写廖三撕掉画叉那页"],
}
NOTES = {"name": "孟川私记的潮簿", "whose": "孟川", "holds": "他逐日量的潮时", "called": ["册子", "画叉那页"]}
COPIES = {"name": "五册抄本", "whose": "廖三", "holds": "替廖三抄的旧账", "called": ["五册抄本", "五册", "册子", "画叉那页"]}
CROSSED = {
    "said": ["作废那页", "画叉那页", "作废的"], "made": "scene1.choice", "doing": "量潮时", "of": NOTES["name"],
    "found": "scene2.obstacle", "who": "廖三", "inside": COPIES["name"],
}
LISTED = {"things": [NOTES, COPIES], "pages": [CROSSED]}
FIXED = {
    "conflict": "风吹歪了香；廖三翻到第三册一处涂改不肯放",
    "scene2.obstacle": "廖三翻到第三册一处涂改，按住问是不是拿抄错的糊弄",
}
FACT = "孟川私记的潮簿”（他逐日量的潮时）里的，“五册抄本”里没有"


def _conflicts(*codes: str) -> list[dict]:
    lines = {"conflict": PLAN["conflict"], "scene2.obstacle": SCENES[1]["obstacle"]}
    return [{"code": code, "quote": lines[code], "fact": FACT, "rewrite": FIXED[code]} for code in codes]


def _project(plan: dict | None = None, **route) -> dict:
    return ensure_project_defaults({
        "title": "两本册子", "premise": "书手孟川替廖三抄旧账抵债，自己私记潮时。", "settings": {"target_words": 3000},
        "characters": [{"name": "孟川", "aliases": ["宋九"], "importance": "main"}, {"name": "廖三", "aliases": ["三爷"]}],
        "chapters": [
            {"id": "before", "title": "昨夜", "content": "孟川把册子塞回衣里。"},
            {"id": "now", "title": "点册", "content": "", "plan": plan or {}, "route": route},
        ],
    })


def _answering(*answers: dict):
    """A model that gives these lists one after the other, and is asked once more when one does not hold."""
    asked, left = [], list(answers)

    async def completion(_settings, messages, *, validate=None, **options):
        for answer in (left.pop(0) for _time in range(min(2, len(left)))):
            asked.append({"messages": messages, **options})
            try:
                validate(answer)
                return answer, []
            except ValueError as exc:
                asked[-1]["fault"] = str(exc)
        raise ValueError("没有答好")

    return completion, asked


def _listing(*answers: dict) -> tuple[dict | None, list[dict]]:
    completion, asked = _answering(*answers)
    listing = asyncio.run(tell_apart(_project(PLAN), 1, PLAN, completion))
    return listing and {"things": listing.things, "pages": listing.pages}, asked


def _read(things: list[dict] | None = None, pages: list[dict] | None = None, plan: dict = PLAN) -> Listing:
    """The plan as somebody has sorted it."""
    return Listing(things or LISTED["things"], LISTED["pages"] if pages is None else pages, {code: text for code, _label, text in plan_rows(plan)})


def _mixed(plan: dict = PLAN, things: list[dict] | None = None, **change: object) -> list[str]:
    return mixed_up(_project(), plan, _read(things, [CROSSED | change], plan))


def test_every_thing_is_told_by_name_and_every_page_by_where_it_was_written():
    listing, asked = _listing(LISTED)
    assert listing == LISTED
    system, user = (message["content"] for message in asked[0]["messages"])
    assert system == THINGS_SYSTEM and "[scene2.obstacle] 第2场受阻：廖三翻到画叉那页" in user and "孟川把册子塞回衣里" in user
    assert "think" not in asked[0], "thinking it over it makes everything agree with the plan"
    loose = deepcopy(LISTED)
    loose["things"][0] |= {"whose": "宋九", "called": ["册子", "那一整本", "画叉那页", "册子"]}
    loose["pages"][0] |= {"said": ["页", *CROSSED["said"], "折角的一页"], "made": "[scene1.choice]", "who": "三爷"}
    assert _listing(loose)[0] == LISTED, "only what stands in the plan, and everybody by the name on his card"
    loose["pages"][0] |= {"made": "scene9.want", "who": "没有"}
    assert _listing(loose)[0]["pages"] == [CROSSED | {"made": "", "who": "", "inside": ""}]


def test_a_thing_written_down_twice_is_one_and_one_the_plan_does_not_know_is_none():
    lamp = {"name": "潮房的灯", "whose": "", "holds": "没有字", "called": ["那盏灯"]}
    twice = {"things": [NOTES | {"called": ["册子"]}, lamp, COPIES, NOTES | {"called": ["画叉那页"]}], "pages": [CROSSED]}
    listing, asked = _listing(twice)
    assert listing == LISTED and len(asked) == 1
    unnamed = {"things": [NOTES | {"called": []}, COPIES], "pages": [CROSSED]}
    assert _listing(unnamed)[0] == unnamed, "the notebook is not named in the plan, and that is just what is wrong with it"


@pytest.mark.parametrize("change, fault", [
    ({"things": [NOTES, COPIES, NOTES | {"name": "厅簿", "holds": ""}]}, "holds 要写里面是什么"),
    ({"pages": [CROSSED, CROSSED | {"said": ["折角的一页"]}]}, "“折角的一页”计划里没有"),
    ({"pages": [CROSSED, CROSSED | {"of": "账本"}]}, "of 写的“账本”不在 things 里"),
    ({"pages": [CROSSED, CROSSED | {"inside": "账本"}]}, "inside 写的“账本”不在 things 里"),
])
def test_what_does_not_hold_goes_back_and_the_rest_is_kept(change, fault):
    listing, asked = _listing(LISTED | change, LISTED)
    assert fault in asked[0]["fault"] and listing == LISTED
    assert _listing(LISTED | change, LISTED | change)[0] == LISTED, "one bad line is no reason to know nothing"
    assert _listing()[0] is None and _listing({"things": [], "pages": [CROSSED]}, {"things": [], "pages": [CROSSED]})[0] is None


def test_a_page_written_in_one_is_not_found_in_the_other():
    (line,) = _mixed()
    assert line.startswith("廖三是来看“五册抄本”（替廖三抄的旧账）的，计划却让他翻到了“作废那页”。那是量潮时的时候写在“孟川私记的潮簿”（他逐日量的潮时）里的")
    assert line.endswith("一行不漏：conflict、scene2.obstacle"), "not where he writes on it, and not the line that forbids it"
    assert not _mixed(inside=NOTES["name"]) and not _mixed(who="", inside="")
    assert not _mixed(things=[NOTES | {"whose": "廖三"}, COPIES]), "what is his own he may open"


def test_a_page_that_was_taken_for_a_thing_of_its_own_is_still_that_page():
    alone = NOTES | {"name": "作废页（画叉的）", "holds": "作废的读数", "called": ["画叉那页", "作废那页"]}
    (line,) = _mixed(things=[alone, COPIES], of=alone["name"], said=["作废的"])
    assert line.endswith("一行不漏：conflict、scene2.obstacle"), "its own names tell nobody which book it is in"


def test_a_word_that_stands_for_many_things_counts_only_until_the_plan_is_put_right():
    plan = {**PLAN, "scenes": [SCENES[0], {**SCENES[1], "outcome": "廖三听完缘由，合上册子"}]}
    listing = _read(pages=[CROSSED | {"said": ["画叉那页", "缘由"]}], plan=plan)
    assert mixed_up(_project(), plan, listing)[0].endswith("一行不漏：conflict、scene2.obstacle、scene2.choice、scene2.outcome")
    put_right = {**plan, "conflict": "廖三嫌字丑", "scenes": [SCENES[0], {**plan["scenes"][1], "obstacle": "廖三翻到一处涂改", "outcome": "廖三听完涂改的缘由，合上册子"}]}
    assert not mixed_up(_project(), put_right, listing), "now it is the correction he hears the reason of"


def test_a_plan_that_says_itself_which_it_is_mixes_nothing_up():
    said = "孟川私记的潮簿摊在案上，廖三翻到画叉那页"
    plan = {**PLAN, "conflict": "风吹歪了香", "scenes": [SCENES[0], {**SCENES[1], "obstacle": said}]}
    assert not _mixed(plan)
    known = [NOTES | {"called": ["私记", "册子", "画叉那页"]}, COPIES]
    assert not _mixed({**plan, "scenes": [SCENES[0], {**SCENES[1], "obstacle": "廖三翻开私记，指着画叉那页"}]}, known)
    assert _mixed({**plan, "scenes": [SCENES[0], {**SCENES[1], "obstacle": "廖三翻开册子，指着画叉那页"}]}, known), "both are called that"


def test_the_writer_is_told_what_the_words_of_the_plan_stand_for():
    lines = thing_lines(PLAN, _read())
    assert lines == ["孟川私记的潮簿：他逐日量的潮时（计划里说的“作废那页”“画叉那页”“作废的”写在它里面）", "五册抄本：替廖三抄的旧账"], "册子 may be either"
    contract = render_contract({"plan": {**PLAN, "things": lines}})
    assert "各是各的" in contract and f"F1 {lines[0]}" in contract
    alone = _read([NOTES | {"called": ["册子"]}, COPIES | {"called": ["五册"]}])
    assert thing_lines(PLAN, alone)[0].endswith("（计划里说的“册子”就是它，“作废那页”“画叉那页”“作废的”写在它里面）")
    assert thing_lines(PLAN, _read([NOTES], [])) == [], "one alone cannot be taken for another"
    other = {**PLAN, "conflict": "廖三嫌字丑", "must_avoid": [], "scenes": [SCENES[0], {**SCENES[1], "obstacle": "廖三嫌字丑"}]}
    assert "画叉那页" not in thing_lines(other, _read())[0], "the plan no longer says so"


def _planned(answers: list[dict], corrections: list[list[dict]], **config) -> tuple[dict, list[str]]:
    route = {"goal": PLAN["goal"], "conflict": PLAN["conflict"], "turning_point": "香歪了", "ending_hook": "廖三说十三来取", "must_avoid": PLAN["must_avoid"]}
    asked = []

    async def completion(_settings, messages, *, validate=None, **_options):
        asked.append(f"{messages[0]['content'][:20]}\n{messages[1]['content']}")
        if messages[0]["content"] == THINGS_SYSTEM:
            validate(answer := answers.pop(0))
            return answer, []
        if messages[0]["content"] == PLAN_FACTS_SYSTEM:
            return {"conflicts": corrections.pop(0) if corrections else [], "figures": []}, []
        return {**PLAN, **route, "must_keep": []}, []

    handlers = build_planning_handlers(
        find_chapter_callback=lambda book, _id: (1, book["chapters"][1]), indexed_retrieval_callback=lambda *_args: [],
        structured_completion_callback=completion,
    )
    config = {"plan_review": False, "standoffs": False, **config}
    body = ChapterActionRequest(project=_project(**route), chapter_id="now", instruction="", config=config)
    return asyncio.run(handlers.chapter_plan(body)), asked


def _asked(asked: list[str], system: str) -> list[str]:
    return [text for text in asked if text.startswith(system[:20])]


def test_the_plan_is_put_right_before_it_is_written():
    plan, asked = _planned([LISTED], [_conflicts("conflict", "scene2.obstacle")])
    assert plan["conflict"] == FIXED["conflict"] and plan["scenes"][1]["obstacle"] == FIXED["scene2.obstacle"]
    (facts,) = _asked(asked, PLAN_FACTS_SYSTEM)
    assert "【两样东西混成了一样（程序对出来的，说到它的每一行都改正）】\n廖三是来看“五册抄本”" in facts
    assert "“作废那页”" in plan["things"][0] and plan["must_avoid"] == PLAN["must_avoid"]
    assert len(_asked(asked, THINGS_SYSTEM)) == 1 and not any("混在一起" in warning for warning in plan["warnings"])


@pytest.mark.parametrize("answers", [(LISTED, LISTED | {"pages": []}), (LISTED | {"pages": []}, LISTED)])
def test_two_are_asked_and_one_who_sees_it_is_enough(answers):
    left, told = list(answers), []

    async def completion(_settings, _messages, *, validate=None, **_options):
        validate(answer := left.pop(0))
        return answer, []

    async def correct(plan, mixed):
        told.append(mixed)
        return {**plan, "conflict": FIXED["conflict"], "scenes": [SCENES[0], {**SCENES[1], "obstacle": FIXED["scene2.obstacle"]}]}

    project = _project(PLAN)
    project["settings"] |= {"base_url": "https://api.example.com/v1"}
    plan = asyncio.run(keep_apart(project, 1, PLAN, completion, correct))
    assert not left and len(told) == 1 and "廖三是来看“五册抄本”" in told[0][0] and "作废那页" in plan["things"][0]


def test_a_line_that_was_overlooked_goes_back_once_more():
    plan, asked = _planned([LISTED], [_conflicts("scene2.obstacle"), _conflicts("conflict")])
    first, second = _asked(asked, PLAN_FACTS_SYSTEM)
    assert "一行不漏：conflict、scene2.obstacle" in first and "一行不漏：conflict\n" in second + "\n"
    assert plan["conflict"] == FIXED["conflict"] and plan["scenes"][1]["obstacle"] == FIXED["scene2.obstacle"]
    assert [item["code"] for item in plan["review"]["facts"]] == ["scene2.obstacle", "conflict"], "both are told of"
    assert not any("混在一起" in warning for warning in plan["warnings"])


def test_what_stays_mixed_up_may_not_happen_on_the_page():
    plan, asked = _planned([LISTED], [])
    assert plan["must_avoid"] == ["廖三不会翻到“作废那页”，那写在“孟川私记的潮簿”里，他来看的是“五册抄本”", *PLAN["must_avoid"]]
    assert any("两样东西还是混在一起" in warning for warning in plan["warnings"])
    assert len(_asked(asked, PLAN_FACTS_SYSTEM)) == 1, "nothing came of it, and nothing would the second time"


def test_nobody_is_asked_twice_about_a_plan_in_order_or_at_all_when_the_author_says_no():
    plan, asked = _planned([LISTED | {"pages": []}], [])
    assert len(plan["things"]) == 2 and len(_asked(asked, THINGS_SYSTEM)) == 1
    plan, asked = _planned([], _conflicts("conflict"), tell_apart=False)
    assert "things" not in plan and not _asked(asked, THINGS_SYSTEM)


def test_a_plan_nobody_could_sort_is_written_with_a_word_to_the_author():
    plan, asked = _planned([], [])
    assert plan["things"] == [] and any("没有分清" in warning for warning in plan["warnings"])
    assert len(_asked(asked, PLAN_FACTS_SYSTEM)) == 1, "its facts are looked at all the same"
