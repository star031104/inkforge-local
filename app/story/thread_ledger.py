"""Keep the open-thread ledger small: match renamed duplicates, rank, limit.

The full ledger stays in the project.  These helpers decide whether a "new"
thread is an old one under another name, which threads carry the book, and how
many a single chapter may add.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.calendar import days_between, parse_story_dates
from app.story.memory import normalize_thread_status, normalize_thread_timing

_FILLER = set("的之了与和及在对于是否其他她它这那")
_STATUS_RANK = {"ready": 3, "progressing": 2, "open": 1, "deferred": 0}
MAIN_SPAN = 4
# 明晚 in the name of a question was the evening after chapter 2; chapter 24 reads it as tomorrow.
_THAT_DAY = re.compile(r"(?:(?<![证说查声表聪文光分黎清阐注指标写申辨判探问讲言])明(?:[晚早日夜]|天(?![生下]))|(?<![如而至当古])今(?:[晚夜早日]|天)|昨(?:[晚夜日]|天))的?")
# 七月初十头批是否过关: a day that settles it one way or the other, and no day something began on.
_ON_THE_DAY = re.compile(r"是否|能否|会不会|能不能|可否")
_SINCE = re.compile(r"起|以来|以?后|那[夜晚天日次回]")


def _chars(value: Any) -> set[str]:
    return {char for char in re.sub(r"[^\w\u3400-\u9fff]", "", str(value or "")) if char not in _FILLER}


def _bigrams(value: Any) -> set[str]:
    text = re.sub(r"[^\w\u3400-\u9fff]", "", str(value or ""))
    return {text[i:i + 2] for i in range(len(text) - 1)}


def _overlap(left: set[str], right: set[str]) -> float:
    return len(left & right) / min(len(left), len(right)) if left and right else 0.0


def _people(thread: dict[str, Any]) -> set[str]:
    value = thread.get("stakeholders", [])
    return {str(item).strip() for item in value if str(item).strip()} if isinstance(value, list) else set()


def _bare_title(thread: dict[str, Any], people: set[str]) -> str:
    """The title without character names, which say who but not which question."""
    title = str(thread.get("title", ""))
    for name in sorted(people, key=len, reverse=True):
        title = title.replace(name, "")
    return title


def same_thread(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """Whether two entries follow one question under different titles.

    Names are ignored: most threads of a book mention the protagonist, so a
    shared name says nothing about being the same thread.
    """
    left_people, right_people = _people(left), _people(right)
    if left_people and right_people and not left_people & right_people:
        return False
    names = left_people | right_people
    left_title, right_title = _bare_title(left, names), _bare_title(right, names)
    shared = _chars(left_title) & _chars(right_title)
    if len(shared) < 3:
        return False
    if _overlap(_bigrams(left_title), _bigrams(right_title)) >= 0.75:
        return True
    return _overlap(_chars(left_title), _chars(right_title)) >= 0.6


def find_same_thread(threads: list[dict[str, Any]], candidate: dict[str, Any]) -> dict[str, Any] | None:
    return next(
        (
            item for item in threads
            if normalize_thread_status(item.get("status")) != "closed" and same_thread(item, candidate)
        ),
        None,
    )


def thread_tier(thread: dict[str, Any]) -> str:
    """``"main"`` for threads that carry the book, otherwise ``"minor"``."""
    explicit = str(thread.get("tier", "")).strip().lower()
    if explicit in {"main", "minor"}:
        return explicit
    created = int(thread.get("created_chapter_number", 0) or 0)
    advanced = int(thread.get("last_advanced_chapter", 0) or 0)
    if created and advanced - created >= MAIN_SPAN:
        return "main"
    return "main" if normalize_thread_timing(thread.get("target_window")) in {"slow", "endgame"} else "minor"


def open_threads(threads: Any) -> list[dict[str, Any]]:
    return [
        item for item in (threads if isinstance(threads, list) else [])
        if isinstance(item, dict) and normalize_thread_status(item.get("status")) != "closed"
    ]


def lasting_title(title: str) -> str:
    """The name of a question as it can be read in any later chapter."""
    return _THAT_DAY.sub("", title) or title


def still_wanted(project: dict[str, Any], thread: dict[str, Any], index: int) -> str:
    """What has to be answered by now: without what a day has settled that has come and gone since it was asked."""
    wanted, chapters = str(thread.get("expected_payoff") or "").strip(), project.get("chapters", []) or []

    def day(upto: int) -> str:
        return next((str(item["story_date"]) for item in reversed(chapters[:upto]) if parse_story_dates(item.get("story_date"))), "")

    asked_on, today = day(int(thread.get("created_chapter_number", 0) or 0)), day(index + 1)

    def is_over(clause: str) -> bool:
        if not _ON_THE_DAY.search(clause) or _SINCE.search(clause) or not any(date.exact for date in parse_story_dates(clause)):
            return False
        since, left = days_between(asked_on, clause), days_between(clause, today)
        return since is not None and left is not None and since >= 0 < left

    clauses = re.split(r"(?<=[，；。])", wanted) if asked_on and today else []
    still = [clause for clause in clauses if not is_over(clause)]
    return wanted if len(still) == len(clauses) else "".join(still).rstrip("，；。") or wanted


def new_thread_allowance(open_count: int) -> int:
    """How many new threads one chapter may open, given what is unanswered."""
    if open_count < 8:
        return 2
    return 1 if open_count < 16 else 0


def fold_thread(target: dict[str, Any], thread: dict[str, Any]) -> None:
    """Close ``thread`` as a duplicate and move its progress into ``target``."""
    if int(thread.get("last_advanced_chapter", 0) or 0) >= int(target.get("last_advanced_chapter", 0) or 0):
        for key in ("latest", "last_advanced_chapter", "last_chapter_id", "evidence", "evidence_verified"):
            if thread.get(key):
                target[key] = thread[key]
    if _STATUS_RANK.get(normalize_thread_status(thread.get("status")), 0) > _STATUS_RANK.get(
        normalize_thread_status(target.get("status")), 0
    ):
        target["status"] = thread["status"]
    for key in ("expected_payoff", "payoff_condition"):
        target[key] = target.get(key) or thread.get(key, "")
    for key in ("stakeholders", "knowledge_holders"):
        target[key] = list(dict.fromkeys([*(target.get(key) or []), *(thread.get(key) or [])]))[:24]
    thread["status"] = "closed"
    thread["merged_into"] = target.get("id", "")
    thread["payoff"] = f"与线索“{target.get('title', '')}”重复，已并入"


def merge_duplicate_threads(threads: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """Fold renamed duplicates into the oldest entry, in place.

    The duplicate is closed and points at the entry that replaced it, so
    nothing is deleted.  Returns ``(duplicate title, kept title)`` pairs.
    """
    merged: list[tuple[str, str]] = []
    kept: list[dict[str, Any]] = []
    for thread in sorted(open_threads(threads), key=lambda item: int(item.get("created_chapter_number", 0) or 0)):
        target = find_same_thread(kept, thread)
        if target is None:
            kept.append(thread)
            continue
        fold_thread(target, thread)
        merged.append((str(thread.get("title", "")), str(target.get("title", ""))))
    return merged
