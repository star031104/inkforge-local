"""One mistake counts once, however many critics report it.

Each critic reads the whole chapter for its own kind of error, so a sheet of
paper that is pulled out twice is a wrong fact, a broken timeline and a
forgetful character at the same time.  Five reports of it would sink a
chapter that has one sentence to fix, and hand the writer five different
instructions for it.

Two reports taken for one can still be two mistakes.  That he tells the keeper
of the tower how far he was out is none, as the second reader said; that he
tells the boy ten lines later 崔爷爷不知道我在测潮 is one, and it was gone with
the other.  So a report stays with the one it was put to, and comes back when
that one is withdrawn.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.story.evidence import _parse_ids
from app.story.hook_ledger import _bigrams

RANK = {"high": 0, "medium": 1, "low": 2}
# Two findings are one when they cite the same sentences and speak of the same thing.
SHARED_SENTENCES = 0.5
SHARED_WORDS = 0.2
TOGETHER = 0.85
# Two critics who point at exactly the same pair of sentences rarely mean two things.
SAME_PAIR_WORDS = 0.1
# The same sentences held against the same fact are one mistake, whatever it is called.
SAME_AUTHORITY = 0.7
MIN_AUTHORITY = 5
# The reports a finding was taken for one with, for as long as it can still be withdrawn.
PUT_TOGETHER = "put_together"


def cited(issue: dict[str, Any], order: list[str]) -> set[str]:
    """Every sentence id a finding points at, ranges spelled out."""
    place = {unit: position for position, unit in enumerate(order)}
    found: set[str] = set()
    for item in _parse_ids(issue.get("evidence_ids", [])):
        first, last = item if isinstance(item, tuple) else (item, item)
        if first in place and last in place:
            low, high = sorted((place[first], place[last]))
            found.update(order[low:high + 1])
    return found


def _share(left: set[str], right: set[str]) -> float:
    return len(left & right) / min(len(left), len(right)) if left and right else 0.0


def _same(left: tuple[set[str], set[str], set[str]], right: tuple[set[str], set[str], set[str]]) -> bool:
    (sentences, words, authority), (places, said, basis) = left, right
    near, alike = _share(sentences, places), _share(words, said)
    quoted = min(len(authority), len(basis)) >= MIN_AUTHORITY
    if quoted and near >= SHARED_SENTENCES and _share(authority, basis) >= SAME_AUTHORITY:
        return True
    if sentences == places and len(places) > 1:
        return alike >= SAME_PAIR_WORDS
    return near >= SHARED_SENTENCES and alike >= SHARED_WORDS and near + alike >= TOGETHER


def merge_same(issues: list[dict[str, Any]], order: list[str]) -> list[dict[str, Any]]:
    """The findings without repeats; the most severe report of a mistake stays and names the others."""
    kept: list[tuple[int, dict[str, Any], tuple[set[str], set[str], set[str]]]] = []
    ranked = sorted(
        enumerate(issues),
        key=lambda row: (RANK.get(str(row[1].get("severity", "")).lower(), 1), not row[1].get("issue_id"), row[0]),
    )
    for position, issue in ranked:
        marks = cited(issue, order), _bigrams(str(issue.get("message", ""))), _bigrams(str(issue.get("authority_evidence", "") or ""))
        twin = next((other for _place, other, known in kept if _same(marks, known)), None)
        if twin is None:
            kept.append((position, issue, marks))
            continue
        label = str(issue.get("category") or issue.get("checker") or "")
        twin["also_found_by"] = list(dict.fromkeys([*twin.get("also_found_by", []), label]))
        twin[PUT_TOGETHER] = [*twin.get(PUT_TOGETHER, []), issue]
        if issue.get("issue_id") and not twin.get("issue_id"):
            twin["issue_id"] = issue["issue_id"]  # the revision report keeps following the same number
    return [issue for _position, issue, _marks in sorted(kept, key=lambda row: row[0])]


def without_the_rest(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The findings as everybody else sees them, without the reports they stand for."""
    return [{key: value for key, value in issue.items() if key != PUT_TOGETHER} for issue in issues]


def come_back(withdrawn: Iterable[Any], issues: list[dict[str, Any]], order: list[str]) -> list[dict[str, Any]]:
    """Reports put to a finding that is ``withdrawn`` now, as far as they point at a sentence it did not."""
    gone = set(map(str, withdrawn))
    found = []
    for issue in issues:
        if str(issue.get("issue_id", "")) in gone:
            found += [other for other in issue.get(PUT_TOGETHER, []) if cited(other, order) - cited(issue, order)]
    return merge_same(found, order)
