"""Every fact a chapter may not write wrong gets its own answer from the critics."""
from __future__ import annotations

import asyncio

from app.review.focused_critics import (
    LISTS_SCHEMA,
    MERGED_SCHEMA,
    SEARCH_SCHEMA,
    SEARCHED_AT_ONCE,
    SENTENCES_AT_ONCE,
    _last_runs,
    broken_facts,
    list_messages,
    run_focused_critics,
    search_messages,
    search_portions,
)
from app.review.same_findings import merge_same
from app.story.chapter_contract import build_contract, render_contract
from app.story.evidence import number_draft

CHAPTER = {
    "id": "c1",
    "plan": {
        "goal": "查看借条", "grounds": ["真正的大潮比官历早"],
        "must_keep": ["宋九右手两指断了", "旧簿十七册锁在箱里"],
        "hard_facts": ["旧簿十七册锁在箱里", "钥匙在裴让之袖中"],
    },
}
DRAFT = "裴让之把箱盖掀开，匣里躺着九册。\n宋九从架上抽出另一册，用左手翻开。\n裴让之合上箱盖，没有说话。"
CLOUD = {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"}


def _blocks() -> dict[str, str]:
    return {"route": render_contract(CHAPTER), "characters": "宋九：书手", "rules": "没有钟表"}


def _audit(answers: list[dict], draft: str = DRAFT, key: str = "", settings: dict = CLOUD, blocks: dict | None = None) -> tuple[dict, list[dict]]:
    """``answers`` go to the reader who looks for faults, to the one who answers the lists, and then to the others."""
    asked: list[dict] = []

    async def completion(_settings, messages, **options):
        asked.append({"text": messages[-1]["content"], **options})
        return answers[min(len(asked), len(answers)) - 1], []

    result, _warnings = asyncio.run(run_focused_critics(
        settings, blocks or _blocks(), number_draft(draft), completion=completion, budget="merged", draft=draft, audit_key=key,
    ))
    return result, asked


def test_the_facts_of_a_contract_are_numbered_through():
    text = render_contract(CHAPTER)
    assert "\nF1 真正的大潮比官历早\n" in text and "\nF2 宋九右手两指断了\nF3 旧簿十七册锁在箱里\n" in text
    assert "\nF4 钥匙在裴让之袖中" in text and text.count("旧簿十七册锁在箱里") == 1
    assert [item["id"] for item in build_contract(CHAPTER)["tasks"]] == ["C1"]


def test_only_a_fact_the_draft_tells_differently_is_a_finding():
    states = [
        {"id": "F1", "status": "absent"}, {"id": "F2", "status": "kept", "evidence_ids": ["P2-S1"]},
        {"id": "f3", "draft_says": "匣里躺着九册", "status": "broken", "evidence_ids": ["P1-S1"]},
        {"id": "F9", "draft_says": "没有这一条", "status": "broken", "evidence_ids": ["P1-S1"]},
        {"id": "F4", "status": "broken"}, "坏数据",
    ]
    result, asked = _audit([{"issues": []}, {"fact_status": states, "issues": []}, {"issues": []}])
    assert len(asked) == 3 and [call["max_tokens"] for call in asked[:2]] == [1600, 1600 + 4 * 50], "what is wrong, the facts, and the page itself"
    issue, = result["issues"]
    assert issue["checker"] == "facts" and issue["severity"] == "medium" and issue["evidence_ids"] == ["P1-S1"]
    assert issue["authority_evidence"] == "旧簿十七册锁在箱里" and "匣里躺着九册" in issue["message"]
    assert broken_facts({"fact_status": "坏数据"}, _blocks()) == [] == broken_facts({}, _blocks())


def test_a_mistake_reported_both_ways_counts_once():
    loose = {
        "checker": "facts", "severity": "high", "message": "借条一段里册数少了八册", "evidence_ids": ["P1-S1"],
        "authority_evidence": "旧簿十七册锁在箱里", "transition": "无",
    }
    broken = {"id": "F3", "draft_says": "匣里躺着九册", "status": "broken", "evidence_ids": ["P1-S1"]}
    result, _asked = _audit([{"issues": [loose]}, {"fact_status": [broken]}, {"issues": []}])
    assert [item["severity"] for item in result["issues"]] == ["high"] and result["issues"][0]["also_found_by"]
    # Without a fact to compare, two remarks about one sentence stay two.
    bare = [{**loose, "authority_evidence": "无"}, {**loose, "authority_evidence": "无", "message": "人物没有理由掀开箱盖"}]
    assert len(merge_same(bare, ["P1-S1"])) == 2


def test_a_correction_is_checked_against_the_facts_too():
    _last_runs.clear()
    first = {"issues": [{"checker": "pov", "severity": "medium", "message": "越界", "evidence_ids": ["P3-S1"]}]}
    _audit([first, {"issues": []}], key="k")
    mended = DRAFT.replace("裴让之合上箱盖，没有说话。", "裴让之合上箱盖，把钥匙搁在案上。")
    verdict = {"results": [{"id": "I1", "status": "resolved"}]}
    told = {"checker": "facts", "severity": "medium", "transition": "无"}
    delta = {"issues": [
        {**told, "message": "匣里只有九册", "evidence_ids": ["P1-S1"], "authority_evidence": "旧簿十七册锁在箱里"},
        {**told, "message": "钥匙搁在案上", "evidence_ids": ["P3-S1"], "authority_evidence": "钥匙在裴让之袖中"},
    ]}
    result, asked = _audit([verdict, delta, {"issues": []}], draft=mended, key="k")
    assert result["audit_mode"] == "verify" and len(asked) == 3
    assert "编了号的事实（F）、往事（R），改动的句子碰到哪一条就和那一条对一对" in asked[1]["text"] and asked[1]["schema"] is SEARCH_SCHEMA
    assert "清单这一回不用作答" in asked[1]["text"] and "F4 钥匙在裴让之袖中" in asked[1]["text"]
    assert [item["authority_evidence"] for item in result["issues"]] == ["钥匙在裴让之袖中"], "old sentences were read before"


# -- the lists, and everything else that may be wrong -------------------------

LISTED = {
    "contract_status": [{"id": "C1", "status": "done", "evidence_ids": ["P2-S1"]}],
    "fact_status": [{"id": "F3", "draft_says": "匣里躺着九册", "status": "broken", "evidence_ids": ["P1-S1"]}],
}


def test_whoever_thinks_first_is_asked_for_the_lists_alone():
    """Fourteen of thirty-nine readings thought until nothing was left to answer with; the third time he answered without thinking."""
    wrong = {"checker": "pov", "severity": "medium", "message": "他还不知道匣里是什么", "evidence_ids": ["P1-S1"]}
    result, asked = _audit([{"issues": [wrong]}, LISTED, {"issues": []}])
    search, lists, _page = asked
    assert search["schema"] is SEARCH_SCHEMA and "只找写错的地方" in search["text"] and "都不用写，只写 issues" in search["text"]
    assert "人物：" not in lists["text"] and "宋九：书手" in search["text"] and "宋九：书手" not in lists["text"]
    assert lists["schema"] is LISTS_SCHEMA and "只答清单" in lists["text"] and "F3 旧簿十七册锁在箱里" in lists["text"]
    assert {item["checker"] for item in result["issues"]} == {"pov", "facts"}
    assert [item["status"] for item in result["contract_status"]] == ["done"] and result["critic_calls"] == 3
    [merged] = [item for item in result["checkers"] if item["checker"] == "merged"]
    assert merged == {"checker": "merged", "status": "completed", "issues": 2}


def test_who_answers_at_once_reads_it_in_one_go():
    _result, asked = _audit([{"issues": []}], settings={"base_url": "http://127.0.0.1:8080/v1", "model": "local"})
    assert len(asked) == 1 and asked[0]["schema"] is MERGED_SCHEMA and "【本轮为合并审计，负责以下全部类别】" in asked[0]["text"]
    assert list_messages({"characters": "宋九：书手"}, DRAFT) is None, "nothing is numbered"
    _result, asked = _audit([{"issues": []}], blocks={"characters": "宋九：书手"})
    assert len(asked) == 2 and "只找写错的地方" in search_messages({"characters": "宋九：书手"}, DRAFT)[-1]["content"]


def _pages(*lengths: int) -> str:
    return "\n".join(f"[P{number}-S1]{'长' * length}" for number, length in enumerate(lengths, 1))


def test_a_long_chapter_is_shared_out_by_length():
    assert search_portions("") == [] == search_portions(number_draft(DRAFT)), "one reader is enough for a short one"
    assert search_portions(_pages(*[100] * 30)) == [(1, 15), (16, 30)]
    assert search_portions(_pages(1500, *[100] * 15)) == [(1, 1), (2, 16)], "by what there is to read, not by paragraphs"
    assert search_portions(_pages(*[100] * 60)) == [(1, 20), (21, 40), (41, 60)]
    assert search_portions(_pages(100, 100, 5000)) == [(1, 1), (2, 2), (3, 3)] and search_portions(_pages(5000)) == []


def test_every_reader_of_a_long_chapter_answers_for_his_part():
    """Without the lists five hard chapters in ten were still thought about until there was no room left to answer in."""
    draft = "\n".join(f"第{number}段，" + "他把匣子合上又打开，数了一遍，" * 10 + "没有人作声。" for number in range(1, 41))
    wrong = {"checker": "facts", "severity": "medium", "transition": "无", "authority_evidence": "旧簿十七册锁在箱里", "message": "匣子早就锁上了"}
    first, second = {**wrong, "evidence_ids": ["P2-S1", "P30-S1"]}, {**wrong, "evidence_ids": ["P30-S1"], "message": "匣子早就锁上了，打不开"}
    result, asked = _audit([{"issues": [first]}, {"issues": [second]}, {"issues": []}, LISTED, {"issues": []}], draft=draft)
    parts = [call["text"] for call in asked if "几个人分着读" in call["text"]]
    assert len(parts) == 3 and all(call["schema"] is SEARCH_SCHEMA for call in asked[:3])
    assert ["第 1 段到第 13 段（P1 到 P13）" in parts[0], "P28 到 P40" in parts[2]] == [True, True]
    before = {text.partition("【这一章几个人分着读】")[0] for text in parts}
    assert len(before) == 1, "the same text for all of them up to the last lines, so the endpoint reads it once"
    assert sum("匣子早就锁上了" in item["message"] for item in result["issues"]) == 1, "two who see one thing have found one thing"
    [merged] = [item for item in result["checkers"] if item["checker"] == "merged"]
    assert merged["status"] == "completed"


def test_short_lines_are_shared_out_by_their_number():
    """Seventy sentences of quick talk are no longer than thirty of description, and every one of them is held against the ledger."""
    talk = "\n".join(f"[P{number}-S1]“多少？”[P{number}-S2]“四十。”[P{number}-S3]他点头。" for number in range(1, 51))
    portions = search_portions(talk)
    assert len(talk) < 2 * SEARCHED_AT_ONCE and len(portions) == 3
    assert portions[0][0] == 1 and portions[-1][1] == 50 and [a[1] + 1 for a in portions[:-1]] == [b[0] for b in portions[1:]]
    assert all((last - first + 1) * 3 <= SENTENCES_AT_ONCE + 3 for first, last in portions)
    told = "\n".join(f"[P{number}-S1]{'他把匣子合上又打开，数了一遍，' * 3}没有人作声。" for number in range(1, 31))
    assert search_portions(told) == [], "one reader is enough for thirty sentences"


def test_a_task_is_asked_for_again_when_the_sentence_that_did_it_is_gone():
    """What was done before still is; but a cut had taken the sentence out, and nobody looked."""
    _last_runs.clear()
    kept = {"contract_status": [{"id": "C1", "status": "done", "evidence_ids": ["P2-S1"]}]}
    _audit([{"issues": []}, kept, {"issues": []}], key="k")
    elsewhere = DRAFT.replace("没有说话。", "没有作声。")
    result, asked = _audit([{"issues": []}], draft=elsewhere, key="k")
    assert not any("修订复核" in call["text"] for call in asked) and result["contract_status"][0]["status"] == "done"
    _last_runs.clear()
    _audit([{"issues": []}, kept, {"issues": []}], key="k")
    gone = DRAFT.replace("宋九从架上抽出另一册，用左手翻开。", "宋九从架上抽出另一册，没有翻开。")
    for verdict, status in (("resolved", "done"), ("partially", "partial"), ("unresolved", "missing")):
        result, asked = _audit([{"results": [{"id": "C1", "status": verdict, "evidence_ids": ["P2-S1"]}]}, {"issues": []}], draft=gone, key="k")
        assert "[C1]（章节任务，上一轮判为写到了，写它的句子这一回改过或者删了）" in asked[0]["text"]
        assert result["contract_status"][0]["status"] == status
        _last_runs["k"] = _last_runs["k"]["earlier"][0]
