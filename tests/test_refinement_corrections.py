"""AI 精修 puts right what a chapter that passes still gets wrong."""
from __future__ import annotations

import asyncio

import pytest

from app.director import refinement
from app.director.context import DirectorContext
from app.review.chapter_edits import ChapterEdit
from app.storage.project_store import ProjectStore

TEXT = "他把白灯挂上桅杆，潮还在涨。\n\n" + "\n\n".join(f"第{number}级台阶上有水，他扶着墙慢慢往下走。" for number in range(9))
RIGHT = TEXT.replace("白灯", "红灯")
WRONG = {
    "severity": "medium", "category": "设定", "message": "涨潮时挂了白灯", "suggestion": "照规矩写", "checker": "world", "issue_id": "lamp",
    "evidence_verified": True, "evidence": [{"id": "P1-S1", "quote": "他把白灯挂上桅杆"}], "authority_evidence": "涨潮挂红灯",
}


def _refine(tmp_path, *, score: int, later: str = "", corrected: str = RIGHT) -> tuple[dict, list[str], list[str]]:
    """``(the book, what was said, the drafts that were read)`` after a refinement of the first of two chapters."""
    store = ProjectStore(tmp_path / "refine.db")
    project = store.create("测试书")
    project["chapters"] = [
        {"id": "c1", "title": "灯", "content": TEXT, "plan": {}}, {"id": "c2", "title": "潮", "content": later, "plan": {}},
    ]
    project["memory"]["plot_threads"] = [{"id": "t", "title": "半张图", "status": "open", "source_chapter_id": "c1", "last_advanced_chapter": 1}]
    project = store.save(project["id"], project, reason="seed")
    task = store.create_director_task(project["id"], {
        "phase": "refinement", "task_type": "refinement", "refinement_targets": ["c1"], "refine_index": 0,
        "config": {"quality_threshold": 85, "max_revision_attempts": 1, "target_words": 300},
    })
    task = store.save_director_task(task["id"], {**task, "status": "running"})
    said, read = [], []

    def note(task, message=None, _level="info"):
        said.append(str(message))
        return task

    async def audit(request):
        read.append(request.draft)
        found = [dict(WRONG)] if "白灯" in request.draft else []
        return {"score": score if found else 100, "verdict": "pass", "issues": found, "local_checks": {"issues": []}, "audit_mode": "full"}

    async def mend(_project, _chapter, text, found, *_spoiled):
        assert [item["issue_id"] for item in found["issues"]] == ["lamp"]
        return ChapterEdit(corrected if text == TEXT else text, int(text == TEXT and corrected != TEXT))

    async def memory(request):
        return {"summary": f"他挂上了{'红' if '红灯' in request.draft else '白'}灯", "warnings": []}

    async def nothing(*_args, **_options):
        return []

    async def silent(*_args, **_options):
        said.append("线索核对")
        return {"threads": []}, []

    refinement.install(ctx := DirectorContext(
        store=store, chapter_audit=audit, chapter_memory=memory, run_structured_completion=silent,
        find_chapter=lambda book, chapter_id: next((index, item) for index, item in enumerate(book["chapters"]) if item["id"] == chapter_id),
        _director_candidate_gate_failures=lambda *_args: [], _save_director_task=note, _quality_debt_index=lambda *_args: -1,
        _remove_quality_debt=lambda *_args: False, _director_repair_memory=nothing, _director_after_audit=lambda *_args: "",
        _director_settle_hooks=lambda *_args: None, _director_generate_prose=None, _director_mend_chapter=mend,
    ))
    asyncio.run(ctx._run_auto_refinement(task, project))
    return store.get(project["id"]), said, read


@pytest.mark.parametrize("score", [92, 86])
def test_a_chapter_that_passes_is_corrected_line_by_line(tmp_path, score):
    """It passed with a white lamp in a rising tide, and stayed as it was because it passed."""
    book, said, read = _refine(tmp_path, score=score)
    assert book["chapters"][0]["content"] == RIGHT and book["chapters"][0]["summary"] == "他挂上了红灯"
    assert read == [TEXT, RIGHT], "only what was changed is read again"
    assert any("第 1 章已过审，又改好了 1 处" in line for line in said)
    assert book["chapters"][0]["authority_state"] == "locked" and book["chapters"][0]["execution"]["issues"] == []


def test_what_cannot_be_put_right_stays_and_is_named(tmp_path):
    book, said, read = _refine(tmp_path, score=92, corrected=TEXT)
    assert book["chapters"][0]["content"] == TEXT and read == [TEXT]
    assert any("改过一次没有改好，已留作提醒（涨潮时挂了白灯" in line for line in said)


def test_threads_of_a_book_that_is_still_being_written_are_left_alone(tmp_path, monkeypatch):
    issues = [{"category": next(iter(refinement.REPAIR_CATEGORIES)), "message": "半张图很久没有下文"}]
    health = refinement.manuscript_health_report
    monkeypatch.setattr(refinement, "manuscript_health_report", lambda book: {**health(book), "memory_integrity_issues": issues})
    asked = []

    async def repair(book, *_args):
        asked.append(len(book["chapters"]))
        return book, {"open": [], "resolved": []}

    monkeypatch.setattr(refinement, "repair_plot_threads", repair)
    monkeypatch.setattr(refinement, "summarize_thread_repair", lambda _report: "线索维修完成")
    _refine(tmp_path, score=92)
    assert asked == [], "the second chapter has no text yet"
    (tmp_path / "whole").mkdir()
    _refine(tmp_path / "whole", score=92, later=RIGHT)
    assert asked == [2]
