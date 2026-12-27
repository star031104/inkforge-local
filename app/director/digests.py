"""The digest of an arc, held against what it was written from, and that of a volume, picked from its arcs.

A digest stands in for ten chapters until the book is finished, and nobody
compared it with them: 韩敬斋 came in later and took the copy away, the digest
had it taken by the inspector who had come to keep the page safe.  So every
sentence is held against the summaries once, and changed only for words of
theirs that show it.

Asked to put fifteen chapters into one paragraph, the model copied until it
was cut off in the middle of the thirteenth.  For a volume it only says which
sentences of its arcs matter most; the program takes as many as there is room
for, some from every arc, so that nothing is told anew and the end is there.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.validation import _chinese_bigrams
from app.story.cast import named_in, names_of
from app.story.evidence import verify_quote
from app.story.story_digest import arc_digests

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

ARC_CHARS, VOLUME_CHARS, FEWEST_CHARS = 700, 600, 40
THINK_TOKENS = 12000
QUOTE_MATCH, MIN_QUOTE = 0.85, 6
# A corrected sentence is still that sentence, and hardly longer.
SAME_SENTENCE, SHORT, MAX_GROWTH = 0.4, 80, 1.6

_ENDS, _OPEN, _CLOSE = "。；！？", "“「『（(", "”」』）)"
_TEXT, _NUMBER = {"type": "string"}, {"type": "integer"}

DIGEST_SCHEMA = object_schema({"digest": _TEXT})
DIGEST_SYSTEM = """把下面几章的摘要压缩成一段 200-350 字的剧情概要，供后面的章节使用。
按因果顺序写：主要人物想做什么、做了什么选择、付出什么代价、局面因此变成怎样。
必须保留：仍然有效的承诺和约定、人物关系的改变、重要物品现在在谁手里、还没有回答的问题、不能写错的数字。
只写摘要里有的内容，不推测，不评价。每一句写明是谁做的，两个人先后做的事不并到一个人名下。
只输出 JSON：{"digest":"..."}"""

DIGEST_CHECK_SCHEMA = object_schema({
    "people": {"type": "array", "items": object_schema({"code": _TEXT, "did": _TEXT, "quote": _TEXT, "by": _TEXT})},
    "wrong": {"type": "array", "items": object_schema({"n": _NUMBER, "quote": _TEXT, "now": _TEXT})},
})
DIGEST_CHECK_SYSTEM = """你核对一段剧情概要。它要代替下面的各章摘要，一直用到全书写完，记错一句，后面每一章都跟着错。
概要拆成了带编号的短句，每句下面列着这一句写到的人。
先逐人核对，people 里每个人填一行：
- code：照抄，比如 3.某某；
- did：概要这一句说他做了什么，不超过 15 字；只是提到他、没有说他做什么，写“只提到”；
- quote：摘要里讲这件事的原话，逐字照抄 8 到 60 字，要看得出是谁做的；
- by：照摘要，这件事是谁做的，只写名字。摘要里一句话常常先说甲、再说乙，动作跟在谁后面就是谁做的。
再逐句核对东西到了谁手里、数目、日子、先后。和摘要对不上的句子写进 wrong，没有就返回空数组：n 是编号；quote 是摘要里的原话，逐字照抄；now 是照摘要改好的这一整句，错了哪样改哪样，别的字不动，长短和原来差不多。
by 写的不是 code 里那个人，这一句就一定要写进 wrong。只是说法不同、写得简略，不算对不上。
只输出 JSON：{"people":[{"code":"3.某某","did":"","quote":"","by":""}],"wrong":[{"n":3,"quote":"","now":""}]}"""

PICK_SCHEMA = object_schema({"keep": {"type": "array", "items": _NUMBER}})
PICK_SYSTEM = """下面是一部长篇小说已经写完的几段概要，拆成了带编号的短句。后面的章节放不下这么多，只能留一部分。
照后面用得着的程度，从最要紧的排起，把编号写进 keep：还要兑现的承诺和约定，人物之间如今是什么关系，要紧的东西现在在谁手里，还没有回答的问题，不能写错的数目。
已经了结、后面用不着的不写。两句说的是同一件事，只写后来的那一句。
只输出 JSON：{"keep":[3,1,8]}"""


def _pieces(text: str) -> list[str]:
    """Sentences and half sentences; what stands in quotation marks or brackets is not taken apart."""
    paired = sum(map(text.count, _OPEN)) == sum(map(text.count, _CLOSE))
    pieces, start, inside = [], 0, 0
    for place, sign in enumerate(text, start=1):
        inside += (sign in _OPEN) - (sign in _CLOSE) if paired else 0
        if sign in _ENDS and inside <= 0 and text[place:place + 1] not in tuple(_ENDS + _CLOSE):
            pieces.append(text[start:place].strip())
            start = place
    return [piece for piece in [*pieces, text[start:].strip()] if piece]


def _joined(pieces: list[str]) -> str:
    return re.sub(r"[；，]+$", "。", "".join(pieces))


def _named(project: dict[str, Any], text: str) -> dict[str, str]:
    """The people a text names: the name on the card, and the one that stands there."""
    found = {}
    for person in project.get("characters", []) or []:
        names = names_of(person)
        if names and named_in(person, text):
            found[names[0]] = next((name for name in names if name in text), names[0])
    return found


def _entries(answer: Any, key: str) -> list[dict[str, Any]]:
    value = answer.get(key) if isinstance(answer, dict) else None
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _left_wrong(project: dict[str, Any], asked: dict[str, tuple[int, str]], answer: Any) -> list[str]:
    """What the answer itself says somebody else did, though it corrects nothing there."""
    corrected = {item.get("n") for item in _entries(answer, "wrong") if str(item.get("now", "") or "").strip()}
    left = []
    for item in _entries(answer, "people"):
        number, name = asked.get(str(item.get("code", "") or "").strip(), (0, ""))
        by = _named(project, str(item.get("by", "") or ""))
        if number and by and name not in by and number not in corrected:
            left.append(f"第 {number} 句说是{name}做的“{item.get('did', '')}”，by 却写着{'、'.join(by)}，wrong 里没有改这一句")
    return left


def _corrections(sources: str, pieces: list[str], answer: Any) -> dict[int, str]:
    """The sentences that are to read differently, by their place; each has words of the summaries behind it."""
    found: dict[int, str] = {}
    for item in _entries(answer, "wrong"):
        number, now = item.get("n"), " ".join(str(item.get("now", "") or "").split())
        if not now or not isinstance(number, int) or not 1 <= number <= len(pieces) or number - 1 in found:
            continue
        old, quote = pieces[number - 1], verify_quote(sources, item.get("quote"), QUOTE_MATCH)
        words = _chinese_bigrams(old)
        if not quote["verified"] or len(quote["quote"]) < MIN_QUOTE or len(now) > max(SHORT, MAX_GROWTH * len(old)):
            continue
        if len(words & _chinese_bigrams(now)) < SAME_SENTENCE * len(words):
            continue
        end = re.search(r"[。；！？”’」』）)]*$", old)
        now = re.sub(r"[。；！？]*$", "", now) + (end[0] if end and not now.endswith(("”", "’", "」", "』")) else "。")
        if now != old:
            found[number - 1] = now
    return found


async def _checked(project: dict[str, Any], sources: list[str], text: str, completion: Completion) -> tuple[str, int]:
    """The digest with what it says of the wrong person, thing or day put right, and how many sentences that were."""
    pieces, answers = _pieces(text), []
    asked: dict[str, tuple[int, str]] = {}
    shown = []
    for number, piece in enumerate(pieces, start=1):
        codes = {f"{number}.{called}": (number, name) for name, called in _named(project, piece).items()}
        asked |= codes
        shown.append(f"{number}. {piece}" + (f"\n   （{'；'.join(codes)}）" if codes else ""))

    def validate(answer: dict[str, Any]) -> None:
        answers.append(answer)
        told = {str(item.get("code", "") or "").strip() for item in _entries(answer, "people")}
        if silent := [code for code in asked if code not in told]:
            raise ValueError(f"people 里漏了：{'、'.join(silent[:12])}")
        if left := _left_wrong(project, asked, answer):
            raise ValueError("；".join(left[:4]))

    try:
        await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIGEST_CHECK_SYSTEM},
                {"role": "user", "content": "【各章摘要】\n" + "\n".join(sources) + "\n\n【概要】\n" + "\n".join(shown)},
            ],
            temperature=0.1, max_tokens=4800, token_ceiling=7200, timeout_seconds=240, workload="extraction",
            validate=validate, schema=DIGEST_CHECK_SCHEMA, think=CHECK, think_tokens=THINK_TOKENS,
        )
    except Exception as exc:  # noqa: BLE001 - without a second reading the first one stands
        if not recoverable_model_error(exc):
            raise
    changed = _corrections("\n".join(sources), pieces, answers[-1]) if answers else {}
    return _joined([changed.get(place, piece) for place, piece in enumerate(pieces)]), len(changed)


async def _picked(project: dict[str, Any], parts: list[str], room: int, completion: Completion) -> str:
    """As many sentences of these digests as there is room for, the ones that matter most, some from each."""
    if sum(map(len, parts)) <= room:
        return "".join(map(_joined, map(_pieces, parts)))
    pieces = [(number, piece) for number, part in enumerate(parts) for piece in _pieces(part)]
    numbered = "\n".join(f"{number}. {piece}" for number, (_part, piece) in enumerate(pieces, start=1))
    answer, _warnings = await completion(
        project.get("settings", {}),
        [{"role": "system", "content": PICK_SYSTEM}, {"role": "user", "content": numbered}],
        temperature=0.1, max_tokens=800, timeout_seconds=150, workload="extraction", schema=PICK_SCHEMA,
    )
    ranked = [number - 1 for number in answer.get("keep") or [] if isinstance(number, int) and 1 <= number <= len(pieces)]
    ranked = list(dict.fromkeys(ranked))
    if not ranked:
        raise ValueError("模型没有说留下哪几句")
    taken: set[int] = set()
    left = {number: room * len(part) // sum(map(len, parts)) for number, part in enumerate(parts)}
    for place in ranked:
        part, piece = pieces[place]
        if len(piece) <= left[part]:
            taken.add(place)
            left[part] -= len(piece)
    spare = room - sum(len(pieces[place][1]) for place in taken)
    for place in ranked:  # what one arc does not need is free for another
        if place not in taken and len(pieces[place][1]) <= spare:
            taken.add(place)
            spare -= len(pieces[place][1])
    return "".join(_joined([pieces[place][1] for place in sorted(taken) if pieces[place][0] == number]) for number in range(len(parts)))


async def write_digest(project: dict[str, Any], start: int, end: int, completion: Completion) -> tuple[str, int]:
    """The digest of these chapters and how many of its sentences were put right."""
    if arcs := arc_digests(project, start, end):
        return await _picked(project, arcs, VOLUME_CHARS, completion), 0
    sources = [f"第{number}章：{project['chapters'][number - 1].get('summary', '')}" for number in range(start, end + 1)]
    result, _warnings = await completion(
        project.get("settings", {}),
        [{"role": "system", "content": DIGEST_SYSTEM}, {"role": "user", "content": "\n".join(sources)}],
        temperature=0.2, max_tokens=1200, timeout_seconds=150, workload="extraction", schema=DIGEST_SCHEMA,
    )
    text = str(result.get("digest", "") or "").strip()
    if len(text) < FEWEST_CHARS:
        raise ValueError("模型没有返回完整的剧情概要")
    text, corrected = await _checked(project, sources, text, completion)
    try:
        return await _picked(project, [text], ARC_CHARS, completion), corrected
    except Exception as exc:  # noqa: BLE001 - told at length it is right all the same
        if not recoverable_model_error(exc):
            raise
    return text, corrected
