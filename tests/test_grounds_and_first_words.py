"""A conclusion has its ground, a day its reason, and the nights nobody saw a word."""
from __future__ import annotations

import asyncio

import pytest

from app.director.final_fixes import correct_passed_draft
from app.planning.plan_facts import check_plan_facts
from app.planning.reader_tasks import first_told, reader_note, unplaced
from app.review.chapter_edits import UNWRITTEN, ChapterEdit
from app.story.chapter_contract import build_contract
from app.story.matters import render_reckoning, unsaid
from tests.test_chapter_edits import _audit as _read
from tests.test_chapter_edits import _edit, _mend
from tests.test_plan_facts_and_second_look import _audit, _found, _plan, _project

DEBT_DAY = {"date": "六月三十", "event": "廖三来收四十贯赌账"}
SCENES = [
    {"when": "五月初五傍晚", "place": "鱼摊", "want": "拉开豆子", "obstacle": "鱼贩不放手", "choice": "按下手印作保", "outcome": "豆子脱了身"},
    {"when": "五月初五夜", "place": "值房", "want": "静下心来", "obstacle": "手疼得厉害", "choice": "坐着不动", "outcome": "他想明白了一半"},
]


def _dated(count: int = 1, day: str = "定波七年五月初五", **extra) -> dict:
    project = _project(count)
    project["characters"][0] |= {"importance": "main", "aliases": ["宋九"], "name": "孟川"}
    project["characters"].append({"id": "l", "name": "廖三", "role": "放债的", "description": "左耳缺了一块。"})
    project["planning"]["fixed_dates"] = [DEBT_DAY]
    project["chapters"][count]["story_date"] = day
    project["chapters"][count] |= extra
    return project


def _matter(**extra) -> dict:
    return {
        "code": "K1", "what": "每夜到水尺边量潮时，连量十五天", "who": "孟川", "to": "", "due": "定波七年五月十八", "status": "open",
        "progress": "已量第一夜", "count": 1, "date": "定波七年五月初三", "chapter_number": 1, "evidence": "第一夜", **extra,
    }


# -- the first word about a day ----------------------------------------------

def test_the_first_chapter_that_names_a_day_says_whose_day_it_is():
    project = _dated()
    planned = "章末他数着：六月三十，四十贯，还剩五十五天"
    text = first_told(project, 1, planned)
    assert text.startswith("六月三十是什么日子：廖三来收四十贯赌账（") and "书里第一次说到" in text
    assert first_told(project, 1, "他去塘上看水") == "", "a day nobody speaks of needs no word"
    assert first_told(project, 1, planned, "廖三六月三十来收四十贯") == "", "the route tells it already"
    project["planning"]["fixed_dates"] += [{"date": "五月初五", "event": "端午赛船"}, {"date": "定波四年八月十七", "event": "宇字塘决口"}]
    assert first_told(project, 1, "五月初五，他想起定波四年八月十七") == "", "today and long ago are told by the chapter itself"
    project["chapters"][0]["content"] += "到六月三十，这笔账就到期了。"
    assert first_told(project, 1, planned) == ""


def test_it_is_a_task_of_the_contract_and_asked_for_until_told():
    project = _dated()
    chapter = project["chapters"][1]
    explain = first_told(project, 1, "六月三十，四十贯")
    chapter["plan"] = {"scenes": SCENES, "explain": explain}
    assert ("读者要知道", explain) in [(item["kind"], item["text"]) for item in build_contract(chapter)["tasks"]]
    assert unplaced(project, 1, chapter["plan"]) == [explain]
    bare = reader_note(project, 1, chapter, SCENES, 2, "六月三十，四十贯。他在心里数，还剩五十五天。")
    assert explain in bare and "这是最后一场" in bare, "the sum alone does not say who wants it"
    assert reader_note(project, 1, chapter, SCENES, 2, "他欠廖三四十贯赌账，六月三十廖三就来收。") == ""


# -- days nobody wrote about ---------------------------------------------------

def test_nights_that_passed_unseen_and_days_that_fell_due_want_a_word():
    project = _dated()
    project["memory"]["matters"] = [_matter()]
    line, = unsaid(project, 1, {"孟川", "宋九"})
    assert line.startswith("每夜到水尺边量潮时，连量十五天：") and "今天是第 3" in line
    assert "中间隔着的几天正文没有交代，本章要带一句" in render_reckoning(project, 1)
    assert unsaid(project, 1, {"豆子"}) == [], "what others do every night is their business"
    project["chapters"][1]["story_date"] = "定波七年五月初四"
    assert unsaid(project, 1, {"孟川"}) == [], "tonight is still to come"
    project["chapters"][1]["story_date"] = "定波七年五月二十"
    late, = unsaid(project, 1, {"豆子"})
    assert "五月十八已经过了，那天的结果还没有交代" in late
    # Asked for in the chapter before, and not taken.
    project["chapters"][0]["plan"]["owed"] = [late]
    assert unsaid(project, 1, {"孟川"}) == []


def test_nobody_asks_a_third_time_about_the_same_day():
    project = _dated(9, "定波七年六月初一")
    twice = [_matter(), _matter(code="K2")]
    project["memory"]["matters"] = twice
    late, = unsaid(project, 9, {"孟川"})
    for chapters, asked in (((8,), []), ((2,), [late]), ((2, 5), [])):
        for number, chapter in enumerate(project["chapters"][:9]):
            chapter["plan"]["owed"] = [late] if number in chapters else []
        assert unsaid(project, 9, {"孟川"}) == asked, chapters
    # The nights after a chapter that did say something are a new matter.
    project["chapters"][9]["story_date"] = "定波七年五月十二"
    twice[0] |= {"date": "定波七年五月初八", "count": 6, "progress": "第六夜"}
    project["memory"]["matters"] = twice[:1]
    line, = unsaid(project, 9, {"孟川"})
    assert "上一次写到是定波七年五月初八（第 6）" in line and "今天是第 10" in line


def test_the_nights_are_a_task_with_a_scene_of_their_own():
    project = _dated()
    project["memory"]["matters"] = [_matter()]
    chapter = project["chapters"][1]
    owed = unsaid(project, 1, {"孟川"})
    chapter["plan"] = {"scenes": SCENES, "owed": owed}
    assert ("还没有交代", owed[0]) in [(item["kind"], item["text"]) for item in build_contract(chapter)["tasks"]]
    assert unplaced(project, 1, chapter["plan"]) == owed
    placed = [SCENES[0], {**SCENES[1], "want": "照旧去水尺边量潮时", "outcome": "量到第三夜，十五天还差十二天"}]
    assert unplaced(project, 1, {"scenes": placed, "owed": owed}) == []
    assert owed[0] in reader_note(project, 1, chapter, SCENES, 2, "他坐着不动，心里想着要量满十五天的潮时。")
    assert reader_note(project, 1, chapter, SCENES, 2, "水尺边他昨夜又去过，量潮时的竹片添到第二根。") == ""


# -- a conclusion and its ground -----------------------------------------------

def test_a_conclusion_without_a_ground_becomes_a_suspicion():
    project = _dated()
    certain = "他摸到半块木牌，断定原身是被人推下台的"
    plan = _plan(turning_point=certain, scenes=[{**SCENES[0], "outcome": "他从衣襟里摸到半块木牌"}, SCENES[1]])

    def answer(fact: str) -> dict:
        async def completion(_settings, _messages, **_options):
            return {"conflicts": [{
                "code": "turning_point", "quote": certain, "fact": fact, "rewrite": "他摸到半块木牌，对不上另一半，起了疑心：那天台上还有别人",
            }], "figures": []}, []
        return asyncio.run(check_plan_facts(project, 1, plan, completion))

    assert "起了疑心" in answer("他从衣襟里摸到半块木牌")["turning_point"]
    assert answer("钟四娘亲眼看见他掉下去")["turning_point"] == certain, "a ground nobody wrote proves nothing"


# -- mending -------------------------------------------------------------------

def test_a_missing_task_is_put_in_at_one_place():
    audit = _read(contract_report=[{"id": "C1", "kind": "人物心里", "text": "他第一次怕了", "status": "partial"}])
    answer = {"places": [{"n": 1, "ids": ["P1-S2", "P2-S2"]}], "edits": [_edit("P2-S2", "他一声也不吭，手心全是汗。")]}
    mended, asked = _mend(audit, answer)
    assert len(asked) == 1 and "手心全是汗" in mended.draft and UNWRITTEN in asked[0][1]["content"]


@pytest.mark.parametrize(("third", "kept", "left"), [
    (_audit(), "三稿", 0),            # what the first pass broke is mended as well
    (_audit(_found(2)), "二稿", 1),   # or stays as a reminder
])
def test_what_the_first_pass_breaks_is_mended_in_a_second(third, kept, left):
    audits, texts = {"二稿": _audit(_found(2)), "三稿": third}, iter(["二稿", "三稿", "四稿"])
    best = {"draft": "一稿", "audit": _audit(_found(1), _found(3)), "contract": {"passed": True}}

    async def mend(_text, _found):
        return ChapterEdit(next(texts), 1)

    async def read(text):
        return {"draft": text, "audit": audits[text], "contract": {"passed": True}}

    chosen, corrected, remaining = asyncio.run(correct_passed_draft(best, 80, mend=mend, read=read))
    assert chosen["draft"] == kept and len(remaining) == left
    assert {"I1", "I3"} <= {item["issue_id"] for item in corrected} and next(texts) == "四稿", "two passes, no more"
