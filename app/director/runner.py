"""The director task runner: lease, phase dispatch, pause/failure handling, launch."""
from __future__ import annotations

import asyncio
import time
from contextlib import suppress
from typing import Any

from app.core.awake import awake
from app.core.routing import ServiceError
from app.director import again
from app.llm.client import ModelContentFilteredError
from app.llm.telemetry import bind_scope
from app.llm.errors import AccountRefused, planning_exception_detail, stop_when_refused
from app.director.context import DirectorContext


def install(ctx: DirectorContext) -> None:
    """Define the runner closures on ``ctx``."""
    store = ctx.store
    director_runners = ctx.director_runners
    runtime_instance_id = ctx.runtime_instance_id
    _save_director_task = ctx._save_director_task
    _run_auto_refinement = ctx._run_auto_refinement
    _run_incubation_task = ctx._run_incubation_task
    _run_incubator_phase = ctx._run_incubator_phase
    _run_master_phase = ctx._run_master_phase
    _run_volumes_phase = ctx._run_volumes_phase
    _run_chapters_phase = ctx._run_chapters_phase

    async def _run_phases(task_id: str, opening: str) -> None:
        task = store.get_director_task(task_id)
        task["status"] = "running"
        task = _save_director_task(task, opening)
        config = task["config"]
        project = store.get(task["project_id"])
        if not project:
            raise ServiceError(404, "自动导演作品已被删除")

        if task.get("task_type") == "incubation":
            await _run_incubation_task(task, project)
            return

        if task.get("phase") == "refinement":
            await _run_auto_refinement(task, project)
            return

        if task.get("phase") == "incubator":
            task = await _run_incubator_phase(task, project, config)

        if task.get("phase") == "master":
            task = await _run_master_phase(task, config)

        if task.get("phase") == "volumes":
            task = await _run_volumes_phase(task, config)

        if task.get("phase") == "chapters":
            await _run_chapters_phase(task, config)

    async def _run_from_checkpoint(task_id: str, opening: str, started: float) -> str:
        """Run until the end, a pause or a failure; the words to go on with when the run tries again by itself."""
        try:
            await _run_phases(task_id, opening)
            return ""
        except asyncio.CancelledError:
            _paused_by_hand(task_id)
            raise
        except (Exception, AccountRefused) as exc:
            latest = store.get_director_task(task_id)
            if not latest:
                return ""
            what = planning_exception_detail(exc)
            wait = again.seconds_to_wait(exc, latest, time.monotonic() - started) if latest.get("status") == "running" else None
            if wait is None:
                _stopped_by(exc, latest, what)
                return ""
            _save_director_task(
                latest,
                f"{what.rstrip('。')}。不用管它，{again.in_words(wait)}后自己从检查点接着写（第 {again.tries_so_far(exc, latest) + 1} 次）",
                "warning",
            )
        try:
            await again.rest(wait)
        except asyncio.CancelledError:
            _paused_by_hand(task_id)
            raise
        return "从检查点接着写"

    def _paused_by_hand(task_id: str) -> None:
        latest = store.get_director_task(task_id)
        if latest and latest.get("status") not in {"completed", "failed"}:
            latest["status"] = "paused"
            _save_director_task(latest, "自动导演已暂停，可从当前检查点继续", "warning")

    def _stopped_by(exc: BaseException, latest: dict[str, Any], what: str) -> None:
        latest["status"] = "paused"
        latest["failure_kind"] = (
            "content_filtered" if isinstance(exc, ModelContentFilteredError)
            else "account" if isinstance(exc, AccountRefused) else "hard"
        )
        if isinstance(exc, ModelContentFilteredError):
            current_project = store.get(latest["project_id"])
            latest["failure_project_updated_at"] = (
                current_project.get("updated_at", "") if current_project else ""
            )
        latest["error"] = what
        tried = again.tries_so_far(exc, latest)
        kept = (
            "；写好的都在检查点里，不会重来" if isinstance(exc, AccountRefused)
            else f"（自己接着试过 {tried} 次，还是不行）" if tried else ""
        )
        _save_director_task(latest, f"自动导演已暂停：{latest['error']}{kept}", "error")

    async def _run_auto_director(task_id: str) -> None:
        task = store.get_director_task(task_id)
        if not task:
            return
        if not store.claim_director_task(task_id, runtime_instance_id):
            return
        # Attribute every model call of this run (also a resumed task) to its project.
        bind_scope(task.get("project_id"), "")
        stop_when_refused()

        async def keep_lease_alive() -> None:
            while True:
                await asyncio.sleep(15)
                if not store.renew_director_task_lease(
                    task_id, runtime_instance_id
                ):
                    return

        lease_heartbeat = asyncio.create_task(keep_lease_alive())
        started = time.monotonic()
        try:
            opening = "自动导演已启动"
            with awake():
                while opening:
                    opening = await _run_from_checkpoint(task_id, opening, started)
        finally:
            lease_heartbeat.cancel()
            with suppress(asyncio.CancelledError):
                await lease_heartbeat
            store.release_director_task_lease(task_id, runtime_instance_id)
            director_runners.pop(task_id, None)


    def _runtime_launch_director(task_id: str) -> None:
        running = director_runners.get(task_id)
        if running and not running.done():
            return
        director_runners[task_id] = asyncio.create_task(_run_auto_director(task_id))

    ctx.register(
        _run_auto_director,
        _runtime_launch_director,
    )
