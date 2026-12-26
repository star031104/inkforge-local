"""What somebody asks who has a volume told to him chapter by chapter, and the lines that answer him.

The readers of a beat sheet hold it against itself: a thing that changes hands
twice, a day that does not add up, a chapter nothing comes of.  They had
nothing against a sheet in which the lead talks sixty-two families into
leaving their work because of a small tide, and no chapter says whether that
tide came.  He counted it from the marks in a water jar, and nobody minded.
The reader of the book asks at once, and the outline has been asked in the
same way before its volumes were laid out.  So every volume is told to a
listener as well: he plays each chapter through and asks what became of it,
and a second call, in the author's place, writes the answer into the chapter
where it happens.  What the program itself asks (``own_questions``) is put to
the author along with it.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.providers import is_local_endpoint
from app.llm.structured_output import CHECK, LONG_READ_TOKENS
from app.planning.doubts import Row, chapter_of
from app.planning.plan_questions import (
    ANSWERS_SCHEMA,
    QUESTIONS_SCHEMA,
    added_words,
    answering_edits,
    listed_questions,
    numbered_answers,
    only_repeats,
    usable_questions,
)
from app.planning.prompts import DIRECTOR_CHAPTER_ANSWERS_PROMPT, DIRECTOR_CHAPTER_QUESTIONS_PROMPT
from app.planning.read_through import Reading, correct_lines, listed_rows, reading_context, with_line
from app.story.core_facts import authors_words
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

QUESTIONS, ROUNDS = 8, 2
# Answers the program could not write in are asked for once more, next to what the listener finds the second time.
UNANSWERED = 4
# Questions of the program on top of his.
MORE = 3
_QUESTION, _ANSWER = QUESTIONS_SCHEMA["properties"]["questions"]["items"], ANSWERS_SCHEMA["properties"]["answers"]["items"]
HEARD_SCHEMA = object_schema({"questions": {"type": "array", "maxItems": QUESTIONS, "items": _QUESTION}})
TOLD_SCHEMA = object_schema({"answers": {"type": "array", "maxItems": QUESTIONS + UNANSWERED + MORE, "items": _ANSWER}})


def told_once(edits: list[dict[str, str]]) -> list[dict[str, str]]:
    """The edits without those that write what one chapter has been given into another one as well."""
    told: dict[int, list[set[str]]] = {}
    kept = []
    for edit in edits:
        number = chapter_of(edit["code"])
        if only_repeats(edit, [words for other, lines in told.items() if other != number for words in lines]):
            continue
        told.setdefault(number, []).append(added_words(edit))
        kept.append(edit)
    return kept


def write_in(
    items: list[dict[str, Any]], reading: Reading, edits: list[dict[str, str]]
) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[str]]:
    """``(items, taken, left)`` for the lines of one answer.

    Two chapters that change places tell the same thing twice after the first
    line, so the lines are tried together before they are tried one by one.
    """
    lines = {code: text for code, _label, text in reading.rows(items)}
    if len(edits) > 1 and all(lines.get(edit["code"]) == edit["before"] for edit in edits):
        trial = items
        for edit in edits:
            trial = with_line(trial, edit["code"], edit["after"])
        if reading.faults(trial) <= reading.faults(items):
            return trial, edits, []
    return correct_lines(items, reading, edits)


def _open_still(
    question: dict[str, str], answer: dict[str, Any], rows: list[Row], taken: list[dict[str, str]], left: list[str]
) -> str:
    """Why a question has to be put again; ``""`` when the plan answers it now.

    One of the program's own is answered in the line it is about and nowhere
    else.  The aim of the volume says that the tide comes at noon, and that is
    no chapter: the reader never sees it.
    """
    if left and not taken:
        return f"上一次的答复没有写进去：{'；'.join(left[:2])}"
    where, said = question.get("within"), str(answer.get("settled", "") or "").strip()
    if not where or any(edit["code"] == where for edit in taken):
        return ""
    stands = bool(said) and any(code == where and verify_quote(text, said, 0.75)["verified"] for code, _label, text in rows)
    return "" if stands else "上一次答了，这一章的“事件”里却找不到写明它的那半句，读者在书里看不到；把它写进去"


async def question_chapters(
    project: dict[str, Any], items: list[dict[str, Any]], reading: Reading, completion: Completion
) -> tuple[list[dict[str, Any]], list[str]]:
    """``(items, notes)`` with the answers to a listener's questions in the lines of their chapters.  Never stops planning."""
    settings = project.get("settings", {})
    if is_local_endpoint(settings):
        return items, []  # the whole volume next to the author's text does not fit a small context
    settled, author = reading_context(project, reading.before, reading.secrets), authors_words(project)
    aims = f"\n\n【这一卷要达到的目标】\n{reading.aims}" if reading.aims else ""
    notes: list[str] = []
    before: list[str] = []
    # The program's own questions are open from the beginning.
    again = [item for item in (reading.asks(items) if reading.asks else []) if chapter_of(item["code"]) not in reading.kept]
    for _round in range(ROUNDS):
        rows = [row for row in reading.rows(items) if chapter_of(row[0]) not in reading.kept]
        if not rows:
            break
        told = f"{settled}{aims}\n\n【这一卷，一章一章讲】\n{listed_rows(rows)}"
        heard = "\n\n【上一遍问过的，和写进安排的答复】\n" + "\n".join(f"- {line}" for line in before) if before else ""
        try:
            raw, _warnings = await completion(
                settings,
                [{"role": "system", "content": DIRECTOR_CHAPTER_QUESTIONS_PROMPT}, {"role": "user", "content": f"{told}{heard}"}],
                temperature=0.4, max_tokens=2200, timeout_seconds=240, workload="planning", schema=HEARD_SCHEMA,
                think=CHECK, think_tokens=LONG_READ_TOKENS,
            )
            questions = [*again, *usable_questions(raw, rows, QUESTIONS)]
            if not questions:
                break
            raw, _warnings = await completion(
                settings,
                [
                    {"role": "system", "content": DIRECTOR_CHAPTER_ANSWERS_PROMPT},
                    {"role": "user", "content": f"{told}\n\n【听众的追问】\n{listed_questions(questions)}"},
                ],
                temperature=0.4, max_tokens=7000, timeout_seconds=300, workload="planning", schema=TOLD_SCHEMA,
                think=CHECK, think_tokens=LONG_READ_TOKENS,
            )
        except Exception as exc:  # noqa: BLE001 - a volume nobody has asked about is still a volume
            notes.append(f"没有人把{reading.what}从头听一遍：{str(exc)[:120]}")
            break
        answers, changed = numbered_answers(raw, questions), 0
        again = [question for question in again if all(question is not asked for asked, _answer in answers)]
        for question, answer in answers:
            reply = str(answer.get("answer", "") or "").strip()
            edits = told_once(answering_edits(answer, question, rows, told, author))
            items, taken, left = write_in(items, reading, edits)
            why = _open_still(question, answer, rows, taken, left)
            again += [{**question, "why": why}] if why else []
            said = reply or str(answer.get("settled", "") or "").strip()
            before.append(f"问：{question['ask']}" + ("（答复还没有写进去，先不用再问）" if why else f"答：{said}"))
            if taken:
                changed += 1
                notes.append(f"听众追问“{question['ask'][:60]}”，写进{reading.what} {len(taken)} 处：{reply[:90]}")
        again = again[:UNANSWERED]
        if not changed and not again:
            break
    if again:
        notes.append(f"{reading.what}还有 {len(again)} 处问出来了、没有写进去：" + "；".join(item["ask"][:60] for item in again[:3]))
    return items, notes
