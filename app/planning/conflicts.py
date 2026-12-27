"""Rewrites a model proposes for planned lines, taken only with proof.

The model names a line by its code, quotes what is wrong in it and quotes the
fact it clashes with.  A rewrite counts only when both quotes really exist,
so a line is never changed on the strength of a guess.  Small slips of form
are forgiven: a code cut down to its chapter number is found by the quote, the
label a line was shown with is taken off its rewrite, and a rewrite of the
quoted half goes back into the line it came from.

A line is shown with what its chapter is bound to in brackets, and that is
what readers most often quote and copy.  Every fifth rewrite of one plan came
back with the brackets in front, and a line nobody could make sense of was
complained of five times, each time by its bracket, and each time in vain.
"""
from __future__ import annotations

import re
from typing import Any

from app.llm.json_schemas import object_schema
from app.planning.validation import _chinese_bigrams
from app.story.calendar import proper_days
from app.story.clock import clock_shifts, loses_shift
from app.story.evidence import verify_quote

MAX_CONFLICTS = 8
QUOTE_MATCH = 0.75
MIN_FACT = 6
# How much of the rest of a line, and of the quoted part, a rewrite repeats.
KEEPS_REST = 0.35
REPEATS_QUOTE = 0.35
MIN_REST = 8
# A missing step or the outcome of a deadline is a sentence more, but a line stays a line.
SENTENCE, LONGEST_LINE = 120, 320
# 第12章事件（定波七年六月初五）：… is how a line was shown, not part of its text.
_LABEL = re.compile(r"^第\s*\d+\s*(?:章|场)[^，。；！？：:（(]{0,6}")
_CODE = re.compile(r"^\[[A-Za-z0-9_.]+\]\s*")
_NOTE = re.compile(r"[（(]([^；;）)]+)")
_YEAR = re.compile(r"^[^\d，。；]{0,4}?[元一二三四五六七八九十\d]+年(?=[正一二三四五六七八九十冬腊])")
# How much of a bracket in front of a rewrite stands in the label when it was copied from there.
COPIED = 0.6

_TEXT = {"type": "string"}
CONFLICT_SCHEMA = object_schema({
    "conflicts": {
        "type": "array", "maxItems": MAX_CONFLICTS,
        "items": object_schema({"code": _TEXT, "quote": _TEXT, "fact": _TEXT, "rewrite": _TEXT}),
    },
})


def _behind_note(line: str) -> tuple[str, str]:
    """``(note, rest)`` of a line that begins with a bracket and a colon; brackets inside the note are part of it.

    A bracket copied without its opening sign is one as well: it ends where the
    first one closes that was never opened.
    """
    opened = line[:1] in ("（", "(")
    depth = 0
    for place, sign in enumerate(line):
        depth += (sign in "（(") - (sign in "）)")
        if depth < 0 or opened and not depth:
            rest = line[place + 1:].lstrip()
            return (line[opened:place], rest[1:].lstrip()) if rest[:1] in tuple("：:") else ("", line)
    return "", line


def _unlabelled(line: str) -> str:
    """The line without 第12章事件（…）： in front, however often it is there."""
    while head := _LABEL.match(line):
        rest = line[head.end():].lstrip()
        bare = rest[1:].lstrip() if rest[:1] in tuple("：:") else _behind_note(rest)[1]
        if bare == rest or bare == line:
            break
        line = bare
    return line


def bare_line(text: Any, label: str = "") -> str:
    """A rewritten line without the code and label it was shown with."""
    line = _unlabelled(_CODE.sub("", str(text or "").strip()))
    for mark in ("：", ":"):
        if label and line.startswith(label + mark):
            line = line[len(label) + 1:]
    note, rest = _behind_note(line)
    if len(words := _chinese_bigrams(note)) >= 4 and len(words & _chinese_bigrams(label)) >= COPIED * len(words):
        line = rest
    if noted := _NOTE.search(label):  # the date the line was shown with
        line = re.sub(rf"^[（(]?{re.escape(noted[1])}[）)：:]+\s*", "", line)
    return proper_days(line.strip())


def undated(rewrite: str, text: str, label: str) -> str:
    """A rewrite without the day of its label in front, unless the line itself began with it."""
    noted = _NOTE.search(label)
    day = noted[1].strip() if noted else ""
    for shown in (day, _YEAR.sub("", day)):
        if len(shown) >= 3 and rewrite.startswith(f"{shown}，") and not text.startswith(_YEAR.sub("", shown)) and not text.startswith(day):
            return rewrite[len(shown) + 1:]
    return rewrite


def line_with(quote: str, code: str, by_code: dict[str, tuple[str, str]]) -> str:
    """The named line when it holds the quote, else the closest line of the same chapter; ``""`` for none.

    What stands in the label of a line is said of that line too, and what
    stands in the label of any other is said of the whole chapter.
    """
    chapter = re.match(r"\D*(\d+)", code)
    lines = {other: line for other, line in by_code.items() if other == code or (chapter and other.startswith(f"{chapter[1]}."))}
    match = {other: verify_quote(text, quote, QUOTE_MATCH) for other, (_label, text) in lines.items()}
    found = [other for other, result in match.items() if result["verified"]]
    if code in found or code in lines and verify_quote(lines[code][0], quote, QUOTE_MATCH)["verified"]:
        return code
    if not found and code in lines and any(verify_quote(label, quote, QUOTE_MATCH)["verified"] for label, _text in lines.values()):
        return code
    return max(found, key=lambda other: match[other]["ratio"], default="")


def _whole_line(text: str, quote: str, rewrite: str) -> str:
    """The rewritten line; when only the quoted part was rewritten, the rest of the line stays around it."""
    before, _, after = text.partition(quote)
    rest, words, part = _chinese_bigrams(before + after), _chinese_bigrams(rewrite), _chinese_bigrams(quote)
    if len(before + after) < MIN_REST or len(rest & words) >= KEEPS_REST * len(rest) or len(part & words) < REPEATS_QUOTE * len(part):
        return rewrite
    return f"{before}{rewrite.rstrip('。；，')}{quote[-1] if quote[-1] in '。；，' else ''}{after}"


def _loses_rest(text: str, quote: str, rewrite: str, keep: float) -> bool:
    """Whether a rewrite drops more than it may of what stands around the quoted words."""
    before, _, after = text.partition(quote)
    rest = _chinese_bigrams(before) | _chinese_bigrams(after)
    return len(rest & _chinese_bigrams(rewrite)) < keep * len(rest)


def accepted_conflicts(
    raw: Any, rows: list[tuple[str, str, str]], settled: str, room: int = 0, author: str = "", keep: float = 0.0
) -> list[dict[str, str]]:
    """Conflicts whose two quotes exist and whose rewrite is a usable line.

    ``room`` is what a short line may grow by, ``keep`` the share of the words
    around the quote a rewrite has to leave standing.  A rewrite that gives
    another distance in place of the one the ``author`` names is no correction.
    """
    by_code, shifts = {code: (label, text) for code, label, text in rows}, clock_shifts(author)
    accepted: list[dict[str, str]] = []
    for item in raw.get("conflicts", []) if isinstance(raw, dict) and isinstance(raw.get("conflicts"), list) else []:
        if not isinstance(item, dict):
            continue
        quote = bare_line(item.get("quote"))
        code = line_with(quote, str(item.get("code", "")).strip().strip("[]"), by_code)
        if not code or any(code == other["code"] for other in accepted):
            continue
        label, text = by_code[code]
        rewrite, piece = undated(bare_line(item.get("rewrite"), label), text, label), verify_quote(text, quote, QUOTE_MATCH)
        if rewrite and piece["verified"]:
            rewrite = _whole_line(text, piece["quote"], rewrite)
            if _loses_rest(text, piece["quote"], rewrite, keep):
                continue
        elif keep or len(_chinese_bigrams(text) & _chinese_bigrams(rewrite)) < KEEPS_REST * len(_chinese_bigrams(text)):
            continue  # the bracket was rewritten, not the line behind it
        fact = str(item.get("fact", "") or "").strip().lstrip("- ")
        longest = max(60, int(len(text) * 1.8), min(len(text) + room, LONGEST_LINE))
        if not 4 <= len(rewrite) <= longest or rewrite == text or loses_shift(text, rewrite, shifts):
            continue
        found = verify_quote(settled, fact, QUOTE_MATCH)
        if len(fact) < MIN_FACT or not found["verified"]:
            continue
        accepted.append({"code": code, "label": label, "before": text, "after": rewrite, "fact": found["quote"], "quote": piece["quote"]})
    return accepted[:MAX_CONFLICTS]
