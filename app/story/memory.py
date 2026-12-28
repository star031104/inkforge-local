from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable, Sequence
from typing import Any

THREAD_STATUSES = {"open", "progressing", "deferred", "ready", "closed"}
THREAD_TIMINGS = {"immediate", "near", "mid", "slow", "endgame"}


def normalize_thread_status(value: Any) -> str:
    """Normalize legacy/model thread labels without silently closing a hook."""
    status = str(value or "open").strip().casefold()
    aliases = {
        "opened": "open",
        "active": "open",
        "reopened": "progressing",
        "未结": "open",
        "待推进": "open",
        "advanced": "progressing",
        "推进": "progressing",
        "持续推进": "progressing",
        "paused": "deferred",
        "hold": "deferred",
        "延后": "deferred",
        "搁置": "deferred",
        "payoff_ready": "ready",
        "ready_for_payoff": "ready",
        "可回收": "ready",
        "resolved_with_cost": "progressing",
        "resolved_with_boundary": "closed",
        "resolved_as_process": "closed",
        "resolved": "closed",
        "close": "closed",
        "已回收": "closed",
        "已解决": "closed",
    }
    normalized = aliases.get(status, status)
    return normalized if normalized in THREAD_STATUSES else "open"


def normalize_thread_timing(value: Any) -> str:
    timing = str(value or "mid").strip().casefold().replace("-", "_")
    aliases = {
        "immediate": "immediate",
        "立即": "immediate",
        "near_term": "near",
        "近期": "near",
        "短线": "near",
        "mid_arc": "mid",
        "中程": "mid",
        "中期": "mid",
        "slow_burn": "slow",
        "慢烧": "slow",
        "长线": "slow",
        "终局": "endgame",
        "结局": "endgame",
    }
    normalized = aliases.get(timing, timing)
    return normalized if normalized in THREAD_TIMINGS else "mid"


def _chapter_number_map(project: dict[str, Any]) -> dict[str, int]:
    return {
        str(chapter.get("id", "")): index + 1
        for index, chapter in enumerate(project.get("chapters", []))
        if isinstance(chapter, dict) and chapter.get("id")
    }


def _bare(text: Any) -> str:
    return re.sub(r"[\W_]+", "", str(text or "")).casefold()


def planned_reveal(project: dict[str, Any], thread: dict[str, Any]) -> int:
    """The chapter the outline answers this question in, 0 when it is none of the book's mysteries."""
    master = (project.get("planning") or {}).get("master") or {}
    answers = master.get("mystery_answers") if isinstance(master, dict) else None
    asked = _bare(thread.get("title"))
    return next((
        int(item.get("reveal_chapter") or 0) for item in answers or []
        if isinstance(item, dict) and asked and _bare(item.get("question")) == asked
    ), 0)


def thread_lifecycle(
    project: dict[str, Any], thread: dict[str, Any], current_chapter_index: int
) -> dict[str, Any]:
    """Compute deterministic hook pressure for planning and prompt compilation.

    How long a question may rest is a guess from its window.  A mystery the
    outline has a chapter for needs none: until then nothing is overdue, and
    once that chapter is written the question may no longer stand open.
    """
    chapter_numbers = _chapter_number_map(project)
    current_number = current_chapter_index + 1
    target = max(
        current_number,
        int(project.get("narrative", {}).get("target_chapters", current_number) or current_number),
    )
    created = int(thread.get("created_chapter_number", 0) or 0)
    if created <= 0:
        created = chapter_numbers.get(
            str(thread.get("chapter_id") or thread.get("source_chapter_id") or ""), 1
        )
    last_advanced = int(thread.get("last_advanced_chapter", 0) or 0)
    if last_advanced <= 0:
        last_advanced = chapter_numbers.get(
            str(thread.get("last_chapter_id") or thread.get("chapter_id") or ""),
            created,
        )
    status = normalize_thread_status(thread.get("status"))
    timing = normalize_thread_timing(thread.get("target_window"))
    age = max(0, current_number - max(1, created))
    dormancy = max(0, current_number - max(1, last_advanced))
    progress = current_number / max(1, target)
    stale_after = {
        "immediate": 2,
        "near": 4,
        "mid": 7,
        "slow": 10,
        "endgame": 12,
    }[timing]
    eligible = {
        "immediate": age >= 1,
        "near": age >= 2,
        "mid": age >= 4 and progress >= 0.3,
        "slow": age >= 8 and progress >= 0.55,
        "endgame": progress >= 0.78,
    }[timing]
    # Put off by the author himself, it is his to take up again.
    due = 0 if status == "closed" or thread.get("deferred_reason") else planned_reveal(project, thread)
    if due:
        eligible = current_number >= due
        if status == ("deferred" if eligible else "ready"):
            status = "progressing"
    stale = status not in {"closed", "deferred"} and (current_number > due if due else dormancy >= stale_after)
    if status == "ready":
        action = "eligible_resolve"
    elif stale:
        action = "must_advance"
    elif eligible and (status == "progressing" or due):
        action = "eligible_resolve"
    else:
        action = "hold_or_advance"
    pressure = (
        dormancy * 2
        + age * 0.35
        + (12 if stale else 0)
        + (8 if status == "ready" else 0)
        + (3 if status == "progressing" else 0)
    )
    return {
        "status": status,
        "timing": timing,
        "created_chapter": created,
        "last_advanced_chapter": last_advanced,
        "age": age,
        "dormancy": dormancy,
        "eligible_to_resolve": eligible or status == "ready",
        "stale": stale,
        "action": action,
        "pressure": pressure,
        "due_chapter": due,
    }


MAX_AGENDA_THREADS = 8
MINOR_DORMANT_LIMIT = 12


def select_thread_agenda(
    project: dict[str, Any],
    query: str,
    current_chapter_index: int,
    limit: int = MAX_AGENDA_THREADS,
    required: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Select relevant hooks plus overdue debt without injecting every open hook.

    ``required`` threads (the ones in the chapter contract) always come first
    and are marked ``_task``; the others are background.  Renamed duplicates
    are shown once.
    """
    from app.story.thread_ledger import same_thread, still_wanted, thread_tier  # local: avoids an import cycle

    limit = max(1, min(limit, MAX_AGENDA_THREADS))
    required_ids = [str(item.get("id", "")) for item in required or []]
    ranked: list[tuple[float, dict[str, Any]]] = []
    asked = terms(query)
    for raw in project.get("memory", {}).get("plot_threads", []):
        if not isinstance(raw, dict):
            continue
        lifecycle = thread_lifecycle(project, raw, current_chapter_index)
        if lifecycle["status"] == "closed":
            continue
        text = " ".join(
            str(raw.get(key, ""))
            for key in (
                "title",
                "type",
                "setup",
                "latest",
                "expected_payoff",
                "payoff_condition",
                "payoff",
            )
        ) + " " + " ".join(str(item) for item in raw.get("stakeholders", []))
        related = relevance(asked, text)
        tier = thread_tier(raw)
        entry = {**raw, "_lifecycle": lifecycle, "_relevance": related, "_tier": tier}
        if raw.get("expected_payoff"):
            entry["expected_payoff"] = still_wanted(project, raw, current_chapter_index)
        if str(raw.get("id", "")) in required_ids:
            entry["_task"] = True
            ranked.append((float("inf"), entry))
            continue
        if lifecycle["status"] == "deferred" and related <= 0:
            continue
        if related <= 0 and not lifecycle["stale"] and lifecycle["dormancy"] > 4:
            continue
        if tier == "minor" and lifecycle["dormancy"] > MINOR_DORMANT_LIMIT:
            continue  # stays in the ledger; the end-of-arc check settles it
        ranked.append((float(lifecycle["pressure"]) + related * 3 + (6 if tier == "main" else 0), entry))
    ranked.sort(key=lambda item: item[0], reverse=True)
    selected: list[dict[str, Any]] = []
    for _, entry in ranked:
        if len(selected) >= limit:
            break
        if not entry.get("_task") and any(same_thread(entry, chosen) for chosen in selected):
            continue
        selected.append(entry)
    return selected


def render_thread_agenda(threads: list[dict[str, Any]], *, planning: bool = False) -> str:
    """Render the agenda for the writer and critics, or for the planner.

    Only threads in the chapter contract are tasks.  The planner instead sees
    which overdue threads to consider first and decides what enters the contract.
    """
    if not threads:
        return ""
    timing_labels = {
        "immediate": "立即",
        "near": "近期",
        "mid": "中程",
        "slow": "慢烧",
        "endgame": "终局",
    }
    lines = ["标为“背景”的伏笔没写到不算遗漏，也不得提前回收。"]
    suggested = 0
    for thread in threads:
        lifecycle = thread.get("_lifecycle", {})
        action = str(lifecycle.get("action", ""))
        if thread.get("_task"):
            guidance = "本章任务，按章节合同处理"
        elif planning and action in {"must_advance", "eligible_resolve"} and suggested < 2:
            suggested += 1
            guidance = (
                "优先考虑：已具备回收条件" if action == "eligible_resolve" else "优先考虑：搁置较久，可推进或明确延后"
            )
        else:
            guidance = "背景，本章不必处理"
        stakeholders = "、".join(str(item) for item in thread.get("stakeholders", []))
        holders = "、".join(str(item) for item in thread.get("knowledge_holders", []))
        lines.append(
            f"- [{thread.get('id', '无ID')}｜{lifecycle.get('status', 'open')}｜"
            f"{timing_labels.get(str(lifecycle.get('timing', 'mid')), '中程')}｜"
            f"静默{lifecycle.get('dormancy', 0)}章] {thread.get('title', '未命名线索')}"
        )
        detail = [f"最近推进：{thread.get('latest', thread.get('setup', ''))}", f"处理方式：{guidance}"]
        if planning or thread.get("_task"):
            detail[1:1] = [
                f"预期回收：{thread.get('expected_payoff', thread.get('payoff', ''))}",
                f"回收条件：{thread.get('payoff_condition', '')}",
            ]
            if stakeholders:
                detail.append(f"相关人物：{stakeholders}")
        if holders:
            detail.append(f"当前知情者：{holders}")
        lines.append("  " + "；".join(item for item in detail if item.split("：", 1)[-1]))
    return "\n".join(lines)


def terms(text: str) -> set[str]:
    """Dependency-free mixed Chinese/Latin lexical features."""
    text = text.casefold()
    latin = set(re.findall(r"[a-z0-9_]{2,}", text))
    chinese_runs = re.findall(r"[\u3400-\u9fff]+", text)
    chinese: set[str] = set()
    for run in chinese_runs:
        chinese.update(run)
        chinese.update(run[i : i + 2] for i in range(len(run) - 1))
    return latin | chinese


def relevance(query: str | set[str], text: str) -> float:
    """``query`` may come as its ``terms`` already, for whoever holds many texts against the same one."""
    q = terms(query) if isinstance(query, str) else query
    if not q:
        return 0.0
    t = terms(text)
    overlap = q & t
    if not overlap:
        return 0.0
    rare_bonus = sum(1.6 if len(term) > 1 else 0.55 for term in overlap)
    coverage = len(overlap) / max(1, len(q))
    return rare_bonus + coverage * 3


def nearness(query: str, lines: Sequence[str]) -> list[float]:
    """How much every one of ``lines`` is about ``query``, held against the others; 0 for one that shares no word with it.

    Counting shared words puts the longest lines first, and the words that all
    of them have decide.  In the twenty-third chapter five copied books were to
    be checked, and what had been agreed about them did not reach its writer: it
    was a short line, and names the whole book is full of stood in longer ones.
    Here a word counts by how few lines have it, and a long line needs more of them.
    """
    wanted, words = terms(query), [terms(line) for line in lines]
    having = Counter(word for own in words for word in own & wanted)
    worth = {word: math.log(1 + len(lines) / count) * (1.0 if len(word) > 1 else 0.35) for word, count in having.items()}
    usual = sum(map(len, words)) / max(1, len(words)) or 1.0
    return [sum(worth[word] for word in own & wanted) * 2 / (1 + len(own) / usual) for own in words]


def lexical_similarity(left: str, right: str, words: Callable[[str], set[str]] = terms) -> float:
    """Jaccard similarity used to keep near-duplicate memories from crowding context.

    ``words`` stands in for ``terms`` where the same lines come up again and again: a cache of it.
    """
    left_terms, right_terms = words(left), words(right)
    shared = len(left_terms & right_terms)
    return shared / (len(left_terms) + len(right_terms) - shared) if shared else 0.0
