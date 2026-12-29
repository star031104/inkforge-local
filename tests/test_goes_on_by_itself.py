"""A book is written overnight: a service that is away for ten minutes, or two answers nobody can use, do not end the night."""
from __future__ import annotations

import asyncio
import sqlite3
import sys

import httpx
import pytest

from app.api import container
from app.core import awake
from app.core.routing import ServiceError
from app.director import again
from app.director.common import TaskStoppedError
from app.llm.budget import ContextBudgetError
from app.llm.client import ModelContentFilteredError
from app.llm.errors import AccountRefused
from app.storage.project_service import ProjectConflictError
from app.storage.project_store import ProjectStore
from tests.test_round3_runtime_director import BODY, _install_fakes, _start, _three_chapter_project


@pytest.fixture()
def store(monkeypatch, tmp_path):
    store = ProjectStore(tmp_path / "again.db")
    monkeypatch.setattr(container, "store", store)
    monkeypatch.setattr(container, "_launch_director", lambda _task_id: None)
    return store


def _status(code: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://model.example/v1")
    return httpx.HTTPStatusError("no", request=request, response=httpx.Response(code, request=request))


def _wrapped(cause: BaseException) -> ServiceError:
    try:
        raise ServiceError(502, "章节规划失败") from cause
    except ServiceError as exc:
        return exc


@pytest.mark.parametrize(("failure", "kind"), [
    (httpx.ConnectError("no route"), "service"), (httpx.ReadTimeout("slow"), "service"), (asyncio.TimeoutError(), "service"),
    (_status(503), "service"), (_status(429), "service"), (_wrapped(httpx.ConnectError("no route")), "service"),
    (ValueError("模型响应中没有 JSON 对象"), "answer"), (TypeError("unhashable type: 'list'"), "answer"),
    (_wrapped(ValueError("缺少必要字段")), "answer"), (ProjectConflictError("作品已更新"), "answer"),
    (sqlite3.OperationalError("database is locked"), "answer"),
    (_status(400), ""), (_status(404), ""), (AccountRefused("余额不足"), ""), (_wrapped(AccountRefused("余额不足")), ""),
    (ModelContentFilteredError("敏感"), ""), (ContextBudgetError("放不下"), ""), (TaskStoppedError("任务已暂停"), ""),
    (ServiceError(404, "作品已被删除"), ""), (OSError("disk full"), ""),
])
def test_what_is_worth_another_try(failure, kind):
    assert again.kind_of(failure) == kind


def _book(monkeypatch, store, failures) -> tuple[str, list[int], list[str]]:
    """A book of three chapters whose plans fail as ``failures`` says, chapter by chapter; what the run rested, and what it planned."""
    project = _three_chapter_project(store)
    project["settings"].update(rolling_replan=False, dialogue_rehearsal="off")
    project = store.save(project["id"], project, reason="settings")
    rested: list[int] = []
    planned: list[str] = []

    async def structured(settings, messages, **kwargs):
        return {"rewrites": []}, []

    _install_fakes(monkeypatch, lambda: "灯芯爆了一下。" + BODY + "她推门走进雨里。", structured)
    plan = container.chapter_plan

    async def shaky_plan(body):
        chapter = next(index for index, item in enumerate(store.get(project["id"])["chapters"]) if item["id"] == body.chapter_id)
        if failures[chapter]:
            raise failures[chapter].pop(0)
        planned.append(body.chapter_id)
        return await plan(body)

    async def rest(seconds):
        rested.append(seconds)

    monkeypatch.setattr(container, "chapter_plan", shaky_plan)
    monkeypatch.setattr(again, "rest", rest)
    return _start(store, project), rested, planned


def test_the_run_goes_on_from_its_checkpoint_and_counts_anew_with_every_chapter(monkeypatch, store):
    monkeypatch.setattr(again, "STILL_LOOKING", 0)
    away, useless = httpx.ConnectError("no route"), ValueError("模型响应中没有 JSON 对象")
    task_id, rested, planned = _book(monkeypatch, store, [[away, away, useless], [useless, useless], [away]])
    asyncio.run(container._run_auto_director(task_id))

    task = store.get_director_task(task_id)
    assert task["status"] == "completed" and not task.get("error")
    assert rested == [60, 180, 10, 10, 60, 60]
    assert len(planned) == 3, "what was finished is not written twice"
    told = [event["message"] for event in task["events"] if "自己从检查点接着写" in event["message"]]
    assert len(told) == 6
    assert told[1].startswith("无法连接模型服务") and told[1].endswith("。不用管它，3 分钟后自己从检查点接着写（第 2 次）")
    assert told[2] == "模型响应中没有 JSON 对象。不用管它，10 秒后自己从检查点接着写（第 1 次）"


def test_what_fails_every_time_stops_the_run_and_says_how_often_it_tried(monkeypatch, store):
    monkeypatch.setattr(again, "STILL_LOOKING", 0)
    task_id, rested, planned = _book(monkeypatch, store, [[], [ValueError("章节路线重复") for _ in range(9)], []])
    asyncio.run(container._run_auto_director(task_id))

    task = store.get_director_task(task_id)
    assert (task["status"], task["failure_kind"], task["error"]) == ("paused", "hard", "章节路线重复")
    assert task["message"] == "自动导演已暂停：章节路线重复（自己接着试过 2 次，还是不行）"
    assert rested == [10, 60] and len(planned) == 1

    asyncio.run(container.director_runtime.resume(task_id))
    assert "again" not in store.get_director_task(task_id), "whoever presses the button gives it all its tries again"


def test_whoever_still_sits_before_the_page_is_told_at_once(monkeypatch, store):
    task_id, rested, _planned = _book(monkeypatch, store, [[httpx.ConnectError("no route")], [], []])
    asyncio.run(container._run_auto_director(task_id))
    task = store.get_director_task(task_id)
    assert task["status"] == "paused" and task["message"].startswith("自动导演已暂停：无法连接模型服务") and rested == []


def test_an_empty_account_is_not_asked_again(monkeypatch, store):
    monkeypatch.setattr(again, "STILL_LOOKING", 0)
    task_id, rested, _planned = _book(monkeypatch, store, [[AccountRefused("账户余额不足")], [], []])
    asyncio.run(container._run_auto_director(task_id))
    task = store.get_director_task(task_id)
    assert (task["status"], task["failure_kind"], rested) == ("paused", "account", [])


def test_a_pause_while_it_rests_is_a_pause(monkeypatch, store):
    monkeypatch.setattr(again, "STILL_LOOKING", 0)
    task_id, _rested, planned = _book(monkeypatch, store, [[httpx.ConnectError("no route")], [], []])

    async def for_ever(_seconds):
        await asyncio.Event().wait()

    monkeypatch.setattr(again, "rest", for_ever)

    async def press_pause():
        run = asyncio.create_task(container._run_auto_director(task_id))
        while "自己从检查点接着写" not in str(store.get_director_task(task_id).get("message")):
            await asyncio.sleep(0.01)
        assert store.get_director_task(task_id)["status"] == "running"
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run

    asyncio.run(asyncio.wait_for(press_pause(), 20))
    task = store.get_director_task(task_id)
    assert (task["status"], task["message"]) == ("paused", "自动导演已暂停，可从当前检查点继续") and planned == []


def test_the_computer_stays_awake_as_long_as_somebody_writes(monkeypatch, store):
    told: list[int] = []
    monkeypatch.setattr(awake, "_tell_windows", lambda state: bool(told.append(state)))
    with awake.awake(), awake.awake():
        assert told == [0x80000001]
    assert told == [0x80000001, 0x80000000], "asked for once and given back once, however many books are written"

    monkeypatch.setattr(again, "STILL_LOOKING", 0)
    task_id, _rested, _planned = _book(monkeypatch, store, [[ValueError("坏了")] * 3, [], []])
    asyncio.run(container._run_auto_director(task_id))
    assert store.get_director_task(task_id)["status"] == "paused" and told[2:] == [0x80000001, 0x80000000]


def test_windows_takes_the_request():
    assert awake._tell_windows(0x80000001) is (sys.platform == "win32")
    awake._tell_windows(0x80000000)
