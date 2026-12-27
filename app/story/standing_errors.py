"""Mistakes that stayed in the book, told to everybody who reads it afterwards.

A chapter that cannot be mended is kept, with its drums at night although the
rule says lamps.  The next chapter was written from its summary and its last
page, so it beat the drums as well, and the critic of the third chapter took
both for the rule.  Whoever plans, writes, judges or remembers therefore gets
the confirmed mistakes of the chapters before, with what they should have said.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.evidence import told_before
from app.story.memory_integrity import chapter_content_hash

BACK = 4
PER_CHAPTER = 4
LINES = 8
_PLACES = re.compile(r"[（(]?P\d+-S\d+(?:\s*[、,，和与~～至到-]\s*P\d+-S\d+)*[）)]?")


def note_standing_errors(chapter: dict[str, Any], findings: list[dict[str, Any]]) -> None:
    """Keep the confirmed contradictions of the text as it is now; what was only told twice is no mistake to go by."""
    items = []
    for item in findings:
        if told_before(item):
            continue
        quotes = item.get("evidence") if isinstance(item.get("evidence"), list) else []
        quote = next((str(row.get("quote", "") if isinstance(row, dict) else row) for row in quotes if row), "")
        items.append({
            "wrong": quote.strip()[:80], "why": _PLACES.sub("", str(item.get("message", ""))).strip("，。；、 ")[:120],
            "right": str(item.get("authority_evidence", "") or "").strip()[:160],
        })
    if items:
        chapter["standing_errors"] = {
            "content_hash": chapter_content_hash(chapter.get("content", "")), "items": items[:PER_CHAPTER],
        }
    else:
        chapter.pop("standing_errors", None)


def standing_errors(chapter: dict[str, Any]) -> list[dict[str, Any]]:
    """Mistakes of a chapter; none once its text has been changed."""
    kept = chapter.get("standing_errors")
    if not isinstance(kept, dict) or kept.get("content_hash") != chapter_content_hash(chapter.get("content", "")):
        return []
    return [item for item in kept.get("items", []) if isinstance(item, dict)]


def error_line(item: dict[str, Any], limit: int = 160) -> str:
    return "；".join(part for part in (
        str(item.get("why", ""))[:limit] + (f"（写的是“{item['wrong'][:40]}”）" if item.get("wrong") else ""),
        f"应当以这句为准：{item['right'][:limit]}" if item.get("right") else "",
    ) if part)


def render_standing_errors(project: dict[str, Any], index: int) -> str:
    """The uncorrected mistakes of the last chapters before ``index + 1``, the latest first."""
    chapters = project.get("chapters", [])
    lines = [
        f"- 第{number}章：{error_line(item, 90)}"
        for number in range(index, max(0, index - BACK), -1)
        for item in standing_errors(chapters[number - 1])
    ]
    return "\n".join(lines[:LINES])
