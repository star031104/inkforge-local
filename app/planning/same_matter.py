"""One matter told in two chapters near each other.

On the day the first copies fall due the creditor counts six books, four of
them worth nothing, and gives the lead three days more.  Three days later he
counts the same six books and says the same of them: that was what the later
chapter had been planned for, and whoever planned the earlier one had been
shown its event up to the sixtieth character.  Chapters that are alike as a
whole are judged in ``repeats``; these two have nothing in common but one
scene.  So clause is laid beside clause, by the pairs of characters hardly
any other chapter uses, and a model is asked only about what stands out, with
both sides before it.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator
from typing import Any, NamedTuple

from app.planning.scenes import PASSING
from app.planning.validation import _chinese_bigrams, character_name_bigrams
from app.planning.whole_route import route_lines

NEAR = 3
# So many rare pairs two texts share, and so much of the shorter one, when they tell one matter: a scene and a clause of
# a later event; two scenes; two clauses.
SPENT, SPENT_SHARE = 8, 0.28
PLAYED, PLAYED_SHARE = 14, 0.18
TWICE, TWICE_SHARE = 7, 0.25
# What one chapter in three of a volume, or one in five of the book, speaks of is their daily work and tells nothing about two of them.
USUAL_IN, IN_VOLUME, IN_BOOK = 3, 3, 5
MOST_DOUBTS, SHOWN = 4, 70
PLAYED_IN = ("want", "obstacle", "choice", "outcome", "tells")
PLANNED_IN = ("goal", "conflict", "turning_point", "ending_hook")
_CLAUSE, _PART, _HAN = re.compile(r"[^。；！？\n]+"), re.compile(r"[^。；，！？\n]+"), re.compile(r"[\u3400-\u9fff]+")
# 私记与推算另纸: two things, and one of them may go.
_AND = re.compile(r"(以及|连同|[、与和及])")
# A paper, a plate, a book is brought out there; and so many characters two pieces have in common make them the same thing.
_BRINGS_OUT, SAME_THING = re.compile(r"[亮摆拿掏取抽交呈抖摸]出|摊(?![子派主贩位牌])|[递交亮]给|[拆打翻]开|呈[上案堂]|念[出给]"), 4
# How a thing is held or handed over is no part of its name.
_HOW = frozenset({"左手", "右手", "双手", "一并", "当众", "当面", "当堂", "当场"})
# 袖中 in front of 推算另纸 goes with it; 推算另纸摊在石上 has the verb of the line behind it, and stays for somebody who can write.
MODIFIER = 2


class Played(NamedTuple):
    """A clause of what chapter ``chapter`` is planned to be, the line of a scene of ``seen_in`` that has it already, and how that scene ended."""

    chapter: int
    planned: str
    seen_in: int
    said: str
    outcome: str


def _usual(texts: Iterable[str], names: set[str], one_in: int = IN_VOLUME) -> set[str]:
    bags = [_chinese_bigrams(text) for text in texts]
    spread = Counter(word for bag in bags for word in bag)
    return names | {word for word, count in spread.items() if count > max(USUAL_IN, len(bags) // one_in)}


def _staged(scene: dict[str, Any]) -> str:
    return "。".join(str(scene.get(key, "") or "") for key in PLAYED_IN)


def _scenes(chapter: dict[str, Any]) -> list[dict[str, Any]]:
    plan = chapter.get("plan")
    return [scene for scene in plan.get("scenes") or [] if isinstance(scene, dict)] if isinstance(plan, dict) else []


def _planned(chapter: dict[str, Any]) -> str:
    route = chapter.get("route") if isinstance(chapter.get("route"), dict) else {}
    return "。".join([*(str(route.get(key, "") or "") for key in PLANNED_IN), *(str(text) for text in route.get("must_keep") or [])])


def _clauses(text: Any, usual: set[str]) -> Iterator[tuple[str, set[str]]]:
    for found in _CLAUSE.finditer(str(text or "")):
        if words := _chinese_bigrams(found[0]) - usual:
            yield found[0].strip(), words


def _events(volume: dict[str, Any]) -> dict[int, str]:
    return {int(item["number"]): str(item.get("event", "") or "") for item in volume.get("beats") or []}


def spent_early(project: dict[str, Any], volume: dict[str, Any], number: int, scenes: list[dict[str, Any]]) -> list[str]:
    """The scenes of chapter ``number`` that play what a chapter behind it is there for, each with the words of both."""
    events = _events(volume)
    usual = _usual(events.values(), character_name_bigrams(project)) | _chinese_bigrams(events.get(number, ""))
    found = []
    for place, scene in enumerate(scenes, start=1):
        said = _chinese_bigrams(_staged(scene))
        best = max((
            (len(words & said), -later, clause) for later in range(number + 1, number + 1 + NEAR)
            for clause, words in _clauses(events.get(later), usual)
            if len(words & said) >= max(SPENT, SPENT_SHARE * len(words))
        ), default=None)
        if best:
            found.append(f"第{place}场（结果是“{str(scene.get('outcome', ''))[:SHOWN]}”）和第{-best[1]}章要写的“{best[2]}”是同一件事")
    return found


class Kept(NamedTuple):
    """What chapter ``chapter`` lays on the table for the first time, how it is put there, and the pairs of characters it goes by."""

    chapter: int
    thing: str
    how: str
    pairs: frozenset[str]


def _pieces(texts: Iterable[Any], brought_out: bool = True) -> list[str]:
    """逐日实测私记, 袖中推算原本: the things a text speaks of, only those it brings out unless told otherwise."""
    return [
        piece for text in texts for part in _PART.findall(str(text or "")) if not brought_out or _BRINGS_OUT.search(part)
        for piece in map("".join, map(_HAN.findall, _AND.split(part)[::2])) if len(piece) > 1
    ]


def _shared(piece: str, thing: Kept) -> list[bool]:
    """Which characters of ``piece`` stand, two and two together, in ``thing``: 推算另纸 is 袖中另纸推算原本."""
    here = [piece[place:place + 2] in thing.pairs for place in range(len(piece) - 1)]
    return [before or after for before, after in zip([False, *here], [*here, False], strict=True)]


def _same_thing(piece: str, thing: Kept) -> bool:
    return sum(_shared(piece, thing)) >= SAME_THING


def kept_for_later(project: dict[str, Any], volume: dict[str, Any], number: int) -> list[Kept]:
    """What the next chapters bring out and nobody has seen so far.

    The sheet with his sums has been in the book since chapter 15, where it stays in his hand; so what counts is whether
    anybody has brought it out, or this chapter's own route names it.
    """
    events, chapters, usual = _events(volume), project.get("chapters", []), character_name_bigrams(project) | _HOW
    out = _pieces([*map(_planned, chapters[number - 1:number]), events.get(number, "")], brought_out=False) + _pieces([
        *(chapter.get("content") for chapter in chapters[:number - 1]), *map(_planned, chapters[:number - 1]),
        *(event for place, event in events.items() if place < number),
    ])
    found = []
    for later in range(number + 1, number + 1 + NEAR):
        for part in filter(_BRINGS_OUT.search, _PART.findall(events.get(later, ""))):
            for named in _pieces([part]):
                name = named.rpartition("的")[2]
                thing = Kept(later, name, part.strip(), frozenset({name[place:place + 2] for place in range(len(name) - 1)} - usual))
                if _same_thing(name, thing) and not any(_same_thing(piece, thing) for piece in out):
                    found.append(thing)
    return found


def laid_out(text: Any, kept: list[Kept]) -> Kept | None:
    """The thing of a later chapter that somebody brings out in this line."""
    pieces = _pieces([text])
    return next((thing for thing in kept if any(_same_thing(piece, thing) for piece in pieces)), None)


def shown_early(kept: list[Kept], scenes: list[dict[str, Any]]) -> list[str]:
    """The scenes that lay on the table what is kept for a later chapter.

    One paper is no scene: 亮出私记和袖中推算原本 took two days before the flood what the flood had been written for.
    """
    found = []
    for place, scene in enumerate(scenes, start=1):
        if early := next((thing for key in (*PLAYED_IN, "by") if (thing := laid_out(scene.get(key), kept))), None):
            found.append(f"第{place}场已经拿了出来的，第{early.chapter}章才拿：“{early.how}”。本章路线自己写明要拿出来的照写，别的留在他身上，等那一章")
    return found


def left_out(text: Any, kept: list[Kept]) -> str:
    """The line without the thing of a later chapter where it is named beside another: 摊私记与推算另纸 is 摊私记.

    The keeper speaks because the page lies there.  Asked to keep the sheet back a model took both away, or neither.
    """
    def goes(member: str) -> bool:
        name = member.rpartition("的")[2]
        marks = [_shared(name, thing) for thing in kept] if len(name) > 1 else []
        return any(sum(here) >= SAME_THING and here[-1] and (here[0] or here.count(False) <= MODIFIER) for here in marks)

    def thinned(part: re.Match[str]) -> str:
        members = _AND.split(part[0])
        for place in range(len(members) - 1, 0, -2):
            if goes(members[place]):
                del members[place - 1:place + 1]
        return "".join(members)

    return _PART.sub(thinned, str(text or "")) if kept else str(text or "")


def played_in_routes(project: dict[str, Any], volume: dict[str, Any], index: int, numbers: Iterable[int]) -> list[Played]:
    """What the chapters ``numbers`` are still to tell though a scene of chapter ``index + 1``, written now, has told it; one for each."""
    events, scenes = _events(volume), _scenes(project["chapters"][index])
    usual = _usual(events.values(), character_name_bigrams(project)) | _chinese_bigrams(events.get(index + 1, ""))
    found = []
    for number in numbers:
        route = project["chapters"][number - 1].get("route")
        lines = [events.get(number, ""), *(text for _key, _label, text in route_lines(route if isinstance(route, dict) else {}))]
        best = max((
            (len(words & said) / len(words), clause, scene) for line in lines for clause, words in _clauses(line, usual)
            for scene, said in ((scene, _chinese_bigrams(_staged(scene))) for scene in scenes)
            if len(words & said) >= max(SPENT, SPENT_SHARE * len(words))
        ), key=lambda row: row[0], default=None)
        if best:
            _share, clause, scene = best
            told = max((str(scene.get(key, "") or "") for key in PLAYED_IN), key=lambda text: len(_chinese_bigrams(text) & _chinese_bigrams(clause)))
            found.append(Played(number, clause, index + 1, told, str(scene.get("outcome", "") or "")))
    return found


def played_before(project: dict[str, Any], index: int, scenes: list[dict[str, Any]]) -> list[tuple[int, int, str]]:
    """``(scene, chapter, what came of it there)`` for the scenes one of the last chapters has played already.

    A passage is none: half a sentence may well come back to it.
    """
    chapters = project.get("chapters", [])
    written = {number: _scenes(chapters[number - 1]) for number in range(max(1, index + 1 - NEAR), index + 1) if chapters[number - 1].get("content")}
    usual = _usual(("。".join([_planned(chapter), *map(_staged, _scenes(chapter))]) for chapter in chapters), character_name_bigrams(project), IN_BOOK)
    found = []
    for place, scene in enumerate(scenes, start=1):
        own = _chinese_bigrams(_staged(scene)) - usual
        best = max((
            (len(same), number, str(earlier.get("outcome", ""))) for number, played in written.items() for earlier in played
            if (words := _chinese_bigrams(_staged(earlier)) - usual)
            and len(same := own & words) >= max(PLAYED, PLAYED_SHARE * min(len(own), len(words)))
        ), default=None) if scene.get("size") != PASSING else None
        if best:
            found.append((place, best[1], best[2]))
    return found


def told_twice(lines: Iterable[tuple[int, str]], names: set[str]) -> list[str]:
    """For the reader of a volume: what two chapters near each other both tell; ``lines`` are ``(chapter, text)``."""
    chapters: dict[int, list[str]] = {}
    for number, text in lines:
        chapters.setdefault(number, []).append(text)
    usual = _usual(("。".join(texts) for texts in chapters.values()), names)
    parts = {number: [part for text in texts for part in _clauses(text, usual)] for number, texts in chapters.items()}
    found = []
    for later, clauses in parts.items():
        for earlier in range(later - NEAR, later):
            best = max((
                (len(words & known), said, clause) for clause, words in clauses for said, known in parts.get(earlier, [])
                if len(words & known) >= max(TWICE, TWICE_SHARE * min(len(words), len(known)))
            ), default=None)
            if best:
                found.append((-best[0], earlier, later, best[1], best[2]))
    return [
        f"第 {earlier} 章“{said[:SHOWN]}”，第 {later} 章又写“{clause[:SHOWN]}”：是不是同一件事办了两遍、结果也一样？是，就让后一章"
        "从那个结果往下走一步（多知道一样，换了条件，这回成了或者断了），或者前一章只留半句；只是把前面得来的东西、讲定的话拿来用，不用改"
        for _shared, earlier, later, said, clause in sorted(found)[:MOST_DOUBTS]
    ]
