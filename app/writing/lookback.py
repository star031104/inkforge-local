"""Look back at the manuscript before writing (read-only tool calls).

NstAgent (2026) showed that a writer who can *search and re-read* earlier
chapters makes fewer continuity errors than one that only sees a summary
(20K words, DeepSeek: 8.35 vs 9.79 errors per 10K words without the tools).
InkForge already compiles structured state into every prompt; this module
adds the other half for endpoints that support OpenAI ``tools``:

1. the writing model receives the chapter brief and three read-only tools —
   ``search_manuscript``, ``read_chapter`` and ``character_state`` — and may
   call them a few times;
2. every tool answers from accepted text *before* the current chapter (the
   temporal view), never from later chapters or author-only notes;
3. only the verbatim excerpts the tools returned are injected into the prose
   prompt as "前文回查摘录".  The model's own notes are not, so a look-up can
   add evidence but never invents a fact.

Endpoints without tool support (local llama.cpp builds, some proxies) are
detected by the first rejection and skipped from then on.
"""
from __future__ import annotations

import json
import os
import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.errors import planning_exception_detail
from app.llm.providers import is_local_endpoint, normalize_base_url
from app.story.temporal_context import chapter_context
from app.writing.craft_settings import craft_setting

ToolChat = Callable[..., Awaitable[dict[str, Any]]]

MAX_ROUNDS = 4
MAX_CALLS = 8
MAX_MATERIAL_CHARS = 3600
_REJECTED_ENDPOINTS: set[str] = set()

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_manuscript",
            "description": "在本章之前已写成的正文里按关键词检索，返回最相关的原文片段（带章号）。",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "人名、物件、地点或事件关键词"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_chapter",
            "description": "读取本章之前某一章的开头或结尾原文。",
            "parameters": {
                "type": "object",
                "properties": {
                    "chapter_number": {"type": "integer"},
                    "part": {"type": "string", "enum": ["start", "end"]},
                },
                "required": ["chapter_number"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "character_state",
            "description": "查询人物截至本章开始时的权威状态（位置、持有物、伤势、知情）。",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
]

SYSTEM = (
    "你是长篇小说作者，动笔写下一章之前先核对前文。根据本章任务，"
    f"用工具查清会用到的物件下落、约定的原话、地方的样子和前文措辞，最多查 {MAX_CALLS} 处，可以一次查几处；"
    "查清后直接回复“已核对”。不要写正文，不要编造工具没有返回的内容。"
)


def _endpoint_key(settings: dict[str, Any]) -> str:
    return normalize_base_url(str(settings.get("base_url", ""))) + "|" + str(settings.get("model", ""))


def should_lookback(
    project: dict[str, Any], chapter_index: int, mode: str, config: dict[str, Any] | None = None
) -> bool:
    """``lookback_tools``: "auto" (cloud endpoints), "always" or "off"."""
    if os.environ.get("INKFORGE_LOOKBACK", "").strip().lower() == "off":
        return False
    setting = str(craft_setting(project, "lookback_tools", config) or "auto").lower()
    if setting == "off" or chapter_index <= 0 or mode in {"rewrite", "expand"}:
        return False
    settings = project.get("settings", {}) if isinstance(project.get("settings"), dict) else {}
    if not str(settings.get("base_url", "")).strip() or _endpoint_key(settings) in _REJECTED_ENDPOINTS:
        return False
    if setting == "always":
        return True
    return not is_local_endpoint(settings)


def _bigrams(text: str) -> set[str]:
    compact = "".join(re.findall(r"[㐀-鿿A-Za-z0-9]", text))
    return {compact[i : i + 2] for i in range(max(0, len(compact) - 1))}


def _prior_chapters(project: dict[str, Any], index: int) -> list[tuple[int, dict[str, Any]]]:
    return [
        (number, chapter)
        for number, chapter in enumerate(project.get("chapters", [])[:index], start=1)
        if isinstance(chapter, dict) and str(chapter.get("content", "")).strip()
    ]


def search_manuscript(project: dict[str, Any], index: int, query: str, limit: int = 3) -> str:
    wanted = _bigrams(query)
    if not wanted:
        return "检索词为空。"
    scored: list[tuple[float, int, str]] = []
    for number, chapter in _prior_chapters(project, index):
        for paragraph in re.split(r"\n\s*\n|\n", str(chapter.get("content", ""))):
            text = paragraph.strip()
            if len(text) < 8:
                continue
            overlap = len(wanted & _bigrams(text))
            if overlap:
                scored.append((overlap / (len(wanted) ** 0.5) + number * 1e-4, number, text[:320]))
    scored.sort(reverse=True)
    if not scored:
        return f"前文没有提到“{query}”。"
    return "\n".join(f"[第{number}章] {text}" for _score, number, text in scored[:limit])


def read_chapter(project: dict[str, Any], index: int, number: int, part: str = "end") -> str:
    chapters = dict(_prior_chapters(project, index))
    chapter = chapters.get(int(number or 0))
    if not chapter:
        return f"第{number}章不在可读范围（只能读取本章之前已写成的章节）。"
    content = str(chapter.get("content", ""))
    excerpt = content[:600] if part == "start" else content[-600:]
    return f"[第{number}章·{'开头' if part == 'start' else '结尾'}] {excerpt}"


def character_state(project: dict[str, Any], index: int, name: str) -> str:
    view = chapter_context(project, index)
    target = str(name or "").strip()
    for character in view.get("characters", []):
        if not isinstance(character, dict):
            continue
        names = [str(character.get("name", ""))] + [str(item) for item in character.get("aliases", []) or []]
        if target and any(target in item or item in target for item in names if item):
            fields = {
                key: character.get(key)
                for key in ("name", "state", "location", "items", "emotion", "injuries")
                if character.get(key) not in (None, "", [])
            }
            try:
                state_chapter = int(character.get("last_state_chapter_number", 0) or 0)
            except (TypeError, ValueError):
                state_chapter = 0
            if state_chapter > index:
                fields = {"name": fields.get("name", target), "note": "保存的动态状态来自后续章节，此处不提供。"}
            knowledge = [
                str(entry.get("fact") or entry.get("summary") or "")
                for entry in character.get("knowledge_ledger", []) or []
                if isinstance(entry, dict) and int(entry.get("chapter_number", 0) or 0) <= index
            ]
            if knowledge:
                fields["knows"] = [item for item in knowledge if item][-6:]
            return "[人物状态] " + json.dumps(fields, ensure_ascii=False)[:600]
    return f"人物表中没有“{target}”。"


def execute_tool(project: dict[str, Any], index: int, name: str, arguments: dict[str, Any]) -> str:
    if name == "search_manuscript":
        return search_manuscript(project, index, str(arguments.get("query", "")))
    if name == "read_chapter":
        try:
            number = int(arguments.get("chapter_number", 0) or 0)
        except (TypeError, ValueError):
            number = 0
        return read_chapter(project, index, number, str(arguments.get("part", "end")))
    if name == "character_state":
        return character_state(project, index, str(arguments.get("name", "")))
    return f"未知工具：{name}"


def chapter_brief(project: dict[str, Any], index: int, instruction: str = "") -> str:
    chapter = project.get("chapters", [])[index]
    route = chapter.get("route", {}) if isinstance(chapter.get("route"), dict) else {}
    plan = chapter.get("plan", {}) if isinstance(chapter.get("plan"), dict) else {}
    lines = [f"即将写第{index + 1}章《{chapter.get('title', '')}》。"]
    for key, label in (("goal", "目标"), ("conflict", "阻力"), ("turning_point", "转折"), ("ending_hook", "收束")):
        value = route.get(key) or plan.get(key)
        if value:
            lines.append(f"{label}：{value}")
    if chapter.get("scene_goal"):
        lines.append(f"场景目标：{chapter['scene_goal']}")
    if instruction:
        lines.append(f"作者要求：{instruction}")
    names = [str(c.get("name", "")) for c in project.get("characters", []) if isinstance(c, dict) and c.get("name")]
    if names:
        lines.append("人物表：" + "、".join(names[:20]))
    lines.append(
        f"可读取第 1–{index} 章。上一章结尾、近几章摘要、出场人物的资料、日子和没办完的事，动笔时另外会给你，不用再查；"
        "这里查它们没有写细的：更早说定的话、东西当时交给了谁、放在哪里、数目最初是怎么说的。"
    )
    return "\n".join(lines)


async def run_lookback(
    project: dict[str, Any],
    index: int,
    *,
    chat_tools: ToolChat,
    instruction: str = "",
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Let the model call the read-only tools; return the verbatim excerpts.

    Returns ``{"material": str, "calls": [{"tool", "arguments"}], "skipped": reason}``.
    """
    settings = settings or project.get("settings", {})
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": chapter_brief(project, index, instruction)},
    ]
    excerpts: list[str] = []
    calls: list[dict[str, Any]] = []
    for _round in range(MAX_ROUNDS):
        try:
            message = await chat_tools(settings, messages, TOOLS)
        except Exception as exc:  # noqa: BLE001 - tools are optional
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status in {400, 404, 422} and not calls:
                _REJECTED_ENDPOINTS.add(_endpoint_key(settings))
            return {"material": _material(excerpts), "calls": calls, "skipped": planning_exception_detail(exc)}
        # A call left without an answer makes the endpoint refuse the next round,
        # so what is not going to be looked up is not in the history either.
        tool_calls = [call for call in message.get("tool_calls") or [] if isinstance(call, dict)][:MAX_CALLS - len(calls)]
        if not tool_calls:
            break
        turn = {"role": "assistant", "content": message.get("content") or "", "tool_calls": tool_calls}
        if message.get("reasoning_content"):
            turn["reasoning_content"] = message["reasoning_content"]
        messages.append(turn)
        for call in tool_calls:
            function = call.get("function") if isinstance(call.get("function"), dict) else {}
            name = str(function.get("name", ""))
            try:
                arguments = json.loads(function.get("arguments") or "{}")
            except (TypeError, ValueError):
                arguments = {}
            if not isinstance(arguments, dict):
                arguments = {}
            result = execute_tool(project, index, name, arguments)
            calls.append({"tool": name, "arguments": arguments})
            if result.startswith("["):
                excerpts.append(result)
            messages.append({
                "role": "tool",
                "tool_call_id": str(call.get("id", "")),
                "content": result,
            })
        if len(calls) >= MAX_CALLS:
            break
    return {"material": _material(excerpts), "calls": calls, "skipped": ""}


def _material(excerpts: list[str]) -> str:
    lines: list[str] = []
    for line in "\n".join(dict.fromkeys(excerpts)).split("\n"):
        # Two searches often find the same paragraph.
        if not (line.startswith("[第") and line in lines):
            lines.append(line)
    material = "\n".join(lines)
    return material if len(material) <= MAX_MATERIAL_CHARS else material[:MAX_MATERIAL_CHARS].rsplit("\n", 1)[0]
