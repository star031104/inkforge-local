"""Chapters that stand still, and one event spread over two of them.

Two people who each want the other to go first make one good scene.  Planned
again and again it becomes a volume in which she asks for her hand print to
be cleared in six chapters and nobody moves.  The opposite fault is thrift:
the answer to a riddle and the turning point it brings are one scene, laid out
as two chapters, and the second has nothing left to tell.

And one man may lay the same papers before her three chapters running, the last
of one volume and the first two of the next, so that neither sheet shows it.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.planning.retelling import one_matter
from app.planning.validation import _chinese_bigrams
from app.story.calendar import days_outside

# One demand may stand in so many chapters: raised, changed, settled.
STANDING_CHAPTERS = 3
# Chapters so close together tell the same scene in two parts.
CLOSE = 2
# 廖三来收四十贯赌账 says enough to be known again; 大潮 does not, and may fill several chapters.
APPOINTED, SAME_APPOINTMENT = 4, 0.4
# So many chapters running with the same man over the same things, and so many words that all of them have for it.
RUNNING, SAME_TABLE = 3, 4
_SAYS_LITTLE = re.compile(
    r"[年月日号初廿卅正冬腊零一二两三四五六七八九十百千几第回次]|自己|时候|起来|出来|下来|上来|过来|回来|出去|不是|没有|当面|当众|当场|命人|叫人"
)
_SENTENCES = re.compile(r"[^。；！？\n]+")
_NUMERAL = re.compile(r"[零一二两三四五六七八九十百千万半]")
_REFUSES = re.compile(r"仍|还是|依旧|不肯|不交|不说|不认|不松口|不答|拒|才肯|才谈|才交|才认|才说|先给|先交|先见|要先|为条件|说法")


def stalemates(beats: list[dict[str, Any]], people: Iterable[str]) -> list[str]:
    """One person holding out over one thing in chapter after chapter."""
    names = sorted((name for name in people if len(name) >= 2), key=len, reverse=True)
    if not names:
        return []
    anybody = re.compile("|".join(map(re.escape, names)))
    held: dict[tuple[str, str], list[int]] = {}
    for item in beats:
        text = f"{item.get('event', '')}。{item.get('reader_learns', '')}"
        found = set()
        for sentence in _SENTENCES.findall(text):
            if not _REFUSES.search(sentence):
                continue
            who = set(anybody.findall(sentence)) or set(anybody.findall(text))
            about = _chinese_bigrams(_REFUSES.sub("，", anybody.sub("，", sentence)))
            found |= {(name, word) for name in who for word in about if not _NUMERAL.search(word)}
        for key in found:
            held.setdefault(key, []).append(int(item["number"]))
    longest: dict[str, tuple[str, list[int]]] = {}
    for (name, word), numbers in sorted(held.items()):
        if len(numbers) > max(STANDING_CHAPTERS, len(longest.get(name, ("", []))[1])):
            longest[name] = (word, numbers)
    told: set[tuple[int, ...]] = set()
    problems = []
    for name, (word, numbers) in sorted(longest.items(), key=lambda row: -len(row[1][1])):
        if tuple(numbers) in told:
            continue
        told.add(tuple(numbers))
        problems.append(
            f"第 {'、'.join(map(str, numbers))} 章都停在{name}为“{word}”不肯让步，一直没有进展：最多留 {STANDING_CHAPTERS} 章，"
            "头一回提出，中间条件变一次或有人先付出代价，最后谈成或者谈崩；其余的章换成别的事"
        )
    return problems


def _words(common: set[str], text: str) -> list[str]:
    """The pairs of characters as the words they stand for in ``text``: 记录 and 传话记录, not 话记."""
    marked = [False] * len(text)
    for place in range(len(text) - 1):
        if text[place : place + 2] in common:
            marked[place] = marked[place + 1] = True
    runs = re.findall(r"[^\n]{2,}", "".join(char if mark else "\n" for char, mark in zip(text, marked, strict=True)))
    return [run for run in dict.fromkeys(runs) if not any(run != other and run in other for other in runs)]


def same_table(beats: list[dict[str, Any]], before: Iterable[tuple[int, str]], people: Iterable[str], names: set[str]) -> list[str]:
    """The same man over the same things in one chapter after the other; ``before`` are the chapters of the volumes ahead.

    查阅文书 stands on one of them as its method and 盘问对质 on the next, and to the reader it is one scene that is played three times.
    """
    laid = sorted(before)[1 - RUNNING :]
    rows, settled = [*laid, *((int(item["number"]), str(item.get("event", "") or "")) for item in beats)], {number for number, _text in laid}
    known, found = sorted((name for name in people if len(name) >= 2), key=len, reverse=True), []
    names = names | _chinese_bigrams("\n".join(known))
    for place in range(RUNNING, len(rows) + 1):
        three = rows[place - RUNNING : place]
        there = [name for name in known if all(name in text for _number, text in three)]
        common = set.intersection(*(_chinese_bigrams(text) for _number, text in three)) - names
        common = {word for word in common if not _SAYS_LITTLE.search(word)}
        if there and len(common) >= SAME_TABLE and not (found and found[-1][0] >= three[0][0]):
            who = max(there, key=lambda name: sum(text.count(name) for _number, text in three))
            numbers = [str(number) for number, _text in three]
            free = [str(number) for number, _text in three if number not in settled]
            others = "只留最重的一回，另外两章" if len(free) == RUNNING else f"第 {'、'.join(free)} 章"
            found.append((three[-1][0], (
                f"第 {'、'.join(numbers)} 章接连三章都是{who}在“{'、'.join(_words(common, three[-1][1])[:5])}”上做文章，读者会觉得同一场演了三回："
                f"{others}换别的人、别的事来推。他还在查，就只写他背着主角往前走了一步，主角看见了什么"
            )))
    return [problem for _number, problem in found]


def split_events(beats: list[dict[str, Any]], duties: list[dict[str, str]], names: set[str]) -> list[str]:
    """One scene in two chapters: a riddle answered in one and the turn it brings in the next, or one appointed day told twice.

    The collector comes on 六月三十 because the author has fixed the day, and he
    comes on 六月三十 because the volume turns there: laid out as two chapters,
    the lead put his thumb print under the same debt twice before nightfall.
    """
    placed = {code: int(item["number"]) for item in beats for code in item["covers"]}
    answers = [item for item in duties if item["kind"] == "M" and item.get("revealed") and item.get("truth") and item["code"] in placed]
    turns = [item for item in duties if item["kind"] == "T" and item["code"] in placed]
    days = [item for item in duties if item["kind"] == "D" and item["code"] in placed]
    return [
        f"第 {placed[answer['code']]} 章揭开的谜团“{answer['question'][:40]}”和第 {placed[turn['code']]} 章的转折（{turn['text'][:40]}）"
        f"是同一件事：{answer['code']} 和 {turn['code']} 排进同一章，当场揭开当场转折；空出来的一章另写一件事，或者写它留下的后果"
        for answer in answers for turn in turns
        if 0 < abs(placed[answer["code"]] - placed[turn["code"]]) <= CLOSE and one_matter(answer["truth"], turn["text"], names)
    ] + [
        f"第 {placed[day['code']]} 章的 {day['code']}（{day['text'][:40]}）和第 {placed[turn['code']]} 章的转折（{turn['text'][:40]}）"
        f"是同一天的同一件事：{day['code']} 和 {turn['code']} 排进同一章，一场写完；空出来的一章另写一件事"
        for day in days for turn in turns
        if 0 < abs(placed[day["code"]] - placed[turn["code"]]) <= CLOSE and _same_appointment(day["text"], turn["text"])
    ]


def _same_appointment(day: str, turn: str) -> bool:
    """Whether a turning point is what the author has fixed for that very day."""
    date, _colon, event = day.partition("：")
    words = _chinese_bigrams(event)
    return len(words) >= APPOINTED and days_outside(turn, date) == 0 and len(words & _chinese_bigrams(turn)) >= SAME_APPOINTMENT * len(words)
