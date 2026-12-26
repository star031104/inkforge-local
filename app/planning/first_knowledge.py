"""What everybody knows when the first scene opens.

A card is written by a model that has just read the author's whole text.  So
the man who wakes up as a stranger already "knows" that pages are missing,
how many died and that somebody was pushed, which is all he is to find out in
the book.  Every later step takes that line for granted: the plan lets him use
it, the critics let it pass, and the reader sees a man who is sure of things
nobody told him.  One call reads the cards next to the author's text and
leaves what a person can know at that moment; what it takes out is kept with
the way he learns it.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.author_facts import drop_conflicts, person_for, person_lines
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_FIRST_KNOWLEDGE_PROMPT

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

SHORTEST, LONGEST = 4, 140
MAX_LATER, LATER_LENGTH = 6, 60
_TEXT = {"type": "string"}
FIRST_KNOWLEDGE_SCHEMA = object_schema({
    "people": {"type": "array", "items": object_schema(
        {"name": _TEXT, "knows": _TEXT, "later": {"type": "array", "items": _TEXT}}, ["name", "knows", "later"],
    )},
})


def _listed(cards: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"- {item['name']}（{str(item.get('role', ''))[:40]}）｜开篇所知：{item.get('knowledge') or '没写'}｜现状：{str(item.get('state', ''))[:80]}"
        for item in cards
    )


def _rows(result: dict[str, Any], names: list[str]) -> dict[str, tuple[str, list[str]]]:
    rows: dict[str, tuple[str, list[str]]] = {}
    for item in result.get("people") or []:
        name, knows = str(item.get("name", "")).strip(), str(item.get("knows", "") or "").strip()
        if name in names and SHORTEST <= len(knows) <= LONGEST:
            later = [str(text).strip()[:LATER_LENGTH] for text in item.get("later") or [] if str(text).strip()]
            rows[name] = (knows, later[:MAX_LATER])
    return rows


async def settle_first_knowledge(
    project: dict[str, Any], config: dict[str, Any], cards: list[dict[str, Any]], facts: dict[str, Any], completion: Completion,
) -> tuple[list[dict[str, Any]], list[str]]:
    """``(cards, notes)``.  Never stops the opening: without an answer the cards stay as they are."""
    asked = [item for item in cards if str(item.get("name", "")).strip() and str(item.get("knowledge", "") or "").strip()]
    names = [str(item["name"]) for item in asked]
    if not asked:
        return cards, []
    questions = "\n".join(f"- {item['question']}" for item in facts.get("mysteries", []) if item.get("question"))

    def validate(result: dict[str, Any]) -> None:
        if missing := [name for name in names if name not in _rows(result, names)]:
            raise ValueError(f"people 里还缺 {'、'.join(missing)}，或者 knows 空着、写得太长（{SHORTEST}-{LONGEST} 字）")

    try:
        result, _warnings = await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIRECTOR_FIRST_KNOWLEDGE_PROMPT},
                {"role": "user", "content": "\n\n".join(part for part in (
                    author_block(project, config.get("seed", ""), 9000, 2600),
                    f"【书里要到后面才揭开的问题】\n{questions}" if questions else "",
                    f"【各人的人物卡】\n{_listed(asked)}",
                ) if part)},
            ],
            temperature=0.1, max_tokens=2400, timeout_seconds=180, workload="planning", schema=FIRST_KNOWLEDGE_SCHEMA,
            validate=validate, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - the cards are usable as they are
        return cards, [f"各人开书时知道什么没有核对，照人物卡继续：{str(exc)[:120]}"]
    rows = _rows(result, names)
    settled, taken = [], []
    for card in cards:
        knows, later = rows.get(str(card.get("name", "")), ("", []))
        if knows:
            public, hidden = person_lines(facts, person_for(facts, str(card["name"])))
            knows = drop_conflicts(knows, "".join(public + hidden), str(config.get("seed", ""))) or knows
            card = {**card, "knowledge": knows, "learns_later": later}
            if later:
                taken.append(f"《{card['name']}》还不知道：{'；'.join(later[:3])}")
        settled.append(card)
    return settled, [f"开书时谁知道什么已经核对，后来才会知道的事不再当成已知：{'。'.join(taken[:3])}"] if taken else []
