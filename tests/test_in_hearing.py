"""What somebody does not know yet is not said in front of him, and that is asked line by line."""
from __future__ import annotations

import asyncio

import pytest

from app.review.focused_critics import CHECKER_SYSTEM, run_focused_critics
from app.review.in_hearing import (
    AWAY,
    BESIDE,
    CANNOT_TELL,
    HE_KNOWS,
    HEARD_TASK,
    HIS_OWN,
    MOST_LINES,
    MOST_SAID,
    NOT_TOLD,
    TO_HIM,
    kept_from,
    render_kept,
    said_before_him,
)
from app.story.evidence import number_draft

CLOUD = {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat", "api_key": "x"}
DRAFT = (
    "伙计坐在门槛上剥豆子。“怀里揣的什么？”陆安把那叠纸往回一收。“包药的旧纸。”\n"
    "“陆先生，全本呢？”街坊隔着伙计的头顶问。“抄好了，压在柜台底下。”\n"
    "街坊走了。伙计把豆荚拢成一堆，没有抬头。"
)
PEOPLE = [{"name": "陆安", "aliases": ["陆先生"], "importance": "main"}, {"name": "秦婶"}, {"name": "伙计"}, {"name": "掌柜"}]
BLOCK = """K1 伙计不知道：那叠纸是药方全本
K1-1 P1-S2 “怀里揣的什么？”；接着有人说：“包药的旧纸。”
K1-2 P2-S1 “陆先生，全本呢？”；接着有人说：“抄好了，压在柜台底下。”"""


def _book(*limits: str, **plan) -> tuple[dict, dict]:
    chapter = {"id": "one", "content": DRAFT, "plan": {"pov_character": "陆安", "knowledge_limits": list(limits), **plan}}
    return {"characters": PEOPLE, "chapters": [chapter]}, chapter


def _kept(*limits: str, draft: str = DRAFT, **plan) -> list[str]:
    return render_kept(kept_from(*_book(*limits, **plan), draft)).splitlines()


def test_every_line_spoken_that_comes_near_the_thing_is_laid_before_the_reader():
    assert "\n".join(_kept("伙计不知那叠纸是药方全本，只当是旧纸。")) != BLOCK, "nothing said in the chapter has 怀里 in common with it"
    rows = kept_from(*_book("伙计不知陆安怀里那叠纸是药方全本，也不知他在柜台里藏过方子，只当是旧纸。"), DRAFT)
    assert [(row["id"], row["who"], row["what"]) for row in rows] == [("K1", "伙计", "陆安怀里那叠纸是药方全本"), ("K2", "伙计", "他在柜台里藏过方子")]
    assert [text for _codes, text, _next in rows[0]["said"]] == ["“怀里揣的什么？”", "“陆先生，全本呢？”"]
    assert rows[0]["said"][1] == (["P2-S1"], "“陆先生，全本呢？”", "“抄好了，压在柜台底下。”")
    assert render_kept(rows).splitlines()[:3] == [BLOCK.splitlines()[0].replace("那叠纸", "陆安怀里那叠纸"), *BLOCK.splitlines()[1:]]


def test_the_thing_is_known_by_every_name_the_plan_has_for_it():
    limit, thing = "伙计不知药方抄本已经誊完", "药方抄本：治时疫的十二味（计划里说的“全本”就是它）"
    assert _kept(limit) == [], "not one word of it is spoken"
    assert _kept(limit, things=[thing])[1].startswith("K1-1 P2-S1 “陆先生，全本呢？”")
    # 十二 here and 十二 there make one thing of two no more than 时辰 does.
    assert _kept("伙计不知秦婶欠了十二贯", things=[thing]) == []


def test_names_numbers_and_what_everybody_says_all_the_time():
    said = "“掌柜的来了。”伙计应了一声。“三十二包，一包不少。”陆安说。“二包也算。”伙计说。"
    assert _kept("伙计不知掌柜昨夜去过哪里", draft=said)[1:] == ["K1-1 P1-S1 “掌柜的来了。”；接着有人说：“三十二包，一包不少。”"]
    assert _kept("伙计不知一共要交三十二包", draft=said)[1:] == ["K1-1 P1-S2 “三十二包，一包不少。”；接着有人说：“二包也算。”"], "a number is a word"
    talk = "伙计听着。" + "“药方还没有好。”陆安说。" * 9
    assert _kept("伙计不知药方是谁写的", draft=talk) == [], "what is in every line tells nothing apart"
    talk = "伙计听着。" + "".join(f"“药方要{word}。”陆安说。" for word in ("收好", "晒干", "抄了", "烧掉", "交出去", "带走"))
    assert len(_kept("伙计不知药方是谁写的", draft=talk)) == 1 + MOST_SAID


def test_what_is_written_on_a_thing_is_not_spoken():
    assert _kept("伙计不知全本在谁手里", draft="伙计看着。包袱皮上写着“全本”两个字。") == []


@pytest.mark.parametrize("limit", [
    "陆安不知道全本是谁拿走的", "陆先生此刻不知全本在哪里", "陆安在伙计开口前不知全本是哪来的", "秦婶不知全本抄好了没有", "全本的事谁也说不准",
])
def test_nothing_is_asked_about_the_lead_or_about_who_is_not_there(limit):
    assert _kept(limit) == []


def test_what_must_not_be_said_before_him_in_the_main_scene_counts_too():
    rounds = [{"scene": 1, "unsaid": [{"who": "陆安", "before": "伙计", "what": "全本抄了两份"}, {"who": "陆安", "before": "", "what": "他自己心虚"}]}]
    assert _kept(rounds=rounds)[0] == "K1 伙计不知道：全本抄了两份"
    assert sum("不知道：" in line for line in _kept(*(f"伙计不知第{n}份全本放在哪里" for n in range(1, 10)))) <= MOST_LINES


def _heard(code: str = "K1-2", to: str = BESIDE, verdict: str = HE_KNOWS, **more) -> dict:
    return {"id": code, "to": to, "told": "“包药的旧纸。”", "gets": "那叠纸不是旧纸，是街坊等着要的全本", "verdict": verdict, **more}


OWN = _heard("K1-1", HIS_OWN, CANNOT_TELL)


def test_the_line_that_gave_it_away_becomes_a_finding():
    found = said_before_him({"heard": [OWN, _heard(), _heard("K9-1")]}, BLOCK)
    assert len(found) == 1 and found[0]["severity"] == "medium" and NOT_TOLD in found[0]["category"]
    assert found[0]["evidence_ids"] == ["P2-S1"] and found[0]["authority_evidence"] == "伙计不知道：那叠纸是药方全本"
    assert "“陆先生，全本呢？”是当着伙计说的" in found[0]["message"] and "先前跟他说的是“包药的旧纸。”" in found[0]["message"]
    assert "街坊等着要的全本" in found[0]["message"] and "伙计" in found[0]["suggestion"]


@pytest.mark.parametrize("row", [_heard(to=TO_HIM), _heard(to=AWAY), _heard(to=HIS_OWN), _heard(verdict=CANNOT_TELL)])
def test_what_was_told_to_him_or_said_out_of_his_hearing_is_none(row):
    """The lead who tells him the thing outright does so on purpose, and the plan says when."""
    assert said_before_him({"heard": [OWN, row]}, BLOCK) == []


def test_one_thing_given_away_is_one_finding():
    block = BLOCK + "\nK2 伙计不知道：陆安誊过一份全本\nK2-1 P2-S1 “陆先生，全本呢？”"
    assert len(said_before_him({"heard": [_heard("K1-1"), _heard(), _heard("K2-1")]}, block)) == 2
    assert len(said_before_him({"heard": [_heard(), _heard("K2-1")]}, block)) == 1, "one sentence, said once"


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

    blocks = {"route": "谁还不知道什么：\n- 伙计不知陆安怀里那叠纸是药方全本", "hearing": BLOCK} if blocks is None else blocks
    result, warnings = asyncio.run(run_focused_critics(
        CLOUD, blocks, number_draft(DRAFT), completion=completion, draft=DRAFT, budget="merged", audit_key=options.pop("key", ""), **options,
    ))
    return result, warnings, asked, faults


def test_the_audit_asks_and_counts_what_was_heard():
    result, _warnings, asked, _faults = _audit({"heard": [OWN, _heard()]})
    assert len(asked) == 1 and asked[0][0]["content"] == CHECKER_SYSTEM and asked[0][-1]["content"].startswith(HEARD_TASK)
    assert [item["checker"] for item in result["issues"]] == ["character"] and result["score"] == 92
    assert {"checker": "hearing", "status": "completed", "issues": 1} in result["checkers"]


def test_a_line_that_was_passed_over_is_asked_for_again():
    result, _warnings, _asked, faults = _audit([{"heard": [_heard()]}, {"heard": [OWN, _heard(to=AWAY)]}])
    assert "K1-1 没有回答" in faults[0] and result["issues"] == []


def test_without_a_line_to_keep_or_without_proof_reading_nobody_listens():
    assert _audit({"heard": []}, blocks={"route": "目标"})[2] == []
    assert _audit({"heard": []}, proof=False)[2] == []


def test_a_reading_that_fails_costs_the_audit_nothing():
    async def completion(settings, _messages, **_given):
        if settings.get("_critic_budget") == "hearing":
            raise ValueError("没有回答")
        return {"issues": [], "results": []}, []

    result, warnings = asyncio.run(run_focused_critics(
        CLOUD, {"route": "目标", "hearing": BLOCK}, number_draft(DRAFT), completion=completion, draft=DRAFT, budget="merged",
    ))
    assert result["verdict"] == "pass" and any("没有核对成" in text for text in warnings)


def test_the_question_names_nobody_and_nothing_of_any_book():
    assert not any(word in HEARD_TASK for word in ("塘", "潮", "宋九", "孟川", "全页", "名册"))
