"""剧情推演: compare two or three ways the next chapters could go, then pick one.

One model call proposes complete routes for the next unwritten chapters.  A
proposal changes nothing; choosing one rewrites those route cards through the
same guarded function rolling re-planning uses, so chapters the author locked
or already wrote are never touched.
"""
from __future__ import annotations

import json
import uuid
from collections.abc import Awaitable, Callable
from copy import deepcopy
from typing import Any

from app.core.clock import utc_now
from app.llm.json_schemas import object_schema
from app.planning.plan_review import review_plan
from app.planning.rolling_replan import ADJUSTABLE_FIELDS, apply_replan_changes, route_is_locked
from app.story.chapter_moves import render_recent_moves
from app.story.focus import active_guidance
from app.story.story_digest import render_story_digest
from app.story.thread_board import next_chapter_index
from app.story.thread_ledger import open_threads, thread_tier

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

DEFAULT_SPAN = 3
MAX_SPAN = 6
MAX_PATHS = 3

_TEXT = {"type": "string"}
SCHEMA = object_schema(
    {
        "paths": {
            "type": "array",
            "maxItems": MAX_PATHS,
            "items": object_schema(
                {
                    "name": _TEXT, "premise": _TEXT, "gain": _TEXT, "cost": _TEXT, "risk": _TEXT,
                    "steps": {
                        "type": "array",
                        "items": object_schema(
                            {"number": {"type": "integer"}, **{key: _TEXT for key in ADJUSTABLE_FIELDS}},
                            ["number", "goal"],
                        ),
                    },
                },
                ["name", "premise", "steps"],
            ),
        }
    }
)
SYSTEM = """你是长篇小说的主编，和作者一起推演接下来几章怎么走。
给出 3 条真正不同的走向，区别在主要人物做了什么选择、因此付出什么代价，而不是换个地点做同一件事：
第一条沿现有路线但把冲突做实；第二条让主要人物做出相反或更冒险的选择；第三条让对手或配角主动改变局面。
每条走向都要为列出的每一章写出 goal、conflict、turning_point、ending_hook，各不超过 80 字，前一章的结果必须成为后一章的起因。
不得违反作者规则和卷契约，不得提前写完本卷目标，不得改动已经发生的事。
gain 写读者会得到什么，cost 写人物付出的代价，risk 写这样写最容易出的问题。
只输出 JSON：{"paths":[{"name":"4-10字","premise":"60字内","gain":"","cost":"","risk":"","steps":[{"number":章号,"goal":"","conflict":"","turning_point":"","ending_hook":""}]}]}"""


def _with_routes(project: dict[str, Any]) -> dict[str, Any]:
    """Copy in which chapters the author added by hand also have a route card."""
    updated = deepcopy(project)
    for number, chapter in enumerate(updated.get("chapters", []), start=1):
        if not chapter.get("route") and not str(chapter.get("content", "")).strip():
            chapter["route"] = {
                "number": number, "title": str(chapter.get("title", "")), "goal": str(chapter.get("scene_goal", "") or ""),
            }
    return updated


def path_targets(project: dict[str, Any], span: int) -> tuple[int, list[int]]:
    """``(index of the last written chapter, indexes a path may change)``.

    ``project`` must come from ``_with_routes``.
    """
    chapters = project.get("chapters", [])
    last_written = next_chapter_index(project) - 1
    first = last_written + 1
    targets = []
    for index in range(first, min(len(chapters), first + max(1, min(MAX_SPAN, int(span or DEFAULT_SPAN))))):
        # Never plan across a volume boundary.
        if str(chapters[index].get("volume_id", "") or "") != str(chapters[first].get("volume_id", "") or ""):
            break
        if not route_is_locked(project, chapters[index]):
            targets.append(index)
    return last_written, targets


def _context(project: dict[str, Any], last_written: int, targets: list[int], wish: str) -> str:
    chapters = project["chapters"]
    written = {**project, "chapters": chapters[: last_written + 1]}
    volume_id = str(chapters[targets[0]].get("volume_id", ""))
    volume = next(
        (item for item in project.get("planning", {}).get("volumes", []) if str(item.get("id", "")) == volume_id), {}
    )
    routes = [
        {"number": index + 1, **{key: chapters[index]["route"].get(key, "") for key in ("title", *ADJUSTABLE_FIELDS)}}
        for index in targets
    ]
    threads = [
        f"- {item.get('title', '')}：{item.get('latest', '')}"
        for item in open_threads(project.get("memory", {}).get("plot_threads", []))
        if thread_tier(item) == "main"
    ][:8]
    people = [
        f"- {item.get('name', '')}：{item.get('state') or item.get('role', '')}"
        for item in project.get("characters", [])[:10] if isinstance(item, dict)
    ]
    parts = {
        "作者长期意图": str(project.get("author_intent", ""))[:1500],
        "不可违背规则": str(project.get("book_rules", ""))[:2500],
        "近期焦点": active_guidance(project.get("current_focus", ""), targets[0] + 1)[:1200],
        "结局方向": str(project.get("narrative", {}).get("ending_direction", ""))[:600],
        "本卷契约": "\n".join(
            f"{label}：{volume.get(key)}"
            for key, label in (("goal", "目标"), ("ending_state", "卷末状态"), ("irreversible_change", "不可逆变化"))
            if volume.get(key)
        ),
        "已经发生": render_story_digest(written),
        "近章推进方式": render_recent_moves(project, targets[0]),
        "主要人物": "\n".join(people),
        "主线伏笔": "\n".join(threads),
        "现有路线": json.dumps(routes, ensure_ascii=False, indent=1),
        "作者的想法": wish.strip()[:800],
    }
    return "\n\n".join(f"【{name}】\n{text}" for name, text in parts.items() if text.strip())


def _warnings(project: dict[str, Any], steps: list[dict[str, Any]], target_words: int) -> list[str]:
    """Repeats the route itself already shows; a hint, not a verdict."""
    notes = []
    for step in steps:
        plan = {**step, "scene_beats": [step["goal"], step["turning_point"]]}
        findings = review_plan(project, step["number"] - 1, plan, target_words)
        notes.extend(
            f"第{step['number']}章：{item['message']}" for item in findings if item["kind"] in {"重复前文", "手段重复"}
        )
    return notes[:4]


async def propose_paths(
    project: dict[str, Any], completion: Completion, *, span: int = DEFAULT_SPAN, wish: str = ""
) -> dict[str, Any]:
    project = _with_routes(project)
    last_written, targets = path_targets(project, span)
    if not targets:
        raise ValueError("后面没有可以推演的章节：请先新建后续章节，并确认它们的路线没有被锁定")
    allowed = {index + 1 for index in targets}
    result, _warnings_list = await completion(
        project.get("settings", {}),
        [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": _context(project, last_written, targets, wish)},
        ],
        temperature=0.8,
        max_tokens=1200 + 700 * len(targets),
        timeout_seconds=240,
        workload="planning",
        schema=SCHEMA,
    )
    target_words = int(project.get("settings", {}).get("target_words", 1200) or 1200)
    paths = []
    for raw in result.get("paths", []) if isinstance(result.get("paths"), list) else []:
        if not isinstance(raw, dict):
            continue
        steps = {}
        for item in raw.get("steps", []) if isinstance(raw.get("steps"), list) else []:
            try:
                number = int(item.get("number", 0))
            except (AttributeError, TypeError, ValueError):
                continue
            step = {key: str(item.get(key, "") or "").strip()[:300] for key in ADJUSTABLE_FIELDS}
            if number in allowed and step["goal"]:
                steps[number] = {"number": number, **step}
        # A path that skips a chapter would leave the old route in the middle.
        if set(steps) != allowed or not str(raw.get("name", "")).strip():
            continue
        ordered = [steps[number] for number in sorted(steps)]
        paths.append({
            "id": uuid.uuid4().hex[:12],
            **{key: str(raw.get(key, "") or "").strip()[:240] for key in ("name", "premise", "gain", "cost", "risk")},
            "steps": ordered,
            "warnings": _warnings(project, ordered, target_words),
        })
    if len(paths) < 2:
        raise ValueError("模型没有给出两条以上完整的走向，请重试或缩短推演的章数")
    return {
        "after_chapter": last_written + 1,
        "chapters": sorted(allowed),
        "paths": paths[:MAX_PATHS],
        "chosen": "",
        "created_at": utc_now(),
    }


def choose_path(project: dict[str, Any], path_id: str) -> tuple[dict[str, Any], list[int]]:
    """Write the chosen path into the route cards; returns ``(copy, changed chapters)``."""
    session = project.get("plot_paths") if isinstance(project.get("plot_paths"), dict) else {}
    path = next((item for item in session.get("paths", []) if item.get("id") == path_id), None)
    if path is None:
        raise KeyError(path_id)
    index = int(session.get("after_chapter", 0) or 0) - 1
    if next_chapter_index(project) - 1 != index:
        raise ValueError("推演之后又写了新章节，请重新推演")
    project = _with_routes(project)
    chapters = project.get("chapters", [])
    changes = []
    for step in path["steps"]:
        if not 1 <= step["number"] <= len(chapters):
            continue
        route = chapters[step["number"] - 1].get("route") or {}
        fields = {
            key: {"before": route.get(key, ""), "after": step[key]}
            for key in ADJUSTABLE_FIELDS
            if step.get(key) and step[key] != str(route.get(key, "") or "").strip()
        }
        changes.append({"chapter": step["number"], "reason": f"作者选择走向：{path['name']}", "fields": fields})
    updated, applied = apply_replan_changes(project, changes, index)
    if not applied:
        raise ValueError("这些章节的路线已经被锁定，没有可以改动的内容")
    updated["plot_paths"] = {**deepcopy(session), "chosen": path_id, "chosen_at": utc_now()}
    return updated, [item["chapter"] for item in applied]


def chosen_path_brief(project: dict[str, Any], index: int) -> str:
    """The author's choice, while the chapters it covers are still ahead."""
    session = project.get("plot_paths") if isinstance(project.get("plot_paths"), dict) else {}
    path = next((item for item in session.get("paths", []) if item.get("id") == session.get("chosen")), None)
    if not session.get("chosen") or path is None or index + 1 >= max(session.get("chapters") or [0]):
        return ""
    return f"{path['name']}：{path['premise']}"
