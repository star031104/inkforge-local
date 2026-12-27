"""What stands on a chapter's repair list is done, looked at, and only then ticked off."""
from __future__ import annotations

import asyncio
import re

import pytest
from fastapi.testclient import TestClient

from app.api import container
from app.director import refinement
from app.director.context import DirectorContext
from app.llm.completion import ModelOutputTruncatedError
from app.main import app
from app.review.chapter_edits import ChapterEdit
from app.review.editorial_workflow import READER, enqueue_repair, lock_chapter, rebuild_repair_queue
from app.review.next_chapter import CATEGORY
from app.review.repair_list import (
    ASKED_SYSTEM,
    CHECK_SYSTEM,
    GONE,
    NOT_HERE,
    THIS_TIME,
    UNCHECKED,
    asked_for,
    carry_out,
    kept_until_the_end,
    tick_off,
    worth_another_try,
)
from app.review.tightening import Tighter
from app.review.volume_review import enqueue_review_tasks
from app.review.weighing import Weighed
from app.storage.project_store import ProjectStore
from app.story.chapter_contract import render_contract

LINES = [
    "他把灯挂上桅杆，潮还在涨。",
    "“我记得台上不止一个人。”他说。",
    "老人低头擦鼓槌，没有应。",
    *(f"第{number}级台阶上有水，他扶着墙慢慢往下走。" for number in range(8)),
    "他数完台阶，又把灯绳理了一遍。",
]
TEXT = "\n\n".join(LINES)
ASKS = {"id": "r1", "source": "整卷回顾", "category": "整卷回顾·人物一致性", "severity": "high",
        "message": "把“我记得台上不止一个人”改掉，他醒来以后什么都不记得", "suggestion": ""}
CUTS = {"id": "r2", "source": "整卷回顾", "category": "整卷回顾·重复", "severity": "low", "message": "删去结尾又理灯绳的一句", "suggestion": ""}


def _edit(number: int, place: str, text: str) -> dict:
    return {"n": [number], "from": place, "to": place, "text": text}


class Answers:
    """Plays the two readers: ``edits`` and ``checks`` are what they answer, one for each time they are asked."""

    def __init__(self, edits: list, checks: list) -> None:
        self.edits, self.checks, self.asked, self.shown = list(edits), list(checks), [], []

    async def __call__(self, _settings, messages, *, validate=None, **_options):
        system, user = (message["content"] for message in messages)
        if system == ASKED_SYSTEM:
            self.asked.append(user)
            answers = self.edits.pop(0)
        elif system == CHECK_SYSTEM:
            self.shown.append(user)
            answers = self.checks.pop(0)
        else:
            return {"threads": [], "issues": []}, []
        if isinstance(answers, Exception):
            raise answers
        problem = ""
        for answer in answers if isinstance(answers, list) else [answers]:
            try:
                validate(answer)
                return answer, []
            except ValueError as exc:
                problem = str(exc)
        raise ModelOutputTruncatedError(problem)


def _checked(*rows: tuple) -> dict:
    return {"checked": [{"n": number, "verdict": verdict, "now": now, "why": why} for number, verdict, now, why in rows]}


def _carry(edits: list, checks: list, items: list[dict] | None = None):
    readers = Answers(edits, checks)
    done = asyncio.run(carry_out("灯", TEXT, items or [ASKS], settings={}, completion=readers, contract="他要问出台上还有谁"))
    return done, readers


ASKED = "“那晚台上还有谁？”他说。"


def test_what_is_asked_for_is_done_and_looked_at():
    done, readers = _carry(
        [{"edits": [_edit(1, "P2-S1", ASKED), _edit(2, "P12-S1", "")]}],
        [_checked((1, "做到了", "那晚台上还有谁", ""), (2, "做到了", GONE, ""))], [ASKS, CUTS],
    )
    assert ASKED in done.draft and "理了一遍" not in done.draft and "第7级" in done.draft
    assert [item["id"] for item in done.done] == ["r1", "r2"] and not done.left
    assert "P2-S1" in readers.asked[0].split("【正文")[0], "the sentence it quotes is pointed at"
    assert "他要问出台上还有谁" in readers.asked[0]
    assert LINES[1] in readers.shown[0] and ASKED in readers.shown[0] and "（整个删掉了）" in readers.shown[0]


def test_what_is_not_what_was_asked_for_is_taken_back_and_tried_once_more():
    wrong, right = "“我记得台上还有旁人。”他说。", ASKED
    done, readers = _carry(
        [{"edits": [_edit(1, "P2-S1", wrong)]}, {"edits": [_edit(1, "P2-S1", right)]}],
        [_checked((1, "没做到", "我记得台上还有旁人", "他还是说自己记得")), _checked((1, "做到了", "那晚台上还有谁", ""))],
    )
    assert right in done.draft and done.done and not done.left
    assert wrong not in readers.asked[1] and "上一次改过，还差这个：他还是说自己记得" in readers.asked[1]


def test_after_the_second_time_it_stays_on_the_list_with_the_reason():
    wrong = "“我记得台上还有旁人。”他说。"
    done, _readers = _carry([{"edits": [_edit(1, "P2-S1", wrong)]}] * 2, [_checked((1, "没做到", "我记得台上还有旁人", "他还是说自己记得"))] * 2)
    assert done.draft == TEXT and not done.done and done.left[0]["why"] == "他还是说自己记得"


def test_half_of_it_stays_in_the_text_and_on_the_list():
    half = "“我记不清台上有几个人。”他说。"
    done, _readers = _carry(
        [{"edits": [_edit(1, "P2-S1", half)]}, {"edits": [], "left": [{"n": 1, "why": "再改就要动后面几场"}]}],
        [_checked((1, "做了一半", "我记不清", "还说得像记得一点"))],
    )
    assert half in done.draft and [item["why"] for item in done.left] == ["再改就要动后面几场"]


def test_nobody_is_believed_who_points_at_words_that_are_not_there():
    done, _readers = _carry(
        [{"edits": [_edit(1, "P2-S1", ASKED)]}], [[_checked((1, "做到了", "他摇头说不记得", ""))] * 2],
    )
    assert not done.done and done.left[0]["why"] == UNCHECKED and ASKED in done.draft


def test_what_grew_is_not_gone():
    longer = "他数完台阶，又把灯绳细细地理了一遍，从头理到尾。"
    done, _readers = _carry([{"edits": [_edit(1, "P12-S1", longer)]}], [[_checked((1, "做到了", GONE, ""))] * 2], [CUTS])
    assert not done.done and done.left


@pytest.mark.parametrize(("why", "off"), [(NOT_HERE, True), ("会改掉前一章读者读到的事", False)])
def test_what_does_not_concern_the_chapter_leaves_the_list_and_what_may_not_be_changed_does_not(why, off):
    done, readers = _carry([{"edits": [], "left": [{"n": 1, "why": why}]}], [])
    assert done.draft == TEXT and bool(done.done) is off and bool(done.left) is not off
    assert len(readers.asked) == 1 and not readers.shown


def test_an_editor_who_cannot_be_reached_leaves_everything_as_it_is():
    done, _readers = _carry([ModelOutputTruncatedError("没有回答")] * 2, [])
    assert done.draft == TEXT and done.left and not done.done


def test_a_later_correction_may_have_put_the_old_words_back():
    done, _readers = _carry(
        [{"edits": [_edit(1, "P2-S1", ASKED), _edit(2, "P12-S1", "")]}],
        [_checked((1, "做到了", "那晚台上还有谁", ""), (2, "做到了", GONE, ""))], [ASKS, CUTS],
    )
    assert len(kept_until_the_end(done, done.draft).done) == 2
    assert [item["id"] for item in kept_until_the_end(done, TEXT).left] == ["r1", "r2"]
    other_words = done.draft.replace("那晚台上还有谁", "那天夜里台上还有谁")
    assert len(kept_until_the_end(done, other_words).done) == 2, "said in other words it is still done"


def _queue(*items: dict) -> dict:
    return {"repair_queue": [{"chapter_id": "c1", "status": "queued", **item} for item in items]}


def test_the_author_comes_first_and_what_failed_twice_last():
    project = _queue(
        {**CUTS, "id": "low"}, {**ASKS, "id": "high"}, {**ASKS, "id": "tried", "tried": 2}, {**CUTS, "id": "mine", "source": READER},
        {**ASKS, "id": "audit", "source": "audit"}, {**ASKS, "id": "gone", "status": "resolved"}, {**ASKS, "id": "other", "chapter_id": "c2"},
    )
    assert [item["id"] for item in asked_for(project, "c1")] == ["mine", "high", "low", "tried"]
    assert [item["source"] for item in asked_for(project, "c1", "少解释")][:2] == [THIS_TIME, READER]
    assert [worth_another_try(item) for item in project["repair_queue"]] == [True, True, False, True, True, True, True]


def test_the_list_says_what_became_of_each_entry():
    project = _queue(ASKS, CUTS)
    done, _readers = _carry(
        [{"edits": [_edit(1, "P2-S1", ASKED)], "left": [{"n": 2, "why": "后面要用到"}]}],
        [_checked((1, "做到了", "那晚台上还有谁", ""))], [ASKS, CUTS],
    )
    tick_off(project, done)
    first, second = project["repair_queue"]
    assert (first["status"], first["note"]) == ("resolved", "那晚台上还有谁")
    assert (second["status"], second["note"], second["tried"]) == ("queued", "后面要用到", 1)


def test_a_chapter_that_passes_takes_nothing_off_the_list_that_somebody_asked_for():
    project = {**_queue(ASKS, {**ASKS, "id": "r3", "source": CATEGORY}, {**ASKS, "id": "r4", "source": "audit"}), "chapters": [
        {"id": "c1", "title": "灯", "content": TEXT, "execution": {"status": "accepted"}, "authority_state": "locked"},
    ]}
    rebuild_repair_queue(project)
    assert [item["status"] for item in project["repair_queue"]] == ["queued", "queued", "resolved"]


def test_a_task_for_several_chapters_stands_on_the_list_of_each():
    said = "厅上认不出左手字，半册不算"
    project = {"repair_queue": [], "chapters": [
        {"id": f"c{number}", "title": str(number), "content": f"“{said}。”" if number in (2, 4) else "没有这句话。"} for number in range(1, 6)
    ]}
    task = {"chapter": 1, "category": "重复", "priority": "medium", "reason": "",
            "instruction": f"第1章保留，第2章、第 3 章、第4章三处“{said}”改为不同说法，第9章再用一次"}
    results = enqueue_review_tasks(project, [task])
    assert [item["chapter"] for item in results] == [1, 2, 4] and len({item["repair_id"] for item in results}) == 3
    assert [item["chapter_id"] for item in project["repair_queue"]] == ["c1", "c2", "c4"]


def _refine(tmp_path, readers, *, source: str = "整卷回顾", instruction: str = "", score=None, approved: bool = True):
    """``(the chapter, its entry on the list, what was said, the drafts that were judged with their contracts)``."""
    store = ProjectStore(tmp_path / "list.db")
    project = store.create("测试书")
    chapter = {"id": "c1", "title": "灯", "content": TEXT, "plan": {"goal": "问出台上还有谁"}, "execution": {"status": "accepted", "audit_score": 94}}
    project["chapters"] = [chapter]
    if approved:
        lock_chapter(chapter, actor="test", audit={"score": 94, "verdict": "pass"}, contract_scan={})
    if source:
        enqueue_repair(project, chapter, {**ASKS, "category": source}, source=source)
    project = store.save(project["id"], project, reason="seed")
    task = store.create_director_task(project["id"], {
        "phase": "refinement", "task_type": "refinement", "refinement_targets": ["c1"], "refine_index": 0, "quality_debts": [],
        "config": {"quality_threshold": 85, "max_revision_attempts": 1, "target_words": 300, "instruction": instruction},
    })
    task = store.save_director_task(task["id"], {**task, "status": "running"})
    said, read = [], []

    def note(task, message=None, _level="info"):
        said.append(str(message))
        return task

    async def audit(request):
        chapter = request.project["chapters"][0]
        read.append((request.draft, render_contract(chapter)))
        points = score(request.draft) if score else 95
        found = [] if points >= 85 else [{
            "severity": "high", "category": "设定", "message": "和第三章对不上", "suggestion": "", "issue_id": "x", "checker": "world",
            "evidence_verified": True, "evidence": [{"id": "P2-S1", "quote": "台上"}], "authority_evidence": "第三章写着只有一个人",
        }]
        return {"score": points, "verdict": "pass" if points >= 85 else "revise", "issues": found, "local_checks": {"issues": []}, "audit_mode": "full"}

    async def unchanged(_project, _chapter, text, _found, *_spoiled):
        return ChapterEdit(text)

    async def prose(_task, _project, _chapter, **options):
        return options["selection"]

    async def memory(_request):
        return {"summary": "他问了台上还有谁", "warnings": []}

    async def nothing(*_args, **_options):
        return []

    async def as_it_is(_project, _chapter, text, *_args):
        return Tighter(text)

    async def weigh(_project, _chapter, _index, text, *_args):
        return Weighed(text, seen="他舍不得那盏灯。")

    refinement.install(ctx := DirectorContext(
        store=store, chapter_audit=audit, chapter_memory=memory, run_structured_completion=readers,
        find_chapter=lambda book, chapter_id: next((index, item) for index, item in enumerate(book["chapters"]) if item["id"] == chapter_id),
        _director_candidate_gate_failures=lambda *_args: [], _save_director_task=note, _quality_debt_index=lambda *_args: -1,
        _remove_quality_debt=lambda *_args: False, _director_repair_memory=nothing, _director_after_audit=lambda *_args: "",
        _director_settle_hooks=lambda *_args: None, _director_generate_prose=prose, _director_mend_chapter=unchanged,
        _director_tighten=as_it_is, _director_weigh=weigh,
    ))
    asyncio.run(ctx._run_auto_refinement(task, project))
    book = store.get(project["id"])
    return book["chapters"][0], next(iter(book["repair_queue"]), {}), said, read


GOOD = [{"edits": [_edit(1, "P2-S1", ASKED)]}], [_checked((1, "做到了", "那晚台上还有谁", ""))]


def test_the_refinement_does_the_list_before_it_judges(tmp_path):
    """Twelve tasks stood on the list; the chapters were read from the start, and all twelve were ticked off."""
    chapter, entry, said, read = _refine(tmp_path, readers := Answers(*GOOD))
    assert ASKED in chapter["content"] and chapter["authority_state"] == "locked"
    assert all(ASKED in draft for draft, _contract in read), "it is the changed text that is judged"
    assert (entry["status"], entry["note"]) == ("resolved", "那晚台上还有谁")
    assert ASKS["message"] in readers.asked[0] and any("照清单改好 1 条" in line for line in said)
    assert "asked_for" not in chapter, "what a volume review asks for does not stand above the plan"


def test_what_could_not_be_done_is_not_ticked_off(tmp_path):
    chapter, entry, said, _read = _refine(tmp_path, Answers([{"edits": [], "left": [{"n": 1, "why": "后面三章都照这句写的"}]}], []))
    assert chapter["content"] == TEXT and chapter["authority_state"] == "locked"
    assert (entry["status"], entry["tried"], entry["note"]) == ("queued", 1, "后面三章都照这句写的")
    assert any("1 条没有改成，还留在清单上" in line for line in said)


def test_what_the_author_noted_stands_above_the_plan(tmp_path):
    chapter, entry, _said, read = _refine(tmp_path, readers := Answers(*GOOD), source=READER)
    assert entry["status"] == "resolved" and chapter["asked_for"] == [ASKS["message"]]
    assert "[作者]" in readers.asked[0]
    contract = read[0][1]
    assert contract.startswith("作者读完这一章以后要求改过的") and ASKS["message"] in contract and "问出台上还有谁" in contract


def test_what_is_asked_of_one_refinement_is_done_in_a_chapter_that_passes(tmp_path):
    """减少解释性句子 was read only when a chapter had to be written again anyway."""
    chapter, _entry, said, _read = _refine(tmp_path, readers := Answers(*GOOD), source="", instruction="别让他说自己记得什么")
    assert ASKED in chapter["content"] and "别让他说自己记得什么" in readers.asked[0]
    assert chapter["asked_for"] == ["别让他说自己记得什么"]


def test_a_chapter_that_no_longer_passes_stays_as_it_was(tmp_path):
    chapter, entry, said, _read = _refine(tmp_path, Answers(*GOOD), source=READER, score=lambda draft: 60 if ASKED in draft else 95)
    assert chapter["content"] == TEXT and chapter["authority_state"] == "locked" and chapter["execution"]["audit_score"] == 94
    assert entry["status"] == "queued" and "照着改了以后审校没有过" in entry["note"] and not chapter["asked_for"]
    assert any("这一章保持原样" in line for line in said)


def test_a_chapter_that_had_not_passed_goes_on_from_the_better_text(tmp_path):
    chapter, entry, _said, _read = _refine(
        tmp_path, Answers(*GOOD), approved=False, score=lambda draft: 70,
    )
    assert ASKED in chapter["content"] and entry["status"] == "resolved"


def test_without_a_list_nobody_is_asked(tmp_path):
    chapter, _entry, _said, read = _refine(tmp_path, readers := Answers([], []), source="")
    assert not readers.asked and chapter["content"] == TEXT and read[0][0] == TEXT


def test_the_prompts_name_nothing_from_a_book():
    for prompt in (ASKED_SYSTEM, CHECK_SYSTEM):
        assert not re.search("潮|塘|书手|盐户|宋九|鼓|绳结|知府|调查|证据|证物", prompt)


def test_the_author_puts_down_what_is_wrong_while_reading(monkeypatch, tmp_path):
    monkeypatch.setattr(container, "store", store := ProjectStore(tmp_path / "remark.db"))
    created = store.create("书")
    saved = store.save(created["id"], {
        **created, "chapters": [{"id": "c1", "title": "灯", "content": TEXT, "execution": {"status": "accepted"}, "authority_state": "locked"}],
    })
    with TestClient(app) as client:
        path = "/api/project/repairs/add"
        added = client.post(path, json={"project": saved, "chapter_id": "c1", "text": " 他说好午时前回来，误了没有交代 "}).json()
        assert (added["task"]["source"], added["task"]["message"]) == (READER, "他说好午时前回来，误了没有交代")
        assert client.post(path, json={"project": saved, "chapter_id": "none", "text": "他说好午时前回来"}).status_code == 404
        assert client.post(path, json={"project": saved, "chapter_id": "c1", "text": "短"}).status_code == 422
        rebuilt = client.post("/api/project/repairs/rebuild", json={"project": added["project"]}).json()["project"]
        assert [item["status"] for item in rebuilt["repair_queue"]] == ["queued"], "the chapter has passed, the wish stays"
        done = client.post("/api/project/repairs/status", json={"project": rebuilt, "task_id": added["task"]["id"], "status": "resolved"}).json()
        again = client.post(path, json={"project": done["project"], "chapter_id": "c1", "text": "他说好午时前回来，误了没有交代"}).json()
        assert [item["status"] for item in again["project"]["repair_queue"]] == ["queued"], "asked for once more"
