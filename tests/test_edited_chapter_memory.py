"""A chapter edited later on: what is remembered of it, of the chapters behind it, and who settles it again."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

import app.director.service as director_runtime
from app.api import container
from app.review.manuscript_quality import memory_integrity_issues
from app.review.memory_settlement import _apply_director_memory, repair_incomplete_memory
from app.storage.project_store import ProjectStore
from app.story.memory_integrity import memory_outdated
from app.story.temporal_context import chapter_context, invalidate_changed_manuscript


def _prose(number: int) -> str:
    lines = [f"第{number}夜第{i}更，许澄核对纸纹、墨迹和日期，往码头走了{i}步。" for i in range(1, 30)]
    return "\n\n".join([*lines, f"许澄把第{number}把钥匙收进袖里。", f"许澄答应第{number}天还清三贯钱。"])


def _memory(number: int, **more) -> dict:
    return {
        "summary": f"许澄收起第{number}把钥匙。",
        "facts": [
            {"text": f"第{number}把钥匙在许澄袖里", "importance": 4, "evidence": f"许澄把第{number}把钥匙收进袖里"},
            {"text": f"许澄欠三贯钱，第{number}天还清", "importance": 4, "evidence": f"许澄答应第{number}天还清三贯钱"},
        ],
        "scene_settlement": {"closing_state": f"许澄带着第{number}把钥匙出门"}, **more,
    }


def _book(count: int = 3) -> dict:
    project = {
        "chapters": [{"id": f"c{n}", "title": f"第{n}章", "content": _prose(n)} for n in range(1, count + 1)],
        "characters": [{"name": "许澄"}], "memory": {}, "planning": {"volumes": []}, "settings": {},
    }
    for number, chapter in enumerate(project["chapters"], start=1):
        _apply_director_memory(project, chapter, _memory(number))
        chapter["memory_status"] = "committed"
    return project


def _known(project: dict, index: int) -> list[str]:
    return [item["text"] for item in chapter_context(project, index)["memory"]["facts"]]


def _edited(project: dict, index: int, old: str, new: str) -> dict:
    before = deepcopy(project)
    chapter = project["chapters"][index]
    assert old in chapter["content"]
    chapter["content"] = chapter["content"].replace(old, new)
    invalidate_changed_manuscript(before, project)
    return project


def test_an_edit_takes_away_only_what_rested_on_the_sentence_that_is_gone():
    project = _edited(_book(), 0, "许澄把第1把钥匙收进袖里", "许澄把第1把钥匙扔进河里")
    assert [memory_outdated(chapter) for chapter in project["chapters"]] == [True, False, False]
    assert "stale_from_chapter" not in project["memory"]
    assert _known(project, 3) == [
        "许澄欠三贯钱，第1天还清", "第2把钥匙在许澄袖里", "许澄欠三贯钱，第2天还清", "第3把钥匙在许澄袖里", "许澄欠三贯钱，第3天还清",
    ]
    note = next(item for item in memory_integrity_issues(project) if item["category"] == "记忆待更新")
    assert note["chapter_id"] == "c1" and note["severity"] == "low"


def test_marks_and_layout_leave_the_memory_as_it_is():
    project = _edited(_book(), 1, "纸纹、墨迹和日期，往", "纸纹，墨迹和日期——往")
    assert not any(memory_outdated(chapter) for chapter in project["chapters"]) and len(_known(project, 3)) == 6


def test_a_chapter_settled_by_an_old_version_is_known_to_be_edited_too():
    project = _book(2)
    for chapter in project["chapters"]:
        chapter["settlement"].pop("words_hash")
    changed = _edited(deepcopy(project), 0, "三贯钱", "五贯钱")
    assert memory_outdated(changed["chapters"][0]) and not memory_outdated(changed["chapters"][1])
    for chapter in project["chapters"]:
        chapter["settlement"].pop("content_hash")
    changed = _edited(project, 0, "三贯钱", "五贯钱")
    assert memory_outdated(changed["chapters"][0]), "older still: no trace of the text it was taken from, noted when the edit is saved"


def test_settled_again_it_says_the_new_thing_and_the_later_chapters_keep_theirs():
    project = _edited(_book(), 0, "三贯钱", "五贯钱")
    result = _memory(1)
    result["facts"][1] = {"text": "许澄欠五贯钱，第1天还清", "importance": 4, "evidence": "许澄答应第1天还清五贯钱"}
    _apply_director_memory(project, project["chapters"][0], result)
    assert not memory_outdated(project["chapters"][0])
    assert set(_known(project, 3)) == {
        "第1把钥匙在许澄袖里", "许澄欠五贯钱，第1天还清", "第2把钥匙在许澄袖里", "许澄欠三贯钱，第2天还清",
        "第3把钥匙在许澄袖里", "许澄欠三贯钱，第3天还清",
    }


def test_what_a_later_chapter_has_replaced_stays_replaced_however_it_is_worded_now():
    project = _book(2)
    old = next(item for item in project["memory"]["facts"] if item["text"] == "第1把钥匙在许澄袖里")
    _apply_director_memory(project, project["chapters"][1], _memory(2, facts=[
        {"text": "第1把钥匙交给了看门人", "importance": 4, "evidence": "许澄把第2把钥匙收进袖里", "supersedes_id": old["id"]},
    ]))
    _edited(project, 0, "往码头走了3步", "往码头走了四步")
    _apply_director_memory(project, project["chapters"][0], _memory(1, facts=[
        {"text": "第1把钥匙收在许澄袖里", "importance": 4, "evidence": "许澄把第1把钥匙收进袖里"},
    ]))
    assert not [item for item in project["memory"]["facts"] if item.get("active", True) and "第1把钥匙" in item["text"] and "袖" in item["text"]]


def test_a_matter_keeps_the_code_the_later_chapters_go_on_with():
    project = _book(2)
    first, second = project["chapters"]
    first["story_date"], second["story_date"] = "定波七年五月初三", "定波七年五月初八"

    def matter(chapter: int, **raw) -> dict:
        return _memory(chapter, matters=[{"status": "open", "evidence": f"许澄答应第{chapter}天还清三贯钱", **raw}])

    _apply_director_memory(project, first, matter(1, what="还清欠看门人的三贯钱", who="许澄", due="定波七年五月初八"))
    _apply_director_memory(project, second, matter(2, id="K1", what="", status="done", progress="三贯钱还清了"))
    _edited(project, 0, "往码头走了3步", "往码头走了四步")
    _apply_director_memory(project, first, matter(1, what="欠看门人的三贯钱要还清", who="许澄", due="定波七年五月初八"))
    assert [(item["code"], item["chapter_number"], item["status"]) for item in project["memory"]["matters"]] == [("K1", 2, "done"), ("K1", 1, "open")]
    assert project["memory"]["matters"][1]["set_chapter"] == 1, "the day it began stays known"


def test_a_few_stages_cannot_be_filled_in_for_words_that_have_changed():
    project = _book(1)
    chapter = project["chapters"][0]
    _apply_director_memory(project, chapter, {**_memory(1), "failed_stages": ["facts"]})
    assert chapter["settlement"]["content_hash"] == "" and not memory_outdated(chapter)
    _edited(project, 0, "三贯钱", "五贯钱")
    before = deepcopy(project)
    with pytest.raises(ValueError, match="完整重新结算"):
        asyncio.run(repair_incomplete_memory(project, "c1", completion=None))
    assert project == before


# --- the director -------------------------------------------------------------

@pytest.fixture
def written(monkeypatch, tmp_path):
    """Four planned chapters, three of them written and settled; ``settled`` lists every extraction."""
    store = ProjectStore(tmp_path / "edited.db")
    monkeypatch.setattr(container, "store", store)
    monkeypatch.setattr(container, "_launch_director", lambda _task_id: None)
    project = store.create("钥匙")
    project["settings"]["target_words"] = 900
    project["chapters"] = [
        {"id": f"c{n}", "title": f"第{n}章", "content": "", "route": {"goal": f"找到第{n}把钥匙", "ending_hook": "推门走进雨里"}}
        for n in (1, 2, 3, 4)
    ]
    project = store.save(project["id"], project, reason="fixture")
    settled: list[int] = []

    async def plan(body):
        return {"goal": "找到钥匙", "exit_state": "计划里的结尾"}

    async def audit(body):
        return {"score": 95, "verdict": "pass", "requires_review": False, "issues": [], "local_checks": {"score": 100, "verdict": "pass", "issues": []}}

    async def staged(settings, shared, blocks, **_kwargs):
        number = next(n for n in (1, 2, 3, 4) if f"许澄答应第{n}天" in shared)
        settled.append(number)
        return _memory(number, facts=[
            {"text": f"第{number}把钥匙有下落了", "importance": 4, "evidence": f"许澄答应第{number}天"},
        ])

    async def stream(_settings, messages, **kwargs):
        text = "\n".join(str(item["content"]) for item in messages)
        number = next((n for n in (4, 3, 2, 1) if f"第{n}章" in text.split("当前章节与最近正文")[-1]), 1)
        yield _prose(number)
        kwargs["outcome"].observe({"choices": [{"finish_reason": "stop"}]})

    async def replan(project, index, *_args, **_kwargs):
        return project, {"changes": [], "warnings": []}

    monkeypatch.setattr(container, "chapter_plan", plan)
    monkeypatch.setattr(container, "chapter_audit", audit)
    monkeypatch.setattr(director_runtime, "chat_stream", stream)
    monkeypatch.setattr(director_runtime, "_director_candidate_gate_failures", lambda *_a: [])
    monkeypatch.setattr("app.review.memory_service.extract_staged_memory", staged)
    monkeypatch.setattr("app.director.support.rolling_replan", replan)

    def write(until: int) -> dict:
        """The director up to a chapter, the way a paused run goes on."""
        current = store.get(project["id"])
        hidden = current["chapters"][until:]
        current["chapters"] = current["chapters"][:until]
        store.save(project["id"], current, reason="fixture-short")
        first = next((i for i, chapter in enumerate(current["chapters"]) if not chapter["content"]), until)
        task = store.create_director_task(project["id"], {
            "phase": "chapters", "chapter_index": first, "status": "queued", "task_type": "writing",
            "config": {"quality_threshold": 78, "max_revision_attempts": 0, "target_words": 900, "continue_on_quality_debt": True},
        })
        asyncio.run(container._run_auto_director(task["id"]))
        saved = store.get(project["id"])
        saved["chapters"] += hidden
        store.save(project["id"], saved, reason="fixture-whole")
        return store.get_director_task(task["id"])

    write(3)
    settled.clear()
    return store, project["id"], settled, write


def test_the_author_corrects_a_word_and_the_director_reads_that_chapter_again_before_it_writes_on(written):
    store, project_id, settled, write = written
    project = store.get(project_id)
    chapter = project["chapters"][0]
    # What the editor does with a locked chapter somebody types in.
    chapter.update(content=chapter["content"].replace("三贯钱", "五贯钱"), authority_state="candidate", locked_content_hash="", memory_status="stale_after_edit")
    project = store.save(project_id, project, reason="manual-save")
    assert "stale_from_chapter" not in project["memory"]
    task = write(4)
    saved = store.get(project_id)
    assert settled == [1, 4], "only the edited chapter, and before the next one is written"
    first = saved["chapters"][0]
    assert first["authority_state"] == "locked" and first["locked_by"] == "author-edit" and first["memory_status"] == "committed"
    assert not any(memory_outdated(item) for item in saved["chapters"]) and "五贯钱" in first["content"]
    assert any("第 1 章的正文改过" in str(event.get("message")) for event in task["events"]) or "第 1 章" in str(task.get("message", ""))
    assert len({item["text"] for item in saved["memory"]["facts"]}) == 4, "nothing doubled, nothing lost"


def test_chapters_behind_one_that_was_taken_out_are_settled_again_in_order(written):
    store, project_id, settled, write = written
    project = store.get(project_id)
    project["chapters"].pop(0)
    project = store.save(project_id, project, reason="manual-save")
    assert project["memory"]["stale_from_chapter"] == 1
    assert [bool(chapter.get("memory_stale")) for chapter in project["chapters"]] == [True, True, False], "the one without text has nothing to settle"
    write(3)
    saved = store.get(project_id)
    assert settled == [2, 3, 4] and "stale_from_chapter" not in saved["memory"]
    assert not any(chapter.get("memory_stale") for chapter in saved["chapters"])


def test_a_draft_the_author_has_not_accepted_does_not_hold_up_the_ones_behind_it(written):
    store, project_id, settled, write = written
    project = store.get(project_id)
    project["chapters"].insert(0, {"id": "c0", "title": "楔子", "content": _prose(1).replace("第1", "第9"), "route": {}})
    project = store.save(project_id, project, reason="manual-save")
    assert project["memory"]["stale_from_chapter"] == 1
    write(5)
    saved = store.get(project_id)
    assert settled == [1, 2, 3, 4] and "stale_from_chapter" not in saved["memory"]
    assert saved["chapters"][0].get("authority_state") != "locked" and not saved["chapters"][0].get("settlement")
