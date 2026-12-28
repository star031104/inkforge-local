"""How much work goes into the chapter that is being worked on right now.

The author may keep the careful reading for the chapters that matter most: the
opening, the end of a volume, the day everything ran towards, the answer to a
mystery.  In any other chapter the page is then read once and no check reasons
before it answers.  The checks further down do not know which chapter theirs
is, so it is said once, around the chapter, the way its calls are put down to it.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_plain: ContextVar[bool] = ContextVar("plain_chapter", default=False)


def bind_effort(plain: bool) -> None:
    """Say it for what follows in this context: a request handler has one of its own."""
    _plain.set(bool(plain))


@contextmanager
def chapter_effort(plain: bool) -> Iterator[None]:
    """Say it for one chapter; what comes after is as it was before."""
    token = _plain.set(bool(plain))
    try:
        yield
    finally:
        _plain.reset(token)


def plain_chapter() -> bool:
    return _plain.get()
