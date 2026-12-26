"""What an extraction wrote down is read once more next to the chapter before it is kept."""
from __future__ import annotations

import asyncio
import time
from copy import deepcopy

import pytest

from app.review.memory_settlement import _apply_director_memory
from app.story.cast import named_in
from app.story.memory_check import check_memory, check_summary, ledger_lines

CONTENT = (
    "裴大人让人把木箱放在门槛里，一册一册翻过去。\n\n"
    "老周把阶上四册码齐，抱回架上，回身说：“箱里一册，架上四册，一册不少。”\n\n"
    "孟川把六年那册递过去，箱盖合上了。\n\n"
    "“答不上来好。”老周在帘子后头说，“答不上来，就别替人答。”\n\n"
    "裴大人走到照壁边，说改日再来问。孟川没有应声。"
)
CAST = [
    {"name": "孟川", "role": "潮房书手"}, {"name": "裴让之", "role": "司潮监巡使"},
    {"name": "崔守拙", "role": "望潮台守台人"},
]


def project() -> dict:
    return {
        "chapters": [{"id": "c1", "title": "收簿", "content": CONTENT}],
        "characters": deepcopy(CAST), "memory": {}, "planning": {"volumes": []}, "settings": {},
    }


def extraction() -> dict:
    return {
        "summary": "裴让之来收旧簿，孟川交出六年那册。", "story_so_far": "",
        "facts": [
            {"text": "裴让之收走了元年到六年的全部旧簿", "tags": ["裴让之"], "importance": 4, "confidence": "confirmed",
             "visibility": "objective", "evidence": "一册一册翻过去"},
            {"text": "裴让之答应三日内归还", "tags": ["裴让之"], "importance": 3, "confidence": "confirmed",
             "visibility": "objective", "evidence": "说改日再来问"},
        ],
        "character_updates": [{
            "name": "崔守拙", "state": "劝孟川别替人答", "location": "潮房",
            "knowledge_gains": [{"text": "裴让之收走了一册", "learned_how": "亲历", "certainty": "confirmed", "evidence": "箱里一册，架上四册"}],
            "evidence": "答不上来，就别替人答",
        }],
        "timeline": [{"time": "五月初八", "event": "裴让之收走六年旧簿", "participants": ["孟川", "裴让之"],
                      "effects": ["孟川交出一册", "架上五册全被收走"], "evidence": "孟川把六年那册递过去"}],
        "item_updates": [{"item": "六年旧簿", "state": "transferred", "holder": "裴让之", "place": "木箱里", "access": "", "note": "被收走",
                          "evidence": "孟川把六年那册递过去"}],
        "scene_settlement": {"goal_achieved": "yes", "irreversible_changes": ["六年旧簿归了裴让之", "架上空了"], "closing_state": "裴让之离开"},
        "plot_threads": [], "relationship_updates": [], "injury_updates": [], "matters": [], "minor_people": [],
        "continuity_notes": [], "description_updates": [],
    }


def number_of(result: dict, words: str) -> int:
    return next(place for place, line in enumerate(ledger_lines(result), start=1) if words in f"{line.label}：{line.text}")


def run(answer, result: dict | None = None, **options) -> tuple[dict, list[dict]]:
    result = result if result is not None else extraction()
    calls: list[dict] = []

    async def fake(settings, messages, **kwargs):
        calls.append({"text": messages[-1]["content"], "messages": messages, **kwargs})
        if isinstance(answer, Exception):
            raise answer
        return answer(result) if callable(answer) else answer, []

    asyncio.run(check_memory(project(), CONTENT, "SHARED", result, completion=fake, **options))
    return result, calls


def test_wrong_lines_are_corrected_or_taken_out_only_for_a_sentence_of_the_chapter():
    def answer(result):
        return {"wrong": [
            {"n": number_of(result, "全部旧簿"), "why": "四册归架", "quote": "箱里一册，架上四册，一册不少", "now": "裴让之只收走六年那册旧簿，另外四册归架"},
            {"n": number_of(result, "三日内归还"), "why": "没有答应", "quote": "说改日再来问", "now": ""},
            {"n": number_of(result, "架上五册全被收走"), "why": "四册归架", "quote": "老周把阶上四册码齐，抱回架上", "now": ""},
            {"n": number_of(result, "架上空了"), "why": "四册归架", "quote": "老周把阶上四册码齐，抱回架上", "now": "架上还有四册"},
            # 没有这句话，不动。
            {"n": number_of(result, "章末"), "why": "他没有走", "quote": "裴让之在潮房里住了下来", "now": "裴让之住下"},
        ], "missing": []}

    result, calls = run(answer)
    assert [item["text"] for item in result["facts"]] == ["裴让之只收走六年那册旧簿，另外四册归架"]
    assert result["facts"][0]["evidence"] == "箱里一册，架上四册，一册不少"
    assert result["timeline"][0]["effects"] == ["孟川交出一册"]
    assert result["scene_settlement"]["irreversible_changes"] == ["六年旧簿归了裴让之", "架上还有四册"]
    assert result["scene_settlement"]["closing_state"] == "裴让之离开"
    assert check_summary(result) == "改正 2 条、删去 2 条"
    # The chapter stands in the same first message as for every stage, and the check may reason.
    assert calls[0]["messages"][1]["content"] == "SHARED" and calls[0]["think"]


def test_what_an_absent_person_is_said_to_have_done_is_pointed_out():
    result, calls = run({"wrong": [], "missing": []})
    assert "崔守拙（正文没有写到这个名字，先看清说话做事的是谁）·现状：劝孟川别替人答" in calls[0]["text"]
    # 裴大人 is 裴让之: nothing to point out.
    assert "裴让之（正文" not in calls[0]["text"]
    assert result["character_updates"][0]["state"] == "劝孟川别替人答" and check_summary(result) == ""


def test_a_person_without_any_line_left_leaves_no_trace():
    def answer(result):
        quote = "老周在帘子后头说，“答不上来，就别替人答。”"
        return {"wrong": [{"n": place, "why": "是老周", "quote": quote, "now": ""}
                          for place, line in enumerate(ledger_lines(result), start=1) if line.label.startswith("崔守拙")], "missing": []}

    book = project()
    result, _ = run(answer)
    _apply_director_memory(book, book["chapters"][0], result)
    keeper = next(item for item in book["characters"] if item["name"] == "崔守拙")
    assert not keeper.get("state") and not keeper.get("location") and not keeper.get("knowledge_ledger")
    assert len(book["chapters"][0]["settlement"]["memory_check"]["dropped"]) == 3


def test_something_nobody_wrote_down_is_added_as_a_fact():
    missing = [
        {"text": "老周说定波年间的旧簿架上还有四册", "tags": ["老周", ""], "visibility": "objective", "quote": "箱里一册，架上四册"},
        {"text": "裴让之是来毁簿的", "tags": [], "visibility": "private", "quote": "他要把簿子都烧掉"},
    ]
    result, _ = run({"wrong": [], "missing": missing})
    added = result["facts"][-1]
    assert added["text"].startswith("老周说") and added["tags"] == ["老周"] and added["evidence"] == "箱里一册，架上四册"
    assert len(result["facts"]) == 3 and check_summary(result) == "补记 1 条"


@pytest.mark.parametrize("answer", [ValueError("模型返回的 JSON 未闭合"), {"wrong": [{"n": 99, "why": "", "quote": "箱盖合上了", "now": "x"}]}])
def test_a_check_that_fails_or_points_nowhere_changes_nothing(answer):
    before = extraction()
    result, calls = run(answer)
    result.pop("memory_check", None)
    assert result == before and len(calls) == 1


def test_no_call_without_time_or_without_anything_to_check():
    assert run({"wrong": []}, deadline=time.monotonic() + 20)[1] == []
    assert run({"wrong": []}, result={"summary": "", "facts": []})[1] == []


@pytest.mark.parametrize(("name", "role", "text", "named"), [
    ("裴让之", "司潮监巡使", "裴大人点了点头。", True),
    ("裴让之", "司潮监巡使", "裴巡使点了点头。", True),
    ("韩敬斋", "塘务通判", "是敬斋兄的字。", True),
    ("欧阳文", "郎中", "欧阳先生来过。", True),
    ("周平", "车夫", "老周来过。", True),
    ("崔守拙", "望潮台守台人", "老周在帘子后头说。", False),
])
def test_a_page_names_people_in_more_than_one_way(name, role, text, named):
    assert named_in({"name": name, "role": role}, text) is named
