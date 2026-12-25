"""The few facts of a book that are easy to write the wrong way round.

真正的潮比官历早 is one line in the author's text, and one slip in chapter two,
with the drum three quarters late instead of early, turns the whole evidence
of the book against itself once the memory has stored it.  The bible names
such facts with the wrong version next to them, and planner, writer, critics
and memory all read the same lines.
"""
from __future__ import annotations

from typing import Any

from app.story.memory import lexical_similarity, relevance

ALWAYS = 2
PER_CHAPTER = 5
# How much of an answer's wording a secret must share to be told with it.
SAME_ANSWER = 0.12


def _master(project: dict[str, Any]) -> dict[str, Any]:
    planning = project.get("planning", {}) if isinstance(project.get("planning"), dict) else {}
    return planning.get("master") or {}


def core_facts(project: dict[str, Any]) -> list[dict[str, Any]]:
    rows = _master(project).get("core_facts", [])
    return [item for item in rows if isinstance(item, dict) and item.get("line")] if isinstance(rows, list) else []


def fact_line(item: dict[str, Any]) -> str:
    wrong = str(item.get("wrong", "") or "").strip()
    return f"{item['line']}" + (f"（写反的样子：{wrong}）" if wrong else "")


def told_in(project: dict[str, Any], item: dict[str, Any]) -> int:
    """The chapter whose answer contains a secret fact; 0 when no answer does."""
    answers = _master(project).get("mystery_answers", [])
    closest, chapter = SAME_ANSWER, 0
    for answer in answers if isinstance(answers, list) else []:
        if not isinstance(answer, dict):
            continue
        near = lexical_similarity(str(item["line"]), f"{answer.get('question', '')}{answer.get('truth', '')}")
        if near >= closest:
            closest, chapter = near, int(answer.get("reveal_chapter") or 0)
    return chapter


def is_hidden(project: dict[str, Any], item: dict[str, Any], number: int) -> bool:
    """Whether the reader may not know this fact yet in chapter ``number`` (0 while planning)."""
    if not item.get("secret"):
        return False
    chapter = told_in(project, item)
    return not number or not chapter or number < chapter


def render_core_facts(project: dict[str, Any], number: int = 0) -> str:
    """One line per fact for planners and critics; what the reader may not know yet is marked."""
    lines = []
    for item in core_facts(project):
        hidden = is_hidden(project, item, number)
        chapter = told_in(project, item) if hidden else 0
        until = f"第 {chapter} 章揭开之前" if chapter else "揭开之前"
        lines.append(f"- {fact_line(item)}" + (f"｜{until}读者和人物都不知道，只能照它埋线索，不能说破" if hidden else ""))
    return "\n".join(lines)


def chapter_core_facts(project: dict[str, Any], text: str, number: int, limit: int = PER_CHAPTER) -> list[str]:
    """What the writer of chapter ``number`` must not turn around: the first ones, then those it touches."""
    known = [item for item in core_facts(project) if not is_hidden(project, item, number)]
    near = sorted(
        ((score, item) for item in known[ALWAYS:] if (score := relevance(text, str(item["line"]))) > 0),
        key=lambda row: row[0], reverse=True,
    )
    return [fact_line(item) for item in [*known[:ALWAYS], *(item for _score, item in near)][:limit]]
