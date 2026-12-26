"""Bring the cards in line with the answers, once somebody has decided who did it.

Cards come first and answers later.  So a card says the missing pages lie in
the desk of a man who, by the answer, never had them; the one who asked the
victim up the tower "does not know" of any meeting; nobody wonders why the
envoy has come but the envoy himself, who is not told either; and the culprit
has no card at all until he has walked through three chapters without a face.
One call reads the cards next to the answers.  A line is rewritten only with
proof, everybody gets to know what he did, saw or holds himself, and whoever
the answers brought into the book gets a card before he is first met.
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.comparisons import SENTENCES
from app.planning.conflicts import CONFLICT_SCHEMA, accepted_conflicts
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_CARD_ANSWERS_PROMPT
from app.planning.validation import _chinese_bigrams
from app.story.cast import names_of

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

FIELDS = {
    "description": "来历", "relationships": "和别人", "goal": "想要", "state": "现状", "knowledge": "开篇所知", "secrets": "瞒着",
    "contradictions": "矛盾", "arc": "人物弧", "hard_limits": "底线",
}
CARD_FIELDS = ("role", "description", "appearance", "personality", "voice", "goal", "hard_limits", "relationships", "secrets")
NEEDED = ("role", "appearance", "voice", "secrets")
KNOWS_LENGTH = (6, 60)
# A line about the same thing shares this much of its shorter side.
SAME = 0.6
_TEXT = {"type": "string"}
CARD_ANSWERS_SCHEMA = object_schema({
    "conflicts": CONFLICT_SCHEMA["properties"]["conflicts"],
    "own": {"type": "array", "items": object_schema({"name": _TEXT, "number": {"type": "integer"}, "knows": _TEXT})},
    "newcomers": {"type": "array", "items": object_schema({"name": _TEXT, **dict.fromkeys(CARD_FIELDS, _TEXT)}, ["name", *NEEDED])},
})


def _cards(project: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in project.get("characters", []) or [] if isinstance(item, dict) and names_of(item)]


def card_rows(cards: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """The cards sentence by sentence as ``(code, label, text)``."""
    return [
        (f"{number}.{key}.{place}", f"{card['name']} {label}", part.strip())
        for number, card in enumerate(cards, start=1) for key, label in FIELDS.items()
        for place, part in enumerate(SENTENCES.findall(str(card.get(key, "") or "")), start=1)
    ]


def _with_changes(cards: list[dict[str, Any]], changes: list[dict[str, str]]) -> list[dict[str, Any]]:
    fixed = [{**card} for card in cards]
    for change in changes:
        number, key, place = change["code"].split(".")
        card = fixed[int(number) - 1]
        pieces = SENTENCES.findall(str(card.get(key, "") or ""))
        end = pieces[int(place) - 1].strip()[-1:]
        after = change["after"].rstrip("。；")
        pieces[int(place) - 1] = after + (end if end in "。；！？" else "")
        card[key] = "".join(pieces)
    return fixed


def _same(left: str, right: str) -> bool:
    first, second = _chinese_bigrams(left), _chinese_bigrams(right)
    return bool(first and second) and len(first & second) >= SAME * min(len(first), len(second))


def _with_own(cards: list[dict[str, Any]], own: Any, lead: str) -> tuple[list[dict[str, Any]], list[str]]:
    """What everybody but the lead has done, seen or holds himself stands among his secrets, not among what he learns."""
    fixed, told = [{**card} for card in cards], []
    for item in own if isinstance(own, list) else []:
        name, knows = (str(item.get(key, "") or "").strip(" 。；") for key in ("name", "knows")) if isinstance(item, dict) else ("", "")
        card = next((row for row in fixed if name in names_of(row)), None)
        if card is None or card["name"] == lead or not KNOWS_LENGTH[0] <= len(knows) <= KNOWS_LENGTH[1]:
            continue
        # 是谁推的：后来守台人说 goes only when that is just what he knows.
        later = [text for text in card.get("learns_later") or [] if not _same(str(text).split("：")[0], knows)]
        held = [part.strip(" 。；") for key in ("secrets", "knowledge") for part in SENTENCES.findall(str(card.get(key, "") or ""))]
        if later == (card.get("learns_later") or []) and any(_same(part, knows) for part in held):
            continue
        card["learns_later"] = later
        if not any(_same(part, knows) for part in held):
            card["secrets"] = "；".join(part for part in (str(card.get("secrets", "") or "").rstrip("。；"), knows) if part)
        told.append(f"{card['name']}自己知道：{knows}")
    return fixed, told


def _newcomers(answers: list[dict[str, Any]]) -> dict[str, str]:
    return {
        str(item["name"]): str(item.get("identity", "") or "")
        for answer in answers for item in answer.get("newcomers") or [] if isinstance(item, dict) and item.get("name")
    }


def _new_cards(raw: Any, wanted: dict[str, str]) -> list[dict[str, Any]]:
    cards = []
    for item in raw if isinstance(raw, list) else []:
        name = str(item.get("name", "") or "").strip() if isinstance(item, dict) else ""
        if name not in wanted or any(name == card["name"] for card in cards) or any(not str(item.get(key, "") or "").strip() for key in NEEDED):
            continue
        cards.append({
            "id": str(uuid.uuid4()), "name": name, "aliases": [], "importance": "supporting", "active": True,
            **{key: str(item.get(key, "") or "").strip() for key in CARD_FIELDS},
            "values": "", "fears": "", "contradictions": "", "mannerisms": "", "arc": "", "state": "", "knowledge": "",
            "learns_later": [], "dialogue_examples": [], "location": "", "items": "", "emotion": "",
        })
    return cards


async def settle_card_answers(
    project: dict[str, Any], bible: dict[str, Any], completion: Completion
) -> tuple[list[dict[str, Any]], list[str]]:
    """``(characters, notes)``; an empty list when nothing is to be changed.  Never stops planning."""
    cards = _cards(project)
    answers = [item for item in bible.get("mystery_answers") or [] if isinstance(item, dict) and item.get("question") and item.get("truth")]
    if not cards or not answers:
        return [], []
    wanted = {name: identity for name, identity in _newcomers(answers).items() if not any(name in names_of(card) for card in cards)}
    listed = "\n".join(f"{number}. {item['question']}{item['truth']}" for number, item in enumerate(answers, start=1))
    settled = "\n\n".join((
        author_block(project, project.get("production_spec", "") or project.get("premise", ""), 9000, 2600), f"【已经定下的谜底】\n{listed}",
    ))
    rows, tries = card_rows(cards), 0

    def validate(result: dict[str, Any]) -> None:
        nonlocal tries
        tries += 1
        if missing := [name for name in wanted if not any(card["name"] == name for card in _new_cards(result.get("newcomers"), wanted))]:
            if tries == 1:
                raise ValueError(f"newcomers 里还缺 {'、'.join(missing)}，或者 role、appearance、voice、secrets 空着")

    try:
        result, _warnings = await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIRECTOR_CARD_ANSWERS_PROMPT},
                {"role": "user", "content": "\n\n".join(part for part in (
                    settled, "【人物卡】\n" + "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows),
                    "【还没有人物卡的人】\n" + "\n".join(f"- {name}：{identity}" for name, identity in wanted.items()) if wanted else "",
                ) if part)},
            ],
            temperature=0.2, max_tokens=2000 + 700 * len(wanted), timeout_seconds=240, workload="planning",
            schema=CARD_ANSWERS_SCHEMA, validate=validate, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - the book can be planned on the first cards
        return [], [f"人物卡没有和谜底核对，照原来的继续：{str(exc)[:120]}"]
    changes = accepted_conflicts(result, rows, settled)
    fixed, told = _with_own(_with_changes(cards, changes), result.get("own"), str(cards[0]["name"]))
    new = _new_cards(result.get("newcomers"), wanted)
    notes = [f"{item['label']}和谜底相反，已改成：{item['after'][:60]}" for item in changes] + told
    notes += [f"谜底带进来的{card['name']}（{card['role'][:20]}）有了人物卡" for card in new]
    return ([*fixed, *new] if notes else []), ([f"人物卡已经和谜底对过：{'；'.join(notes[:6])}"] if notes else [])
