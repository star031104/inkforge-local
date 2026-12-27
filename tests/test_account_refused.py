"""An account without money ends a run; no optional step may pass over it."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

import app.director.service as director_runtime
from app.api import container
from app.llm import client
from app.llm.errors import AccountRefused, account_trouble, planning_exception_detail, stop_when_refused
from app.llm.together import all_answers, every_outcome
from app.review.focused_critics import run_focused_critics
from app.review.tightening import tighten
from app.storage.project_store import ProjectStore

CLOUD = {"base_url": "https://api.example.com/v1", "model": "m", "request_retry_attempts": 1}
EMPTY = (402, {"error": {"message": "Insufficient Balance", "type": "unknown_error", "param": None, "code": "invalid_request_error"}})
BUSY = (429, {"error": {"message": "Rate limit reached for requests", "code": "rate_limit_exceeded"}})
DRAFT = "雨停了。许澄把潮汐表折好，放进怀里。\n\n他推开门，走进巷子。巷子里没有人，灯也灭了。"


def _error(status: int, body: object) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://api.example.com/v1/chat/completions")
    return httpx.HTTPStatusError(f"Client error '{status}'", request=request, response=httpx.Response(status, json=body, request=request))


@pytest.fixture
def provider(monkeypatch):
    """An endpoint that answers with what ``state["answer"]`` says; the requests are counted."""
    state = {"answer": EMPTY, "asked": 0}
    original = httpx.AsyncClient

    def handler(_request):
        state["asked"] += 1
        status, body = state["answer"]
        if status != 200:
            return httpx.Response(status, json=body)
        choice = {"choices": [{"delta": {"content": body}, "message": {"content": body}, "finish_reason": "stop"}]}
        return httpx.Response(200, text=f"data: {json.dumps(choice)}\n\ndata: [DONE]\n\n")

    monkeypatch.setattr(client.httpx, "AsyncClient", lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(handler)))
    return state


@pytest.mark.parametrize("status, body, says", [
    (*EMPTY, "余额不足（HTTP 402）"),
    (429, {"error": {"code": "1113", "message": "余额不足或无可用资源包,请充值。"}}, "余额不足（1113）"),
    (429, {"error": {"code": "insufficient_quota", "message": "You exceeded your current quota"}}, "余额不足（HTTP 429）"),
    (403, {"code": 30001, "message": "Sorry, your account balance is insufficient"}, "余额不足（30001）"),
    (400, {"error": {"code": "Arrearage", "message": "Access denied, please make sure your account is in good standing."}}, "余额不足（HTTP 400）"),
    (401, {"error": {"message": "Authentication Fails"}}, "API Key（HTTP 401）"),
])
def test_an_empty_account_is_known_by_what_the_provider_says(status, body, says):
    assert says in account_trouble(_error(status, body))
    assert says in planning_exception_detail(_error(status, body))


@pytest.mark.parametrize("status, body", [
    BUSY, (500, {"error": {"message": "server error"}}), (403, {"message": "model is not open to you"}), (400, {"error": "bad schema"}),
])
def test_a_fault_that_may_pass_is_no_trouble_with_the_account(status, body):
    assert account_trouble(_error(status, body)) == ""


def test_a_step_that_may_be_left_out_is_not_left_out_for_want_of_money(provider):
    async def step(in_a_run: bool):
        if in_a_run:
            stop_when_refused()
        return await tighten("雨夜", DRAFT, settings=CLOUD, completion=container.structured_completion)

    # By hand the text stays as it is; the next thing the author asks for says why.
    assert asyncio.run(step(False)).draft == DRAFT
    with pytest.raises(AccountRefused, match="余额不足（HTTP 402）"):
        asyncio.run(step(True))
    provider["answer"] = BUSY
    assert asyncio.run(step(True)).draft == DRAFT


def test_what_went_wrong_is_told_in_words_an_author_can_read(provider):
    async def ask():
        return await client.chat_once(CLOUD, [{"role": "user", "content": "写一句"}])

    with pytest.raises(httpx.HTTPStatusError) as failed:
        asyncio.run(ask())
    assert "余额不足" in str(failed.value) and "http" not in str(failed.value)


def test_an_audit_in_which_nobody_answered_says_why(provider):
    provider["answer"] = BUSY
    with pytest.raises(RuntimeError, match="全部分类审计调用均失败.*请求过于频繁"):
        asyncio.run(run_focused_critics(
            CLOUD, {"characters": "许澄：守灯人", "contract": "许澄出门"}, DRAFT, completion=container.structured_completion, budget="full",
        ))


def test_a_refusal_goes_before_the_other_errors_and_waits_for_all_answers():
    ended = []

    async def job(error: BaseException | None, turns: int):
        for _ in range(turns):
            await asyncio.sleep(0)
        ended.append(turns)
        if error:
            raise error
        return turns

    outcomes = asyncio.run(every_outcome(job(ValueError("坏的 JSON"), 1), job(None, 2)))
    assert isinstance(outcomes[0], ValueError) and outcomes[1] == 2
    ended.clear()
    with pytest.raises(AccountRefused):
        asyncio.run(all_answers(CLOUD, [lambda: job(ValueError("坏的 JSON"), 1), lambda: job(AccountRefused("余额不足"), 2), lambda: job(None, 3)]))
    assert ended == [1, 2, 3]


def test_a_run_stops_at_the_step_that_got_no_answer_and_goes_on_from_there(monkeypatch, tmp_path, provider):
    store = ProjectStore(tmp_path / "empty.db")
    monkeypatch.setattr(container, "store", store)
    monkeypatch.setattr(container, "_launch_director", lambda _task_id: None)
    project = store.create("潮汐")
    project["settings"] = {**project["settings"], **CLOUD, "target_words": 900}
    project["chapters"] = [
        {"id": "c1", "title": "第一张", "content": "", "route": {"goal": "找到第一张潮汐表", "ending_hook": "推门走进雨里"}},
    ]
    project = store.save(project["id"], project, reason="fixture")
    written = []

    async def plan(_body):
        return {"goal": "找到潮汐表", "exit_state": "计划里的结尾"}

    async def audit(_body):
        return {
            "score": 95, "verdict": "pass", "requires_review": False, "issues": [],
            "local_checks": {"score": 100, "verdict": "pass", "issues": []},
        }

    async def stream(_settings, _messages, **kwargs):
        written.append(1)
        yield "\n\n".join([
            *(f"第{turn}更，许澄核对纸纹、墨迹和日期，线索因此向码头推进{turn}步。" for turn in range(1, 30)), "许澄把第一张潮汐表折好，推门走进雨里。",
        ])
        kwargs["outcome"].observe({"choices": [{"finish_reason": "stop"}]})

    async def staged(*_args, **_kwargs):
        return {"summary": "许澄找到第一张潮汐表。", "facts": [], "scene_settlement": {"closing_state": "许澄出门"}}

    monkeypatch.setattr(container, "chapter_plan", plan)
    monkeypatch.setattr(container, "chapter_audit", audit)
    monkeypatch.setattr(director_runtime, "chat_stream", stream)
    monkeypatch.setattr(director_runtime, "_director_candidate_gate_failures", lambda *_args: [])
    monkeypatch.setattr("app.review.memory_service.extract_staged_memory", staged)
    task = store.create_director_task(project["id"], {
        "phase": "chapters", "chapter_index": 0, "status": "queued", "task_type": "writing",
        "config": {"quality_threshold": 78, "max_revision_attempts": 0, "target_words": 900, "continue_on_quality_debt": True},
    })

    asyncio.run(container._run_auto_director(task["id"]))
    stopped = store.get_director_task(task["id"])
    assert (stopped["status"], stopped["failure_kind"]) == ("paused", "account")
    assert "余额不足（HTTP 402）" in stopped["error"] and "不会重来" in stopped["events"][-1]["message"]
    assert store.get(project["id"])["chapters"][0]["content"] == "" and written

    drafts, provider["answer"] = len(written), (200, "{}")
    asyncio.run(container.director_runtime.resume(task["id"]))
    asyncio.run(container._run_auto_director(task["id"]))
    done = store.get_director_task(task["id"])
    assert done["status"] == "completed", done.get("error")
    assert "第一张潮汐表折好" in store.get(project["id"])["chapters"][0]["content"] and len(written) == drafts
