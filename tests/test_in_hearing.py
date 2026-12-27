"""What somebody does not know yet is not said in front of him, and that is asked line by line."""
from __future__ import annotations

import asyncio

import pytest

from app.review.focused_critics import CHECKER_SYSTEM, run_focused_critics
from app.review.in_hearing import (
    CANNOT_TELL,
    HE_KNOWS,
    HEARD_TASK,
    MOST_LINES,
    NOT_THERE,
    NOT_TOLD,
    kept_from,
    render_kept,
    said_before_him,
)
from app.story.evidence import number_draft

CLOUD = {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat", "api_key": "x"}
DRAFT = (
    "伙计坐在门槛上剥豆子。陆安把那叠纸往怀里一揣，说是包药的旧纸。\n"
    "“陆先生，全本呢？”街坊隔着伙计的头顶问。“抄好了，压在柜台底下。”\n"
    "街坊走了。伙计把豆荚拢成一堆，没有抬头。"
)
PEOPLE = [{"name": "陆安", "aliases": ["陆先生"], "importance": "main"}, {"name": "秦婶"}, {"name": "伙计"}, {"name": "掌柜"}]


def _book(*limits: str, **plan) -> tuple[dict, dict]:
    chapter = {"id": "one", "content": DRAFT, "plan": {"pov_character": "陆安", "knowledge_limits": list(limits), **plan}}
    return {"characters": PEOPLE, "chapters": [chapter]}, chapter


def _kept(*limits: str, draft: str = DRAFT, **plan) -> list[str]:
    return render_kept(kept_from(*_book(*limits, **plan), draft)).splitlines()


def test_every_line_says_who_does_not_know_what():
    assert _kept("伙计不知陆安怀里那叠纸是药方全本，也不知他夜里抄过方子，只当是旧纸。", "掌柜不知道柜台底下压着东西；伙计还不知道秦婶要来") == [
        "K1 伙计不知道：陆安怀里那叠纸是药方全本", "K2 伙计不知道：他夜里抄过方子", "K3 伙计不知道：秦婶要来",
    ], "the 掌柜 is not in the chapter, and what somebody takes a thing for is no line of its own"


@pytest.mark.parametrize("limit", ["陆安不知道谁拿走了账本", "陆先生此刻不知秦婶为什么要来", "陆安在伙计开口前不知豆子是哪来的", "秦婶不知方子抄好了没有", "谁也说不准"])
def test_nothing_is_asked_about_the_lead_or_about_who_is_not_there(limit):
    assert _kept(limit) == []


def test_what_must_not_be_said_before_him_in_the_main_scene_counts_too():
    rounds = [{"scene": 1, "unsaid": [{"who": "陆安", "before": "伙计", "what": "方子抄了两份"}, {"who": "陆安", "before": "", "what": "他自己心虚"}]}]
    assert _kept(rounds=rounds) == ["K1 伙计不知道：方子抄了两份"]
    assert len(_kept(*(f"伙计不知第{n}样东西放在哪里" for n in range(1, 10)))) == MOST_LINES


def test_the_line_that_gave_it_away_becomes_a_finding():
    block = "\n".join(_kept("伙计不知陆安怀里那叠纸是药方全本，也不知他夜里抄过方子"))
    found = said_before_him({"heard": [
        {"id": "K1", "where": "P1～P3", "nearest": "“抄好了，压在柜台底下。”", "verdict": HE_KNOWS},
        {"id": "K2", "where": "P1～P3", "nearest": "说是包药的旧纸", "verdict": CANNOT_TELL},
        {"id": "K9", "nearest": "没有这一条", "verdict": HE_KNOWS},
    ]}, block, DRAFT)
    assert len(found) == 1 and found[0]["severity"] == "medium" and NOT_TOLD in found[0]["category"]
    assert found[0]["evidence_ids"] == ["P2-S2"] and found[0]["authority_evidence"] == "伙计不知道：陆安怀里那叠纸是药方全本"
    assert "抄好了，压在柜台底下" in found[0]["message"] and "伙计" in found[0]["suggestion"]


def test_one_sentence_is_one_finding_and_a_quotation_from_nowhere_none():
    block = "K1 伙计不知道：那叠纸是药方全本\nK2 伙计不知道：他夜里抄过方子"
    said = {"nearest": "抄好了，压在柜台底下", "verdict": HE_KNOWS}
    assert len(said_before_him({"heard": [{"id": "K1", **said}, {"id": "K2", **said}]}, block, DRAFT)) == 1
    assert not said_before_him({"heard": [{"id": "K1", "nearest": "他把方子念了一遍", "verdict": HE_KNOWS}]}, block, DRAFT)


def _audit(answer, blocks=None, **options):
    """The audit of ``DRAFT`` with an ``answer`` for whoever listens; every other reader is content."""
    asked, faults = [], []

    async def completion(settings, messages, **given):
        budget = settings.get("_critic_budget", "")
        if budget != "hearing":
            return {"issues": [], "results": []}, []
        asked.append(messages)
        reply = answer if isinstance(answer, dict) else answer[min(len(faults), len(answer) - 1)]
        try:
            given["validate"](reply)
        except ValueError as exc:
            faults.append(str(exc))
            reply = answer[-1]
            given["validate"](reply)
        return reply, []

    blocks = {"route": "谁还不知道什么：\n- 伙计不知陆安怀里那叠纸是药方全本", "hearing": "K1 伙计不知道：陆安怀里那叠纸是药方全本"} if blocks is None else blocks
    result, warnings = asyncio.run(run_focused_critics(
        CLOUD, blocks, number_draft(DRAFT), completion=completion, draft=DRAFT, budget="merged", audit_key=options.pop("key", ""), **options,
    ))
    return result, warnings, asked, faults


def test_the_audit_asks_and_counts_what_was_heard():
    heard = {"heard": [{"id": "K1", "where": "P1～P3", "nearest": "抄好了，压在柜台底下。", "verdict": HE_KNOWS}]}
    result, _warnings, asked, _faults = _audit(heard)
    assert len(asked) == 1 and asked[0][0]["content"] == CHECKER_SYSTEM and asked[0][-1]["content"].startswith(HEARD_TASK)
    assert [item["checker"] for item in result["issues"]] == ["character"] and result["score"] == 92
    assert {"checker": "hearing", "status": "completed", "issues": 1} in result["checkers"]


def test_whoever_answers_without_a_sentence_from_the_page_is_asked_once_more():
    loose = {"heard": [{"id": "K1", "where": "P2", "nearest": "他听见方子的事", "verdict": HE_KNOWS}]}
    settled = {"heard": [{"id": "K1", "where": "", "nearest": "", "verdict": NOT_THERE}]}
    result, _warnings, _asked, faults = _audit([loose, settled])
    assert "逐字抄" in faults[0] and result["issues"] == []


def test_without_a_line_to_keep_or_without_proof_reading_nobody_listens():
    assert _audit({"heard": []}, blocks={"route": "目标"})[2] == []
    assert _audit({"heard": []}, proof=False)[2] == []


def test_a_reading_that_fails_costs_the_audit_nothing():
    async def completion(settings, _messages, **_given):
        if settings.get("_critic_budget") == "hearing":
            raise ValueError("没有回答")
        return {"issues": [], "results": []}, []

    result, warnings = asyncio.run(run_focused_critics(
        CLOUD, {"route": "目标", "hearing": "K1 伙计不知道：那叠纸是药方全本"}, number_draft(DRAFT), completion=completion, draft=DRAFT, budget="merged",
    ))
    assert result["verdict"] == "pass" and any("没有核对成" in text for text in warnings)


def test_the_question_names_nobody_and_nothing_of_any_book():
    assert not any(word in HEARD_TASK for word in ("塘", "潮", "宋九", "孟川", "全页", "名册"))
