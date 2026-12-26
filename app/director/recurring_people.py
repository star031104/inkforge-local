"""Somebody who keeps coming back gets a card.

Whoever has no card is one line in a ledger: who they are, what they look
like, what they did last.  That is enough for the clerk of one scene.  A
person who walks through every other chapter also has a temper, a way of
talking and things they know, and the memory drops relations and knowledge of
a name it has no card for.  From the third chapter on such a person gets a
card, written only from the passages they appear in and marked as automatic.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
import uuid

from app.llm.json_schemas import object_schema
from app.story.cast import cast_names
from app.story.minor_people import minor_states
from app.story.temporal_context import DYNAMIC_FIELDS

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

CHAPTERS = 3
PASSAGE_CHARS = 7000
_TEXTS = {
    "role": 60, "personality": 200, "voice": 160, "appearance": 80, "mannerisms": 80, "relationships": 160,
    "goal": 80, "knowledge": 200, "hard_limits": 120, "state": 80, "location": 40,
}
_STRINGS = {"type": "array", "items": {"type": "string"}}
SCHEMA = object_schema(
    {
        "same_person": {"type": "boolean"}, **{key: {"type": "string"} for key in _TEXTS},
        "aliases": _STRINGS, "dialogue_examples": _STRINGS,
    },
    ["same_person"],
)
SYSTEM = """你负责小说的人物档案。下面这个人没有人物卡，却已经在好几章里出场，后面还会来。只根据给出的正文，替这个人写一张人物卡，让以后的章节写到时，身份、脾气、说话的样子都接得上。
- 只写正文里看得到的。没有写到的留空字符串，不要编来历、动机和秘密。
- 前后写法不一样时，以最早写明的那一处为准。
- 先看这个称呼是不是一直指同一个人。如果只是一种身份或长相，几章里其实是不同的人，same_person 写 false，其余留空。
各项写法：
role：是什么人、做什么、归谁管或管着谁，30 字以内。
personality：从做过的事、说过的话看得出来的脾气，带上依据，80 字以内。
voice：说话的特点：长短、口气、常挂在嘴边的词、对不同的人有没有两样。
dialogue_examples：两到三句最像这个人的原话，从正文逐字照抄。
appearance：长相和身上固定不变的特征；只在某一场才有的衣着、伤势不写。
mannerisms：反复出现的小动作。
relationships：和主角、和别的主要人物现在是什么关系，怎么对待他们。
goal：在正文里明白表现出来的打算。
knowledge：已经知道、会影响说话做事的事；正文里明显还蒙在鼓里的也写明。
hard_limits：以后写到时不能写错的一两条（身份、职务、身体特征、和谁的关系）。
state、location：最后一次出场时的处境和所在。
aliases：正文里对这个人的其他叫法，逐字照抄。
只输出 JSON：{"same_person":true,"role":"","personality":"","voice":"","dialogue_examples":[],"appearance":"","mannerisms":"","relationships":"","goal":"","knowledge":"","hard_limits":"","state":"","location":"","aliases":[]}"""


def due_for_a_card(project: dict[str, Any], index: int) -> str:
    """The person of chapter ``index + 1`` most often met so far who has no card, or ``""``."""
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    number, seen = index + 1, {}
    for item in memory.get("minor_people", []):
        if isinstance(item, dict) and item.get("name") and 0 < int(item.get("chapter_number", 0) or 0) <= number:
            seen.setdefault(item["name"], set()).add(int(item["chapter_number"]))
    # Asked once: a card the author has thrown away does not come back.
    settled = cast_names(project) | set(memory.get("card_asked", []))
    waiting = [name for name, chapters in seen.items() if name not in settled and len(chapters) >= CHAPTERS and number in chapters]
    return max(waiting, key=lambda name: (len(seen[name]), name), default="")


def passages_with(project: dict[str, Any], index: int, name: str, limit: int = PASSAGE_CHARS) -> str:
    """Paragraphs that name the person and the line spoken right after, chapter by chapter."""
    rows = []
    for number, chapter in enumerate(project.get("chapters", [])[: index + 1], start=1):
        lines = [line.strip() for line in str(chapter.get("content", "")).splitlines() if line.strip()]
        named = {place for place, line in enumerate(lines) if name in line}
        spoken = {place + 1 for place in named if lines[place + 1 : place + 2] and lines[place + 1][0] in "“「\"'"}
        if named:
            rows.append((number, "\n".join(lines[place] for place in sorted(named | spoken))))
    if len(rows) > 6:
        rows = rows[:2] + rows[-4:]
    share = limit // max(1, len(rows))
    return "\n\n".join(f"【第{number}章】\n{text[:share]}" for number, text in rows)


def card_from(result: dict[str, Any], name: str, known: dict[str, Any], number: int, text: str, taken: set[str]) -> dict[str, Any]:
    """A cast entry; quotes and other names that are not in the text are left out."""
    def listed(key: str) -> list[str]:
        value = result.get(key)
        return list(dict.fromkeys(str(item).strip(" “”「」\"") for item in value if str(item).strip())) if isinstance(value, list) else []

    card = {key: str(result.get(key, "") or "").strip()[:limit] for key, limit in _TEXTS.items()}
    return {
        "id": str(uuid.uuid4()), "name": name, **card,
        "role": card["role"] or known.get("who", ""),
        "description": known.get("who", "") or card["role"],
        "appearance": card["appearance"] or known.get("look", ""),
        # With the surname only: 管事 alone would lead every 管事 of the book to this card.
        "aliases": [item for item in listed("aliases") if item in text and name[0] in item and item not in taken | {name}][:4],
        "dialogue_examples": [item for item in listed("dialogue_examples") if item in text][:3],
        "importance": "minor", "active": True, "source": "auto", "since_chapter": number,
        "last_state_chapter_number": number, "state_baseline": {key: "" for key in DYNAMIC_FIELDS},
    }


async def add_recurring_person(
    project: dict[str, Any], index: int, completion: Completion
) -> tuple[str, str] | None:
    """Give one such person a card in ``project``; returns ``(level, message)`` for the log."""
    name = due_for_a_card(project, index)
    if not name:
        return None
    known = minor_states(project["memory"], index + 2)[name]
    text = passages_with(project, index, name)
    others = "、".join(
        f"{item.get('name', '')}（{str(item.get('role', ''))[:20]}）" for item in project.get("characters", []) if item.get("name")
    )
    result, _warnings = await completion(
        project.get("settings", {}),
        [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": (
                f"【这个人】{name}：{known.get('who') or '身份没有写明'}\n【已有人物卡的人】{others or '无'}\n\n【正文里写到这个人的地方】\n{text}"
            )},
        ],
        temperature=0.2, max_tokens=1400, timeout_seconds=150, workload="extraction", schema=SCHEMA,
    )
    project["memory"].setdefault("card_asked", []).append(name)
    if result.get("same_person") is False:
        return "info", f"“{name}”在几章里不是同一个人，没有建人物卡"
    card = card_from(result, name, known, index + 1, text, cast_names(project))
    project.setdefault("characters", []).append(card)
    return "success", f"“{name}”反复出场，已按正文补了一张人物卡：{card['role'] or '身份没有写明'}。可以在人物里修改"
