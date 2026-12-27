"""One question kept under two names becomes one; what only looks alike stays two."""
from __future__ import annotations

import asyncio
from copy import deepcopy

from app.director.arc_upkeep import one_row_each
from app.story.same_question import NEXT, ONE, TWO, fold_same_questions
from app.story.memory import render_thread_agenda, select_thread_agenda
from app.story.thread_ledger import lasting_title, open_threads, still_wanted

CLOUD = {"base_url": "https://api.example.com/v1"}
WHO, LETTER, DEBT, PAGES, NIGHT = "谁拿走了账房的钥匙？", "信是谁写的", "许澄欠的三贯钱怎么还", "没有落款那封信的来历与去向", "陈娘子为何半夜出门"


def _thread(number: int, title: str, **more) -> dict:
    return {
        "id": f"t{number}", "title": title, "status": "progressing", "latest": "", "created_chapter_number": number,
        "last_advanced_chapter": number + 5, "last_chapter_id": f"c{number + 5}", "stakeholders": ["许澄"], **more,
    }


def _book(settings: dict | None = None) -> dict:
    return {"settings": settings or {}, "chapters": [], "characters": [{"name": "许澄", "aliases": ["阿澄"]}, {"name": "陈娘子"}], "memory": {"plot_threads": [
        _thread(0, WHO, source="author", expected_payoff="说清是谁拿的"),
        _thread(1, LETTER, expected_payoff="说出那封没有落款的信是谁写的。"),
        _thread(2, DEBT, latest="阿澄还了一贯，许澄还差两贯"),
        _thread(3, PAGES, expected_payoff="说出信是谁写的、后来到了谁手里", latest="信封拆开了，里面是空的"),
        _thread(4, NIGHT),
    ]}}


def _model(*readings: dict[tuple[str, str], str] | None, calls: list | None = None):
    """Each reading by the titles of the pair; ``None`` for one that does not come, 两件事 for a pair it does not name."""
    left = list(readings)

    async def completion(_settings, messages, **more):
        prompt, said = messages[-1]["content"], left.pop(0)
        if calls is not None:
            calls.append(prompt)
        assert "think" not in more, "two things beside each other are told apart directly"
        if said is None:
            raise RuntimeError("没有回答")
        rows = [part.splitlines() for part in prompt.split("\n第 ")[1:]]
        answer = {"pairs": [{
            "pair": number, "first": "", "second": "",
            "kind": next((kind for (one, other), kind in said.items() if one in row[1] and other in row[2]), TWO),
        } for number, row in enumerate(rows, start=1)]}
        more["validate"](answer)
        return answer, []
    return completion


def _folded(project: dict, *readings, calls: list | None = None) -> list[tuple[str, str]]:
    return asyncio.run(fold_same_questions(project, _model(*readings, calls=calls)))


def test_a_question_that_is_kept_twice_goes_into_the_earlier_one():
    project, calls = _book(), []
    assert _folded(project, {(LETTER, PAGES): ONE}, calls=calls) == [(PAGES, LETTER)]
    rows = {row["id"]: row for row in project["memory"]["plot_threads"]}
    assert rows["t3"]["status"] == "closed" and rows["t3"]["merged_into"] == "t1"
    assert (rows["t1"]["latest"], rows["t1"]["last_advanced_chapter"]) == ("信封拆开了，里面是空的", 8)
    assert rows["t1"]["expected_payoff"] == "说出那封没有落款的信是谁写的；说出信是谁写的、后来到了谁手里", "what the copy asked is still to be answered"
    assert len(calls) == 1 and NIGHT not in calls[0] and WHO not in calls[0], "only what is near each other is asked about"


def test_what_waits_for_answers_of_its_own_stays_two_and_is_not_asked_again():
    project, calls = _book(), []
    before = deepcopy(project["memory"]["plot_threads"])
    assert _folded(project, {(LETTER, PAGES): NEXT}, calls=calls) == [] and project["memory"]["plot_threads"] == before
    assert project["memory"]["questions_told_apart"] == [["t1", "t3"]]
    assert _folded(project, calls=calls) == [] and len(calls) == 1
    project["memory"]["plot_threads"].append(_thread(6, "那封信后来到了谁手里"))
    assert _folded(project, {(PAGES, "那封信后来到了谁手里"): ONE}, calls=calls) == [("那封信后来到了谁手里", PAGES)]
    assert f"甲：{LETTER}（要答上：说出那封没有落款的信是谁写的。）" not in calls[1].split("第 1 对")[1].split("第 2 对")[0], "the new question is what is asked about"


def test_two_of_three_have_to_agree():
    one, two = {(LETTER, PAGES): ONE}, {}
    assert _folded(_book(CLOUD), one, two, one) == [(PAGES, LETTER)]
    assert _folded(_book(CLOUD), two, one, two) == []
    assert _folded(_book(CLOUD), one, None, one) == [(PAGES, LETTER)], "one that does not answer has no vote"
    unsure = _book(CLOUD)
    assert _folded(unsure, one, None, None) == [] and unsure["memory"]["questions_told_apart"] == [], "asked again another time"


def test_the_question_of_the_author_is_never_the_one_that_goes():
    project = _book()
    project["memory"]["plot_threads"][3]["source"] = "author"
    assert _folded(project, {(LETTER, PAGES): ONE}) == [(LETTER, PAGES)], "however late he asked it"
    both = _book()
    both["memory"]["plot_threads"][1]["source"] = both["memory"]["plot_threads"][3]["source"] = "author"
    assert _folded(both) == [], "two of his are his affair"


def test_three_copies_of_one_question_end_in_the_same_row():
    project = _book()
    project["memory"]["plot_threads"].append(_thread(6, "那封信后来到了谁手里"))
    _folded(project, {(LETTER, PAGES): ONE, (PAGES, "那封信后来到了谁手里"): ONE})
    rows = project["memory"]["plot_threads"]
    assert [row.get("merged_into") for row in rows] == [None, None, None, "t1", None, "t3"]
    assert len(open_threads(rows)) == 4 and "那封信后来到了谁手里" in rows[1]["expected_payoff"]


def test_the_model_is_told_who_is_one_and_the_same():
    calls = []
    project = _book()
    project["memory"]["plot_threads"].append(_thread(6, "阿澄那三贯钱要还到哪一天"))
    _folded(project, {}, calls=calls)
    assert "许澄、阿澄是同一个人。" in calls[0] and "陈娘子" not in calls[0].split("\n第 1 对")[0]


def test_without_an_answer_the_ledger_stays_as_it_was():
    project = _book()
    before = deepcopy(project["memory"]["plot_threads"])
    assert asyncio.run(one_row_each(project, _model(None))) is None and project["memory"]["plot_threads"] == before


def test_what_is_planned_for_the_copy_follows_it():
    project = _book()
    action = f"{PAGES}：advance + 许澄把信摊在灯下"
    project["chapters"] = [
        {"id": "c9", "content": "写过了。", "plan": {"thread_actions": [action]}},
        {"id": "c10", "content": "", "plan": {"thread_actions": [action]}, "route": {"thread_actions": [action]}},
    ]
    project["planning"] = {"volumes": [{"chapters": [{"thread_actions": [action]}, {"title": "没有安排"}]}]}
    level, message = asyncio.run(one_row_each(project, _model({(LETTER, PAGES): ONE})))
    assert level == "info" and f"“{PAGES}”并入“{LETTER}”" in message
    now = f"{LETTER}：advance + 许澄把信摊在灯下"
    assert project["chapters"][1]["plan"]["thread_actions"] == project["chapters"][1]["route"]["thread_actions"] == [now]
    assert project["planning"]["volumes"][0]["chapters"][0]["thread_actions"] == [now]
    assert project["chapters"][0]["plan"]["thread_actions"] == [action], "what was written stays as it was"
    assert len(open_threads(project["memory"]["plot_threads"])) == 4


def test_a_question_does_not_keep_the_evening_it_was_asked_on():
    assert lasting_title("老周为何准许澄明晚自己守门？") == "老周为何准许澄自己守门？"
    assert lasting_title("明日的大典谁主祭？") == "大典谁主祭？" and lasting_title("昨夜谁进了库房") == "谁进了库房"
    for lasting in ("怎样证明日子写错了", "他聪明天生还是学来的", "如今天下谁做主", "三月初五谁来过"):
        assert lasting_title(lasting) == lasting
    project = _book()
    project["memory"]["plot_threads"][1]["title"] = "昨夜那封信是谁写的"
    assert _folded(project, {("昨夜那封信是谁写的", PAGES): ONE}) == [(PAGES, "那封信是谁写的")]


def test_a_day_that_has_come_and_gone_has_settled_what_was_asked_of_it():
    days = ["三月初一", "三月初五", "三月初十", "四月十三", "四月十四"]
    thread = {**_thread(2, DEBT), "id": "debt", "last_advanced_chapter": 4, "expected_payoff": "许澄能否按月还清，三月初十头一笔是否过关；四月十三收账时三贯能否了结"}
    project = {**_book(), "chapters": [{"id": f"c{number}", "story_date": day, "content": "正文"} for number, day in enumerate(days, start=1)]}
    project["memory"]["plot_threads"] = [thread]
    assert still_wanted(project, thread, 2) == thread["expected_payoff"], "the day itself has still to decide it"
    assert still_wanted(project, thread, 3) == "许澄能否按月还清，四月十三收账时三贯能否了结"
    assert still_wanted(project, thread, 4) == "许澄能否按月还清"
    agenda = render_thread_agenda(select_thread_agenda(project, "许澄还账", 4, required=[thread]))
    assert "预期回收：许澄能否按月还清" in agenda and "头一笔" not in agenda and thread["expected_payoff"].endswith("能否了结"), "the ledger itself is left alone"
    for lasting in ("三月初五那夜是谁开的门", "三月初五起逐日记账能否不断", "二月初二的约是否算数", "三月初五是否过关"):
        assert still_wanted(project, {**thread, "expected_payoff": lasting}, 4) == lasting, lasting
