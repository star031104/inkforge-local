"""The careful reading kept for the key chapters: who gets it, what the others do without, and what the whole book keeps."""
from __future__ import annotations

import asyncio

import pytest

from app.api import container
from app.core.effort import chapter_effort, plain_chapter
from app.llm import structured_output
from app.planning.rolling_replan import REPLAN_SYSTEM
from app.review.literary_review import SYSTEM as LITERARY_SYSTEM
from app.review.volume_review import VOLUME_REVIEW_PROMPT
from app.storage.project_store import ProjectStore
from app.writing.candidate_selection import read_plainly
from app.writing.craft_settings import craft_setting
from tests.test_round3_runtime_director import BODY, _install_fakes, _start, _three_chapter_project

DEEPSEEK = {"base_url": "https://api.deepseek.com", "model": "deepseek-v4-flash"}


@pytest.fixture()
def store(monkeypatch, tmp_path):
    store = ProjectStore(tmp_path / "effort.db")
    monkeypatch.setattr(container, "store", store)
    monkeypatch.setattr(container, "_launch_director", lambda _task_id: None)
    return store


def test_every_chapter_is_read_with_care_unless_the_author_says_otherwise():
    assert craft_setting({}, "thorough_chapters") == "all"
    assert craft_setting({"settings": {"thorough_chapters": "KEY "}}, "thorough_chapters") == "key"
    assert craft_setting({"settings": {"thorough_chapters": "bogus"}}, "thorough_chapters") == "all"


def test_a_plain_chapter_is_read_once_and_no_check_reasons_first():
    project = {"settings": {**DEEPSEEK, "critic_budget": "auto"}}
    check, plan = structured_output.CHECK, structured_output.PLAN
    with chapter_effort(True):
        assert craft_setting(project, "critic_budget") == "light"
        assert not structured_output.reasons_first(DEEPSEEK, check) and structured_output.reasons_first(DEEPSEEK, plan)
        assert craft_setting(project, "critic_budget", {"critic_budget": "full"}) == "full", "what is asked for one run counts"
        with chapter_effort(False):
            assert craft_setting(project, "critic_budget") == "auto" and structured_output.reasons_first(DEEPSEEK, check)
        assert plain_chapter()
    assert craft_setting(project, "critic_budget") == "auto" and structured_output.reasons_first(DEEPSEEK, check)
    assert not structured_output.reasons_first({**DEEPSEEK, "think_checks": False}, check)


def test_the_opening_the_climax_and_the_end_are_read_with_care():
    chapters = [{"id": f"c{number}", "title": "夜路", "route": {"goal": "走到渡口"}} for number in range(1, 7)]
    chapters[3]["route"]["stage"] = "卷末高潮"
    project = {"settings": {"thorough_chapters": "key"}, "chapters": chapters}
    assert [read_plainly(project, chapter, index) for index, chapter in enumerate(chapters)] == [False, True, True, False, True, False]
    project["settings"] = {}
    assert not any(read_plainly(project, chapter, index) for index, chapter in enumerate(chapters))


def test_whoever_opens_a_chapter_by_hand_has_it_read_the_same_way():
    chapters = [{"id": f"c{number}", "title": "夜路", "route": {}} for number in range(1, 6)]
    project = {"id": "p", "settings": {"thorough_chapters": "key"}, "chapters": chapters}
    with chapter_effort(False):
        container.find_chapter(project, "c2")
        assert plain_chapter()
        container.find_chapter(project, "c1")
        assert not plain_chapter()
        container.find_chapter(project, "c3")
    assert not plain_chapter(), "and nothing of it is left behind"


def test_a_run_reads_the_key_chapters_with_care_and_whatever_is_done_for_the_book(monkeypatch, store):
    project = _three_chapter_project(store)
    project["settings"].update(dialogue_rehearsal="off", thorough_chapters="key", literary_review=True)
    project = store.save(project["id"], project, reason="settings")
    audited: dict[str, bool] = {}
    for_the_book: dict[str, bool] = {}

    async def structured(settings, messages, **kwargs):
        if messages[0]["content"].startswith((LITERARY_SYSTEM[:20], REPLAN_SYSTEM[:20], VOLUME_REVIEW_PROMPT[:20])):
            for_the_book[messages[0]["content"][:20]] = for_the_book.get(messages[0]["content"][:20], False) or plain_chapter()
        return {"rewrites": []}, []

    _install_fakes(monkeypatch, lambda: "灯芯爆了一下。" + BODY + "她推门走进雨里。", structured)

    async def audit(body):
        audited[body.chapter_id] = plain_chapter()
        return {"score": 96, "verdict": "pass", "requires_review": False, "issues": [], "revision_brief": "", "hook_status": []}

    monkeypatch.setattr(container, "chapter_audit", audit)
    task_id = _start(store, project)
    asyncio.run(container._run_auto_director(task_id))

    assert store.get_director_task(task_id)["status"] == "completed"
    chapters = store.get(project["id"])["chapters"]
    assert [audited[chapter["id"]] for chapter in chapters] == [
        read_plainly(project, chapter, index) for index, chapter in enumerate(chapters)
    ]
    assert audited[chapters[0]["id"]] is False and True in audited.values()
    assert len(for_the_book) == 3 and not any(for_the_book.values()), "the note on it, the routes ahead and the whole volume"
