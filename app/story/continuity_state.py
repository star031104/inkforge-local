"""Item and injury state machines (pure, no I/O).

Long-form drift most often shows up as small physical contradictions: a sword
that was lost two chapters ago is drawn again, or a deep wound is forgotten by
the next scene.  ConStory-Bench calls these "fact detail" and "character
ability" errors; SCORE tracks key items as active / lost / destroyed.

State is stored as an append-only, chapter-stamped event log in
``memory.item_events`` and ``memory.injury_events``.  The current state as of
any chapter is a fold over events from earlier chapters, so chapter-relative
views (``temporal_context.chapter_context``) stay correct without extra code:
events from the current or later chapters are filtered out like other
derived memory.
"""
from __future__ import annotations

import re
import uuid
from collections import Counter
from collections.abc import Callable
from typing import Any

from app.story.cast import names_of
from app.story.memory import relevance
from app.story.since_then import GONE, another_in, another_since, handled_by, written_since

ITEM_STATES = ("active", "lost", "destroyed", "transferred")
INJURY_STATES = ("fresh", "healing", "healed")

ITEM_STATE_LABELS = {
    "active": "在手可用",
    "lost": "已遗失",
    "destroyed": "已毁坏",
    "transferred": "已转交",
}
INJURY_STATE_LABELS = {"fresh": "新伤", "healing": "恢复中", "healed": "已痊愈"}

# Chapters a fresh injury normally needs before "healed" is plausible.
INJURY_MIN_HEAL_CHAPTERS = {"light": 1, "medium": 2, "severe": 4}
# A light wound that no chapter has mentioned for longer has healed; a fresh one of the same name so many chapters on is another.
LIGHT_HEALS = 5
ANOTHER_WOUND = 3

ITEM_STATE_ALIASES = {
    "持有": "active", "在手": "active", "获得": "active", "取回": "active", "找回": "active",
    "丢失": "lost", "遗失": "lost", "失去": "lost", "被夺": "lost", "被抢": "lost",
    "损毁": "destroyed", "毁坏": "destroyed", "折断": "destroyed", "烧毁": "destroyed", "碎裂": "destroyed",
    "转交": "transferred", "交出": "transferred", "赠与": "transferred", "上交": "transferred",
}
INJURY_STATE_ALIASES = {
    "受伤": "fresh", "新伤": "fresh", "重伤": "fresh", "负伤": "fresh",
    "包扎": "healing", "好转": "healing", "恢复": "healing", "结痂": "healing",
    "痊愈": "healed", "愈合": "healed", "康复": "healed",
}

USE_VERBS = (
    "握着", "握住", "攥着", "拿着", "拿起", "举起", "取出", "掏出", "拔出", "抽出",
    "递给", "递出", "佩着", "戴着", "挥动", "挥起", "亮出", "摸出", "按在", "握紧",
)
RECOVERY_WORDS = (
    "找回", "寻回", "夺回", "拾回", "捡回", "失而复得", "重铸", "修好", "修复",
    "赎回", "送还", "归还", "物归原主", "重新得到",
)
HEALED_WORDS = (
    "痊愈", "完全愈合", "伤口愈合", "已无大碍", "伤势全消", "毫发无损", "毫无伤痕",
    "伤好了", "不再疼", "没有一丝伤", "行动如常",
)
WINDOW = 14
STATE_LINES = 30
# More tracked things than this and readers stop following who holds what.
CROWDED_ITEMS = 8
# So many of a kind are listed one by one: the clerk's eleven fair pages are two pages and a line.
OF_A_KIND = 2
# So much of its name is enough to say that a text is about a thing.
NAMED = 0.6
# Somebody a text names so often is there and not only spoken of; what the lead carries counts for so much of it.
THERE, LEAD_SHARE = 4, 0.7
# After so many chapters a thing nobody touched counts for half.
LATELY = 4
_DETAIL = re.compile(r"[（(]")
# Characters around an item mention searched for a recovery/repair word.
RECOVERY_WINDOW = 30
NEGATIONS = (
    "无法", "没能", "未能", "不能", "难以", "无力", "并未", "没有", "未曾", "不曾", "从未",
    "未", "没", "不", "无",
)
# "找不回 / 修不好" never contain a recovery word (找回/修好), so only prefixes matter.


def _negated(text: str, position: int) -> bool:
    prefix = text[max(0, position - 4):position]
    return any(prefix.endswith(word) for word in NEGATIONS)


def _affirmed_recovery(text: str) -> bool:
    """A recovery/repair word in ``text`` that is not negated (无法找回、未能修复…)."""
    for word in RECOVERY_WORDS:
        start = text.find(word)
        while start >= 0:
            if not _negated(text, start):
                return True
            start = text.find(word, start + 1)
    return False


def _normalize_state(value: Any, allowed: tuple[str, ...], aliases: dict[str, str]) -> str:
    text = str(value or "").strip().lower()
    if text in allowed:
        return text
    # Earliest non-negated alias wins ("未丢失，仍在手中" is not "lost").
    best: tuple[int, str] | None = None
    for key, mapped in aliases.items():
        start = text.find(key)
        while start >= 0:
            if not _negated(text, start):
                if best is None or start < best[0]:
                    best = (start, mapped)
                break
            start = text.find(key, start + 1)
    return best[1] if best else ""


def recovered_near(text: str, name: str, window: int = RECOVERY_WINDOW) -> bool:
    """A recovery/repair word close to a mention of ``name`` in ``text``."""
    text = str(text or "")
    if not name:
        return False
    start = text.find(name)
    while start >= 0:
        around = text[max(0, start - window): start + len(name) + window]
        if _affirmed_recovery(around):
            return True
        start = text.find(name, start + 1)
    return False


def _severity(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in INJURY_MIN_HEAL_CHAPTERS:
        return text
    if any(word in text for word in ("重", "深", "骨折", "贯穿", "severe")):
        return "severe"
    if any(word in text for word in ("轻", "擦", "皮外", "light")):
        return "light"
    return "medium"


def apply_continuity_updates(
    memory: dict[str, Any],
    chapter: dict[str, Any],
    number: int,
    result: dict[str, Any],
    verify: Callable[[Any], tuple[str, bool]],
    prose: str | None = None,
) -> list[str]:
    """Append evidence-backed item/injury events for one accepted chapter.

    ``verify(evidence)`` returns ``(matched_text, verified)`` against the
    accepted prose.  Re-settling the same chapter replaces its events.
    """
    warnings: list[str] = []
    chapter_id = str(chapter.get("id", ""))
    for key in ("item_events", "injury_events"):
        memory[key] = [
            item for item in memory.get(key, [])
            if isinstance(item, dict) and str(item.get("source_chapter_id", "")) != chapter_id
        ]
    current = {name: str(event.get("state", "")) for name, event in item_states(memory, number).items()}
    prose = str(prose if prose is not None else chapter.get("content", "") or "")
    for raw in result.get("item_updates", []) or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("item", raw.get("name", ""))).strip()[:60]
        state = _normalize_state(raw.get("state"), ITEM_STATES, ITEM_STATE_ALIASES)
        if not name or not state:
            continue
        quote, verified = verify(raw.get("evidence"))
        if not verified:
            warnings.append(f"道具“{name}”的状态变化缺少可核验正文证据，未写入")
            continue
        previous_state = current.get(name, "")
        if (
            state == "active"
            and previous_state in {"lost", "destroyed"}
            and not recovered_near(str(quote or ""), name)
            and not recovered_near(prose, name)
        ):
            # A destroyed/lost item may only come back through an explicit
            # recovery or repair; otherwise the contradiction would become canon.
            warnings.append(
                f"道具“{name}”此前{ITEM_STATE_LABELS[previous_state]}，本章正文未交代找回或修复，"
                "未将其恢复为可用；请作者确认"
            )
            continue
        current[name] = state
        memory["item_events"].append({
            "id": str(uuid.uuid4()),
            "item": name,
            "state": state,
            "holder": str(raw.get("holder", "")).strip()[:40],
            "place": str(raw.get("place", "")).strip()[:60],
            "access": str(raw.get("access", "")).strip()[:60],
            "note": str(raw.get("note", "")).strip()[:120],
            "chapter_number": number,
            "source_chapter_id": chapter_id,
            "evidence": quote,
        })
    for raw in result.get("injury_updates", []) or []:
        if not isinstance(raw, dict):
            continue
        character = str(raw.get("character", "")).strip()[:40]
        injury = str(raw.get("injury", "")).strip()[:60]
        state = _normalize_state(raw.get("state"), INJURY_STATES, INJURY_STATE_ALIASES)
        if not character or not injury or not state:
            continue
        quote, verified = verify(raw.get("evidence"))
        if not verified:
            warnings.append(f"“{character}”的伤势变化缺少可核验正文证据，未写入")
            continue
        memory["injury_events"].append({
            "id": str(uuid.uuid4()),
            "character": character,
            "injury": injury,
            "state": state,
            "severity": _severity(raw.get("severity")),
            "chapter_number": number,
            "source_chapter_id": chapter_id,
            "evidence": quote,
        })
    memory["item_events"] = memory["item_events"][-400:]
    memory["injury_events"] = memory["injury_events"][-400:]
    return warnings


def item_states(memory: dict[str, Any], before_number: int) -> dict[str, dict[str, Any]]:
    """Fold item events from chapters strictly before ``before_number``."""
    states: dict[str, dict[str, Any]] = {}
    events = sorted(
        (item for item in memory.get("item_events", []) if isinstance(item, dict)),
        key=lambda item: int(item.get("chapter_number", 0) or 0),
    )
    for event in events:
        number = int(event.get("chapter_number", 0) or 0)
        if before_number and number >= before_number:
            continue
        states[str(event.get("item", ""))] = dict(event)
    return states


def injury_states(memory: dict[str, Any], before_number: int) -> dict[str, dict[str, Any]]:
    """Key ``character|injury`` → latest event plus the chapter the wound is from.

    One hand stood in the list twice, once with （裹布） behind its name.  A knee
    skinned in the third chapter went on healing for eighteen more, and when it
    was skinned again it was 新伤, from the third chapter.
    """
    states: dict[str, dict[str, Any]] = {}
    events = sorted(
        (item for item in memory.get("injury_events", []) if isinstance(item, dict)),
        key=lambda item: int(item.get("chapter_number", 0) or 0),
    )
    for event in events:
        number = int(event.get("chapter_number", 0) or 0)
        if before_number and number >= before_number:
            continue
        key = f"{event.get('character', '')}|{_head(str(event.get('injury', '') or ''))}"
        previous = states.get(key)
        if previous and (
            previous.get("state") == "healed"
            or event.get("state") == "fresh" and number - int(previous.get("chapter_number", 0) or 0) >= ANOTHER_WOUND
        ):
            previous = None
        merged = dict(event)
        merged["first_chapter"] = previous.get("first_chapter", number) if previous else number
        if previous and event.get("state") != "fresh":
            merged["severity"] = previous.get("severity", merged.get("severity", "medium"))
        states[key] = merged
    return {
        key: state for key, state in states.items()
        if not (before_number and state.get("severity") == "light" and before_number - int(state.get("chapter_number", 0) or 0) > LIGHT_HEALS)
    }


def _item_line(name: str, state: dict[str, Any], since: str = "") -> str:
    parts = [ITEM_STATE_LABELS.get(str(state.get("state")), str(state.get("state")))]
    if state.get("state") in GONE and (how := str(state.get("note", "") or "").strip()):
        parts[0] += f"（{how}）"
    for key, label in (("holder", "在谁手里"), ("place", "放在"), ("access", "再拿到它要先")):
        value = str(state.get(key, "") or "").strip()
        if value and value not in {"无", "没有", "不需要"}:
            parts.append(f"{label}：{value}")
    return f"- 【{name}】{'；'.join(parts)}（第{state.get('chapter_number')}章）{since}"


def item_line(project: dict[str, Any], current_index: int, name: str, state: dict[str, Any], one_of_many: bool = False) -> str:
    """What is on record about a thing, and what the chapters after that have written of it.

    A lamp of the tower fell down the steps, and the same evening another one was lit and hung up.  Eight chapters on the record
    still said of the lamp that it was broken, and the last chapter was made to close on an empty hook.
    """
    if state.get("state") in GONE and (found := another_since(project, state, current_index, _head(name))):
        return _item_line(name, state, f"；没了的只是这一件，第{found[0]}章又有另一件在用：“{found[1]}”")
    if not one_of_many and (found := written_since(project, state, current_index, _head(name))):
        return _item_line(name, state, f"；最近一次写到是第{found[0]}章：“{found[1]}”")
    return _item_line(name, state)


def out_of_date(project: dict[str, Any], current_index: int) -> list[str]:
    """The records that hold no longer: of what is gone another one has been in use since, or somebody else has had the thing."""
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    states = item_states(memory, current_index + 1)
    kinds = Counter(map(_head, states))
    people = [name for card in project.get("characters") or [] if isinstance(card, dict) for name in names_of(card)]

    def moved(name: str, state: dict[str, Any]) -> bool:
        head = _head(name)
        if state.get("state") in GONE or kinds[head] > 1 or not (found := written_since(project, state, current_index, head)):
            return bool(state.get("state") in GONE and another_since(project, state, current_index, head))
        holder = _holder(state)
        return not (holder and holder in found[1]) and bool(handled_by(found[1], head, people))

    return [_item_line(name, state) for name, state in states.items() if moved(name, state)]


def _head(name: str) -> str:
    """The thing itself, without what tells it from others like it: 清页 of 清页（八月初三，一张）."""
    return _DETAIL.split(name, maxsplit=1)[0].strip() or name


def _said_of(name: str, focus: str) -> float:
    """How much of what a thing is called ``focus`` says in one piece, and nothing when it is less than most of it.

    All of 铜漏, two characters of three of 新欠据; the 官历 in 半册官历 is a word of the whole book.
    """
    head = _head(name)
    size = next((size for size in range(len(head), 1, -1) if any(head[at:at + size] in focus for at in range(len(head) - size + 1))), 0)
    return size / len(head) if size >= NAMED * len(head) else 0.0


def _holder(state: dict[str, Any]) -> str:
    holder = str(state.get("holder", "") or "").strip()
    return "" if holder in {"无", "没有"} else holder


def _in_play(project: dict[str, Any], current_index: int, focus: str) -> list[tuple[str, dict[str, Any]]]:
    """Every tracked thing, the likeliest to be wanted first.

    Counting the words a name shares with a plan put eleven pages with dates in
    their names in front, and left out the five books the chapter was about,
    which a visitor held, and the one its lead was writing: the writer made one
    book of the two.  So a thing counts for being named, for being in the hands
    of somebody who is there, a visitor's before those the lead always carries,
    and for having been touched lately.
    """
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    states = item_states(memory, current_index + 1)
    present = Counter({holder: focus.count(holder) for holder in map(_holder, states.values()) if len(holder) > 1})
    lead = max(present, key=present.__getitem__, default="")

    def rank(row: tuple[str, dict[str, Any]]) -> tuple[float, int]:
        name, state = row
        last, holder = int(state.get("chapter_number", 0) or 0), _holder(state)
        there = min(present[holder], THERE) / THERE * (LEAD_SHARE if holder == lead else 1)
        return (2 * _said_of(name, focus) + there if focus else 0) + 1 / (1 + max(0, current_index - last) / LATELY), last

    return sorted(states.items(), key=rank, reverse=True)


def _others_line(head: str, states: list[dict[str, Any]]) -> str:
    """The older ones of a kind in one line."""
    holders = list(dict.fromkeys(holder for state in states if (holder := _holder(state))))
    last = max(int(state.get("chapter_number", 0) or 0) for state in states)
    return f"- 【{head}】第{last}章为止另有 {len(states)} 件" + (f"，在{'、'.join(holders[:3])}手里" if holders else "")


def render_items(project: dict[str, Any], current_index: int, focus: str = "", limit: int = STATE_LINES) -> str:
    """Where every tracked thing is now, what ``focus`` is about first; of a kind the latest few, the rest in a line."""
    shown: list[tuple[str, dict[str, Any]]] = []
    others: dict[str, list[dict[str, Any]]] = {}
    met: Counter[str] = Counter()
    for name, state in _in_play(project, current_index, focus):
        head = _head(name)
        met[head] += 1
        if met[head] <= OF_A_KIND:
            shown.append((name, state))
        else:
            others.setdefault(head, []).append(state)
    rest = [_others_line(head, states) for head, states in others.items()]
    lines = [item_line(project, current_index, name, state, met[_head(name)] > 1) for name, state in shown[:max(1, limit - len(rest))]]
    return "\n".join([*lines, *rest][:limit])


def crowded_items_note(project: dict[str, Any], current_index: int) -> str:
    """Advice for the planner once too many things are being carried around."""
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    live = [name for name, state in item_states(memory, current_index + 1).items() if state.get("state") != "destroyed"]
    if len(live) < CROWDED_ITEMS:
        return ""
    return (
        f"书里已经有 {len(live)} 件东西要读者记住，本章不要再添新的信物、文书或证物；"
        "需要凭据时用已有的，并让其中一件派上最后的用场。"
    )


def render_continuity_state(project: dict[str, Any], current_index: int, focus: str = "") -> str:
    """The wounds that have not healed and where the things are; in a long book the things never push out the wounds."""
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    wounds = [
        f"- {state.get('character')}的{state.get('injury')}："
        f"{INJURY_STATE_LABELS.get(str(state.get('state')), str(state.get('state')))}（第{state.get('first_chapter')}章受伤）"
        for _key, state in sorted(injury_states(memory, current_index + 1).items()) if state.get("state") != "healed"
    ]
    lines = [*wounds, *(line for line in render_items(project, current_index, focus).splitlines() if line)]
    if not lines:
        return ""
    return (
        "以下为截至本章开始时有证据的物品与伤势状态。已经交出、封存或藏起来的东西不会自己回到谁手里："
        "再用到时，要写出它从哪里、经谁的手、怎样拿到；已遗失/已毁坏的道具不得无交代地再次使用（说的是没了的那一件，同一类的另一件照用），"
        "新伤不得无故消失。带着“最近一次写到”的，它在哪里、在谁手里以那一次为准。\n" + "\n".join(lines)
    )


def _sentences(text: str) -> list[str]:
    return [item for item in re.split(r"(?<=[。！？!?])|\n+", str(text or "")) if item.strip()]


def check_continuity_draft(
    project: dict[str, Any], current_index: int, draft: str
) -> list[dict[str, Any]]:
    """Deterministic contradictions between a draft and item/injury state."""
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    number = current_index + 1
    issues: list[dict[str, Any]] = []
    text = str(draft or "")
    for name, state in item_states(memory, number).items():
        if state.get("state") not in {"lost", "destroyed"} or not name:
            continue
        if another_since(project, state, current_index, _head(name)) or another_in(text, _head(name)):
            continue  # what is in use is the other one
        recovered = recovered_near(text, name)
        for sentence in _sentences(text):
            position = sentence.find(name)
            if position < 0:
                continue
            window = sentence[max(0, position - WINDOW): position + len(name) + WINDOW]
            if any(verb in window for verb in USE_VERBS) and not recovered:
                label = ITEM_STATE_LABELS[str(state["state"])]
                issues.append({
                    "severity": "high" if state["state"] == "destroyed" else "medium",
                    "category": "道具连续性",
                    "message": f"“{name}”在第{state.get('chapter_number')}章{label}，本稿却在未交代找回/修复的情况下使用。",
                    "suggestion": "补写找回或修复的过程，或改用其他道具。",
                    "evidence": [{"quote": sentence.strip()[:240], "verified": True, "start": text.find(sentence)}],
                    "evidence_verified": True,
                    "source": "本地",
                })
                break
    for state in injury_states(memory, number).values():
        if state.get("state") not in {"fresh", "healing"}:
            continue
        elapsed = number - int(state.get("first_chapter", number) or number)
        needed = INJURY_MIN_HEAL_CHAPTERS.get(str(state.get("severity", "medium")), 2)
        if elapsed >= needed:
            continue
        character = str(state.get("character", ""))
        injury = str(state.get("injury", ""))
        sentences = _sentences(text)
        for position, sentence in enumerate(sentences):
            previous = sentences[position - 1] if position else ""
            about_character = (
                character in sentence
                or (injury and injury in sentence)
                # "他的伤口……" right after a sentence naming the character
                or ("伤" in sentence and character in previous)
            )
            if not about_character:
                continue
            if any(word in sentence for word in HEALED_WORDS):
                issues.append({
                    "severity": "medium",
                    "category": "伤势连续性",
                    "message": (
                        f"{character}的{state.get('injury')}在第{state.get('first_chapter')}章才受伤，"
                        f"本稿已写成痊愈，恢复过快。"
                    ),
                    "suggestion": "保留伤势带来的行动限制或疼痛，或补写合理的治疗与时间流逝。",
                    "evidence": [{"quote": sentence.strip()[:240], "verified": True, "start": text.find(sentence)}],
                    "evidence_verified": True,
                    "source": "本地",
                })
                break
    return issues
