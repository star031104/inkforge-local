"""Drop author guidance whose own chapter range has already passed.

"前三章只推进…" is a rule for the opening.  Left in place it keeps steering
chapter 20.  Only sentences that name their range expire; everything else is
returned exactly as written, and the stored text is never changed.
"""
from __future__ import annotations

import re

_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_NUMBER = r"([0-9]{1,4}|[零一二两三四五六七八九十百]{1,6})"
_RANGES = (
    re.compile(rf"前\s*{_NUMBER}\s*章"),
    re.compile(rf"第?\s*(?:[0-9]{{1,4}}|[零一二两三四五六七八九十百]{{1,6}})\s*章?\s*(?:-|—|–|~|～|至|到)\s*第?\s*{_NUMBER}\s*章"),
)
# The sentence also says what happens afterwards, so part of it still applies.
_CONTINUES = re.compile(r"(之后|以后|此后|后续|后面|往后|起[，,]|开始)")


def chinese_number(text: str) -> int:
    """``"12"`` / ``"十二"`` / ``"一百零三"`` → int (0 when unreadable)."""
    if text.isdigit():
        return int(text)
    total = current = 0
    for char in text:
        if char == "百":
            total += (current or 1) * 100
            current = 0
        elif char == "十":
            total += (current or 1) * 10
            current = 0
        elif char in _DIGITS:
            current = _DIGITS[char]
        else:
            return 0
    return total + current


def _last_chapter(sentence: str) -> int:
    ends = [chinese_number(match.group(1)) for pattern in _RANGES for match in pattern.finditer(sentence)]
    return max(ends, default=0)


def active_guidance(text: object, chapter_number: int) -> str:
    """``text`` without the sentences that only covered earlier chapters."""
    source = str(text or "")
    kept = []
    for sentence in re.split(r"(?<=[。！？；;\n])", source):
        end = _last_chapter(sentence)
        if end and end < chapter_number and not _CONTINUES.search(sentence):
            continue
        kept.append(sentence)
    return "".join(kept).strip()
