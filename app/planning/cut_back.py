"""A finished sheet cut back to what its chapters play out, and held against itself once more.

A chapter is laid out in thirty to seventy characters.  After that readers go
over the sheet, somebody asks what became of it all, and every one of them
hangs what he missed on a line: why the officer lets him go, how four strings
of cash are reckoned, who carried the clock.  Each half-sentence is right, and
in the end a line has two hundred characters and six errands, and the reader
is to learn how interest is counted in the scene where a man under the yoke
sets a lamp straight.  So the last one who reads the sheet takes away instead
of adding.

What he takes away first is not always the reckoning: the first time he did
it, the account stayed and what the man under the yoke had made up his mind to
was gone.  Therefore he looks at both wordings afterwards, puts back what a
person did, decided or said for himself, and holds the four lines of every
chapter against each other.  He is also told what the listener could not get
over and how it was answered: of all the reasons in a line those are the ones
somebody has missed, and without them he would ask again.  They had been corrected one at a time: he hands
over nothing but the copy in one line and the private notes in the next.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.providers import is_local_endpoint
from app.llm.structured_output import CHECK, LONG_READ_TOKENS
from app.planning.conflicts import bare_line, undated
from app.planning.doubts import Row, chapter_of, people_of
from app.planning.prompts import DIRECTOR_CUT_BACK_PROMPT, DIRECTOR_CUT_CHECK_PROMPT
from app.planning.read_through import Reading, listed_rows, objection, reading_context, with_line
from app.story.clock import clock_shifts, loses_shift
from app.story.core_facts import authors_words

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# What a line needs to say what it is there for, and the event of the chapter everything runs towards.
LIMITS = {"scene": 60, "event": 120, "gain": 45, "reader_learns": 70}
CLIMAX = 180
# A little over is left alone, before the cut and after it; a line that is only put right grows by a clause.
SLACK, CLAUSE = 1.2, 20
ROUNDS, MIN_LINE = 2, 6
_FIGURE = re.compile(r"\d+|[一二两三四五六七八九十百千万零廿卅]{2,}")

LINES_SCHEMA = object_schema({
    "lines": {"type": "array", "maxItems": 60, "items": object_schema({"code": {"type": "string"}, "rewrite": {"type": "string"}})},
})


def long_lines(items: list[dict[str, Any]], rows: list[Row]) -> dict[str, int]:
    """``{code: characters it may have}`` for every line that tells more than its chapter can play out."""
    peaks = {int(item["number"]) for item in items if item.get("climax")}
    found = {}
    for code, _label, text in rows:
        key = code.split(".")[1]
        most = CLIMAX if key == "event" and chapter_of(code) in peaks else LIMITS.get(key, 0)
        if most and len(text) > most * SLACK:
            found[code] = most
    return found


def _brought_in(after: str, own: str, told: str, people: list[list[str]]) -> str:
    """A person who was not in the chapter, or a figure nobody has written down; ``""`` when nothing came in."""
    for names in people:
        if (name := next((name for name in names if name in after), "")) and not any(other in own for other in names):
            return name
    return next((figure for figure in _FIGURE.findall(after) if figure not in told), "")


def _taken(
    project: dict[str, Any], items: list[dict[str, Any]], reading: Reading, rows: list[Row], raw: Any, told: str,
    room: dict[str, int], before: dict[str, str],
) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, str]]:
    """``(items, what the changed lines said, why the others may not stand)``, each by code; ``before`` is what the cut ones had said."""
    lines = {code: (label, text) for code, label, text in rows}
    shifts, people = clock_shifts(authors_words(project)), people_of(project)[1:]  # the lead is in every chapter, by whatever name
    changed: dict[str, str] = {}
    refused: dict[str, str] = {}
    for item in raw.get("lines") or [] if isinstance(raw, dict) else []:
        code = str(item.get("code", "") or "").strip().strip("[]") if isinstance(item, dict) else ""
        if code not in lines or code in changed:
            continue
        label, text = lines[code]
        after = undated(bare_line(item.get("rewrite"), label), text, label)
        if len(after) < MIN_LINE or after == text:
            continue
        own = "".join(
            f"{name}{line}{before.get(other, '')}" for other, (name, line) in lines.items() if chapter_of(other) == chapter_of(code)
        )
        trial = with_line(items, code, after)
        why = (
            f"写成了 {len(after)} 字" if len(after) > room.get(code, len(text) + CLAUSE)
            else f"添了这一章原来没有的“{new}”" if (new := _brought_in(after, own, told, people))
            else "作者写明的那个差距写成了别的" if loses_shift(text, after, shifts)
            else objection(items, trial, reading, code)
        )
        if why:
            refused[code] = why
            continue
        items, changed[code] = trial, text
    return items, changed, refused


async def cut_back(
    project: dict[str, Any], items: list[dict[str, Any]], reading: Reading, completion: Completion
) -> tuple[list[dict[str, Any]], list[str]]:
    """``(items, notes)`` with the overgrown lines cut back and the lines of every chapter agreeing.  Never stops planning."""
    settings = project.get("settings", {})
    if is_local_endpoint(settings):
        return items, []  # the whole volume next to the author's text does not fit a small context
    context = reading_context(project, reading.before, reading.secrets)
    missed = "\n\n【听众追问过的，和写进行里的答复】\n" + "\n".join(f"- {line}" for line in reading.answered) if reading.answered else ""

    async def ask(prompt: str, rows: list[Row], asked: str) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, str]]:
        told = f"{context}\n\n【这一卷的逐章安排】\n{listed_rows(rows)}{missed}"
        raw, _warnings = await completion(
            settings, [{"role": "system", "content": prompt}, {"role": "user", "content": told + asked}],
            temperature=0.2, max_tokens=7000, timeout_seconds=300, workload="planning", schema=LINES_SCHEMA,
            think=CHECK, think_tokens=LONG_READ_TOKENS,
        )
        return _taken(project, items, reading, rows, raw, told + asked, room, before)

    def open_rows() -> list[Row]:
        return [row for row in reading.rows(items) if chapter_of(row[0]) not in reading.kept]

    before: dict[str, str] = {}
    room: dict[str, int] = {}
    refused: dict[str, str] = {}
    notes: list[str] = []
    try:
        for turn in range(ROUNDS):
            rows = open_rows()
            long, texts = long_lines(items, rows), {code: text for code, _label, text in rows}
            if not long or turn and not refused:
                break
            room |= {code: int(most * SLACK) for code, most in long.items()}
            asked = "\n".join(
                f"[{code}] 现在 {len(texts[code])} 字，收到 {most} 字以内" + (f"。上一次没有用上：{refused[code]}" if code in refused else "")
                for code, most in long.items()
            )
            items, changed, refused = await ask(DIRECTOR_CUT_BACK_PROMPT, rows, f"\n\n【写长了的行】\n{asked}")
            before = changed | before
        rows = open_rows()
        texts = {code: text for code, _label, text in rows}
        both = "\n".join(
            f"[{code}] 不超过 {room[code]} 字\n原来：{text}\n现在：{texts[code]}" for code, text in before.items() if code in texts
        )
        mended: dict[str, str] = {}
        if rows:
            items, mended, _refused = await ask(DIRECTOR_CUT_CHECK_PROMPT, rows, f"\n\n【收短过的行】\n{both}" if both else "")
    except Exception as exc:  # noqa: BLE001 - a long line is still a line
        notes.append(f"{reading.what}没有收拾完：{str(exc)[:120]}")
        mended = {}
    if before or mended:
        notes.insert(0, f"收拾{reading.what}：{len(before)} 行写长了的收短，{len(mended)} 行补回要紧的话，或者改得和同一章对上")
    return items, notes
