"""One question of the book that is kept twice, under two names.

另外半块潮牌在谁手里 and 半块“宇十七”木潮牌的来历与另半块下落 share too few
characters for the program to see that they are one.  Each takes a place on the
list every chapter is given, and the lists are short: with six such copies the
last three chapters of a book were no longer told of the debt, nor of the roll
nobody had opened.

Which questions are near each other the program can tell, so it picks the pairs.
Asked which earlier one a question repeats, the model named others every time;
asked what one still lacks once the other is answered, it copied the question
out.  So it writes down what the reader waits for in either and picks one of
three words, three times over where that costs no time, and two of the three
have to agree.  Nothing gets lost in a fold: what the copy wanted answered goes
along with it.  What the author asked is never folded away.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable
from functools import partial
from itertools import combinations
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.together import all_answers, is_roomy
from app.story.cast import names_of
from app.story.memory import normalize_thread_status
from app.story.thread_ledger import fold_thread, lasting_title, open_threads

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

ONE, NEXT, TWO = "一件事", "一前一后", "两件事"
MOST_ROWS, MOST_PAIRS, MOST_KEPT = 40, 12, 300
# So much of one question stands in the other: worth asking about.
NEAR = 0.15
# So much, and it wants nothing else.
WANTS_THE_SAME = 0.8
READINGS = 3
_SAYS_NOTHING = re.compile(r"为何|为什么|回答|是否|如何|会不会|什么|怎么|究竟|到底|\W+")
_TEXT, _NUMBER = {"type": "string"}, {"type": "integer"}
SAME_SCHEMA = object_schema({"pairs": {"type": "array", "items": object_schema(
    {"pair": _NUMBER, "first": _TEXT, "second": _TEXT, "kind": {"type": "string", "enum": [ONE, NEXT, TWO]}}, ["pair", "first", "second", "kind"],
)}}, ["pairs"])
_SYSTEM = "你是长篇小说的连续性编辑，管着一本书里所有还没有答案的问题。只依据给出的文字判断，只输出严格 JSON。"

SAME_TASK = """下面每一对是同一本书里记着的两个问题，都还没有答案。一件事换了个说法，有时会被记成两条。{names}
{pairs}

一对一对看。先写 first、second：甲、乙两问，读者往后读，各在等哪一样东西，各写 8 到 25 字。再从三个里选一个写进 kind：
- “{one}”：等的是同一样东西，或者一问只是另一问里的一部分。把其中一问答清楚，另一问也就跟着清楚了；
- “{next}”：等的是两样，一样有了结果，才轮得到另一样；
- “{two}”：人一样、东西一样、前后有牵连，等的却是两个答案。
每一对都要答。只返回 JSON：{{"pairs":[{{"pair":1,"first":"","second":"","kind":"{two}"}}]}}"""


def _asks(thread: dict[str, Any]) -> str:
    title, payoff = (str(thread.get(key) or "").strip() for key in ("title", "expected_payoff"))
    latest = str(thread.get("latest") or "").strip()[:90]
    return title + (f"（要答上：{payoff[:80]}）" if payoff and payoff != title else "") + (f"（写到：{latest}）" if latest else "")


def _words(text: str, names: Iterable[str]) -> set[str]:
    """What it is about, without the people who are in every question of the book."""
    for name in names:
        text = text.replace(name, " ")
    return {part[at:at + 2] for part in _SAYS_NOTHING.split(text) for at in range(len(part) - 1)}


def _share(one: set[str], other: set[str]) -> float:
    return len(one & other) / min(len(one), len(other)) if one and other else 0.0


def _near(threads: list[dict[str, Any]], names: list[str]) -> list[tuple[int, int]]:
    """Places of the questions that may be one, the nearest first."""
    asked = [_words(f"{thread.get('title') or ''}。{thread.get('expected_payoff') or ''}", names) for thread in threads]
    told = [asked[place] | _words(str(thread.get("latest") or ""), names) for place, thread in enumerate(threads)]
    near = {
        pair: max(_share(asked[pair[0]], asked[pair[1]]), _share(told[pair[0]], told[pair[1]])) for pair in combinations(range(len(threads)), 2)
        if any(threads[place].get("source") != "author" for place in pair)
    }
    return sorted((pair for pair, share in near.items() if share >= NEAR), key=lambda pair: -near[pair])


def _wanted(kept: dict[str, Any], gone: dict[str, Any], names: list[str]) -> str:
    """What is to be answered now that both are one."""
    first, second = (str(item.get("expected_payoff") or item.get("title") or "").strip().rstrip("。；？") for item in (kept, gone))
    if _share(_words(first, names), _words(second, names)) >= WANTS_THE_SAME:
        return max(first, second, key=len)
    return "；".join(part for part in (first, second) if part)[:400]


async def _reading(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]], known_as: str, completion: Completion, settings: dict[str, Any]
) -> dict[int, str]:
    """``{pair: one of the three words}``; nothing where no answer came."""
    def validate(answer: dict[str, Any]) -> None:
        named = {row.get("pair") for row in answer.get("pairs") or [] if isinstance(row, dict) and row.get("kind") in (ONE, NEXT, TWO)}
        if missing := [number for number in range(1, len(pairs) + 1) if number not in named]:
            raise ValueError(f"第 {'、'.join(map(str, missing))} 对没有答")

    listed = "\n".join(f"第 {number} 对\n甲：{_asks(first)}\n乙：{_asks(second)}" for number, (first, second) in enumerate(pairs, start=1))
    try:
        answer, _warnings = await completion(
            settings, [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": SAME_TASK.format(
                names=known_as, pairs=listed, one=ONE, next=NEXT, two=TWO,
            )}],
            temperature=0.3, max_tokens=300 + 130 * len(pairs), timeout_seconds=120, workload="extraction", schema=SAME_SCHEMA, validate=validate,
        )
    except Exception:  # noqa: BLE001 - the others may have answered, and a question kept twice is no fault
        return {}
    return {row["pair"]: row["kind"] for row in answer.get("pairs") or [] if isinstance(row, dict) and isinstance(row.get("pair"), int)}


async def fold_same_questions(project: dict[str, Any], completion: Completion) -> list[tuple[str, str]]:
    """Make one row of every question that is kept twice, in place; ``[(title that went, title that stayed)]``."""
    memory, settings = project.get("memory", {}), project.get("settings", {})
    threads = sorted(open_threads(memory.get("plot_threads", [])), key=lambda item: int(item.get("created_chapter_number", 0) or 0))[-MOST_ROWS:]
    called = [names_of(item) for item in project.get("characters") or [] if isinstance(item, dict)]
    names = sorted({name for row in called for name in row if name}, key=len, reverse=True)
    apart = {tuple(pair) for pair in memory.get("questions_told_apart") or [] if isinstance(pair, (list, tuple))}
    pairs = [
        (threads[one], threads[other]) for one, other in _near(threads, names)
        if (threads[one].get("id"), threads[other].get("id")) not in apart
    ][:MOST_PAIRS]
    if not pairs:
        return []
    text = "".join(_asks(thread) for pair in pairs for thread in pair)
    known_as = "".join(f"{'、'.join(row)}是同一个人。" for row in called if sum(name in text for name in row) > 1)
    count = READINGS if is_roomy(settings) else 1
    readings = await all_answers(settings, [partial(_reading, pairs, known_as, completion, settings)] * count)
    folded: list[tuple[str, str]] = []
    for number, (kept, gone) in enumerate(pairs, start=1):
        said = Counter(reading[number] for reading in readings if number in reading)
        if said[ONE] <= count // 2:
            if said.total() > count // 2:
                apart.add((kept.get("id"), gone.get("id")))
            continue
        kept, gone = (gone, kept) if gone.get("source") == "author" else (kept, gone)
        while kept.get("merged_into"):
            kept = next(item for item in threads if item.get("id") == kept["merged_into"])
        if kept is gone or normalize_thread_status(gone.get("status")) == "closed":
            continue
        wanted = _wanted(kept, gone, names)
        fold_thread(kept, gone)
        kept.update({"expected_payoff": wanted, **({} if kept.get("source") == "author" else {"title": lasting_title(str(kept.get("title", "")))})})
        folded.append((str(gone.get("title", "")), str(kept.get("title", ""))))
    memory["questions_told_apart"] = [list(pair) for pair in sorted(apart, key=str)][-MOST_KEPT:]
    return folded
