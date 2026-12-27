"""A chapter that does not pass goes on from its best draft and is never put back for its last fault."""
from __future__ import annotations

import asyncio

import pytest

from app.director import refinement
from app.director.context import DirectorContext
from app.review.chapter_edits import ChapterEdit, edit_messages, findings_to_mend
from app.review.editorial_workflow import lock_chapter
from app.review.focused_critics import with_what_was_there
from app.review.second_look import second_look_messages
from app.review.tightening import Tighter
from app.review.weighing import Weighed
from app.storage.project_store import ProjectStore
from app.story.evidence import number_draft

FAULTS = {"白灯": "红灯", "九级": "七级", "左脚": "右脚"}
TEXT = "他把白灯挂上桅杆，潮还在涨。\n\n台阶有九级，他数过。\n\n他的左脚伤着，走得慢。\n\n" + "\n\n".join(
    f"第{number}块石板上落着盐，他踩过去，脚底下响。" for number in range(9)
)


def _put_right(text: str, *words: str) -> str:
    for word in words:
        text = text.replace(word, FAULTS[word])
    return text


def _refine(tmp_path, steps: list[tuple[str, ...]], *, approved: int = 0, attempts: int = 1):
    """``(the chapter, the task, what was said, the drafts read, what each editor was warned of)``.

    Every fault costs twelve points; ``steps`` are the faults each call of the editor puts right.
    """
    store = ProjectStore(tmp_path / "refine.db")
    project = store.create("测试书")
    chapter = {"id": "c1", "title": "灯", "content": TEXT, "plan": {}, "execution": {"audit_score": approved or 60}}
    if approved:
        lock_chapter(chapter, actor="auto-director", audit={"score": approved, "verdict": "pass"})
    project["chapters"] = [chapter]
    project = store.save(project["id"], project, reason="seed")
    task = store.create_director_task(project["id"], {
        "phase": "refinement", "task_type": "refinement", "refinement_targets": ["c1"], "refine_index": 0,
        "config": {"quality_threshold": 85, "max_revision_attempts": attempts, "target_words": 300},
    })
    task = store.save_director_task(task["id"], {**task, "status": "running"})
    said, read, warned, left = [], [], [], [*steps]

    def note(task, message=None, _level="info"):
        said.append(str(message))
        return task

    async def audit(request):
        read.append(request.draft)
        lines = request.draft.split("\n\n")
        found = [
            {"severity": "medium", "category": "设定", "message": f"{word}写错了", "suggestion": "", "checker": "world", "issue_id": word,
             "evidence_verified": True, "evidence": [{"id": f"P{number}-S1", "quote": word}], "authority_evidence": f"前面写明了是{FAULTS[word]}"}
            for word in FAULTS for number, line in enumerate(lines, start=1) if word in line
        ]
        return {"score": 100 - 12 * len(found), "verdict": "pass" if len(found) < 2 else "revise", "issues": found,
                "local_checks": {"issues": []}, "audit_mode": "full"}

    async def mend(_project, _chapter, text, _found, spoiled=None):
        warned.append(spoiled)
        better = _put_right(text, *(left.pop(0) if left else ()))
        return ChapterEdit(better, int(better != text))

    async def tighten(_project, _chapter, text, *_rest):
        return Tighter(text)

    async def weigh(_project, _chapter, _index, text, *_rest):
        return Weighed(text)

    async def memory(request):
        return {"summary": "他挂上了灯", "warnings": []}

    async def nothing(*_args, **_options):
        return []

    async def the_same_again(*_args, selection="", **_options):
        return selection

    async def silent(*_args, **_options):
        return {"threads": [], "issues": []}, []

    refinement.install(ctx := DirectorContext(
        store=store, chapter_audit=audit, chapter_memory=memory, run_structured_completion=silent,
        find_chapter=lambda book, chapter_id: (0, book["chapters"][0]),
        _director_candidate_gate_failures=lambda *_args: [], _save_director_task=note, _quality_debt_index=lambda *_args: -1,
        _remove_quality_debt=lambda *_args: False, _director_repair_memory=nothing, _director_after_audit=lambda *_args: "",
        _director_settle_hooks=lambda *_args: None, _director_generate_prose=the_same_again, _director_mend_chapter=mend, _director_tighten=tighten,
        _director_weigh=weigh,
    ))
    asyncio.run(ctx._run_auto_refinement(task, project))
    return store.get(project["id"])["chapters"][0], task, said, read, warned


def test_a_chapter_goes_on_from_its_best_draft_until_it_passes(tmp_path):
    """One revision was allowed, and it left two of three faults: 76 points, and back to 64 it went."""
    chapter, _task, said, read, _warned = _refine(tmp_path, [("白灯",), ("九级",), ("左脚",)])
    assert chapter["content"] == _put_right(TEXT, *FAULTS) and chapter["authority_state"] == "locked"
    assert read[:3] == [TEXT, _put_right(TEXT, "白灯"), _put_right(TEXT, "白灯", "九级")]
    assert any("第 1 章接着一处一处改：76 分改到 100 分，过审了" in line for line in said)
    assert chapter["memory_status"] == "committed" and "provisional" not in chapter["settlement"]


def test_what_was_put_right_stays_when_the_chapter_does_not_pass(tmp_path):
    """The incense burned for nine quarters again, because the lamp was still wrong."""
    chapter, task, said, _read, _warned = _refine(tmp_path, [("白灯",)])
    assert chapter["content"] == _put_right(TEXT, "白灯")
    assert chapter["authority_state"] == "reviewed" and chapter["memory_status"] == "provisional" and chapter["settlement"]["provisional"]
    assert chapter["execution"]["status"] == "quality_debt" and chapter["execution"]["audit_score"] == 76
    assert chapter["blind_trial"]["first"] == TEXT and "c1" not in task.get("refinement_candidates", {})
    assert any("精修后还没有过线，改好的几处已经留在正文里" in line for line in said)
    assert [item["score"] for item in task["quality_debts"]] == [76]
    store = ProjectStore(tmp_path / "refine.db")
    [version, *_] = store.chapter_versions(task["project_id"], "c1")
    back = store.restore_chapter_version(task["project_id"], "c1", version["id"])
    assert back["chapters"][0]["content"] == TEXT, "the message says that the old text is among the versions"


def test_a_text_nobody_could_better_stays(tmp_path):
    chapter, task, said, _read, _warned = _refine(tmp_path, [])
    assert chapter["content"] == TEXT and any("原正文保持不变" in line for line in said)
    assert "blind_trial" not in chapter and task["refinement_candidates"]["c1"]["score"] == 64


@pytest.mark.parametrize("steps, content", [
    ([("白灯",)], ("白灯",)),
    ([("白灯",), ("九级", "左脚")], tuple(FAULTS)),
])
def test_both_drafts_of_an_approved_chapter_are_measured_alike(tmp_path, steps, content):
    """It had passed with 91 once.  The old text counted 78 for that, the corrected one 76, and was thrown away."""
    chapter, _task, said, _read, _warned = _refine(tmp_path, steps, approved=91)
    assert any("第 1 次审校完成：78 分" in line for line in said) and any("第 2 次审校完成：84 分" in line for line in said)
    assert chapter["content"] == _put_right(TEXT, *content)


def test_whoever_goes_on_is_told_what_the_refused_revision_broke(tmp_path):
    """The second revision puts nothing right, so the first draft of it is worked on again, with a word about that."""
    chapter, _task, _said, _read, warned = _refine(tmp_path, [("白灯",), ()], attempts=2)
    assert chapter["content"] == _put_right(TEXT, "白灯") and warned[0] in (None, []) and len(warned) >= 3


OLD = "五月廿三，他又到台根。\n\n连测定的是十五日，今天第十一回，还差五天。\n\n从十三抄到昨天，十张交上去了。"
NEW = OLD.replace("第十一回，还差五天", "第十回，还差五回")
EARLIER = {"draft": OLD, "issues": [
    {"issue_id": "I3", "message": "十一回加五天是十六日，与十五日不合", "quotes": ["连测定的是十五日，今天第十一回，还差五天。"]},
    {"issue_id": "I9", "message": "台根写成了台口", "quotes": ["他又到台根。"]},
]}
BACK = {
    "issue_id": "I11", "severity": "medium", "category": "校读/改动带出来的", "checker": "数", "message": "改坏了：第十回和十张对不上，应是第十一回",
    "suggestion": "改回第十一回", "evidence_ids": ["P2-S1"], "evidence_verified": True, "evidence": [{"id": "P2-S1", "quote": "今天第十回"}],
}


def test_a_finding_about_a_corrected_line_says_what_it_was_and_why():
    """第十一回 became 第十回 because of the fifteen days, and was to go back because of the ten pages."""
    [told, other] = with_what_was_there([BACK, {**BACK, "issue_id": "I12", "evidence_ids": ["P3-S1"]}], EARLIER, NEW)
    assert told["was"] == "连测定的是十五日，今天第十一回，还差五天。" and told["was_wrong"] == "十一回加五天是十六日，与十五日不合"
    assert "was" not in other, "nobody has touched that line"
    task = second_look_messages([told], {}, number_draft(NEW), NEW, "")[-1]["content"]
    assert "上一轮刚改过：原来写的是「连测定的是十五日，今天第十一回，还差五天。」；当时要改，是因为：十一回加五天是十六日" in task
    findings = findings_to_mend(NEW, {"issues": [told]})
    asked = edit_messages("台根", NEW, findings)[-1]["content"]
    assert "当时的毛病是：十一回加五天是十六日，与十五日不合。改回去，那个毛病就又回来了" in asked
    assert "上一轮刚改过" not in edit_messages("台根", NEW, findings_to_mend(NEW, {"issues": [BACK]}))[-1]["content"]
