"""She asks why he had to look twice before he has said that he ever did."""
from __future__ import annotations

from app.story.asked_too_soon import asked_too_soon
from app.story.fact_slips import SLIPS, check_fact_slips

PLAN = {"confided": [{
    "scene": 1, "who": "陆安", "to": "秦婶", "what": "他不是铺子里原来的学徒", "asks": "原来那个学徒哪里去了", "answer": "病死在路上",
    "then": "三年前他想再验一遍方子，药晚送了半个时辰，她哥哥没有救回来", "then_asks": "一张方子有什么好验的，为什么非再验一遍不可", "then_answer": "怕抓错了药",
}]}
FIRST = "“我不是铺子里原来的学徒。”陆安说。\n\n“原来那个学徒哪里去了？”\n\n“病死在路上。”\n\n"
ASKS = "“一张方子有什么好验的？”秦婶问，“为什么非再验一遍不可？”\n\n"
TELLS = "“三年前送药，我想再验一遍方子。药晚送了半个时辰，你哥哥没有救回来。”他说。\n\n"


def test_a_question_that_comes_before_what_it_is_about():
    found = asked_too_soon(PLAN, FIRST + ASKS + TELLS)
    assert [(item["to"], item["question"], item["telling"]) for item in found] == [("秦婶", "一张方子有什么好验的？", "三年前送药，我想再验一遍方子。")]
    assert asked_too_soon(PLAN, FIRST + TELLS + ASKS) == []


def test_nothing_is_said_of_what_cannot_be_found():
    assert asked_too_soon(PLAN, FIRST + ASKS) == [], "he tells it without a word on the page"
    assert asked_too_soon(PLAN, FIRST + TELLS) == [] and asked_too_soon({"confided": None}, FIRST) == [] and asked_too_soon(None, FIRST) == []


def test_it_stands_among_the_slips_a_program_can_prove():
    project = {"chapters": [{"plan": PLAN}], "characters": []}
    slip = next(item for item in check_fact_slips(project, 0, FIRST + ASKS + TELLS) if item["category"] == "问早了")
    assert slip["source"] == SLIPS and slip["severity"] == "medium" and len(slip["evidence"]) == 2 and "挪到秦婶问以前" in slip["suggestion"]
    assert not check_fact_slips(project, 0, FIRST + TELLS + ASKS)
