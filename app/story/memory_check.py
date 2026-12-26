"""A second reading of what the extraction of a chapter wrote into the ledgers.

The stages fill them quickly, one small call each and without thinking.  A
wrong line there costs more than a wrong sentence on the page: the next plan
is corrected until it agrees with the line, and every later chapter repeats
it.  Four registers went back on the shelf, the ledger had all six carried
off, and the next chapter was written around an empty shelf.

One more call reads every line next to the chapter and names the wrong ones.
A line is changed only for a sentence of the chapter that shows it, so a
checker that misreads leaves the ledgers as they are.  When the call fails or
there is no time for it, the extraction stands as it was.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from typing import Any

from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.story.cast import named_in
from app.story.evidence import verify_quote
from app.story.memory_extraction import MEMORY_STAGE_SYSTEM_PROMPT, StructuredCompletion, memory_deadline

QUOTE_MATCH = 0.85
MIN_QUOTE = 6
MAX_WRONG = 12
MAX_MISSING = 2
# A correction says the same thing rightly; it is no place for a longer one.
MAX_GROWTH = 2
SHORT = 80
THINK_TOKENS = 12000
# Reasoning over a whole chapter does not fit into less.
MIN_SECONDS = 60.0

_TEXT = {"type": "string"}
MEMORY_CHECK_SCHEMA = object_schema({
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
})

MEMORY_CHECK_TASK = """【当前阶段：核对已经记下的内容】
下面带编号的，是刚才从这一章“本章正文”里记下来的内容。它们会一直留到全书写完，后面每一章都照着写，所以记错一条比漏一条更糟。
逐条回到“本章正文”去对，把记错的挑出来：
1. 记错了人：甲说的话、做的事、得知的消息记到了乙头上；本章没有露面的人却被记上一笔，这时他名下的每一条都要挑出来。
2. 记错了东西：一部分记成全部，归还的记成拿走，拿走的记成还在；在谁手里、放在哪里、一共几件，和正文章末的情形不一样。
3. 记错了数目、日子、第几夜、时辰、先后、左右。
4. 把打算、猜测、问话、谎话记成已经发生的事，把没有做成的记成做成了。
5. 两条记录互相打架：回到正文看哪一条对，错的那条算记错。
下面这些不算记错：只是说法不同；写得不全；正文没有提到、但和正文也不冲突的旧情况。“审校确认本章写错的地方”已经给出正确说法的，以正确说法为准。
每挑出一条写四样：n 是编号；why 说明错在哪，不超过 40 字；quote 是最能说明它记错的一句正文，逐字照抄 8 到 60 字；now 是照正文改好的这一条，只写冒号后面的内容，只改错的地方，长短和原来差不多；这一条整个不成立、没有可以改成的说法，now 就留空，它会被删掉。
missing 是上面一条也没有记、以后写反了就会穿帮的事，最多 {missing} 条：东西换了人或换了地方、说定的日子和数目、谁是什么身份、谁答应了谁什么。没有就返回空数组，不要拿场面、心情和猜测来凑数。
只返回严格 JSON：
{{"wrong":[{{"n":1,"why":"错在哪","quote":"正文连续原句","now":"改好的内容，或者留空"}}],"missing":[{{"text":"一件事，不超过45字","tags":["人物或地点"],"visibility":"objective/private/rumor","quote":"正文连续原句"}}]}}"""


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
        name += "（正文没有写到这个名字，先看清说话做事的是谁）" if name in unnamed else ""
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
    found = verify_quote(content, written, QUOTE_MATCH) if len(written) >= MIN_QUOTE else {}
    return str(found.get("quote", "")) if found.get("verified") else ""


def _added_facts(result: dict[str, Any], answer: dict[str, Any], content: str) -> list[str]:
    facts = result.get("facts")
    if not isinstance(facts, list):
        return []
    known = {str(item.get("text", "") or "").strip() for item in facts if isinstance(item, dict)}
    added = []
    for item in _entries(answer, "missing")[:MAX_MISSING]:
        text, quote = str(item.get("text", "") or "").strip()[:SHORT], _quoted(content, item.get("quote"))
        if len(text) < MIN_QUOTE or text in known or not quote:
            continue
        tags = item.get("tags") if isinstance(item.get("tags"), list) else []
        facts.append({
            "text": text, "tags": [str(tag).strip() for tag in tags if str(tag or "").strip()][:6], "importance": 4,
            "confidence": "confirmed", "visibility": str(item.get("visibility") or "private"), "evidence": quote,
        })
        added.append(text)
    return added


def apply_check(result: dict[str, Any], lines: list[Line], answer: dict[str, Any], content: str) -> dict[str, list[str]]:
    """Correct ``result`` in place; the lines it changed, took out and added."""
    fixed, dropped = [], []
    emptied: list[Line] = []
    seen: set[int] = set()
    for item in _entries(answer, "wrong")[:MAX_WRONG]:
        number = _whole_number(item.get("n"))
        quote = _quoted(content, item.get("quote"))
        if not quote or number in seen or not 1 <= number <= len(lines):
            continue
        seen.add(number)
        line = lines[number - 1]
        now = " ".join(str(item.get("now", "") or "").split())
        if now == line.text or len(now) > max(SHORT, MAX_GROWTH * len(line.text)):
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
    return {"fixed": fixed, "dropped": dropped, "added": _added_facts(result, answer, content)}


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

    ``shared_context`` is the message every stage began with, so that an
    endpoint reads the chapter from its cache.
    """
    lines = ledger_lines(result, {
        str(item.get("name", "")) for item in project.get("characters", []) or []
        if isinstance(item, dict) and not named_in(item, content)
    })
    deadline = memory_deadline() if deadline is None else deadline
    left = None if deadline is None else deadline - time.monotonic()
    if not lines or (left is not None and left < MIN_SECONDS):
        return result
    written = "\n".join(f"{number}. {line.label}：{line.text}" for number, line in enumerate(lines, start=1))
    try:
        answer, _ = await asyncio.wait_for(
            completion(
                project.get("settings", {}) if settings is None else settings,
                [
                    {"role": "system", "content": MEMORY_STAGE_SYSTEM_PROMPT},
                    {"role": "user", "content": shared_context},
                    {"role": "user", "content": f"{MEMORY_CHECK_TASK.format(missing=MAX_MISSING)}\n【已经记下的内容】\n{written}"},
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
    result["memory_check"] = apply_check(result, lines, answer, content)
    return result


def check_summary(result: dict[str, Any]) -> str:
    """``改正 2 条、删去 1 条``; empty when nothing was wrong."""
    report = result.get("memory_check") if isinstance(result.get("memory_check"), dict) else {}
    counts = (("改正", "fixed"), ("删去", "dropped"), ("补记", "added"))
    return "、".join(f"{word} {len(report[key])} 条" for word, key in counts if report.get(key))
