"""Asking a model several things that do not wait for each other."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.providers import is_local_endpoint


def is_roomy(settings: dict[str, Any]) -> bool:
    """True for a cloud endpoint, which answers many calls at once and reads long prompts."""
    return bool(settings.get("base_url")) and not is_local_endpoint(settings)


async def every_outcome(*jobs: Awaitable[Any]) -> list[Any]:
    """The result of each job, or the ``Exception`` it ended with.

    What ends a whole run (a cancelled task, a refused account) is no outcome:
    it goes on, once all the jobs have ended.
    """
    outcomes = await asyncio.gather(*jobs, return_exceptions=True)
    for outcome in outcomes:
        if isinstance(outcome, BaseException) and not isinstance(outcome, Exception):
            raise outcome
    return outcomes


async def all_answers(settings: dict[str, Any], jobs: list[Callable[[], Awaitable[Any]]]) -> list[Any]:
    """Every result in order: a cloud endpoint is asked all at once, a local model has one slot.

    An error goes on only when all calls have ended, so none is left running behind it.
    """
    if not is_roomy(settings):
        return [await job() for job in jobs]
    answers = await every_outcome(*(job() for job in jobs))
    for answer in answers:
        if isinstance(answer, Exception):
            raise answer
    return answers
