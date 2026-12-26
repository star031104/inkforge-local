"""A person who keeps coming back is given a card from the text, once."""
import asyncio
from copy import deepcopy

from app.director.arc_upkeep import run_arc_upkeep
from app.director.recurring_people import add_recurring_person, due_for_a_card, passages_with
from app.story.minor_people import minor_named, render_minor_people, render_roster
from app.story.temporal_context import chapter_context

TEXTS = [
    "顾管事坐在柜台后头，算盘拨得飞快。\n“一文也不能少。”\n沈鸢没接话。",
    "船靠了岸，没有人来接。",
    "顾管事把账本一合，左手少了一截小指。\n“一文也不能少。老规矩。”\n沈鸢低声说：“顾爷，再宽限几日。”顾管事没抬头。",
    "顾管事在门口拦住沈鸢。\n“姑娘，账要当面清。”\n轿夫站在一旁。\n轿夫抬头看天。",
]


def _project(count=4):
    people = [
        {"name": "顾管事", "who": "当铺的管事", "look": "左手少一截小指" if number == 3 else "", "did": f"第{number}次来算账",
         "chapter_number": number, "source_chapter_id": f"c{number}", "evidence": "顾管事"}
        for number in (1, 3, 4)
    ] + [{"name": "轿夫", "who": "抬轿的", "chapter_number": 4, "source_chapter_id": "c4", "evidence": "轿夫"}]
    return {
        "settings": {}, "characters": [{"id": "s", "name": "沈鸢", "role": "渡口账房", "importance": "main", "active": True}],
        "chapters": [{"id": f"c{number}", "content": text, "summary": ""} for number, text in enumerate(TEXTS[:count], start=1)],
        "memory": {"minor_people": people}, "planning": {},
    }


CARD = {
    "same_person": True, "role": "当铺管事", "personality": "认账不认人", "voice": "话短，常说“一文也不能少”",
    "dialogue_examples": ["一文也不能少。", "我最疼你了。"], "aliases": ["管事", "顾爷", "顾老板", "沈鸢"],
    "relationships": "盯着沈鸢还账", "knowledge": "知道沈鸢欠账", "state": "在门口拦人", "appearance": "左手少一截小指",
}


def _answer(result, seen=None):
    async def completion(_settings, messages, **_kwargs):
        if seen is not None:
            seen.append(messages[-1]["content"])
        return deepcopy(result), []
    return completion


def test_the_third_chapter_makes_somebody_a_regular():
    project = _project()
    assert due_for_a_card(project, 2) == "" and due_for_a_card(project, 3) == "顾管事"
    project["memory"]["minor_people"] = [item for item in project["memory"]["minor_people"] if item["chapter_number"] != 4]
    assert due_for_a_card(project, 3) == ""  # not in this chapter
    text = passages_with(_project(), 3, "顾管事")
    assert "【第1章】" in text and "【第2章】" not in text and "账要当面清" in text and "抬头看天" not in text


def test_the_card_holds_only_what_the_text_says():
    project, seen = _project(), []
    level, message = asyncio.run(add_recurring_person(project, 3, _answer(CARD, seen)))
    card = project["characters"][-1]
    assert level == "success" and "顾管事" in message and "一文也不能少" in seen[0] and "沈鸢（渡口账房）" in seen[0]
    assert card["dialogue_examples"] == ["一文也不能少。"] and card["aliases"] == ["顾爷"]
    assert card["importance"] == "minor" and card["source"] == "auto" and card["description"] == "当铺的管事"
    # The card speaks for the person now, the ledger line does not say it again.
    assert "顾管事" not in render_minor_people(project, 4, "顾管事") and "顾管事" not in render_roster(project, 4)
    assert minor_named(project, 4, "顾管事和轿夫") == ["轿夫"]
    # Read from before the card was made: who they are, not what they had learned by then.
    earlier = next(item for item in chapter_context(project, 1)["characters"] if item["name"] == "顾管事")
    assert earlier["role"] == "当铺管事" and not earlier["knowledge"] and not earlier["relationships"] and not earlier["state"]
    # Thrown away by the author, it stays away.
    project["characters"].pop()
    assert due_for_a_card(project, 3) == ""


def test_a_word_for_several_people_gets_no_card():
    project = _project()
    level, message = asyncio.run(add_recurring_person(project, 3, _answer({"same_person": False})))
    assert level == "info" and "不是同一个人" in message and len(project["characters"]) == 1
    assert due_for_a_card(project, 3) == ""


def test_a_failed_call_is_noted_and_tried_again():
    project = _project()

    async def failing(*_args, **_kwargs):
        raise RuntimeError("offline")

    updated, notes = asyncio.run(run_arc_upkeep(project, 3, failing))
    assert [level for level, message in notes if "人物卡" in message] == ["warning"]
    assert len(updated["characters"]) == 1 and due_for_a_card(updated, 3) == "顾管事"
