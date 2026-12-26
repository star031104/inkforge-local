"""Drop author guidance whose own chapter range has already passed.

"前三章只推进…" is a rule for the opening.  Left in place it keeps steering
chapter 20.  Only what names its range expires, together with what plainly
belongs to it: 前三章只推进三件事：甲；乙；丙。暂不揭示丁。 is one rule in four
pieces.  When only the first piece went, chapter 8 of a draft was still told
that the debt collector is about to call and that the lead may not begin to
measure yet.  Everything else is returned exactly as written, and the stored
text is never changed.
"""
from __future__ import annotations

import re

_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_NUMBER = r"([0-9]{1,4}|[零一二两三四五六七八九十百]{1,6})"
_OPENING = rf"(?:前|开篇|开头|最初|头)\s*的?\s*{_NUMBER}\s*章"
_RANGES = (
    re.compile(_OPENING),
    re.compile(rf"第?\s*(?:[0-9]{{1,4}}|[零一二两三四五六七八九十百]{{1,6}})\s*章?\s*(?:-|—|–|~|～|至|到)\s*第?\s*{_NUMBER}\s*章"),
)
# The sentence also says what happens afterwards, so part of it still applies.  醒来以后 and 开始适应 do not.
_CHAPTER = re.compile(rf"第\s*{_NUMBER}\s*章")
_CONTINUES = re.compile(
    rf"(?:^|[，,、：:\s])(?:之后|以后|此后|后续|后面|往后|再往后)|章\s*(?:之后|以后|后)|{_CHAPTER.pattern}\s*(?:起|开始)"
)
_PARTS = re.compile(r"[^；;]+[；;]?|[；;]")
# 暂不揭示 behind a rule for the first chapters is meant for the same chapters.
_FOR_NOW = re.compile(r"^\s*(?:这几章|这一段|此时|目前)?(?:暂时?|先|尚|还)(?:不|别|勿|缓)")
# 前三章：… covers the whole paragraph.
_LABEL = re.compile(rf"^\s*[【（(]?{_OPENING}[】）)]?\s*[：:]")
OPENING_LABEL = "前三章："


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
    """``text`` without what only covered earlier chapters."""
    kept = []
    for paragraph in re.split(r"(?<=\n)", str(text or "")):
        label = _LABEL.search(paragraph)
        labelled = bool(label) and _last_chapter(label.group()) < chapter_number
        over = False
        for sentence in re.split(r"(?<=[。！？])", paragraph):
            over = labelled or (over and bool(_FOR_NOW.search(sentence)))
            for part in _PARTS.findall(sentence):
                end = _last_chapter(part)
                if end or _CHAPTER.search(part):
                    over = 0 < end < chapter_number and not _CONTINUES.search(part)
                if not over:
                    kept.append(part)
    return "".join(kept).strip()


def opening_focus(text: object) -> str:
    """What a model wrote for the first chapters, marked as such when it does not say so itself."""
    focus = str(text or "").strip()
    return focus if not focus or _last_chapter(focus) else f"{OPENING_LABEL}{' '.join(focus.split())}"
