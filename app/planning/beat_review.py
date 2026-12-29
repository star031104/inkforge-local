"""Check a beat sheet and repair by code what the model left wrong.

The planner gets every problem back in words it can act on; whatever is still
missing after the last round is placed here, so that no subplot, fixed day or
part of the ending depends on the model having understood the request.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable
from typing import Any

from app.planning.danger import OPENING_CHAPTERS, tell_danger, untold
from app.planning.first_page import both_ends, mend_both_ends
from app.planning.long_work import CHAPTERS as WORK_CHAPTERS, early_money, thin_work
from app.planning.milestones import GOAL_DUTY, tells_goal
from app.planning.retelling import retold, same_scene
from app.planning.reveals import HALF_SEEN, leaks, seen_too_soon
from app.planning.route_validation import takes_turn
from app.planning.schedule import (
    Finale,
    date_problems,
    ending_chapters,
    finale_problems,
    fixed_day_of,
    make_room,
    settle_dates,
    silence_problems,
    take_fixed_day,
)
from app.planning.stalemates import same_table, split_events, stalemates
from app.planning.validation import _chinese_bigrams
from app.story.calendar import days_outside, parse_story_dates, runs_backwards
from app.story.chapter_moves import SEATED_KINDS, about_records
from app.story.clock import clock_problems
from app.story.core_facts import CHOICE
from app.story.memory import lexical_similarity

SAME_IN_VOLUME = 0.55
SAME_AS_EARLIER = 0.5
MAX_DUTIES = 2
CLIMAX_FROM, CLIMAX_TO = 0.6, 0.88
# A correction may drop this much of what a chapter owes, no more, or it counts as many faults.
OWED_KEPT = 0.75
CUT = 100
# A clause of what a chapter owes was told when so much of it stood there, and is gone when so little does.
CLAUSE_TOLD, CLAUSE_GONE, MIN_CLAUSE = 0.6, 0.3, 5
LOST_LENGTH = 90
# So much of a turning point stands in the chapter that carries it, names aside; on the day of the climax, so much of each clause.
TURN_TOLD, TURN_CLAUSE = 0.3, 4
_CLAUSE = re.compile(r"[^，、。；：！？\n]+")
# 只说到这里便住口，没有说出是谁, in the chapter that is there to say it.
_WITHHELD = re.compile(
    r"(?:没有?|未|不肯|不敢|不愿|拒绝)(?:当场|当众|再)?(?:说出|说破|说明|点明|点名|讲明|指明|道出|透露|认下|指认)|只说到|话到嘴边|欲言又止|住口|闭口"
)
_SAID = re.compile(r"说出|说破|说明|点明|点名|讲明|指明|道出|承认|认下|指认|供出|揭开|对上|坐实|念出")
_SHARED_WORDS = re.compile(r"关键转折提前写掉了|写的是同一件事|是同一场戏|重复了前面各卷")
# Chapters an answer may move away from the one the bible keeps for it.
REVEAL_SLACK = 3
# What a chapter shows the reader.
_SEEN = ("event", "scene", "gain", "reader_learns")
# Devices that turn a volume into one long cat-and-mouse game when overused.
DEVICES = {
    "限期逼迫": re.compile(r"限[他她其]?[一二三四五六七八九十两半]{1,2}(?:日|天|个?时辰)|[三五七十]日之内|[三五七十]日内"),
    "查抄搜检": re.compile(r"查抄|搜检|搜查|抄没|查封|搜屋"),
    "藏匿转移": re.compile(r"藏[好起在入进匿]|藏匿|转移|调包|掉包"),
    "偷听尾随": re.compile(r"偷听|窃听|尾随|跟踪"),
}
MAX_DEVICE_USES = 2
# So many chapters in a row may pass without the lead bringing anything off.
LONGEST_LOSING = 3
# A correction that moved the event elsewhere took the success with it.
GAIN_TOLD = 0.3
# Shares of a volume that may turn on documents, or on people sitting and talking.
RECORDS_SHARE = 1 / 3
SEATED_SHARE = 0.6


def climax_window(start: int, end: int) -> tuple[int, int]:
    count = end - start + 1
    low = start + math.ceil(count * CLIMAX_FROM) - 1
    high = start + max(math.floor(count * CLIMAX_TO) - 1, 0)
    return min(low, end), max(min(low, end), min(high, end - 1 if count > 1 else end))


def _staging_problems(beats: list[dict[str, Any]]) -> list[str]:
    """Too much paperwork, too much sitting down, or no scene at all."""
    problems: list[str] = []
    records = [item for item in beats if about_records(item["event"])]
    limit = max(1, math.ceil(len(beats) * RECORDS_SHARE))
    if len(records) > limit:
        # A chapter without a turn of its own is the easier one to change.
        loose = sorted(records, key=lambda item: any(code[0] in "TD" for code in item["covers"]))[: len(records) - limit]
        problems.append(
            f"第 {'、'.join(str(item['number']) for item in records)} 章都围着簿册、记录、抄件打转，最多 {limit} 章。"
            f"把第 {'、'.join(str(number) for number in sorted(item['number'] for item in loose))} 章换成现场出的事或人物动手做的事，"
            "纸面的东西不再出现在 event 里"
        )
    seated = [item["number"] for item in beats if item["method"] in SEATED_KINDS]
    room = max(1, math.floor(len(beats) * SEATED_SHARE))
    if len(seated) > room:
        problems.append(
            f"第 {'、'.join(map(str, seated))} 章都是坐下来说话或看文书，合起来最多 {room} 章；"
            f"至少再有 {len(seated) - room} 章改成动手做成、救人照料、外出奔走、逃离转移、武力冲突或应付意外，event 也要跟着改"
        )
    bare = [str(item["number"]) for item in beats if len(item["scene"]) < 6]
    if bare:
        problems.append(f"第 {'、'.join(bare)} 章没有写 scene：在哪里，正赶上什么看得见的事")
    return problems


def still_won(beat: dict[str, Any]) -> bool:
    """Whether what the lead brings off still stands in the event of the chapter."""
    words = _chinese_bigrams(beat.get("gain", ""))
    return bool(words) and len(words & _chinese_bigrams(beat["event"])) >= GAIN_TOLD * len(words)


def _losing_streaks(beats: list[dict[str, Any]]) -> list[str]:
    """Chapters on end in which the lead only takes blows: the reader stops hoping for him."""
    streaks: list[list[int]] = [[]]
    for item in beats:
        if still_won(item) or not item["event"]:
            streaks.append([])
        else:
            streaks[-1].append(item["number"])
    return [
        f"第 {streak[0]}-{streak[-1]} 章主角接连没有靠自己办成一件事：最多隔 {LONGEST_LOSING} 章，"
        "就挑一章让他凭本事当场办成一件看得见的事，写进 event，并照样写进 gain"
        for streak in streaks if len(streak) > LONGEST_LOSING
    ]


def _early_answers(
    beats: list[dict[str, Any]], duties: list[dict[str, str]], known: set[str], people: Iterable[str]
) -> list[str]:
    """Chapters that tell the answer of a mystery that is answered later, or let somebody watch it."""
    problems = []
    for duty in duties:
        if duty["kind"] != "M" or not duty["truth"] or duty.get("aloud"):
            continue
        placed = [item["number"] for item in beats if duty["code"] in item["covers"]]
        until = max(placed, default=0) if duty["revealed"] else beats[-1]["number"] + 1
        for item in beats:
            if item["number"] >= until:
                continue
            if leaks([item["event"]], [{**duty, "reveal_chapter": until}], known):
                problems.append(f"第 {item['number']} 章把谜团“{duty['question']}”的答案写出来了，这一章只能露出一条线索")
            elif seen := seen_too_soon("。".join(str(item.get(key, "")) for key in _SEEN), duty, people, known):
                problems.append(f"第 {item['number']} 章让人当场看见了谜团“{duty['question']}”的谜底（{seen[:50]}）：{HALF_SEEN}")
    return problems


def _moved_reveals(beats: list[dict[str, Any]], duties: list[dict[str, str]]) -> list[str]:
    """Answers told far from the chapter the bible keeps for them: spent early, they leave the end empty."""
    problems = []
    first, last = beats[0]["number"], beats[-1]["number"]
    for duty in duties:
        wanted = int(duty.get("chapter") or 0) if duty.get("revealed") else 0
        placed = [item["number"] for item in beats if duty["code"] in item["covers"]]
        if placed and first <= wanted <= last and abs(max(placed) - wanted) > REVEAL_SLACK:
            problems.append(
                f"谜团“{duty['question']}”定在第 {wanted} 章前后揭开，现在排到了第 {max(placed)} 章："
                f"把 {duty['code']} 挪到第 {wanted} 章前后，原来那一章只留线索或换一件事"
            )
    return problems


def _withheld_answers(beats: list[dict[str, Any]], duties: list[dict[str, str]]) -> list[str]:
    """Chapters that are there to bring an answer out, and stop right before it."""
    problems = []
    for duty in duties:
        placed = [item for item in beats if duty.get("revealed") and duty["code"] in item["covers"]]
        if not placed or CHOICE.search(duty["question"]):
            continue
        told = str(placed[-1]["event"])
        stops = list(_WITHHELD.finditer(told))
        if stops and not _SAID.search(told, stops[-1].end()):
            problems.append(
                f"第 {placed[-1]['number']} 章该揭开谜团“{duty['question']}”，event 却写成没有说出来（{stops[0].group()}）："
                "当场说破；后面还有一章在说同一件事，就把后面那一处删掉"
            )
    return problems


def _hollow_duties(
    beats: list[dict[str, Any]], duties: list[dict[str, str]], names: set[str], finale: Finale | None = None
) -> list[str]:
    """What the reader has to know at the start placed too late, and goals a chapter has taken on without telling them."""
    problems = []
    for duty in duties:
        placed = [item for item in beats if duty["code"] in item["covers"]]
        if duty["kind"] == "R" and placed and min(item["number"] for item in placed) > OPENING_CHAPTERS:
            problems.append(f"{duty['code']} 排到了第 {placed[0]['number']} 章：读者最晚第 {OPENING_CHAPTERS} 章就要知道，挪到前面，写进 reader_learns")
        elif untold(beats, duty):
            problems.append(
                f"第 1-{OPENING_CHAPTERS} 章的 reader_learns 没有一章写明全书最大的危险差多少、谁会在那里："
                f"在 covers 写了 {duty['code']} 的那一章照作者的话写进去（{duty['part'][:90]}）"
            )
        told = "。".join(str(item.get(key, "")) for item in placed for key in ("event", "gain", "reader_learns"))
        if duty["kind"] == "G" and placed and not tells_goal(told, duty["part"], names):
            problems.append(
                f"第 {'、'.join(str(item['number']) for item in placed)} 章的 covers 写了 {duty['code']}，event 里却没有写到它：{duty['part'][:60]}"
            )
        elif duty["kind"] == "G" and finale and placed and placed[0]["number"] > finale.climax:
            problems.append(
                f"{duty['code']} 排到了第 {placed[0]['number']} 章，已经是高潮以后：它要在第 {finale.climax} 章以前做成，"
                "挪过去；高潮后面的章只写后果，不把前面做成的事再列一遍"
            )
    return problems


def _untold_turns(
    beats: list[dict[str, Any]], duties: list[dict[str, str]], names: set[str], finale: Finale | None = None
) -> list[str]:
    """Turning points a chapter has taken on without telling them, and what the climax leaves out of its own.

    The day of the flood was planned as the flood and the people running from
    it.  That the lead had gone to the prefect hours before, sure or not, stood
    in the turning point and in no chapter.
    """
    problems = []
    for duty in duties:
        item = next((item for item in beats if duty["kind"] == "T" and duty["code"] in item["covers"]), None)
        if item is None:
            continue
        told = _chinese_bigrams("。".join(str(item.get(key, "")) for key in _SEEN))
        height = finale is not None and item["number"] == finale.climax
        gone = [
            part for part in (_CLAUSE.findall(duty["text"]) if height else [duty["text"]])
            if len(words := _chinese_bigrams(part) - names) >= TURN_CLAUSE and len(words & told) < TURN_TOLD * len(words)
        ]
        if gone:
            problems.append(
                f"第 {item['number']} 章的 covers 写了 {duty['code']}，event 里却没有写到“{'，'.join(gone).rstrip('。')[:90]}”："
                + ("高潮这一天谁做了这件事、当场变了什么，要写进 event" if height else "照它写，或者把它换到写到了的那一章")
            )
    return problems


def staged(beat: dict[str, Any]) -> str:
    """What stands on stage in a planned chapter."""
    return f"{beat.get('scene', '')}。{beat.get('event', '')}"


def _staged_before(item: dict[str, Any], others: list[tuple[int, str]], names: set[str]) -> list[str]:
    """The chapter this one stages again; the one right before it may go on with the same scene."""
    text = staged(item)
    number, other = next(
        ((number, other) for number, other in others if item["number"] - number > 1 and same_scene(text, other, names)), (0, "")
    )
    return [
        f"第 {item['number']} 章和第 {number} 章是同一场戏（第 {number} 章：{other[:70]}）：换一个地点、换一种出事的方式，"
        "或者直接写那件事留下的后果"
    ] if number else []


def _spent_endings(
    beats: list[dict[str, Any]], duties: list[dict[str, str]], finale: Finale, names: set[str]
) -> list[str]:
    """Consequences the day itself already tells, which leaves the last chapters nothing."""
    kept = [duty for duty in duties if duty["kind"] == "E"][1:]
    problems = []
    for item in beats:
        if item["number"] > finale.climax:
            continue
        spent = [duty["code"] for duty in kept if retold([item["event"]], [duty.get("part", "")], names)]
        if spent:
            problems.append(f"第 {item['number']} 章把 {'、'.join(spent)} 的后果也写完了：它只写当天发生的事，后果留给高潮后面各章")
    return problems


def review_beats(
    beats: list[dict[str, Any]], duties: list[dict[str, str]], *,
    span: tuple[int, int], final: bool, before: str = "", earlier: list[str] | None = None,
    names: Iterable[str] = (), known: set[str] | None = None, people: Iterable[str] = (),
    scenes: Iterable[tuple[int, str]] = (), finale: Finale | None = None,
) -> list[str]:
    """What is wrong with a sheet, in words the planner can act on.

    ``names`` are the character pairs of all names, ``people`` the names of the
    cast without the lead, ``scenes`` chapters outside this sheet as
    ``(number, scene and event)``.
    """
    problems: list[str] = []
    empty = [str(item["number"]) for item in beats if len(item["event"]) < 10]
    if empty:
        problems.append(f"第 {'、'.join(empty)} 章没有写出具体事件")
    placed = [code for item in beats for code in item["covers"]]
    missing = [item for item in duties if item["code"] not in placed]
    if missing:
        problems.append("还有必排事项没有落到任何一章：" + "；".join(f"{item['code']} {item['text'][:60]}" for item in missing))
    turns = [
        (item["number"], duty["text"]) for item in beats for duty in duties
        if duty["kind"] == "T" and duty["code"] in item["covers"]
    ]
    for item in beats:
        taken = next(((number, turn) for number, turn in turns if number > item["number"] and takes_turn(item["event"], turn, names)), None)
        if taken:
            problems.append(
                f"第 {item['number']} 章把第 {taken[0]} 章的关键转折提前写掉了（{taken[1][:40]}），它只能写到那之前的一步"
            )
    crowded = [str(item["number"]) for item in beats if len([c for c in item["covers"] if c[0] != "R"]) > MAX_DUTIES + 1]
    if crowded:
        problems.append(f"第 {'、'.join(crowded)} 章塞了太多必排事项，挪一些到别的章")
    previous = before
    for item in beats:
        if item["date"] and previous and runs_backwards(previous, item["date"]):
            problems.append(f"第 {item['number']} 章的日期 {item['date']} 早于前面的 {previous}")
        previous = item["date"] or previous
    undated = [str(item["number"]) for item in beats if not parse_story_dates(item["date"])]
    if undated and len(undated) < len(beats):
        problems.append(f"第 {'、'.join(undated)} 章没有写清日期")
    problems += date_problems(beats, duties) + silence_problems(beats)
    for position, item in enumerate(beats):
        twin = next(
            (other for other in beats[:position] if lexical_similarity(item["event"], other["event"]) >= SAME_IN_VOLUME),
            None,
        )
        if twin:
            problems.append(f"第 {item['number']} 章和第 {twin['number']} 章写的是同一件事")
        told = next((text for text in earlier or [] if lexical_similarity(item["event"], text) >= SAME_AS_EARLIER), "")
        if told:
            problems.append(f"第 {item['number']} 章重复了前面各卷已经发生的事：{told[:50]}")
        if not twin and not told:
            problems += _staged_before(item, [*scenes, *((other["number"], staged(other)) for other in beats[:position])], set(names))
    for position in range(2, len(beats)):
        methods = [beats[position - step]["method"] for step in range(3)]
        if methods[0] and len(set(methods)) == 1:
            problems.append(f"第 {beats[position - 2]['number']}-{beats[position]['number']} 章连续用“{methods[0]}”推进")
            break
    for name, pattern in DEVICES.items():
        used = [str(item["number"]) for item in beats if pattern.search(f"{item['event']}{item['method']}")]
        if len(used) > MAX_DEVICE_USES:
            problems.append(f"“{name}”在第 {'、'.join(used)} 章反复使用，最多保留两次，其余换一种推进")
    problems += _staging_problems(beats) + _losing_streaks(beats)
    problems += _early_answers(beats, duties, known or set(), list(people)) + _moved_reveals(beats, duties)
    problems += _withheld_answers(beats, duties)
    problems += _hollow_duties(beats, duties, set(names), finale) + _untold_turns(beats, duties, set(names), finale)
    problems += thin_work(beats, duties) + early_money(beats, duties)
    problems += stalemates(beats, people) + split_events(beats, duties, set(names)) + same_table(beats, scenes, people, set(names))
    problems += clock_problems(item["event"] for item in beats)
    start, end = span
    if finale:
        problems += finale_problems(beats, finale) + _spent_endings(beats, duties, finale, set(names))
    elif final and end - start >= 5:
        low, high = climax_window(start, end)
        climax = [item["number"] for item in beats if item["climax"]]
        if beats[-1]["number"] >= low and (not climax or not low <= climax[0] <= high):
            problems.append(f"高潮要放在第 {low}-{high} 章之间，后面留出结局和各人的代价，不能堆在最后一章")
    problems += both_ends(beats, duties, last=end, final=final)
    opening = [item for item in beats if start == 1 and item["number"] <= OPENING_CHAPTERS]
    unexplained = [str(item["number"]) for item in opening if len(item["reader_learns"]) < 8]
    if unexplained:
        problems.append(f"第 {'、'.join(unexplained)} 章没有写 reader_learns，读者会不清楚主角是谁、为什么着急")
    return problems


def by_words_only(problem: str) -> bool:
    """Whether a problem rests on nothing but words two lines share: whoever reads the lines knows better."""
    return bool(_SHARED_WORDS.search(problem))


def badness(problems: list[str]) -> tuple[int, int]:
    """Fewer problems first, then fewer chapters named in them."""
    return len(problems), sum(len(re.findall(r"\d+", text)) for text in problems)


def _robbed(now: str, then: str, owed: list[str] | None) -> str:
    """What the new wording lost of the old one, or of what the old one had of the ``owed`` texts; ``""`` when it kept enough.

    One clause gone is too much: 把余债的账页撕了 is a small part of an ending, and all of one man's.
    """
    old, new = _chinese_bigrams(then), _chinese_bigrams(now)
    words = old if owed is None else old & set().union(*map(_chinese_bigrams, owed))
    clauses = {
        part: pairs for text in ([then] if owed is None else owed) for part in _CLAUSE.findall(text)
        if len(pairs := _chinese_bigrams(part)) >= MIN_CLAUSE
    }
    kept = {part: len(pairs & new) / len(pairs) for part, pairs in clauses.items() if len(pairs & old) >= CLAUSE_TOLD * len(pairs)}
    gone = [part for part, share in kept.items() if share < CLAUSE_GONE]
    if len(words & new) >= OWED_KEPT * len(words) and (owed is None or not gone):
        return ""
    return "、".join(gone[:3] or sorted(kept, key=kept.__getitem__)[:1] or [then])[:LOST_LENGTH]


def owed_lost(beats: list[dict[str, Any]], laid: list[dict[str, Any]], duties: list[dict[str, str]], peak: int) -> dict[int, str]:
    """What a correction took from the chapters it robbed of what they are there for, by number.

    That is the climax, a turn, a goal, long work, an answer, a part of the ending.
    """
    owed = {
        duty["code"]: str(duty["truth"] if duty["kind"] == "M" else duty.get("part") or duty["text"])
        for duty in duties if duty["kind"] in "TEGW" or duty.get("revealed")
    }
    before = {item["number"]: item["event"] for item in laid}
    lost = {
        item["number"]: _robbed(
            item["event"], before.get(item["number"], ""),
            None if item["number"] == peak else [owed[code] for code in item["covers"] if code in owed],
        )
        for item in beats
    }
    return {number: text for number, text in lost.items() if text}


def owed_cut(beats: list[dict[str, Any]], laid: list[dict[str, Any]], duties: list[dict[str, str]], peak: int) -> int:
    return CUT * len(owed_lost(beats, laid, duties, peak))


def owed_route_lost(routes: list[dict[str, Any]], laid: list[dict[str, Any]], volume: dict[str, Any]) -> dict[int, str]:
    """The same for finished routes: what the beat sheet binds a chapter to has to survive a correction.

    A route read together with its beat carries the ``event``, which is held to the same.
    What stands in ``must_keep`` is told as well: the writer is bound to it, so a
    corrected goal need not say it a second time.
    """
    def told(route: dict[str, Any]) -> str:
        return "；".join(str(text) for text in (
            *(route.get(key, "") for key in ("goal", "conflict", "turning_point", "ending_hook")), *(route.get("must_keep") or []),
        ))

    before = {int(item["number"]): told(item) for item in laid}
    lost = {}
    for route in routes:
        number = int(route["number"])
        beat = next((item for item in volume.get("beats") or [] if int(item.get("number", 0) or 0) == number), {})
        event = str(beat.get("event", ""))
        bound = [*beat.get("turns", []), *(str(text) for text in beat.get("duties", []) if str(text).startswith(("揭开谜团", GOAL_DUTY)))]
        if beat.get("climax"):
            bound.append(event)
        if bound and (gone := _robbed(told(route), before.get(number, ""), bound) or _robbed(str(route.get("event", event)), event, bound)):
            lost[number] = gone
    return lost


def owed_route_cut(routes: list[dict[str, Any]], laid: list[dict[str, Any]], volume: dict[str, Any]) -> int:
    return CUT * len(owed_route_lost(routes, laid, volume))


def _repair_dates(beats: list[dict[str, Any]], before: str) -> None:
    """A date that runs back is worse than none: clear it."""
    previous = before
    for item in beats:
        if item["date"] and previous and runs_backwards(previous, item["date"]):
            item["date"] = ""
        previous = item["date"] or previous


def _slot(beats: list[dict[str, Any]], wanted: int, *, turn: bool = False) -> dict[str, Any]:
    """The chapter nearest to ``wanted`` that still has room."""
    def cost(item: dict[str, Any]) -> tuple[int, int]:
        load = len(item["covers"])
        blocked = turn and any(code.startswith("T") for code in item["covers"])
        return (99 if blocked else max(0, load - 1)), abs(item["number"] - wanted)
    return min(beats, key=cost)


def _give_turn(beats: list[dict[str, Any]], turns: list[dict[str, str]], duty: dict[str, str], wanted: int) -> dict[str, Any]:
    """The chapter that carries a turn the model left out, in the order of the turns.

    A chapter nothing else depends on gives its event up; two events in one
    chapter would leave no room for either.
    """
    order = turns.index(duty)
    where = {code: item["number"] for item in beats for code in item["covers"]}
    low = max([where[item["code"]] for item in turns[:order] if item["code"] in where], default=0)
    high = min([where[item["code"]] for item in turns[order + 1:] if item["code"] in where], default=beats[-1]["number"] + 1)
    between = [item for item in beats if low < item["number"] < high] or beats
    free = [item for item in between if not item["covers"]]
    if not free:
        return _slot(between, wanted, turn=True)
    target = min(free, key=lambda item: abs(item["number"] - wanted))
    target.update({"event": duty["text"][:200], "scene": "", "method": "", "gain": ""})
    return target


def _show_work(beats: list[dict[str, Any]], code: str, start: int, end: int) -> None:
    """Chapters for work that takes many days: one early and one late, where the model has given it fewer."""
    for share in (0.35, 0.7):
        carrying = [item["number"] for item in beats if code in item["covers"]]
        free = [item for item in beats if item["number"] not in carrying]
        if len(carrying) < WORK_CHAPTERS and free:
            _slot(free, start + round(share * (end - start)))["covers"].append(code)


def _ending_places(start: int, end: int, count: int, final: bool, finale: Finale | None) -> list[int]:
    """The chapter of every part of the ending: the day itself first when one is fixed, then one chapter each."""
    if finale:
        places = [finale.climax, *finale.after]
        return [places[min(index, len(places) - 1)] for index in range(count)]
    room = ending_chapters(start, end) if final else 0
    first = end - min(max(room, 1), max(count, 1)) + 1
    return [min(end, first + index) for index in range(count)]


def complete_beats(
    beats: list[dict[str, Any]], duties: list[dict[str, str]], *,
    span: tuple[int, int], final: bool, before: str = "", names: Iterable[str] = (), finale: Finale | None = None,
) -> list[dict[str, Any]]:
    """Place by code whatever the model left out or left on the wrong day."""
    settle_dates(beats, duties, before)
    _repair_dates(beats, before)
    start, end = span
    endings = [item for item in duties if item["kind"] == "E"]
    closing = _ending_places(start, end, len(endings), final, finale)
    if finale:
        make_room(beats, finale, [(item["code"], item.get("part") or item["text"]) for item in endings], names)
    for item in beats:
        # An ending told before the climax is not an ending.
        item["covers"] = [code for code in item["covers"] if code[0] != "E" or item["number"] >= min(closing, default=end)]
    placed = {code for item in beats for code in item["covers"]}
    turns = [item for item in duties if item["kind"] == "T"]
    last_turn = finale.climax if finale else climax_window(start, end)[1] if final and end - start >= 5 else end
    for duty in duties:
        if duty["kind"] == "W":
            _show_work(beats, duty["code"], start, last_turn)
            continue
        if duty["code"] in placed:
            continue
        order = [item for item in duties if item["kind"] == duty["kind"]].index(duty)
        same = len([item for item in duties if item["kind"] == duty["kind"]])
        if duty["kind"] == "R":
            target = beats[0]
        elif duty["kind"] == "E":
            wanted = closing[endings.index(duty)]
            target = next((item for item in beats if item["number"] == wanted), beats[-1])
        elif duty["kind"] == "D" or fixed_day_of(duty, duties):
            target = take_fixed_day(beats, fixed_day_of(duty, duties) or duty["text"].split("：")[0], before) or beats[-1]
        else:
            wanted = start + round((order + 1) * (last_turn - start) / max(1, len(turns) if duty["kind"] == "T" else same + 1))
            if duty.get("revealed") and start <= int(duty.get("chapter") or 0) <= end:
                wanted = int(duty["chapter"])
            target = _give_turn(beats, turns, duty, wanted) if duty["kind"] == "T" else _slot(beats, wanted)
        target["covers"].append(duty["code"])
    mend_both_ends(beats, duties, last=end, final=final)
    tell_danger(beats, duties)
    return beats


def settle_climax(
    beats: list[dict[str, Any]], *, span: tuple[int, int], final: bool, finale: Finale | None = None
) -> None:
    """Exactly one climax in the last volume: the author's last fixed day, or a chapter early enough to leave an ending."""
    start, end = span
    low, high = climax_window(start, end)
    chosen = next(
        (item for item in reversed(beats[:-1]) if days_outside(item["date"], finale.date) == 0), None
    ) if finale else None
    if chosen is None and final and end - start >= 5:
        inside = [item for item in beats if low <= item["number"] <= high]
        with_turn = [item for item in inside if any(code.startswith("T") for code in item["covers"])]
        marked = [item for item in inside if item["climax"]]
        chosen = (marked or with_turn[-1:] or inside[-1:] or [None])[0]
    for item in beats:
        item["climax"] = item is chosen
