"""Where the things a chapter relies on came from, and whether they were as good when he got them.

On the stubs of three missing pages the lead makes out the first characters of
a few lines, and the plan says that the count of the dead is incomplete.
Seven chapters later, in the next volume, he reads thirty-one names off that
page, and the whole old case rests on them.  Everybody who read the sheet
found both lines sound, and so they are; nobody lays them side by side.  The
list of what has no end yet (``outcomes``) looks forward from a deed to what
came of it.  This one looks back: from the paper, the name and the figure
that turn a scene to the words that put them into his hands.  What has no
such words, or has grown since, is asked by the program.
"""
from __future__ import annotations

import re
from typing import Any

from app.llm.json_schemas import object_schema
from app.planning.conflicts import line_with
from app.planning.doubts import Row, chapter_of
from app.story.evidence import verify_quote

LISTED, TRACED, QUOTE = 8, 3, 40
_NOTHING = re.compile(r"^(?:无|没有|没多|没少|未多|不多|一样|相同|同样|前后一致)")
_TEXT = {"type": "string"}
HOLDS_SCHEMA = {
    "type": "array", "maxItems": LISTED, "items": object_schema({"code": _TEXT, "quote": _TEXT, "source": _TEXT, "more": _TEXT}),
}


def _given(source: str, number: int, rows: list[Row], told: str) -> bool:
    """Whether those words stand in a chapter up to that one, or in what came before this volume."""
    return bool(source) and (verify_quote(told, source, 0.75)["verified"] or any(
        chapter_of(code) <= number and verify_quote(f"{label}：{text}", source, 0.75)["verified"] for code, label, text in rows
    ))


def unfounded(raw: Any, rows: list[Row], told: str = "") -> list[dict[str, str]]:
    """A question for each thing on the list that came from nowhere or is more than it was, one for a chapter.

    ``told`` is what the reader has been told before this volume begins.
    """
    listed = raw.get("holds") if isinstance(raw, dict) else None
    by_code, found = {code: (label, text) for code, label, text in rows}, []
    for item in listed if isinstance(listed, list) else []:
        if not isinstance(item, dict):
            continue
        quote, source, more = (str(item.get(key, "") or "").strip().rstrip("。；") for key in ("quote", "source", "more"))
        code = line_with(quote, str(item.get("code", "") or "").strip().strip("[]"), by_code)
        if not code or any(chapter_of(other["code"]) == chapter_of(code) for other in found):
            continue
        given = _given(source, chapter_of(code), rows, told)
        if given and (not more or _NOTHING.match(more)):
            continue
        found.append({
            "key": f"unfounded {chapter_of(code)}", "code": code, "quote": quote,
            "ask": f"“{quote[:QUOTE]}”，可他得来的时候写的是“{source[:QUOTE]}”。{more[:QUOTE]}：多出来的从哪里来？" if given
            else f"“{quote[:QUOTE]}”，这是什么时候、从谁手里、怎么得来的？",
            "why": "读者记得他得来的时候是什么样子，前面却没有哪一句这样写过。补得出来路的，在用上它的这一行添半句，写明什么时候、怎么得来的；"
                   "补不出来，就只让他用手里真有的那些，后面靠着它的行也跟着改；别处已经写明的，settled 照抄那一句",
        })
    return found[:TRACED]
