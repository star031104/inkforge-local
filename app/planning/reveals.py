"""When each mystery is answered, and whether a plan gives the answer away too soon.

The bible settles every answer before the first chapter, so that clues point
somewhere.  A volume planned with the answer in sight tends to spend it at
once: the first volume names the culprit the last one was built around.  Each
answer therefore carries the chapter that reveals it, and code compares plans
written before that chapter with the answer.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.planning.validation import _chinese_bigrams, character_name_bigrams
from app.story.core_facts import CHOICE
from app.story.focus import chinese_number

# Words of the answer that neither the author nor the question already gave.
LEAK_HITS = 5
MIN_ANSWER_WORDS = 12
_CHAPTER = re.compile(r"第\s*(\d+|[零一二两三四五六七八九十百]+)\s*章")
_FRACTION = re.compile(r"([一二两三四五六七八九])分之([一二两三四五六七八九])")
_TENTHS = re.compile(r"([一二两三四五六七八九])成(?!为|了|年|长)")
_SENTENCE = re.compile(r"[^。；！？\n]+")


def reveal_chapter(answer: dict[str, Any], total: int) -> int:
    """The chapter that answers a mystery; the last one when nothing is said."""
    number = int(answer.get("reveal_chapter") or 0)
    text = str(answer.get("reveal", ""))
    if not number and (match := _CHAPTER.search(text)):
        number = chinese_number(match.group(1))
    if not number and (match := _FRACTION.search(text)):
        lower, upper = chinese_number(match.group(1)), chinese_number(match.group(2))
        number = round(total * upper / lower) if upper < lower else 0
    if not number and (match := _TENTHS.search(text)):
        number = round(total * chinese_number(match.group(1)) / 10)
    return min(total, number) if number > 0 else total


def split_answers(
    answers: Any, start: int, end: int, total: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Mysteries of chapters ``start``-``end`` as ``(answered here, kept, answered before)``."""
    due: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    told: list[dict[str, Any]] = []
    for item in answers if isinstance(answers, list) else []:
        if isinstance(item, dict) and item.get("question") and item.get("truth"):
            chapter = reveal_chapter(item, total)
            (told if chapter < start else due if chapter <= end else kept).append({**item, "reveal_chapter": chapter})
    return due, kept, told


def reasons_in(text: Any, reasons: Any) -> list[str]:
    """``韩敬斋：为的是修塘的银子……`` for everybody the text names, out of the reasons that stand in the bible."""
    rows = [str(line).strip() for line in reasons if str(line or "").strip()] if isinstance(reasons, list) else []
    return [line for line in rows if line.split("：")[0] in str(text or "")]


def schedule_text(answers: Any, start: int, end: int, total: int, reasons: Any = None) -> str:
    """Which mysteries this volume answers and which it may only hint at; with an answer goes why it was done."""
    due, kept, told = split_answers(answers, start, end, total)
    lines = [f"- 本卷揭开（约第 {item['reveal_chapter']} 章）：{item['question']}答案：{item['truth']}" for item in due]
    lines += [
        f"- 做这件事的人的缘故（揭开时让读者听见他自己的道理，不写成单为害人）：{line}"
        for line in reasons_in("".join(item["truth"] for item in due), reasons)
    ]
    lines += [
        f"- 本卷不得揭开，只能留线索（第 {item['reveal_chapter']} 章才揭开）：{item['question']}"
        f"（答案只给你看，不得写进任何字段：{item['truth']}）"
        for item in kept
    ]
    lines += [f"- 前面已经揭开，不能再揭一次：{item['question']}" for item in told]
    return "\n".join(lines) or "没有单独列出的谜团。"


def reveal_duty(question: str) -> str:
    """How a beat says that its chapter answers a mystery."""
    return f"揭开谜团“{question}”"


def settle_reveals(answers: Any, beats: list[dict[str, Any]]) -> None:
    """Give each answer the chapter whose beat reveals it, and what happens there.

    Writer, critics and later volumes go by both; the bible's own guess of how
    it comes out may belong to another part of the book.
    """
    for answer in answers if isinstance(answers, list) else []:
        duty = reveal_duty(str(answer.get("question", "")))
        told = [item for item in beats if any(str(text).startswith(duty) for text in item.get("duties", []))]
        if told:
            last = max(told, key=lambda item: int(item["number"]))
            answer["reveal_chapter"] = int(last["number"])
            answer["reveal"] = str(last.get("event", "") or "").strip() or answer.get("reveal", "")


def known_words(project: dict[str, Any]) -> set[str]:
    """Everything the author already said, plus names: repeating it gives nothing away."""
    text = " ".join(str(project.get(key, "") or "") for key in ("production_spec", "premise"))
    return _chinese_bigrams(text) | character_name_bigrams(project)


def answer_words(answer: dict[str, Any], known: set[str]) -> set[str]:
    """The words that make up the secret itself; empty when there is no real secret."""
    question = str(answer.get("question", ""))
    if CHOICE.search(question):
        return set()
    words = _chinese_bigrams(str(answer.get("truth", ""))) - _chinese_bigrams(question) - known
    return words if len(words) >= MIN_ANSWER_WORDS else set()


def leaks(texts: Iterable[Any], answers: list[dict[str, Any]], known: set[str]) -> list[tuple[dict[str, Any], str]]:
    """``(answer, sentence)`` for every kept answer that some sentence gives away."""
    sentences = [part.strip() for text in texts for part in _SENTENCE.findall(str(text or ""))]
    found = []
    for answer in answers:
        words = answer_words(answer, known)
        worst = max(sentences, key=lambda part: len(words & _chinese_bigrams(part)), default="")
        if len(words & _chinese_bigrams(worst)) >= LEAK_HITS:
            found.append((answer, worst))
    return found


def leak_notes(found: list[tuple[dict[str, Any], str]]) -> list[str]:
    return [
        f"“{answer['question']}”要到第 {answer['reveal_chapter']} 章才揭开，这里已经把答案写出来了：“{sentence[:70]}”。"
        "改成人物还不知道答案时能看到的样子"
        for answer, sentence in found
    ]


def move_reveals(answers: list[dict[str, Any]], found: list[tuple[dict[str, Any], str]], chapter: int) -> list[str]:
    """Follow a plan that insists on an early answer, so later volumes do not answer it again."""
    moved = []
    for answer, _sentence in found:
        for item in answers:
            if item.get("question") == answer["question"]:
                item["reveal_chapter"] = chapter
                moved.append(str(item["question"]))
    return moved
