"""样章重评: re-audit frozen chapters to see whether the critic itself moved.

A score only means something while the same text keeps getting it.  The author
freezes a few chapters; auditing them again after a model or prompt change
shows how far the standard drifted.
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from app.core.clock import utc_now
from app.review.editorial_policy import hard_findings

Audit = Callable[..., Awaitable[dict[str, Any]]]

MAX_SAMPLES = 5
MAX_RUNS = 20
STABLE_GAP = 6


def judge_samples(project: dict[str, Any]) -> list[dict[str, Any]]:
    items = project.get("judge_samples")
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def freeze_sample(project: dict[str, Any], chapter_id: str) -> dict[str, Any]:
    chapter = next((item for item in project.get("chapters", []) if str(item.get("id", "")) == chapter_id), None)
    if chapter is None:
        raise KeyError(chapter_id)
    draft = str(chapter.get("content", "")).strip()
    if not draft:
        raise ValueError("这一章还没有正文")
    samples = judge_samples(project)
    if any(item.get("chapter_id") == chapter_id and item.get("draft") == draft for item in samples):
        raise ValueError("这一章的当前正文已经是样章")
    if len(samples) >= MAX_SAMPLES:
        raise ValueError(f"最多保留 {MAX_SAMPLES} 篇样章，请先移除一篇")
    sample = {
        "id": uuid.uuid4().hex[:12], "chapter_id": chapter_id, "title": str(chapter.get("title", "")),
        "draft": draft, "runs": [], "created_at": utc_now(),
    }
    project["judge_samples"] = [*samples, sample]
    return sample


def record_run(project: dict[str, Any], sample_id: str, audit: dict[str, Any], model: str) -> dict[str, Any]:
    sample = next((item for item in judge_samples(project) if item.get("id") == sample_id), None)
    if sample is None:
        raise KeyError(sample_id)
    if audit.get("fallback"):
        raise ValueError("审校没有完整跑完，这次结果不计入")
    sample["runs"] = [*sample.get("runs", []), {
        "score": int(audit.get("score", 0) or 0), "hard": len(hard_findings(audit)), "model": model, "at": utc_now(),
    }][-MAX_RUNS:]
    return sample


def judge_report(project: dict[str, Any]) -> dict[str, Any]:
    """Per sample: spread with the current model, and shift against the model before it."""
    rows, shifts, spreads = [], [], []
    for sample in judge_samples(project):
        runs = [item for item in sample.get("runs", []) if isinstance(item, dict)]
        row = {
            "id": sample.get("id", ""), "chapter_id": sample.get("chapter_id", ""), "title": sample.get("title", ""),
            "runs": runs, "spread": None, "shift": None,
        }
        if runs:
            model = runs[-1].get("model")
            current = [item["score"] for item in runs if item.get("model") == model]
            earlier = [item for item in runs if item.get("model") != model]
            if len(current) > 1:
                row["spread"] = max(current) - min(current)
                spreads.append(row["spread"])
            if earlier:
                before = [item["score"] for item in earlier if item.get("model") == earlier[-1].get("model")]
                row["shift"] = round(sum(current) / len(current) - sum(before) / len(before), 1)
                shifts.append(row["shift"])
        rows.append(row)
    notes = []
    if spreads:
        worst = max(spreads)
        notes.append(
            f"同一模型重复审同一篇，最多相差 {worst} 分"
            + ("，比较稳定。" if worst <= STABLE_GAP else "，单次分数不可靠，建议开启三次投票。")
        )
    if shifts:
        average = round(sum(shifts) / len(shifts), 1)
        notes.append(
            f"换模型后平均变化 {average:+g} 分"
            + ("，标准基本没变。" if abs(average) <= STABLE_GAP else "，及格线的含义已经变了，请重新校准。")
        )
    return {"samples": rows, "notes": notes, "max_samples": MAX_SAMPLES}
