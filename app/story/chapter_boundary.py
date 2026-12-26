"""What the previous chapter actually ended on, read from its prose."""
from __future__ import annotations

import re
from typing import Any

PREVIOUS_ENDING_MIN_CHARS = 400
PREVIOUS_ENDING_MAX_CHARS = 1000
PREVIOUS_ENDING_TITLE = "上一章真实结尾（只用于承接，不复述、不重写）"


def previous_ending_text(project: dict[str, Any], index: int) -> str:
    """Whole closing paragraphs of the chapter before ``index``; ``""`` when unwritten."""
    chapters = project.get("chapters", [])
    if not 0 < index < len(chapters):
        return ""
    paragraphs = [
        item.strip()
        for item in re.split(r"\n+", str(chapters[index - 1].get("content", "") or ""))
        if item.strip()
    ]
    chosen: list[str] = []
    size = 0
    for paragraph in reversed(paragraphs):
        if chosen and (
            size >= PREVIOUS_ENDING_MIN_CHARS or size + len(paragraph) > PREVIOUS_ENDING_MAX_CHARS
        ):
            break
        chosen.append(paragraph)
        size += len(paragraph)
    text = "\n".join(reversed(chosen))
    if len(text) <= PREVIOUS_ENDING_MAX_CHARS:
        return text
    # One oversized paragraph: start at the first sentence inside the window.
    tail = text[-PREVIOUS_ENDING_MAX_CHARS:]
    boundary = re.search(r"[。！？!?][”’」』]?", tail)
    return tail[boundary.end():].strip() if boundary and boundary.end() < len(tail) else tail


def previous_closing_state(project: dict[str, Any], index: int) -> str:
    """Closing state from the written chapter; its plan only when nothing is settled."""
    chapters = project.get("chapters", [])
    if not 0 < index < len(chapters):
        return ""
    previous = chapters[index - 1]
    settlement = previous.get("settlement") if isinstance(previous.get("settlement"), dict) else {}
    plan = previous.get("plan") if isinstance(previous.get("plan"), dict) else {}
    written = settlement.get("closing_state") or previous.get("summary")
    if str(written or "").strip():
        return str(written).strip()
    planned = str(plan.get("exit_state") or plan.get("ending_hook") or "").strip()
    if planned and str(previous.get("content", "")).strip():
        return f"{planned}（仅为原计划，与上一章真实结尾不一致时以真实结尾为准）"
    return planned


def last_lines(project: dict[str, Any], index: int, back: int = 3, chars: int = 44) -> list[tuple[int, str]]:
    """``(chapter number, its last sentence)`` of the chapters just before this one, the oldest first."""
    rows = []
    for number, chapter in list(enumerate(project.get("chapters", [])[:max(0, index)], start=1))[-back:]:
        text = str(chapter.get("content", "") or "").strip()
        if sentences := [item.strip() for item in re.findall(r"[^。！？!?\n]+[。！？!?”’」』]*", text) if item.strip()]:
            rows.append((number, sentences[-1][-chars:]))
    return rows
