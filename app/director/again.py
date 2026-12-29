"""Whether a run that has failed goes on by itself, and after how long.

A book is written overnight.  Two answers in a row that could not be used, or
ten minutes without a network, stopped the run, and whoever had left it
working found in the morning that since midnight it had been waiting for
somebody to press "go on".  Everything up to the failure is in the checkpoint,
and what the button does the run can do itself, a few times.
"""
from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Iterator
from typing import Any

import httpx

from app.core.routing import ServiceError
from app.director.common import TaskStoppedError
from app.llm.budget import ContextBudgetError
from app.llm.client import ModelContentFilteredError, ModelEndpointError
from app.llm.errors import AccountRefused
from app.storage.project_service import ProjectConflictError

# Seconds before each further try from the same place: a service that cannot be reached may be away for an hour,
# an answer that could not be used is asked for again at once, and not for ever.
WAITS = {"service": (60, 180, 600, 1800, 1800), "answer": (10, 60)}
# Whoever has pressed the button less than this ago still sits before the page, and is better told.
STILL_LOOKING = 120

# None of these comes out differently the second time.
_SETTLED = (AccountRefused, ModelContentFilteredError, ContextBudgetError, ModelEndpointError, TaskStoppedError)
_ANSWERS = (ValueError, TypeError, AttributeError, LookupError, ArithmeticError, ProjectConflictError, sqlite3.OperationalError)
_PLACE = (
    "phase", "incubator_step", "incubation_step", "master_step", "volume_index", "route_volume_index",
    "route_chapter_number", "chapter_index", "completed_chapters", "refine_index",
)

rest = asyncio.sleep


def _behind(exc: BaseException | None) -> Iterator[BaseException]:
    while exc is not None:
        yield exc
        exc = exc.__cause__


def kind_of(exc: BaseException) -> str:
    """``"service"``, ``"answer"``, or nothing for a failure that trying again does not mend."""
    chain = list(_behind(exc))
    if any(isinstance(item, _SETTLED) for item in chain):
        return ""
    for item in chain:
        if isinstance(item, httpx.HTTPStatusError):
            return "service" if item.response.status_code in {408, 425, 429} or item.response.status_code >= 500 else ""
        if isinstance(item, (httpx.HTTPError, asyncio.TimeoutError)):
            return "service"
    if isinstance(exc, ServiceError):
        return "answer" if exc.status_code >= 500 or exc.status_code == 409 else ""
    return "answer" if isinstance(exc, _ANSWERS) else ""


def seconds_to_wait(exc: BaseException, task: dict[str, Any], running_for: float) -> int | None:
    """How long to rest before the run goes on from its checkpoint; ``None`` where it has to stop.

    The tries are counted in the task, for one place in the book: they begin anew with the next chapter.
    """
    kind = kind_of(exc)
    if not kind or running_for < STILL_LOOKING:
        return None
    place = "/".join(str(task.get(key, "")) for key in _PLACE)
    tried = task.get("again") if isinstance(task.get("again"), dict) else {}
    if tried.get("place") != place:
        tried = {"place": place}
    done = int(tried.get(kind, 0) or 0)
    task["again"] = {**tried, kind: done + 1}
    return WAITS[kind][done] if done < len(WAITS[kind]) else None


def tries_so_far(exc: BaseException, task: dict[str, Any]) -> int:
    """How often the run has gone on by itself after failures like this one, from where it stands."""
    tried = task.get("again") if isinstance(task.get("again"), dict) else {}
    return max(0, int(tried.get(kind_of(exc), 0) or 0) - 1)


def in_words(seconds: int) -> str:
    return f"{seconds} 秒" if seconds < 60 else "半小时" if seconds == 1800 else f"{seconds // 60} 分钟"
