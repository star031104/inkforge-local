"""A page that is unfolded again has the same words on it, and the same ones missing."""
from __future__ import annotations

import pytest

from app.review.focused_critics import _recalls_to_check
from app.story.on_paper import as_it_was_written, paper_lines, places, read_off, written_otherwise
from app.story.recalls import render_recalls
from app.writing.context_builder import build_prompt

FOUND = (
    "沈渡把烧剩的药方摊在灯下。药方剩了半边，九味药，六味齐全，三味只剩偏旁。\n"
    "他一行一行抄。抄到第三行，笔停了——只剩一个“艹”字头，下面烧没了。\n"
    "纸角印着“济安堂”三个字。顾霜端着茶进来，问他吃过没有。"
)
QUIET = "山门外落了一夜雪。沈渡去井边打水，顾霜在廊下补衣裳，谁也没有提那件事。"
LATER = "沈渡把药方铺平，念给掌柜听。念到第三行，他念得很顺：“茯苓三钱。”掌柜点点头，去开抽屉。"
PLAN = {"goal": "沈渡拿烧剩的药方去济安堂对药", "hard_facts": ["药方烧剩半边，九味药六味齐全、三味只剩偏旁"], "scenes": []}


def _project(*pages: str, plan: dict | None = None) -> dict:
    return {
        "id": "p", "title": "山门", "characters": [{"name": "沈渡", "importance": "main"}, {"name": "顾霜"}], "settings": {"target_words": 1200},
        "chapters": [
            {"id": f"c{number}", "title": str(number), "content": text, "story_date": "三月初" + "一二三四五六七八九"[number - 1], "plan": {}} for number, text in enumerate(pages, start=1)
        ] + [{"id": "now", "title": "今", "content": "", "story_date": "三月初十", "plan": plan or PLAN}],
    }


def test_whoever_takes_the_paper_out_again_gets_what_was_read_off_it():
    note = as_it_was_written(_project(FOUND, *[QUIET] * 6), 7, paper_lines(PLAN))
    assert note.startswith("- 三月初一那一章写的：") and "抄到第三行，笔停了——只剩一个“艹”字头，下面烧没了。" in note
    assert "九味药，六味齐全" in note and "济安堂" in note and "端着茶" not in note and "雪" not in note


@pytest.mark.parametrize("pages, lines, shown", [
    ([FOUND, *[QUIET] * 6], ["沈渡去井边打水，九味药六味齐全、三味只剩偏旁"], ()),                    # no paper in it
    ([FOUND, *[QUIET] * 6], paper_lines(PLAN), (1,)),                                           # the chapter lies open anyway
    ([QUIET] * 7, paper_lines(PLAN), ()),
    (["药方烧剩半边，九味药六味齐全、三味只剩偏旁，沈渡收进怀里。", *[QUIET] * 6], paper_lines(PLAN), ()),  # nobody read a word of it there
    ([FOUND, *[QUIET] * 6], ["顾霜写了一封信给师父"], ()),                                           # another paper
])
def test_nothing_is_shown_that_does_not_belong_to_it(pages, lines, shown):
    assert as_it_was_written(_project(*pages), 7, lines, shown) == ""


def test_the_writer_has_it_before_him():
    project = _project(FOUND, *[QUIET] * 6)
    sent = "\n".join(str(message["content"]) for message in build_prompt(project, {"chapter_id": "now", "mode": "instruction", "instruction": "写这一章"}).messages)
    assert "要比前面多认出一个字，就写明是怎么认出来的" in sent and "只剩一个“艹”字头" in sent


def test_a_line_that_is_counted_out_is_held_against_the_same_line_of_before():
    assert places("念到第三行，又翻过第十二页，到了第三天") == {"第三行", "第十二页"}
    note = render_recalls(_project(FOUND, QUIET), 2, LATER)
    ((unit, passages),) = _recalls_to_check({"recalls": note}).values()
    assert unit == "P1-S2" and "只剩一个“艹”字头" in passages[0]
    assert render_recalls(_project(FOUND, QUIET), 2, LATER.replace("第三行", "第七行")) == "", "a line nobody has read before"


def test_a_word_belongs_to_the_line_named_last_before_it():
    several = "第九行全，第十行全，第十一行缺了半个字，她念出前头一个“孙”。"
    assert [read_off(several, place) for place in ("第九行", "第十行", "第十一行")] == ["", "", "孙"]
    assert read_off("“第十一行有，剔了。”", "第十一行") == "" and read_off("“第九行那个李阿六，是你兄弟不是？”", "第九行") == "李阿六"
    assert read_off("“第三行，赵大柱。”第三结。", "第三行") == "赵大柱"
    assert read_off("“第三行，李阿……”他停住，“这行是李阿什么，末一个字看不清。”", "第三行") == "李阿"
    assert not written_otherwise([several, "“第九行那个李阿六，是你兄弟不是？”她又往下看。“第十一行有，剔了。”"])
