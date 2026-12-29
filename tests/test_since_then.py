"""What is broken is one thing and not its kind, and what the chapters wrote of a thing later counts more than its record."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.planning.plan_facts import PLAN_FACTS_SYSTEM, check_plan_facts, plan_facts_events
from app.planning.rolling_replan import apply_replan_changes, replan_targets
from app.story.chapter_contract import HIS_WISH, build_contract, render_contract
from app.story.continuity_state import check_continuity_draft, item_states, out_of_date, render_continuity_state, render_items
from app.story.own_plan import MARK, SAID_BY_HIM, changed_by_hand, his_words, names_in_wish, wish_lines
from app.story.since_then import LONGEST_QUOTE, another_since, written_since

FELL = "老秦提着马灯过沟，脚下一滑，马灯摔在石头上，罩子碎了。"
ANOTHER = "掌柜从柜台后头另取一盏马灯点上，挂到檐下。"


def _event(item: str, number: int, state: str = "active", **more) -> dict:
    return {"item": item, "state": state, "holder": "", "place": "", "access": "", "note": "", "chapter_number": number, "evidence": "", **more}


def _book(*events: dict, pages: tuple[str, ...] = (FELL, "雨下了一夜。", "")) -> dict:
    return {
        "chapters": [{"id": str(number), "title": "", "content": page} for number, page in enumerate(pages, start=1)],
        "memory": {"item_events": list(events)}, "characters": [], "settings": {}, "production_spec": "",
    }


BROKEN = _event("马灯（客栈）", 1, "destroyed", place="沟边", note="老秦滑倒摔碎", evidence="马灯摔在石头上，罩子碎了")


@pytest.mark.parametrize(("text", "head", "found"), [
    (FELL + ANOTHER, "马灯", "掌柜从柜台后头另取一盏马灯点上，挂到檐下"),
    (FELL + "他换了一盏灯笼。", "灯盏", "他换了一盏灯笼"),
    (FELL + "新灯挂上了檐。", "马灯", "新灯挂上了檐"),
    (FELL + "他又看了一眼碎了的马灯。", "马灯", ""),  # the same one looked at again
    (FELL + "他又取了伞，把马灯踢到一边。", "马灯", ""),  # another clause
    (FELL + "另一个孩子跑过来。", "册子", ""),  # 子 says nothing of what it is
    ("他另取一盏马灯点上。" + FELL, "马灯", ""),  # before it broke
])
def test_another_of_the_kind_is_at_hand(text, head, found):
    project = _book(BROKEN, pages=(text, ""))
    state = {**BROKEN, "evidence": "马灯摔在石头上"}
    assert (another_since(project, state, 1, head) or (0, ""))[1] == found


def test_the_record_says_which_one_is_gone_and_what_was_written_since():
    alone, replaced = _book(BROKEN), _book(BROKEN, pages=(FELL, "他把马灯的事记在账上。" + ANOTHER, ""))
    assert render_items(alone, 2, "马灯") == "- 【马灯（客栈）】已毁坏（老秦滑倒摔碎）；放在：沟边（第1章）"
    assert out_of_date(alone, 2) == [] and out_of_date(replaced, 2) == [render_items(alone, 2, "马灯")]
    assert (line := render_items(replaced, 2, "马灯")) and line.endswith("（第1章）；没了的只是这一件，第2章又有另一件在用：“掌柜从柜台后头另取一盏马灯点上，挂到檐下”")
    assert "同一类的另一件照用" in render_continuity_state(replaced, 2) and "以那一次为准" in render_continuity_state(replaced, 2)

    rope = _event("缰绳", 1, "transferred", holder="掌柜", place="柜上")
    people = [{"name": "小满"}, {"name": "掌柜"}]
    moved = _book(rope, pages=("他把缰绳交给掌柜。", "第二天一早，小满抱着缰绳站在槽边，等他出来。小满哭了。", "没有人提起缰绳。", ""))
    assert render_items(moved, 2, "").endswith("在谁手里：掌柜；放在：柜上（第1章）；最近一次写到是第2章：“第二天一早，小满抱着缰绳站在槽边，等他出来”")
    assert "最近一次" not in render_items(moved, 1, ""), "nothing was written since"
    assert out_of_date({**moved, "characters": people}, 2) and not out_of_date(moved, 2), "somebody the book knows has it now"
    assert not out_of_date({**moved, "characters": people}, 3), "the last time it is only spoken of"
    thought = _book(rope, pages=("", "小满想起那根缰绳，没有作声。", ""))
    assert not out_of_date({**thought, "characters": people}, 2), "who thinks of it has it not"
    assert written_since(moved, item_states(moved["memory"], 9)["缰绳"], 3, "缰绳") == (3, "没有人提起缰绳")
    two = _book(_event("欠据（东街）", 1), _event("欠据（西街）", 1), pages=("", "他把欠据烧了。", ""))
    assert "最近一次" not in render_items(two, 2, ""), "nobody knows which of the two that was"
    long = _book(rope, pages=("", "他" + "走了很远的路" * 12 + "才把缰绳解下来，" + "一路" * 30, ""))
    assert len(written_since(long, rope, 2, "缰绳")[1]) <= LONGEST_QUOTE


PLAN = {
    "goal": "老秦走以前把白罩马灯挂上檐", "conflict": "车夫催他上路", "turning_point": "", "ending_hook": "车转过弯，檐下那盏白罩马灯还亮着",
    "scenes": [{"when": "清早", "place": "客栈门口", "want": "老秦想挂好灯", "obstacle": "车夫催他", "choice": "老秦托小满挂灯", "outcome": "灯挂上了檐"}],
    "must_keep": ["掌柜还欠着三吊钱"], "hard_facts": [], "must_avoid": [], "knowledge_limits": [],
}


def _checked(project: dict, wish: str = "", fact: str = "【马灯（客栈）】已毁坏（老秦滑倒摔碎）；放在：沟边（第1章）") -> tuple[dict, str]:
    seen = []

    async def completion(_settings, messages, **_more):
        seen.append(messages[1]["content"])
        return {"conflicts": [
            {"code": "goal", "quote": "把白罩马灯挂上檐", "fact": fact, "rewrite": "老秦走以前把空灯钩指给小满看"},
            {"code": "ending_hook", "quote": "檐下那盏白罩马灯还亮着", "fact": fact, "rewrite": "车转过弯，檐下只剩一只空灯钩"},
            {"code": "scene1.outcome", "quote": "灯挂上了檐", "fact": fact, "rewrite": "檐下的钩子空着"},
        ], "figures": []}, []

    return asyncio.run(check_plan_facts(project, 2, deepcopy(PLAN), completion, wish=wish)), seen[0]


def test_the_last_picture_is_not_taken_out_for_a_lamp_that_was_replaced():
    plan, asked = _checked(_book(BROKEN, pages=(FELL + ANOTHER, "雨下了一夜。", "")))
    assert plan["ending_hook"] == PLAN["ending_hook"] and plan["scenes"][0]["outcome"] == "灯挂上了檐"
    assert plan["review"]["facts"] == [] and plan["review"]["facts_old"] == ["目标", "章末结果", "第1场结果"]
    [(said, level)] = plan_facts_events(plan["review"], 3)
    assert level == "info" and "物品账上过了时的一行" in said and said.endswith("已保留原计划（目标、章末结果、第1场结果）")
    assert "没了的只是这一件，第1章又有另一件在用" in asked


def test_a_thing_there_is_only_one_of_is_put_right_as_before():
    plan, _asked = _checked(_book(BROKEN))
    assert plan["ending_hook"] == "车转过弯，檐下只剩一只空灯钩" and len(plan["review"]["facts"]) == 3 and not plan["review"]["facts_old"]


def test_what_the_author_asked_for_by_name_is_only_pointed_out():
    plan, _asked = _checked(_book(BROKEN), wish="老秦走以前，檐下那盏白罩马灯要亮着，停在这一眼上")
    assert plan["goal"] == PLAN["goal"] and plan["ending_hook"] == PLAN["ending_hook"] and plan["scenes"][0]["outcome"] == "灯挂上了檐"
    assert [item["label"] for item in plan["review"]["facts_wished"]] == ["目标", "章末结果", "第1场结果"] and plan["review"]["facts"] == []
    [(said, level)] = [event for event in plan_facts_events(plan["review"], 3) if "点名" in event[0]]
    assert level == "warning" and said.startswith("第 3 章写前核对：你点名要写的有 3 处和前文对不上，照你的意思没有改动，请留意（目标——依据“【马灯（客栈）】已毁坏")
    other, _asked = _checked(_book(BROKEN), wish="让掌柜把那三吊钱说清楚")
    assert len(other["review"]["facts"]) == 3 and other["review"]["facts_wished"] == []


def test_what_somebody_said_is_not_put_right_by_what_the_memory_made_of_it():
    """“报晚了，结我自己添” stood in the chapter; the memory had it shorter, and three lines of the plan were cut down to that."""
    project = _book(pages=("“来早了，我认。”她说，“来晚了，灯油我自己添。”", "雨下了一夜。", ""))
    project["memory"]["facts"] = [{"text": "小满对老秦说：来早了认，来晚了灯油自己添。", "chapter_number": 1, "status": "active"}]
    project["production_spec"] = "小满对老秦说：来早了认，来晚了灯油自己添。"

    async def completion(_settings, _messages, **_more):
        return {"conflicts": [
            {"code": "scene1.want", "quote": "来晚了，灯油我自己添", "fact": "来早了认，来晚了灯油自己添", "rewrite": "小满把“来晚了，灯油自己添”再说一遍"},
            {"code": "goal", "quote": "说了“来得太晚”", "fact": "来早了认，来晚了灯油自己添", "rewrite": "老秦听小满说了“来晚了灯油自己添”"},
        ], "figures": []}, []

    plan = {**deepcopy(PLAN), "goal": "老秦听小满说了“来得太晚”"}
    plan["scenes"][0]["want"] = "小满把“来晚了，灯油我自己添。”再说一遍"
    checked = asyncio.run(check_plan_facts(project, 2, plan, completion))
    assert checked["scenes"][0]["want"] == plan["scenes"][0]["want"] and checked["review"]["facts_spoken"] == ["第1场想要"]
    assert [item["label"] for item in checked["review"]["facts"]] == ["目标"], "nobody has said that in so many words"
    assert any("引的原话和前文一字不差" in said for said, _level in plan_facts_events(checked["review"], 3))


def test_what_he_asked_for_goes_to_everybody_who_works_on_the_chapter():
    wish = "两处请照这样安排：\n一、马灯由小满挂上去，老秦够不着\n\n二、那句话只说一次\n好"
    chapter = {"plan": {**PLAN, MARK: {"wish": wish}}}
    assert wish_lines(chapter) == ["一、马灯由小满挂上去，老秦够不着", "二、那句话只说一次"]
    assert [task["text"] for task in build_contract(chapter)["tasks"] if task["kind"] == HIS_WISH] == wish_lines(chapter)
    told = render_contract(chapter)
    assert told.startswith("作者动笔以前交代过这一章怎么写") and f"C2 {HIS_WISH}：一、马灯由小满挂上去" in told
    assert HIS_WISH not in render_contract({"plan": PLAN}) and "by_author" not in told
    assert wish_lines({"plan": {MARK: {"wish": "写得慢一点"}}}) == ["写得慢一点"] and wish_lines({}) == []


def test_whose_words_an_instruction_is():
    assert his_words(f"自动导演模式：服从上层路线和已发生事实，只规划本章。\n{SAID_BY_HIM}檐下要亮着灯") == "檐下要亮着灯"
    assert his_words("自动导演模式：服从上层路线和已发生事实，只规划本章。") == his_words("严格执行本章计划，从一个具体可感的场景起笔") == his_words("") == ""
    assert his_words(" 让小满来送他 ") == "让小满来送他"
    assert names_in_wish("让小满来送他", "小满在门口等", "掌柜在门口等") == {"小满"}
    assert not names_in_wish("欠了三十贯，不要写成四十贯", "他欠四十贯", "他欠三十六贯"), "a sum is no name"
    assert not names_in_wish("", "小满在门口等", "掌柜在门口等")


def test_a_chapter_he_has_changed_by_hand_is_not_planned_over():
    route = {"goal": "老秦去码头", "conflict": "没有船"}
    volume = {"id": "v", "chapters": [{"id": str(number), **route} for number in (1, 2, 3)]}
    chapters = [
        {"id": f"c{number}", "volume_id": "v", "route_id": str(number), "route": {"id": str(number), **route}, "content": "写好了" if number == 1 else "",
         "plan": {"goal": "老秦去码头", MARK: {"after": 1, "edited": number == 2}}}
        for number in (1, 2, 3)
    ]
    project = {"chapters": chapters, "planning": {"volumes": [volume]}, "settings": {}, "memory": {}, "characters": []}
    assert changed_by_hand(chapters[1]) and not changed_by_hand(chapters[2]) and not changed_by_hand({"plan": None})
    assert replan_targets(project, 0, 3) == [2]
    changes = [{"chapter": number, "fields": {"goal": {"before": "老秦去码头", "after": "老秦回客栈"}}} for number in (2, 3)]
    after, applied = apply_replan_changes(project, changes, 0)
    assert [item["chapter"] for item in applied] == [3]
    assert after["chapters"][1]["route"]["goal"] == "老秦去码头" and "plan_stale" not in after["chapters"][1] and after["chapters"][2]["plan_stale"]


def test_a_draft_may_use_the_other_one():
    broken = {**BROKEN, "item": "马灯"}
    used = "他提起马灯，举起来照了照路。他举起马灯，往沟里看。"
    [found] = check_continuity_draft(_book(broken), 2, used)
    assert "已毁坏" in found["message"]
    assert check_continuity_draft(_book(broken, pages=(FELL + ANOTHER, "", "")), 2, used) == []
    assert check_continuity_draft(_book(broken), 2, "他另找了一盏马灯。" + used) == []


def test_an_hour_between_quotation_marks_is_nobodys_words():
    project = _book(pages=("他念道：“八月十八未时三刻。”", "雨下了一夜。", ""))
    project["production_spec"] = "渡船八月十八午时初刻开。"

    async def completion(_settings, _messages, **_more):
        return {"conflicts": [{"code": "goal", "quote": "八月十八未时三刻", "fact": "渡船八月十八午时初刻开", "rewrite": "老秦报出“八月十八午时初刻”"}], "figures": []}, []

    checked = asyncio.run(check_plan_facts(project, 2, {**deepcopy(PLAN), "goal": "老秦报出“八月十八未时三刻”"}, completion))
    assert checked["goal"] == "老秦报出“八月十八午时初刻”" and checked["review"]["facts_spoken"] == []


def test_the_rules_name_no_thing_of_any_book():
    assert "坏了、丢了、用完了的只是那一件" in PLAN_FACTS_SYSTEM
    assert not any(word in PLAN_FACTS_SYSTEM for word in "灯绳鼓潮塘")
