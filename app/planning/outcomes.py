"""Who acted on somebody's word, and whether the reader ever hears what came of it.

The listener was brought in because the lead talks sixty-two families into
leaving their work for a small tide, and no chapter says whether that tide
came.  He heard the volume twice and asked a score of good questions, and
this one was never among them: his questions go to what strikes him, and what
is missing altogether strikes nobody.  So he makes a list first, chapter by
chapter, of what was done on somebody's word, staked, foretold and agreed
upon, each with what the reader is waiting to hear of it and with the words
that tell him.  Whatever has no such words is asked by the program.

Asked only how it ended, he wrote 当场照做: that she did as she was told is
what she decided, and the tide had not come yet.  Hence the question the words
have to answer, and no words of agreement for an answer.
"""
from __future__ import annotations

import re
from typing import Any

from app.llm.json_schemas import object_schema
from app.planning.conflicts import line_with
from app.planning.doubts import Row, chapter_of
from app.story.evidence import verify_quote

LISTED, MOST = 12, 4
# What is agreed upon while a volume closes comes due in the next one, or stays with the reader.
CLOSING = 2
QUOTE = 40

# He did as he was told, she agreed, they nodded: decided upon, and nothing has come of it yet.
_AGREED = re.compile(r"(?<![不没有未])(?:照做|照办|照着做|答应|应下|应承|应允|点头|同意|肯)(?:了|下来|他|她|此事)?$")

_TEXT = {"type": "string"}
WAITS_SCHEMA = {
    "type": "array", "maxItems": LISTED, "items": object_schema({"code": _TEXT, "quote": _TEXT, "awaits": _TEXT, "outcome": _TEXT}),
}


def _told(outcome: str, quote: str, own: str, rows: list[Row]) -> bool:
    """Whether those words stand in that chapter or a later one, in the line or in what it is bound to.

    What was done is not what came of it: words out of the quote itself or in
    front of it do not count, and neither does a sentence that ends in
    somebody's agreeing.
    """
    if not outcome or _AGREED.search(outcome.rstrip("。；，、！ ")) or verify_quote(quote, outcome, 0.75)["verified"]:
        return False
    for code, label, text in rows:
        after = text.partition(quote)[2] if code == own and quote in text else text
        if chapter_of(code) >= chapter_of(own) and verify_quote(f"{label}：{after}", outcome, 0.75)["verified"]:
            return True
    return False


def untold(raw: Any, rows: list[Row]) -> list[dict[str, str]]:
    """A question for each thing on the list nobody hears the end of, one for a chapter."""
    listed = raw.get("waits") if isinstance(raw, dict) else None
    by_code, found = {code: (label, text) for code, label, text in rows}, []
    last = max((chapter_of(code) for code in by_code), default=0) - CLOSING
    for item in listed if isinstance(listed, list) else []:
        if not isinstance(item, dict):
            continue
        quote, awaits, outcome = (str(item.get(key, "") or "").strip() for key in ("quote", "awaits", "outcome"))
        code = line_with(quote, str(item.get("code", "") or "").strip().strip("[]"), by_code)
        if not code or chapter_of(code) > last or _told(outcome, quote, code, rows):
            continue
        if any(chapter_of(other["code"]) == chapter_of(code) for other in found):
            continue
        found.append({
            "key": f"untold {chapter_of(code)}", "code": code, "quote": quote,
            "ask": f"“{quote[:QUOTE]}”，后来怎样了？{awaits[:QUOTE] or '说的那件事来没来、准不准、成没成，照着做的人因此得了什么、丢了什么？'}",
            "why": "人已经照着做了，或者话已经放出去了，读者等的就是结果，这一卷里却没有一章讲到。就在当天见分晓的，写在这一章“事件”的末尾，半句就够；"
                   "过几天才见分晓的，写进到了那一天的那一章；要到后面的卷才见分晓的，settled 照抄写明它的那一句",
        })
    return found[:MOST]
