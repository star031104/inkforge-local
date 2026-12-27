"""What a corrected chapter lost and gained that nobody had asked for.

Fifty-one entries were done by the editor of a chapter, and most of them well.
But the entry says what is to change, and whoever checks it looks for that.  A
sentence went out along with the one that was to go, and what was to be said
more shortly was said shortly, and stood three paragraphs further down as well.
None of this was asked about, so nobody saw it.

A program can lay the old sentences beside the new ones, and find words that
now stand twice.  Whether a sentence that went is still said somewhere, and who
asked for the one that came, a reader has to say, line by line.  What comes out
goes back to the editor as entries of its own, and the text he had stays when
that comes to nothing.

A sentence of which most still stands was changed, neither lost nor brought in.
Twelve times a reader called one new in which three characters were other ones,
and the editor, told to take it out, took out what the chapter had always had.
Nor is he asked what is news in a line that somebody wanted: the third step, the
hour he had missed, the salt in the basket were what the list had asked for.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from difflib import SequenceMatcher
from typing import Any

from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.story.evidence import split_draft_units

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# So many characters in one piece are no accident, and an echo in the next lines is meant.
TWICE, NEAR = 7, 2
# So much of a sentence, in pieces of so many characters, stands in the other version of its place: it was only changed.
CHANGED, PIECE = 0.6, 3
# More than this many afterthoughts on one chapter, and the editor writes it anew.
MOST = 4
SHOWN = 90
NOWHERE, ELSEWHERE = "没有", "别处"
_MARKS = re.compile(r"\W+")
_NEW = re.compile(r"添\s*(\d+)")

SIDES_SYSTEM = f"""一章小说照要求改过几处，别的字都没有动。你把每一处的旧句子和新句子对一遍，只答三样：少了什么，多了什么，是谁要求的。写得好不好不归你管。
“去1”“去2”是原来有、现在没有了的句子；“添1”“添2”是原来没有、现在有的句子；没有编号的，是没有动的，或者只改了几个字的，不用答。
gone：每个“去”答一条。
- now：它说的那件事，现在是哪一句在说，写那一句的编号，例如“添2”；没有编号的句子还说着，写“{ELSEWHERE}”；哪里都没有了，写“{NOWHERE}”。
- by：是哪一条要求叫把它删掉、压短、改掉的，写要求前面的数字；没有一条要求过，写 0。
come：每个“添”答一条。
- by：它是照哪一条要求写的，写要求前面的数字。要求只说了要做到什么、没有给原话的，为做到它写的句子也算；只为了把改过的地方前后接上，写接上的是哪一条；没有一条要它，写 0。
只返回 JSON：{{"gone":[{{"n":1,"now":"{NOWHERE}","by":0}}],"come":[{{"n":1,"by":1}}]}}"""

_TEXT, _NUMBER = {"type": "string"}, {"type": "integer"}
SIDES_SCHEMA = object_schema({
    "gone": {"type": "array", "items": object_schema({"n": _NUMBER, "now": _TEXT, "by": _NUMBER}, ["n", "now", "by"])},
    "come": {"type": "array", "items": object_schema({"n": _NUMBER, "by": _NUMBER}, ["n", "by"])},
}, ["gone", "come"])


def _packed(text: str) -> str:
    return _MARKS.sub("", text)


def _sentences(text: str) -> list[str]:
    return [sentence.strip() for _id, _start, sentence in split_draft_units(text) if _packed(sentence)]


def said_twice(old: str, new: str, asked: str) -> list[tuple[str, str, str]]:
    """``(words, new sentence, the other one)``: what a new sentence says that stands in the chapter already.

    Not what the old text said twice, what ``asked`` quotes, or the echo of a line that is close by.
    """
    before, wanted, sentences = _packed(old), _packed(asked), _sentences(new)
    known = {_packed(sentence) for sentence in _sentences(old)}
    packed = [_packed(sentence) for sentence in sentences]
    found: list[tuple[str, str, str]] = []
    for place, own in enumerate(packed):
        if own in known:
            continue
        for other, text in enumerate(packed):
            if abs(other - place) <= NEAR or (other < place and text not in known):
                continue  # close by; or both are new, and the first of them has told it
            match = SequenceMatcher(None, own, text, autojunk=False).find_longest_match(0, len(own), 0, len(text))
            words = own[match.a:match.a + match.size]
            if len(words) >= TWICE and before.count(words) < 2 and words not in wanted:
                found.append((words, sentences[place], sentences[other]))
                break
    return found


def _only_changed(sentence: str, other: str) -> bool:
    """Whether most of ``sentence`` stands in ``other``, the old or the new version of the same place."""
    own = _packed(sentence)
    blocks = SequenceMatcher(None, own, _packed(other), autojunk=False).get_matching_blocks()
    return sum(block.size for block in blocks if block.size >= PIECE) >= CHANGED * len(own)


def _parts(row: dict[str, Any]) -> tuple[list[str], list[str]]:
    """The sentences of a changed place that went, and those that came; not those with a few other words."""
    was, now = str(row["was"]), str(row["text"])
    old, new = _sentences(was), _sentences(now)
    return (
        [line for line in old if line not in new and not _only_changed(line, now)],
        [line for line in new if line not in old and not _only_changed(line, was)],
    )


async def not_asked_for(
    asked: list[str], rows: list[dict[str, Any]], naming: str, settings: dict[str, Any], completion: Completion
) -> list[str]:
    """What the changes took out or brought in on their own, each as something an editor can put right."""
    gone: list[str] = []
    come: list[str] = []
    shown: list[str] = []
    for number, row in enumerate(rows, start=1):
        went, came = _parts(row)
        if not went and not came:
            continue
        lines = [f"【第 {number} 处】原来："]
        for line in _sentences(str(row["was"])):
            if line in went:
                gone.append(line)
            lines.append(f"去{len(gone)}：{line}" if line in went else f"　　{line}")
        lines.append("现在：" if row["text"].strip() else "现在：（整个删掉了）")
        for line in _sentences(str(row["text"])):
            if line in came:
                come.append(line)
            lines.append(f"添{len(come)}：{line}" if line in came else f"　　{line}")
        shown.append("\n".join(lines))
    if not shown:
        return []
    found: list[str] = []

    def validate(result: dict[str, Any]) -> None:
        found.clear()
        faults: list[str] = []
        went = {row.get("n"): row for row in result.get("gone") or [] if isinstance(row, dict)}
        came = {row.get("n"): row for row in result.get("come") or [] if isinstance(row, dict)}
        for number, line in enumerate(gone, start=1):
            row = went.get(number) or {}
            now, by = str(row.get("now", "") or "").strip(), row.get("by")
            new = _NEW.search(now)
            if not isinstance(by, int) or not 0 <= by <= len(asked) or not (new or now in (NOWHERE, ELSEWHERE)):
                faults.append(f"去{number} 没有答对：now 写“添几”“{ELSEWHERE}”或者“{NOWHERE}”，by 写要求的数字")
            elif new and not 0 < int(new[1]) <= len(come):
                faults.append(f"去{number} 的 now 写的“{now}”没有这一句")
            elif now == NOWHERE and not by:
                found.append(f"原来的“{line[:SHOWN]}”没有人要求删，改稿的时候丢了。放回它原来的地方，字句照旧，别的不动。")
        for number, line in enumerate(come, start=1):
            row = came.get(number) or {}
            by = row.get("by")
            if not isinstance(by, int) or not 0 <= by <= len(asked):
                faults.append(f"添{number} 没有答对：by 写要求的数字")
            elif not by:
                found.append(f"“{line[:SHOWN]}”没有人要求添，是改稿的时候多出来的。去掉它；去掉以后前后接不上，只留接得上的那几个字。")
        if faults:
            raise ValueError("；".join(faults[:5]))

    try:
        await completion(
            settings,
            [{"role": "system", "content": SIDES_SYSTEM}, {"role": "user", "content": "\n\n".join(part for part in (
                naming, "【要求】\n" + "\n".join(f"{number}. {line}" for number, line in enumerate(asked, start=1)), *shown,
            ) if part)}],
            temperature=0.1, max_tokens=300 + 40 * (len(gone) + len(come)), timeout_seconds=180, workload="audit",
            schema=SIDES_SCHEMA, validate=validate, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - the audit reads the whole chapter after this
        if not recoverable_model_error(exc):
            raise
        return []
    return found
