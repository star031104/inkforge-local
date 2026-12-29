"""What a chapter has played is not planned again, and nothing in a chapter is said for the second time."""
from __future__ import annotations

import asyncio
from copy import deepcopy

from app.planning import prompts
from app.planning.played_out import PLAYED_OUT_SYSTEM
from app.planning.plan_review import improve_plan, review_plan
from app.planning.reader_tasks import reader_note, recall_line, recall_told_by, still_told, unplaced
from app.planning.rolling_replan import apply_replan_changes, rolling_replan
from app.planning.same_matter import played_in_routes
from app.planning.scenes import normalize_scenes
from app.planning.whole_route import EVENT, line_name, shown
from app.review.chapter_edits import EDIT_SYSTEM
from app.review.local_quality import TOLD_AGAIN, local_quality_check
from app.review.page_reading import _KINDS
from app.review.said_again import recitals, said_again, thought_twice, told_first
from app.review.tightening import CUT_SYSTEM, tighten
from app.story.matters import render_reckoning, unsaid
from tests.test_grounds_and_first_words import _dated, _matter
from tests.test_plan_facts_and_second_look import _plan, _project
from tests.test_same_matter import COUNTED, COUNTING, EVENTS, WAITING, _volume

NEXT = "宋九把六册抄本一册一册摊开，掌柜当面点：四册练手的旧账不抵钱，两册新抄，还缺三册。"
STEP = "掌柜记下还缺三册，六册抄本锁进柜里，往后每月只看新抄的。"
ROUTE = {
    "id": "r6", "number": 6, "title": "押船", "goal": "宋九押着船从上游回来，把货交清。", "conflict": "巡丁拦着船要看货单。",
    "turning_point": "巡丁认出货单上的章。", "ending_hook": "宋九天黑以前赶回铺里。", "must_keep": [NEXT, "巡丁验过货单才放行。"], "must_avoid": [],
}


def _done(**settings) -> tuple[dict, dict]:
    """Chapter 5 is written and counted the books, which chapter 6 is there for; ``(project, volume)``."""
    project, volume = _project(5), _volume()
    project["settings"] |= {"context_budget": 60000, **settings}
    volume["chapters"] = [deepcopy(ROUTE)]
    project["planning"]["volumes"] = [volume]
    for number, chapter in enumerate(project["chapters"], start=1):
        chapter |= {"volume_id": "v", "title": chapter.get("title") or f"第{number}章"}
    project["chapters"][4] |= {
        "content": "掌柜把六册抄本摊在柜上，一册一册翻。“四册是练手的旧账，不抵钱。”他说，“两册新抄，还缺三册，补齐再来。”",
        "plan": {"scenes": normalize_scenes([COUNTING, WAITING])},
    }
    project["chapters"][5] |= {"route": deepcopy(ROUTE), "route_id": "r6", "plan": {}, "content": ""}
    return project, volume


# -- a day that has come and been told ----------------------------------------

def test_what_came_of_a_day_is_not_asked_for_when_a_chapter_has_told_it():
    """Owed every month, it stays open after its day; three chapters in a row went through one reckoning."""
    project = _dated(3, "定波七年七月二十")
    monthly = {"what": "每月抄账五册抵一贯", "who": "孟川", "to": "廖三", "count": 0, "evidence": "五册抵一贯"}
    first = _matter(**monthly, due="定波七年七月十三", date="定波七年七月初十", progress="只有两册，限十三补齐", chapter_number=2)
    told = _matter(**monthly, due="定波七年七月十三", date="定波七年七月十三", progress="还缺三册，这个月不抵", chapter_number=3)
    project["memory"]["matters"] = [first, told]
    assert unsaid(project, 3, {"孟川"}) == [], "chapter 3 was the day itself and says what came of it"
    line = next(line for line in render_reckoning(project, 3, "廖三").split("\n") if "五册" in line)
    assert "已经过期 7 天" in line and "这个月不抵" in line and "没有交代" not in line
    project["memory"]["matters"] = [first]
    assert "七月十三已经过了，那天的结果还没有交代" in unsaid(project, 3, {"孟川"})[0], "nobody has written about that day"
    evening = _matter(**monthly, due="定波七年七月十三", date="定波七年七月十三", progress="戌时来收", chapter_number=3)
    project["memory"]["matters"] = [evening]
    assert "还没有交代" in unsaid(project, 3, {"孟川"})[0], "it was named that very day and the chapter closed before the evening"
    moved = {**told, "due": "定波七年七月十八", "progress": "宽限五天"}
    project["memory"]["matters"] = [first, moved]
    assert "七月十八已经过了" in unsaid(project, 3, {"孟川"})[0], "another day was named, and that one is open"


# -- routes behind a chapter that has played them ------------------------------

def test_the_program_lays_the_finished_scenes_beside_the_next_routes():
    project, volume = _done()
    found = played_in_routes(project, volume, 4, [6])
    assert [(pair.chapter, pair.seen_in, pair.outcome) for pair in found] == [(6, 5, COUNTING["outcome"])]
    assert found[0].planned in f"{COUNTED}{NEXT}" and "练手的旧账" in found[0].said
    project["chapters"][4]["plan"]["scenes"] = normalize_scenes([WAITING])
    assert played_in_routes(project, volume, 4, [6]) == []
    assert played_in_routes(project, {}, 0, [2]) == []


def _answers(first: dict | None, *, seen: list | None = None):
    async def completion(_settings, messages, **_options):
        if seen is not None:
            seen.append(messages)
        return ({"pairs": [first]} if messages[0]["content"] == PLAYED_OUT_SYSTEM else {"conflicts": []}), []

    return completion


def test_what_was_played_goes_on_from_there_in_the_route_and_in_its_beat():
    project, _volume_now = _done()
    event = EVENTS[6].replace(f"{COUNTED}；掌柜不催，叫他补齐再来", STEP.rstrip("。"))
    seen: list = []
    updated, report = asyncio.run(rolling_replan(project, 4, {}, _answers({
        "n": 1, "page": "两册新抄，还缺三册，补齐再来。", "why": "点账和结果都一样", "same": True, "lines": [
            {"code": "6.event", "rewrite": event}, {"code": "[6.must_keep.1]", "rewrite": f"必须写到1：{STEP}"},
            {"code": "6.goal", "rewrite": "钟四娘押着船从上游回来，把货交清。"}, {"code": "6.title", "rewrite": "锁进柜里"},
        ],
    }, seen=seen)))
    asked = seen[0][1]["content"]
    assert "补齐再来。”" in asked and "[6.event] 事件：" in asked and "[6.must_keep.1] 必须写到1：" in asked and "第5章的一场里已经有了“" in asked
    route, beat = updated["chapters"][5]["route"], updated["planning"]["volumes"][0]["beats"][2]
    assert beat["number"] == 6 and beat["event"] == event and route["must_keep"] == [STEP, ROUTE["must_keep"][1]]
    assert updated["planning"]["volumes"][0]["chapters"][0]["must_keep"][0] == STEP, "the list of the volume goes along"
    assert route["goal"] == ROUTE["goal"], "钟四娘 has no part in this chapter"
    assert project["planning"]["volumes"][0]["beats"][2]["event"] == EVENTS[6], "the project handed in is left alone"
    assert shown(report["changes"]) == "第6章（事件、必须写到1）" and line_name(EVENT) == "事件"
    assert report["changes"][0]["reason"].startswith("第5章已经演过：") and "练手的旧账" in report["changes"][0]["reason"]
    assert len(seen) == 2 and STEP in seen[1][1]["content"], "whoever asks what no longer stands reads the new route"


def test_two_matters_with_the_same_things_in_them_stay_as_they_are():
    project, _volume_now = _done()
    updated, report = asyncio.run(rolling_replan(project, 4, {}, _answers({
        "n": 1, "page": "", "why": "这一回是把锁着的册子要回来", "same": False, "lines": [{"code": "6.event", "rewrite": STEP}],
    })))
    assert updated is project and report["changes"] == [] and report["kept"] == [{"chapter": 6, "why": "这一回是把锁着的册子要回来"}]
    seen: list = []
    project["chapters"][4]["plan"]["scenes"] = normalize_scenes([WAITING])
    asyncio.run(rolling_replan(project, 4, {}, _answers(None, seen=seen)))
    assert len(seen) == 1 and seen[0][0]["content"] != PLAYED_OUT_SYSTEM, "nothing stands out, nobody is asked"


def test_the_route_up_next_is_held_against_the_chapters_before_as_well():
    """The chapter after the next was not asked about when chapter 5 was written; now it is the next one."""
    project, volume = _done()
    project["chapters"].insert(5, {**deepcopy(project["chapters"][5]), "id": "between", "title": "过河", "content": "他们在渡口等了一夜。", "plan": {"scenes": normalize_scenes([WAITING])}, "route": {}})
    for beat in volume["beats"]:
        beat["number"] += beat["number"] > 5
    volume["beats"][2] |= {"date": "定波七年七月十三"}
    volume["chapters"][0]["number"] = project["chapters"][6]["route"]["number"] = 7
    seen: list = []
    asyncio.run(rolling_replan(project, 5, {}, _answers(None, seen=seen)))
    asked = seen[0][1]["content"]
    assert seen[0][0]["content"] == PLAYED_OUT_SYSTEM and "第7章要写“" in asked and "第5章的一场里已经有了“" in asked
    assert "补齐再来。”" in asked and "他们在渡口等了一夜。" in asked, "the page on which it was played is shown, wherever it is"
    assert "（定波七年七月十三）\n[7.event]" in asked, "what was put off to that day has its outcome on it"


def test_a_chapter_changed_in_two_steps_is_told_once():
    changes = [{"chapter": 6, "fields": {EVENT: {}, "goal": {}}}, {"chapter": 6, "fields": {"goal": {}, "ending_hook": {}}}, {"chapter": 8, "fields": {"must_keep.1": {}}}]
    assert shown(changes) == "第6章（事件、目标、章末）、第8章（必须写到1）"


def test_a_change_of_an_event_is_made_only_over_the_words_it_was_made_for():
    project, _volume_now = _done()
    change = {"chapter": 6, "fields": {EVENT: {"before": EVENTS[6], "after": STEP}}}
    once, applied = apply_replan_changes(project, [change], 4)
    assert applied and once["planning"]["volumes"][0]["beats"][2]["event"] == STEP
    assert apply_replan_changes(once, [change], 4)[1] == [], "somebody has written another event meanwhile"


# -- the planner says where he has put it --------------------------------------

ANCHOR = {"text": "他原本在海边潮位站干了十四年，不是书手。", "words": ["海边潮位站", "十四年"]}
RECALL = f"{ANCHOR['text']}（第2章以后没再提；带到一句）"
SAID = "他一格一格对，跟当年在水位站把一天读数排满才肯签字一个样"
RECALLING = [
    {"when": "辰时", "place": "正房", "want": "要回钥匙", "obstacle": "邬书手扣着不放", "choice": "认下欠的页子", "outcome": "钥匙扔到案上", "tells": "钥匙归邬书手管。"},
    {"when": "午时", "place": "值房", "want": "把残字录全", "obstacle": "残字只剩半截", "choice": "先录头一行", "outcome": "录下十一行", "tells": f"缺的是三页；{SAID}。"},
]


def _recalling() -> tuple[dict, dict]:
    project = _project(4)
    project["planning"].setdefault("master", {})["reader_anchors"] = [ANCHOR]
    plan = _plan(scenes=normalize_scenes(RECALLING), recall=RECALL)
    return project, plan


def test_the_planners_own_words_for_a_reminder_are_known_to_the_program():
    project, plan = _recalling()
    task = recall_line({**ANCHOR, "now": ""})
    assert unplaced(project, 4, plan) == [task], "水位站 is no word of the reminder"
    told = recall_told_by(project, 4, plan, SAID)
    assert told == {task: SAID} and unplaced(project, 4, {**plan, "told_by": told}) == []
    assert recall_told_by(project, 4, plan, "他想起海边的那些年") == {} == recall_told_by(project, 4, plan, ""), "these words stand in no scene"
    assert recall_told_by(project, 4, {**plan, "recall": ""}, SAID) == {}
    chapter = {**project["chapters"][4], "plan": {**plan, "told_by": told}}
    first = reader_note(project, 4, chapter, plan["scenes"], 1)
    second = reader_note(project, 4, chapter, plan["scenes"], 2, "钥匙归邬书手管，他先认下欠的页子。")
    assert ANCHOR["text"] not in first and ANCHOR["text"] in second, "the scene that has it tells it, and no other"
    assert '"recall_words"' in prompts.CHAPTER_PLAN_PROMPT


def test_words_a_correction_took_out_of_the_plan_say_nothing_any_more():
    project, plan = _recalling()
    told = recall_told_by(project, 4, plan, SAID)
    assert still_told({**plan, "told_by": told}) == told
    changed = normalize_scenes([RECALLING[0], {**RECALLING[1], "tells": "缺的是三页。"}])
    assert still_told({**plan, "scenes": changed, "told_by": told}) == {} == still_told(plan)


def test_the_review_keeps_what_the_planner_had_placed():
    project, plan = _recalling()
    plan["told_by"] = recall_told_by(project, 4, plan, SAID)
    plan |= {"owed": ["每夜到水尺边量潮时：五月初八以后正文没有再说起；写明白"], "key_choice": "先认下欠的页子，才拿得到钥匙"}

    async def completion(_settings, _messages, **_options):
        return {"answers": [{"problem": 1, "there": "残字只剩半截"}], "changes": []}, []

    assert [item["kind"] for item in review_plan(project, 4, plan, 3000)] == ["读者不明白"]
    better = asyncio.run(improve_plan(project, 4, plan, 3000, completion))
    assert set(better["told_by"]) == {recall_line({**ANCHOR, "now": ""}), plan["owed"][0]}


# -- one thought, one place ----------------------------------------------------

THOUGHT = "他在海边测潮测了十四年，一天的数要一格一格排满才肯落笔。"
AGAIN = "他从前在站上，一天的读数要一格一格排满，才肯在签上落笔。"
BETWEEN = (
    "院里有人走过。水桶磕在石沿上。响了一声。邬书手推来钥匙。铜齿碰着砚台。他推开半扇窗。风从檐下钻进来。纸角掀起又落下。"
    "门外有人卖豆腐。没有人应。灶上的水开了。盖子顶得直跳。邬书手起身去端。回来袖口湿了一截。隔壁在劈柴。一下。又一下。"
)
REPORTED = "\n".join([
    f"低头把那一行落完：申时五刻，潮到。官历写酉时正刻。差七刻。\n{BETWEEN}",
    f"“申时五刻潮到。官历写酉时正刻。差七刻。”他朝台上喊，“误差两刻。”\n{BETWEEN}",
    f"“申时五刻，官历写酉时正刻，差七刻，误差两刻。”\n{BETWEEN}",
    "纸上落下一行：申时五刻，差七刻。误差两刻。",
])


def test_a_thought_that_comes_back_in_other_words_is_laid_side_by_side():
    draft = f"{THOUGHT}\n{BETWEEN}\n{AGAIN}这一页排不满。"
    assert [(first[1], second[1]) for first, second in thought_twice(draft)] == [(THOUGHT, AGAIN)]
    told, = said_again(draft)
    assert told.line == f"同一个意思说了两回：P1-S1“{THOUGHT}”；P3-S1“{AGAIN}”"
    assert told.places == [("P1-S1", THOUGHT), ("P3-S1", AGAIN)]
    assert not any(item["category"] == TOLD_AGAIN for item in local_quality_check(draft, target_words=200)["issues"]), "it is no mistake and costs nothing"


def test_what_is_thought_and_then_said_is_no_repetition():
    assert thought_twice(f"{THOUGHT}\n{BETWEEN}\n“{AGAIN}”他说。") == []
    assert thought_twice(f"{THOUGHT}\n{BETWEEN}\n“算了。{AGAIN}就这样。”他说。") == [], "the middle of a speech has no quotation mark of its own"
    assert thought_twice(f"{THOUGHT}{AGAIN}") == [], "two sentences side by side go on with one thing"


def test_the_narrator_does_not_say_it_before_he_opens_his_mouth():
    sees = "孩子把灯挂稳了。他看了一会儿，心里慢慢松下来。"
    first, says = "铺子换了掌柜也照样开张，豆腐照样卖。", "“铺子照样开张，豆腐照样卖。”他说。"
    draft = f"{sees}{first}\n{says}\n门外有人应了一声。"
    assert told_first(draft) == [(draft.index(first), draft.index("“"))]
    told, = said_again(draft)
    assert told.places == [("P1-S3", first), ("P2-S1", says)] and "留他说出口的那一句" in told.line
    assert told_first(f"{sees}\n{says}") == [], "what he sees is not what he says"
    assert told_first(f"“{first}”她说。\n{says}") == [], "one says it after the other"
    assert told_first(f"{first}\n{BETWEEN * 3}\n{says}") == [], "it was told long ago"
    assert told_first(f"{first}\n“照样卖。”他说。") == [], "two words are soon in common"


def test_three_figures_told_for_the_third_time_are_a_report():
    found, = recitals(REPORTED)
    assert set(found.figures) == {"申时五刻", "酉时正刻", "七刻", "两刻"} and len(found.places) == 4
    (line, _places), = said_again(REPORTED)
    assert line.startswith("同一组数（申时五刻、酉时正刻、七刻、两刻）报了 4 回：P1-S1“") and "P7-S1“纸上落下一行：申时五刻，差七刻。”" in line
    assert recitals(REPORTED.split("“申时五刻，官历")[0]) == [], "told twice it may be needed"
    owed = f"他还欠廖三四十贯，六月三十到期。\n{BETWEEN}\n"
    assert recitals(owed * 4) == [], "a day is named each time, and one figure comes back on purpose"
    named = f"廖三把册子合上，又看四娘，欠的是三十贯。\n{BETWEEN}\n"
    assert recitals(named * 4, {"廖三", "四娘"}) == [] != recitals(named * 4), "a name is no figure"


def test_the_editor_who_may_only_cut_gets_the_places():
    seen = []

    async def completion(_settings, messages, **_options):
        seen.append(messages)
        return {"cuts": []}, []

    asyncio.run(tighten("第一章", REPORTED, settings={}, completion=completion))
    asked = seen[0][1]["content"]
    assert asked.index("【正文（方括号里是编号") < asked.index("【程序数出来的】\n1. 同一组数（申时五刻、酉时正刻、七刻、两刻）报了 4 回")
    seen.clear()
    asyncio.run(tighten("第一章", BETWEEN, settings={}, completion=completion))
    assert len(seen) == 1 and "【程序数出来的】" not in seen[0][1]["content"] and "全章至多留两处" in CUT_SYSTEM


# -- what the prompts say ------------------------------------------------------

def test_the_new_rules_are_there_and_take_nothing_from_a_book():
    assert "从原文里的那个结果往下走一步" in PLAYED_OUT_SYSTEM and "缩成半句" in PLAYED_OUT_SYSTEM and "只许有一种说法" in PLAYED_OUT_SYSTEM
    assert "就删头一回" in CUT_SYSTEM and "不塞进人物嘴里" in EDIT_SYSTEM.replace("更不塞", "不塞") and "放不下的那么多" in _KINDS
    for word in ("潮", "塘", "书手", "盐户", "宋九", "鼓", "账", "绳结", "知府", "调查", "证据", "证物"):
        assert word not in PLAYED_OUT_SYSTEM
