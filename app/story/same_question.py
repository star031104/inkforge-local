"""One question of the book that is kept twice, under two names.

另外半块潮牌在谁手里 and 半块“宇十七”木潮牌的来历与另半块下落 share too few
characters for the program to see that they are one.  Each takes a place on the
list every chapter is given, and the lists are short: with six such copies the
last three chapters of a book were no longer told of the debt, nor of the roll
nobody had opened.

So the open questions are laid side by side, and of each it is asked which
earlier one it repeats.  Whatever speaks of the same people looks the same at
first sight, and a question folded away by mistake is never answered.  Every
pair named is therefore put once more: with the one answered, what is still
missing for the other.  Only where that is nothing do the two become one.
What the author asked is never folded away.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.story.memory import normalize_thread_status
from app.story.thread_ledger import fold_thread, open_threads

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

MOST_ROWS, MOST_PAIRS = 40, 12
_TEXT, _NUMBER = {"type": "string"}, {"type": "integer"}
SAME_SCHEMA = object_schema({"rows": {"type": "array", "items": object_schema({"n": _NUMBER, "same": _NUMBER}, ["n", "same"])}}, ["rows"])
LEFT_SCHEMA = object_schema(
    {"pairs": {"type": "array", "items": object_schema({"pair": _NUMBER, "second_lacks": _TEXT, "first_lacks": _TEXT}, ["pair", "second_lacks", "first_lacks"])}},
    ["pairs"],
)
NOTHING = "不缺"
_LACKS_NOTHING = re.compile(r"(?:一样也|都)?不缺了?|没有|无")
_SYSTEM = "你是长篇小说的连续性编辑，管着一本书里所有还没有答案的问题。只依据给出的文字判断，只输出严格 JSON。"

SAME_TASK = """下面是这本书记着的、还没有答案的问题，先记的在前，编了号：
{rows}

同一件事换了个说法，有时会记成两条。要看的是第 {numbers} 条，一条一条看：它问的，和另外哪一条是不是同一件事？
那一条有了答案，这一条也就跟着有了答案，才算同一件事。人一样、东西一样、前后有牵连，各要各的答案，不算。
要看的每一条都写一行：n 是它的号，same 是那一条的号，没有就写 0。
只返回 JSON：{{"rows":[{{"n":2,"same":0}}]}}"""

LEFT_TASK = """下面每一对是同一本书里记着的两个问题，也许是一件事记了两遍：
{pairs}

每一对写两样：
- second_lacks：读者只知道了甲的答案，乙问的还有哪一样他不知道；一样也不缺，只写“{nothing}”两个字；
- first_lacks：反过来，读者只知道了乙的答案，甲问的还有哪一样他不知道；一样也不缺，只写“{nothing}”两个字。
每一样不超过 30 字。
只返回 JSON：{{"pairs":[{{"pair":1,"second_lacks":"","first_lacks":""}}]}}"""


def _asks(thread: dict[str, Any]) -> str:
    title, payoff = (str(thread.get(key) or "").strip() for key in ("title", "expected_payoff"))
    latest = str(thread.get("latest") or "").strip()[:90]
    return title + (f"（要答上：{payoff[:80]}）" if payoff and payoff != title else "") + (f"（写到：{latest}）" if latest else "")


async def _pairs(
    threads: list[dict[str, Any]], numbers: list[int], completion: Completion, settings: dict[str, Any]
) -> list[tuple[int, int]]:
    """``(earlier, later)`` places of the questions that seem to be one; ``numbers`` are the ones not looked at before."""
    def validate(answer: dict[str, Any]) -> None:
        named = {row.get("n") for row in answer.get("rows") or [] if isinstance(row, dict)}
        if missing := [number for number in numbers if number not in named]:
            raise ValueError(f"第 {'、'.join(map(str, missing[:8]))} 条没有写")

    listed = "\n".join(f"{number}. {_asks(thread)}" for number, thread in enumerate(threads, start=1))
    answer, _warnings = await completion(
        settings, [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": SAME_TASK.format(rows=listed, numbers="、".join(map(str, numbers)))},
        ],
        temperature=0.1, max_tokens=1400, timeout_seconds=120, workload="extraction", schema=SAME_SCHEMA, validate=validate,
    )
    found = {
        tuple(sorted((row["n"], row["same"]))) for row in answer.get("rows") or []
        if isinstance(row, dict) and row.get("n") in numbers and row.get("same") in range(1, len(threads) + 1) and row["same"] != row["n"]
    }
    # What the author asked stays as he asked it, even next to another question of his.
    return [(first - 1, second - 1) for first, second in sorted(found) if threads[second - 1].get("source") != "author"][:MOST_PAIRS]


async def _left(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]], completion: Completion, settings: dict[str, Any]
) -> dict[int, tuple[str, str]]:
    """``{pair: (what the second still lacks, what the first still lacks)}``."""
    def validate(answer: dict[str, Any]) -> None:
        named = {row.get("pair") for row in answer.get("pairs") or [] if isinstance(row, dict)}
        if missing := [number for number in range(1, len(pairs) + 1) if number not in named]:
            raise ValueError(f"第 {'、'.join(map(str, missing))} 对没有写")

    listed = "\n".join(f"第 {number} 对\n甲：{_asks(first)}\n乙：{_asks(second)}" for number, (first, second) in enumerate(pairs, start=1))
    answer, _warnings = await completion(
        settings, [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": LEFT_TASK.format(pairs=listed, nothing=NOTHING)}],
        temperature=0.1, max_tokens=1400, timeout_seconds=120, workload="extraction", schema=LEFT_SCHEMA, validate=validate,
    )
    return {
        row["pair"]: tuple(str(row.get(key) or "").strip().strip("。") for key in ("second_lacks", "first_lacks"))
        for row in answer.get("pairs") or [] if isinstance(row, dict)
    }


async def fold_same_questions(project: dict[str, Any], completion: Completion) -> list[tuple[str, str]]:
    """Make one row of every question that is kept twice, in place; ``[(title that went, title that stayed)]``."""
    memory = project.get("memory", {})
    threads = sorted(open_threads(memory.get("plot_threads", [])), key=lambda item: int(item.get("created_chapter_number", 0) or 0))[-MOST_ROWS:]
    compared = set(memory.get("questions_compared") or [])
    numbers = [number for number, thread in enumerate(threads, start=1) if thread.get("id") not in compared and thread.get("source") != "author"]
    if len(threads) < 2 or not numbers:
        return []
    settings, folded = project.get("settings", {}), []
    pairs = await _pairs(threads, numbers, completion, settings)
    left = await _left([(threads[first], threads[second]) for first, second in pairs], completion, settings) if pairs else {}
    for number, (first, second) in enumerate(pairs, start=1):
        second_lacks, first_lacks = left.get(number, ("", ""))
        contained = [bool(_LACKS_NOTHING.fullmatch(lacks)) for lacks in (second_lacks, first_lacks)]
        kept, gone = threads[first], threads[second]
        while kept.get("merged_into"):
            kept = next(item for item in threads if item.get("id") == kept["merged_into"])
        if not any(contained) or kept is gone or normalize_thread_status(gone.get("status")) == "closed":
            continue
        fold_thread(kept, gone)
        if second_lacks and not contained[0]:
            # The later one asked for more: that is still to be answered.
            kept["expected_payoff"] = f"{str(kept.get('expected_payoff') or kept.get('title') or '').rstrip('。')}；{second_lacks}"[:400]
        folded.append((str(gone.get("title", "")), str(kept.get("title", ""))))
    memory["questions_compared"] = [thread.get("id") for thread in open_threads(threads)]
    return folded
