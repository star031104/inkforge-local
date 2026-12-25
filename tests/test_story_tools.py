"""Expansion features: context report, thread board, plot paths, technique cards,
small issues, audit votes, judge samples, plain-draft trial and adaptations."""
from __future__ import annotations

import asyncio
import json
import re

import pytest
from fastapi.testclient import TestClient

from app.api import container
from app.evaluation import flow_trial
from app.io import adaptation
from app.llm.client import StreamOutcome
from app.main import app
from app.planning.plot_paths import choose_path, chosen_path_brief, propose_paths
from app.review.audit_votes import merge_votes, voted_audit
from app.review.editorial_workflow import rebuild_repair_queue
from app.review.judge_samples import freeze_sample, judge_report, record_run
from app.review.small_issues import (
    record_small_issues, recurring_advice, refresh_small_issues, settle_small_issues, small_issue_board,
)
from app.storage.project_store import ProjectStore
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_contract import render_contract
from app.story.thread_board import apply_action, thread_board
from app.writing.context_builder import build_prompt
from app.writing.context_report import compare_reports, context_report
from app.writing.craft_study import OWN_BOOK, copies_source, render_craft_cards, study_source
from app.writing.requests import ChapterActionRequest
from tests.test_round3_runtime_director import BODY, _install_fakes, _start, _three_chapter_project


def _project(written: int = 3, planned: int = 3, **extra) -> dict:
    chapters = [
        {
            "id": f"c{number}", "title": f"章{number}",
            "content": f"第{number}章，陈默推开仓门，数清了第{number}排粮袋。" * 40 if number <= written else "",
            "summary": f"陈默查到第{number}本账。" if number <= written else "",
            "route": {"title": f"章{number}", "goal": f"目标{number}", "conflict": "仓吏阻拦", "turning_point": f"转折{number}",
                      "ending_hook": f"悬念{number}"},
        }
        for number in range(1, written + planned + 1)
    ]
    return ensure_project_defaults({"id": "p", "title": "书", "chapters": chapters, **extra})


def _completion(result: dict, seen: list | None = None):
    async def run(_settings, messages, **_kwargs):
        if seen is not None:
            seen.append(messages[-1]["content"])
        return json.loads(json.dumps(result)), []
    return run


# -- context report ---------------------------------------------------------

def test_context_report_shows_what_was_sent_and_what_was_not():
    snapshot = {
        "id": "s1", "chapter_id": "c2", "request": {"mode": "instruction"},
        "messages": [
            {"role": "system", "content": "## 不可违背规则\n不得杀人"},
            {"role": "user", "content": "## 章节合同\nC1 目标：查账\n## 不是区块\n仍属合同"},
        ],
        "diagnostics": {"estimated_tokens": 30, "sections": [
            {"name": "不可违背规则", "tokens_before": 5, "tokens_after": 5, "status": "included"},
            {"name": "章节合同", "tokens_before": 20, "tokens_after": 9, "status": "trimmed", "required": True},
            {"name": "人物权威状态", "tokens_before": 50, "tokens_after": 0, "status": "omitted", "reason": "预算不足"},
        ]},
    }
    report = context_report(snapshot)
    sections = {item["name"]: item for group in report["groups"] for item in group["sections"]}
    assert sections["章节合同"]["content"] == "C1 目标：查账\n## 不是区块\n仍属合同"
    assert sections["章节合同"]["group"] == "本章任务" and sections["不可违背规则"]["group"] == "设定与规则"
    assert sections["人物权威状态"]["status"] == "没有发送" and sections["人物权威状态"]["reason"] == "预算不足"
    assert any("上一章的真实结尾" in note for note in report["notes"])
    assert any("被裁剪：章节合同" in note for note in report["notes"])
    changes = compare_reports({"groups": []}, report)
    assert changes[0] == {"name": "章节合同", "before": 0, "after": 9}


def test_context_report_reads_a_real_prompt():
    project = _project(3, 1)
    build = build_prompt(project, {"chapter_id": "c4", "mode": "instruction"})
    report = context_report({"messages": build.messages, "diagnostics": {"sections": build.sections}, "request": {"mode": "instruction"}})
    sent = {item["name"]: item["content"] for group in report["groups"] for item in group["sections"] if item["content"]}
    assert "目标4" in sent["章节合同"]
    # The app adds two cached prefixes under their own heading style.
    prepared = {"messages": [*build.messages, {"role": "system", "content": "【稳定项目前缀】\n规则\n【稳定章节前缀】\n合同"}],
                "diagnostics": {"sections": [{"name": "稳定项目前缀", "required": True, "status": "included"},
                                             {"name": "稳定章节前缀", "required": True, "status": "included"}]}}
    assert context_report(prepared)["notes"] == []
    assert not [note for note in report["notes"] if "必需内容" in note or "没有" in note]


# -- threads ----------------------------------------------------------------

def _thread(title: str, **extra) -> dict:
    return {"id": title, "title": title, "status": "open", "created_chapter_number": 1, "last_advanced_chapter": 1, **extra}


def test_thread_board_and_author_actions_leave_the_original_alone():
    project = _project(memory={"plot_threads": [_thread("玉佩来历"), _thread("账册去向"), _thread("旧案", status="closed")]})
    board = thread_board(project)
    assert board["open_count"] == 2 and board["next_chapter"] == 4
    assert [item["title"] for group in board["groups"] if group["key"] == "closed" for item in group["items"]] == ["旧案"]

    merged = apply_action(project, "merge", "账册去向", target_id="玉佩来历")
    assert thread_board(merged)["open_count"] == 1 and thread_board(project)["open_count"] == 2
    assert thread_board(apply_action(merged, "reopen", "账册去向"))["open_count"] == 2
    assert apply_action(project, "tier", "账册去向", value="minor")["memory"]["plot_threads"][1]["tier"] == "minor"
    with pytest.raises(ValueError):
        apply_action(project, "merge", "玉佩来历", target_id="玉佩来历")
    with pytest.raises(KeyError):
        apply_action(project, "close", "不存在")


# -- plot paths -------------------------------------------------------------

def _paths(numbers, names=("硬闯", "假降")) -> dict:
    return {"paths": [
        {"name": name, "premise": f"{name}的走向", "steps": [
            {"number": number, "goal": f"{name}{number}", "conflict": "冲突", "turning_point": "转折", "ending_hook": "钩子"}
            for number in numbers]}
        for name in names
    ]}


def test_choosing_a_path_changes_only_open_future_routes():
    project = _project(3, 3)
    session = asyncio.run(propose_paths(project, _completion(_paths([4, 5, 6])), span=3))
    assert [item["name"] for item in session["paths"]] == ["硬闯", "假降"]
    assert project["chapters"][3]["route"]["goal"] == "目标4"
    project["plot_paths"] = session
    updated, changed = choose_path(project, session["paths"][1]["id"])
    assert changed == [4, 5, 6]
    assert updated["chapters"][3]["route"]["goal"] == "假降4"
    assert updated["chapters"][2] == project["chapters"][2]
    assert "假降" in chosen_path_brief(updated, 3) and not chosen_path_brief(project, 3)

    project["chapters"][3]["content"] = "已经写了"
    with pytest.raises(ValueError, match="重新推演"):
        choose_path(project, session["paths"][0]["id"])


def test_paths_work_for_hand_added_chapters_without_a_route():
    project = _project(3, 2)
    project["chapters"][2]["volume_id"] = "v1"
    for number, chapter in enumerate(project["chapters"][3:], start=4):
        chapter.pop("route")
        chapter.update(scene_goal=f"手写目标{number}", plan={"goal": "", "scene_beats": []})
    seen: list[str] = []
    project["plot_paths"] = asyncio.run(propose_paths(project, _completion(_paths([4, 5]), seen), span=3))
    assert "手写目标4" in seen[0] and not project["chapters"][3].get("route")
    updated, changed = choose_path(project, project["plot_paths"]["paths"][0]["id"])
    assert changed == [4, 5]
    assert "硬闯4" in render_contract(updated["chapters"][3]) and "手写目标4" not in render_contract(updated["chapters"][3])


def test_incomplete_paths_are_rejected():
    with pytest.raises(ValueError, match="两条以上"):
        asyncio.run(propose_paths(_project(3, 3), _completion(_paths([4, 6])), span=3))
    with pytest.raises(ValueError, match="没有可以推演"):
        asyncio.run(propose_paths(_project(3, 0), _completion(_paths([4])), span=3))


# -- technique cards --------------------------------------------------------

SOURCE = "".join(
    f"雨落在第{number}级石阶上，沈砚没有回头，只把伞往左边偏了半寸。老人咳了一声，说今年的茶不好。\n\n" for number in range(1, 60)
)


def test_study_keeps_techniques_and_drops_copied_text():
    project = _project(references=[{"id": "r1", "name": "范文", "kind": "style", "text": SOURCE}])
    quote = "沈砚没有回头，只把伞往左边偏了半寸"
    card = asyncio.run(study_source(project, ["r1"], _completion({
        "structure": "先给小动作，再给反应", "pacing": "沈砚没有回头，只把伞往左边偏了半寸", "techniques": [
            {"name": "动作代替表态", "how": "用一个微小动作说明立场", "when": "两人不便明说时", "quote": quote},
            {"name": "照抄", "how": "写沈砚没有回头只把伞往左边偏了半寸", "quote": quote},
            {"name": "编造", "how": "写得很好", "quote": "这句话原文里根本没有出现过"},
        ], "avoid": ["每段都用"],
    })))
    assert [item["name"] for item in card["techniques"]] == ["动作代替表态"]
    assert card["pacing"] == "" and card["structure"] and not card["enabled"]
    assert copies_source(quote, re.sub(r"\W", "", SOURCE))

    project["craft_studies"] = [card]
    assert render_craft_cards(project) == ""
    card["enabled"] = True
    prompt = build_prompt(project, {"chapter_id": "c4", "mode": "instruction"}).messages
    text = "\n".join(item["content"] for item in prompt)
    assert "用一个微小动作说明立场" in text and "范文" not in render_craft_cards(project) and quote not in render_craft_cards(project)
    project["settings"]["craft_study"] = False
    prompt = build_prompt(project, {"chapter_id": "c4", "mode": "instruction"}).messages
    assert "用一个微小动作说明立场" not in "\n".join(item["content"] for item in prompt)


def test_study_needs_enough_text():
    with pytest.raises(ValueError, match="至少需要"):
        asyncio.run(study_source(_project(), [OWN_BOOK], _completion({})))


# -- small issues -----------------------------------------------------------

def _accepted(project: dict, index: int, quote: str = "") -> None:
    project["chapters"][index]["execution"] = {"status": "accepted", "issues": [
        {"category": "对白", "severity": "medium", "message": f"第{index + 1}章对白太直白", "suggestion": "让人物绕开重点", "evidence": [quote]},
        {"category": "事实", "severity": "high", "message": "硬伤"},
    ]}
    record_small_issues(project, index)


def test_small_issues_recur_as_advice_and_close_when_fixed():
    project = _project(3, 1)
    for index in range(2):
        _accepted(project, index, f"数清了第{index + 1}排粮袋")
    assert recurring_advice(project, 3) == ""
    _accepted(project, 2)
    advice = recurring_advice(project, 3)
    assert "最近 3 章都出现过" in advice and "第3章对白太直白" in advice and "绕开重点" not in advice
    assert "近期反复出现的小问题" in "\n".join(
        item["content"] for item in build_prompt(project, {"chapter_id": "c4", "mode": "instruction"}).messages)
    assert small_issue_board(project)["counts"]["open"] == 3
    assert record_small_issues(project, 0) == 1 and len(project["small_issues"]) == 3

    project["chapters"][0]["content"] = "整章重写了。"
    refresh_small_issues(project)
    assert small_issue_board(project)["counts"]["fixed"] == 1


def test_queued_small_issue_survives_a_queue_rebuild():
    project = _project(3)
    _accepted(project, 0)
    project["chapters"][0]["authority_state"] = "locked"
    updated, changed = settle_small_issues(project, [project["small_issues"][0]["id"]], "queue")
    assert changed == 1 and project["small_issues"][0]["status"] == "open"
    rebuild_repair_queue(updated)
    assert [item["status"] for item in updated["repair_queue"] if item.get("source") == "质量债"] == ["queued"]
    dismissed, _ = settle_small_issues(project, [project["small_issues"][0]["id"]], "dismiss")
    assert dismissed["small_issues"][0]["status"] == "dismissed" and not dismissed["repair_queue"]


# -- votes ------------------------------------------------------------------

def _issue(message: str, severity: str = "high", category: str = "逻辑", quote: str = "") -> dict:
    return {"category": category, "severity": severity, "message": message, "evidence": [quote] if quote else []}


def test_votes_keep_shared_findings_and_demote_single_ones():
    shared = "他昨夜已经离开咸阳城"
    readings = [
        {"score": 70, "issues": [_issue("人物不可能同时在两地", quote=shared), _issue("节奏拖沓", "medium", "节奏")]},
        {"score": 88, "issues": [_issue("行踪前后矛盾", quote=shared), _issue("县令不知道密信", category="知情", quote="县令提起那封密信")]},
        {"score": 84, "issues": [_issue("县令怎么会知情", category="知情", quote="县令提起那封密信")]},
    ]
    merged = merge_votes(readings)
    found = {item["message"]: item for item in merged["issues"]}
    assert merged["score"] == 84 and merged["score_readings"] == [70, 88, 84]
    assert found["人物不可能同时在两地"]["severity"] == "high"
    assert found["节奏拖沓"]["severity"] == "low" and found["节奏拖沓"]["vote_note"]
    assert found["县令不知道密信"]["severity"] == "high"
    assert readings[0]["issues"][1]["severity"] == "medium"


def test_votes_fall_back_to_the_main_reading():
    calls = []

    async def audit(body):
        calls.append(bool(body.config.get("force_full_audit")))
        if len(calls) == 1:
            raise RuntimeError("超时")
        return {"score": 80, "issues": [_issue("只有一次提出")]}

    body = ChapterActionRequest(project=_project(), chapter_id="c1", draft="正文")
    result = asyncio.run(voted_audit(audit, body, 3))
    assert calls == [True, True, False] and result["issues"][0]["severity"] == "high"
    assert "force_full_audit" not in body.config


# -- judge samples ----------------------------------------------------------

def test_judge_samples_report_spread_and_model_shift():
    project = _project()
    sample = freeze_sample(project, "c1")
    with pytest.raises(ValueError, match="已经是样章"):
        freeze_sample(project, "c1")
    for score, model in ((80, "旧"), (84, "旧"), (95, "新"), (93, "新")):
        record_run(project, sample["id"], {"score": score, "issues": []}, model)
    report = judge_report(project)
    assert report["samples"][0]["spread"] == 2 and report["samples"][0]["shift"] == 12
    assert any("重新校准" in note for note in report["notes"])
    with pytest.raises(ValueError):
        record_run(project, sample["id"], {"score": 60, "fallback": True}, "新")


# -- plain draft trial ------------------------------------------------------

def test_direct_draft_uses_the_same_plan_and_no_later_text(monkeypatch):
    project = _project(3, 1)
    seen: list[str] = []

    async def stream(_settings, messages, options=None):
        seen.append(messages[-1]["content"])
        return "陈默把账册合上。" * 200, StreamOutcome()

    monkeypatch.setattr(flow_trial, "stream_prose", stream)
    trial = asyncio.run(flow_trial.write_direct_draft(project, 1))
    assert trial["first"] and trial["choice"] == ""
    assert "目标2" in seen[0] and "第1排粮袋" in seen[0]
    assert "第2排粮袋" not in seen[0] and "第3本账" not in seen[0]
    with pytest.raises(ValueError, match="还没有正文"):
        asyncio.run(flow_trial.write_direct_draft(project, 3))


# -- adaptation -------------------------------------------------------------

def test_interactive_export_is_safe_and_has_one_canonical_choice():
    project = _project()
    data = adaptation._clean_interactive({"passages": [{"text": "</script><b>门开了", "choices": [
        {"label": "进", "result": "", "canonical": True}, {"label": "退", "result": "退回", "canonical": True}]}]})
    assert [item["canonical"] for item in data[0]["choices"]] == [True, False]
    stored = adaptation.save_adaptation({}, "interactive", "c1", {"data": data, "source_hash": "x"})
    name, media, content = adaptation.export_adaptation(project, stored, "interactive", [])
    assert name.endswith(".html") and media.startswith("text/html")
    assert "</script><b>" not in content and content.count("</script>") == 2
    assert adaptation.adaptation_status(project, stored)[0]["formats"] == {"interactive": "stale"}
    with pytest.raises(ValueError):
        adaptation.export_adaptation(project, stored, "script", [])


# -- HTTP -------------------------------------------------------------------

def test_story_tool_routes(monkeypatch, tmp_path):
    store = ProjectStore(tmp_path / "tools.db")
    monkeypatch.setattr(container, "store", store)
    monkeypatch.setattr(container, "structured_completion", _completion(
        {"scenes": [{"heading": "内·仓廪·夜", "beats": [{"type": "dialogue", "who": "陈默", "text": "开门。"}]}]}))
    created = store.create("书")
    saved = store.save(created["id"], _project(memory={"plot_threads": [_thread("玉佩来历")]}) | {"id": created["id"]})
    with TestClient(app) as client:
        board = client.post("/api/threads/action", json={"project": saved, "action": "close", "thread_id": "玉佩来历"})
        assert board.status_code == 200 and board.json()["board"]["open_count"] == 0
        assert client.post("/api/threads/action", json={"project": saved, "action": "close", "thread_id": "无"}).status_code == 404
        assert client.post("/api/craft-study", json={"project": saved, "source_ids": ["无"]}).status_code == 422
        assert client.post("/api/small-issues/board", json={"project": saved}).json()["arcs"] == []
        frozen = client.post("/api/judge-samples/freeze", json={"project": saved, "chapter_id": "c1"})
        assert len(frozen.json()["samples"]) == 1
        assert client.get("/api/context-report/none").status_code == 404
        base = f"/api/projects/{saved['id']}/adaptations"
        made = client.post(f"{base}/script/c1")
        assert made.status_code == 200 and made.json()["chapters"][0]["formats"] == {"script": "ready"}
        exported = client.get(f"{base}/script/download")
        assert "**陈默**：开门。" in exported.text and "attachment" in exported.headers["content-disposition"]
        assert client.get(f"{base}/storyboard/download").status_code == 422


def test_director_votes_on_first_drafts_and_records_small_issues(monkeypatch, tmp_path):
    store = ProjectStore(tmp_path / "director.db")
    monkeypatch.setattr(container, "store", store)
    monkeypatch.setattr(container, "_launch_director", lambda _task_id: None)
    project = _three_chapter_project(store)
    project["settings"].update(
        audit_votes=3, rolling_replan=False, dialogue_rehearsal="off", literary_review=False, plan_review=False,
    )
    project = store.save(project["id"], project, reason="settings")
    texts = iter(f"第{n}夜，灯芯爆了一下。" + BODY.replace("许澄", f"许澄在第{n}间屋里") + "她推门走进雨里。" for n in range(1, 30))

    async def structured(_settings, _messages, **_kwargs):
        return {"rewrites": []}, []

    _install_fakes(monkeypatch, lambda: next(texts), structured)
    audits: list[str] = []

    async def audit(body):
        audits.append(body.chapter_id)
        return {
            "score": 90, "verdict": "pass", "requires_review": False, "revision_brief": "", "hook_status": [],
            "issues": [{"category": "对白", "severity": "medium", "message": "对白太直白", "suggestion": "绕开重点",
                        "evidence": ["她推门走进雨里"]}],
        }

    monkeypatch.setattr(container, "chapter_audit", audit)
    task_id = _start(store, project)
    asyncio.run(container._run_auto_director(task_id))

    saved = store.get(project["id"])
    assert store.get_director_task(task_id)["status"] == "completed"
    assert [audits.count(chapter["id"]) for chapter in saved["chapters"]] == [3, 3, 3]
    assert [item["chapter_id"] for item in saved["small_issues"]] == [chapter["id"] for chapter in saved["chapters"]]
    assert {item["quote"] for item in saved["small_issues"]} == {"她推门走进雨里"}
