"""Take out of a correction the people of whom it only says that they did not answer.

Asked for a passage in which one sees who answers and who does not, the editor
went round the hall: the clerk did not hurry him, the woman said nothing, the
prefect did not take it up either, the inspector did not open his mouth; and
round it again in the next change, and in the one after that.  One silence is
an answer.  Four of them are a roll-call of people who have nothing to do.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.writing.worn_words import CHAPTER_SILENCES, silences_in

_SPOKEN = re.compile(r"“[^”]*”?|「[^」]*」?|『[^』]*』?")
_SEGMENT = re.compile(r"[^。！？；\n]+[。！？；]?")
# What the whole sentence comes to: 站在案侧，没有开口. With something done after it, it is no silence but an answer.
_HUSH = re.compile(
    r"(?:没(?:有人|有|人)?(?:再|敢|去|来|立刻|马上)?(?:答话|答|接话|接|说话|作声|吭声|出声|应声|应|搭话|搭腔|开口|催|拦|劝|上前|挪步|挪窝|动)"
    r"|不(?:说话|作声|吭声|出声|答话|答|应声))(?:他|她)?$"
    r"|^[^，]{0,4}静(?:着|了?下来|了(?:一息|一阵|片刻|一会儿))$"
)
# 可这话不能当众说，他只把册子按住，没动: he has his reason, and that is what is being told.
_REASON = re.compile(r"可|但|却|怕|知道|心里|想|明白|不能|不敢|只好|只得|因")
_ALIKE = 5


def _segments(text: str) -> list[tuple[int, int, bool]]:
    """``(start, end, whether it only says that somebody kept quiet)`` for each part of a sentence that stands by itself."""
    masked = _SPOKEN.sub(lambda match: "※" * len(match.group()), text)
    found = []
    for match in _SEGMENT.finditer(masked):
        body = match.group().rstrip("。！？；").strip()
        found.append((match.start(), match.end(), bool(_HUSH.search(body)) and "※" not in body and not _REASON.search(body)))
    return found


def _asked_for(segment: str, wanted: str) -> bool:
    """Whether the finding names what stands here: then it is no bystander."""
    return any(segment[place:place + _ALIKE] in wanted for place in range(len(segment) - _ALIKE + 1))


def _without(text: str, surplus: list[tuple[int, int]]) -> str:
    """``text`` without these parts; what now ends a sentence gets the stop of the one that went."""
    for start, end in reversed(surplus):
        before, gone, after = text[:start], text[start:end], text[end:]
        if gone.endswith(("。", "！", "？")) and before.endswith("；"):
            before = before[:-1] + "。"
        text = before + after
    return text


def quieter(draft: str, findings: Sequence[dict[str, Any]], edits: list[Any], replaced: Sequence[str]) -> list[Any]:
    """The ``edits`` with one more silence each at the most, and with none where the chapter has had its share.

    ``replaced`` is what each of them takes the place of: a silence that stood
    there may stay.  A change that would come to nothing is left as it is.
    """
    room = max(0, CHAPTER_SILENCES - silences_in(draft))
    result: list[Any] = []
    for raw, old in zip(edits, replaced, strict=True):
        text = str(raw.get("text") or "") if isinstance(raw, dict) else ""
        numbers = raw.get("n") if text and isinstance(raw.get("n"), list) else []
        wanted = "".join(
            str(findings[number - 1].get(key) or "") for number in numbers if isinstance(number, int) and 0 < number <= len(findings)
            for key in ("message", "suggestion", "authority", "confirmed")
        )
        silent = [
            (start, end) for start, end, hush in _segments(text)
            if hush and text[start:end].strip("。！？；") not in old and not _asked_for(text[start:end].strip("。！？；"), wanted)
        ]
        stay = min(1, room)
        kept = _without(text, silent[stay:]) if silent[stay:] else text
        room -= min(stay, len(silent))
        result.append({**raw, "text": kept} if kept != text and kept.strip() else raw)
    return result
