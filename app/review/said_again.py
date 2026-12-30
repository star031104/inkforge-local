"""What a chapter says for the second time, as the program sees it: marked for the editor who may only cut.

Asked whether anything is told twice, a model finds the memory that is told in
full on two pages.  It reads over what is short, and true, and said by somebody
with a reason each time.

* 他测潮测了十四年，一天的数要一格一格排满才肯落笔 stood in one scene, and
  again in the next in other words: each of them had been asked to remind the
  reader.
* He writes the hour down, calls it up to the platform, tells it to the old man
  in the evening and writes it down once more: 申时五刻、酉时正刻、差七刻、两刻,
  four times on six pages.  One figure comes back on purpose, that is what it
  is there for; three of them side by side for the third time are a report, and
  whoever reads for pleasure skips it.

* 望潮台离了他也照旧转……他到了配所，记潮的差事照旧做下去便是。Then he opens his mouth: “到配所，照旧记潮。”  It was
  the one sentence the last chapter of a book had been kept for, and the narrator had said it first.

* The clerk comes in with the same uncut calendars under his arm as five chapters before, and the lead thinks of what weighs
  on him because he has stopped for a moment, in the words of the chapters 1, 6 and 11.  Whoever reads one chapter at a time
  cannot see it; so what the reader has had is laid beside it (``read_again``, ``out_of_season``).

None of this is a mistake and none of it costs a point.  The places are laid
before the editor side by side, and it is he who says which one stays.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from typing import NamedTuple

from app.story.anchors import OldMatter
from app.story.calendar import find_dates
from app.story.evidence import split_draft_units
from app.story.own_plan import naming_pairs
from app.story.read_before import FIGURE, SPOKEN, read_before

# A thought that comes back in narration: so many pairs of characters in common, so much of the shorter
# sentence, so far apart.  Two sentences next to each other go on with one thing.
SAME_THOUGHT, THOUGHT_SHARE, APART = 10, 0.42, 120
SHORTEST = 12
_SENTENCE = re.compile(r"[^\s。！？!?][^。！？!?\n]*[。！？!?]?")
_WORDS = re.compile(r"[^\u3400-\u9fff0-9A-Za-z]+")
# Figures this near to each other are told together; tellings closer than this are one.
TOGETHER, ANOTHER = 45, 100
FIGURES, TELLINGS = 3, 3
MOST_THOUGHTS, MOST_RECITALS, MOST_SHOWN, QUOTED = 3, 2, 6, 60
# Of what the reader has had in an earlier chapter, so many sentences are laid before the editor, the nearest to it first.
MOST_READ = 4
OLD_MATTER_AGAIN = "旧事提得太勤"
# What is said out loud: so many pairs of characters that name something, and this share of them in what was told since
# anybody spoke last, so near to it.  Once in two hundred and twenty-nine chapters, and there it was the line that mattered.
SAID_PAIRS, SAID_SHARE, NEAR = 4, 0.6, 110


class Recital(NamedTuple):
    """Figures that are told together, and where in the text each telling begins."""

    figures: list[str]
    places: list[int]


class Again(NamedTuple):
    """One thing that comes back: how it is put to the editor, and the number and wording of the sentences that say it.

    ``told`` is how an earlier chapter has it, when that is where the reader knows it from.  Without ``alike`` the sentences
    have a habit in common and not what they say.
    """

    line: str
    places: list[tuple[str, str]]
    told: str = ""
    alike: bool = True


def thought_twice(draft: str) -> list[tuple[tuple[int, str], tuple[int, str]]]:
    """Two ``(place, sentence)`` of narration that have one thought, in words of its own each time.

    What people say to each other after somebody has thought it is no repetition.
    """
    rows = []
    told = SPOKEN.sub(lambda speech: "“" * len(speech[0]), draft)
    for match in _SENTENCE.finditer(told):
        words = _WORDS.sub("", match[0])
        if len(words) >= SHORTEST and "“" not in match[0]:
            rows.append(({words[place:place + 2] for place in range(len(words) - 1)}, (match.start(), match[0].strip())))
    found = []
    for number, (left, first) in enumerate(rows):
        for right, second in rows[number + 1:]:
            if second[0] - first[0] >= APART and len(left & right) >= max(SAME_THOUGHT, THOUGHT_SHARE * min(len(left), len(right))):
                found.append((first, second))
                break
    return found


def told_first(draft: str) -> list[tuple[int, int]]:
    """Where the narrator has said already what somebody says next, and where he says it."""
    found, spoken = [], list(SPOKEN.finditer(draft))
    for number, speech in enumerate(spoken):
        words, since = naming_pairs(speech[0]), max(speech.start() - NEAR, spoken[number - 1].end() if number else 0)
        if len(words) < SAID_PAIRS or len(words & naming_pairs(draft[since:speech.start()])) < SAID_SHARE * len(words):
            continue
        told = max(_SENTENCE.finditer(draft, since, speech.start()), key=lambda sentence: len(words & naming_pairs(sentence[0])))
        found.append((told.start(), speech.start()))
    return found


def _bare(draft: str, names: Iterable[str]) -> str:
    """The text with its days and names blanked out: 八月十七 has to be named each time, and 廖三 is no figure."""
    text = draft
    for _date, start, end in find_dates(draft):
        text = text[:start] + "　" * (end - start) + text[end:]
    for name in sorted({name for name in names if name}, key=len, reverse=True):
        text = text.replace(name, "　" * len(name))
    return text


def _tellings(places: Iterable[int]) -> list[int]:
    kept: list[int] = []
    for place in sorted(places):
        if not kept or place - kept[-1] >= ANOTHER:
            kept.append(place)
    return kept


def recitals(draft: str, names: Iterable[str] = ()) -> list[Recital]:
    """Three figures and more that are told together in three places and more, the most often told first."""
    found = [(match[0], match.start()) for match in FIGURE.finditer(_bare(draft, names))]
    pairs: dict[tuple[str, str], list[int]] = defaultdict(list)
    for number, (figure, start) in enumerate(found):
        for other, place in found[number + 1:]:
            if place - start > TOGETHER:
                break
            if other != figure:
                pairs[min(figure, other), max(figure, other)].append(start)
    groups: list[tuple[set[str], list[int]]] = []
    for pair, starts in sorted(pairs.items(), key=lambda row: -len(_tellings(row[1]))):
        if len(places := _tellings(starts)) < TELLINGS:
            continue
        for figures, known in groups:
            if sum(any(abs(place - other) < ANOTHER for other in known) for place in places) >= TELLINGS:
                figures.update(pair)
                break
        else:
            groups.append((set(pair), places))
    return [Recital(sorted(figures, key=draft.find), places) for figures, places in groups if len(figures) >= FIGURES]


def _laid_out(draft: str) -> Callable[..., Again]:
    units = split_draft_units(draft)

    def told(what: str, places: Iterable[int], before: str = "") -> Again:
        found = list(dict.fromkeys(next((row for row in reversed(units) if row[1] <= place), units[0]) for place in places))
        return Again(
            f"{what}：" + "；".join(f"{unit}“{text[:QUOTED]}”" for unit, _start, text in found),
            [(unit, text) for unit, _start, text in found], before,
        )

    return told


def said_again(draft: str, names: Iterable[str] = ()) -> list[Again]:
    """Everything that comes back, each place with the number of its sentence."""
    told = _laid_out(draft)
    return [
        *(told("旁白先说破了，他接着才说出口；留他说出口的那一句，旁白里跟它一个意思的删掉", places) for places in told_first(draft)[:MOST_THOUGHTS]),
        *(told("同一个意思说了两回", [first[0], second[0]]) for first, second in thought_twice(draft)[:MOST_THOUGHTS]),
        *(
            told(f"同一组数（{'、'.join(item.figures)}）报了 {len(item.places)} 回", item.places[:MOST_SHOWN])
            for item in recitals(draft, names)[:MOST_RECITALS]
        ),
    ]


def read_again(draft: str, earlier: Sequence[str], names: Iterable[str] = ()) -> list[Again]:
    """What the reader has had in an earlier chapter, in nearly the same words."""
    told = _laid_out(draft)
    rows = sorted(read_before(draft, earlier, names), key=lambda row: -row.share)[:MOST_READ]
    return [
        told(f"第{row.chapter}章写过“{row.said[:QUOTED]}”，这里差不多原样又来一遍", [row.place], f"第{row.chapter}章“{row.said[:QUOTED]}”")
        for row in rows
    ]


def out_of_season(draft: str, matter: OldMatter | None) -> list[Again]:
    """Where the narrator comes back to what weighs on the lead, in a chapter that has no use for it."""
    if matter is None:
        return []
    told = SPOKEN.sub(lambda speech: "“" * len(speech[0]), draft)
    places = [match.start() for match in _SENTENCE.finditer(told) if matter.speaks(match[0])]
    chapters = "、".join(map(str, matter.chapters))
    return [_laid_out(draft)(
        f"他的旧事，读者在第{chapters}章读过，这一章没有安排他想起它", places[:MOST_SHOWN], f"第{matter.chapters[-1]}章“{matter.said[-1][:QUOTED]}”",
    )] if places else []
