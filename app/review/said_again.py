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

None of this is a mistake and none of it costs a point.  The places are laid
before the editor side by side, and it is he who says which one stays.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from typing import NamedTuple

from app.story.calendar import find_dates
from app.story.evidence import split_draft_units
from app.story.own_plan import naming_pairs

# A thought that comes back in narration: so many pairs of characters in common, so much of the shorter
# sentence, so far apart.  Two sentences next to each other go on with one thing.
SAME_THOUGHT, THOUGHT_SHARE, APART = 10, 0.42, 120
SHORTEST = 12
_SPOKEN = re.compile(r"“[^”\n]*”?|「[^」\n]*」?|『[^』\n]*』?|\"[^\"\n]*\"?")
_SENTENCE = re.compile(r"[^\s。！？!?][^。！？!?\n]*[。！？!?]?")
_WORDS = re.compile(r"[^\u3400-\u9fff0-9A-Za-z]+")

_DIGIT = "〇零一二两三四五六七八九十百千万亿\\d"
# 一眼, 一声 and 半天 count nothing; 一百一十八个 does, and so does an hour with its quarters.
_FIGURE = re.compile(
    rf"[子丑寅卯辰巳午未申酉戌亥]时(?:初刻|正刻|[初正末]|[{_DIGIT}]刻)?"
    rf"|(?:[二两三四五六七八九十百千万\d][{_DIGIT}.:：]*|一[{_DIGIT}]+)[\u3400-\u9fff]"
)
# Figures this near to each other are told together; tellings closer than this are one.
TOGETHER, ANOTHER = 45, 100
FIGURES, TELLINGS = 3, 3
MOST_THOUGHTS, MOST_RECITALS, MOST_SHOWN, QUOTED = 3, 2, 6, 60
# What is said out loud: so many pairs of characters that name something, and this share of them in what was told since
# anybody spoke last, so near to it.  Once in two hundred and twenty-nine chapters, and there it was the line that mattered.
SAID_PAIRS, SAID_SHARE, NEAR = 4, 0.6, 110


class Recital(NamedTuple):
    """Figures that are told together, and where in the text each telling begins."""

    figures: list[str]
    places: list[int]


class Again(NamedTuple):
    """One thing that comes back: how it is put to the editor, and the number and wording of the sentences that say it."""

    line: str
    places: list[tuple[str, str]]


def thought_twice(draft: str) -> list[tuple[tuple[int, str], tuple[int, str]]]:
    """Two ``(place, sentence)`` of narration that have one thought, in words of its own each time.

    What people say to each other after somebody has thought it is no repetition.
    """
    rows = []
    told = _SPOKEN.sub(lambda speech: "“" * len(speech[0]), draft)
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
    found, spoken = [], list(_SPOKEN.finditer(draft))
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
    found = [(match[0], match.start()) for match in _FIGURE.finditer(_bare(draft, names))]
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


def said_again(draft: str, names: Iterable[str] = ()) -> list[Again]:
    """Everything that comes back, each place with the number of its sentence."""
    units = split_draft_units(draft)

    def told(what: str, places: Iterable[int]) -> Again:
        found = [next((row for row in reversed(units) if row[1] <= place), units[0]) for place in places]
        return Again(f"{what}：" + "；".join(f"{unit}“{text[:QUOTED]}”" for unit, _start, text in found), [(unit, text) for unit, _start, text in found])

    return [
        *(told("旁白先说破了，他接着才说出口；留他说出口的那一句，旁白里跟它一个意思的删掉", places) for places in told_first(draft)[:MOST_THOUGHTS]),
        *(told("同一个意思说了两回", [first[0], second[0]]) for first, second in thought_twice(draft)[:MOST_THOUGHTS]),
        *(
            told(f"同一组数（{'、'.join(item.figures)}）报了 {len(item.places)} 回", item.places[:MOST_SHOWN])
            for item in recitals(draft, names)[:MOST_RECITALS]
        ),
    ]
