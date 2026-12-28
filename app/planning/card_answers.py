"""Bring the cards in line with the answers, once somebody has decided who did it.

Cards come first and answers later.  So a card says the missing pages lie in
the desk of a man who, by the answer, never had them; the one who asked the
victim up the tower "does not know" of any meeting; nobody wonders why the
envoy has come but the envoy himself, who is not told either; and the culprit
has no card at all until he has walked through three chapters without a face.
The world book was written without the cards as well: there the keeper of the
tower puts every tide on paper, and on his card he never writes one down.
One call reads all of it next to the answers, and once more what it has
changed.  A line is rewritten only with proof, everybody gets to know what he
did, saw or holds himself and is not told it later by somebody else, why he
did it and what it has left on him stand on the card of the one who did it,
and whoever the answers brought into the book gets a card before he is first
met.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK, LONG_READ_TOKENS
from app.planning.answers import telltale_things
from app.planning.comparisons import SENTENCES, with_sentences
from app.planning.conflicts import CONFLICT_SCHEMA, accepted_conflicts
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_CARD_ANSWERS_PROMPT
from app.planning.validation import _chinese_bigrams
from app.story.cast import names_of
from app.story.core_facts import authors_words
from app.story.evidence import verify_quote
from app.story.scales import SOURCE as SCALES

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

FIELDS = {
    "description": "来历", "relationships": "和别人", "goal": "想要", "state": "现状", "knowledge": "开篇所知", "secrets": "瞒着",
    "contradictions": "矛盾", "arc": "人物弧", "hard_limits": "底线",
}
CARD_FIELDS = ("role", "description", "appearance", "personality", "voice", "goal", "knowledge", "hard_limits", "relationships", "secrets")
NEEDED = ("role", "appearance", "voice", "secrets")
KNOWS_LENGTH = SHOWS_LENGTH = (6, 60)
# How a note begins that says the cards were not looked at; it was once told as a success, 已经和谜底对过：人物卡没有和谜底核对.
NOT_CHECKED = "人物卡没有和谜底核对"
ROUNDS = 2
# A line about the same thing shares this much of its shorter side.
SAME = 0.6
# Two lines of what one person hides are one line sooner than that: he knows but one or two things.
SAME_SECRET = 0.5
# With the same figure in it, this much of a line may be spread over all he knows.
MOST_WORDS = 0.45
# 谜底未载其相貌: a card speaks about the man, not about the papers it was made from.
_ABOUT_THE_PAPERS = re.compile(r"谜底|书中|原文|作者|人物[表卡]|输入|[未没]有?(?:载|写|提|说明|交代|详)|不详")
_CLAUSE = re.compile(r"[^，；。！？]+[，；。！？]*")
# 后来应下帮他记时辰: on the first morning nobody hides what he will do in a month.
_LATER_ON = re.compile(r"^\W*(?:后来|日后|往后|将来|此后)")
_FIGURE = re.compile(r"[零〇一二两三四五六七八九十百千万\d]{3,}")
_TEXT = {"type": "string"}
CARD_ANSWERS_SCHEMA = object_schema({
    "conflicts": CONFLICT_SCHEMA["properties"]["conflicts"],
    "own": {"type": "array", "items": object_schema(
        {"name": _TEXT, "number": {"type": "integer"}, "knows": _TEXT, "shows": _TEXT}, ["name", "number", "knows"],
    )},
    "already": {"type": "array", "items": _TEXT},
    "newcomers": {"type": "array", "items": object_schema({"name": _TEXT, **dict.fromkeys(CARD_FIELDS, _TEXT)}, ["name", *NEEDED])},
})


def _cards(project: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in project.get("characters", []) or [] if isinstance(item, dict) and names_of(item)]


def _world(project: dict[str, Any]) -> list[dict[str, Any]]:
    """What a model has put into the world book; the author's own entries and the table stand as they are."""
    return [
        item for item in project.get("world_entries", []) or []
        if isinstance(item, dict) and item.get("content") and item.get("enabled", True) is not False and item.get("source") not in {"author", SCALES}
    ]


def card_rows(cards: list[dict[str, Any]], world: list[dict[str, Any]] | None = None) -> list[tuple[str, str, str]]:
    """The cards, and the world book after them, sentence by sentence as ``(code, label, text)``."""
    entries = [
        (number, key, f"{card['name']} {label}", card.get(key))
        for number, card in enumerate(cards, start=1) for key, label in FIELDS.items()
    ] + [
        (number, "content", f"世界书《{item.get('title', '')}》", item["content"]) for number, item in enumerate(world or [], start=len(cards) + 1)
    ]
    return [
        (f"{number}.{key}.{place}", label, part.strip())
        for number, key, label, text in entries for place, part in enumerate(SENTENCES.findall(str(text or "")), start=1)
    ]


def later_rows(cards: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """What everybody but the lead is still to learn, line by line; he may know it all along."""
    return [
        (f"{number}.later.{place}", f"{card['name']} 后来才知道", str(text).strip())
        for number, card in enumerate(cards, start=1) if number > 1
        for place, text in enumerate(card.get("learns_later") or [], start=1) if str(text).strip()
    ]


def _without_known(cards: list[dict[str, Any]], codes: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Cards without the lines somebody was to learn though he has done, kept or seen it himself.

    He tore the three pages out, and his card had him find in autumn that three pages are missing.
    """
    given = {str(code).strip().strip("[]") for code in codes} if isinstance(codes, list) else set()
    rows = [(code, text) for code, _label, text in later_rows(cards) if code in given]
    fixed = [{**card} for card in cards]
    for code, text in rows:
        card = fixed[int(code.split(".")[0]) - 1]
        card["learns_later"] = [item for item in card["learns_later"] if str(item).strip() != text]
    return fixed, [f"{cards[int(code.split('.')[0]) - 1]['name']}早就知道，不用后来再听说：{text.split('：')[0]}" for code, text in rows]


def _with_reasons(cards: list[dict[str, Any]], reasons: Any, lead: str) -> list[dict[str, Any]]:
    """Why he did it stands first among what he hides: that it might come out is only what he fears since."""
    fixed = []
    for card in cards:
        why = next((
            text for name, _colon, text in (str(line).partition("：") for line in reasons or []) if text and name in names_of(card)
        ), "").strip(" 。；").replace("；", "，")
        if why and card["name"] != lead:
            hidden = str(card.get("secrets", "") or "")
            card = {**card, "secrets": f"他的缘故：{why}" + (f"；{hidden}" if hidden else "")}
        fixed.append(card)
    return fixed


def _with_changes(entries: list[dict[str, Any]], changes: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Cards and world entries, in the order they were numbered, with the rewritten lines."""
    fixed = [{**entry} for entry in entries]
    texts: dict[tuple[int, str], dict[int, str]] = {}
    for change in changes:
        number, key, place = change["code"].split(".")
        texts.setdefault((int(number) - 1, key), {})[int(place)] = change["after"].rstrip("。；")
    for (index, key), sentences in texts.items():
        fixed[index][key] = with_sentences(fixed[index].get(key), sentences)
    return fixed


def _same(left: str, right: str, share: float = SAME) -> bool:
    first, second = _chinese_bigrams(left), _chinese_bigrams(right)
    return bool(first and second) and len(first & second) >= share * min(len(first), len(second))


def _without_echoes(text: Any) -> str:
    """A field in which a rewritten line says what the next one said already, told once, the longer way."""
    kept: list[str] = []
    for part in SENTENCES.findall(str(text or "")):
        twin = next((place for place, other in enumerate(kept) if _same(other, part, SAME_SECRET)), None)
        if twin is None:
            kept.append(part)
        elif len(part) > len(kept[twin]):
            kept[twin] = part
    return "".join(kept)


def _as_he_stands(card: dict[str, Any], lead: str) -> dict[str, Any]:
    """A card as it holds on the first morning: nothing hidden that is still to come, nothing to be learned that he hides already.

    He pressed a hundred and eighteen dead down to thirty-one with his own
    hand, and two lines below he was to hear of the hundred and eighteen from others.
    """
    fixed = {**card}
    if card.get("secrets"):
        kept = [part for part in SENTENCES.findall(str(card["secrets"])) if not _LATER_ON.match(part)]
        fixed["secrets"] = _without_echoes("".join(kept))
    if card["name"] != lead and (later := [str(item) for item in card.get("learns_later") or []]):
        held = "；".join(str(card.get(key, "") or "").rstrip("。；") for key in ("secrets", "knowledge"))
        fixed["learns_later"] = [item for item in later if not _held(item.split("：")[0], held)]
    return fixed


def _held(topic: str, held: str) -> bool:
    """Whether he has it already: a line that says the same, or its figure with most of its words."""
    words = _chinese_bigrams(topic)
    figure = set(_FIGURE.findall(topic)) & set(_FIGURE.findall(held))
    return any(_same(part, topic) for part in SENTENCES.findall(held)) or bool(
        figure and len(words & _chinese_bigrams(held)) >= MOST_WORDS * len(words)
    )


def _harmless(shows: str, telltale: list[str]) -> str:
    """A habit without the clause that shows the thing its owner is to be known by.

    每过宇字塘便停步，抬手摸一摸腰间那半块牌, and whoever holds that half has done
    it, says the author: the reader would have known the man in chapter one.
    """
    if not any(thing in shows for thing in telltale):
        return shows
    return "".join(part for part in _CLAUSE.findall(shows) if not any(thing in part for thing in telltale)).strip("，；。 ")


def _with_own(
    cards: list[dict[str, Any]], own: Any, lead: str, marked: set[str], said: set[tuple[str, str]], telltale: list[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    """What everybody but the lead has done, seen or holds himself stands among his secrets, not among what he learns.

    What others see of it without knowing why is a habit of his, one and no
    more (``marked`` has theirs): the reader meets it long before the reason.
    ``said`` holds who has told his part of which answer; the second reading
    words it anew, and the card would confess the same push twice.
    """
    fixed, told, before = [{**card} for card in cards], [], set(said)
    for item in own if isinstance(own, list) else []:
        name, knows, shows = (
            (str(item.get(key, "") or "").strip(" 。；") for key in ("name", "knows", "shows")) if isinstance(item, dict) else ("", "", "")
        )
        card, shows = next((row for row in fixed if name in names_of(row)), None), _harmless(shows, telltale)
        if card is None or card["name"] == lead:
            continue
        if card["name"] not in marked and SHOWS_LENGTH[0] <= len(shows) <= SHOWS_LENGTH[1]:
            marked.add(card["name"])
            card["mannerisms"] = "；".join(part for part in (str(card.get("mannerisms", "") or "").rstrip("。；"), shows) if part)
            told.append(f"{card['name']}平日里看得见的样子：{shows}")
        part_of = (card["name"], str(item.get("number", "")))
        if part_of in before or not KNOWS_LENGTH[0] <= len(knows) <= KNOWS_LENGTH[1]:
            continue
        said.add(part_of)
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


def _about_him(text: Any) -> str:
    """A field of a new card without the clauses that only say that nothing is known."""
    return "".join(part for part in _CLAUSE.findall(str(text or "").strip()) if not _ABOUT_THE_PAPERS.search(part)).strip("，；")


def _new_cards(raw: Any, wanted: dict[str, str]) -> list[dict[str, Any]]:
    cards = []
    for item in raw if isinstance(raw, list) else []:
        name = str(item.get("name", "") or "").strip() if isinstance(item, dict) else ""
        given = {key: _about_him(item.get(key)) for key in CARD_FIELDS} if name in wanted else {}
        if not given or any(name == card["name"] for card in cards) or any(not given[key] for key in NEEDED):
            continue
        cards.append({
            "id": str(uuid.uuid4()), "name": name, "aliases": [], "importance": "supporting", "active": True, "source": "auto", **given,
            "values": "", "fears": "", "contradictions": "", "mannerisms": "", "arc": "", "state": "",
            "learns_later": [], "dialogue_examples": [], "location": "", "items": "", "emotion": "",
        })
    return cards


async def settle_card_answers(
    project: dict[str, Any], bible: dict[str, Any], completion: Completion
) -> tuple[dict[str, Any], list[str]]:
    """``(the changed parts of the project, notes)``; no parts when nothing is to be changed.  Never stops planning."""
    cards, world = _cards(project), _world(project)
    answers = [item for item in bible.get("mystery_answers") or [] if isinstance(item, dict) and item.get("question") and item.get("truth")]
    if not cards or not answers:
        return {}, []
    wanted = {name: identity for name, identity in _newcomers(answers).items() if not any(name in names_of(card) for card in cards)}
    listed = "\n".join([
        *(f"{number}. {item['question']}{item['truth']}" for number, item in enumerate(answers, start=1)),
        *(f"- 做这件事的人的缘故：{line}" for line in bible.get("reasons") or []),
    ])
    signs = "\n".join(f"- {line}" for line in bible.get("signs") or [])
    settled = "\n\n".join(part for part in (
        author_block(project, project.get("production_spec", "") or project.get("premise", ""), 9000, 2600), f"【已经定下的谜底】\n{listed}",
        f"【书开始以前的事】\n{bible['past']}" if bible.get("past") else "", f"【和谜底一起想好的细节】\n{signs}" if signs else "",
    ) if part)
    lead, count, tries = str(cards[0]["name"]), len(cards), 0
    telltale = telltale_things(project.get("production_spec", "") or project.get("premise", ""))
    entries = [*cards, *world]
    new: list[dict[str, Any]] = []
    notes: list[str] = []
    marked: set[str] = set()
    said: set[tuple[str, str]] = set()

    def validate(result: dict[str, Any]) -> None:
        nonlocal tries
        tries += 1
        given = {card["name"] for card in _new_cards(result.get("newcomers"), wanted)}
        if tries == 1 and (missing := [name for name in wanted if name not in given]):
            raise ValueError(
                f"newcomers 里还缺 {'、'.join(missing)}，或者 role、appearance、voice、secrets 空着。相貌、脾气、说话的样子没有人写过，"
                "由你照他的身份来定，不能写“没有写”“不详”"
            )

    for turn in range(1, ROUNDS + 1):
        rows = card_rows(entries[:count], entries[count:])
        lines = "\n".join(f"[{code}] {label}：{text}" for code, label, text in [*rows, *later_rows(entries[:count])])
        try:
            result, _warnings = await completion(
                project.get("settings", {}),
                [
                    {"role": "system", "content": DIRECTOR_CARD_ANSWERS_PROMPT},
                    {"role": "user", "content": "\n\n".join(part for part in (
                        settled, f"【人物卡和世界书】\n{lines}",
                        "【还没有人物卡的人】\n" + "\n".join(f"- {name}：{identity}" for name, identity in wanted.items()) if wanted else "",
                    ) if part)},
                ],
                temperature=0.2, max_tokens=2000 + 700 * len(wanted), timeout_seconds=240, workload="planning",
                schema=CARD_ANSWERS_SCHEMA, validate=validate, think=CHECK, think_tokens=LONG_READ_TOKENS,
            )
        except Exception as exc:  # noqa: BLE001 - the book can be planned on the first cards
            notes.append(f"{NOT_CHECKED}，照{'原来的' if turn == 1 else '改过一遍的'}继续：{str(exc)[:120]}")
            break
        changes = [
            item for item in accepted_conflicts(result, rows, f"{settled}\n{lines}", author=authors_words(project))
            # A line is no proof against itself.
            if not verify_quote(item["before"], item["fact"], 0.9)["verified"]
        ]
        fixed = _with_changes(entries, changes)
        people, known = _without_known(fixed[:count], result.get("already"))
        told_cards, told = _with_own(people, result.get("own"), lead, marked, said, telltale)
        entries = [*told_cards, *fixed[count:]]
        added = _new_cards(result.get("newcomers"), wanted)
        new += added
        # Whoever has a card now is not asked for again.
        wanted = {name: identity for name, identity in wanted.items() if name not in {card["name"] for card in added}}
        notes += [f"{item['label']}和谜底对不上，已改成：{item['after'][:60]}" for item in changes] + told + known
        notes += [f"谜底带进来的{card['name']}（{card['role'][:20]}）有了人物卡" for card in added]
        if not changes and not wanted:
            break
    people = _with_reasons([_as_he_stands(card, lead) for card in entries[:count]], bible.get("reasons"), lead)
    changed: dict[str, Any] = {}
    if new or people != cards:
        changed["characters"] = [*people, *new]
    if entries[count:] != world:
        rewritten = {id(old): entry for old, entry in zip(world, entries[count:])}
        changed["world_entries"] = [rewritten.get(id(item), item) for item in project.get("world_entries", []) or []]
    failed = [note for note in notes if note.startswith(NOT_CHECKED)]
    done = [note for note in notes if note not in failed]
    return changed, [*([f"人物卡和世界书已经和谜底对过：{'；'.join(done[:6])}"] if changed and done else done), *failed]
