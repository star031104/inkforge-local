"""What the beat sheet gave a chapter and its finished route no longer tells.

A route is written from its beat in one call that has a dozen other things to
mind.  On the way 廖三收清余账 falls out of a crowded chapter, or 从封存前的旧簿里
取回 out of a sentence, and nobody misses it until the debt is never paid.
The program compares the two and hands the lost clauses back.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.planning.validation import _chinese_bigrams

ROUTE_TOLD = ("goal", "conflict", "turning_point", "ending_hook")
STILL_OWED = "这一章还要写到："
# So many characters in a row that a route does not have are more than another wording.
LOST_RUN = 6
MIN_CLAUSE = 4
MAX_LOST = 3
_CLAUSE = re.compile(r"[^，。；！？\n]+")


def _pairs(text: str) -> list[str]:
    plain = "".join(re.findall(r"[\u3400-\u9fff]+", text))
    return [plain[place:place + 2] for place in range(len(plain) - 1)]


def _lost_run(pairs: list[str], known: set[str]) -> int:
    longest = run = 0
    for pair in pairs:
        run = 0 if pair in known else run + 1
        longest = max(longest, run)
    return longest


def lost_clauses(event: str, told: str, people: Iterable[list[str]], limit: int = MAX_LOST) -> list[str]:
    """Clauses of an event with nothing left in what is told: a person who is gone, or a long stretch of it."""
    known = _chinese_bigrams(told)
    gone = [names for names in people if not any(name in told for name in names)]
    found = []
    for clause in (part.strip() for part in _CLAUSE.findall(event)):
        pairs = _pairs(clause)
        if len(pairs) < MIN_CLAUSE - 1:
            continue
        missed = any(name in clause for names in gone for name in names)
        run = _lost_run(pairs, known)
        if missed or run >= min(LOST_RUN - 1, len(pairs)):
            found.append((not missed, -run, len(found), clause))
    return [clause for _missed, _run, place, clause in sorted(sorted(found)[:limit], key=lambda row: row[2])]


def carry_over(
    routes: list[dict[str, Any]], beats: list[dict[str, Any]], people: Iterable[list[str]], kept: Iterable[int] = (),
) -> list[dict[str, Any]]:
    """The routes with what they lost of their beats among the things they have to tell.

    What an earlier look put there is worked out anew: the beat may have changed since.
    """
    events = {int(item["number"]): str(item.get("event", "") or "") for item in beats}
    people, kept = list(people), set(kept)
    carried = []
    for route in routes:
        number = int(route["number"])
        keep = [str(text) for text in route.get("must_keep") or [] if not str(text).startswith(STILL_OWED)]
        told = "。".join([*(str(route.get(key, "") or "") for key in ROUTE_TOLD), *keep])
        if number in kept or not told.strip("。"):
            carried.append(route)
            continue
        lost = lost_clauses(events.get(number, ""), told, people)
        carried.append({**route, "must_keep": [*keep, STILL_OWED + "；".join(lost)] if lost else keep})
    return carried
