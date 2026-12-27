"""Round 3: director-runtime integration — candidate checkpoint resume, rolling
re-plan save-conflict replay, hook ledger settlement and risk exposure."""
from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.api import container
import app.director.service as director_runtime
from app.storage.project_store import ProjectStore
from app.planning import rolling_replan as replan_module
from app.planning.whole_route import WHOLE_ROUTE_SCHEMA
from app.review.chapter_edits import ChapterEdit
from tests.test_workflow_integration import _planned_project

BODY = "\n\n".join(
    f"雨水沿着第{i}扇旧窗滑下，许澄核对纸纹、墨迹和日期，线索因此向码头推进。" for i in range(1, 36)
)


def _three_chapter_project(store: ProjectStore) -> dict:
    project = store.create("三章导演")
    project["settings"]["target_words"] = 300
    routes = [
        {
            "id": f"route-{n}", "number": n, "title": f"第{n}章标题",
            "goal": f"原目标{n}", "conflict": f"原阻力{n}", "turning_point": f"原转折{n}",
            "ending_hook": f"潮汐表背面写着码头编号{n}", "must_keep": [], "must_avoid": [],
        }
        for n in (1, 2, 3)
    ]
    project["planning"] = {
        "master": {"theme": "记忆与选择"},
        "volumes": [{
            "id": "volume-1", "number": 1, "title": "雨夜来信", "chapter_start": 1, "chapter_end": 3,
            "goal": "主角确认旧信来自失踪者", "ending_state": "主角决定追查寄信地点", "chapters": routes,
        }],
    }
    return store.save(project["id"], project, reason="fixture")


def _install_fakes(monkeypatch, stream_texts, structured):
    async def fake_stream(*_args, **kwargs):
        yield stream_texts()
        kwargs["outcome"].observe({"choices": [{"finish_reason": "stop"}]})

    async def fake_plan(body):
        return {"goal": "确认旧信来源", "beats": ["检查纸张"], "ending_state": "决定前往废弃码头"}

    async def passing_audit(body):
        return {
            "score": 96, "verdict": "pass", "requires_review": False, "issues": [], "revision_brief": "",
            "risk": {"score": 10, "level": "low", "reasons": ["首次审计（+10）"], "budget_used": "merged", "calls": 1},
            "hook_status": [],
        }

    async def fake_memory(body):
        return {"summary": "许澄决定前往码头。", "story_so_far": "许澄查到码头。", "character_updates": [],
                "facts": [], "plot_threads": [], "timeline": [], "relationship_updates": [],
                "continuity_notes": [], "description_updates": [], "scene_settlement": {}}

    monkeypatch.setattr(container, "chapter_plan", fake_plan)
    monkeypatch.setattr(container, "chapter_audit", passing_audit)
    monkeypatch.setattr(container, "chapter_memory", fake_memory)
    monkeypatch.setattr(director_runtime, "chat_stream", fake_stream)
    monkeypatch.setattr(director_runtime, "run_structured_completion", structured)
    monkeypatch.setattr(director_runtime, "_director_candidate_gate_failures", lambda *_args: [])


def _start(store, project) -> str:
    with TestClient(main.app) as client:
        response = client.post(
            f"/api/director/projects/{project['id']}/write-planned",
            json={"quality_threshold": 50, "max_revision_attempts": 0, "continue_on_quality_debt": True},
        )
    assert response.status_code == 200, response.text
    return response.json()["task"]["id"]


@pytest.fixture()
def store(monkeypatch, tmp_path):
    store = ProjectStore(tmp_path / "round3.db")
    monkeypatch.setattr(container, "store", store)
    monkeypatch.setattr(container, "_launch_director", lambda _task_id: None)
    return store


def test_resume_reuses_finished_candidate_selection_without_regenerating(monkeypatch, store):
    project = _planned_project(store)
    project["settings"].update(candidate_count=2, rolling_replan=False, dialogue_rehearsal="off")
    project = store.save(project["id"], project, reason="settings")
    calls = {"stream": 0}

    def never():
        calls["stream"] += 1
        raise AssertionError("candidate drafts must not be regenerated on resume")

    async def structured(settings, messages, **kwargs):
        raise AssertionError("no judge call expected when a selection exists")

    _install_fakes(monkeypatch, never, structured)
    task_id = _start(store, project)
    chapter_id = store.get(project["id"])["chapters"][0]["id"]
    task = store.get_director_task(task_id)
    first, second = "灯芯爆了一下。" + BODY + "她推门走进雨里。", "她深吸一口气。" + BODY + "她推门走进雨里。"
    task["chapter_candidates"] = {"chapter_id": chapter_id, "drafts": [first, second], "selected": 0}
    store.save_director_task(task_id, task)

    asyncio.run(container._run_auto_director(task_id))

    task = store.get_director_task(task_id)
    assert task["status"] == "completed", task.get("message")
    assert calls["stream"] == 0
    assert store.get(project["id"])["chapters"][0]["content"].startswith("灯芯爆了一下。")
    assert any("沿用已比较完成" in event.get("message", "") for event in task["events"])


def test_resume_generates_only_missing_candidates(monkeypatch, store):
    project = _planned_project(store)
    project["settings"].update(candidate_count=2, rolling_replan=False, dialogue_rehearsal="off")
    project = store.save(project["id"], project, reason="settings")
    generated = []

    def new_candidate():
        generated.append(1)
        return "灯芯爆了一下。" + BODY + "她把潮汐表折好，推门走进雨里。"

    async def structured(settings, messages, **kwargs):
        user = messages[-1]["content"]
        if "【候选A】" in user:
            a = user.split("【候选A】")[1].split("【候选B】")[0]
            return {"winner": "A" if "灯芯" in a else "B", "reasons": ["开场更具体"]}, []
        return {"rewrites": []}, []

    _install_fakes(monkeypatch, new_candidate, structured)
    task_id = _start(store, project)
    chapter_id = store.get(project["id"])["chapters"][0]["id"]
    task = store.get_director_task(task_id)
    task["chapter_candidates"] = {
        "chapter_id": chapter_id, "drafts": ["她深吸一口气。" + BODY + "她推门走进雨里。"],
    }
    store.save_director_task(task_id, task)

    asyncio.run(container._run_auto_director(task_id))

    task = store.get_director_task(task_id)
    assert task["status"] == "completed", task.get("message")
    assert len(generated) == 1
    assert len(task["chapter_candidates"]["drafts"]) == 2
    assert task["chapter_candidates"]["selected"] == 1


def test_rolling_replan_conflict_replays_only_untouched_fields(monkeypatch, store):
    project = _three_chapter_project(store)
    project["settings"].update(
        candidate_count=1, rolling_replan=True, rolling_replan_window=2, dialogue_rehearsal="off",
        antislop_enabled=False, hook_ledger=True,
    )
    project = store.save(project["id"], project, reason="settings")
    monkeypatch.setattr(replan_module, "route_issues", lambda *_a: [""] * 3)
    replans = {"count": 0}

    def draft():
        return "她推开门。" + BODY + "潮汐表背面写着码头编号，她听见门外的脚步声？"

    async def structured(settings, messages, **kwargs):
        if kwargs.get("schema") is WHOLE_ROUTE_SCHEMA:
            return {"chapters": [{"chapter": number, "verdict": "change", "lines": []} for number in (2, 3)]}, []
        if "分卷编辑" in messages[0]["content"]:
            replans["count"] += 1
            if replans["count"] == 1:
                # The author edits chapter 3's goal while the planner is thinking.
                latest = store.get(project["id"])
                for chapter in latest["chapters"]:
                    if chapter.get("route_id") == "route-3":
                        chapter["route"]["goal"] = "作者亲改的目标"
                for route in latest["planning"]["volumes"][0]["chapters"]:
                    if route["id"] == "route-3":
                        route["goal"] = "作者亲改的目标"
                store.save(project["id"], latest, reason="author-edit")
                return {"conflicts": [
                    {"code": "2.goal", "quote": "原目标2", "fact": "许澄决定前往码头", "rewrite": "前往码头，追查编号的来历"},
                    {"code": "3.goal", "quote": "原目标3", "fact": "许澄决定前往码头", "rewrite": "模型想让人前往码头"},
                ]}, []
            return {"conflicts": []}, []
        return {}, []

    _install_fakes(monkeypatch, draft, structured)
    task_id = _start(store, project)
    asyncio.run(container._run_auto_director(task_id))

    task = store.get_director_task(task_id)
    saved = store.get(project["id"])
    assert task["status"] == "completed", task.get("message")
    goals = {chapter["route_id"]: chapter["route"]["goal"] for chapter in saved["chapters"]}
    assert goals["route-2"] == "前往码头，追查编号的来历"
    assert goals["route-3"] == "作者亲改的目标"
    history = task["replan_history"][0]["changes"]
    assert [item["chapter"] for item in history] == [2]
    # Hook ledger: every accepted chapter recorded its planned ending hook.
    ledger = saved["memory"]["hook_ledger"]
    assert sorted(item["origin_chapter"] for item in ledger) == [1, 2, 3]
    assert "hook_debts" in task
    assert task["last_critic_risk"]["budget_used"] == "merged"


@pytest.mark.parametrize("mended, passes", [(3, True), (1, False)])
def test_a_new_chapter_goes_on_from_its_best_draft(monkeypatch, store, mended, passes):
    """Its revisions were used up, one of three faults was left, and it went into the book with all it had got wrong last."""
    faults = {"白灯": "红灯", "九级": "七级", "左脚": "右脚"}
    project = _planned_project(store)
    project["settings"].update(
        candidate_count=1, rolling_replan=False, dialogue_rehearsal="off", antislop_enabled=False, literary_review=False, tighten=False,
    )
    project = store.save(project["id"], project, reason="settings")
    left = [*faults][:mended]

    def draft():
        return "她把白灯挂上去。\n\n台阶有九级。\n\n她的左脚伤着。\n\n" + BODY + "\n\n她推门走进雨里。"

    async def audit(body):
        lines = body.draft.split("\n\n")
        found = [
            {"severity": "medium", "category": "设定", "message": f"{word}写错了", "suggestion": "", "checker": "world", "issue_id": word,
             "evidence_verified": True, "evidence": [{"id": f"P{number}-S1", "quote": word}], "authority_evidence": f"前面写明了是{right}"}
            for word, right in faults.items() for number, line in enumerate(lines, start=1) if word in line
        ]
        return {"score": 100 - 12 * len(found), "verdict": "pass" if len(found) < 2 else "revise", "requires_review": False, "issues": found,
                "revision_brief": "", "local_checks": {"issues": []}, "hook_status": [], "audit_mode": "full"}

    async def mend(_title, text, *_args, **_options):
        word = left.pop(0) if left else ""
        return ChapterEdit(text.replace(word, faults[word]), 1) if word else ChapterEdit(text)

    async def structured(settings, messages, **kwargs):
        return {}, []

    _install_fakes(monkeypatch, draft, structured)
    monkeypatch.setattr(container, "chapter_audit", audit)
    monkeypatch.setattr("app.director.prose.edit_chapter", mend)
    with TestClient(main.app) as client:
        response = client.post(
            f"/api/director/projects/{project['id']}/write-planned",
            json={"quality_threshold": 85, "max_revision_attempts": 0, "continue_on_quality_debt": True},
        )
    task_id = response.json()["task"]["id"]
    asyncio.run(container._run_auto_director(task_id))

    task, [chapter, *_] = store.get_director_task(task_id), store.get(project["id"])["chapters"]
    said = [event.get("message", "") for event in task["events"]]
    assert [word for word in faults if word in chapter["content"]] == [*faults][mended:]
    assert any(
        ("64 分改到 100 分，过审了" if passes else "64 分改到 76 分，还没有过线，改好的几处都留下") in line for line in said
    ), said
    assert chapter["authority_state"] == ("locked" if passes else "reviewed")
