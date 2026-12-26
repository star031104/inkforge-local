"""Things that can happen on the spot, thought up before a volume is laid out.

Asked for a whole volume at once, a model falls back on one device: a record
is found, copied, hidden and demanded, chapter after chapter.  A separate call
first collects accidents, work, weather and people of this particular world,
and the beat sheet then picks from them.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.core.text import bounded_excerpt
from app.llm.json_schemas import object_schema
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_INCIDENTS_PROMPT
from app.story.chapter_moves import about_records
from app.story.memory import lexical_similarity
from app.story.season import out_of_season, seasons_of

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

INCIDENTS_SCHEMA = object_schema({
    "incidents": {"type": "array", "items": object_schema(
        {"event": {"type": "string"}, "forces": {"type": "string"}}, ["event"],
    )},
})
MIN_INCIDENTS, MAX_INCIDENTS = 6, 16
PER_CHAPTER = 0.8
SAME_INCIDENT = 0.45
ALREADY_TOLD = 0.4


def incident_count(chapters: int) -> int:
    return max(MIN_INCIDENTS, min(MAX_INCIDENTS, round(chapters * PER_CHAPTER)))


def usable_incidents(raw: Any, told: list[str]) -> list[str]:
    """Distinct happenings that are neither paperwork nor already told, one line each."""
    lines: list[str] = []
    events: list[str] = []
    items = raw.get("incidents") if isinstance(raw, dict) else None
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        event = str(item.get("event", "") or "").strip()[:140]
        if len(event) < 12 or about_records(event):
            continue
        if any(lexical_similarity(event, other) >= SAME_INCIDENT for other in events):
            continue
        if any(lexical_similarity(event, other) >= ALREADY_TOLD for other in told):
            continue
        events.append(event)
        forces = str(item.get("forces", "") or "").strip()[:80]
        lines.append(f"{event}{f'（{forces}）' if forces else ''}")
    return lines[:MAX_INCIDENTS]


async def imagine_incidents(
    project: dict[str, Any], volume: dict[str, Any], told: list[str], completion: Completion
) -> tuple[list[str], list[str]]:
    """``(lines, warnings)``; a failed call only means the sheet is planned without them."""
    chapters = int(volume["chapter_end"]) - int(volume["chapter_start"]) + 1
    count = incident_count(chapters)
    people = "\n".join(
        f"- {item.get('name', '')}：{str(item.get('role', ''))[:60]}。{str(item.get('description', ''))[:120]}"
        for item in project.get("characters", [])[:16] if item.get("active", True) is not False
    )
    world = "\n".join(
        f"- {item.get('title', '')}：{str(item.get('content', ''))[:160]}" for item in project.get("world_entries", [])[:16]
        if isinstance(item, dict)
    )
    earlier, seasons = "\n".join(f"- {text[:80]}" for text in told[-40:]), seasons_of(project, volume.get("time_span"))
    user = f"""{author_block(project, project.get('production_spec', ''), 5000, 1500)}
【作者规则】
{bounded_excerpt(project.get('book_rules', ''), 1600)}
【人物】
{people}
【世界】
{world or '见作者原文。'}
【这一卷】
《{volume.get('title', '')}》，{volume.get('time_span', '') or '时间未写明'}，主要在{volume.get('primary_arena', '') or '作者原文里的地方'}
{f"时令：{seasons}。天气、衣着、草木、活计都照这个想{chr(10)}" if seasons else ''}\
梗概：{volume.get('synopsis', '')}
关键转折：{'；'.join(str(item) for item in volume.get('turning_points', []))}
【已经写过的事】
{earlier or '没有，这是开头。'}
【要多少条】
{count} 条"""
    try:
        result, warnings = await completion(
            project.get("settings", {}),
            [{"role": "system", "content": DIRECTOR_INCIDENTS_PROMPT}, {"role": "user", "content": user}],
            temperature=0.8, max_tokens=600 + 130 * count, timeout_seconds=240,
            token_ceiling=1000 + 200 * count, schema=INCIDENTS_SCHEMA,
        )
    except (ValueError, KeyError, TypeError) as exc:
        return [], [f"本卷的现场事件没有想出来，直接排节拍表：{str(exc)[:120]}"]
    return [line for line in usable_incidents(result, told) if not out_of_season(project, line, volume.get("time_span"))], warnings
