"""Rewrites a model proposes for planned lines, taken only with proof.

The model names a line by its code, quotes what is wrong in it and quotes the
fact it clashes with.  A rewrite counts only when both quotes really exist,
so a line is never changed on the strength of a guess.
"""
from __future__ import annotations

from typing import Any

from app.llm.json_schemas import object_schema
from app.story.evidence import verify_quote

MAX_CONFLICTS = 8
QUOTE_MATCH = 0.75
MIN_FACT = 6

_TEXT = {"type": "string"}
CONFLICT_SCHEMA = object_schema({
    "conflicts": {
        "type": "array", "maxItems": MAX_CONFLICTS,
        "items": object_schema({"code": _TEXT, "quote": _TEXT, "fact": _TEXT, "rewrite": _TEXT}),
    },
})


def accepted_conflicts(raw: Any, rows: list[tuple[str, str, str]], settled: str) -> list[dict[str, str]]:
    """Conflicts whose two quotes exist and whose rewrite is a usable line."""
    by_code = {code: (label, text) for code, label, text in rows}
    accepted: list[dict[str, str]] = []
    for item in raw.get("conflicts", []) if isinstance(raw, dict) and isinstance(raw.get("conflicts"), list) else []:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code", "")).strip().strip("[]")
        if code not in by_code or any(code == other["code"] for other in accepted):
            continue
        label, text = by_code[code]
        rewrite = str(item.get("rewrite", "") or "").strip()
        fact = str(item.get("fact", "") or "").strip().lstrip("- ")
        if not 4 <= len(rewrite) <= max(60, int(len(text) * 1.8)) or rewrite == text:
            continue
        if not verify_quote(text, item.get("quote"), QUOTE_MATCH)["verified"]:
            continue
        found = verify_quote(settled, fact, QUOTE_MATCH)
        if len(fact) < MIN_FACT or not found["verified"]:
            continue
        accepted.append({"code": code, "label": label, "before": text, "after": rewrite, "fact": found["quote"]})
    return accepted[:MAX_CONFLICTS]
