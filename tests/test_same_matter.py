"""One matter is told in one chapter: not a little too early, and not once more."""
from __future__ import annotations

import asyncio
from copy import deepcopy

from app.planning.beats import later_events, reserved_notes
from app.planning.doubts import program_doubts, route_rows
from app.planning.plan_facts import check_plan_facts, held_back, not_brought_out, plan_facts_events
from app.planning.plan_review import PLAYED, improve_plan, review_plan
from app.planning.same_matter import kept_for_later, left_out, played_before, shown_early, spent_early, told_twice
from app.planning.scenes import PASSING, normalize_scenes
from app.planning.validation import character_name_bigrams
from tests.test_plan_facts_and_second_look import _plan, _project

COUNTED = "掌柜当面点那六册抄本：四册是练手的旧账，不抵钱，两册新抄，还缺三册"
LATER = f"宋九押着船从上游回来，在码头上碰见巡丁，说清楚货单才放行，天黑以前赶回铺里。{COUNTED}；掌柜不催，叫他补齐再来。"
EVENTS = {
    1: "宋九头一天到铺里帮工。", 5: "宋九求陈书手让大家先别下河，自己留下来等水。", 6: LATER,
    7: "陈书手拿出那封信，宋九认出是自己从前的字。", 8: "大水来的那天，铺里的人都上了坡。", 9: "宋九把信烧了。",
}
COUNTING = {
    "when": "上午", "place": "铺里", "want": "把抄本交出去抵这个月的钱", "obstacle": "掌柜只认新抄的册子，练手的旧账不抵钱",
    "choice": "宋九把六册抄本都摊开，认下四册是练手的旧账", "outcome": "掌柜收下两册新抄，点出还缺三册，叫他补齐", "size": "普通",
}
WAITING = {"when": "午后", "place": "河边", "want": "劝大家别下河", "obstacle": "陈书手不信", "choice": "宋九自己留下来等", "outcome": "水漫过石阶，谁也没有下去"}


def _volume() -> dict:
    return {"id": "v", "chapter_start": 1, "chapter_end": 9, "beats": [
        {"number": number, "date": "", "event": event, "covers": [], "duties": []} for number, event in EVENTS.items()
    ]}


# -- what the later chapters keep ---------------------------------------------

def test_the_next_chapters_are_shown_with_all_that_happens_in_them():
    shown = later_events(_volume(), 5)
    assert shown[0] == f"第6章（日期未定）：{LATER}", "what chapter 6 is there for stands behind its first sixty characters"
    assert len(LATER) > 60 and [line[:3] for line in shown] == ["第6章", "第7章", "第8章", "第9章"]
    far = later_events({"beats": [{"number": number, "date": "", "event": "很" * 100} for number in range(2, 8)]}, 1)
    assert [line.count("很") for line in far] == [100, 100, 100, 60, 60, 60]


def test_the_writer_is_told_the_part_he_might_spend():
    project = _project()
    stage = "宋九把六册抄本摊开，掌柜点过：四册练手的旧账不抵钱，两册新抄，还缺三册。他说清楚货单，在码头上碰见巡丁。"
    volume = _volume()
    assert reserved_notes(project, volume, 5, stage) == [COUNTED]


SHEET = "宋九从袖里抽出七月写的推算草稿，和陈书手的底册并排摊开"


def test_of_the_next_chapter_the_nearest_sentence_counts():
    """Of the flood itself, two hundred words, a fifth was on the stage: nothing was said of the one sheet that was."""
    volume, project = _volume(), _project()
    volume["beats"][3] = {**volume["beats"][3], "event": (
        f"{SHEET}。知县叫人把门板卸下来垫在坡上，三十户人家连夜搬上粮仓后头的高地，锣敲到后半夜才停。"
        "天亮时水退下去，桥墩歪了半边，掌柜坐在门槛上数剩下的瓦。"
    )}
    stage = "巡检问他凭什么。他从袖里抽出七月写的推算草稿，和底册并排放着。"
    assert reserved_notes(project, volume, 6, stage) == [SHEET]
    assert reserved_notes(project, volume, 5, stage) == [], "two chapters off the whole of it counts"
    volume["beats"].append({"number": 10, "date": "", "event": "他从袖里抽出七月写的推算草稿，和底册并排放着，叫巡检看。", "covers": [], "duties": []})
    assert reserved_notes(project, volume, 6, stage)[0] == SHEET, "the next chapter comes first, however near another is"


# -- a scene that belongs to a later chapter ----------------------------------

def test_a_scene_that_plays_a_later_event_is_named_with_both_sides():
    project = _project()
    found = spent_early(project, _volume(), 5, normalize_scenes([COUNTING, WAITING]))
    assert found == [f"第1场（结果是“{COUNTING['outcome']}”）和第6章要写的“{COUNTED}”是同一件事"]
    assert spent_early(project, _volume(), 6, normalize_scenes([COUNTING])) == [], "it is this chapter's own event"
    assert spent_early(project, _volume(), 1, normalize_scenes([COUNTING])) == [], "five chapters off it is only a likeness"
    assert spent_early(project, {}, 5, normalize_scenes([COUNTING])) == []


def test_a_paper_that_the_next_chapters_are_to_bring_out_is_named():
    project, volume = _project(), _volume()
    volume["beats"][3] = {**volume["beats"][3], "event": f"{SHEET}。"}
    shows = normalize_scenes([{**WAITING, "choice": "宋九亮出底册和袖中的推算草稿，说水要早到"}])

    def early(book: dict, number: int) -> list[str]:
        return shown_early(kept_for_later(book, volume, number), shows)

    assert shown_early(kept_for_later(project, volume, 5), normalize_scenes([COUNTING, *shows])) == [
        "第2场已经拿了出来的，第7章才拿：“宋九从袖里抽出七月写的推算草稿”。本章路线自己写明要拿出来的照写，别的留在他身上，等那一章"
    ]
    assert early(project, 7) == [], "it is this chapter's own"
    assert early(project, 3) == [], "four chapters off it is only a likeness"
    project["chapters"][4]["route"]["must_keep"] = ["宋九亮出推算草稿"]
    assert early(project, 5) == [], "the route asks for it"
    known = _project()
    known["chapters"][1]["content"] += "他把推算草稿折好，塞回袖里。"
    assert early(known, 5), "the reader knows of it, and nobody has been shown it"
    known["chapters"][2]["content"] += "他拿出推算草稿，巡丁看过，还给了他。"
    assert early(known, 5) == [], "it has been on the table before"


def test_what_stands_beside_it_is_laid_on_the_table_without_it():
    """Told of it, a model took the page away as well, for the sake of which the witness speaks."""
    volume = _volume()
    volume["beats"][3] = {**volume["beats"][3], "event": f"{SHEET}。"}
    kept = kept_for_later(_project(), volume, 5)
    for before, after in (
        ("宋九亮出底册和袖中的推算草稿，说水要早到", "宋九亮出底册，说水要早到"),
        ("宋九摊开那页水痕、推算草稿与底册", "宋九摊开那页水痕与底册"),
        ("宋九抽出推算草稿，陈书手看了", "宋九抽出推算草稿，陈书手看了"),
        ("宋九把底册和推算草稿摊在石上", "宋九把底册和推算草稿摊在石上"),
        ("宋九和陈书手说起七月", "宋九和陈书手说起七月"),
    ):
        assert left_out(before, kept) == after, before
    assert left_out("宋九亮出底册和袖中的推算草稿", []) == "宋九亮出底册和袖中的推算草稿"
    project = _project()
    project["characters"].append({"name": "推算先生"})
    assert "推算" not in {pair for thing in kept_for_later(project, volume, 5) for pair in thing.pairs}, "a name is no thing"


def test_the_plan_and_its_exchange_are_relieved_of_it_and_the_route_is_not():
    volume = _volume()
    volume["beats"][3] = {**volume["beats"][3], "event": f"{SHEET}。"}
    kept = kept_for_later(_project(), volume, 5)
    shows = "宋九亮出底册和袖中的推算草稿"
    plan = _plan(
        scenes=normalize_scenes([COUNTING, {**WAITING, "choice": shows}]), key_choice=f"{shows}，不再瞒", turning_point=shows,
        rounds=[{"scene": 2, "moves": [{"who": "宋九", "does": f"{shows}，压在石上", "with": "底册与推算草稿"}]}],
    )
    left = held_back(plan, kept)
    assert left["scenes"][1]["choice"] == "宋九亮出底册" and left["key_choice"] == "宋九亮出底册，不再瞒" and left["turning_point"] == shows
    assert "推算草稿" not in "".join(left["scene_beats"]) and left["rounds"][0]["moves"][0] == {"who": "宋九", "does": "宋九亮出底册，压在石上", "with": "底册"}
    assert ("第 5 章写前核对：有一样东西是后面的章才拿出来的，已从关键选择、第2场选择里拿掉", "info") in plan_facts_events(left["review"], 5)
    assert held_back(plan, []) == plan and "held_back" not in (held_back(_plan(), kept).get("review") or {})


def test_a_correction_does_not_take_it_out_of_his_sleeve_either():
    """Chapter 15 put the sheet into his sleeve: so the check had him take it out, two days before the flood."""
    volume = _volume()
    volume["beats"][3] = {**volume["beats"][3], "event": f"{SHEET}。"}
    kept, before = kept_for_later(_project(), volume, 5), _plan(scenes=normalize_scenes([{**WAITING, "by": "翻到底册里七月那页"}, COUNTING]))
    fixes = [
        {"code": "scene1.by", "label": "第1场凭什么知道", "before": "翻到底册里七月那页", "after": "从袖里摸出七月写的推算草稿", "fact": "推算草稿在他袖里"},
        {"code": "scene2.outcome", "label": "第2场结果", "before": COUNTING["outcome"], "after": "掌柜只收下一册新抄", "fact": "另一册还没有抄完"},
    ]
    checked = {**before, "review": {"facts": fixes}}
    checked["scenes"] = [{**before["scenes"][0], "by": fixes[0]["after"]}, {**before["scenes"][1], "outcome": fixes[1]["after"]}]
    left = not_brought_out(before, checked, kept)
    assert left["scenes"][0]["by"] == "翻到底册里七月那页" and "推算草稿" not in left["scene_beats"][0]
    assert left["scenes"][1]["outcome"] == "掌柜只收下一册新抄" and left["review"] == {"facts": fixes[1:], "held_back": ["第1场凭什么知道"]}
    assert not_brought_out(before, checked, []) is checked
    assert shown_early(kept, checked["scenes"]), "the same where the plan itself has him know it from there"


LAID_OUT = "宋九把五月初四量下的那页水痕摊在桌上"


def _corrected(project: dict, later: list[str], conflicts: list[dict]) -> dict:
    async def completion(_settings, _messages, **_options):
        return {"conflicts": conflicts}, []

    scenes = normalize_scenes([{**WAITING, "choice": LAID_OUT, "outcome": "陈书手看过那页水痕，一句话也没有说"}, COUNTING])
    return asyncio.run(check_plan_facts(project, 4, _plan(scenes=scenes, must_keep=[f"{LAID_OUT}，陈书手才开口"]), completion, later))


def test_what_its_own_route_asks_for_is_not_given_up_for_a_later_chapter():
    """The keeper speaks only because the page lies before him, and the chapter after next lays the whole record open."""
    later = ["第8章（日期未定）：宋九把全部实测的本子交给知县，逐日对过。"]
    fact = "宋九把全部实测的本子交给知县"
    conflicts = [
        {"code": "scene1.choice", "quote": "五月初四量下的那页水痕", "fact": fact, "rewrite": "宋九只说自己心里有数，纸没有拿出来"},
        {"code": "scene1.outcome", "quote": "看过那页水痕", "fact": fact, "rewrite": "陈书手等他说下去，一句话也没有说"},
        {"code": "keep1", "quote": "那页水痕摊在桌上", "fact": "陈书手没有见过这一页", "rewrite": "宋九说自己心里有数，陈书手才开口"},
        {"code": "scene2.outcome", "quote": "收下两册新抄", "fact": "掌柜只认旧账，不认新抄", "rewrite": "掌柜把两册新抄推了回来，点出还缺三册，叫他补齐"},
    ]
    facts = [{"id": f"f{n}", "text": text, "valid_from_chapter": 2, "active": True} for n, text in enumerate(("陈书手没有见过这一页", "掌柜只认旧账，不认新抄"))]
    asked_for = _project(facts=deepcopy(facts))
    asked_for["chapters"][4]["route"]["must_keep"] = [f"{LAID_OUT}，陈书手才开口"]
    plan = _corrected(asked_for, later, conflicts)
    assert plan["scenes"][0]["choice"] == LAID_OUT and plan["scenes"][0]["outcome"].startswith("陈书手看过那页水痕"), "changed for the same reason"
    assert plan["must_keep"] == [f"{LAID_OUT}，陈书手才开口"], "taken out of the other lines as well"
    assert plan["scenes"][1]["outcome"].startswith("掌柜把两册新抄推了回来"), "what has nothing to do with it is corrected"
    assert len(plan["review"]["facts_own"]) == 3 and any("让给后面的章" in line for line, _level in plan_facts_events(plan["review"], 5))
    plan = _corrected(_project(facts=facts), later, conflicts)
    assert plan["scenes"][0]["choice"].startswith("宋九只说自己心里有数") and plan["review"]["facts_own"] == [], "nobody asked for it there"


def test_the_plan_check_hears_of_it_and_may_not_prove_it_with_the_plan_itself():
    project, sent = _project(), []

    async def completion(_settings, messages, **_options):
        sent.append(messages)
        return {"conflicts": [
            {"code": "scene1.outcome", "quote": "点出还缺三册", "fact": COUNTED, "rewrite": "掌柜看一眼没有抄齐，叫他过三天再来，册子没有点"},
            {"code": "scene1.choice", "quote": "把六册抄本都摊开", "fact": "掌柜收下两册新抄，点出还缺三册", "rewrite": "宋九把抄本藏起来，认下四册是练手的旧账"},
        ]}, []

    scenes = normalize_scenes([COUNTING, WAITING])
    plan = _plan(scenes=scenes)
    early = spent_early(project, _volume(), 5, scenes)
    fixed = asyncio.run(check_plan_facts(project, 4, plan, completion, later_events(_volume(), 5), early))
    said = sent[0][1]["content"]
    assert f"【程序看出来的（这几场写的像是后面那一章的事）】\n{early[0]}" in said and "逐场照这一条查" in sent[0][0]["content"]
    assert fixed["scenes"][0]["outcome"] == "掌柜看一眼没有抄齐，叫他过三天再来，册子没有点"
    assert fixed["scenes"][0]["choice"] == COUNTING["choice"], "the second fact stands nowhere but in the plan"
    asyncio.run(check_plan_facts(project, 4, plan, completion, later_events(_volume(), 5)))
    assert "【程序看出来的" not in sent[1][1]["content"]


# -- a scene the reader has just read -----------------------------------------

def _written() -> dict:
    project = _project()
    project["chapters"][3]["plan"]["scenes"] = normalize_scenes([WAITING, COUNTING])
    return project


AGAIN = {
    **COUNTING, "when": "三天后", "want": "把抄本的事交代清楚，争这个月抵上钱", "obstacle": "掌柜只认新抄，练手的旧账不抵钱，今天还缺三册",
    "choice": "宋九认下四册是练手的旧账，两册新抄", "outcome": "掌柜记下六册抄本，这个月不抵", "size": "重头戏",
}


def test_a_scene_just_played_is_not_played_again():
    project = _written()
    scenes = normalize_scenes([AGAIN, {**WAITING, "want": "弄清那封信", "obstacle": "陈书手把信锁着", "choice": "宋九直接开口要", "outcome": "陈书手把信给了他"}])
    assert played_before(project, 4, scenes) == [(1, 4, COUNTING["outcome"])]
    assert played_before(project, 4, [{**scenes[0], "size": PASSING}]) == [], "half a sentence may come back to it"
    assert played_before(project, 0, scenes) == [] and played_before(_project(), 4, scenes) == []
    found = [item["message"] for item in review_plan(project, 4, _plan(scenes=scenes), 3000) if item["kind"] == PLAYED]
    assert found == [f"第 1 场和第 4 章的一场几乎是同一件事，那时的结果是“{COUNTING['outcome']}”，读者刚读过"]


def test_it_becomes_a_passage_and_leaves_its_room_to_another_scene():
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages)
        return {"changes": [{"problem": 1, "code": "1.size", "rewrite": "过场"}, {"problem": 1, "code": "2.size", "rewrite": "重头戏"}]}, []

    other = {**WAITING, "want": "弄清那封信", "obstacle": "陈书手把信锁着", "choice": "宋九直接开口要", "outcome": "陈书手把信给了他"}
    better = asyncio.run(improve_plan(_written(), 4, _plan(scenes=normalize_scenes([AGAIN, other])), 3000, completion))
    assert "说“重演”的" in asked[0][0]["content"] and "重演：第 1 场和第 4 章" in asked[0][1]["content"]
    assert [scene["size"] for scene in better["scenes"]] == ["过场", "重头戏"]


# -- two routes of a volume ---------------------------------------------------

def _route(number: int, goal: str, conflict: str = "") -> dict:
    return {"number": number, "title": f"第{number}章的名字", "goal": goal, "conflict": conflict}


def test_two_routes_that_settle_one_matter_are_laid_side_by_side():
    routes = [
        _route(1, "宋九头一天到铺里帮工"), _route(2, "宋九求陈书手让大家别下河", "掌柜来点抄本，新抄只有两册，四册练手的旧账不抵钱，限三天补齐"),
        _route(3, COUNTED), _route(4, "陈书手拿出那封信"), _route(9, COUNTED),
    ]
    names = character_name_bigrams(_project())
    doubts = [text for text in program_doubts(route_rows(routes), {}, [], names, _project()) if "办了两遍" in text]
    assert len(doubts) == 1 and doubts[0].startswith("第 2 章“掌柜来点抄本，新抄只有两册，四册练手的旧账不抵钱，限三天补齐”，第 3 章又写“掌柜当面点那六册抄本")
    assert "从那个结果往下走一步" in doubts[0] and "只是把前面得来的东西、讲定的话拿来用，不用改" in doubts[0]


def test_daily_work_and_far_chapters_are_no_doubts():
    names = character_name_bigrams(_project())
    daily = [(number, f"宋九天不亮就上望楼听鼓抄册子，然后回铺里{word}") for number, word in enumerate(("扫地", "搬货", "算账", "修门", "喂马", "看信"), start=1)]
    assert told_twice(daily, names) == [], "what every chapter speaks of is no single matter"
    assert told_twice([(1, COUNTED), (6, COUNTED)], names) == []
    assert len(told_twice([(number, f"{COUNTED}，第{number}回") for number in (1, 2, 3)], names)) == 3
