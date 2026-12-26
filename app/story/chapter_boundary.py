"""What the previous chapter actually ended on, read from its prose."""
from __future__ import annotations

import re
from typing import Any

PREVIOUS_ENDING_MIN_CHARS = 400
PREVIOUS_ENDING_MAX_CHARS = 1000
PREVIOUS_ENDING_TITLE = "上一章真实结尾（只用于承接，不复述、不重写）"
# 五月初十清早，… and 天刚亮，…: a chapter that opens by reading out the calendar.
_CALENDAR = re.compile(
    r"^[^，。！？“]{0,8}?(?:[正一二三四五六七八九十冬腊\d]{1,3}月[初十廿二三\d]|第[一二三四五六七八九十\d]+[天日夜]|[次翌当]日|[当这][天夜晚]"
    r"|清[晨早]|傍晚|晌午|天(?:刚|还没|色|光|一亮|亮)|[子丑寅卯辰巳午未申酉戌亥]时)"
)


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


def first_lines(project: dict[str, Any], index: int, back: int = 3, chars: int = 24) -> list[tuple[int, str]]:
    """``(chapter number, how it opens)`` of the chapters just before this one, the oldest first."""
    rows = []
    for number, chapter in list(enumerate(project.get("chapters", [])[:max(0, index)], start=1))[-back:]:
        if text := str(chapter.get("content", "") or "").strip():
            rows.append((number, text.split("\n", 1)[0].strip()[:chars]))
    return rows


def opening_note(project: dict[str, Any], index: int) -> str:
    """How the last chapters opened, and another way to begin when they all read out the day first."""
    lines = first_lines(project, index)
    if len(lines) < 2:
        return ""
    listed = "；".join(f"第{number}章「{line}」" for number, line in lines)
    if sum(bool(_CALENDAR.match(line)) for _number, line in lines) < 2:
        return f"前几章的开头：{listed}。这一章换一种开法。"
    return (
        f"前几章都是先报日子、时辰再开场：{listed}。这一章的第一句不报日子，也不写天色，"
        "从一句话、一个动作或者一件正在变的东西开始；是哪一天、中间隔了几天，放到第二三句以后顺手带出来。"
    )
