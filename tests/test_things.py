"""Two notebooks that look alike stay two: what is which is settled before the chapter is written."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.planning.plan_facts import PLAN_FACTS_SYSTEM, plan_rows
from app.planning.scenes import normalize_scenes
from app.planning.service import build_planning_handlers
from app.planning.things import BLANK, PUT_RIGHT_SYSTEM, THINGS_SYSTEM, WRITTEN, Listing, keep_apart, mixed_up, tell_apart, thing_lines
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
THREAD = "廖三的债怎么还：advance "
PLAN = {
    "goal": "量准潮时，在作废那页画叉；应付过廖三，十三来取", "conflict": "风吹歪了香；廖三翻到画叉那页不肯放", "scenes": SCENES,
    "must_avoid": ["不写钟四娘来问撤户", "不写廖三撕掉画叉那页"], "thread_actions": [f"{THREAD}廖三追问画叉那页以后松了手"],
}
NOTES = {"name": "孟川私记的潮簿", "whose": "孟川", "holds": "他逐日量的潮时", "called": ["册子", "画叉那页"]}
COPIES = {"name": "五册抄本", "whose": "廖三", "holds": "替廖三抄的旧账", "called": ["五册抄本", "五册", "册子", "画叉那页"]}
CROSSED = {
    "said": ["作废那页", "画叉那页", "作废的"], "made": "scene1.choice", "doing": "量潮时", "of": NOTES["name"],
    "found": "scene2.obstacle", "who": "廖三", "inside": COPIES["name"],
}
LISTED = {"things": [NOTES, COPIES], "pages": [CROSSED]}
RIGHT = {
    "conflict": "廖三翻到一行划掉重写的不肯放",
    "scene2.obstacle": "廖三翻到一行划掉重写的，按住问算不算抄错一册",
    "scene2.choice": "把看串了行、当场划掉重写的经过说给他听",
    "thread1": "廖三追问那一行以后松了手",
}
STAKE = "一行划掉重写的，抄错一册要另抄；是灯下看串了行，当场划掉的"


def _right(*left_out: str, gone: tuple[str, ...] = ("缘由念给他听",), **rewrites: str) -> dict:
    """Every line about him put right, but for those left out."""
    lines = {code: text for code, text in RIGHT.items() if code not in left_out} | {code.replace("_", "."): text for code, text in rewrites.items()}
    return {"instead": STAKE, "gone": list(gone), "lines": [{"code": code, "rewrite": text} for code, text in lines.items()]}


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
    """A model that gives these answers one after the other, and is asked once more when one does not hold."""
    asked, left = [], list(answers)

    async def completion(_settings, messages, *, validate=None, **options):
        for answer in (left.pop(0) for _time in range(min(2, len(left)))):
            asked.append({"system": messages[0]["content"], "user": messages[1]["content"], **options})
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


def _codes(plan: dict = PLAN, things: list[dict] | None = None, **change: object) -> list[str]:
    """The lines in which somebody finds what is not there."""
    return [code for mix in mixed_up(_project(), plan, Listing(things or LISTED["things"], [CROSSED | change])) for code in mix.codes(plan_rows(plan))]


def _kept(*answers: dict, plan: dict = PLAN, project: dict | None = None) -> tuple[dict, list[dict]]:
    completion, asked = _answering(*answers)
    return asyncio.run(keep_apart(project or _project(plan), 1, plan, completion)), asked


def test_every_thing_is_told_by_name_and_every_page_by_where_it_was_written():
    listing, asked = _listing(LISTED)
    assert listing == LISTED
    assert asked[0]["system"] == THINGS_SYSTEM and "[scene2.obstacle] 第2场受阻：廖三翻到画叉那页" in asked[0]["user"] and "孟川把册子塞回衣里" in asked[0]["user"]
    assert "think" not in asked[0], "thinking it over it makes everything agree with the plan"
    loose = deepcopy(LISTED)
    loose["things"][0] |= {"whose": "宋九", "called": ["册子", "那一整本", "画叉那页", "册子"]}
    loose["pages"][0] |= {"said": ["页", *CROSSED["said"], "折角的一页"], "made": "[scene1.choice]", "of": "私记的潮簿", "who": "三爷", "inside": "五册抄本（廖三的）"}
    assert _listing(loose)[0] == LISTED, "only what stands in the plan, and everybody by the name on his card"
    loose["pages"][0] |= {"made": "scene9.want", "who": "没有"}
    assert _listing(loose)[0]["pages"] == [CROSSED | {"made": "", "who": "", "inside": ""}]


def test_what_is_not_in_the_plan_or_has_nothing_written_on_it_is_no_matter():
    lamp, clock = {"name": "潮房的灯", "called": ["那盏灯"], "holds": "灯油"}, {"name": "计时的香", "called": ["香"], "marks": BLANK}
    old = {"said": ["昨日那一行"], "of": NOTES["name"], "who": "廖三", "inside": COPIES["name"]}
    answer = {"things": [NOTES | {"called": ["册子"]}, lamp, clock, COPIES | {"marks": WRITTEN}, NOTES | {"called": ["画叉那页"]}], "pages": [old, CROSSED]}
    listing, asked = _listing(answer)
    assert listing == LISTED and len(asked) == 1, "nobody is asked again for that"
    unnamed = {"things": [NOTES | {"called": []}, COPIES], "pages": [CROSSED]}
    assert _listing(unnamed)[0] == unnamed, "the notebook is not named in the plan, and that is just what is wrong with it"


def test_five_that_are_to_be_fetched_are_not_the_six_he_took_home():
    six = COPIES | {"name": "六册抄本", "holds": "两册新抄、四册试抄"}
    listing, _asked = _listing({"things": [NOTES, six], "pages": [CROSSED | {"inside": "六册抄本"}]})
    assert listing["things"][1] == COPIES | {"holds": ""} and listing["pages"][0]["inside"] == "五册抄本"
    listing, _asked = _listing({"things": [NOTES, COPIES | {"holds": "六册旧账"}], "pages": []})
    assert listing["things"][1] == COPIES | {"holds": ""}
    apart = NOTES | {"holds": "三十日的潮时"}
    assert _listing({"things": [apart, COPIES], "pages": []})[0]["things"][0] == apart, "the plan has no other number of days"


def test_a_page_somebody_finds_must_have_its_place():
    lost = LISTED | {"pages": [CROSSED | {"of": "账本"}]}
    listing, asked = _listing(lost, LISTED)
    assert "of 写的“账本”" in asked[0]["fault"] and listing == LISTED
    assert _listing(lost, lost)[0] == LISTED | {"pages": []}, "the things are known all the same"
    assert _listing()[0] is None


def test_a_page_written_in_one_is_not_found_in_the_other():
    assert _codes() == ["conflict", "scene2.obstacle"], "not where he writes on it, and not the line that forbids it"
    assert not _codes(inside=NOTES["name"]) and not _codes(who="", inside="")
    assert not _codes(things=[NOTES | {"whose": "廖三"}, COPIES]), "what is his own he may open"
    alone = NOTES | {"name": "作废页（画叉的）", "holds": "作废的读数", "called": ["画叉那页", "作废那页"]}
    assert _codes(things=[alone, COPIES], of=alone["name"], said=["作废的"]) == ["conflict", "scene2.obstacle"], "a page alone is still that page"


def test_a_plan_that_says_itself_which_it_is_mixes_nothing_up():
    def plan(obstacle: str) -> dict:
        return {**PLAN, "conflict": "风吹歪了香", "scenes": [SCENES[0], {**SCENES[1], "obstacle": obstacle}]}

    assert not _codes(plan("孟川私记的潮簿摊在案上，廖三翻到画叉那页"))
    known = [NOTES | {"called": ["私记", "册子", "画叉那页"]}, COPIES]
    assert not _codes(plan("廖三翻开私记，指着画叉那页"), known)
    assert _codes(plan("廖三翻开册子，指着画叉那页"), known), "both are called that"


def test_what_is_about_him_is_put_right_and_nothing_else():
    plan, asked = _kept(LISTED, _right())
    assert [call["system"] for call in asked] == [THINGS_SYSTEM, PUT_RIGHT_SYSTEM] and "think" in asked[1]
    assert plan["conflict"] == "风吹歪了香；" + RIGHT["conflict"], "what comes before him stays word for word"
    assert [plan["scenes"][1][key] for key in ("obstacle", "choice")] == [RIGHT["scene2.obstacle"], RIGHT["scene2.choice"]]
    assert plan["thread_actions"] == [THREAD + RIGHT["thread1"]] and RIGHT["scene2.obstacle"] in plan["scene_beats"][1]
    assert [item["code"] for item in plan["review"]["facts"]] == list(RIGHT) and "“五册抄本”" in plan["review"]["facts"][0]["fact"]
    assert plan["goal"] == PLAN["goal"] and plan["must_avoid"] == PLAN["must_avoid"] and not plan.get("warnings")
    told, offered = asked[1]["user"].split("【要改的几处】")
    assert "【甲】计划里叫“五册抄本”“五册”（替廖三抄的旧账），廖三这一趟是冲它来的" in told
    assert "【乙】孟川的“孟川私记的潮簿”（他逐日量的潮时）里的一页，计划里叫“作废那页”“画叉那页”“作废的”；是量潮时的时候写的" in told
    assert "孟川把册子塞回衣里" in told and "[scene1.choice] 第1场选择：在作废那页上画叉" in told, "all of it to think with"
    assert "[goal] 应付过廖三，十三来取" in offered and "[conflict] 廖三翻到画叉那页不肯放" in offered and "[scene2.choice] 把缘由念给他听" in offered
    assert "[scene1." not in offered and "风吹歪了香" not in offered and "不写廖三撕掉" not in offered


def test_the_words_before_his_name_are_offered_only_when_they_are_of_that_page():
    late = {**PLAN, "conflict": "今天砌不成挡风的墙，画叉那页就要被人看见，廖三按住不放。钟四娘明日再来"}
    plan, asked = _kept(LISTED, _right(conflict="抄错的一行就要被人看见，廖三按住不放"), plan=late)
    assert "[conflict] 画叉那页就要被人看见，廖三按住不放。\n" in asked[1]["user"]
    assert plan["conflict"] == "今天砌不成挡风的墙，抄错的一行就要被人看见，廖三按住不放。钟四娘明日再来"
    own = {**PLAN, "conflict": "在画叉那页写明缘由，廖三来了点清五册"}
    plan, asked = _kept(LISTED, _right("conflict"), plan=own)
    assert "fault" not in asked[1] and plan["conflict"] == own["conflict"], "that is the lead writing in his own book"


def test_he_is_meant_too_where_he_is_only_called_he():
    he = {**PLAN, "conflict": "廖三催着点数；点数的时候他翻到画叉那页，问这是什么意思，孟川说是抄串了行，廖三才作罢"}
    plan, asked = _kept(LISTED, _right("conflict"), _right(conflict="廖三催着点数；点数的时候他翻到一行划掉重写的，问算不算抄错一册，孟川说是看串了行，廖三才作罢"), plan=he)
    assert "[conflict] 廖三催着点数；点数的时候他翻到画叉那页" in asked[1]["user"] and "conflict 里还有“画叉页”" in asked[1]["fault"]
    assert "划掉重写的" in plan["conflict"] and not plan.get("warnings")
    lead = {**PLAN, "conflict": "廖三催着点数；孟川怕他看见画叉那页，先收进衣里，廖三没有留意"}
    plan, asked = _kept(LISTED, _right("conflict"), plan=lead)
    assert "fault" not in asked[1] and plan["conflict"] == lead["conflict"], "somebody else has been named since"


def test_what_he_does_not_know_and_what_has_nothing_to_do_with_it_stays():
    limits = ["廖三不知道孟川夜里还在量潮", "廖三不知潮差几刻，只听孟川念那几行缘由，也不知道谁画的叉"]
    plan = {**PLAN, "ending_hook": "廖三走到门口回头，问他香还剩几支", "knowledge_limits": limits}
    answer = _right(ending_hook="廖三走到门口回头，问他账还差几册", limit1="廖三不知道有一行是重抄的", limit2="只听孟川说了抄错另补的规矩，")
    kept, asked = _kept(LISTED, answer, plan=plan)
    offered = asked[1]["user"].split("【要改的几处】")[1]
    assert "[limit1]" not in offered and "[limit2] 只听孟川念那几行缘由，\n" in offered, "that he knows nothing of it was right, and is what the reader waits for"
    assert "fault" not in asked[1] and kept["ending_hook"] == plan["ending_hook"], "nobody had asked for another ending"
    assert kept["knowledge_limits"] == [limits[0], "廖三不知潮差几刻，只听孟川说了抄错另补的规矩，也不知道谁画的叉"]


def test_a_rewritten_piece_does_not_say_the_rest_of_the_line_again():
    twice = {**PLAN, "stake": "今天再测不成，十三那天就没有数可报；画叉那页要是被廖三当真，账就不抵了。"}
    answer = _right(stake="五册要是点不清，十三那天就没有数可报；抄错那一行要是被廖三当真，账就不抵了")
    plan, _asked = _kept(LISTED, answer, plan=twice)
    assert plan["stake"] == "今天再测不成，十三那天就没有数可报；抄错那一行要是被廖三当真，账就不抵了。"
    whole = {**PLAN, "conflict": "风吹歪了香，孟川重燃一支再测，廖三翻到画叉那页不肯放"}
    plan, _asked = _kept(LISTED, _right(conflict=f"风吹歪了香，孟川重燃一支再测，{RIGHT['conflict']}"), plan=whole)
    assert plan["conflict"] == f"风吹歪了香，孟川重燃一支再测，{RIGHT['conflict']}"


@pytest.mark.parametrize("answer, fault", [
    (_right("scene2.obstacle"), "scene2.obstacle 里还有“画叉页”"),
    (_right("scene2.choice"), "scene2.choice 里还有“缘由念给他听”"),
    (_right(scene2_obstacle="廖三翻开那四册旧账，按住不放"), "scene2.obstacle 里的“四册”计划里没有"),
    (_right(scene2_obstacle="廖三翻到一行划掉重写的，" + "按住不放，" * 12), "scene2.obstacle 写长了"),
    (_right(conflict="一行划掉重写的，不肯放"), "conflict 改过以后没有廖三了"),
])
def test_a_line_that_is_not_put_right_goes_back(answer, fault):
    plan, asked = _kept(LISTED, answer, _right())
    assert fault in asked[1]["fault"]
    assert plan["scenes"][1]["obstacle"] == RIGHT["scene2.obstacle"] and plan["scenes"][1]["choice"] == RIGHT["scene2.choice"]


def test_labels_and_words_of_his_own_do_no_harm():
    loose = _right(scene2_obstacle=f"第2场受阻：{RIGHT['scene2.obstacle']}。", gone=("缘由念给他听", "五册抄本", "廖三", "缘由", "计划里没有的话"))
    plan, asked = _kept(LISTED, loose)
    assert "fault" not in asked[1] and plan["scenes"][1]["obstacle"] == RIGHT["scene2.obstacle"]


def test_what_stays_mixed_up_may_not_happen_on_the_page():
    plan, _asked = _kept(LISTED, _right("scene2.obstacle"), _right("scene2.obstacle"))
    assert plan["conflict"].endswith(RIGHT["conflict"]), "one line put right is better than none"
    assert plan["must_avoid"] == ["廖三不会翻到“作废那页”，那写在“孟川私记的潮簿”里，廖三来看的是“五册抄本”", *PLAN["must_avoid"]]
    assert any("两样东西还是混在一起" in warning for warning in plan["warnings"])
    nothing, _asked = _kept(LISTED)
    assert nothing["scenes"] == PLAN["scenes"] and nothing["warnings"], "nobody could say how"


def test_a_route_the_author_has_locked_stays_as_it_is():
    project = _project(PLAN)
    project["chapters"][1]["route"] = {"goal": PLAN["goal"], "conflict": PLAN["conflict"], "locked": True}
    plan, asked = _kept(LISTED, _right(), project=project)
    assert "[conflict] 廖三" not in asked[1]["user"] and plan["conflict"] == PLAN["conflict"]
    assert any("两样东西还是混在一起" in warning for warning in plan["warnings"]), "and he is told"


@pytest.mark.parametrize("answers", [(LISTED, LISTED | {"pages": []}), (LISTED | {"pages": []}, LISTED)])
def test_two_are_asked_and_one_who_sees_it_is_enough(answers):
    project = _project(PLAN)
    project["settings"] |= {"base_url": "https://api.example.com/v1"}
    left = list(answers)
    right = [_right()]

    async def completion(_settings, messages, *, validate=None, **_options):
        validate(answer := (left if messages[0]["content"] == THINGS_SYSTEM else right).pop(0))
        return answer, []

    plan = asyncio.run(keep_apart(project, 1, PLAN, completion))
    assert not left and not right and plan["conflict"].endswith(RIGHT["conflict"]) and "作废那页" in plan["things"][0]


def test_the_writer_is_told_what_the_words_of_the_plan_stand_for():
    listing = Listing(LISTED["things"], LISTED["pages"])
    lines = thing_lines(PLAN, listing)
    assert lines == ["孟川私记的潮簿：他逐日量的潮时（计划里说的“作废那页”“画叉那页”“作废的”写在它里面）", "五册抄本：替廖三抄的旧账"], "册子 may be either"
    contract = render_contract({"plan": {**PLAN, "things": lines}})
    assert "各是各的" in contract and f"F1 {lines[0]}" in contract
    alone = Listing([NOTES | {"called": ["册子"]}, COPIES | {"called": ["五册"]}], LISTED["pages"])
    assert thing_lines(PLAN, alone)[0].endswith("（计划里说的“册子”就是它，“作废那页”“画叉那页”“作废的”写在它里面）")
    assert thing_lines(PLAN, Listing([NOTES], [])) == [], "one alone cannot be taken for another"
    page = {"name": "画叉页", "whose": "孟川", "holds": "作废的读数", "called": ["画叉那页"]}
    assert thing_lines(PLAN, Listing([*LISTED["things"], page], LISTED["pages"])) == lines, "it has its place in the notebook, and no second one beside it"
    other = {**PLAN, "conflict": "廖三嫌字丑", "must_avoid": [], "scenes": [SCENES[0], {**SCENES[1], "obstacle": "廖三嫌字丑"}]}
    assert "画叉那页" not in thing_lines(other, listing)[0], "the plan no longer says so"


def _planned(answers: list[dict], **config) -> tuple[dict, list[str]]:
    route = {"goal": PLAN["goal"], "conflict": PLAN["conflict"], "turning_point": "香歪了", "ending_hook": "廖三说十三来取", "must_avoid": PLAN["must_avoid"]}
    asked = []

    async def completion(_settings, messages, *, validate=None, **_options):
        asked.append(messages[0]["content"])
        if messages[0]["content"] in (THINGS_SYSTEM, PUT_RIGHT_SYSTEM):
            validate(answer := answers.pop(0))
            return answer, []
        if messages[0]["content"] == PLAN_FACTS_SYSTEM:
            return {"conflicts": [], "figures": []}, []
        return {**PLAN, **route, "must_keep": [], "thread_actions": []}, []

    handlers = build_planning_handlers(
        find_chapter_callback=lambda book, _id: (1, book["chapters"][1]), indexed_retrieval_callback=lambda *_args: [],
        structured_completion_callback=completion,
    )
    config = {"plan_review": False, "standoffs": False, **config}
    body = ChapterActionRequest(project=_project(**route), chapter_id="now", instruction="", config=config)
    return asyncio.run(handlers.chapter_plan(body)), asked


def test_the_plan_is_put_right_before_it_is_held_against_the_book():
    plan, asked = _planned([LISTED, _right("thread1")])
    assert plan["conflict"].endswith(RIGHT["conflict"]) and "作废那页" in plan["things"][0] and not any("混在一起" in warning for warning in plan["warnings"])
    assert asked[1:] == [THINGS_SYSTEM, PUT_RIGHT_SYSTEM, PLAN_FACTS_SYSTEM]
    assert [item["code"] for item in plan["review"]["facts"]] == ["conflict", "scene2.obstacle", "scene2.choice"], "all are told of"


def test_nobody_is_asked_twice_about_a_plan_in_order_or_at_all_when_the_author_says_no():
    plan, asked = _planned([LISTED | {"pages": []}])
    assert len(plan["things"]) == 2 and asked[1:] == [THINGS_SYSTEM, PLAN_FACTS_SYSTEM]
    plan, asked = _planned([], tell_apart=False)
    assert "things" not in plan and THINGS_SYSTEM not in asked


def test_a_plan_nobody_could_sort_is_written_with_a_word_to_the_author():
    plan, asked = _planned([])
    assert plan["things"] == [] and any("没有分清" in warning for warning in plan["warnings"])
    assert asked[-1] == PLAN_FACTS_SYSTEM, "its facts are looked at all the same"
