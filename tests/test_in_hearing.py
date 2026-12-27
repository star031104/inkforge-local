"""A lie told to somebody's face is not given away over his head, and both lines are laid side by side to ask it."""
from __future__ import annotations

import asyncio

import pytest

from app.review.focused_critics import CHECKER_SYSTEM, run_focused_critics
from app.review.in_hearing import (
    AWAY,
    BESIDE,
    HEARD_TASK,
    HEARS,
    HEARS_NOT,
    HOLDS,
    LIED_TO,
    MOST_ASKED,
    MOST_LINES,
    MOST_SAID,
    NOT_TOLD,
    NOTICED,
    SURE_TASK,
    TO_HIM,
    UNNOTICED,
    UNRELATED,
    borne_out,
    given_away,
    kept_from,
    last_seen,
    pairs_of,
    render_kept,
    render_pairs,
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
    assert _kept("伙计不知那叠纸是药方全本，只当是旧纸。") == [], "one line alone has something in common with it, and nothing to be held against"
    rows = kept_from(*_book("伙计不知陆安怀里那叠纸是药方全本，也不知他怀里那叠抄好了要给谁，只当是旧纸。"), DRAFT)
    assert [(row["id"], row["who"], row["what"]) for row in rows] == [("K1", "伙计", "陆安怀里那叠纸是药方全本"), ("K2", "伙计", "他怀里那叠抄好了要给谁")]
    assert [text for _codes, text, _asked, _next in rows[0]["said"]] == ["“怀里揣的什么？”", "“陆先生，全本呢？”"]
    assert rows[0]["said"][1] == (["P2-S1"], "“陆先生，全本呢？”", "", "“抄好了，压在柜台底下。”")
    assert render_kept(rows).splitlines()[:3] == [BLOCK.splitlines()[0].replace("那叠纸", "陆安怀里那叠纸"), *BLOCK.splitlines()[1:]]


def test_the_thing_is_known_by_every_name_the_plan_has_for_it():
    limit, thing = "伙计不知药方抄本已经誊完", "药方抄本：治时疫的十二味（计划里说的“全本”就是它）"
    draft = DRAFT + "“全本归谁？”掌柜在里间问。"
    assert _kept(limit, draft=draft) == [], "not one word of it is spoken"
    assert _kept(limit, draft=draft, things=[thing])[1].startswith("K1-1 P2-S1 “陆先生，全本呢？”")
    # 十二 here and 十二 there make one thing of two no more than 时辰 does.
    assert _kept("伙计不知秦婶欠了十二贯", things=[thing]) == []


def test_names_numbers_and_what_everybody_says_all_the_time():
    said = "“掌柜的来了。”伙计应了一声。“三十二包，一包不少。”陆安说。“二包也算。”伙计说。“掌柜的点过数，三十二包。”"
    assert [line[:12] for line in _kept("伙计不知掌柜昨夜去过哪里", draft=said)[1:]] == ["K1-1 P1-S1 “", "K1-2 P1-S4 “"]
    assert [line[:12] for line in _kept("伙计不知一共要交三十二包", draft=said)[1:]] == ["K1-1 P1-S2 “", "K1-2 P1-S4 “"], "a number is a word"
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
    rounds = [{"scene": 1, "unsaid": [{"who": "陆安", "before": "伙计", "what": "怀里的全本抄了两份"}, {"who": "陆安", "before": "", "what": "他自己心虚"}]}]
    assert _kept(rounds=rounds)[0] == "K1 伙计不知道：怀里的全本抄了两份"
    assert sum("不知道：" in line for line in _kept(*(f"伙计不知怀里第{n}份全本放在哪里" for n in range(1, 10)))) == MOST_LINES


PAIRS = pairs_of(BLOCK)


def _heard(code: str = "H1", first: str = "包药的旧纸。", second: str = BESIDE, fits: str = LIED_TO, acts: str = UNNOTICED, quote: str = "") -> dict:
    return {
        "id": code, "first": first, "second": second, "before": "伙计以为怀里是包药的旧纸", "now": "伙计听出柜台底下压着街坊等着要的全本",
        "fits": fits, "acts": acts, "quote": quote,
    }


def test_what_he_was_told_and_what_was_said_over_his_head_stand_side_by_side():
    assert list(PAIRS) == ["H1"] and PAIRS["H1"]["who"] == "伙计" and PAIRS["H1"]["units"] == ["P2-S1"]
    assert render_pairs(PAIRS) == (
        "H1 伙计\n  先前：“怀里揣的什么？”——“包药的旧纸。”\n  后来（P2-S1）：“陆先生，全本呢？”——“抄好了，压在柜台底下。”"
    ), "what he does not know is not told: the reader would let him hear it two rooms away"


def test_an_answer_goes_with_its_question_and_the_two_are_one_exchange():
    draft = "伙计坐着。“包袱里是什么？”伙计问。“包袱里是旧纸。”陆安说。“包袱该抄完了？”街坊在他背后问。"
    block = "\n".join(_kept("伙计不知包袱里是药方", draft=draft))
    assert "K1-2 P1-S3 “包袱里是旧纸。”；这是回答：“包袱里是什么？”" in block
    assert [row["before"] for row in pairs_of(block).values()] == [["“包袱里是什么？”——“包袱里是旧纸。”"]], "not twice, and not beside itself"


def test_no_more_is_asked_than_one_answer_can_hold():
    talk = "伙计听着。" + "".join(f"“药方要{word}。”陆安说。" for word in ("收好", "晒干", "抄了", "烧掉", "带走"))
    block = "\n".join(_kept(*(f"伙计不知药方第{number}味是谁添的" for number in "一二三四五"), draft=talk))
    assert len(pairs_of(block)) == MOST_ASKED and all(len(row["before"]) <= 3 for row in pairs_of(block).values())


def test_the_line_that_gave_it_away_becomes_a_finding():
    found = list(given_away({"heard": [_heard(), _heard("H9")]}, PAIRS, DRAFT).values())
    assert len(found) == 1 and found[0]["severity"] == "medium" and NOT_TOLD in found[0]["category"]
    assert found[0]["evidence_ids"] == ["P2-S1"] and found[0]["authority_evidence"] == "“怀里揣的什么？”——“包药的旧纸。”", "not what the plan keeps from him"
    assert "先前当着伙计的面说的是“怀里揣的什么？”——“包药的旧纸。”，后来又当着伙计对别人说“陆先生，全本呢？”" in found[0]["message"]
    assert "伙计以为怀里是包药的旧纸；伙计听出柜台底下压着街坊等着要的全本" in found[0]["message"] and "伙计" in found[0]["suggestion"]
    twice = {**PAIRS, "H2": {**PAIRS["H1"], "what": "陆安誊过一份全本"}}
    assert len(given_away({"heard": [_heard(), _heard("H2")]}, twice, DRAFT)) == 1, "one sentence, said once"


@pytest.mark.parametrize("row", [
    _heard(second=TO_HIM), _heard(second=AWAY), _heard(first=""), _heard(first="没有。"), _heard(fits=HOLDS), _heard(fits=UNRELATED),
])
def test_what_he_was_told_outright_or_did_not_hear_is_none(row):
    """The lead who tells him the thing himself does so on purpose, and the plan says when."""
    assert given_away({"heard": [row]}, PAIRS, DRAFT) == {}


def test_only_what_he_does_afterwards_shows_that_he_saw_through_it():
    """A guard who was said to have noticed: the words given for it stood on the page before anybody gave it away."""
    draft = DRAFT.replace("没有抬头", "没有抬头。“不是旧纸么？”他站起来去掀柜台")
    assert given_away({"heard": [_heard(acts=NOTICED, quote="“不是旧纸么？”他站起来去掀柜台")]}, PAIRS, draft) == {}
    for quote in ("伙计坐在门槛上剥豆子。", "伙计把豆荚一扔，冲出门去", ""):
        assert len(given_away({"heard": [_heard(acts=NOTICED, quote=quote)]}, PAIRS, draft)) == 1, quote
    # What he says to it stands under the next line about the same thing: that is his answer to this one.
    both = {**PAIRS, "H2": {**PAIRS["H1"], "units": ["P3-S2"]}}
    noticed = _heard("H2", second=TO_HIM, acts=NOTICED, quote="“不是旧纸么？”他站起来去掀柜台")
    assert given_away({"heard": [_heard(), noticed]}, both, draft) == {}
    assert list(given_away({"heard": [_heard(), noticed]}, {**both, "H2": {**both["H2"], "what": "全本是谁要的"}}, draft)) == ["H1"]


def test_of_the_earlier_lines_the_one_he_heard_is_held_against_it():
    row = {**PAIRS["H1"], "before": ["“怀里揣的什么？”——“包药的旧纸。”", "“全本要抄几天？”——“三天。”"]}
    for copied, told in (("“包药的旧纸。”", "怀里揣的什么"), ("怀里揣的什么？——包药的旧纸", "怀里揣的什么"), ("“三天。”", "全本要抄几天"), ("他听见了", "全本要抄几天")):
        [issue] = given_away({"heard": [_heard(first=copied)]}, {"H1": row}, DRAFT).values()
        assert f"的面说的是“{told}" in issue["message"], copied


SEEN = {"H1": {**PAIRS["H1"], "seen": ("P2-S1", "“陆先生，全本呢？”街坊隔着伙计的头顶问。")}}
# The same page, with nothing beside the line that names him.
APART = DRAFT.replace("街坊隔着伙计的头顶问", "街坊问")
FAR = {"H1": {**PAIRS["H1"], "seen": ("P1-S1", "伙计坐在门槛上剥豆子。")}}


def test_the_last_sentence_that_has_him_is_looked_up_for_the_reader():
    """Asked for it, he copied 塘丁隔着值房看不见后檐, which is of the night after."""
    assert last_seen(PAIRS["H1"], DRAFT) == SEEN["H1"]["seen"] and last_seen(PAIRS["H1"], APART) == FAR["H1"]["seen"], "not the one behind the line"
    assert last_seen({**PAIRS["H1"], "who": "掌柜"}, DRAFT) == ("", ""), "he has not come in yet"
    named = APART.replace("“包药的旧纸。”", "“包药的旧纸，伙计包的。”").replace("伙计坐在", "他坐在")
    assert last_seen(PAIRS["H1"], named) == ("", ""), "who is spoken of need not be there"
    aliased = APART.replace("伙计坐在", "小顺坐在")
    project = {"characters": [*PEOPLE[:2], {"name": "伙计", "aliases": ["小顺"]}], "chapters": [_book("伙计不知怀里那叠纸是药方全本")[1]]}
    block = render_kept(kept_from(project, project["chapters"][0], aliased))
    assert block.startswith("K1 伙计（又叫小顺）不知道：怀里那叠纸是药方全本\n")
    [row] = pairs_of(block).values()
    assert row["who"] == "伙计" and last_seen(row, aliased) == ("P1-S1", "小顺坐在门槛上剥豆子。")
    assert "  最近（P1-S1）：伙计坐在门槛上剥豆子。\n  后来（P2-S1）：" in render_pairs(FAR) and "最近" not in render_pairs(PAIRS)


def _sure(code: str = "H1", left: str = "没有", there: str = HEARS, acts: str = UNNOTICED, quote: str = "") -> dict:
    return {"id": code, "left": left, "there": there, "acts": acts, "quote": quote}


@pytest.mark.parametrize(("row", "stands"), [
    (_sure(), True), (_sure(left="伙计坐在门槛上剥豆子。"), True), (_sure(there=HEARS_NOT), False), (_sure(left="陆安把那叠纸往回一收"), False),
    (_sure(left="伙计把豆荚拢成一堆"), True), (_sure(acts=NOTICED, quote="伙计把豆荚拢成一堆"), False), (_sure(acts=NOTICED, quote="伙计坐在门槛上"), True),
    (_sure("H2"), False),
])
def test_what_was_found_stands_when_he_was_there_and_let_it_pass(row, stands):
    """廖三 heard the figure read out, two paragraphs before he came down the dike."""
    found = given_away({"heard": [_heard()]}, PAIRS, APART)
    left = borne_out({"sure": [row]}, found, FAR, APART)
    assert bool(left) is stands
    assert not left or (left[0]["second_look"] == "confirmed" and left[0]["second_look_note"].endswith("就在跟前：伙计坐在门槛上剥豆子。"))


def _audit(*replies, blocks=None, **options):
    """The audit of ``DRAFT`` with these answers for whoever listens; every other reader is content."""
    asked, faults, waiting = [], [], list(replies)

    async def completion(settings, messages, **given):
        if settings.get("_critic_budget", "") != "hearing":
            return {"issues": [], "results": []}, []
        asked.append(messages)
        reply = waiting.pop(0)
        try:
            given["validate"](reply)
        except ValueError as exc:
            faults.append(str(exc))
            reply = waiting.pop(0)
            given["validate"](reply)
        return reply, []

    blocks = {"route": "谁还不知道什么：\n- 伙计不知陆安怀里那叠纸是药方全本", "hearing": BLOCK} if blocks is None else blocks
    result, warnings = asyncio.run(run_focused_critics(
        CLOUD, blocks, number_draft(DRAFT), completion=completion, draft=DRAFT, budget="merged", audit_key=options.pop("key", ""), **options,
    ))
    return result, warnings, asked, faults


def test_the_audit_asks_and_counts_what_was_heard():
    result, _warnings, asked, _faults = _audit({"heard": [_heard()]}, {"sure": [_sure()]}, recheck=True)
    assert len(asked) == 2 and asked[0][0]["content"] == CHECKER_SYSTEM and asked[0][-1]["content"] == HEARD_TASK + render_pairs(PAIRS)
    assert asked[1][:2] == asked[0][:2] and asked[1][-1]["content"] == SURE_TASK + render_pairs(SEEN), "the page is the same, and paid for once"
    assert [item["checker"] for item in result["issues"]] == ["character"] and result["score"] == 92
    assert {"checker": "hearing", "status": "completed", "issues": 1} in result["checkers"]


def test_what_is_not_borne_out_is_not_counted_and_nobody_else_is_asked():
    result, _warnings, asked, _faults = _audit({"heard": [_heard()]}, {"sure": [_sure(there=HEARS_NOT)]}, recheck=True)
    assert len(asked) == 2 and result["issues"] == [] and result["dismissed_issues"] == []


def test_what_he_did_later_is_no_leaving_and_is_said_once():
    astray = {"sure": [_sure(left="伙计把豆荚拢成一堆", there=HEARS_NOT)]}
    result, _warnings, _asked, faults = _audit({"heard": [_heard()]}, astray, {"sure": [_sure()]})
    assert faults and faults[0].startswith("H1 的 left 不在“最近”和“后来”之间") and len(result["issues"]) == 1
    assert _audit({"heard": [_heard()]}, astray, astray)[0]["issues"] == [], "he still says that he was not there"


def test_who_was_not_named_before_the_line_is_not_asked_about():
    block = BLOCK.replace("伙计不知道", "掌柜不知道")
    result, _warnings, asked, _faults = _audit({"heard": [_heard()]}, blocks={"route": "目标", "hearing": block})
    assert len(asked) == 1 and result["issues"] == []


def test_a_pair_that_was_passed_over_is_asked_for_again():
    result, _warnings, _asked, faults = _audit({"heard": []}, {"heard": [_heard(second=AWAY)]})
    assert "H1 没有回答" in faults[0] and result["issues"] == []


def test_without_a_line_to_keep_or_without_proof_reading_nobody_listens():
    assert _audit(blocks={"route": "目标"})[2] == []
    assert _audit(proof=False)[2] == []
    assert _audit(blocks={"route": "目标", "hearing": BLOCK.rsplit("\n", 1)[0]})[2] == [], "one line alone is no pair"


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
    assert not any(word in HEARD_TASK + SURE_TASK for word in ("塘", "潮", "宋九", "孟川", "全页", "名册", "草纸"))
