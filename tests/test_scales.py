"""One table for what an incense stick, a mile and a day's work come to."""
from __future__ import annotations

import asyncio

import pytest

from app.planning.model import planning_constraints
from app.planning.opening import author_block
from app.planning.scales import _said, settle_scales
from app.story.authority_text import render_lore
from app.story.scales import SOURCE, render_scales

SPEC = "计时靠铜漏和线香。官颁潮历写着八月十八大潮未时三刻到，真正的大潮会早来一个多时辰。宋九欠赌坊四十贯。"
TABLE = {"scales": [
    {"what": "一炷线香", "is": "烧两刻"},
    {"what": "潮每天往后推", "is": "三刻"},
    {"what": "官历比实际晚", "is": "五月初三晚两刻，往后每十五天多晚一刻，八月十八晚九刻"},
    {"what": "一贯", "is": "一千文"},
]}


def _project(**extra) -> dict:
    return {"settings": {}, "production_spec": SPEC, "world_entries": [], "planning": {"volumes": []}, "chapters": [], **extra}


def _settle(project: dict, *answers: dict):
    asked: list[str] = []

    async def completion(_settings, messages, *, validate, **_options):
        asked.append(messages[-1]["content"])
        for number, answer in enumerate(answers):
            try:
                validate(answer)
                return answer, []
            except ValueError:
                if number + 1 == len(answers):
                    raise
        raise AssertionError("no answer left")

    entry, notes = asyncio.run(settle_scales(project, completion))
    return entry, notes, asked


def test_the_table_is_one_hard_world_entry_that_every_step_reads():
    project = _project(planning={"volumes": [], "fixed_dates": [{"date": "定波七年八月十八", "event": "祭潮大典"}]})
    entry, notes, asked = _settle(project, TABLE)
    assert "官颁潮历写着八月十八" in asked[0] and "定波七年八月十八：祭潮大典" in asked[0]
    assert (entry["source"], entry["canon"], entry["constant"], entry["keys"]) == (SOURCE, "hard", True, [])
    assert entry["content"].startswith("一个时辰：八刻；一炷线香：烧两刻；潮每天往后推：三刻")
    assert "不能张口就说出来" in entry["content"] and "写进世界书" in notes[0]
    settled = {**project, "world_entries": [entry]}
    for text in (author_block(settled, SPEC), planning_constraints(settled), render_lore(settled, "线香", 0, 2000)):
        assert "一炷线香：烧两刻" in text
    assert render_scales({"world_entries": [{**entry, "enabled": False}]}) == ""


def test_the_table_is_asked_for_only_once():
    entry, _notes, _asked = _settle(_project(), TABLE)
    again, notes, asked = _settle({**_project(), "world_entries": [entry]}, TABLE)
    assert again is None and notes == [] and asked == []


def test_an_open_figure_is_asked_for_once_more():
    open_one = {"scales": [{"what": "一炷线香", "is": "烧约两刻"}, *TABLE["scales"][1:]]}
    entry, _notes, _asked = _settle(_project(), open_one, TABLE)
    assert "烧两刻" in entry["content"]
    entry, _notes, _asked = _settle(_project(), open_one, open_one)
    assert "烧约两刻" in entry["content"], "one open line is no reason to have no table"
    stretch = {"scales": [*TABLE["scales"][:2], {"what": "练成一套拳", "is": "从五月初三到八月十八，一百零三天"}]}
    assert "一百零三天" in _settle(_project(), stretch)[0]["content"], "the first answer is taken"


@pytest.mark.parametrize("answer", [
    {"scales": TABLE["scales"][:2]}, {"scales": [{"what": f"第{n}样", "is": "看情况"} for n in range(5)]}, {"scales": "没有"},
])
def test_without_a_usable_table_the_book_goes_on(answer):
    entry, notes, _asked = _settle(_project(), answer)
    assert entry is None and "继续" in notes[0]


def test_a_book_that_needs_none_says_so():
    entry, notes, _asked = _settle(_project(production_spec="两个人在同一间办公室里相爱。"), {"scales": []})
    assert entry is None and "用不上" in notes[0]


def test_a_book_in_progress_keeps_what_it_has_said():
    route = {"number": 3, "goal": "每夜烧完一炷香记一道刻痕，三夜三道", "must_keep": ["四十贯"]}
    planned = _project(planning={"volumes": [{"beats": [{"number": 2, "event": "潮每日往后推三刻"}], "chapters": [route]}]})
    assert _said(planned).splitlines() == ["- 第2章：潮每日往后推三刻", "- 第3章：每夜烧完一炷香记一道刻痕，三夜三道"]
    written = {**planned, "chapters": [{"content": "他点上香。一炷香烧完，正好两刻。他欠四十贯。"}]}
    assert _said(written) == "- 第1章：一炷香烧完，正好两刻", "the text goes before the plan"
