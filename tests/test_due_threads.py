"""A mystery the outline has a chapter for is due in that chapter, not when its window says so."""
from __future__ import annotations

import pytest

from app.review.manuscript_quality import memory_integrity_issues
from app.review.memory_settlement import _apply_director_memory
from app.storage.schema.project import ensure_project_defaults
from app.story.memory import render_thread_agenda, select_thread_agenda, thread_lifecycle

ASKED = "是谁把陈默推下望楼？"


def _book(written: int, reveal: int = 26, **thread) -> dict:
    project = ensure_project_defaults({
        "id": "p", "title": "书", "narrative": {"target_chapters": 30},
        "chapters": [{"id": f"c{number}", "title": f"章{number}", "content": f"第{number}章正文。" * 30} for number in range(1, written + 1)],
    })
    project["memory"]["plot_threads"] = [{
        "id": "t", "title": ASKED, "status": "progressing", "tier": "main", "target_window": "slow", "expected_payoff": ASKED,
        "created_chapter_number": 1, "last_advanced_chapter": 15, "stakeholders": ["陈默"], **thread,
    }]
    project["planning"]["master"] = {"mystery_answers": [{"question": "是谁把陈默推下望楼", "truth": "仓吏", "reveal_chapter": reveal}]} if reveal else {}
    return project


@pytest.mark.parametrize("chapter, action", [(17, "hold_or_advance"), (25, "hold_or_advance"), (26, "eligible_resolve"), (27, "must_advance")])
def test_the_chapter_the_outline_names_decides_when_a_question_is_due(chapter, action):
    project = _book(chapter - 1)
    thread = project["memory"]["plot_threads"][0]
    assert thread_lifecycle(project, thread, chapter - 1)["action"] == action
    offered = "优先考虑" in render_thread_agenda(select_thread_agenda(project, ASKED, chapter - 1), planning=True)
    assert offered == (chapter >= 26)


def test_without_a_chapter_the_window_decides_as_before():
    project = _book(16, reveal=0)
    assert thread_lifecycle(project, project["memory"]["plot_threads"][0], 16)["action"] == "eligible_resolve"


def test_putting_off_a_question_ends_with_its_chapter_unless_the_author_did_it():
    late = _book(27, status="deferred")
    assert "定在第 26 章说破" in memory_integrity_issues(late)[0]["message"]
    assert not memory_integrity_issues(_book(27, status="deferred", deferred_reason="作者决定延后"))
    assert not memory_integrity_issues(_book(20, status="deferred"))


@pytest.mark.parametrize("number, status", [(20, "progressing"), (26, "closed")])
def test_half_an_answer_does_not_close_the_question(number, status):
    project = _book(number)
    chapter = project["chapters"][number - 1]
    chapter["content"] = "仓吏的靴子留在楼梯上，陈默认出了它。" * 10
    _apply_director_memory(project, chapter, {"summary": "他认出了靴子。", "plot_threads": [{
        "thread_id": "t", "title": ASKED, "status": "closed", "latest": "认出靴子", "payoff": "是仓吏", "evidence": "仓吏的靴子留在楼梯上，陈默认出了它",
    }]})
    assert project["memory"]["plot_threads"][0]["status"] == status
