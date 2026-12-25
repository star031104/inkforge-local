"""What the written chapters settled, for planning the volumes that come after them.

Every volume is planned before the first line of the book exists.  By the time
its turn comes, the chapters in front of it have moved things, made promises
and told secrets no plan mentioned.  Whatever is planned or read again by then
goes by the text: the summaries of the written chapters, and how people,
things and open matters stood after the last of them.
"""
from __future__ import annotations

from typing import Any

from app.llm.providers import is_local_endpoint
from app.story.authority_text import render_injuries, render_relationships
from app.story.continuity_state import render_items
from app.story.epistemics import pick_ledger
from app.story.matters import chapter_day, render_matters
from app.story.minor_people import render_roster

PEOPLE, LEARNED, RELATIONS, THINGS = 12, 5, 1400, 24
# What a small context has room for.
LOCAL_SHARE = 0.4
STATE_FIELDS = (("state", "", 160), ("location", "人在", 40), ("items", "身上有", 120), ("goal", "想", 100))


def written_events(project: dict[str, Any], before: int) -> dict[int, str]:
    """``{number: what its text tells}`` for the chapters ahead of ``before`` that have prose."""
    return {
        number: summary
        for number, chapter in enumerate(project.get("chapters", [])[: max(0, before - 1)], start=1)
        if str(chapter.get("content", "") or "").strip() and (summary := str(chapter.get("summary", "") or "").strip())
    }


def volume_text(volume: dict[str, Any]) -> str:
    """Everything a volume plan says, for finding the people and things it touches."""
    parts = [str(volume.get("synopsis", "")), *(str(item) for item in volume.get("turning_points", []))]
    parts += [str(item.get("event", "")) for item in volume.get("beats", []) if isinstance(item, dict)]
    parts += [f"{item.get('goal', '')}{item.get('turning_point', '')}" for item in volume.get("chapters", []) if isinstance(item, dict)]
    return "\n".join(parts)


def _person_now(character: dict[str, Any], last: int, about: str) -> str:
    """One line: state, place and belongings as saved, and what the person found out since the book began."""
    if int(character.get("last_state_chapter_number", 0) or 0) > last:
        return ""
    parts = [
        f"{label}{str(value)[:limit]}" for key, label, limit in STATE_FIELDS
        if (value := "、".join(map(str, field)) if isinstance(field := character.get(key), list) else str(field or "").strip())
    ]
    learned = pick_ledger([
        item for item in character.get("knowledge_ledger") or []
        if isinstance(item, dict) and item.get("active", True) and str(item.get("text", "")).strip()
        and 0 < int(item.get("chapter_number", 0) or 0) <= last
    ], about, LEARNED)
    if learned:
        parts.append("后来得知：" + "；".join(f"{str(item['text']).strip()[:70]}（第{item['chapter_number']}章）" for item in learned))
    return f"- {character.get('name', '')}：{'；'.join(parts)}" if parts else ""


def standing(project: dict[str, Any], before: int, about: str = "") -> str:
    """How everything stood after the last written chapter ahead of ``before``; ``""`` when there is none.

    What ``about`` touches comes first.
    """
    last = max(written_events(project, before), default=0)
    if not last:
        return ""
    share = LOCAL_SHARE if is_local_endpoint(project.get("settings", {})) else 1
    today = chapter_day(project, last - 1)
    people = [
        line for item in project.get("characters", [])[: int(PEOPLE * share)]
        if isinstance(item, dict) and item.get("active", True) is not False and (line := _person_now(item, last, about))
    ]
    blocks = (
        ("人物现在怎样", "\n".join(people)),
        ("人物关系", render_relationships(project, about, int(RELATIONS * share))),
        ("东西现在在哪", render_items(project, last, about, int(THINGS * share))),
        ("没好的伤", render_injuries(project, last)),
        ("没办完的事和期限", render_matters(project, last, today, about)),
        ("已经用过的配角名字", render_roster(project, last)),
    )
    return f"【正文写到第 {last} 章{f'（{today}）' if today else ''}时的局面（和前面的规划不同时，以这里为准）】\n" + "\n".join(
        f"〔{title}〕\n{text}" for title, text in blocks if text
    )
