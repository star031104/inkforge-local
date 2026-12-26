"""Rewrites a model proposes for planned lines, taken only with proof.

The model names a line by its code, quotes what is wrong in it and quotes the
fact it clashes with.  A rewrite counts only when both quotes really exist,
so a line is never changed on the strength of a guess.  Small slips of form
are forgiven: a code cut down to its chapter number is found by the quote, the
label a line was shown with is taken off its rewrite, and a rewrite of the
quoted half goes back into the line it came from.
"""
from __future__ import annotations

import re
from typing import Any

from app.llm.json_schemas import object_schema
from app.planning.validation import _chinese_bigrams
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
_LABEL = re.compile(r"^第\s*\d+\s*(?:章|场)[^，。；！？：:（(]{0,6}(?:[（(][^）)]*[）)])?\s*[：:]\s*")
_CODE = re.compile(r"^\[[A-Za-z0-9_.]+\]\s*")
_NOTE = re.compile(r"[（(]([^；;）)]+)")

_TEXT = {"type": "string"}
CONFLICT_SCHEMA = object_schema({
    "conflicts": {
        "type": "array", "maxItems": MAX_CONFLICTS,
        "items": object_schema({"code": _TEXT, "quote": _TEXT, "fact": _TEXT, "rewrite": _TEXT}),
    },
})


def bare_line(text: Any, label: str = "") -> str:
    """A rewritten line without the code and label it was shown with."""
    line = _LABEL.sub("", _CODE.sub("", str(text or "").strip()))
    for mark in ("：", ":"):
        if label and line.startswith(label + mark):
            line = line[len(label) + 1:]
    if noted := _NOTE.search(label):  # the date the line was shown with
        line = re.sub(rf"^[（(]?{re.escape(noted[1])}[）)：:]+\s*", "", line)
    return line.strip()


def _line_with(quote: str, code: str, by_code: dict[str, tuple[str, str]]) -> str:
    """The named line when it holds the quote, else the closest line of the same chapter; ``""`` for none."""
    chapter = re.match(r"\D*(\d+)", code)
    match = {
        other: verify_quote(text, quote, QUOTE_MATCH) for other, (_label, text) in by_code.items()
        if other == code or (chapter and other.startswith(f"{chapter[1]}."))
    }
    found = [other for other, result in match.items() if result["verified"]]
    return code if code in found else max(found, key=lambda other: match[other]["ratio"], default="")


def _whole_line(text: str, quote: str, rewrite: str) -> str:
    """The rewritten line; when only the quoted part was rewritten, the rest of the line stays around it."""
    before, _, after = text.partition(quote)
    rest, words, part = _chinese_bigrams(before + after), _chinese_bigrams(rewrite), _chinese_bigrams(quote)
    if len(before + after) < MIN_REST or len(rest & words) >= KEEPS_REST * len(rest) or len(part & words) < REPEATS_QUOTE * len(part):
        return rewrite
    return f"{before}{rewrite.rstrip('。；，')}{quote[-1] if quote[-1] in '。；，' else ''}{after}"


def authors_words(project: dict[str, Any]) -> str:
    """What the author wrote himself, and nothing that was made out of it."""
    return str(project.get("production_spec", "") or project.get("premise", "") or "")


def accepted_conflicts(
    raw: Any, rows: list[tuple[str, str, str]], settled: str, room: int = 0, author: str = ""
) -> list[dict[str, str]]:
    """Conflicts whose two quotes exist and whose rewrite is a usable line.

    ``room`` is what a short line may grow by.  A rewrite that gives another
    distance in place of the one the ``author`` names is no correction.
    """
    by_code, shifts = {code: (label, text) for code, label, text in rows}, clock_shifts(author)
    accepted: list[dict[str, str]] = []
    for item in raw.get("conflicts", []) if isinstance(raw, dict) and isinstance(raw.get("conflicts"), list) else []:
        if not isinstance(item, dict):
            continue
        quote = bare_line(item.get("quote"))
        code = _line_with(quote, str(item.get("code", "")).strip().strip("[]"), by_code)
        if not code or any(code == other["code"] for other in accepted):
            continue
        label, text = by_code[code]
        rewrite = bare_line(item.get("rewrite"), label)
        if rewrite:
            rewrite = _whole_line(text, verify_quote(text, quote, QUOTE_MATCH)["quote"], rewrite)
        fact = str(item.get("fact", "") or "").strip().lstrip("- ")
        longest = max(60, int(len(text) * 1.8), min(len(text) + room, LONGEST_LINE))
        if not 4 <= len(rewrite) <= longest or rewrite == text or loses_shift(text, rewrite, shifts):
            continue
        found = verify_quote(settled, fact, QUOTE_MATCH)
        if len(fact) < MIN_FACT or not found["verified"]:
            continue
        accepted.append({"code": code, "label": label, "before": text, "after": rewrite, "fact": found["quote"]})
    return accepted[:MAX_CONFLICTS]
