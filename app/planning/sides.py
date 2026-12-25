"""Whom the author's own text clears, asked before any answer to a mystery is shown.

Asked who pushed the hero, a model fills in the name that stands nearest, and
once a name stands there every later step finds a motive for it: the woman
who was made to sign a false confession tears out the page that would clear
her.  So where each person stands is read from the author's words alone, and
an answer may not turn the hero's friends or the wronged into the guilty.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_SIDES_PROMPT
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

SIDES = ("同伴", "受害", "对手", "不明")
CLEARED = {"同伴": "主角这一边的人", "受害": "被害、被逼的人"}
QUOTE_MATCH = 0.75
MIN_QUOTE = 4

_TEXT = {"type": "string"}
SIDES_SCHEMA = object_schema({
    "people": {
        "type": "array",
        "items": object_schema({"name": _TEXT, "side": {"type": "string", "enum": list(SIDES)}, "quote": _TEXT}),
    },
})


def names_of(item: dict[str, Any]) -> list[str]:
    aliases = item.get("aliases") if isinstance(item.get("aliases"), list) else []
    return [name for name in (str(item.get("name", "")).strip(), *(str(value).strip() for value in aliases)) if name]


def cast(project: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        item for item in project.get("characters", [])[:16]
        if isinstance(item, dict) and item.get("active", True) is not False and names_of(item)
    ]


def _lead(people: list[dict[str, Any]]) -> dict[str, Any]:
    """The card that says 主角, else the first one: the opening puts the lead there."""
    return next((item for item in people if "主角" in str(item.get("role", ""))), people[0])


def cast_lines(project: dict[str, Any]) -> str:
    return "\n".join(
        f"- {'／'.join(names_of(item))}：{str(item.get('role', ''))[:60]}。{str(item.get('description', ''))[:160]}"
        for item in cast(project)
    )


async def cleared_people(project: dict[str, Any], completion: Completion) -> dict[str, dict[str, str]]:
    """``{name: {side, quote}}`` for everyone the author puts beside the hero or among the wronged.

    A side whose quote is not in the author's text does not count.  Raises
    what the model call raises.
    """
    seed = str(project.get("production_spec", "") or project.get("premise", "") or "")
    people = cast(project)
    if not seed.strip() or len(people) < 2:
        return {}
    lead = names_of(_lead(people))[0]
    others = {names_of(item)[0]: names_of(item) for item in people if names_of(item)[0] != lead}

    def person(item: Any) -> str:
        """The first name on the card; an answer may carry the aliases along (钟四娘／四娘)."""
        given = {part.strip() for part in re.split(r"[／/、|]", str(item.get("name", "")))} if isinstance(item, dict) else set()
        return next((name for name, names in others.items() if given & set(names)), "")

    def validate(result: dict[str, Any]) -> None:
        judged = {person(item) for item in result.get("people", []) if person(item) and str(item.get("side", "")).strip() in SIDES}
        if missing := [name for name in others if name not in judged]:
            raise ValueError(f"没有写{'、'.join(missing)}站在哪一边")

    result, _warnings = await completion(
        project.get("settings", {}),
        [
            {"role": "system", "content": DIRECTOR_SIDES_PROMPT},
            {"role": "user", "content": "\n".join(part for part in (
                author_block(project, seed, 12000, 4000),
                f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
                f"【人物表（{lead}是主角，不用判断）】\n{cast_lines(project)}",
            ) if part)},
        ],
        temperature=0.1, max_tokens=300 + 110 * len(others), timeout_seconds=180, workload="planning",
        schema=SIDES_SCHEMA, validate=validate, think=CHECK,
    )
    text = f"{seed}\n{project.get('book_rules', '')}"
    cleared: dict[str, dict[str, str]] = {}
    for item in result["people"]:
        if not (name := person(item)):
            continue
        side, quote = str(item.get("side", "")).strip(), str(item.get("quote", "") or "").strip()
        if side in CLEARED and len(quote) >= MIN_QUOTE:
            found = verify_quote(text, quote, QUOTE_MATCH)
            if found["verified"]:
                cleared[name] = {"side": side, "quote": found["quote"][:80]}
    return cleared


def cleared_lines(cleared: dict[str, dict[str, str]]) -> str:
    return "\n".join(f"- {name}：{CLEARED[item['side']]}。依据：“{item['quote']}”" for name, item in cleared.items())
