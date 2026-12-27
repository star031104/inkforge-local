"""One question kept under two names becomes one; what only looks alike stays two."""
from __future__ import annotations

import asyncio
from copy import deepcopy

from app.director.arc_upkeep import one_row_each
from app.story.same_question import fold_same_questions
from app.story.thread_ledger import open_threads


def _thread(number: int, title: str, **more) -> dict:
    return {
        "id": f"t{number}", "title": title, "status": "progressing", "latest": f"第{number}章提过", "created_chapter_number": number,
        "last_advanced_chapter": number + 5, "last_chapter_id": f"c{number + 5}", "stakeholders": ["许澄"], **more,
    }


def _book() -> dict:
    return {"settings": {}, "chapters": [], "memory": {"plot_threads": [
        _thread(0, "谁拿走了账房的钥匙？", source="author", expected_payoff="说清是谁拿的"),
        _thread(1, "信是谁写的", expected_payoff="说出写信的人"),
        _thread(2, "许澄欠的三贯钱怎么还"),
        _thread(3, "没有落款那封信的来历与去向", expected_payoff="说出是谁写的、后来到了谁手里"),
        _thread(4, "陈娘子为何半夜出门"),
    ]}}


def _model(rows: list[tuple[int, int]], pairs: list[tuple[int, str, str]], calls: list | None = None):
    async def completion(_settings, messages, **more):
        prompt = messages[-1]["content"]
        answer = (
            {"pairs": [{"pair": number, "second_lacks": second, "first_lacks": first} for number, second, first in pairs]}
            if "second_lacks" in prompt else {"rows": [{"n": number, "same": same} for number, same in rows]}
        )
        if calls is not None:
            calls.append(prompt)
        assert "think" not in more, "a list is sorted directly"
        more["validate"](answer)
        return answer, []
    return completion


NO_PAIR = [(2, 0), (3, 0), (4, 0), (5, 0)]


def test_a_question_that_repeats_an_earlier_one_goes_into_it():
    project, calls = _book(), []
    folded = asyncio.run(fold_same_questions(project, _model([(2, 0), (3, 0), (4, 2), (5, 0)], [(1, "后来到了谁手里", "不缺")], calls)))
    assert folded == [("没有落款那封信的来历与去向", "信是谁写的")]
    rows = {row["id"]: row for row in project["memory"]["plot_threads"]}
    assert rows["t3"]["status"] == "closed" and rows["t3"]["merged_into"] == "t1"
    assert (rows["t1"]["latest"], rows["t1"]["last_advanced_chapter"]) == ("第3章提过", 8)
    assert rows["t1"]["expected_payoff"] == "说出写信的人；后来到了谁手里", "what only the copy asked is still to be answered"
    assert len(calls) == 2 and "甲：信是谁写的" in calls[1] and "乙：没有落款那封信的来历与去向" in calls[1]
    assert "要看的是第 2、3、4、5 条" in calls[0], "the author's own question is only there to compare with"


def test_what_each_leaves_unanswered_keeps_them_two():
    project = _book()
    before = deepcopy(project["memory"]["plot_threads"])
    assert asyncio.run(fold_same_questions(project, _model([(2, 0), (3, 0), (4, 0), (5, 3)], [(1, "她出门去了哪里", "三贯钱还了没有")]))) == []
    assert project["memory"]["plot_threads"] == before


def test_the_question_of_the_author_is_never_the_one_that_goes():
    project = _book()
    folded = asyncio.run(fold_same_questions(project, _model([(2, 0), (3, 0), (4, 0), (5, 1)], [(1, "不缺", "不缺")])))
    assert folded == [("陈娘子为何半夜出门", "谁拿走了账房的钥匙？")]
    project["memory"]["plot_threads"][1]["source"] = "author"
    project["memory"].pop("questions_compared")
    assert asyncio.run(fold_same_questions(project, _model([(3, 0), (4, 2)], [(1, "不缺", "不缺")])))[0][1] == "信是谁写的"


def test_two_copies_of_one_question_end_in_the_same_row():
    project = _book()
    asyncio.run(fold_same_questions(project, _model([(2, 0), (3, 2), (4, 3), (5, 4)], [(1, "不缺", "不缺"), (2, "不缺", "不缺"), (3, "不缺", "不缺")])))
    rows = project["memory"]["plot_threads"]
    assert [row.get("merged_into") for row in rows] == [None, None, "t1", "t1", "t1"]


def test_a_question_that_was_looked_at_is_not_looked_at_again():
    project, calls = _book(), []
    asyncio.run(fold_same_questions(project, _model(NO_PAIR, [], calls)))
    asyncio.run(fold_same_questions(project, _model(NO_PAIR, [], calls)))
    assert len(calls) == 1
    project["memory"]["plot_threads"].append(_thread(6, "河堤是谁修的"))
    asyncio.run(fold_same_questions(project, _model([(6, 0)], [], calls)))
    assert len(calls) == 2 and "要看的是第 6 条" in calls[1] and "信是谁写的" in calls[1]


def test_without_an_answer_the_ledger_stays_as_it_was():
    async def broken(*_args, **_more):
        raise RuntimeError("没有回答")

    project = _book()
    before = deepcopy(project)
    assert asyncio.run(one_row_each(project, broken)) is None and project == before


def test_what_is_planned_for_the_copy_follows_it():
    project = _book()
    action = "没有落款那封信的来历与去向：advance + 许澄把信摊在灯下"
    project["chapters"] = [
        {"id": "c9", "content": "写过了。", "plan": {"thread_actions": [action]}},
        {"id": "c10", "content": "", "plan": {"thread_actions": [action]}, "route": {"thread_actions": [action]}},
    ]
    project["planning"] = {"volumes": [{"chapters": [{"thread_actions": [action]}, {"title": "没有安排"}]}]}
    level, message = asyncio.run(one_row_each(project, _model([(2, 0), (3, 0), (4, 2), (5, 0)], [(1, "不缺", "不缺")])))
    assert level == "info" and "“没有落款那封信的来历与去向”并入“信是谁写的”" in message
    now = "信是谁写的：advance + 许澄把信摊在灯下"
    assert project["chapters"][1]["plan"]["thread_actions"] == project["chapters"][1]["route"]["thread_actions"] == [now]
    assert project["planning"]["volumes"][0]["chapters"][0]["thread_actions"] == [now]
    assert project["chapters"][0]["plan"]["thread_actions"] == [action], "what was written stays as it was"
    assert len(open_threads(project["memory"]["plot_threads"])) == 4
