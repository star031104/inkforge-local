"""A second reading of what the extraction of a chapter wrote into the ledgers.

The stages fill them quickly, one small call each and without thinking.  A
wrong line there costs more than a wrong sentence on the page: the next plan
is corrected until it agrees with the line, and every later chapter repeats
it.  Four registers went back on the shelf, the ledger had all six carried
off, and the next chapter was written around an empty shelf.

One more call reads every line next to the chapter and names the wrong ones.
A line is changed only for a sentence of the chapter that shows it, so a
checker that misreads leaves the ledgers as they are.  Whoever the chapter
does not name is looked for first: when nobody in it is meant, everything
booked under the name belongs to somebody else and goes.  When the call fails
or there is no time for it, the extraction stands as it was.
"""
from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.story.cast import cast_names, named_in
from app.story.evidence import verify_quote
from app.story.memory_extraction import MEMORY_STAGE_SYSTEM_PROMPT, StructuredCompletion, memory_deadline

QUOTE_MATCH = 0.85
MIN_QUOTE = 6
MAX_WRONG = 12
MAX_MISSING = 2
# A correction says the same thing rightly; it is no place for a longer one.
MAX_GROWTH = 2
SHORT = 80
# An added fact says what its one sentence says.  Put together from two places it is easily wrong.
FROM_QUOTE = 0.3
# Longer than this is not a name but an account of where the thing lies.
LONGEST_NAME = 12
# A correction shorter than this share of an account of several sentences retells only the part that was wrong.
WHOLE, SENTENCES = 0.75, 3
# So much of a sentence stands in the correction when it is retold there, and so much in the reason when it is the wrong one.
RETOLD, SPOKEN_OF = 0.35, 0.2
# With 12000 one check in four was cut off in the middle of its thoughts and asked again.
THINK_TOKENS = 20000
# Reasoning over a whole chapter does not fit into less.
MIN_SECONDS = 60.0

_WORDS = re.compile(r"\W+")
_PLAN_LINE = re.compile(r"^本章计划：.*\n", re.MULTILINE)
_NOBODY = re.compile("没有人|无人|没人|不在")
_SENTENCE = re.compile(r"[^。！？]+[。！？]*[”’」』]*")
# Said of what went before.  Whoever has only this chapter in front of him cannot know it.
_COMPARES = re.compile(r"头一[回次遭趟]|第一[回次遭趟]|[首初]次|改用")

_TEXT = {"type": "string"}
MEMORY_CHECK_SCHEMA = object_schema({
    "who": {"type": "array", "items": object_schema({"name": _TEXT, "called": _TEXT, "quote": _TEXT})},
    "wrong": {
        "type": "array", "maxItems": MAX_WRONG,
        "items": object_schema({"n": {"type": "integer"}, "why": _TEXT, "quote": _TEXT, "now": _TEXT}),
    },
    "missing": {
        "type": "array", "maxItems": MAX_MISSING,
        "items": object_schema({
            "text": _TEXT, "tags": {"type": "array", "items": _TEXT},
            "visibility": {"type": "string", "enum": ["objective", "private", "rumor"]}, "quote": _TEXT,
        }),
    },
}, ["wrong", "missing"])

MEMORY_CHECK_TASK = """【当前阶段：核对已经记下的内容】
下面带编号的，是刚才从这一章“本章正文”里记下来的内容。它们会一直留到全书写完，后面每一章都照着写，所以记错一条比漏一条更糟。
逐条回到“本章正文”去对，把记错的挑出来：
1. 记错了人：甲说的话、做的事、得知的消息记到了乙头上。
2. 记错了东西：一部分记成全部，归还的记成拿走，拿走的记成还在；在谁手里、放在哪里、一共几件，和正文章末的情形不一样。
3. 记错了数目、日子、第几夜、时辰、先后、左右。
4. 把打算、猜测、问话、谎话记成已经发生的事，把没有做成的记成做成了。摘要和经过里的每一句，都要在正文里指得出是哪几句写的；正文只写他做了什么，记录却替他添上用意、名目（替人担下、当众认错、答应下来），指不出来就是记错。
5. 两条记录互相打架：回到正文看哪一条对，错的那条算记错。
下面这些不算记错：只是说法不同；写得不全；正文没有提到、但和正文也不冲突的旧情况。“审校确认本章写错的地方”已经给出正确说法的，以正确说法为准。
每挑出一条写四样：n 是编号；why 说明错在哪，不超过 40 字；quote 是最能说明它记错的一句正文，逐字照抄 8 到 60 字；now 是照正文改好的这一条，只写冒号后面的内容，只改错的地方，没有错的句子原样抄全，长短和原来差不多；这一条整个不成立、没有可以改成的说法，now 就留空，它会被删掉。“在谁手里”只写人名，章末没有人拿着，now 也留空。
missing 是上面一条也没有记、以后写反了就会穿帮的事，最多 {missing} 条：东西换了人或换了地方、说定的日子和数目、谁对谁说了什么来历或谎话、谁答应了谁什么。每条只写 quote 那一句里明明白白写着的一件事，不把别处的事连进来。没有就返回空数组，不要拿场面、心情和猜测来凑数。
只返回严格 JSON：
{{"wrong":[{{"n":1,"why":"错在哪","quote":"正文连续原句","now":"改好的内容，或者留空"}}],"missing":[{{"text":"一件事，不超过45字","tags":["人物或地点"],"visibility":"objective/private/rumor","quote":"正文连续原句"}}]}}"""

COMPARED_TASK = """【程序看出来的】第 {numbers} 条里有{words}：这是拿从前来比，本章正文里没有这样的字。正文别处也没有写明这层意思，就是记错，now 里把它去掉，其余照抄。"""

WHO_TASK = """【先认人】正文没有写到这些人的名字：{names}。刚才却在他们名下记了内容。先逐个回到正文看清楚，写进 who：
called 是正文对这个人的叫法（“我”、一声亲属的称呼、一个外号、“那个老人”），quote 是写着这个叫法的一句正文，逐字照抄。
这一章里其实没有这个人，说话做事的是别人，called 和 quote 就都留空：他名下的记录会整个删掉，不必再逐条挑出来。
返回的 JSON 里多一项："who":[{{"name":"上面的名字","called":"正文的叫法，或者留空","quote":"正文连续原句，或者留空"}}]"""


@dataclass(frozen=True)
class Line:
    """One thing the extraction claims, and where in the result it stands."""

    label: str
    text: str
    box: Any
    key: Any
    entry: dict[str, Any] | None = None
    owner: list[Any] | None = None


# Part of the result, how its lines are called, and the fields that are read;
# with the first field an entry stands or falls.
_ENTRIES: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    ("facts", "事实", (("text", ""),)),
    ("timeline", "经过", (("event", ""), ("time", "·上一条是什么时候"))),
    ("relationship_updates", "{left}和{right}", (("state", ""), ("knowledge_gap", "·各自不知道"))),
    ("item_updates", "东西·{item}", (
        ("note", "·变化"), ("state", "·状态"), ("holder", "·在谁手里"), ("place", "·放在哪"), ("access", "·再拿到它要先"),
    )),
    ("injury_updates", "{character}的伤", (("injury", ""),)),
    ("matters", "没办完的事·{who}", (("what", ""), ("progress", "·办到哪一步"), ("due", "·哪天到期"))),
    ("plot_threads", "线索·{title}", (("latest", ""), ("payoff", "·答案"))),
    ("minor_people", "配角·{name}", (("did", "·本章做了"), ("who", "·是谁"), ("look", "·长相"))),
)
_PERSON = (("state", "现状"), ("location", "在哪"), ("items", "身上的东西"), ("goal", "目标"), ("appearance_state", "外观"))
# Where a person can be the one an entry is about.
_OWNERS = (("character_updates", ("name",)), ("relationship_updates", ("left", "right")), ("injury_updates", ("character",)), ("matters", ("who",)))


def _entries(box: Any, key: str) -> list[dict[str, Any]]:
    value = box.get(key) if isinstance(box, dict) else None
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def ledger_lines(result: dict[str, Any], unnamed: set[str] = frozenset()) -> list[Line]:
    """Everything the extraction is about to store, one claim a line.

    ``unnamed`` are the people whose name the chapter never writes: what an
    extraction books under it was usually done by somebody else.
    """
    lines: list[Line] = []

    def add(label: str, box: Any, key: Any, entry: dict[str, Any] | None = None, owner: list[Any] | None = None) -> None:
        if text := " ".join(str(box[key] or "").split()):
            lines.append(Line(label, text, box, key, entry, owner))

    settlement = result.get("scene_settlement") if isinstance(result.get("scene_settlement"), dict) else {}
    if "summary" in result:
        add("本章摘要", result, "summary")
    changes = settlement.get("irreversible_changes")
    for position in range(len(changes) if isinstance(changes, list) else 0):
        add("本章改变了", changes, position)
    if "closing_state" in settlement:
        add("章末", settlement, "closing_state")
    for entry in _entries(result, "character_updates"):
        name = str(entry.get("name", "") or "")
        name += "（正文没有写到这个名字）" if name in unnamed else ""
        for key, word in _PERSON:
            if key in entry:
                add(f"{name}·{word}", entry, key, entry)
        for gain in _entries(entry, "knowledge_gains"):
            add(f"{name}·新知道", gain, "text", gain, entry["knowledge_gains"])
    for part, label, fields in _ENTRIES:
        for entry in _entries(result, part):
            called = re.sub(r"\{(\w+)\}", lambda match, entry=entry: str(entry.get(match[1], "") or "").strip(), label).strip("·")
            for position, (key, word) in enumerate(fields):
                if key in entry:
                    add(called + word, entry, key, entry, None if position else result[part])
            effects = entry.get("effects")
            for place in range(len(effects) if part == "timeline" and isinstance(effects, list) else 0):
                add(called + "·结果", effects, place)
    return lines


def _whole_number(value: Any) -> int:
    match = re.search(r"\d+", str(value if value is not None else ""))
    return int(match.group()) if match else 0


def _quoted(content: str, value: Any) -> str:
    """The sentence of the chapter meant by ``value``; empty when it has none like it."""
    written = str(value or "").strip()
    found = verify_quote(content, written, QUOTE_MATCH, aside=True) if len(written) >= MIN_QUOTE else {}
    return str(found.get("quote", "")) if found.get("verified") else ""


def _share(text: str, told: str, names: Iterable[str]) -> float:
    """How much of ``text`` stands in ``told``; who is meant may stand elsewhere."""
    for name in sorted(names, key=len, reverse=True):
        text = text.replace(name, "")
    words, told = _WORDS.sub("", text), _WORDS.sub("", told)
    pairs = {words[place:place + 2] for place in range(len(words) - 1)}
    return sum(pair in told for pair in pairs) / len(pairs) if pairs else 1.0


def _says(quote: str, text: str, names: Iterable[str]) -> bool:
    """Whether ``quote`` alone carries ``text``."""
    return _share(text, quote, names) >= FROM_QUOTE


def _absent(answer: dict[str, Any], unnamed: set[str], others: set[str]) -> set[str]:
    """Of the people the chapter does not name, those the second reading did not find in it under another name."""
    looked_for = {str(item.get("name", "") or "").strip(): str(item.get("called", "") or "").strip() for item in _entries(answer, "who")}
    return {name for name, called in looked_for.items() if name in unnamed and (not called or called in others)}


def _forget(result: dict[str, Any], absent: set[str]) -> list[str]:
    """Take out what was booked under people who are not in the chapter."""
    gone = []
    for part, fields in _OWNERS:
        entries = _entries(result, part)
        kept = [item for item in entries if not absent & {str(item.get(field, "") or "").strip() for field in fields}]
        if len(kept) < len(entries):
            gone += [f"{'和'.join(str(item.get(field, '')) for field in fields)}：正文里没有这个人" for item in entries if item not in kept]
            result[part] = kept
    for event in _entries(result, "timeline"):
        if isinstance(event.get("participants"), list):
            event["participants"] = [name for name in event["participants"] if name not in absent]
    return gone


def _added_facts(result: dict[str, Any], answer: dict[str, Any], content: str, names: set[str]) -> list[str]:
    facts = result.get("facts")
    if not isinstance(facts, list):
        return []
    known = {str(item.get("text", "") or "").strip() for item in facts if isinstance(item, dict)}
    added = []
    for item in _entries(answer, "missing")[:MAX_MISSING]:
        text, quote = str(item.get("text", "") or "").strip()[:SHORT], _quoted(content, item.get("quote"))
        tags = [str(tag).strip() for tag in item.get("tags") or [] if str(tag or "").strip()] if isinstance(item.get("tags"), list) else []
        if len(text) < MIN_QUOTE or text in known or not quote or not _says(quote, text, {*names, *tags}):
            continue
        facts.append({
            "text": text, "tags": tags[:6], "importance": 4,
            "confidence": "confirmed", "visibility": str(item.get("visibility") or "private"), "evidence": quote,
        })
        added.append(text)
    return added


def _corrected(line: Line, now: Any) -> str:
    """The new text of a line, without the label in front of it; empty for a thing nobody holds any more."""
    text = " ".join(str(now or "").split())
    for label in (line.label, line.label.rpartition("·")[2]):
        text = text.removeprefix(f"{label}：")
    return "" if line.key == "holder" and (len(text) > LONGEST_NAME or _NOBODY.search(text)) else text


def _put_in_place(text: str, now: str, why: str, names: Iterable[str]) -> str:
    """The whole account with the corrected part in it, when only that part was written anew.

    Asked for the corrected summary, a checker that found one scene wrong wrote
    down that scene: how the lead woke and what he found on himself were gone
    from the book's memory, though nobody had anything against them.
    """
    told = _SENTENCE.findall(text)
    if len(told) < SENTENCES or len(now) >= WHOLE * len(text):
        return now
    shares = [_share(sentence, now, names) for sentence in told]
    if not any(shares):
        return now
    again = [place for place, share in enumerate(shares) if share >= RETOLD] or [shares.index(max(shares))]
    stay = {place for place, sentence in enumerate(told) if place not in again and _share(sentence, why, names) < SPOKEN_OF}
    part = now if now[-1] in "。！？”’」』" else f"{now}。"
    return "".join(part if place == again[0] else sentence for place, sentence in enumerate(told) if place in stay or place == again[0])


def apply_check(
    result: dict[str, Any], lines: list[Line], answer: dict[str, Any], content: str,
    *, unnamed: set[str] = frozenset(), names: set[str] = frozenset(),
) -> dict[str, list[str]]:
    """Correct ``result`` in place; the lines it changed, took out and added."""
    fixed, dropped = [], []
    names = {*names, *(str(item.get("name", "") or "") for item in _entries(result, "minor_people"))} - {""}
    absent = _absent(answer, unnamed, names - unnamed)
    emptied: list[Line] = []
    seen: set[int] = set()
    for item in _entries(answer, "wrong")[:MAX_WRONG]:
        number = _whole_number(item.get("n"))
        quote = _quoted(content, item.get("quote"))
        if not quote or number in seen or not 1 <= number <= len(lines):
            continue
        seen.add(number)
        line = lines[number - 1]
        if now := _corrected(line, item.get("now")):
            now = _put_in_place(line.text, now, str(item.get("why", "") or ""), names)
        if (
            now == line.text or len(now) > max(SHORT, MAX_GROWTH * len(line.text))
            or any(line.label.startswith(name) for name in absent)
        ):
            continue
        if now:
            line.box[line.key] = now
            if line.entry is not None:
                line.entry["evidence"] = quote
            fixed.append(f"{line.label}：{line.text} 改为 {now}")
        elif line.key != "summary":
            emptied.append(line)
            dropped.append(f"{line.label}：{line.text}")
    for line in emptied:
        if line.owner is not None:
            line.owner[:] = [item for item in line.owner if item is not line.entry]
        elif isinstance(line.box, dict):
            line.box[line.key] = ""
    # Lists of plain sentences last: their places must not move while others are looked up.
    for box in {id(line.box): line.box for line in emptied if isinstance(line.box, list)}.values():
        gone = {line.key for line in emptied if line.box is box}
        box[:] = [value for place, value in enumerate(box) if place not in gone]
    dropped += _forget(result, absent) if absent else []
    return {"fixed": fixed, "dropped": dropped, "added": _added_facts(result, answer, content, names)}


def _compared(lines: list[Line], content: str) -> str:
    """Lines that call something the first of its kind, or a change, where the chapter does not.

    “六月初三起改用线香”: he had burnt them since the middle of the month before.
    The next chapter had it said aloud, and the reader who knew better was told
    that the notes say so.
    """
    found = [(number, word) for number, line in enumerate(lines, start=1) for word in _COMPARES.findall(line.text) if word not in content]
    if not found:
        return ""
    return COMPARED_TASK.format(
        numbers="、".join(dict.fromkeys(str(number) for number, _word in found)),
        words="".join(f"“{word}”" for word in dict.fromkeys(word for _number, word in found)),
    )


def _validate(answer: dict[str, Any]) -> None:
    if not isinstance(answer.get("wrong"), list):
        raise ValueError("字段 wrong 必须是数组")


async def check_memory(
    project: dict[str, Any],
    content: str,
    shared_context: str,
    result: dict[str, Any],
    *,
    completion: StructuredCompletion,
    settings: dict[str, Any] | None = None,
    deadline: float | None = None,
) -> dict[str, Any]:
    """Correct an extraction in place and return it, with what was changed under ``memory_check``.

    ``shared_context`` is the message every stage began with: the protocol,
    the plan and the chapter.
    """
    unnamed = {
        str(item.get("name", "")) for item in project.get("characters", []) or []
        if isinstance(item, dict) and not named_in(item, content)
    }
    lines = ledger_lines(result, unnamed)
    deadline = memory_deadline() if deadline is None else deadline
    left = None if deadline is None else deadline - time.monotonic()
    if not lines or (left is not None and left < MIN_SECONDS):
        return result
    written = "\n".join(f"{number}. {line.label}：{line.text}" for number, line in enumerate(lines, start=1))
    booked = [name for item in _entries(result, "character_updates") if (name := str(item.get("name", "") or "")) in unnamed]
    task = "\n".join(part for part in (
        MEMORY_CHECK_TASK.format(missing=MAX_MISSING), WHO_TASK.format(names="、".join(booked)) if booked else "", _compared(lines, content),
    ) if part)
    try:
        answer, _ = await asyncio.wait_for(
            completion(
                project.get("settings", {}) if settings is None else settings,
                [
                    {"role": "system", "content": MEMORY_STAGE_SYSTEM_PROMPT},
                    # The plan says what was meant to happen; next to it a line taken from it looks right.
                    {"role": "user", "content": _PLAN_LINE.sub("", shared_context)},
                    {"role": "user", "content": f"{task}\n【已经记下的内容】\n{written}"},
                ],
                temperature=0.1,
                max_tokens=1600,
                timeout_seconds=180.0 if left is None else min(180.0, left),
                validate=_validate,
                token_ceiling=2400,
                workload="extraction",
                schema=MEMORY_CHECK_SCHEMA,
                think=CHECK,
                think_tokens=THINK_TOKENS,
            ),
            left,
        )
    except Exception as exc:  # noqa: BLE001 - without a second reading the first one stands
        if not recoverable_model_error(exc):
            raise
        return result
    result["memory_check"] = apply_check(result, lines, answer, content, unnamed=unnamed, names=cast_names(project))
    return result


def check_summary(result: dict[str, Any]) -> str:
    """``改正 2 条、删去 1 条``; empty when nothing was wrong."""
    report = result.get("memory_check") if isinstance(result.get("memory_check"), dict) else {}
    counts = (("改正", "fixed"), ("删去", "dropped"), ("补记", "added"))
    return "、".join(f"{word} {len(report[key])} 条" for word, key in counts if report.get(key))
