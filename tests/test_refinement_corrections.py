"""AI 精修 puts right what a chapter that passes still gets wrong."""
from __future__ import annotations

import asyncio

import pytest

from app.director import refinement
from app.director.context import DirectorContext
from app.director.final_fixes import CUTTING, MENDING, READING, WEIGHING
from app.review.chapter_edits import ChapterEdit
from app.review.next_chapter import CATEGORY
from app.review.tightening import Tighter
from app.review.weighing import Weighed
from app.storage.project_store import ProjectStore

TEXT = "他把白灯挂上桅杆，潮还在涨。\n\n" + "\n\n".join(f"第{number}级台阶上有水，他扶着墙慢慢往下走。" for number in range(9))
RIGHT = TEXT.replace("白灯", "红灯")
WRONG = {
    "severity": "medium", "category": "设定", "message": "涨潮时挂了白灯", "suggestion": "照规矩写", "checker": "world", "issue_id": "lamp",
    "evidence_verified": True, "evidence": [{"id": "P1-S1", "quote": "他把白灯挂上桅杆"}], "authority_evidence": "涨潮挂红灯",
}


def _refine(
    tmp_path, *, score: int, later: str = "", corrected: str = RIGHT, both: bool = False, reader=None, cut=None, judge=None, line="",
) -> tuple[dict, list[str], list[str]]:
    """``(the book, what was said, the drafts that were read)`` after a refinement of the first of two chapters, or of both."""
    store = ProjectStore(tmp_path / "refine.db")
    project = store.create("测试书")
    project["chapters"] = [
        {"id": "c1", "title": "灯", "content": TEXT, "plan": {}}, {"id": "c2", "title": "潮", "content": later, "plan": {}},
    ]
    project["memory"]["plot_threads"] = [{"id": "t", "title": "半张图", "status": "open", "source_chapter_id": "c1", "last_advanced_chapter": 1}]
    project = store.save(project["id"], project, reason="seed")
    task = store.create_director_task(project["id"], {
        "phase": "refinement", "task_type": "refinement", "refinement_targets": ["c1", "c2"] if both else ["c1"], "refine_index": 0,
        "config": {"quality_threshold": 85, "max_revision_attempts": 1, "target_words": 300},
    })
    task = store.save_director_task(task["id"], {**task, "status": "running"})
    said, read = [], []

    def note(task, message=None, _level="info"):
        said.append(str(message or task.get("message", "")))
        return task

    async def audit(request):
        read.append(request.draft)
        lines = [f"P{number}-S1" for number, line in enumerate(request.draft.split("\n\n"), start=1) if "白灯" in line]
        found = [{**WRONG, "evidence": [{"id": lines[0], "quote": "白灯"}]}] if lines else []
        return {"score": score if found else 100, "verdict": "pass", "issues": found, "local_checks": {"issues": []}, "audit_mode": "full"}

    async def mend(_project, _chapter, text, found, *_spoiled):
        assert [item["issue_id"] for item in found["issues"]] == ["lamp"]
        return ChapterEdit(corrected if text == TEXT else text, int(text == TEXT and corrected != TEXT))

    async def tighten(_project, _chapter, text, _target, _config):
        return cut(text) if cut else Tighter(text)

    async def weigh(_project, _chapter, _index, text, _refused, _config):
        return Weighed(f"{line}\n\n{text}", added=line) if line else Weighed(text, seen="他舍不得那盏灯。")

    async def memory(request):
        return {"summary": f"他挂上了{'红' if '红灯' in request.draft else '白'}灯", "warnings": []}

    async def nothing(*_args, **_options):
        return []

    async def silent(_settings, messages, **_options):
        if reader is not None and "前一章改过以后，这一章还接不接得上" in messages[-1]["content"]:
            return reader(messages[-1]["content"]), []
        if judge is not None and "复判的问题】" in messages[-1]["content"]:
            return {"results": [{"id": "N1", "check": "说的是另一天", "authority": "他把红灯挂上桅杆", "verdict": judge}]}, []
        said.append("线索核对")
        return {"threads": [], "issues": []}, []

    refinement.install(ctx := DirectorContext(
        store=store, chapter_audit=audit, chapter_memory=memory, run_structured_completion=silent,
        find_chapter=lambda book, chapter_id: next((index, item) for index, item in enumerate(book["chapters"]) if item["id"] == chapter_id),
        _director_candidate_gate_failures=lambda *_args: [], _save_director_task=note, _quality_debt_index=lambda *_args: -1,
        _remove_quality_debt=lambda *_args: False, _director_repair_memory=nothing, _director_after_audit=lambda *_args: "",
        _director_settle_hooks=lambda *_args: None, _director_generate_prose=None, _director_mend_chapter=mend,
        _director_tighten=tighten, _director_weigh=weigh,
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


def test_whoever_looks_on_is_told_what_is_being_done(tmp_path):
    """Twenty of thirty-five minutes went into the last seven points, and nothing on the screen moved."""
    _book, said, _read = _refine(tmp_path, score=92)
    steps = [line for line in said if line.startswith("第 1 章：")]
    assert steps[:4] == [f"第 1 章：{line}" for line in (MENDING, READING, CUTTING, WEIGHING)]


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


NEXT = "他望见桅杆上的白灯还亮着，就没有过去。\n\n" + "\n\n".join(f"第{number}块石板上落着盐，他踩过去，脚底下响。" for number in range(9))


def test_the_chapter_behind_is_read_for_what_it_still_says_the_old_way(tmp_path):
    """The lamp is red now, and the next chapter has him see the white one."""
    asked = []

    def reader(task):
        asked.append(task)
        finding = {"severity": "high", "category": "", "message": "前一章挂的是红灯，这里还是白灯", "suggestion": "改成红灯",
                   "evidence_ids": ["P1-S1"], "authority_evidence": "他把红灯挂上桅杆"}
        return {"issues": [finding, {**finding, "authority_evidence": "他把绿灯挂上桅杆"}, {**finding, "evidence_ids": ["P99-S1"], "evidence": []}]}

    book, said, _read = _refine(tmp_path, score=92, later=NEXT, reader=reader)
    assert "现在写的是：他把红灯挂上桅杆，潮还在涨。" in asked[0] and "原来写的是：他把白灯挂上桅杆，潮还在涨。" in asked[0]
    [kept] = [item for item in book["repair_queue"] if item["chapter_id"] == "c2"]
    assert kept["message"] == "前一章挂的是红灯，这里还是白灯" and kept["severity"] == "medium" and kept["category"] == CATEGORY
    assert book["chapters"][1]["content"] == NEXT, "it is named, not changed behind the author's back"
    assert any("第 2 章有 1 处还照着第 1 章改以前的写法" in line for line in said)


@pytest.mark.parametrize(("judge", "noted"), [("keep", 1), ("reject", 0)])
def test_what_one_reader_finds_in_the_chapter_behind_is_judged_again(tmp_path, judge, noted):
    """八月十八 stands next to the hour now, and he wanted the third of the sixth month written over with it."""
    def reader(_task):
        return {"issues": [{"severity": "medium", "message": "灯的颜色对不上", "suggestion": "改成红灯", "evidence_ids": ["P1-S1"],
                            "authority_evidence": "他把红灯挂上桅杆"}]}

    book, said, _read = _refine(tmp_path, score=92, later=NEXT, reader=reader, judge=judge)
    assert len([item for item in book["repair_queue"] if item["chapter_id"] == "c2"]) == noted
    assert any("改以前的写法" in line for line in said) is bool(noted)


@pytest.mark.parametrize("options", [{"corrected": TEXT}, {"later": ""}, {"both": True}])
def test_nobody_reads_on_when_there_is_nothing_to_look_for(tmp_path, options):
    """No word was changed, no next chapter is written, or it is refined itself in a moment."""
    def reader(_task):
        raise AssertionError("not asked")

    _refine(tmp_path, **{"score": 92, "later": NEXT, "reader": reader, **options})


def test_a_reader_who_does_not_answer_costs_nothing(tmp_path):
    def reader(_task):
        raise ValueError("模型没有返回 JSON")

    book, _said, _read = _refine(tmp_path, score=92, later=NEXT, reader=reader)
    assert book["chapters"][0]["content"] == RIGHT and not [item for item in book["repair_queue"] if item["chapter_id"] == "c2"]


def test_what_is_said_twice_goes_when_the_chapter_is_right(tmp_path):
    """The lamp is right first; the cut is made in the right text, read, and remembered."""
    old = "\n\n第3级台阶上有水，他扶着墙慢慢往下走。"

    def cut(text):
        assert "红灯" in text
        return Tighter(text.replace(old, ""), [{"why": "每一级都一样", "old": old.strip(), "new": "", "against": ""}])

    book, said, read = _refine(tmp_path, score=92, cut=cut)
    assert book["chapters"][0]["content"] == RIGHT.replace(old, "") == read[-1]
    assert any("第 1 章删去 1 处讲了两遍或替读者说破的话，共 19 字（每一级都一样）" in line for line in said)


def test_what_could_not_be_put_right_is_not_tried_again_after_the_cut(tmp_path):
    """The incense in chapter 5 burned too long: three passes had not mended it, and the shorter chapter got three more."""
    old = "\n\n第3级台阶上有水，他扶着墙慢慢往下走。"

    def cut(text):
        return Tighter(text.replace(old, ""), [{"why": "每一级都一样", "old": old.strip(), "new": "", "against": ""}])

    book, said, read = _refine(tmp_path, score=92, corrected=TEXT, cut=cut)
    assert book["chapters"][0]["content"] == TEXT.replace(old, "") and read == [TEXT, TEXT.replace(old, "")]
    assert any("改过一次没有改好，已留作提醒" in line for line in said) and any("第 1 章删去 1 处" in line for line in said)


def test_a_line_that_shows_what_his_choice_costs_goes_in_and_is_remembered(tmp_path):
    line = "红灯是师父留下的，挂出去就收不回来了。"
    book, said, read = _refine(tmp_path, score=92, line=line)
    assert book["chapters"][0]["content"] == f"{line}\n\n{RIGHT}" == read[-1] and book["chapters"][0]["plan"]["weighed"] == line
    assert any(f"第 1 章：主角做关键选择以前补了一笔他舍不得什么：{line}" in line_said for line_said in said)


def test_where_the_reader_sees_it_already_the_place_is_remembered(tmp_path):
    book, said, _read = _refine(tmp_path, score=92)
    assert book["chapters"][0]["plan"]["weighed"] == "他舍不得那盏灯。" and not any("舍不得" in line for line in said)


def test_a_line_that_brings_a_fault_is_left_out(tmp_path):
    book, _said, _read = _refine(tmp_path, score=92, line="白灯是师父留下的，挂出去就收不回来了。")
    assert book["chapters"][0]["content"] == RIGHT and not book["chapters"][0]["plan"].get("weighed")


def test_a_cut_that_breaks_something_is_put_back(tmp_path):
    """Without the lantern in it, one sentence speaks of the wrong lamp; the other cut stays."""
    lamp, wet = "第3级台阶上有水，他扶着墙慢慢往下走。", "第6级台阶上有水，他扶着墙慢慢往下走。"

    def cut(text):
        return Tighter(text.replace(lamp, "白灯照着第3级。").replace(wet, "第6级台阶上有水。"), [
            {"why": "拖", "old": lamp, "new": "白灯照着第3级。", "against": ""}, {"why": "每一级都一样", "old": wet, "new": "第6级台阶上有水。", "against": ""},
        ])

    book, said, _read = _refine(tmp_path, score=92, cut=cut)
    assert book["chapters"][0]["content"] == RIGHT.replace(wet, "第6级台阶上有水。")
    assert any("第 1 章删去 1 处讲了两遍或替读者说破的话" in line and "每一级都一样" in line for line in said)
