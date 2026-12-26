"""A finished sheet cut back to what its chapters play out.

A chapter is laid out in thirty to seventy characters.  After that readers go
over the sheet, somebody asks what became of it all, and every one of them
hangs what he missed on a line: why the officer lets him go, how four strings
of cash are reckoned, who carried the clock.  Each half-sentence is right, and
in the end a line has two hundred characters and six errands, the reader is to
learn how interest is counted in the scene where a man under the yoke sets a
lamp straight, and ``gain`` still tells of the paper the event no longer hands
over.  So the last one who reads the sheet takes away instead of adding.  He
keeps what can be seen, one reason where nobody would believe it without, and
the outcome; the program makes sure that no chapter loses what it is there for
and that nothing new comes in.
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
from app.planning.prompts import DIRECTOR_CUT_BACK_PROMPT
from app.planning.read_through import Reading, listed_rows, objection, reading_context, with_line
from app.story.clock import clock_shifts, loses_shift
from app.story.core_facts import authors_words

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# What a line needs to say what it is there for, and the event of the chapter everything runs towards.
LIMITS = {"scene": 60, "event": 120, "gain": 45, "reader_learns": 70}
CLIMAX = 180
# A little over is left alone, before the cut and after it.
SLACK = 1.2
ROUNDS, MIN_LINE = 2, 6
_FIGURE = re.compile(r"\d+|[一二两三四五六七八九十百千万零廿卅]{2,}")

CUT_SCHEMA = object_schema({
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


async def cut_back(
    project: dict[str, Any], items: list[dict[str, Any]], reading: Reading, completion: Completion
) -> tuple[list[dict[str, Any]], list[str]]:
    """``(items, notes)`` with the lines that had grown too long cut back.  Never stops planning."""
    settings = project.get("settings", {})
    if is_local_endpoint(settings):
        return items, []  # the whole volume next to the author's text does not fit a small context
    context, shifts = reading_context(project, reading.before, reading.secrets), clock_shifts(authors_words(project))
    people = people_of(project)[1:]  # the lead is in every chapter, by whatever name
    refused: dict[str, str] = {}
    shorter: set[str] = set()
    agreed: set[str] = set()
    notes: list[str] = []
    for _turn in range(ROUNDS):
        rows = [row for row in reading.rows(items) if chapter_of(row[0]) not in reading.kept]
        long, lines = long_lines(items, rows), {code: (label, text) for code, label, text in rows}
        if not long:
            break
        told = f"{context}\n\n【这一卷的逐章安排】\n{listed_rows(rows)}"
        asked = "\n".join(
            f"[{code}] 现在 {len(lines[code][1])} 字，收到 {most} 字以内" + (f"。上一次没有用上：{refused[code]}" if code in refused else "")
            for code, most in long.items()
        )
        try:
            raw, _warnings = await completion(
                settings,
                [{"role": "system", "content": DIRECTOR_CUT_BACK_PROMPT}, {"role": "user", "content": f"{told}\n\n【写长了的行】\n{asked}"}],
                temperature=0.2, max_tokens=7000, timeout_seconds=300, workload="planning", schema=CUT_SCHEMA,
                think=CHECK, think_tokens=LONG_READ_TOKENS,
            )
        except Exception as exc:  # noqa: BLE001 - a long line is still a line
            notes.append(f"{reading.what}写长了的行没有收短：{str(exc)[:120]}")
            break
        refused = {}
        for item in raw.get("lines") or [] if isinstance(raw, dict) else []:
            code = str(item.get("code", "") or "").strip().strip("[]") if isinstance(item, dict) else ""
            if code not in lines:
                continue
            label, text = lines[code]
            after = undated(bare_line(item.get("rewrite"), label), text, label)
            if len(after) < MIN_LINE or after == text:
                continue
            most = int(long[code] * SLACK) if code in long else max(len(text), LIMITS.get(code.split(".")[1], 0))
            own = "".join(f"{name}{line}" for other, (name, line) in lines.items() if chapter_of(other) == chapter_of(code))
            trial = with_line(items, code, after)
            why = (
                f"写成了 {len(after)} 字" if len(after) > most
                else f"添了这一章原来没有的“{new}”" if (new := _brought_in(after, own, told, people))
                else "作者写明的那个差距写成了别的" if loses_shift(text, after, shifts)
                else objection(items, trial, reading, code)
            )
            if why:
                refused[code] = why
                continue
            items = trial
            (shorter if code in long else agreed).add(code)
        if not refused:
            break
    if shorter or agreed:
        notes.append(f"收拾{reading.what}：{len(shorter)} 行写长了的收短" + (f"，{len(agreed)} 行改得和同一章的事件对上" if agreed else ""))
    return items, notes
