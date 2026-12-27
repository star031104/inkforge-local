"""Continuity of unapproved chapters, the previous ending, and one audit standard."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

import app.director.service as director_runtime
from app.api import container
from app.director.draft_choice import confirm_revision_audit, revision_is_better
from app.planning.model import apply_volume_routes
from app.review.editorial_policy import (
    _refinement_candidate_passes,
    _refinement_candidate_rank,
    audit_failure_reasons,
)
from app.review.editorial_workflow import lock_chapter
from app.review.local_quality import local_quality_check
from app.review.memory_settlement import _apply_director_memory
from app.storage.project_store import ProjectStore
from app.story.chapter_boundary import PREVIOUS_ENDING_TITLE, previous_closing_state, previous_ending_text
from app.story.evidence import penalty_total, stable_audit_result
from app.story.memory_integrity import begin_memory_commit
from app.story.temporal_context import chapter_context
from app.writing.context_builder import build_prompt
from app.writing.requests import ChapterActionRequest

PASS_LOCAL = {"score": 100, "verdict": "pass", "issues": []}


def _prose(number: int) -> str:
    lines = [
        f"第{number}夜第{i}更，许澄核对纸纹、墨迹和日期，线索因此向码头推进{i}步。" for i in range(1, 30)
    ]
    return "\n\n".join([*lines, f"许澄把第{number}张潮汐表折好，推门走进雨里。"])


def _memory(number: int) -> dict:
    return {
        "summary": f"许澄找到第{number}张潮汐表。",
        "facts": [{
            "text": f"许澄持有第{number}张潮汐表", "importance": 4,
            "evidence": f"许澄把第{number}张潮汐表折好",
        }],
        "scene_settlement": {"closing_state": f"许澄带着第{number}张潮汐表出门"},
    }


def _audit(score: int, issues: list | None = None, **extra) -> dict:
    return {
        "score": score, "verdict": "pass" if score >= 85 else "revise", "requires_review": False,
        "issues": issues or [], "local_checks": deepcopy(PASS_LOCAL), **extra,
    }


# --- provisional memory -----------------------------------------------------

@pytest.fixture
def book(monkeypatch, tmp_path):
    """Three planned chapters; chapter 2 never passes its audit."""
    store = ProjectStore(tmp_path / "p0.db")
    monkeypatch.setattr(container, "store", store)
    monkeypatch.setattr(container, "_launch_director", lambda _task_id: None)
    project = store.create("潮汐")
    project["settings"]["target_words"] = 900
    project["chapters"] = [
        {"id": f"c{n}", "title": f"第{n}章", "content": "",
         "route": {"goal": f"找到第{n}张潮汐表", "ending_hook": "推门走进雨里"}}
        for n in (1, 2, 3)
    ]
    project = store.save(project["id"], project, reason="fixture")
    replanned, seen = [], {}

    async def plan(body):
        return {"goal": "找到潮汐表", "exit_state": "计划里的结尾"}

    async def audit(body):
        if body.chapter_id == "c2":
            return _audit(40, dismissed_issues=[{"issue_id": "I3", "message": "日期对不上", "reason": "重新算过，日期一致"}])
        return _audit(95)

    async def staged(settings, shared, blocks, **_kwargs):
        # The real chapter_memory service runs; only the model stage is replaced.
        number = next(n for n in (1, 2, 3) if f"第{n}张潮汐表折好" in shared)
        seen[number] = blocks["facts"]
        return _memory(number)

    async def stream(_settings, messages, **kwargs):
        text = "\n".join(str(item["content"]) for item in messages)
        number = next((n for n in (3, 2, 1) if f"第{n}章" in text.split("当前章节与最近正文")[-1]), 1)
        yield _prose(number)
        kwargs["outcome"].observe({"choices": [{"finish_reason": "stop"}]})

    async def replan(project, index, *_args, **_kwargs):
        replanned.append(index + 1)
        return project, {"changes": [], "warnings": []}

    monkeypatch.setattr(container, "chapter_plan", plan)
    monkeypatch.setattr(container, "chapter_audit", audit)
    monkeypatch.setattr(director_runtime, "chat_stream", stream)
    monkeypatch.setattr(director_runtime, "_director_candidate_gate_failures", lambda *_a: [])
    monkeypatch.setattr("app.review.memory_service.extract_staged_memory", staged)
    monkeypatch.setattr("app.director.support.rolling_replan", replan)
    return store, project, replanned, seen


def _run(store, project, *, seeds: list | None = None, **config) -> dict:
    written = [bool(c["content"]) for c in store.get(project["id"])["chapters"]]
    task = store.create_director_task(project["id"], {
        # The write-planned route starts at the first unwritten chapter.
        "phase": "chapters", "chapter_index": written.index(False) if False in written else len(written), "status": "queued", "task_type": "writing",
        **({"seed_character_cards": seeds} if seeds else {}),
        "config": {
            "quality_threshold": 78, "max_revision_attempts": 0, "target_words": 900,
            "continue_on_quality_debt": True, **config,
        },
    })
    asyncio.run(container._run_auto_director(task["id"]))
    return store.get_director_task(task["id"])


def test_unapproved_chapter_is_remembered_and_routes_follow_it(book):
    store, project, replanned, seen = book
    task = _run(store, project)
    saved = store.get(project["id"])
    second = saved["chapters"][1]
    assert second["content"] and second["authority_state"] == "reviewed"
    assert second["memory_status"] == "provisional"
    assert second["settlement"]["provisional"] is True
    assert second["execution"]["status"] == "quality_debt"
    assert second["execution"]["failure_reasons"] == ["综合 40 分，低于及格线 78 分"]
    assert second["execution"]["dismissed_issues"][0]["reason"] == "重新算过，日期一致"
    assert any("复判撤回 1 条（日期对不上）" in str(e.get("message")) for e in task["events"])
    # Chapter 3 was written and settled knowing chapter 2.
    assert "第2张潮汐表" in seen[3]
    assert saved["chapters"][2]["authority_state"] == "locked"
    assert replanned == [1, 2]
    assert [item["chapter_id"] for item in task["quality_debts"]] == ["c2"]
    assert any("综合 40 分，低于及格线 78 分" in str(e.get("message")) for e in task["events"])


def _route(number: int, goal: str) -> dict:
    return {
        "id": f"r{number}", "number": number, "title": f"第{number}章", "goal": goal, "conflict": f"第{number}章的阻力",
        "turning_point": f"第{number}章的转折", "ending_hook": f"第{number}章的钩子", "must_keep": [], "must_avoid": [],
    }


def test_a_later_volume_is_read_next_to_the_written_text_before_its_first_chapter(book, monkeypatch):
    store, project, _replanned, _seen = book
    project["planning"]["volumes"] = [
        {"id": f"v{n}", "number": n, "title": f"第{n}卷", "chapter_start": first, "chapter_end": last,
         "chapters": [_route(k, f"找到第{k}张潮汐表") for k in range(first, last + 1)],
         "beats": [{"number": k, "date": "", "event": f"找到第{k}张潮汐表", "turns": [], "duties": []} for k in range(first, last + 1)]}
        for n, first, last in ((1, 1, 2), (2, 3, 3))
    ]
    project = store.save(project["id"], project, reason="volumes")
    for volume in project["planning"]["volumes"]:
        project = apply_volume_routes(project, volume["id"])
    project = store.save(project["id"], project, reason="routes")
    read = []

    async def read_routes(current, volume, routes):
        read.append((volume["id"], [chapter.get("summary", "") for chapter in current["chapters"]]))
        changed = [{**routes[0], "goal": "去找被潮水卷走的第3张潮汐表"}]
        return changed, [{**volume["beats"][0], "event": "第3张潮汐表被潮水卷走"}], ["通读第 2 卷的逐章路线，改正 1 处"]

    monkeypatch.setattr(container, "director_read_routes", read_routes)
    task, saved = _run(store, project), store.get(project["id"])
    assert read == [("v2", ["许澄找到第1张潮汐表。", "许澄找到第2张潮汐表。", ""])], "once, when both chapters in front of it exist"
    assert saved["chapters"][2]["route"]["goal"] == "去找被潮水卷走的第3张潮汐表" and saved["chapters"][2]["content"]
    assert saved["planning"]["volumes"][1]["beats"][0]["event"] == "第3张潮汐表被潮水卷走"
    assert task["opened_volumes"] == ["v2"] and any("改正 1 处" in str(event.get("message")) for event in task["events"])


def test_a_later_volume_is_where_the_people_of_an_older_book_get_voices_of_their_own(book, monkeypatch):
    store, project, _replanned, _seen = book
    project["planning"]["volumes"] = [
        {"id": f"v{n}", "number": n, "title": f"第{n}卷", "chapter_start": first, "chapter_end": last,
         "chapters": [_route(k, f"找到第{k}张潮汐表") for k in range(first, last + 1)]} for n, first, last in ((1, 1, 1), (2, 2, 2), (3, 3, 3))
    ]
    seeds = [{"name": name, "voice": "短句，不解释。"} for name in ("许澄", "老周", "阿六")]
    project["characters"] = [{**card, "active": True} for card in seeds]
    project = store.save(project["id"], project, reason="volumes")
    asked = []

    async def voices(current, free):
        asked.append((free, [bool(chapter["content"]) for chapter in current["chapters"]]))
        return [{**card, "voice": f"{card['name']}自己的腔调"} for card in current["characters"]], ["说话方式重新定过"]

    async def as_they_are(_project, _volume, routes):
        return routes, [], []

    monkeypatch.setattr(container, "director_voices", voices)
    monkeypatch.setattr(container, "director_read_routes", as_they_are)
    task, saved = _run(store, project, seeds=seeds), store.get(project["id"])
    assert asked == [(["许澄", "老周", "阿六"], [True, False, False])], "at the second volume, and not once more at the third"
    assert saved["characters"][1]["voice"] == "老周自己的腔调" and task["opened_volumes"] == ["v2", "v3"]
    assert any(event.get("message") == "说话方式重新定过" and event.get("kind") == "success" for event in task["events"])


def test_a_pause_while_a_volume_is_being_read_does_not_skip_the_reading(book, monkeypatch):
    store, project, _replanned, _seen = book
    project["planning"]["volumes"] = [
        {"id": f"v{n}", "number": n, "title": f"第{n}卷", "chapter_start": first, "chapter_end": last,
         "chapters": [_route(k, f"找到第{k}张潮汐表") for k in range(first, last + 1)]} for n, first, last in ((1, 1, 2), (2, 3, 3))
    ]
    project = store.save(project["id"], project, reason="volumes")
    read = []

    async def paused_once(_project, volume, routes):
        read.append(volume["id"])
        if len(read) == 1:
            raise director_runtime.TaskStoppedError("任务已暂停")
        return routes, [], []

    monkeypatch.setattr(container, "director_read_routes", paused_once)
    task = _run(store, project)
    assert not task.get("opened_volumes") and not store.get(project["id"])["chapters"][2]["content"]
    store.save_director_task(task["id"], {**task, "status": "queued"})
    asyncio.run(container._run_auto_director(task["id"]))
    assert read == ["v2", "v2"] and store.get(project["id"])["chapters"][2]["content"]


@pytest.mark.parametrize("stopped", ["audit", "prose", "plan"])
def test_a_chapter_goes_on_with_the_plan_it_was_begun_from(book, monkeypatch, stopped):
    """Planned anew after a pause, a chapter was held to scenes nobody had written: 84 points became 65."""
    store, project, _replanned, _seen = book
    plans, held_to, calls = [], [], {"audit": 0, "prose": 0}
    stream, audit = director_runtime.chat_stream, container.chapter_audit

    async def plan(body):
        plans.append(body.chapter_id)
        if stopped == "plan" and len(plans) == 1:
            raise director_runtime.TaskStoppedError("任务已暂停")
        return {"goal": f"第{len(plans)}份计划"}

    async def reads(body):
        calls["audit"] += 1
        held_to.append(next(chapter["plan"]["goal"] for chapter in body.project["chapters"] if chapter["id"] == body.chapter_id))
        if stopped == "audit" and calls["audit"] == 1:
            raise director_runtime.TaskStoppedError("任务已暂停")
        return await audit(body)

    async def writes(settings, messages, **kwargs):
        calls["prose"] += 1
        if stopped == "prose" and calls["prose"] == 1:
            yield _prose(1).split("\n\n")[0] + "\n\n"
            raise director_runtime.TaskStoppedError("任务已暂停")
        async for piece in stream(settings, messages, **kwargs):
            yield piece

    monkeypatch.setattr(container, "chapter_plan", plan)
    monkeypatch.setattr(container, "chapter_audit", reads)
    monkeypatch.setattr(director_runtime, "chat_stream", writes)
    task = _run(store, project)
    assert not store.get(project["id"])["chapters"][0]["content"]
    store.save_director_task(task["id"], {**task, "status": "queued"})
    asyncio.run(container._run_auto_director(task["id"]))
    first = store.get(project["id"])["chapters"][0]
    assert first["content"] and plans.count("c1") == (2 if stopped == "plan" else 1), "nothing was written while it was being planned"
    assert set(held_to[:calls["audit"] - 2]) == {first["plan"]["goal"]}


def test_an_older_plan_gets_its_table_of_measures_before_the_next_chapter(book, monkeypatch):
    store, project, _replanned, _seen = book
    asked = []

    async def scales(current):
        asked.append(sum(bool(chapter["content"]) for chapter in current["chapters"]))
        return {"id": "s", "title": "尺度", "content": "一炷香：烧两刻", "constant": True, "canon": "hard", "source": "scales"}, ["全书的尺度已经定下"]

    monkeypatch.setattr(container, "director_scales", scales)
    task, saved = _run(store, project), store.get(project["id"])
    assert asked == [0] and [entry["source"] for entry in saved["world_entries"]] == ["scales"]
    assert any("全书的尺度已经定下" in str(event.get("message")) for event in task["events"])
    assert all(chapter["content"] for chapter in saved["chapters"])


def test_a_volume_that_cannot_be_read_again_is_written_as_planned(book, monkeypatch):
    store, project, _replanned, _seen = book
    project["planning"]["volumes"] = [
        {"id": "v1", "number": 1, "title": "上", "chapter_start": 1, "chapter_end": 1, "chapters": [_route(1, "找表")]},
        {"id": "v2", "number": 2, "title": "下", "chapter_start": 2, "chapter_end": 3, "chapters": [_route(2, "修船"), _route(3, "出海")]},
    ]
    project = store.save(project["id"], project, reason="volumes")

    async def broken(*_args):
        raise RuntimeError("模拟超时")

    monkeypatch.setattr(container, "director_read_routes", broken)
    task, saved = _run(store, project), store.get(project["id"])
    assert all(chapter["content"] for chapter in saved["chapters"])
    assert any("《下》的规划没有重新核对，照原计划继续" in str(event.get("message")) for event in task["events"])
    calls = []

    async def counted(*args):
        calls.append(args)
        return [], [], []

    monkeypatch.setattr(container, "director_read_routes", counted)
    fresh = store.create("另一本")
    fresh.update(settings={**fresh["settings"], "target_words": 900, "rolling_replan": False}, planning=project["planning"], chapters=[
        {**chapter, "content": "", "summary": "", "route": {"goal": "找表"}} for chapter in project["chapters"]
    ])
    _run(store, store.save(fresh["id"], fresh, reason="fixture"))
    assert calls == [], "the author switched off changing plans on the way"


def test_memory_failure_never_stops_writing_and_is_retried(book, monkeypatch):
    store, project, _replanned, _seen = book
    working = container.chapter_memory

    async def broken(body):
        if body.chapter_id == "c2":
            raise RuntimeError("模拟记忆服务中断")
        return await working(body)

    monkeypatch.setattr(container, "chapter_memory", broken)
    _run(store, project)
    saved = store.get(project["id"])
    assert saved["chapters"][1]["memory_status"] == "quarantined"
    assert saved["chapters"][2]["content"]
    before = [c["content"] for c in saved["chapters"]]

    monkeypatch.setattr(container, "chapter_memory", working)
    _run(store, project)
    saved = store.get(project["id"])
    assert saved["chapters"][1]["memory_status"] == "provisional"
    assert saved["chapters"][1]["execution"]["status"] == "quality_debt"
    assert [c["content"] for c in saved["chapters"]] == before


def test_interrupted_memory_of_accepted_chapters_is_filled_before_writing_on(book):
    store, project, _replanned, seen = book
    saved = store.get(project["id"])
    chapter = saved["chapters"][0]
    chapter["content"] = _prose(1)
    lock_chapter(chapter, actor="editor")
    commit, _ = begin_memory_commit(saved, chapter)
    commit["status"] = chapter["memory_status"] = "state_degraded"
    store.save(project["id"], saved, reason="accepted")
    _run(store, project)
    saved = store.get(project["id"])
    assert saved["chapters"][0]["memory_status"] == "committed"
    assert "provisional" not in saved["chapters"][0]["settlement"]
    assert saved["memory"]["commits"][0]["status"] == "committed"
    assert "第1张潮汐表" in seen[2]


def test_approved_revision_replaces_provisional_memory_without_staling_later_chapters(book):
    store, project, _replanned, _seen = book
    _run(store, project)
    saved = store.get(project["id"])
    chapter = saved["chapters"][1]
    chapter["content"] = _prose(2).replace("第2张潮汐表", "半张海图")
    _apply_director_memory(saved, chapter, {
        "summary": "许澄找到半张海图。",
        "facts": [{"text": "许澄持有半张海图", "evidence": "许澄把半张海图折好"}],
    })
    chapter["memory_status"] = "committed"
    saved = store.save(project["id"], saved, reason="refined")
    texts = [item["text"] for item in saved["memory"]["facts"]]
    assert "许澄持有半张海图" in texts and "许澄持有第2张潮汐表" not in texts
    assert "许澄持有第1张潮汐表" in texts and "许澄持有第3张潮汐表" in texts
    assert "stale_from_chapter" not in saved["memory"]
    assert "provisional" not in saved["chapters"][1]["settlement"]


def test_retiring_a_provisional_fact_restores_the_one_it_replaced():
    project = {"chapters": [{"id": "a", "content": "剑在匣中。"}, {"id": "b", "content": "剑已断了。"}], "memory": {}}
    first, second = project["chapters"]
    _apply_director_memory(project, first, {"facts": [{"text": "剑完好", "evidence": "剑在匣中。"}]})
    old = project["memory"]["facts"][0]
    _apply_director_memory(project, second, {
        "facts": [{"text": "剑已断", "evidence": "剑已断了。", "supersedes_id": old["id"]}],
    })
    assert old["active"] is False
    second["settlement"]["provisional"] = True
    second["content"] = "剑仍在匣中。"
    _apply_director_memory(project, second, {"facts": []})
    assert [(f["text"], f["active"]) for f in project["memory"]["facts"]] == [("剑完好", True)]


# --- previous ending ----------------------------------------------------------

def test_writer_gets_the_real_ending_not_the_plan(tmp_path):
    project = ProjectStore(tmp_path / "ending.db").create("衔接")
    project["chapters"] = [
        {"id": "a", "title": "一", "content": _prose(1), "plan": {"exit_state": "主角被捕"}},
        {"id": "b", "title": "二", "content": ""},
    ]
    ending = previous_ending_text(project, 1)
    assert ending.endswith("推门走进雨里。") and 400 <= len(ending) <= 1000
    assert ending.split("\n")[0] in project["chapters"][0]["content"].split("\n\n")
    prompt = build_prompt(project, {"chapter_id": "b", "mode": "instruction"})
    text = "\n".join(item["content"] for item in prompt.messages)
    assert PREVIOUS_ENDING_TITLE in text and "许澄把第1张潮汐表折好，推门走进雨里。" in text
    assert "仅为原计划" in text
    local = build_prompt(project, {"chapter_id": "b", "mode": "rewrite", "selection": "她停下。"})
    assert PREVIOUS_ENDING_TITLE not in "\n".join(item["content"] for item in local.messages)


def test_closing_state_prefers_what_was_written():
    chapters = [{"content": "正文", "plan": {"exit_state": "计划"}, "summary": "摘要",
                 "settlement": {"closing_state": "实际"}}, {}]
    assert previous_closing_state({"chapters": chapters}, 1) == "实际"
    chapters[0]["settlement"] = {}
    assert previous_closing_state({"chapters": chapters}, 1) == "摘要"
    assert previous_closing_state({"chapters": chapters}, 0) == ""


def test_one_oversized_paragraph_starts_at_a_sentence():
    text = "".join(f"他数到第{i}块砖，墙后传来水声。" for i in range(200))
    ending = previous_ending_text({"chapters": [{"content": text}, {}]}, 1)
    assert len(ending) <= 1000 and ending.startswith("他数到第")


# --- hard findings and reminders ------------------------------------------------

def _past(report):
    return [(i["category"], i["severity"]) for i in report["issues"] if "往事" in i["category"] or "新设定" in i["category"]]


def test_only_a_past_the_book_does_not_know_is_reported():
    base = "许澄推开门，雨声涌进来。" * 20
    assert _past(local_quality_check(base + "他想起灯还亮着，记得水是凉的。", "", 250)) == []
    invented = base + "他记得三年前父亲来过这里。"
    assert _past(local_quality_check(invented, "", 250)) == [("疑似新增往事", "medium")]
    # What happened then is told in the setting; whether this fits is for the critics to say.
    setting = "三年前塘口决堤，她替全塘按过一回手印。"
    assert _past(local_quality_check(base + "“三年前我按过一回，这回不按。”", "", 250, known_context=setting)) == []
    assert _past(local_quality_check(base + "“七年前我按过一回，这回不按。”", "", 250, known_context=setting)) == [("疑似新增往事", "medium")]
    assert _past(local_quality_check(base + "“三天前我在渡口见过他。”", "", 250, known_context=setting)) == [("待确认新设定", "low")]


def test_reminders_lower_the_score_but_do_not_reject_a_chapter():
    local = {"score": 90, "verdict": "revise", "issues": [{"severity": "medium", "category": "疑似新增往事"}]}
    audit = _audit(90, local_checks=local)
    assert _refinement_candidate_passes(audit, {}, 82)
    audit["score"] = 80
    assert audit_failure_reasons(audit, {}, 82) == ["综合 80 分，低于及格线 82 分"]


def test_hard_findings_reject_whatever_the_score():
    ai = _audit(96, [{"severity": "high", "category": "事实", "message": "死人复活", "evidence_verified": True}])
    assert audit_failure_reasons(ai, {}, 80) == ["硬伤：[事实] 死人复活"]
    local = _audit(96, local_checks={"issues": [{"severity": "high", "category": "疑似截断", "message": "半句"}]})
    assert audit_failure_reasons(local, {}, 80) == ["硬伤：[疑似截断] 半句"]
    assert audit_failure_reasons(_audit(96), {"passed": False}, 80) == ["硬契约没有满足"]


def test_unfinished_audit_never_passes():
    result = stable_audit_result("正文", {"score": 95, "verdict": "partial", "issues": []}, PASS_LOCAL)
    assert audit_failure_reasons(result, {}, 60) == ["审校没有完整跑完，不能判定通过"]


def test_self_cleared_finding_costs_nothing():
    result = stable_audit_result(
        "玉佩已经碎了。",
        {"score": 100, "score_scale": 100, "issues": [
            {"severity": "high", "reason": "实际不矛盾", "evidence": ["玉佩已经碎了。"]}]},
        PASS_LOCAL,
    )
    assert result["issues"][0]["severity"] == "low" and result["score"] == 100
    assert penalty_total([{"severity": "low"}]) > 0


# --- one standard, better draft -------------------------------------------------

def _confirm(first: dict, second: dict) -> tuple[dict, list]:
    calls = []

    async def audit(body):
        calls.append(body.config)
        return second

    body = ChapterActionRequest(project={}, chapter_id="c", draft="稿", config={"critic_budget": "auto"})
    return asyncio.run(confirm_revision_audit(audit, body, first, 80)), calls


def test_a_pass_on_a_revision_check_is_confirmed_by_a_full_read():
    check = _audit(90, audit_mode="verify")
    noisy, calls = _confirm(check, _audit(76, audit_mode="full"))
    assert calls == [{"critic_budget": "auto", "force_full_audit": True}]
    assert noisy["score"] == 83 and noisy["score_readings"] == [90, 76]
    assert _refinement_candidate_passes(noisy, {}, 80)
    broken, _ = _confirm(check, _audit(88, [{"severity": "high", "message": "死人复活", "evidence_verified": True}]))
    assert not _refinement_candidate_passes(broken, {}, 80)
    assert _confirm(_audit(90, audit_mode="full"), {})[1] == []
    assert _confirm(_audit(60, audit_mode="verify"), {})[1] == []


def test_close_drafts_are_compared_side_by_side_and_ties_keep_the_old_one():
    calls = []

    def better(old_rank, new_rank, prefer="新稿"):
        async def judge(_settings, messages, **_kwargs):
            calls.append(1)
            first = messages[-1]["content"].split("【候选A】\n")[1]
            if prefer is None:
                return {"winner": "A"}, []  # position bias only: a tie
            return {"winner": "A" if first.startswith(prefer) else "B"}, []

        return asyncio.run(revision_is_better(
            {"draft": "旧稿" * 200, "rank": old_rank}, {"draft": "新稿" * 200, "rank": new_rank},
            plan_brief="", settings={}, completion=judge,
        ))[0]

    assert better((0, -1, 70), (0, 0, 60)) and not better((0, 0, 60), (0, -1, 70))
    assert not better((0, 0, 75), (0, 0, 60)) and calls == []
    assert better((0, 0, 72), (0, 0, 70)) and not better((0, 0, 70), (0, 0, 72), prefer="旧稿")
    assert not better((0, 0, 70), (0, 0, 72), prefer=None)


def test_director_keeps_the_best_draft_when_revisions_get_worse(book, monkeypatch):
    store, project, _replanned, _seen = book
    drafts = []

    async def audit(body):
        if body.chapter_id != "c2":
            return _audit(95)
        drafts.append(body.draft)
        return _audit([70, 45, 40][len(drafts) - 1])

    count = {"n": 0}

    async def stream(_settings, _messages, **kwargs):
        count["n"] += 1
        yield _prose({1: 1, 5: 3}.get(count["n"], 2)).replace("更，", f"更{'又' * (count['n'] - 2)}，", 1)
        kwargs["outcome"].observe({"choices": [{"finish_reason": "stop"}]})

    monkeypatch.setattr(container, "chapter_audit", audit)
    monkeypatch.setattr(director_runtime, "chat_stream", stream)
    _run(store, project, max_revision_attempts=2)
    chapter = store.get(project["id"])["chapters"][1]
    assert len(set(drafts)) == 3
    assert chapter["content"] == drafts[0] and chapter["execution"]["audit_score"] == 70


# --- which draft is better --------------------------------------------------------

def test_rank_counts_hard_findings_of_the_ai_too():
    clean, broken = _audit(70), _audit(75, [{"severity": "high", "evidence_verified": True}])
    text = _prose(1)
    assert _refinement_candidate_rank(text, clean, {}, 80, 900) > _refinement_candidate_rank(text, broken, {}, 80, 900)


def test_context_view_shows_provisional_memory_to_the_next_chapter(book):
    store, project, _replanned, _seen = book
    _run(store, project)
    view = chapter_context(store.get(project["id"]), 2)
    assert any("第2张潮汐表" in item["text"] for item in view["memory"]["facts"])
    assert "第2张潮汐表" in view["memory"]["story_so_far"]
