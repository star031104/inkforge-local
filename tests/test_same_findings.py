"""One mistake several critics report costs the chapter once."""
from __future__ import annotations

import asyncio

import pytest

from app.review.focused_critics import _unit_ids, run_focused_critics
from app.review.same_findings import PUT_TOGETHER, cited, come_back, merge_same, without_the_rest

DRAFT = "宋九从底册夹层里抽出抄件，压在膝上。\n两份抄件写的都是三刻。\n他蹲下去，又从底册夹层里抽出抄件。\n裴让之说十七册都在。"
ORDER = ["P1-S1", "P2-S1", "P3-S1", "P4-S1"]


def _finding(checker: str, severity: str, message: str, *ids: str, **extra) -> dict:
    return {"checker": checker, "category": checker, "severity": severity, "message": message, "evidence_ids": list(ids), **extra}


TWICE = _finding("character", "medium", "同一份抄件从底册夹层抽出两次，动作重复", "P1-S1", "P3-S1")


def test_reports_of_one_mistake_become_one():
    issues = [
        TWICE,
        _finding("facts", "high", "抄件已经抽出，后面又从底册夹层抽出一次", "P1-S1", "P3-S1"),
        _finding("timeline", "low", "先抽出，再抽出，没有放回去", "P1-S1~P3-S1"),
        _finding("facts", "medium", "裴让之说十七册都在，可是只点了十六册", "P4-S1"),
        _finding("pov", "low", "宋九看不到裴让之心里想什么", "P1-S1", "P2-S1"),
    ]
    kept = merge_same(issues, ORDER)
    assert [item["checker"] for item in kept] == ["facts", "timeline", "facts", "pov"], "the order of the report stays"
    assert kept[0]["severity"] == "high" and kept[0]["also_found_by"] == ["character"]
    assert cited(issues[2], ORDER) == {"P1-S1", "P2-S1", "P3-S1"} and cited({"evidence_ids": ["P9-S9"]}, ORDER) == set()
    assert merge_same([{"message": "没有写句子"}, {"message": "没有写句子"}], ORDER) == [{"message": "没有写句子"}] * 2
    # A known finding keeps its number when a later round words it more sharply.
    known = {**TWICE, "issue_id": "I3"}
    merged = merge_same([known, _finding("facts", "high", "抄件从底册夹层抽出两次", "P1-S1", "P3-S1")], ORDER)
    assert len(merged) == 1 and merged[0]["severity"] == "high" and merged[0]["issue_id"] == "I3"
    assert "also_found_by" not in TWICE


def test_the_chapter_pays_once():
    blocks = {key: "资料" for key in ("characters", "epistemic", "facts", "narrative", "route", "threads", "rules", "world")}
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages)
        return {"issues": [{**TWICE, "checker": "", "category": ""}]}, []

    assert _unit_ids(DRAFT) == ORDER
    result, _warnings = asyncio.run(run_focused_critics({}, blocks, DRAFT, completion=completion, draft=DRAFT, budget="full"))
    assert len(asked) == 5 and len(result["issues"]) == 1 and result["score"] == 92
    assert len(result["issues"][0]["also_found_by"]) == 4 and result["issues"][0]["issue_id"] == "I1"


def test_a_mistake_does_not_go_with_the_one_it_was_put_to():
    """He tells the keeper how far he was out, which is none; ten lines later the boy hears that the keeper knows nothing, which is one."""
    told = _finding("character", "high", "他把记差的数告诉了看台的人", "P1-S1", "P2-S1")
    boy = _finding("near", "medium", "他把记差的数告诉了看台的人，又说看台的人不知道", "P1-S1", "P2-S1", "P4-S1")
    [found] = merge_same([told, boy], ORDER)
    assert found["message"] == told["message"] and [item["checker"] for item in found[PUT_TOGETHER]] == ["near"]
    assert PUT_TOGETHER not in without_the_rest([found])[0] and without_the_rest([found])[0]["also_found_by"] == ["near"]
    found["issue_id"] = "I1"
    assert [item["message"] for item in come_back(["I1"], [found], ORDER)] == [boy["message"]]
    assert come_back(["I2"], [found], ORDER) == []
    # The same sentences, said once more: whoever withdrew the one has answered the other.
    [same] = merge_same([{**boy}, {**boy, "checker": "facts"}], ORDER)
    assert come_back(["I1"], [{**same, "issue_id": "I1"}], ORDER) == []


@pytest.mark.parametrize("second, left", [("keep", ["I2"]), ("reject", [])])
def test_what_comes_back_is_read_on_its_own(second, left):
    blocks = {key: "潮房的规矩写在墙上" for key in ("characters", "epistemic", "facts", "narrative", "route", "threads", "rules", "world")}
    told = _finding("", "high", "他把记差的数告诉了看台的人", "P1-S1", "P2-S1")
    boy = _finding("", "medium", "他把记差的数告诉了看台的人，又说看台的人不知道", "P1-S1", "P2-S1", "P4-S1")
    looks = []

    async def completion(settings, messages, **_options):
        text = messages[-1]["content"]
        if settings.get("_critic_budget") == "second_look":
            looks.append(text)
            return {"results": [{"id": f"I{len(looks)}", "verdict": "reject" if len(looks) == 1 else second, "check": "看过了"}]}, []
        return {"issues": [told] if "本轮只负责：事实细节" in text else [boy] if "本轮只负责：时间" in text else []}, []

    result, _warnings = asyncio.run(run_focused_critics(
        {"base_url": "http://127.0.0.1:1/v1"}, blocks, DRAFT, completion=completion, draft=DRAFT, budget="full", recheck=True))
    assert len(looks) == 2 and boy["message"] not in looks[0] and boy["message"] in looks[1]
    assert [item["issue_id"] for item in result["issues"]] == left and all(PUT_TOGETHER not in item for item in result["issues"])
    assert len(result["dismissed_issues"]) == 2 - len(left)
