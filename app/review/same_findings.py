"""One mistake counts once, however many critics report it.

Each critic reads the whole chapter for its own kind of error, so a sheet of
paper that is pulled out twice is a wrong fact, a broken timeline and a
forgetful character at the same time.  Five reports of it would sink a
chapter that has one sentence to fix, and hand the writer five different
instructions for it.
"""
from __future__ import annotations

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


def _same(sentences: set[str], words: set[str], places: set[str], said: set[str]) -> bool:
    near, alike = _share(sentences, places), _share(words, said)
    if sentences == places and len(places) > 1:
        return alike >= SAME_PAIR_WORDS
    return near >= SHARED_SENTENCES and alike >= SHARED_WORDS and near + alike >= TOGETHER


def merge_same(issues: list[dict[str, Any]], order: list[str]) -> list[dict[str, Any]]:
    """The findings without repeats; the most severe report of a mistake stays and names the others."""
    kept: list[tuple[int, dict[str, Any], set[str], set[str]]] = []
    ranked = sorted(
        enumerate(issues),
        key=lambda row: (RANK.get(str(row[1].get("severity", "")).lower(), 1), not row[1].get("issue_id"), row[0]),
    )
    for position, issue in ranked:
        sentences, words = cited(issue, order), _bigrams(str(issue.get("message", "")))
        twin = next((other for _place, other, places, said in kept if _same(sentences, words, places, said)), None)
        if twin is None:
            kept.append((position, issue, sentences, words))
            continue
        label = str(issue.get("category") or issue.get("checker") or "")
        twin["also_found_by"] = list(dict.fromkeys([*twin.get("also_found_by", []), label]))
        if issue.get("issue_id") and not twin.get("issue_id"):
            twin["issue_id"] = issue["issue_id"]  # the revision report keeps following the same number
    return [issue for _position, issue, _sentences, _words in sorted(kept, key=lambda row: row[0])]
