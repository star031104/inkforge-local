"""What the whole court has seen is not known to four people only."""
from __future__ import annotations

import asyncio

import pytest

from app.planning import open_secret as told
from app.planning.core_facts import bible_rows, hold_what_was_seen
from app.planning.rule_breaks import rule_questions, rules_to_keep
from app.storage.schema.planning import normalize_core_facts
from app.storage.schema.project import ensure_project_defaults
from app.story.core_facts import chapter_core_facts, render_core_facts

FEW = "知道他真的哑了的只有四个人：皇帝自己、太后、老太监冯安、阿蘅。"
WHO = "林听对外一直是阿蘅。她是谁，全书最多让一个人知道。"
SCENE = "正月十五太庙，穆珩不开口，自己抬手逐句比出祭文，百官看着他比完。"
BIBLE = {
    "main_plot": f"腊月初五，顾延之起疑。{SCENE}",
    "ending_state": "太后照旧听政。顾延之把旧档并在一处，仍不知皇帝失声。贺川把旧物收好，不退亲。",
    "major_character_arcs": ["顾延之：疑有人借皇帝的口，仍不知皇帝哑了→疑心转向太后，始终不知皇帝失声。", "贺川：一条条试她→收好旧物，始终没看出皇帝不能说话。"],
    "mystery_answers": [
        {"question": "正月十五太庙念祭文那一关怎么过？", "truth": "穆珩自己抬手比出祭文", "reveal": "林听收声展帛，百官看着", "reveal_chapter": 14},
        {"question": "顾延之会查出什么？", "truth": "他疑心转向太后，仍不知皇帝真哑", "reveal": "旧档摆在案上", "reveal_chapter": 10},
    ],
    "core_facts": [
        {"line": "知道皇帝真哑的只有皇帝、太后、冯安、阿蘅四人", "wrong": "顾延之也知道皇帝真哑", "secret": False},
        {"line": "穆珩到全书最后一页都不能出声说话", "wrong": "穆珩在太庙开口", "secret": False},
    ],
}
AFTER = "心里明白了皇帝开不了口，压下不提"
YES = {
    "secret": "他真的哑了", "sees": "皇帝从头到尾没有出声，用手比完了祭文", "quote": "穆珩不开口，自己抬手逐句比出祭文", "cover": "", "know": told.KNOW,
    "lines": [{"n": 1, "there": told.THERE, "after": AFTER}, {"n": 2, "there": told.THERE, "after": AFTER}, {"n": 3, "there": told.AWAY, "after": ""}],
}


def _project(**extra) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "替声", "narrative": {"target_chapters": 16}, "settings": {"api_base": "https://api.example.com/v1"},
        "characters": [{"id": str(place), "name": name, "role": role} for place, (name, role) in enumerate((("林听", "女官"), ("穆珩", "皇帝"), ("顾延之", "首辅"), ("贺川", "校尉")))],
        "world_entries": [{"title": "规矩", "content": text, "source": "author", "category": "规则"} for text in (FEW, WHO)],
        "planning": {"fixed_dates": [{"date": "永宁六年腊月初一", "event": "故事开始"}, {"date": "来年正月十五", "event": "皇帝太庙念祭文"}], "master": {}, "volumes": []},
        **extra,
    })


def _judge(*answers: dict):
    """A model that answers in this order for the author's sentence about the four, and 不沾边 for any other."""
    asked, left = [], list(answers)

    async def completion(_settings, messages, *, validate, **_options):
        asked.append(messages[1]["content"])
        if FEW not in messages[1]["content"].split("【最后那场大事】")[0]:
            result = {"secret": "她是谁", "sees": told.ELSEWHERE, "know": told.ELSEWHERE, "lines": []}
            validate(result)
            return result, []
        for _turn in range(2):
            try:
                validate(left[0])
                return left.pop(0), []
            except ValueError as exc:
                asked.append(str(exc))
                left.pop(0)
                if not left:
                    raise
        raise ValueError("twice")

    return completion, asked


def test_the_lines_that_leave_somebody_in_the_dark_to_the_last_page_are_found():
    rule = next(rule for rule in rules_to_keep(_project()) if "四个人" in rule.text)
    found = told.closings(bible_rows(BIBLE), rule)
    assert [item.clause for item in found] == ["仍不知皇帝失声", "始终不知皇帝失声", "始终没看出皇帝不能说话"]
    assert "仍不知皇帝哑了→" in found[1].text, "what he does not know in the middle of his way stays"
    everybody = told.closings([("ending_state.1", "ending_state", "知道皇帝真哑的仍只有皇帝、太后、冯安、阿蘅四人。")], rule)
    assert [item.clause for item in everybody] == ["知道皇帝真哑的仍只有皇帝、太后、冯安、阿蘅四人"]
    assert told.closings([("ending_state.1", "ending_state", "贺川仍不知那只碗去了哪里。"), ("main_plot.2", "main_plot", "顾延之仍不知皇帝失声")], rule) == []


def test_whoever_stood_there_knows_it_afterwards():
    completion, asked = _judge(YES)
    project = _project()
    bible, notes = asyncio.run(hold_what_was_seen(project, BIBLE, completion))
    question = next(text for text in asked if text.startswith(f"【作者写明的】{FEW}"))
    assert "穆珩自己抬手比出祭文" in question and "旧档摆在案上" not in question, "chapter ten is not the great scene"
    assert "1. “仍不知皇帝失声”——顾延之把旧档并在一处，仍不知皇帝失声" in question
    assert bible["ending_state"] == f"太后照旧听政。顾延之把旧档并在一处，{AFTER}。贺川把旧物收好，不退亲。"
    assert bible["major_character_arcs"] == [f"顾延之：疑有人借皇帝的口，仍不知皇帝哑了→疑心转向太后，{AFTER}。", BIBLE["major_character_arcs"][1]]
    assert bible["mystery_answers"] == BIBLE["mystery_answers"], "in chapter ten he does not know it yet"
    first, new, last = bible["core_facts"]
    assert first["until"] == 14 and new["from"] == 14 and new["secret"] and last == BIBLE["core_facts"][1]
    assert notes[0].startswith("“他真的哑了”到第 14 章当着众人发生了") and "仍不知皇帝失声" in notes[1]


@pytest.mark.parametrize(("answers", "asks"), [
    ([{**YES, "know": told.IN_THE_DARK, "cover": ""}, YES], "没有人给过别的说法"),
    ([{**YES, "quote": "皇帝当众说自己哑了"}, YES], "quote 要从【最后那场大事】里逐字照抄"),
    ([{**YES, "lines": [{"n": 1, "there": told.THERE, "after": "还是不知道皇帝哑了"}]}, YES], "第 1 条“仍不知皇帝失声”要换成"),
])
def test_an_answer_that_leaves_them_in_the_dark_must_say_what_they_believe(answers, asks):
    completion, asked = _judge(*answers)
    bible, _notes = asyncio.run(hold_what_was_seen(_project(), BIBLE, completion))
    assert any(asks in text for text in asked) and "仍不知皇帝失声" not in bible["ending_state"]


@pytest.mark.parametrize("answer", [
    {**YES, "know": told.ELSEWHERE, "quote": "", "lines": []},
    {**YES, "know": told.IN_THE_DARK, "cover": "林听收声展帛"},
])
def test_what_is_not_seen_there_or_explained_away_stays_with_the_few(answer):
    completion, _asked = _judge(answer)
    bible, notes = asyncio.run(hold_what_was_seen(_project(), BIBLE, completion))
    assert notes == [] and bible["ending_state"] == BIBLE["ending_state"] and bible["core_facts"] == BIBLE["core_facts"]


def test_nobody_answers_and_the_plan_stands():
    async def broken(*_args, **_options):
        raise RuntimeError("no answer")

    bible, notes = asyncio.run(hold_what_was_seen(_project(), BIBLE, broken))
    assert (bible, notes) == (BIBLE, [])
    bare = _project(world_entries=[], book_rules="")
    assert asyncio.run(hold_what_was_seen(bare, BIBLE, broken)) == (BIBLE, [])


def test_the_facts_of_the_book_change_in_that_chapter():
    completion, _asked = _judge(YES)
    project = _project()
    bible, _notes = asyncio.run(hold_what_was_seen(project, BIBLE, completion))
    project["planning"]["master"] = {**bible, "core_facts": normalize_core_facts(bible["core_facts"])}
    whole, before, there, later = (render_core_facts(project, number) for number in (0, 13, 14, 15))
    assert "四人（写反的样子：顾延之也知道皇帝真哑）｜管到第 14 章为止" in whole and "第 14 章才发生，在那以前谁也不能先明白" in whole
    assert "只有皇帝、太后、冯安、阿蘅四人" in before and "在那以前谁也不能先明白" in before
    assert "只有皇帝、太后、冯安、阿蘅四人" not in there + later and "就在这一章当着众人发生" in there
    assert "当着众人发生以后，在场的人心里都明白了" in later and "就在这一章" not in later
    assert not any("心里都明白了" in line for line in chapter_core_facts(project, "顾延之问皇帝", 13)), "the writer of chapter 13 is not told how it ends"
    assert any("心里都明白了" in line for line in chapter_core_facts(project, "顾延之问皇帝", 15))
    assert not any("四人" in line for line in chapter_core_facts(project, "顾延之问皇帝", 15))


def test_the_plan_of_that_chapter_is_not_asked_whether_they_may_see_it():
    completion, _asked = _judge(YES)
    project = _project()
    bible, _notes = asyncio.run(hold_what_was_seen(project, BIBLE, completion))
    beats = [{"number": number, "event": event, "gain": "", "reader_learns": ""} for number, event in ((13, "冯安在廊下告诉顾延之皇帝哑了"), (14, SCENE))]

    async def reader(_settings, messages, *, validate, **_options):
        text = messages[1]["content"]
        rows = [{"n": 1, "told": "冯安在廊下告诉顾延之皇帝哑了", "who": "顾延之"}, {"n": 2, "told": "穆珩不开口，自己抬手逐句比出祭文", "who": "百官"}]
        if FEW not in text:
            rows = [{"n": 1, "told": "", "who": ""}, {"n": 2, "told": "", "who": ""}]
        result = {"secret": "他真的哑了", "rows": rows}
        validate(result)
        return result, []

    only_last = [beats[1]]
    asked_before = asyncio.run(rule_questions({**project, "planning": {**project["planning"], "master": BIBLE}}, only_last, lambda *a, **k: _one(reader, *a, **k)))
    project["planning"]["master"] = bible
    asked_after = asyncio.run(rule_questions(project, only_last, lambda *a, **k: _one(reader, *a, **k)))
    assert [item["code"] for item in asked_before] == ["14.event"] and asked_after == []
    assert [item["code"] for item in asyncio.run(rule_questions(project, beats, reader))] == ["13.event"], "a chapter too early is still asked about"


async def _one(reader, settings, messages, *, validate, **options):
    """The reader of two chapters answers for one: its second row, numbered anew."""
    def check(result):
        rows = [{**result["rows"][1], "n": 1}]
        validate({**result, "rows": rows})
        result["rows"] = rows

    return await reader(settings, messages, validate=check, **options)
