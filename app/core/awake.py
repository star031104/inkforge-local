"""Keeps an idle computer from going to sleep while a book is being written.

A run left going for the night ended where the computer went to sleep by
itself.  Only that is put off: the screen goes dark as ever, and closing the
lid or choosing to sleep still works.  Nothing happens anywhere but on Windows.
"""
from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager

_UNTIL_TOLD_OTHERWISE = 0x80000000  # ES_CONTINUOUS
_SYSTEM_REQUIRED = 0x00000001  # ES_SYSTEM_REQUIRED
_runs = 0


def _tell_windows(state: int) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    try:
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(state)))
    except (AttributeError, OSError):
        return False


@contextmanager
def awake() -> Iterator[None]:
    """As long as one run is inside, the computer does not fall asleep by itself.

    Windows keeps this for the thread that asks; every run lives in the one of the event loop.
    """
    global _runs
    _runs += 1
    if _runs == 1:
        _tell_windows(_UNTIL_TOLD_OTHERWISE | _SYSTEM_REQUIRED)
    try:
        yield
    finally:
        _runs -= 1
        if _runs == 0:
            _tell_windows(_UNTIL_TOLD_OTHERWISE)
