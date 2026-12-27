"""In a long book more has been noted than a prompt can hold, and what the chapter is about comes first."""
from __future__ import annotations

from app.storage.schema.project import ensure_project_defaults
from app.story.authority_text import render_facts, render_open_notes
from app.story.continuity_state import OF_A_KIND, STATE_LINES, render_continuity_state, render_items
from app.story.matters import open_matters
from app.story.memory import nearness


def _thing(item: str, chapter: int, holder: str = "孟川", **extra) -> dict:
    return {"item": item, "state": "active", "holder": holder, "place": "", "chapter_number": chapter, **extra}


def _book(chapters: int = 23, **memory) -> dict:
    project = ensure_project_defaults({
        "title": "旧牌", "chapters": [{"id": f"c{n}", "title": f"第{n}章", "content": "写成的正文。"} for n in range(1, chapters + 1)],
    })
    project["memory"].update(memory)
    return project


PAGES = [_thing(f"报潮页清页（六月初{n}，照官历抄）", n + 3, "邬书手") for n in range(1, 10)]
LEDGER = [
    _thing("六册抄本（两册新抄）", 11, "廖三"), _thing("半块刻字的木牌", 1), _thing("铜漏", 9, ""), _thing("灯绳", 2, "豆子"),
    *PAGES, *(_thing(f"第{n}样旧东西", 5, "") for n in range(1, 30)), _thing("私记潮簿（新册）", 18),
]
PLAN = "廖三来潮房核抄本，一册一册翻过去，孟川把铜漏挪开，把案子让给他。孟川的私记潮簿不能叫廖三看见。"


def test_the_things_a_chapter_is_about_stand_before_what_is_merely_like_them():
    project = _book(item_events=LEDGER)
    lines = render_items(project, 22, PLAN).splitlines()
    first = "\n".join(lines[:6])
    assert len(lines) == STATE_LINES < len(LEDGER)
    for wanted in ("私记潮簿", "六册抄本", "铜漏", "半块刻字的木牌"):
        assert wanted in first, "named, or in the hands of somebody who is there"
    assert "在谁手里：廖三" in first


def test_of_eleven_pages_like_each_other_two_are_listed_and_the_rest_is_a_line():
    lines = render_items(_book(item_events=LEDGER), 22, PLAN).splitlines()
    assert sum("【报潮页清页（" in line for line in lines) <= OF_A_KIND
    assert "- 【报潮页清页】第10章为止另有 7 件，在邬书手手里" in lines
    few = render_items(_book(item_events=PAGES[:2]), 22).splitlines()
    assert len(few) == 2 and "另有" not in "".join(few)


def test_a_wound_is_never_pushed_out_by_things():
    crushed = {"character": "孟川", "injury": "右手食指中指压断", "state": "healing", "severity": "severe", "chapter_number": 1}
    text = render_continuity_state(_book(item_events=LEDGER, injury_events=[crushed]), 22, PLAN)
    assert text.splitlines()[1].startswith("- 孟川的右手食指中指压断：恢复中（第1章受伤）")
    assert text.count("\n- ") == STATE_LINES + 1


def test_a_rare_word_counts_for_more_than_a_name_the_whole_book_is_full_of():
    plan = "廖三来潮房核抄本，孟川把五册抄本一册一册摆在案上，邬书手在旁边看着。"
    lines = [
        "孟川在潮房案前替邬书手抄报潮页，邬书手叫他把潮房的门关上，孟川抄到天黑才停手，邬书手把页收进潮房的柜子",
        "廖三说八月当面核账，五册抄齐才算数",
        "孟川在潮房门口遇见邬书手，两个人都没有说话",
        "豆子把灯挂上台口",
    ]
    near = nearness(plan, lines)
    assert max(near) == near[1] and min(near) == near[3]
    assert nearness(plan, []) == [] and nearness("", lines) == [0.0] * 4


def _fact(text: str, chapter: int, **extra) -> dict:
    return {"id": text[:8], "text": text, "valid_from_chapter": chapter, "tags": [], "scope": "global", **extra}


def test_what_was_agreed_six_chapters_ago_reaches_the_chapter_it_was_agreed_for():
    agreed = _fact("廖三说八月当面核账，五册抄齐才算数", 9)
    usual = [_fact(f"孟川第{n}日在潮房案前替邬书手抄报潮页，邬书手叫他把门关上，抄到天黑才停手", 22 - n % 8) for n in range(1, 60)]
    project = _book(facts=[agreed, *usual])
    plan = "廖三来潮房核抄本，孟川把五册抄本摆在案上，邬书手在旁边看着。"
    assert render_facts(project, plan, 6000).startswith(f"- 第9章：{agreed['text']}")
    assert render_facts(project, "孟川替邬书手抄报潮页", 6000).startswith("- 第22章：孟川"), "of the same kind the latest"


def test_the_matters_and_the_notes_a_chapter_is_about_come_first():
    def matter(code: str, what: str, chapter: int) -> dict:
        return {"id": code, "code": code, "what": what, "who": "孟川", "to": "", "status": "open", "chapter_number": chapter}

    books = "廖三要看五册抄本"
    project = _book(
        matters=[matter("K1", books, 17), *(matter(f"K{n}", f"答应邬书手第{n}张报潮页抄完就交", 21) for n in range(2, 40))],
        continuity_notes=[{"text": "五册抄本里有两册廖三还没有核过"}, *({"text": f"孟川替邬书手抄的第{n}张报潮页还没有交"} for n in range(30))],
    )
    focus = "廖三来核五册抄本，孟川和邬书手都在潮房"
    assert open_matters(project, 21, focus)[0]["what"] == books
    assert render_open_notes(project, focus).startswith("- 五册抄本里有两册廖三还没有核过")
