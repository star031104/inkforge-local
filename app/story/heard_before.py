"""What a chapter is about to bring out, and who has been told it already.

On the sixteenth he laid his figures before the man in charge, to his face, and was sent off to ram earth for it.  On the
eighteenth he came running to the altar with the same figures, two quarters of an hour before the water, and nobody there
remembered, himself least of all: a reader asked why on earth he had waited so long.  The chapter of the sixteenth had been
in front of the planner, word for word.  A fact among two hundred reminds nobody; this one is held out to him with the names
of those who have heard it.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.calendar import leading_date
from app.story.cast import named_in, names_of
from app.story.clauses import pairs
from app.story.clock import clock_times
from app.story.lead_names import lead_of

TOLD_BEFORE = "这件事前面已经说过"
# Somebody says it aloud: 报, and not 报潮单 or 情报.
_TELLS = re.compile(r"(?<![情官])报(?!潮单|应|官|到|名)|说|告诉|告知|告发|禀|念|讲(?!定|和)|摊开|指认|揭|认下|承认|供出|提醒|警告|劝|答(?!应)")
# 此事未对人说, 瞒着没有说: that is no telling.
_KEPT = re.compile(r"(?:未|没有?|不曾|不肯|不敢|不|别)(?:再|当面|对|跟|向|和|同)?[^，。；]{0,4}(?:说|报|讲|告诉|提)|瞒|咽回|掖|没出口")
# 孟川对钟四娘说：…: who has heard it stands there.
_TO = re.compile(r"(?:对|跟|向|同|和|告诉|告知|报给|禀给|说给|讲给|提醒|警告|劝)$")
_CLAUSES = re.compile(r"[，；。！？\n]")
# So many pairs of characters in common, and so much of the shorter one, and it is the same matter; an hour named to the quarter is enough.
SHARED, SHARE = 6, 0.5
CHAPTERS, LONGEST = 2, 90
# What somebody heard longer ago than that, nobody asks him about any more.
LATELY = 6
# So many pairs in common with what was said then, and the sentence is about that.
TAKEN_UP = 3
# The page takes it up: 那天报过, 压下了, 早就说了.
_TAKEN_UP = re.compile(
    r"(?:说|报|讲|提|告诉|听|念|禀)过|(?:早就?|前[天日几]|昨[天日]|那[天日晚回]|上回|已经)[^。！？；\n]{0,12}(?:说|报|讲|禀|告诉|知道)|压[下着了住]了?|没有?(?:当真|理会|往上|上报|放在心上)|当耳旁风"
)


# 二十点四十分, 20:40
_MODERN = re.compile(r"(?:\d{1,2}|[一二三四五六七八九十]{1,3})(?:[:：]\d{2}|点(?:\d{1,2}分?|[一二三四五六七八九十]{1,3}分|半|[一三]刻))")


def _exact(text: str) -> set[str]:
    return {time.text for time, _start, _end in clock_times(text) if time.exact} | set(_MODERN.findall(text))


def _hearers(project: dict[str, Any], fact: dict[str, Any]) -> list[str]:
    """Whoever of the cast was told, the lead and the one who speaks left out."""
    text, tags = str(fact.get("text", "") or ""), "、".join(map(str, fact.get("tags") or []))
    lead = next(iter(names_of(lead_of(project))), "")
    found = _TELLS.search(text)
    before = text[: found.start()] if found else ""
    people = [
        (names_of(card)[0], max((before.rfind(name) + len(name) for name in names_of(card) if name in before), default=-1), card)
        for card in project.get("characters", []) or [] if isinstance(card, dict) and names_of(card)
    ]
    spoken_to = [name for name, end, card in people if end > 0 and any(_TO.search(before[:at.start()]) for alias in names_of(card) for at in re.finditer(re.escape(alias), before))]
    speaker = max((row for row in people if row[1] > 0 and row[0] not in spoken_to), key=lambda row: row[1], default=("", -1, None))[0]
    heard = spoken_to or [name for name, _end, card in people if name != speaker and (named_in(card, tags) or named_in(card, text))]
    return [name for name in heard if name not in (lead, speaker)]


def _same_matter(clause: str, text: str, names: set[str]) -> bool:
    if _exact(clause) & _exact(text):
        return True
    for name in names:
        clause, text = clause.replace(name, ""), text.replace(name, "")
    own = pairs(clause)
    shared = own & pairs(text)
    return len(shared) >= SHARED and len(shared) >= SHARE * len(own)


def heard_before(project: dict[str, Any], index: int, *planned: Any) -> str:
    """The line for a chapter that brings out what somebody in it has been told before; ``""`` for most of them.

    ``planned`` is what the chapter sets out to do, in the words of its route and its beat.
    """
    texts = [str(text or "") for text in planned]
    cast = [card for card in project.get("characters", []) or [] if isinstance(card, dict) and names_of(card)]
    names = {name for card in cast for name in names_of(card)}
    here = {names_of(card)[0] for card in cast if any(named_in(card, text) for text in texts)}
    claims = [clause for text in texts for clause in _CLAUSES.split(text) if _TELLS.search(clause) and not _KEPT.search(clause)]
    if not claims:
        return ""
    chapters, told = project.get("chapters", []) or [], {}
    for fact in (project.get("memory") or {}).get("facts", []) or []:
        text = str(fact.get("text", "") or "") if isinstance(fact, dict) else ""
        number = int(fact.get("valid_from_chapter", 0) or 0) if text else 0
        if not max(0, index - LATELY) < number <= index or not _TELLS.search(text) or _KEPT.search(text) or not any(_same_matter(claim, text, names) for claim in claims):
            continue
        who = _hearers(project, fact)
        if here & set(who):
            told[number] = (who, text)  # the last thing the chapter tells of it
    rows = []
    for number in sorted(told)[-CHAPTERS:]:
        who, text = told[number]
        day = leading_date(chapters[number - 1].get("story_date", "")) if number <= len(chapters) else ""
        when = re.sub(r"^[^月]*年", "", day) or "前面"
        rows.append(f"{when}当着{'、'.join(who)}，“{text.rstrip('。')[:LONGEST]}”")
    return (
        f"{TOLD_BEFORE}：{'；'.join(rows)}。这一章再说出来，要写明白：听过的人这几天拿它怎么办了（压下了，不信，还是去查过，照他的为人），"
        "说的人为什么到今天才在这里又说；听过的人不能像头一回听见"
    ) if rows else ""


def takes_it_up(line: str, text: str) -> bool:
    """Whether ``text`` remembers that it has been said before: in one sentence with somebody who heard it, or with the matter itself."""
    who = {name for names in re.findall(r"当着([^，“]+)，“", line) for name in names.split("、")}
    matter = pairs("".join(re.findall(r"“([^”]*)”", line)))
    return any(
        _TAKEN_UP.search(sentence) and (any(name in sentence for name in who) or len(matter & pairs(sentence)) >= TAKEN_UP)
        for sentence in re.split(r"[。！？；\n]", text)
    )
