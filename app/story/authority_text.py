"""Story authority as text for planners and critics, most relevant first.

Both used to receive JSON cut to a length: the first and last cards of the
cast survived and the ones in between were lost, often the very people the
chapter is about.  Here the people named in the chapter come first and
complete, everyone else gets one line, and a limit shortens the cards of
those the chapter names least instead of cutting one in the middle.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.llm.together import is_roomy
from app.story.cast import names_of
from app.story.continuity_state import INJURY_STATE_LABELS, injury_states, render_items
from app.story.epistemics import CLAIMS_LABEL, NOT_YET_KNOWN, _active_character_names, claims_of, not_yet_known, pick_ledger
from app.story.lore import activate_lore
from app.story.matters import render_reckoning
from app.story.memory import nearness
from app.story.minor_people import render_minor_people
from app.story.outlived import outlived
from app.story.told_since import secrets_by_now

LEDGER_ITEMS = 8
# Everything settled this many chapters back is listed; older events by how near they are.
RECENT_EVENT_CHAPTERS = 4
OLDER_EVENTS = 10
SETTLED_FACTS = 24
# A model on the user's own machine reads slowly, and little at a time.
LOCAL_SCALE = 0.55
# So much more a fact of the last chapter counts.
FRESH = 0.3
OWN_SECRETS = "只有本人知道的事"
SHORT_OF_ROOM = "这一章也出场，篇幅不够，只写要点"
NOT_NAMED = "本章没有提到的人物"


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


def _mentions(character: dict[str, Any], text: str) -> tuple[int, int]:
    """How often ``text`` names somebody, and where it does so first."""
    names = sorted((name for name in names_of(character) if name), key=len, reverse=True)
    found = [match.start() for match in re.finditer("|".join(map(re.escape, names)), text)] if names else []
    return len(found), min(found, default=len(text))


def _clause(value: Any, limit: int) -> str:
    """Up to ``limit`` characters of it, ended where one of its clauses ends."""
    text = _text(value, 4000)
    if len(text) <= limit:
        return text
    ends = [max(text.rfind(mark, 0, limit) for mark in marks) for marks in ("。；", "，、")]
    end = next((place for place in ends if place > limit // 2), 0)
    return text[:end or limit]


def character_card(
    character: dict[str, Any], chapter_number: int = 0, *, secrets: bool = False, scene_text: str = "",
    claims: Sequence[str] = (), project: dict[str, Any] | None = None,
) -> str:
    """One full card.  State saved by a later chapter is left out and said so.

    With ``project`` it says as well what on it has ceased to be true since: whom he has told, which day is over.
    """
    lines = [f"【{_text(character.get('name'), 24)}】{_text(character.get('role'), 80)}"]

    def add(label: str, value: Any, limit: int) -> None:
        text = _text(value, limit)
        if text:
            lines.append(f"{label}：{text}")

    add("别名", character.get("aliases"), 40)
    add("设定（不可改写）", character.get("description"), 520)
    # The first chapter has it in its list of who knows what, beside everything else of that morning.
    if chapter_number > 1:
        add(NOT_YET_KNOWN, "；".join(not_yet_known(character, chapter_number)), 400)
    add("外貌", character.get("appearance"), 160)
    add("绝不可写偏", character.get("hard_limits"), 200)
    if project and (over := secrets_by_now(project, chapter_number, character.get("hard_limits") or "")):
        lines.append(over)
    add("性格", character.get("personality"), 160)
    add("底线", character.get("values"), 100)
    add("说话方式", character.get("voice"), 180)
    if secrets:
        add(OWN_SECRETS, character.get("secrets"), 360)
        if project and (told := secrets_by_now(project, chapter_number, character.get("secrets") or "")):
            lines.append(told)
    state_chapter = _number(character.get("last_state_chapter_number"))
    if chapter_number and state_chapter > chapter_number:
        lines.append(f"现状：保存的状态来自后面的第 {state_chapter} 章，此处不提供，以此前已发生的事为准。")
    else:
        for label, key, limit in (
            ("现状", "state", 200), ("可变外观", "appearance_state", 120), ("位置", "location", 60),
            ("随身物品", "items", 160), ("情绪", "emotion", 60),
        ):
            add(label, character.get(key), limit)
        # What the whole book is about is nothing he can want on its first morning.
        if chapter_number == 1 and character.get("first_goal"):
            add("这时候想的", character["first_goal"], 140)
        elif wants := goal_line(character, chapter_number, project):
            lines.append(wants)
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
    if claims:
        lines.append(f"{CLAIMS_LABEL}：" + "；".join(claims))
    return "\n".join(lines)


# A goal nobody has touched for so long may have been reached, or given up.
GOAL_HOLDS = 10


def goal_line(character: dict[str, Any], chapter_number: int | None, project: dict[str, Any] | None = None) -> str:
    """What he is after by now, and what it was at first.

    The debt collector's card said 六月三十前收齐四十贯 in the middle of August:
    the writer was given what he wanted now, and whoever planned the chapter,
    worked out the quarrel or judged the page read the card.
    """
    first = _text(character.get("goal"), 140)
    reached = [
        item for item in character.get("goal_history", []) or []
        if isinstance(item, dict) and str(item.get("text", "")).strip()
        and (not chapter_number or _number(item.get("chapter_number")) < chapter_number)
    ]
    if reached:
        now = reached[-1]
        over = outlived(project, chapter_number, str(now["text"]), _number(now.get("chapter_number"))) if project and chapter_number else ""
        return f"当前目标（第{now.get('chapter_number')}章起）：{_text(now['text'], 140)}{over}" + (f"（一开始想要的：{first}）" if first else "")
    if first and chapter_number and chapter_number > GOAL_HOLDS:
        return f"开篇设定的目标（可能已经实现或改变，以当前状态和已发生事件为准）：{first}"
    return f"当前目标：{first}" if first else ""


def brief_card(
    character: dict[str, Any], chapter_number: int = 0, *, secrets: bool = False, project: dict[str, Any] | None = None,
) -> str:
    """Who somebody is, how he speaks and what he is after: the card where there is no room for all of it."""
    held_later = chapter_number and _number(character.get("last_state_chapter_number")) > chapter_number
    rows = (
        ("设定（不可改写）", "description", 160), ("绝不可写偏", "hard_limits", 200), ("性格", "personality", 100),
        ("说话方式", "voice", 140), (OWN_SECRETS, "secrets" if secrets else "", 200), ("现状", "" if held_later else "state", 140),
    )
    written = [f"{label}：{text}" for label, key, limit in rows if key and (text := _clause(character.get(key), limit))]
    unknown = "；".join(not_yet_known(character, chapter_number)) if chapter_number > 1 else ""
    if unknown:
        written.insert(1, f"{NOT_YET_KNOWN}：{_clause(unknown, 160)}")
    for held in ("hard_limits", *(["secrets"] if secrets else [])):
        if project and (told := secrets_by_now(project, chapter_number, character.get(held) or "")):
            written.append(told)
    wants = "" if held_later else goal_line(character, chapter_number, project)
    return "\n".join([f"【{_text(character.get('name'), 24)}】{_clause(character.get('role'), 80)}", *written, *([wants] if wants else [])])


def character_line(character: dict[str, Any]) -> str:
    return f"- {_text(character.get('name'), 24)}：{_clause(character.get('role'), 60)}。{_clause(character.get('description'), 80)}"


def render_people(
    project: dict[str, Any], scene_text: str, chapter_number: int, limit: int, *, secrets: bool = False
) -> str:
    """People of the chapter in full, the rest of the cast in one line each.

    Where they do not all fit, those the chapter names least are shortened.  A card
    that did not fit used to be left out, and its owner stood among those the chapter
    does not mention: so the woman a confession was made to had no card in the step
    that worked out how she takes it.
    """
    cast = [
        item for item in project.get("characters", [])
        if isinstance(item, dict) and item.get("active", True) and str(item.get("name", "")).strip()
    ]
    named = people_named(project, scene_text)
    # The lead anchors every chapter; the others by how much of it is theirs.
    present = cast[:1] + sorted(
        (item for item in cast[1:] if str(item.get("name", "")).strip() in named),
        key=lambda item: (-(mentions := _mentions(item, scene_text))[0], mentions[1]),
    )
    absent = [character_line(item) for item in cast if item not in present]
    room = limit - min(sum(len(line) + 1 for line in absent), limit // 8)
    shapes = [
        (
            character_card(
                item, chapter_number, secrets=secrets, scene_text=scene_text,
                claims=claims_of(project.get("memory", {}), item, chapter_number or None, scene_text), project=project,
            ),
            brief_card(item, chapter_number, secrets=secrets, project=project),
            character_line(item),
        )
        for item in present
    ]
    chosen = [0] * len(present)

    def size() -> int:
        return sum(len(shape[choice]) + 2 for shape, choice in zip(shapes, chosen, strict=True))

    for choice in (1, 2):
        for place in reversed(range(len(present))):
            if size() <= room:
                break
            if len(shapes[place][choice]) < len(shapes[place][chosen[place]]):
                chosen[place] = choice
    text = "\n\n".join(shape[choice] for shape, choice in zip(shapes, chosen, strict=True) if choice < 2)
    short = [shape[2] for shape, choice in zip(shapes, chosen, strict=True) if choice == 2]
    if short:
        text += f"\n\n{SHORT_OF_ROOM}：\n" + "\n".join(short)
    others = ""
    for line in absent:
        if len(text) + len(others) + len(line) + 20 > limit:
            break
        others += line + "\n"
    # Those without a card, as far as the scene names them.
    minor = render_minor_people(project, chapter_number - 1, scene_text, named_only=True) if chapter_number else ""
    if minor and len(text) + len(others) + len(minor) + 40 <= limit:
        text += f"\n\n没有卡片的配角（身份照旧）：\n{minor}"
    return (text + (f"\n\n{NOT_NAMED}：\n{others}" if others else "")).strip()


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
    notes = [
        text for item in project.get("memory", {}).get("continuity_notes", [])
        if isinstance(item, dict) and not item.get("resolved", False)
        and (text := _text(item.get("text") or item.get("message") or item.get("note") or item.get("description"), 160))
    ]
    near = nearness(scene_text, notes)
    return "\n".join(f"- {notes[order]}" for order in sorted(range(len(notes)), key=lambda order: (near[order], order), reverse=True)[:limit])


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


def render_events(project: dict[str, Any], scene_text: str, index: int, limit: int) -> str:
    """What has happened, by story time: all of the last chapters, older events when related."""
    recent, older = [], []
    for order, item in enumerate(project.get("memory", {}).get("timeline", [])):
        if not isinstance(item, dict) or not _text(item.get("event"), 200):
            continue
        number = _number(item.get("chapter_number"))
        effects = _text(item.get("effects"), 100)
        line = f"- 第{number}章｜{_text(item.get('time'), 30)}：{_text(item.get('event'), 200)}" + (
            f"（结果：{effects}）" if effects else ""
        )
        if number > index - RECENT_EVENT_CHAPTERS:
            recent.append((number, order, line))
        else:
            older.append((number, order, line))
    near = nearness(scene_text, [line for _number_, _order, line in older])
    picked = [row for score, row in sorted(zip(near, older, strict=True), reverse=True)[:OLDER_EVENTS] if score > 0]
    # The newest events survive a limit, but they are read in story order.
    kept = _fit([line for _number_, _order, line in sorted(recent + picked, reverse=True)], limit).splitlines()
    return "\n".join(reversed(kept))


def render_facts(project: dict[str, Any], scene_text: str, limit: int) -> str:
    """The settled facts this text is about, the closest first; one of the last chapters a little before one as close from long ago."""
    facts = [
        (_number(item.get("valid_from_chapter") or item.get("chapter_number")), text)
        for item in project.get("memory", {}).get("facts", [])
        if isinstance(item, dict) and item.get("active", True) is not False and (text := _text(item.get("text"), 120))
    ]
    last = max((number for number, _text_ in facts), default=0)
    near = nearness(scene_text, [text for _number_, text in facts])
    rows = sorted((
        (score * (1 + FRESH / (1 + (last - number) / 3)), number, order, f"- 第{number}章：{text}")
        for order, (score, (number, text)) in enumerate(zip(near, facts, strict=True))
    ), reverse=True)
    return _fit([row[3] for row in rows[:SETTLED_FACTS]], limit)


def render_injuries(project: dict[str, Any], index: int) -> str:
    states = injury_states(project.get("memory", {}), index + 1).values()
    return "\n".join(
        f"- {item.get('character')}的{item.get('injury')}："
        f"{INJURY_STATE_LABELS.get(str(item.get('state')), item.get('state'))}（第{item.get('first_chapter')}章受伤）"
        for item in states if item.get("state") != "healed"
    )


def render_settled(project: dict[str, Any], scene_text: str, index: int) -> str:
    """Everything already decided that a chapter plan could contradict, one fact per line."""
    scale = 1.0 if is_roomy(project.get("settings", {})) else LOCAL_SCALE

    def size(value: int) -> int:
        return int(value * scale)

    previous = project.get("chapters", [])[index - 1] if index else {}
    plan = previous.get("plan") if isinstance(previous.get("plan"), dict) else {}
    settlement = previous.get("settlement") if isinstance(previous.get("settlement"), dict) else {}
    before = "\n".join(part for part in (
        f"上一章的时间地点：{plan['time_location']}" if plan.get("time_location") else "",
        f"上一章结束时：{settlement['closing_state']}" if settlement.get("closing_state") else "",
        str(previous.get("content", "")).strip()[-600:],
    ) if part)
    blocks = (
        ("人物（设定不可改写）", render_people(project, scene_text, index + 1, size(6000), secrets=True)),
        ("东西现在在哪", render_items(project, index, scene_text)),
        ("没好的伤", render_injuries(project, index)),
        ("设定", render_lore(project, scene_text, index, size(2400))),
        ("日子、期限和没办完的事（天数由程序按日期算好）", render_reckoning(project, index, scene_text)),
        ("已经发生的事", render_events(project, scene_text, index, size(3600))),
        ("已经确定的事实", render_facts(project, scene_text, size(2000))),
        ("上一章", before),
    )
    return "\n".join(f"【{title}】\n{text}" for title, text in blocks if text)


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
