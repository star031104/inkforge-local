"""A dated beat sheet for one volume, settled before its chapter routes.

Routes are planned one at a time.  Without a sheet nothing decides in which
chapter a subplot, a mystery or a fixed day belongs, the last turning point
always lands in the last chapter, and a later volume cannot see what an
earlier one has already told.  One small call lays the volume out, code checks
it, and whatever is still missing is placed by code.
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from app.core.text import bounded_excerpt
from app.llm.json_schemas import object_schema
from app.llm.providers import is_local_endpoint
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_VOLUME_BEATS_PROMPT
from app.planning.route_validation import takes_turn
from app.planning.validation import _director_chapter_seed, character_name_bigrams
from app.story.calendar import gap_days, parse_story_dates, runs_backwards
from app.story.focus import chinese_number
from app.story.memory import lexical_similarity, terms

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

CLOUD_BATCH = 24
LOCAL_BATCH = 8
SAME_IN_VOLUME = 0.55
SAME_AS_EARLIER = 0.5
MAX_DUTIES = 2
OPENING_CHAPTERS = 3
CLIMAX_FROM, CLIMAX_TO = 0.6, 0.88
# Devices that turn a volume into one long cat-and-mouse game when overused.
DEVICES = {
    "限期逼迫": re.compile(r"限[他她其]?[一二三四五六七八九十两半]{1,2}(?:日|天|个?时辰)|[三五七十]日之内|[三五七十]日内"),
    "查抄搜检": re.compile(r"查抄|搜检|搜查|抄没|查封|搜屋"),
    "藏匿转移": re.compile(r"藏[好起在入进匿]|藏匿|转移|调包|掉包"),
    "偷听尾随": re.compile(r"偷听|窃听|尾随|跟踪"),
}
MAX_DEVICE_USES = 2

BEATS_SCHEMA = object_schema({
    "beats": {"type": "array", "items": object_schema(
        {
            "number": {"type": "integer"}, "date": {"type": "string"}, "event": {"type": "string"},
            "method": {"type": "string"}, "covers": {"type": "array", "items": {"type": "string"}},
            "reader_learns": {"type": "string"}, "climax": {"type": "boolean"},
        },
        ["number", "event"],
    )},
})


def _span(volume: dict[str, Any]) -> tuple[int, int]:
    return int(volume["chapter_start"]), int(volume["chapter_end"])


def _position(project: dict[str, Any], volume: dict[str, Any]) -> tuple[int, int]:
    volumes = project.get("planning", {}).get("volumes", [])
    index = next((i for i, item in enumerate(volumes) if item.get("id") == volume.get("id")), 0)
    return index, len(volumes)


def earlier_volumes(project: dict[str, Any], volume: dict[str, Any]) -> list[dict[str, Any]]:
    index, _total = _position(project, volume)
    return project.get("planning", {}).get("volumes", [])[:index]


def _chapter_event(volume: dict[str, Any], number: int) -> str:
    """What a planned chapter does, from its route or else its beat."""
    route = next((item for item in volume.get("chapters", []) if int(item.get("number", 0) or 0) == number), None)
    if route:
        return str(route.get("goal", "")).strip()
    beat = next((item for item in volume.get("beats", []) if int(item.get("number", 0) or 0) == number), None)
    return str((beat or {}).get("event", "")).strip()


def volume_ledger(volumes: list[dict[str, Any]], limit: int = 3200, *, chapters: bool = True) -> str:
    """What earlier volumes already told: the last one in detail, the rest in brief."""
    lines: list[str] = []
    for offset, volume in enumerate(volumes):
        last = offset == len(volumes) - 1
        turns = "；".join(str(item) for item in volume.get("turning_points", []) if str(item).strip())
        lines.append(
            f"第{volume.get('number', offset + 1)}卷《{volume.get('title', '')}》"
            f"（{volume.get('time_span', '') or '时间未写明'}）：{turns if last or len(volumes) <= 3 else ''}"
            f"｜卷末：{volume.get('ending_state', '')}"
        )
        if last and chapters and volume.get("chapter_start"):
            start, end = _span(volume)
            lines.extend(
                f"  第{number}章：{event[:90]}"
                for number in range(start, end + 1) if (event := _chapter_event(volume, number))
            )
    text = "\n".join(lines)
    return text if len(text) <= limit else bounded_excerpt(text, limit)


def numbered_volumes(expanded: list[dict[str, Any]], contracts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Volume blueprints that are not in the project yet, with number and time span."""
    return [
        {"number": index + 1, "time_span": contracts[index].get("time_span", "") if index < len(contracts) else "", **item}
        for index, item in enumerate(expanded)
    ]


def dates_in_volume(project: dict[str, Any], volume: dict[str, Any]) -> list[dict[str, str]]:
    """The author's fixed days that fall inside this volume."""
    fixed = project.get("planning", {}).get("fixed_dates", [])
    index, total = _position(project, volume)
    span = parse_story_dates(volume.get("time_span"))
    inside = []
    for item in fixed:
        dates = parse_story_dates(item.get("date"))
        if not dates:
            continue
        if len(span) >= 2:
            after, before = gap_days(span[0], dates[0]), gap_days(dates[0], span[-1])
            if after is not None and before is not None and after >= -3 and before >= -3:
                inside.append(item)
        elif index == total - 1:
            inside.append(item)
    return inside


def _names(item: dict[str, Any]) -> list[str]:
    aliases = item.get("aliases") if isinstance(item.get("aliases"), list) else []
    return [name for name in (str(item.get("name", "")).strip(), *map(str, aliases)) if len(name) >= 2]


def unused_people(project: dict[str, Any], volume: dict[str, Any]) -> list[dict[str, Any]]:
    """Active characters no earlier volume and no duty of this one has used."""
    index, total = _position(project, volume)
    seen = " ".join(
        _chapter_event(item, number)
        for item in earlier_volumes(project, volume)
        for number in range(_span(item)[0], _span(item)[1] + 1)
    )
    seen += " ".join(str(text) for key in ("turning_points", "subplots") for text in volume.get(key, []))
    people = [
        item for item in project.get("characters", [])[1:]
        if isinstance(item, dict) and item.get("active", True) is not False
        and _names(item) and not any(name in seen for name in _names(item))
    ]
    return people[: min(5, math.ceil(len(people) / max(1, total - index)))]


def _reveal_chapter(answer: dict[str, Any]) -> int:
    """The chapter the bible names for a reveal (``约第二十四章``); 0 when it names none."""
    match = re.search(r"第\s*(\d+|[零一二两三四五六七八九十百]+)\s*章", str(answer.get("reveal", "")))
    return chinese_number(match.group(1)) if match else 0


def volume_duties(project: dict[str, Any], volume: dict[str, Any]) -> list[dict[str, str]]:
    """Everything the volume must place in some chapter, each with a code."""
    index, total = _position(project, volume)
    start, end = _span(volume)
    planning = project.get("planning", {})
    duties: list[dict[str, str]] = []

    def add(kind: str, texts: list[str]) -> None:
        duties.extend(
            {"code": f"{kind}{number}", "kind": kind, "text": text.strip()}
            for number, text in enumerate((item for item in texts if str(item).strip()), start=1)
        )

    if start == 1:
        lead = (project.get("characters") or [{}])[0]
        secret = str(lead.get("secrets", "")).strip()
        add("R", [f"第1-2章就让读者明白（书中旁人不知道）：{secret[:180]}"] if secret else [])
    add("T", [str(item) for item in volume.get("turning_points", [])])
    add("S", [str(item) for item in volume.get("subplots", [])][:6])
    answers = planning.get("master", {}).get("mystery_answers", []) or [
        {"question": str(item.get("title", ""))} for item in project.get("memory", {}).get("plot_threads", [])
        if isinstance(item, dict) and item.get("source") == "author" and item.get("status") != "closed"
    ]
    for number, item in enumerate((item for item in answers[:6] if item.get("question")), start=1):
        revealed = index == total - 1 or start <= _reveal_chapter(item) <= end
        truth = f"真相：{item['truth']}" if item.get("truth") else ""
        duties.append({
            "code": f"M{number}", "kind": "M", "question": item["question"], "truth": item.get("truth", "") if revealed else "",
            "revealed": "yes" if revealed else "",
            "text": f"谜团“{item['question']}”：" + (
                f"本卷揭开。{truth}" if revealed else f"本卷只留一条具体线索，不揭开。{truth and f'（只给你看的{truth}）'}"
            ),
        })
    add("D", [f"{item['date']}：{item['event'] or '作者写定的日子'}" for item in dates_in_volume(project, volume)])
    add("P", [f"让{item['name']}（{str(item.get('role', ''))[:40]}）出场，并且真正影响一件事" for item in unused_people(project, volume)])
    if index == total - 1:
        ending = planning.get("master", {}).get("ending_state") or volume.get("ending_state", "")
        add("E", [f"高潮之后写结局与代价：{str(ending)[:160]}"] if ending else [])
    return duties


def _numbers(value: Any, known: set[str]) -> list[str]:
    found = []
    for item in value if isinstance(value, list) else []:
        for code in re.findall(r"[RTSMDPE]\d{1,2}", str(item).upper()):
            if code in known and code not in found:
                found.append(code)
    return found


def normalize_beats(raw: Any, numbers: list[int], codes: set[str]) -> list[dict[str, Any]]:
    """One row per chapter in order; a missing chapter gets an empty row."""
    rows: dict[int, dict[str, Any]] = {}
    items = raw.get("beats") if isinstance(raw, dict) else raw
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        match = re.search(r"\d+", str(item.get("number", "")))
        number = int(match.group()) if match else 0
        if number not in numbers or number in rows:
            continue
        rows[number] = {
            "number": number,
            "date": str(item.get("date", "") or "").strip()[:40],
            "event": str(item.get("event", "") or "").strip()[:200],
            "method": str(item.get("method", "") or "").strip()[:16],
            "covers": _numbers(item.get("covers"), codes),
            "reader_learns": str(item.get("reader_learns", "") or "").strip()[:120],
            "climax": item.get("climax") is True,
        }
    empty = {"date": "", "event": "", "method": "", "covers": [], "reader_learns": "", "climax": False}
    return [rows.get(number) or {"number": number, **empty, "covers": []} for number in numbers]


def _climax_window(start: int, end: int) -> tuple[int, int]:
    count = end - start + 1
    low = start + math.ceil(count * CLIMAX_FROM) - 1
    high = start + max(math.floor(count * CLIMAX_TO) - 1, 0)
    return min(low, end), max(min(low, end), min(high, end - 1 if count > 1 else end))


def review_beats(
    beats: list[dict[str, Any]], duties: list[dict[str, str]], *,
    span: tuple[int, int], final: bool, before: str = "", earlier: list[str] | None = None, names: Iterable[str] = (),
) -> list[str]:
    """What is wrong with a sheet, in words the planner can act on."""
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
    for position in range(2, len(beats)):
        methods = [beats[position - step]["method"] for step in range(3)]
        if methods[0] and len(set(methods)) == 1:
            problems.append(f"第 {beats[position - 2]['number']}-{beats[position]['number']} 章连续用“{methods[0]}”推进")
            break
    for name, pattern in DEVICES.items():
        used = [str(item["number"]) for item in beats if pattern.search(f"{item['event']}{item['method']}")]
        if len(used) > MAX_DEVICE_USES:
            problems.append(f"“{name}”在第 {'、'.join(used)} 章反复使用，最多保留两次，其余换一种推进")
    start, end = span
    if final and end - start >= 5:
        low, high = _climax_window(start, end)
        climax = [item["number"] for item in beats if item["climax"]]
        if beats[-1]["number"] >= low and (not climax or not low <= climax[0] <= high):
            problems.append(f"高潮要放在第 {low}-{high} 章之间，后面留出结局和各人的代价，不能堆在最后一章")
    opening = [item for item in beats if start == 1 and item["number"] <= OPENING_CHAPTERS]
    unexplained = [str(item["number"]) for item in opening if len(item["reader_learns"]) < 8]
    if unexplained:
        problems.append(f"第 {'、'.join(unexplained)} 章没有写 reader_learns，读者会不清楚主角是谁、为什么着急")
    return problems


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


def complete_beats(
    beats: list[dict[str, Any]], duties: list[dict[str, str]], *,
    span: tuple[int, int], final: bool, before: str = "",
) -> list[dict[str, Any]]:
    """Place by code whatever the model left out."""
    _repair_dates(beats, before)
    start, end = span
    placed = {code for item in beats for code in item["covers"]}
    turns = [item for item in duties if item["kind"] == "T"]
    last_turn = _climax_window(start, end)[1] if final and end - start >= 5 else end
    for duty in duties:
        if duty["code"] in placed:
            continue
        order = [item for item in duties if item["kind"] == duty["kind"]].index(duty)
        same = len([item for item in duties if item["kind"] == duty["kind"]])
        if duty["kind"] == "R":
            target = beats[0]
        elif duty["kind"] == "E":
            target = beats[-1]
        elif duty["kind"] == "D":
            dates = parse_story_dates(duty["text"].split("：")[0])
            target = next(
                (
                    item for item in beats
                    if (own := parse_story_dates(item["date"])) and dates
                    and (gap := gap_days(dates[0], own[-1])) is not None and gap >= 0
                ),
                beats[-1],
            )
        else:
            wanted = start + round((order + 1) * (last_turn - start) / max(1, len(turns) if duty["kind"] == "T" else same + 1))
            target = _slot(beats, wanted, turn=duty["kind"] == "T")
        target["covers"].append(duty["code"])
    return beats


def settle_climax(beats: list[dict[str, Any]], *, span: tuple[int, int], final: bool) -> None:
    """Exactly one climax in the last volume, early enough to leave an ending."""
    start, end = span
    low, high = _climax_window(start, end)
    chosen = None
    if final and end - start >= 5:
        inside = [item for item in beats if low <= item["number"] <= high]
        with_turn = [item for item in inside if any(code.startswith("T") for code in item["covers"])]
        marked = [item for item in inside if item["climax"]]
        chosen = (marked or with_turn[-1:] or inside[-1:] or [None])[0]
    for item in beats:
        item["climax"] = item is chosen


def _year_prefix(*texts: Any) -> str:
    """``定波七年`` from the first text that writes an era or a year."""
    for text in texts:
        # Only with a month behind it: 三年后 is a distance, not a year.
        match = re.search(
            r"(?:[\u3400-\u9fff]{2})?(?:元|\d{1,4}|[零〇一二三四五六七八九十百廿卅]{1,5})年(?=\s*闰?(?:[正冬腊]|\d{1,2}|[一二三四五六七八九十]{1,2})月)",
            str(text or ""),
        )
        if match:
            return match.group()
    return ""


def carry_year(beats: list[dict[str, Any]], prefix: str) -> None:
    """Give a bare ``五月初三`` the year in force, so days can be counted."""
    previous = ""
    for item in beats:
        dates = parse_story_dates(item["date"])
        if not dates:
            continue
        if dates[0].year is None and prefix and not (previous and dates[0].in_year + 180 < parse_story_dates(previous)[-1].in_year):
            item["date"] = f"{prefix}{item['date']}"[:40]
        prefix = _year_prefix(item["date"]) or prefix
        previous = item["date"]


def _step(duty: dict[str, str], last: bool) -> str:
    """What one chapter does for a duty that may run through several chapters.

    The sheet's planner sees where a subplot ends and why a mystery happened;
    a single chapter told the same would deliver the whole of it at once.
    """
    if duty["kind"] == "S":
        name = re.split(r"[：:，,。；]", duty["text"], maxsplit=1)[0][:24]
        return f"支线“{name}”往前走一步，走到哪里以本章事件为准"
    if duty["kind"] == "M":
        if duty.get("revealed") and last:
            return f"揭开谜团“{duty['question']}”" + (f"：{duty['truth']}" if duty.get("truth") else "")
        return f"给谜团“{duty['question']}”留一条读者看得见的线索，不揭开"
    return duty["text"]


def saved_beats(beats: list[dict[str, Any]], duties: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Codes turned back into text, which is what the route step reads."""
    by_code = {item["code"]: item for item in duties}
    last = {code: item["number"] for item in beats for code in item["covers"]}
    rows = []
    for item in beats:
        covered = [by_code[code] for code in item["covers"] if code in by_code]
        rows.append({
            "number": item["number"], "date": item["date"], "event": item["event"], "method": item["method"],
            "reader_learns": item["reader_learns"], "climax": item["climax"],
            "turns": [duty["text"] for duty in covered if duty["kind"] == "T"],
            "duties": [_step(duty, last[duty["code"]] == item["number"]) for duty in covered if duty["kind"] != "T"],
        })
    return rows


def _share(duties: list[dict[str, str]], batch: int, batches: int) -> list[dict[str, str]]:
    """The duties of one batch when a long volume needs several calls."""
    if batches == 1:
        return duties
    share = []
    for kind in dict.fromkeys(item["kind"] for item in duties):
        same = [item for item in duties if item["kind"] == kind]
        if kind == "R":
            chosen = same if batch == 0 else []
        elif kind == "E":
            chosen = same if batch == batches - 1 else []
        else:
            chosen = [item for order, item in enumerate(same) if order * batches // len(same) == batch]
        share.extend(chosen)
    return share


def settled_event(project: dict[str, Any], volume: dict[str, Any], number: int) -> str:
    """What this chapter is already bound to: the author's own chapter seed, or the chapter as written."""
    seed = _director_chapter_seed(project, int(volume.get("number", 0) or 0), number)
    if seed:
        return str(seed)[:300]
    chapters = project.get("chapters", [])
    chapter = chapters[number - 1] if number <= len(chapters) else {}
    return str(chapter.get("summary", ""))[:300] if str(chapter.get("content", "")).strip() else ""


def beats_context(
    project: dict[str, Any], volume: dict[str, Any], duties: list[dict[str, str]],
    numbers: list[int], done: list[dict[str, Any]],
) -> str:
    index, total = _position(project, volume)
    start, end = _span(volume)
    master = project.get("planning", {}).get("master", {})
    volumes = project.get("planning", {}).get("volumes", [])
    people = "\n".join(
        f"- {item.get('name', '')}：{str(item.get('role', ''))[:60]}。{str(item.get('description', ''))[:120]}"
        for item in project.get("characters", [])[:16] if item.get("active", True) is not False
    )
    following = volumes[index + 1] if index + 1 < total else None
    ledger = volume_ledger(volumes[:index])
    listed = "\n".join(f"- {item['code']}：{item['text']}" for item in duties)
    settled = "\n".join(f"第{number}章：{text}" for number in numbers if (text := settled_event(project, volume, number)))
    earlier_rows = "\n".join(f"第{item['number']}章 {item['date']}：{item['event']}" for item in done)
    return f"""{author_block(project, project.get('production_spec', ''), 5000, 1500)}
【全书方向】
核心冲突：{str(master.get('central_conflict', ''))[:360]}
结局：{str(master.get('ending_state', ''))[:300]}
【人物】
{people}
【作者规则】
{bounded_excerpt(project.get('book_rules', ''), 1600)}
【前面已经发生（只能承接后果，不得再写一遍）】
{ledger or '这是第一卷，前面没有内容。'}
【本卷】
第 {index + 1}/{total} 卷《{volume.get('title', '')}》，第 {start}-{end} 章{'；这是最后一卷' if index == total - 1 else ''}
时间跨度：{volume.get('time_span', '')}
主要场域：{volume.get('primary_arena', '')}
目标：{volume.get('goal', '')}
冲突：{volume.get('conflict', '')}
梗概：{volume.get('synopsis', '')}
卷末状态：{volume.get('ending_state', '')}
【下一卷（本卷不得写到）】
{f"《{following.get('title', '')}》：{str(following.get('goal', ''))[:160]}" if following else '没有下一卷'}
【必排事项】
{listed or '无'}
{f"【已经写定的章，event 照它写】{chr(10)}{settled}{chr(10)}" if settled else ''}【本次要排的章】
第 {numbers[0]}-{numbers[-1]} 章，共 {len(numbers)} 行{f'。前面各章已经排好：{chr(10)}{earlier_rows}' if done else ''}"""


async def plan_volume_beats(
    project: dict[str, Any], volume: dict[str, Any], completion: Completion
) -> tuple[list[dict[str, Any]], list[str]]:
    """``(beats, warnings)``; never raises for a bad model reply."""
    settings = project.get("settings", {})
    start, end = _span(volume)
    index, total = _position(project, volume)
    final = index == total - 1
    size = LOCAL_BATCH if is_local_endpoint(settings) else CLOUD_BATCH
    chapters = list(range(start, end + 1))
    groups = [chapters[offset: offset + size] for offset in range(0, len(chapters), size)]
    duties = volume_duties(project, volume)
    names = character_name_bigrams(project)
    earlier = [
        text for item in earlier_volumes(project, volume)
        for number in range(_span(item)[0], _span(item)[1] + 1) if (text := _chapter_event(item, number))
    ]
    before = next(
        (
            str(row.get("date", "")) for item in reversed(earlier_volumes(project, volume))
            for row in reversed(item.get("beats", [])) if parse_story_dates(row.get("date"))
        ),
        "",
    )
    done: list[dict[str, Any]] = []
    warnings: list[str] = []
    for batch, numbers in enumerate(groups):
        share = _share(duties, batch, len(groups))
        codes = {item["code"] for item in share}
        messages = [
            {"role": "system", "content": DIRECTOR_VOLUME_BEATS_PROMPT},
            {"role": "user", "content": beats_context(project, volume, share, numbers, done)},
        ]
        last_date = next((item["date"] for item in reversed(done) if item["date"]), before)
        checks = {"span": (start, end), "final": final, "before": last_date}
        told = earlier + [item["event"] for item in done]
        best: list[dict[str, Any]] | None = None
        found: list[str] = []
        for attempt in range(2):
            call = messages if best is None else [*messages, {"role": "user", "content": (
                "上一版节拍表如下：\n" + json.dumps({"beats": best}, ensure_ascii=False)
                + "\n需要改正：\n" + "\n".join(f"- {text}" for text in found[:12])
                + "\n只改有问题的章，其余照旧，完整返回全部各章。"
            )}]
            try:
                result, notes = await completion(
                    settings, call, temperature=0.4 if attempt == 0 else 0.3,
                    max_tokens=900 + 170 * len(numbers), timeout_seconds=300,
                    validate=_validate_shape(numbers), token_ceiling=1600 + 260 * len(numbers),
                    schema=BEATS_SCHEMA,
                )
            except (ValueError, KeyError, TypeError) as exc:
                warnings.append(f"第 {numbers[0]}-{numbers[-1]} 章节拍表第 {attempt + 1} 次生成失败：{str(exc)[:120]}")
                break
            warnings.extend(notes)
            beats = normalize_beats(result, numbers, codes)
            problems = review_beats(beats, share, earlier=told, names=names, **checks)
            if best is None or len(problems) < len(found):
                best, found = beats, problems
            if not found:
                break
        rows = complete_beats(best or normalize_beats({}, numbers, codes), share, **checks)
        if found:
            warnings.append(
                f"第 {numbers[0]}-{numbers[-1]} 章节拍表仍有 {len(found)} 处不理想，已由程序补齐必排事项："
                + "；".join(text[:70] for text in found[:3])
            )
        done.extend(rows)
    for item in done:
        item["event"] = settled_event(project, volume, item["number"]) or item["event"]
    settle_climax(done, span=(start, end), final=final)
    fixed = project.get("planning", {}).get("fixed_dates", [])
    carry_year(done, _year_prefix(before, volume.get("time_span"), *(item.get("date") for item in fixed)))
    return saved_beats(done, duties), warnings


def _validate_shape(numbers: list[int]) -> Callable[[dict[str, Any]], None]:
    def validate(result: dict[str, Any]) -> None:
        rows = [item for item in normalize_beats(result, numbers, set()) if len(item["event"]) >= 10]
        if len(rows) < max(1, math.ceil(len(numbers) * 0.7)):
            raise ValueError(f"节拍表应有 {len(numbers)} 行，只读到 {len(rows)} 行")
    return validate


def render_beats(volume: dict[str, Any], number: int) -> str:
    """This chapter's row plus its neighbours, for the route step."""
    rows = volume.get("beats", [])
    if not rows:
        return ""
    by_number = {int(item["number"]): item for item in rows}
    lines = [
        f"第{item['number']}章（{item['date'] or '日期未定'}）：{item['event']}"
        for item in rows if number - 4 <= int(item["number"]) < number and item.get("event")
    ]
    own = by_number.get(number)
    text = ["【前几章的节拍】", *(lines or ["本卷开头，前面没有。"])] if own else []
    if own:
        text += [
            "【本章节拍（按它设计本章）】",
            f"日期：{own['date'] or '承接上一章'}",
            f"事件：{own['event'] or '按本卷梗概推进一步'}",
        ]
        if own.get("method"):
            text.append(f"推进办法：{own['method']}")
        text += [f"必须写到：{item}" for item in own.get("duties", [])]
        if own.get("reader_learns"):
            text.append(f"读者要弄明白：{own['reader_learns']}")
        if own.get("climax"):
            text.append("本章是全书高潮，后面各章只写结局和代价。")
    following = [
        f"第{item['number']}章（{item['date'] or '日期未定'}）：{item['event'][:60]}"
        for item in rows if number < int(item["number"]) <= number + 2 and item.get("event")
    ]
    if following:
        text += ["【后两章的安排（留给它们，本章不得写到）】", *following]
    return "\n".join(text)


def render_batch_beats(volume: dict[str, Any], numbers: list[int]) -> str:
    """The rows of several chapters planned in one call, and what stays for later ones."""
    rows = {int(item["number"]): item for item in volume.get("beats", [])}
    own = [
        f"第{number}章（{item['date'] or '承接上一章'}）：{item['event']}"
        + "".join(f"；必须写到：{duty}" for duty in item.get("duties", []))
        + (f"；读者要弄明白：{item['reader_learns']}" if item.get("reader_learns") else "")
        + ("；这是全书高潮" if item.get("climax") else "")
        for number in numbers if (item := rows.get(number)) and item.get("event")
    ]
    if not own:
        return ""
    later = [
        f"第{number}章（{item['date'] or '日期未定'}）：{item['event'][:60]}"
        for number in (numbers[-1] + 1, numbers[-1] + 2) if (item := rows.get(number)) and item.get("event")
    ]
    return "\n".join([
        "【本批各章的节拍（按它设计，日期和事件不可改）】", *own,
        *(["【之后两章的安排（留给它们，本批不得写到）】", *later] if later else []),
    ])


def chapter_beat_text(project: dict[str, Any], beat: dict[str, Any]) -> str:
    """The beat of one chapter and the truth behind the mysteries, for the chapter planner."""
    lines: list[str] = []
    if beat:
        lines += ["【本章节拍】", f"事件：{beat.get('event', '')}"]
        lines += [f"必须写到：{item}" for item in beat.get("duties", [])]
        if beat.get("reader_learns"):
            lines.append(f"读者到章末要弄明白：{beat['reader_learns']}")
        if beat.get("climax"):
            lines.append("本章是全书高潮，后面各章只写结局和代价。")
    answers = project.get("planning", {}).get("master", {}).get("mystery_answers", [])
    if answers:
        lines.append("【谜团真相（只供你安排线索；没到揭开时机，计划里不得让人物知道，也不得让旁白说破）】")
        lines += [
            f"- {item['question']}：{item['truth']}" + (f"（揭开时机：{item['reveal']}）" if item.get("reveal") else "")
            for item in answers
        ]
    return "\n".join(lines)


def beat_repeats_earlier(text: str, volumes: list[dict[str, Any]]) -> str:
    """The earlier planned event ``text`` tells again, or ``""``."""
    if len(terms(text)) < 12:
        return ""
    for volume in volumes:
        for number in range(_span(volume)[0], _span(volume)[1] + 1):
            event = _chapter_event(volume, number)
            if event and lexical_similarity(text, event) >= SAME_AS_EARLIER:
                return event
    return ""
