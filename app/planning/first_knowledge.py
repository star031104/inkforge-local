"""What everybody knows when the first scene opens.

A card is written by a model that has just read the author's whole text.  So
the man who wakes up as a stranger already "knows" that pages are missing,
how many died and that somebody was pushed, which is all he is to find out in
the book.  Every later step takes that line for granted: the plan lets him use
it, the critics let it pass, and the reader sees a man who is sure of things
nobody told him.  One call reads the cards next to the author's text and
leaves what a person can know at that moment, each thing with where he has it
from; what it takes out is kept with the way he learns it.  Somebody who has
just woken up in another man's life has nothing from hearsay: his debts, his
office and the laws of the place come to him on the page, and until then he
wants nothing that follows from them.  Whose life it is he keeps to himself:
a model asked what six other people learn later writes six times that they
find him out.  What he thinks of the others is written for the whole book as
well (敬他修塘不要命，又疑他签字压数, on the morning before he has met the man),
and the writer of the first chapter reads it: it is put back to that day too.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.author_facts import drop_conflicts, person_for, person_lines
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_FIRST_KNOWLEDGE_PROMPT
from app.planning.validation import _chinese_bigrams
from app.story.cast import names_of
from app.story.core_facts import CHOICE
from app.story.lead_names import taken_over

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

SHORTEST, LONGEST = 4, 140
MAX_LATER, LATER_LENGTH = 6, 60
STATE_LENGTH, GOAL_LENGTH = 70, 50
TIES_LENGTH = 200
# How many words of a wish have to come from a life he has only just entered.
BORROWED_WISH = 3
FIRST_WISH = "先弄清楚自己在哪里、成了谁，不让人看出不对"
ONLY_HIMSELF = "只记得自己原来的事；这里的人和事一样也不知道"
# Who, what he owes, what is forbidden: a man in another man's life has more to learn than anybody else.
ARRIVED_LATER = 10
LIVED, HEARD, DAILY, HERE = "经历", "听说", "天天看见", "眼前"
# 四十贯, 六月三十 and 书手 are not to be seen on waking up.
_NOT_SEEN = re.compile(
    r"[\d一二三四五六七八九十]月|[\d一二三四五六七八九十百千]+(?:贯|文|元|两银)|到期|欠|债|罪|[只不]许|不准|规矩|身份|差事|成了|成为|变成"
)
# 自己懂潮位观测 is what he brought with him, whatever words of the place stand in it.
_ABLE = re.compile(r"^(?:自己|他|她|我)?(?:还|也|只)?(?:懂|会|能|擅长|熟悉|干过|做过|学过|[记知]得?道?怎么)")
# 两指被人踩断: he sees that they are broken, not who did it or how.
_BY_WHOM = re.compile(r"被人?(?:踩|打|砸|压|砍|弄)(断|伤|坏|碎|折|肿)了?")
_SENTENCES = re.compile(r"[^。；！？\n]+[。；！？\n]*")
_FOUND_OUT = re.compile(r"换了个?人|换成|顶替|冒[名充]|穿越|真[正实]的?身份|来历|另一个人|不是(?:原来|从前|本人|他本人|真)")
# A line of what he learns later that shares this much with a question answers it already.
ASKED = 0.5
_TEXT = {"type": "string"}
FIRST_KNOWLEDGE_SCHEMA = object_schema({
    "people": {"type": "array", "items": object_schema(
        {
            "name": _TEXT, "later": {"type": "array", "items": _TEXT}, "ties": _TEXT, "goal": _TEXT, "state": _TEXT,
            "knows": {"type": "array", "items": object_schema(
                {"fact": _TEXT, "how": {"type": "string", "enum": [LIVED, HEARD, DAILY, HERE]}},
            )},
        }, ["name", "knows", "later"],
    )},
})


def _listed(cards: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"- {item['name']}（{str(item.get('role', ''))[:40]}）｜开篇所知：{item.get('knowledge') or '没写'}｜现状：{str(item.get('state', ''))[:80]}"
        f"｜和别人：{str(item.get('relationships', '') or '没写')[:TIES_LENGTH]}"
        for item in cards
    )


def _rows(result: dict[str, Any], names: list[str]) -> dict[str, tuple[list[tuple[str, str]], list[str]]]:
    """``{name: ([(fact, how he has it)], what he learns later)}`` for every usable answer."""
    rows: dict[str, tuple[list[tuple[str, str]], list[str]]] = {}
    for item in result.get("people") or []:
        name, given = str(item.get("name", "")).strip(), item.get("knows") or []
        # A model that keeps to the old form writes one line with semicolons.
        entries = given if isinstance(given, list) else str(given).split("；")
        knows = [
            (fact, str(entry.get("how", "") if isinstance(entry, dict) else "").strip())
            for entry in entries if (fact := str(entry.get("fact", "") if isinstance(entry, dict) else entry).strip(" 。；"))
        ]
        if name in names and SHORTEST <= len("；".join(fact for fact, _how in knows)) <= LONGEST:
            rows[name] = (knows, [str(text).strip()[:LATER_LENGTH] for text in item.get("later") or [] if str(text).strip()])
    return rows


def _given(result: dict[str, Any], name: str) -> dict[str, Any]:
    return next((item for item in result.get("people") or [] if str(item.get("name", "")).strip() == name), {})


def shared(left: str, right: str) -> float:
    """How much of the shorter of two lines stands in the other."""
    first, second = _chinese_bigrams(left), _chinese_bigrams(right)
    return len(first & second) / max(1, min(len(first), len(second)))


class _Arrival:
    """A lead who has just woken up as somebody else, and what he can have brought with him."""

    def __init__(self, cards: list[dict[str, Any]], facts: dict[str, Any], seed: str):
        lead = cards[0] if cards else {}
        self.name = str(lead.get("name", ""))
        self.former = taken_over({"characters": [{**lead, "importance": "main"}], "production_spec": seed})
        lines = [line for part in person_lines(facts, person_for(facts, self.name)) for line in part]
        own = [line for line in lines if self.former not in line and not re.search(r"原来的|成了|醒来", line)] if self.former else []
        self._own = set().union(*map(_chinese_bigrams, own))
        self._others = _chinese_bigrams("".join(
            str(item.get("text", "")) for item in facts.get("units", []) if str(item.get("text", "")).strip() not in own
        )) - self._own

    def finds_out(self, line: str) -> bool:
        """Whether somebody else is to see through him by this line."""
        return bool(self.former) and (self.name != self.former and self.name in line or self.former in line and bool(_FOUND_OUT.search(line)))

    def questions(self, facts: dict[str, Any], later: list[str]) -> list[str]:
        """What the whole book asks, for the man who has to find it out; nobody has told him that there is such a question."""
        asked = [str(item.get("question", "") or "").strip(" ？?。") for item in facts.get("mysteries", [])] if self.former else []
        return [
            f"{question}：后来才一步步查明" for question in asked
            # 他会说出那件事吗 is no matter of finding out.
            if question and (self.name == self.former or self.name not in question) and not CHOICE.search(question)
            and not any(shared(line.split("：")[0], question) >= ASKED for line in later)
        ]

    def unknown(self, knows: list[tuple[str, str]]) -> list[str]:
        """What nobody can know who opened his eyes in this life a moment ago."""
        if not self.former:
            return []
        found = []
        for fact, how in knows:
            words = _chinese_bigrams(fact)
            borrowed = bool(self._own) and len(words & self._others) > len(words & self._own) and not _ABLE.search(fact)
            if self.former in fact or how in {HEARD, DAILY} or (how == HERE and _NOT_SEEN.search(fact)) or (how != HERE and borrowed):
                found.append(fact)
        return found

    def first(self, given: dict[str, Any]) -> tuple[str, str, list[str]]:
        """``(what he wants, how he is, what is wrong)`` at that moment."""
        goal, state = (str(given.get(key, "") or "").strip(" 。；") for key in ("goal", "state"))
        words, wrong = _chinese_bigrams(goal), []
        if not goal or len(goal) > GOAL_LENGTH or len(words & self._others) >= BORROWED_WISH:
            wrong.append(f"goal 写{self.name}那一刻想的事，不超过{GOAL_LENGTH}字，不能从他还不知道的事里来" + (f"：“{goal}”" if goal else ""))
            goal = FIRST_WISH
        if not state or len(state) > STATE_LENGTH or _NOT_SEEN.search(state) or self.former in state:
            wrong.append(f"state 只写{self.name}那一刻身上、眼前的样子，不超过{STATE_LENGTH}字" + (f"：“{state}”" if state else ""))
            state = ""
        return goal, state, wrong

    def own_secrets(self, text: Any) -> str:
        """His secrets without what he has yet to find out: somebody pushed the other man, half a tally lies in his coat."""
        return "".join(part for part in _SENTENCES.findall(str(text or "")) if not self.unknown([(part, LIVED)]))


def _ties(card: dict[str, Any], given: dict[str, Any], strangers: list[str]) -> str:
    """How he stands with the others on that day.  ``strangers`` are the names nobody has yet given a face for him."""
    before, said = str(card.get("relationships", "") or "").strip(), given.get("ties")
    text = said.strip() if isinstance(said, str) and len(said.strip()) <= max(TIES_LENGTH, len(before)) else before
    return "".join(part for part in _SENTENCES.findall(text) if not any(name in part for name in strangers)).strip()


async def settle_first_knowledge(
    project: dict[str, Any], config: dict[str, Any], cards: list[dict[str, Any]], facts: dict[str, Any], completion: Completion,
) -> tuple[list[dict[str, Any]], list[str]]:
    """``(cards, notes)``.  Never stops the opening: without an answer the cards stay as they are."""
    asked = [item for item in cards if str(item.get("name", "")).strip() and str(item.get("knowledge", "") or "").strip()]
    names = [str(item["name"]) for item in asked]
    if not asked:
        return cards, []
    questions = "\n".join(f"- {item['question']}" for item in facts.get("mysteries", []) if item.get("question"))
    arrival, tries = _Arrival(cards, facts, str(config.get("seed", ""))), 0

    def validate(result: dict[str, Any]) -> None:
        nonlocal tries
        tries += 1
        rows = _rows(result, names)
        if missing := [name for name in names if name not in rows]:
            raise ValueError(f"people 里还缺 {'、'.join(missing)}，或者 knows 空着、写得太长（合起来 {SHORTEST}-{LONGEST} 字）")
        if tries > 1 or not arrival.former or arrival.name not in rows:
            return
        wrong = arrival.first(_given(result, arrival.name))[2]
        if unknown := arrival.unknown(rows[arrival.name][0]):
            wrong.insert(0, (
                f"{arrival.name}刚刚成了{arrival.former}，这几条那一刻没有人告诉过他：{'；'.join(unknown)}。"
                "从 knows 里拿掉，写进 later，写明他从谁嘴里、从什么东西上知道"
            ))
        if wrong:
            raise ValueError("；".join(wrong))

    try:
        result, _warnings = await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIRECTOR_FIRST_KNOWLEDGE_PROMPT},
                {"role": "user", "content": "\n\n".join(part for part in (
                    author_block(project, config.get("seed", ""), 9000, 2600),
                    f"【书里要到后面才揭开的问题】\n{questions}" if questions else "",
                    f"【刚来到这里的人】\n{arrival.name}在第一个场面里才成了{arrival.former}：{arrival.former}是谁、欠着什么、"
                    "这地方有什么规矩，都要等他看见、听见才知道。这个人还要写 goal 和 state" if arrival.former else "",
                    f"【各人的人物卡】\n{_listed(asked)}",
                ) if part)},
            ],
            temperature=0.1, max_tokens=3200, timeout_seconds=180, workload="planning", schema=FIRST_KNOWLEDGE_SCHEMA,
            validate=validate, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - the cards are usable as they are
        return cards, [f"各人开书时知道什么没有核对，照人物卡继续：{str(exc)[:120]}"]
    rows = _rows(result, names)
    settled, taken = [], []
    for card in cards:
        known, later = rows.get(str(card.get("name", "")), ([], []))
        arrived = bool(arrival.former) and card.get("name") == arrival.name
        if arrived and (unknown := arrival.unknown(known)):
            # Asked for twice in vain: what he cannot know is taken out by the program.
            later = [f"{fact}：先要听人说起或亲眼看见" for fact in unknown] + later
            known = [row for row in known if row[0] not in unknown]
        if arrived:
            known = [(_BY_WHOM.sub(r"\1了", fact), how) for fact, how in known]
            goal, state, _wrong = arrival.first(_given(result, arrival.name))
            state = _BY_WHOM.sub(r"\1了", state)
            card = {**card, "first_goal": goal, "state": state or card.get("state", ""), "secrets": arrival.own_secrets(card.get("secrets"))}
        if known:
            strangers = [name for other in cards if other is not card and arrived for name in names_of(other)]
            card = {**card, "relationships": _ties(card, _given(result, str(card.get("name", ""))), strangers)}
        public, hidden = person_lines(facts, person_for(facts, str(card.get("name", ""))))
        if not arrived and not any(arrival.finds_out(line) for line in public + hidden):
            later = [line for line in later if not arrival.finds_out(line)]
        later = later[:ARRIVED_LATER if arrived else MAX_LATER]
        if arrived:
            later += arrival.questions(facts, later)
        if knows := "；".join(fact for fact, _how in known) or (ONLY_HIMSELF if arrived else ""):
            knows = drop_conflicts(knows, "".join(public + hidden), str(config.get("seed", ""))) or knows
            card = {**card, "knowledge": knows, "learns_later": later}
            if later:
                taken.append(f"《{card['name']}》还不知道：{'；'.join(later[:3])}")
        settled.append(card)
    return settled, [f"开书时谁知道什么已经核对，后来才会知道的事不再当成已知：{'。'.join(taken[:3])}"] if taken else []
