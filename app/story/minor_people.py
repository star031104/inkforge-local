"""People without a card: the thin-faced clerk, the foreman, the man in official boots.

The cast has cards, everybody else lived only in the prose of one chapter.
Ten chapters later the name of a salt worker is given to an official's
secretary, or the thin-faced clerk has never heard of the book he asked for.
Each chapter's extraction notes who such a person is and what they did; the
first description stays, and planner, writer and critics read the same lines.

Stored as an append-only, chapter-stamped log in ``memory.minor_people``.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

LINES = 10
ROSTER = 40
KEPT = 600


def _text(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def cast_names(project: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for item in project.get("characters", []):
        if isinstance(item, dict):
            aliases = item.get("aliases") if isinstance(item.get("aliases"), list) else []
            names |= {str(name).strip() for name in (item.get("name", ""), *aliases) if str(name).strip()}
    return names


def minor_states(memory: dict[str, Any], before_number: int = 0) -> dict[str, dict[str, Any]]:
    """Every such person as first described, with what they did last."""
    states: dict[str, dict[str, Any]] = {}
    entries = sorted(
        (item for item in memory.get("minor_people", []) if isinstance(item, dict) and item.get("name")),
        key=lambda item: int(item.get("chapter_number", 0) or 0),
    )
    for item in entries:
        number = int(item.get("chapter_number", 0) or 0)
        if before_number and number >= before_number:
            continue
        known = states.get(item["name"])
        states[item["name"]] = {
            "name": item["name"], "first": known["first"] if known else number, "last": number,
            "who": (known or {}).get("who") or item.get("who", ""), "look": (known or {}).get("look") or item.get("look", ""),
            "did": item.get("did") or (known or {}).get("did", ""),
        }
    return states


def apply_minor_people(
    memory: dict[str, Any],
    chapter: dict[str, Any],
    number: int,
    result: dict[str, Any],
    verify: Callable[[Any], tuple[str, bool]],
    cast: Iterable[str],
) -> list[str]:
    """Append the people of one accepted chapter; settling it again replaces them."""
    chapter_id = str(chapter.get("id", ""))
    memory["minor_people"] = [
        item for item in memory.get("minor_people", [])
        if isinstance(item, dict) and str(item.get("source_chapter_id", "")) != chapter_id
    ]
    taken = set(cast)
    warnings = []
    for raw in result.get("minor_people", []) or []:
        name = _text(raw.get("name"), 12) if isinstance(raw, dict) else ""
        if len(name) < 2 or name in taken:
            continue
        quote, verified = verify(raw.get("evidence"))
        if not verified:
            warnings.append(f"配角“{name}”缺少可核验正文证据，未写入")
            continue
        if clash := _text(raw.get("clash"), 80):
            warnings.append(f"配角“{name}”的身份前后不一：{clash}")
        taken.add(name)
        memory["minor_people"].append({
            "name": name, "who": _text(raw.get("who"), 40), "look": _text(raw.get("look"), 30), "did": _text(raw.get("did"), 50),
            "chapter_number": number, "source_chapter_id": chapter_id, "evidence": quote,
        })
    memory["minor_people"] = memory["minor_people"][-KEPT:]
    return warnings


def _line(item: dict[str, Any]) -> str:
    about = "，".join(part for part in (item["who"], item["look"]) if part) or "身份没有写明"
    last = f"；第{item['last']}章：{item['did']}" if item.get("did") else ""
    return f"- {item['name']}：{about}（第{item['first']}章出场{last}）"


def minor_named(project: dict[str, Any], index: int, text: str) -> list[str]:
    """Names of such people from earlier chapters that ``text`` mentions."""
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    return [name for name in minor_states(memory, index + 1) if name in text]


def render_minor_people(project: dict[str, Any], index: int, text: str = "", limit: int = LINES, *, named_only: bool = False) -> str:
    """Those ``text`` names first, then the ones seen last."""
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    people = sorted(
        minor_states(memory, index + 1).values(), key=lambda item: (item["name"] in text, item["last"]), reverse=True
    )
    return "\n".join(_line(item) for item in people[:limit] if not named_only or item["name"] in text)


def render_roster(project: dict[str, Any], index: int, limit: int = ROSTER) -> str:
    """Every name already given away, so that nobody new is called the same."""
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    people = sorted(minor_states(memory, index + 1).values(), key=lambda item: item["last"], reverse=True)[:limit]
    return "、".join(item["name"] + (f"（{item['who'][:12]}）" if item["who"] else "") for item in people)
