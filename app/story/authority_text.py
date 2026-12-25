"""Story authority as text for planners and critics, most relevant first.

Both used to receive JSON cut to a length: the first and last cards of the
cast survived and the ones in between were lost, often the very people the
chapter is about.  Here the people named in the chapter come first and
complete, everyone else gets one line, and a limit drops whole entries from
the end instead of the middle of a card.
"""
from __future__ import annotations

from typing import Any

from app.story.epistemics import _active_character_names, pick_ledger
from app.story.lore import activate_lore
from app.story.memory import relevance

LEDGER_ITEMS = 8


def _text(value: Any, limit: int) -> str:
    if isinstance(value, list):
        value = "、".join(str(item) for item in value if str(item).strip())
    return str(value or "").strip()[:limit]


def _number(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def people_named(project: dict[str, Any], text: str) -> set[str]:
    """Names of the characters ``text`` mentions, by name or alias."""
    return _active_character_names(project, text)


def _first_mention(character: dict[str, Any], text: str) -> int:
    aliases = character.get("aliases") if isinstance(character.get("aliases"), list) else []
    found = [text.find(name) for name in (str(character.get("name", "")).strip(), *map(str, aliases)) if name.strip()]
    return min((position for position in found if position >= 0), default=len(text))


def character_card(
    character: dict[str, Any], chapter_number: int = 0, *, secrets: bool = False, scene_text: str = ""
) -> str:
    """One full card.  State saved by a later chapter is left out and said so."""
    lines = [f"【{_text(character.get('name'), 24)}】{_text(character.get('role'), 80)}"]

    def add(label: str, value: Any, limit: int) -> None:
        text = _text(value, limit)
        if text:
            lines.append(f"{label}：{text}")

    add("别名", character.get("aliases"), 40)
    add("设定（不可改写）", character.get("description"), 520)
    add("外貌", character.get("appearance"), 160)
    add("绝不可写偏", character.get("hard_limits"), 200)
    add("性格", character.get("personality"), 160)
    add("底线", character.get("values"), 100)
    add("说话方式", character.get("voice"), 100)
    if secrets:
        add("只有本人知道的事", character.get("secrets"), 360)
    state_chapter = _number(character.get("last_state_chapter_number"))
    if chapter_number and state_chapter > chapter_number:
        lines.append(f"现状：保存的状态来自后面的第 {state_chapter} 章，此处不提供，以此前已发生的事为准。")
    else:
        for label, key, limit in (
            ("现状", "state", 200), ("可变外观", "appearance_state", 120), ("位置", "location", 60),
            ("随身物品", "items", 160), ("情绪", "emotion", 60), ("目标", "goal", 140),
        ):
            add(label, character.get(key), limit)
    add("开篇所知", character.get("knowledge_baseline") or character.get("knowledge"), 200)
    ledger = pick_ledger([
        item for item in character.get("knowledge_ledger", []) or []
        if isinstance(item, dict) and item.get("active", True) and str(item.get("text", "")).strip()
        and (not chapter_number or _number(item.get("chapter_number")) <= chapter_number)
    ], scene_text, LEDGER_ITEMS)
    if ledger:
        lines.append("后来得知：" + "；".join(
            _text(item.get("text"), 90)
            + (f"（第{_number(item.get('chapter_number'))}章" if _number(item.get("chapter_number")) else "（开篇前")
            + ("，只是猜测）" if str(item.get("certainty", "")) == "suspected" else "）")
            for item in ledger
        ))
    return "\n".join(lines)


def character_line(character: dict[str, Any]) -> str:
    return f"- {_text(character.get('name'), 24)}：{_text(character.get('role'), 60)}。{_text(character.get('description'), 80)}"


def render_people(
    project: dict[str, Any], scene_text: str, chapter_number: int, limit: int, *, secrets: bool = False
) -> str:
    """People of the chapter in full, the rest of the cast in one line each."""
    cast = [
        item for item in project.get("characters", [])
        if isinstance(item, dict) and item.get("active", True) and str(item.get("name", "")).strip()
    ]
    named = people_named(project, scene_text)
    # The lead anchors every chapter; the others in the order the scene names them.
    present = cast[:1] + sorted(
        (item for item in cast[1:] if str(item.get("name", "")).strip() in named),
        key=lambda item: _first_mention(item, scene_text),
    )
    absent = [item for item in cast if item not in present]
    lines = [character_line(item) for item in absent]
    room = limit - min(sum(len(line) + 1 for line in lines), limit // 4)
    cards: list[str] = []
    for item in present:
        card = character_card(item, chapter_number, secrets=secrets, scene_text=scene_text)
        if len(card) > room:
            lines.insert(0, character_line(item))
            continue
        cards.append(card)
        room -= len(card) + 2
    text = "\n\n".join(cards)
    others = ""
    for line in lines:
        if len(text) + len(others) + len(line) + 20 > limit:
            break
        others += line + "\n"
    return (text + (f"\n\n本章没有提到的人物：\n{others}" if others else "")).strip()


def render_relationships(project: dict[str, Any], scene_text: str, limit: int) -> str:
    """Current relationships as lines, the ones between people of the chapter first."""
    named = people_named(project, scene_text)
    rows = []
    for order, item in enumerate(project.get("memory", {}).get("relationships", [])):
        if not isinstance(item, dict) or item.get("active", True) is False:
            continue
        pair = {str(item.get("left", "")).strip(), str(item.get("right", "")).strip()}
        parts = [f"{item.get('left', '')}—{item.get('right', '')}：{_text(item.get('state'), 120)}"]
        parts += [
            f"{label}：{_text(item.get(key), 80)}"
            for key, label in (("trust", "信任"), ("tension", "张力"), ("knowledge_gap", "信息差"))
            if _text(item.get(key), 80)
        ]
        rows.append((len(pair & named), order, "- " + "；".join(parts)))
    rows.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return _fit([row[2] for row in rows], limit)


def render_description_ledger(project: dict[str, Any], scene_text: str, limit: int) -> str:
    named = people_named(project, scene_text)
    rows = [
        f"- {_text(item.get('character'), 24) or '场景'}｜{_text(item.get('aspect'), 24)}：{_text(item.get('phrase'), 80)}"
        for item in reversed(project.get("memory", {}).get("description_ledger", []))
        if isinstance(item, dict) and str(item.get("phrase", "")).strip()
        and (not item.get("character") or not named or str(item.get("character")) in named)
    ]
    return _fit(rows, limit)


def render_open_notes(project: dict[str, Any], scene_text: str, limit: int = 8) -> str:
    """Unresolved continuity notes, the ones about this chapter first."""
    notes = []
    for order, item in enumerate(project.get("memory", {}).get("continuity_notes", [])):
        if not isinstance(item, dict) or item.get("resolved", False):
            continue
        text = _text(item.get("text") or item.get("message") or item.get("note") or item.get("description"), 160)
        if text:
            notes.append((relevance(scene_text, text), order, f"- {text}"))
    notes.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return "\n".join(row[2] for row in notes[:limit])


def render_lore(project: dict[str, Any], scene_text: str, index: int, limit: int) -> str:
    """World-book entries in force: named by the chapter first, then the constant ones."""
    entries = activate_lore(project, scene_text, index, people_named(project, scene_text))
    def rank(entry: dict[str, Any]) -> tuple[int, int]:
        keys = entry.get("keys") if isinstance(entry.get("keys"), list) else []
        hits = sum(scene_text.count(str(key)) for key in keys if str(key).strip())
        return -min(hits, 9), int(entry.get("order", 100) or 100)
    return _fit(
        [f"【{_text(item.get('title'), 40)}】{_text(item.get('content'), 900)}" for item in sorted(entries, key=rank)], limit
    )


def _fit(rows: list[str], limit: int) -> str:
    """Whole rows that fit into ``limit``; the rest are dropped from the end."""
    kept: list[str] = []
    size = 0
    for row in rows:
        if size + len(row) + 1 > limit:
            continue
        kept.append(row)
        size += len(row) + 1
    return "\n".join(kept)
