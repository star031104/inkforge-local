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
where it happens.  Before he asks, he lists what was done on somebody's word
and how each of these ended (``outcomes``), and what the chapters rely on and
where it came from (``origins``); what has no end or no beginning is asked by
the program, along with what it asks of every volume (``own_questions``).

An answer that is lost on its way into the plan is worse than none, because
the listener has been told that it was given.  So whatever could not be
written in is put to the author again, with the reason, and a last time after
the listener has gone.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.providers import is_local_endpoint
from app.llm.structured_output import CHECK, LONG_READ_TOKENS
from app.planning.conflicts import bare_line
from app.planning.doubts import Row, chapter_of
from app.planning.origins import HOLDS_SCHEMA, TRACED, unfounded
from app.planning.outcomes import MOST, WAITS_SCHEMA, untold
from app.planning.own_questions import FORETOLD, came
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
# What could not be written in is asked for again, in the end without the listener.
UNANSWERED = 6
# Questions of the program on top of his.
MORE = 3 + FORETOLD
# How much of a question and its answer goes on to whoever cuts the lines back.
ASKED, ANSWERED = 80, 100
_QUESTION, _ANSWER = QUESTIONS_SCHEMA["properties"]["questions"]["items"], ANSWERS_SCHEMA["properties"]["answers"]["items"]
HEARD_SCHEMA = object_schema({
    "waits": WAITS_SCHEMA, "holds": HOLDS_SCHEMA, "questions": {"type": "array", "maxItems": QUESTIONS, "items": _QUESTION},
})
TOLD_SCHEMA = object_schema({"answers": {"type": "array", "maxItems": QUESTIONS + UNANSWERED + MORE + MOST + TRACED, "items": _ANSWER}})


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


def _lost(answer: dict[str, Any], usable: list[dict[str, str]], rows: list[Row]) -> list[str]:
    """What of an answer never became a line of the plan, said to whoever answers again."""
    by_code, chapters, found = {code: (label, text) for code, label, text in rows}, {chapter_of(code) for code, _label, _text in rows}, []
    for item in answer.get("edits") or []:
        if not isinstance(item, dict) or not (match := re.match(r"\[?(\d+)(\.\w+)?", str(item.get("code", "") or "").strip())):
            continue
        code, rewrite = f"{match[1]}{match[2] or ''}", item.get("rewrite")
        if any(edit["code"] == code or edit["after"] == bare_line(rewrite, edit["label"]) for edit in usable):
            continue
        label, text = by_code.get(code, ("", ""))
        if int(match[1]) not in chapters:
            found.append(f"[{code}] 不在这一卷里，改不了：把这层意思写进这一卷头一回用到它的那一章")
        elif text and bare_line(rewrite, label) not in ("", text):
            found.append(f"[{code}] 的改法没有用上：quote 照抄这一行冒号后面的原话，rewrite 写改好的整行，不带编号、行名和括号里的话，最多比原来多六十个字")
    return found


def _open_still(question: dict[str, str], answer: dict[str, Any], rows: list[Row], taken: list[dict[str, str]], lost: list[str]) -> str:
    """Why a question has to be put again; ``""`` when the plan answers it now.

    Half an answer is worse than none: the reader was to learn that the prefect
    gave in to the measured tides, and the event went on proving them with a
    page four years old.  One of the program's own questions is answered in the
    line it is about and nowhere else.  The aim of the volume says that the
    tide comes at noon, and that is no chapter: the reader never sees it.
    """
    if lost:
        return f"上一次的答复{'只写进去一半' if taken else '没有写进去'}：{'；'.join(lost[:3])}"
    where, said = question.get("within"), str(answer.get("settled", "") or "").strip()
    if question.get("since"):
        told = came(question, said, taken, rows)
        return "" if told else "上一次答了，从这一章起的“事件”里却没有一句写到那件事来没来；把来的那一刻和当场的样子写进去"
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
    again: list[dict[str, str]] = []
    put: set[str] = set()
    listens = ROUNDS
    for hearing in range(ROUNDS + 1):
        rows = [row for row in reading.rows(items) if chapter_of(row[0]) not in reading.kept]
        own = [
            item for item in (reading.asks(items) if reading.asks else [])
            if item["key"] not in put and chapter_of(item["code"]) not in reading.kept
        ]
        put |= {item["key"] for item in own}
        questions = [*again, *own]
        if not rows or not questions and hearing >= listens:
            break
        told = f"{settled}{aims}\n\n【这一卷，一章一章讲】\n{listed_rows(rows)}"
        heard = "\n\n【上一遍问过的，和写进安排的答复】\n" + "\n".join(f"- {line}" for line in before) if before else ""
        if hearing < listens:
            try:
                raw, _warnings = await completion(
                    settings,
                    [{"role": "system", "content": DIRECTOR_CHAPTER_QUESTIONS_PROMPT}, {"role": "user", "content": f"{told}{heard}"}],
                    temperature=0.4, max_tokens=4800, timeout_seconds=240, workload="planning", schema=HEARD_SCHEMA,
                    think=CHECK, think_tokens=LONG_READ_TOKENS,
                )
                waits = [item for item in untold(raw, rows) if item["key"] not in put and all(item["code"] != other["code"] for other in questions)]
                waits += [item for item in unfounded(raw, rows, f"{reading.before}\n{author}") if item["key"] not in put]
                put |= {item["key"] for item in waits}
                own += waits
                questions += [*waits, *usable_questions(raw, rows, QUESTIONS)]
            except Exception as exc:  # noqa: BLE001 - a volume nobody has asked about is still a volume
                notes.append(f"没有人把{reading.what}从头听一遍：{str(exc)[:120]}")
                listens = hearing
        if not questions:
            break
        try:
            raw, _warnings = await completion(
                settings,
                [
                    {"role": "system", "content": DIRECTOR_CHAPTER_ANSWERS_PROMPT},
                    {"role": "user", "content": f"{told}\n\n【听众的追问】\n{listed_questions(questions)}"},
                ],
                temperature=0.4, max_tokens=9000, timeout_seconds=300, workload="planning", schema=TOLD_SCHEMA,
                think=CHECK, think_tokens=LONG_READ_TOKENS,
            )
        except Exception as exc:  # noqa: BLE001 - the plan stays as it is
            notes.append(f"{reading.what}的追问没有人答：{str(exc)[:120]}")
            again = questions
            break
        answers, changed = numbered_answers(raw, questions), 0
        again = [item for item in [*again, *own] if all(item is not question for question, _answer in answers)]
        for question, answer in answers:
            reply = str(answer.get("answer", "") or "").strip()
            usable = answering_edits(answer, question, rows, told, author)
            items, taken, left = write_in(items, reading, told_once(usable))
            why = _open_still(question, answer, rows, taken, [*left, *_lost(answer, usable, rows)])
            again += [{**question, "why": why}] if why else []
            said = reply or str(answer.get("settled", "") or "").strip()
            before.append(f"问：{question['ask']}" + ("（答复还没有写进去，先不用再问）" if why else f"答：{said}"))
            if taken:
                changed += 1
                reading.answered.append(f"问：{question['ask'][:ASKED]}答：{reply[:ANSWERED]}")
                notes.append(f"听众追问“{question['ask'][:60]}”，写进{reading.what} {len(taken)} 处：{reply[:90]}")
        again = again[:UNANSWERED]
        if not changed and not again:
            break
    if again:
        notes.append(f"{reading.what}还有 {len(again)} 处问出来了、没有写进去：" + "；".join(item["ask"][:60] for item in again[:3]))
    return items, notes
