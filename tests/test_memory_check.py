"""What an extraction wrote down is read once more next to the chapter before it is kept."""
from __future__ import annotations

import asyncio
import time
from copy import deepcopy

import pytest

from app.review.memory_settlement import _apply_director_memory
from app.story.cast import named_in
from app.story.memory_check import _compared, check_memory, check_summary, ledger_lines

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


def run(answer, result: dict | None = None, shared: str = "SHARED", **options) -> tuple[dict, list[dict]]:
    result = result if result is not None else extraction()
    calls: list[dict] = []

    async def fake(settings, messages, **kwargs):
        calls.append({"text": messages[-1]["content"], "messages": messages, **kwargs})
        if isinstance(answer, Exception):
            raise answer
        return answer(result) if callable(answer) else answer, []

    asyncio.run(check_memory(project(), CONTENT, shared, result, completion=fake, **options))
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


def test_a_summary_put_right_in_one_place_keeps_the_rest():
    """Asked for the corrected summary, the checker wrote down one scene; how the lead woke was gone from the book."""
    woke = "孟川在值房醒来，右手两指裹着布，不能弯。"
    found = "他从衣襟夹层里摸到半块木牌，决定先照着别人活下去。"
    summary = f"{woke}{found}裴让之来收旧簿，把架上五册全收走了。孟川跟到照壁边，答应改日再说。"
    now = "裴让之来收旧簿，只收走六年那一册，另外四册归架"

    def corrected(why: str, now: str = now, summary: str = summary) -> str:
        def answer(result):
            return {"wrong": [{"n": 1, "why": why, "quote": "箱里一册，架上四册，一册不少", "now": now}], "missing": []}

        return run(answer, result={**extraction(), "summary": summary})[0]["summary"]

    kept = f"{woke}{found}{now}。孟川跟到照壁边，答应改日再说。"
    assert corrected("只收走一册，另外四册归架") == kept
    # What the reason speaks of was left out on purpose.
    assert corrected("只收走一册；孟川没有跟到照壁边，也没有答应改日再说") == f"{woke}{found}{now}。"
    # A correction as long as the summary is the summary.
    whole = f"{woke}他没有摸到木牌。{now}。孟川没有应声，站在照壁边看他走远。"
    assert corrected("木牌是后来才摸到的", whole) == whole
    # One or two sentences are written anew as a whole.
    assert corrected("只收走一册", "裴让之只收走一册", "裴让之来收旧簿，孟川把架上的五册都交了出去。") == "裴让之只收走一册"


def test_whoever_the_chapter_does_not_name_is_looked_for_first():
    result, calls = run({"wrong": [], "missing": []})
    assert "崔守拙（正文没有写到这个名字）·现状：劝孟川别替人答" in calls[0]["text"]
    assert "正文没有写到这些人的名字：崔守拙。" in calls[0]["text"]
    # Without an answer nothing is taken from him.
    assert result["character_updates"][0]["state"] == "劝孟川别替人答" and check_summary(result) == ""
    # 裴大人 is 裴让之: with nobody unnamed the question is not asked.
    named = extraction()
    named["character_updates"][0]["name"] = "裴让之"
    assert "先认人" not in run({"wrong": [], "missing": []}, named)[1][0]["text"]


@pytest.mark.parametrize("called", ["", "老周"])
def test_what_was_booked_under_somebody_who_is_not_there_goes(called):
    before = extraction()
    before["timeline"][0]["participants"].append("崔守拙")
    before["relationship_updates"] = [{"left": "孟川", "right": "崔守拙", "state": "受他提点", "evidence": "就别替人答"}]
    before["matters"] = [{"id": "", "who": "崔守拙", "what": "明日点记铜漏", "evidence": "就别替人答"}]
    before["minor_people"] = [{"name": "老周", "did": "把四册抱回架上", "evidence": "老周把阶上四册码齐"}]

    def answer(result):
        quote = "老周在帘子后头说，“答不上来，就别替人答。”"
        return {
            "who": [{"name": "崔守拙", "called": called, "quote": quote if called else ""}],
            "wrong": [{"n": number_of(result, "劝孟川别替人答"), "why": "是老周", "quote": quote, "now": "老周劝孟川别替人答"}], "missing": [],
        }

    result, _ = run(answer, before)
    assert result["character_updates"] == [] == result["relationship_updates"] == result["matters"]
    assert result["timeline"][0]["participants"] == ["孟川", "裴让之"] and len(result["minor_people"]) == 1
    assert check_summary(result) == "删去 3 条"
    book = project()
    _apply_director_memory(book, book["chapters"][0], result)
    keeper = next(item for item in book["characters"] if item["name"] == "崔守拙")
    assert not keeper.get("state") and not keeper.get("location") and not keeper.get("knowledge_ledger")


def test_somebody_the_chapter_calls_by_another_word_keeps_what_is_his():
    found = {"name": "崔守拙", "called": "帘子后头", "quote": "老周在帘子后头说"}
    result, _ = run({"who": [found], "wrong": [], "missing": []})
    assert result["character_updates"][0]["state"] == "劝孟川别替人答" and check_summary(result) == ""


def test_a_thing_nobody_holds_any_more_has_no_holder():
    def answer(result):
        quote = "老周把阶上四册码齐，抱回架上"
        return {"wrong": [
            {"n": number_of(result, "在谁手里"), "why": "已归架", "quote": quote, "now": "已归架，不在人手里"},
            {"n": number_of(result, "放在哪"), "why": "已归架", "quote": quote, "now": "东西·六年旧簿·放在哪：潮房架上"},
        ], "missing": []}

    result, _ = run(answer)
    assert result["item_updates"][0]["holder"] == "" and result["item_updates"][0]["place"] == "潮房架上"


def test_something_nobody_wrote_down_is_added_as_a_fact():
    missing = [
        {"text": "老周说箱里一册、架上四册", "tags": ["老周", ""], "visibility": "objective", "quote": "箱里一册，架上四册"},
        # No such sentence; and one put together from two places.
        {"text": "裴让之是来毁簿的", "tags": [], "visibility": "private", "quote": "他要把簿子都烧掉"},
    ]
    result, _ = run({"wrong": [], "missing": missing})
    added = result["facts"][-1]
    assert added["text"].startswith("老周说") and added["tags"] == ["老周"] and added["evidence"] == "箱里一册，架上四册"
    assert len(result["facts"]) == 3 and check_summary(result) == "补记 1 条"
    joined = {"text": "裴让之带走六年那册时老周正在帘子后头劝人", "tags": ["裴让之", "老周"], "visibility": "objective", "quote": "孟川把六年那册递过去，箱盖合上了"}
    assert check_summary(run({"wrong": [], "missing": [joined]})[0]) == ""


def test_notes_that_compare_with_a_past_the_chapter_does_not_name_are_pointed_out():
    """“六月初三起改用线香”: he had burnt them for weeks, and the next chapter had it said aloud."""
    changed = extraction()
    changed["facts"][1]["text"] = "裴让之头一回来收簿，改用木箱装"
    changed["summary"] = "裴让之第一回来收旧簿。"
    number = number_of(changed, "头一回来收簿")
    _result, calls = run({"wrong": []}, changed)
    task = calls[0]["text"]
    assert "【程序看出来的】" in task and f"、{number}" in task and "“头一回”“改用”" in task.replace("“第一回”", "")
    _result, calls = run({"wrong": []})
    assert "【程序看出来的】" not in calls[0]["text"]
    said = project()
    assert _compared(ledger_lines(changed), said["chapters"][0]["content"] + "他头一回来，也是第一回改用木箱。") == ""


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
