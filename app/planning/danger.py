"""The greatest danger of a book: told early, with its measure, and never banned.

What the lead does has weight only for a reader who knows what is coming: how
much earlier the water will be there, and who will be standing in its way.  A
plan loses exactly that.  In five plans of one book a man measured the water
for ten chapters, and no chapter said why.  So the sheet has to place it with
its number, the program puts it in when the model has not, and a chapter that
is about to be written gets it as a task as long as no page has told it.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.planning.comparisons import (
    NUMERALS,
    SENTENCES,
    closing_words,
    direction_lines,
    same_way,
    stands_for,
    wanted_lines,
)
from app.planning.validation import _chinese_bigrams
from app.story.anchors import glosses, lead_past, reader_anchors, without_gloss
from app.story.cast import cast_names
from app.story.core_facts import core_facts, is_hidden

# By the last of these chapters the reader has to know it.
OPENING_CHAPTERS = 3
# A task a chapter was given and did not take is given once more, not at once.
GIVEN_LATELY, GIVEN_AT_MOST = 2, 2
PASSAGE_CHARS = 140
LEARNS_CHARS = 160
# On a page the day and the distance stand so many sentences apart: sentences are short there.
CLOSE_BY = 4
_AMOUNT = re.compile(rf"(?P<count>[{NUMERALS}])[{NUMERALS}个]*(?P<unit>[^{NUMERALS}个，。！？；：\s]{{1,3}})")
# 早上抄了一个多时辰 is a morning, not a distance.
_TIME_OF_DAY = re.compile(r"[清一大明]早|早[上饭先就年晨间已朝]|[今昨明傍夜当]晚|晚[上饭间年辈]")
_LABEL = re.compile(r"^(?:【[^】]*】|[\s\d.、]+)+")
# On a page a man reckons before he knows which of two hours is right: 两边差着十一刻.
_APART = "差"

# 不得提前写出 is how a ban begins, not a word about the tide; what he may not say to others stays banned.
_AHEAD = re.compile(r"(?:提前|过早)(?=[写揭说透兑让完出发知交给把将有公表解讲])")
_SAID_ALOUD = re.compile(r"(?:让|叫|使|由)[^，。；！？\n]{0,16}(?:说出|说破|说起|公开|告诉|告知|当众|当场|惊动|透露|声张|承认|交给)")
THOUGHTS = "（主角心里的推算和担心可以写，读者早就知道；只是还没有证实，也没有当众说破）"


def _author(project: dict[str, Any]) -> str:
    return str(project.get("production_spec", "") or project.get("premise", "") or "")


def greatest_danger(project: dict[str, Any]) -> tuple[str, str, str]:
    """``(line, clause, direction)`` of what the author says about the day everything runs towards.

    Empty when there is no such day, no such line, or when the reader is only
    to find out later.  A fact that calls the thing by another name, 真潮 where
    the author wrote 大潮, is known by the author's clause it stands for.
    """
    day = closing_words(project)
    facts = [str(item["line"]) for item in core_facts(project) if not is_hidden(project, item, 1)] if day else []
    plain = (
        (line, clause, word) for line in facts for _sentence, clause, word in direction_lines(line)
        if day & _chinese_bigrams(clause)
    )
    renamed = (
        (line, clause, word) for _sentence, clause, word in wanted_lines(project, _author(project))
        if day & _chinese_bigrams(clause) for line in facts if stands_for(line, clause, word)
    )
    return next(plain, None) or next(renamed, ("", "", ""))


def _measure(clause: str, direction: str) -> str:
    """How much it differs, 一个多时辰, or the end of a clause that gives no number."""
    clause = without_gloss(clause)
    how_much = clause.partition(direction)[2].lstrip("来到了出")
    return how_much if 2 <= len(how_much) <= 12 else clause[-12:]


def tells(text: Any, clause: str, direction: str, day: Iterable[str] = ()) -> bool:
    """Whether a text says which way it differs and by how much; on a page, with the day named close by.

    A page may give the figure behind the author's words, 十一刻 for 一个多时辰（十一刻）.
    With the gloss taken for a part of the words themselves, no text of the
    whole book had ever told the danger.
    """
    mark = _measure(clause, direction)
    amount = _AMOUNT.search(mark)
    how_much = f"{amount['count']}[^，。！？；：]{{0,3}}{re.escape(amount['unit'])}" if amount else re.escape(mark)
    if figures := [re.escape(gloss) for gloss in glosses(clause) if _AMOUNT.search(gloss)]:
        how_much = f"(?:{'|'.join([how_much, *figures])})"
    way = "|".join([*same_way(direction), *([_APART] if day else [])])
    said = re.compile(rf"(?:{way})[^。！？；\n]{{0,8}}?{how_much}|{how_much}[^。！？；\n]{{0,6}}?(?:{way})") if amount else re.compile(how_much)
    sentences, day = SENTENCES.findall(_TIME_OF_DAY.sub("", str(text or ""))), set(day)
    return any(
        said.search(sentence) and (not day or day & _chinese_bigrams("".join(sentences[max(0, place - CLOSE_BY):place + CLOSE_BY + 1])))
        for place, sentence in enumerate(sentences)
    )


def danger_passage(project: dict[str, Any]) -> str:
    """The author's own words for it, with the sentences before that say when it is and who will be there."""
    line, clause, direction = greatest_danger(project)
    for paragraph in _author(project).splitlines() if line else []:
        sentences = [_LABEL.sub("", part).strip() for part in SENTENCES.findall(paragraph)]
        place = next((
            number for number, sentence in enumerate(sentences) if stands_for(sentence, clause, direction)
        ), None)
        if place is None:
            continue
        passage = sentences[place]
        for sentence in reversed(sentences[:place]):
            if len(sentence) + len(passage) > PASSAGE_CHARS:
                break
            passage = f"{sentence}{passage}"
        return passage if len(passage) <= PASSAGE_CHARS else line
    return line


def kept_in_mind(project: dict[str, Any], past_too: bool = True) -> list[dict[str, Any]]:
    """What no cut may take off a page: the reader's anchors, what weighs on the lead, who will stand in the way of the danger.

    Every item has its ``text``, and the ``words`` one of which is enough to
    call it to mind; the danger has none, there every part of it counts.
    Without ``past_too`` the page belongs to a chapter that had no use for what weighs on him.
    """
    kept, past, passage = reader_anchors(project, cast_names(project)), lead_past(project), danger_passage(project)
    if past and not past_too:
        kept = [item for item in kept if not set(item["words"]) & set(past["words"])]
    elif past and (same := next((item for item in kept if set(item["words"]) & set(past["words"])), None)):
        same["words"] = list(dict.fromkeys([*same["words"], *past["words"]]))
    elif past and past["words"]:
        kept.append(past)
    return [*kept, *([{"text": passage, "words": []}] if passage else [])]


def danger_duty(project: dict[str, Any]) -> dict[str, str]:
    """What a beat sheet has to place in its first chapters; empty for a book without one."""
    line, clause, direction = greatest_danger(project)
    if not line:
        return {}
    passage = danger_passage(project)
    return {
        "text": (
            f"第1-{OPENING_CHAPTERS}章就让读者明白全书最大的危险，往后每一章才有分量；reader_learns 里写明差多少、那天谁会在那里"
            f"（主角知道几分、有没有把握，照作者原文；旁人还不知道）：{passage}"
        ),
        "part": passage, "line": line, "clause": clause, "direction": direction,
    }


def untold(rows: list[dict[str, Any]], duty: dict[str, str]) -> bool:
    """Whether none of the first chapters lets the reader know it with its measure."""
    return bool(duty.get("clause")) and not any(
        tells(row.get("reader_learns"), duty["clause"], duty["direction"]) for row in rows if int(row["number"]) <= OPENING_CHAPTERS
    )


def tell_danger(rows: list[dict[str, Any]], duties: Iterable[dict[str, str]]) -> None:
    """Put it by code into the chapter that has taken it on, or the second one, when no first chapter says it."""
    first = [row for row in rows if int(row["number"]) <= OPENING_CHAPTERS]
    for duty in duties:
        if not first or not untold(rows, duty):
            continue
        row = next((item for item in first if duty["code"] in item.get("covers", [])), first[min(1, len(first) - 1)])
        learns = str(row.get("reader_learns", "") or "").rstrip("。；")
        told = next((text for text in (duty["part"], duty["line"]) if len(learns) + len(text) < LEARNS_CHARS), "")
        row["reader_learns"] = "；".join(part for part in (learns, told) if part) if told else duty["line"]


def keep_told(project: dict[str, Any], rows: list[dict[str, Any]], before: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The first chapters after a correction, with the danger told again where a new wording has lost it."""
    _line, clause, direction = greatest_danger(project)
    if not clause or any(tells(row.get("reader_learns"), clause, direction) for row in rows):
        return rows
    had = {
        int(row["number"]): row["reader_learns"] for row in before if tells(row.get("reader_learns"), clause, direction)
    }
    return [{**row, "reader_learns": had[int(row["number"])]} if int(row["number"]) in had else row for row in rows]


def danger_task(project: dict[str, Any], index: int, lesson: str = "") -> str:
    """A task for chapter ``index + 1`` as long as no page has told the danger; "" once it is known.

    ``lesson`` is what the chapter's own route lets the reader learn.  A
    chapter of the opening that will tell it leaves the one before in peace.
    """
    line, clause, direction = greatest_danger(project)
    if not line or index < 1 or tells(lesson, clause, direction):
        return ""
    chapters, day = project.get("chapters", [])[:index], closing_words(project)
    if any(tells(chapter.get("content"), clause, direction, day) for chapter in chapters):
        return ""
    given = [
        number for number, chapter in enumerate(chapters) if isinstance(chapter.get("plan"), dict) and chapter["plan"].get("danger")
    ]
    if len(given) >= GIVEN_AT_MOST or (given and index - given[-1] <= GIVEN_LATELY):
        return ""
    planned = [route for volume in project.get("planning", {}).get("volumes", [])[:1] for route in volume.get("chapters", [])]
    if any(
        index + 1 < int(route.get("number", 0) or 0) <= OPENING_CHAPTERS and tells(route.get("reader_learns"), clause, direction)
        for route in planned
    ):
        return ""
    return (
        f"全书最大的危险，读者还没有弄明白：{danger_passage(project)}用主角眼前正在做的事把它带出来，说清差多少、那天谁会在那里；"
        "他有几分把握、跟谁说过，照前文"
    )


def with_danger(project: dict[str, Any], bible: dict[str, Any]) -> list[dict[str, Any]]:
    """The reader's anchors with the greatest danger first; its day alone does not say what goes wrong on it."""
    anchors = [item for item in bible.get("reader_anchors") or [] if isinstance(item, dict)]
    line, clause, direction = greatest_danger({**project, "planning": {**project.get("planning", {}), "master": bible}})
    if not line or any(tells(item.get("text"), clause, direction) for item in anchors):
        return anchors
    return [{"text": line, "words": [_measure(clause, direction)]}, *anchors]


def let_him_think(lines: list[str], project: dict[str, Any]) -> list[str]:
    """Bans of a plan that would also keep the greatest danger from the reader, told where they end.

    不得提前写出大潮提前的推算 is meant for the day it comes true.  A writer
    who takes it at its word lets the lead measure the water for twenty
    chapters without a reason.
    """
    _line, _clause, direction = greatest_danger(project)
    if not direction:
        return lines
    day = closing_words(project)

    def muzzles(text: str) -> bool:
        bare = _AHEAD.sub("", text)
        return (
            any(word in bare for word in same_way(direction)) and bool(day & _chinese_bigrams(bare)) and not _SAID_ALOUD.search(bare)
        )

    return [f"{text.rstrip('。')}{THOUGHTS}" if THOUGHTS not in text and muzzles(text) else text for text in lines]
