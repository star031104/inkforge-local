"""A dated beat sheet for one volume, settled before its chapter routes.

Routes are planned one at a time.  Without a sheet nothing decides in which
chapter a subplot, a mystery or a fixed day belongs, the last turning point
always lands in the last chapter, and a later volume cannot see what an
earlier one has already told.  One call collects happenings, a second lays the
volume out, code checks it, and whatever is still missing is placed by code.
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
from app.llm.structured_output import LONG_READ_TOKENS, PLAN
from app.planning.answers import with_fates
from app.planning.beat_review import (
    SAME_AS_EARLIER,
    badness,
    complete_beats,
    owed_cut,
    owed_lost,
    review_beats,
    settle_climax,
    staged,
    still_won,
)
from app.planning.chapter_questions import question_chapters
from app.planning.cut_back import cut_back
from app.planning.incidents import imagine_incidents
from app.planning.danger import danger_duty, tell_danger
from app.planning.doubts import beat_rows
from app.planning.ending import settle_ending
from app.planning.long_work import work_duties, work_step
from app.planning.first_page import opening_duty
from app.planning.milestones import GOAL_DUTY, unplaced_goals
from app.planning.opening import author_block
from app.planning.own_questions import own_questions
from app.planning.prompts import DIRECTOR_VOLUME_BEATS_PROMPT
from app.planning.read_through import Reading, dated_before, read_through
from app.planning.reveals import (
    ALOUD,
    TORN,
    known_words,
    last_chapter,
    leaks,
    reasons_in,
    reveal_duty,
    split_answers,
    still_secret,
    with_reveals,
)
from app.planning.route_validation import volume_beat
from app.planning.rule_breaks import rule_questions
from app.planning.schedule import Finale, ending_chapters, ending_parts, finale_lines, one_day_each, plan_finale
from app.planning.turn_figures import follow_figures
from app.planning.validation import _chinese_bigrams, _director_chapter_seed, character_name_bigrams
from app.planning.written import standing, volume_text, written_events
from app.story.calendar import StoryDate, gap_days, parse_story_dates, proper_days, span_dates
from app.story.chapter_moves import move_kind
from app.story.core_facts import CHOICE, authors_words, both_claimed
from app.story.memory import lexical_similarity, terms
from app.story.season import seasons_of

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

CLOUD_BATCH = 24
# Days a fixed day may lie outside a volume and still belong to it.
DAY_SLACK = 3
LOCAL_BATCH = 8
CLOUD_ROUNDS, LOCAL_ROUNDS = 3, 2
LATER_LIMIT = 30
# So many of the next chapters are shown with everything that happens in them, and so much of each one behind them.
LATER_FULL, LATER_LINE = 3, 60
# A later event is close to a chapter when this much of its wording is on stage.
RESERVED_WORDS, RESERVED_SHARE = 5, 0.3
MAX_RESERVED, RESERVED_LINE = 3, 60
WRITTEN_LENGTH = 260
# How much of a planned chapter an earlier volume is told by, at least; as much as ``WRITTEN_LENGTH`` where there is room.
PLANNED_LENGTH = 90

BEATS_SCHEMA = object_schema({
    "beats": {"type": "array", "items": object_schema(
        {
            "number": {"type": "integer"}, "date": {"type": "string"}, "scene": {"type": "string"},
            "event": {"type": "string"}, "method": {"type": "string"}, "covers": {"type": "array", "items": {"type": "string"}},
            "gain": {"type": "string"}, "reader_learns": {"type": "string"}, "climax": {"type": "boolean"},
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


def volume_aims(volume: dict[str, Any]) -> str:
    """What the volume is to bring about: its goal, its last state, and how its people change."""
    arcs = "；".join(str(item) for item in volume.get("character_arcs", []) if str(item).strip())
    return "\n".join(
        f"{label}：{text}" for label, text in (
            ("目标", volume.get("goal", "")), ("卷末状态", volume.get("ending_state", "")), ("人物的变化", arcs),
        ) if str(text or "").strip()
    )


def volume_ledger(
    volumes: list[dict[str, Any]], limit: int = 3200, *, chapters: bool = True, written: dict[int, str] | None = None,
) -> str:
    """What earlier volumes already told: the last one in detail, the rest in brief.

    ``written`` are the summaries of chapters that have prose; they replace
    what the plan had meant those chapters to do.
    """
    told = written or {}
    lines: list[str] = []
    for offset, volume in enumerate(volumes):
        last = offset == len(volumes) - 1
        # A finished volume is told by its chapters; what it was planned to end on may have come out differently.
        finished = last and chapters and volume.get("chapter_start") and _span(volume)[1] in told
        turns = "；".join(str(item) for item in volume.get("turning_points", []) if str(item).strip())
        lines.append(
            f"第{volume.get('number', offset + 1)}卷《{volume.get('title', '')}》"
            f"（{volume.get('time_span', '') or '时间未写明'}）："
            + ("已经写完，各章真正写到的是" if finished else
               f"{turns if last or len(volumes) <= 3 else ''}｜卷末：{volume.get('ending_state', '')}")
        )
        if last and chapters and volume.get("chapter_start"):
            start, end = _span(volume)
            # 只认出收尸点数页残迹 stood in front of the ninetieth character, 收尸数目不全 behind it.
            room = (limit - sum(map(len, lines))) // (end - start + 1) - 8
            planned = min(WRITTEN_LENGTH, max(PLANNED_LENGTH, room))
            lines.extend(
                f"  第{number}章：{event}" for number in range(start, end + 1)
                if (event := told[number][:WRITTEN_LENGTH] if number in told else _chapter_event(volume, number)[:planned])
            )
    text = "\n".join(lines)
    return text if len(text) <= limit else bounded_excerpt(text, limit)


def told_before(project: dict[str, Any], volume: dict[str, Any], limit: int = 3200) -> str:
    """``volume_ledger`` of the volumes ahead of this one, by their text where it exists."""
    written = written_events(project, _span(volume)[0])
    small = is_local_endpoint(project.get("settings", {}))
    return volume_ledger(earlier_volumes(project, volume), limit if small else limit * 2, written=written)


def numbered_volumes(expanded: list[dict[str, Any]], contracts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Volume blueprints that are not in the project yet, with number and time span."""
    return [
        {"number": index + 1, "time_span": contracts[index].get("time_span", "") if index < len(contracts) else "", **item}
        for index, item in enumerate(expanded)
    ]


def _inside(date: StoryDate, volume: dict[str, Any], slack: int = 0) -> bool:
    if not (span := span_dates(volume.get("time_span"))):
        return False
    after, before, whole = gap_days(span[0], date), gap_days(date, span[1]), gap_days(*span)
    if after is None or before is None or whole is None:
        return False
    # 正月十五 without a year comes after 腊月初一 and before 腊月十二, and yet not between them.
    return after >= -slack and before >= -slack and after + before <= max(whole, 0) + 2 * slack


def dates_in_volume(project: dict[str, Any], volume: dict[str, Any]) -> list[dict[str, str]]:
    """The author's fixed days that fall inside this volume.

    A day just outside every span belongs to the volume it is nearest to; one
    that an earlier volume already lived through is over.
    """
    index, total = _position(project, volume)
    volumes = project.get("planning", {}).get("volumes", [])
    inside = []
    for item in project.get("planning", {}).get("fixed_dates", []):
        dates = parse_story_dates(item.get("date"))
        if not dates or any(_inside(dates[0], other) for other in volumes[:index]):
            continue
        near = _inside(dates[0], volume, DAY_SLACK) and not any(_inside(dates[0], other) for other in volumes[index + 1:])
        undated = index == total - 1 and not span_dates(volume.get("time_span"))
        if near or undated:
            inside.append(item)
    return inside


def volume_finale(project: dict[str, Any], volume: dict[str, Any]) -> Finale | None:
    """The author's last fixed day when it closes the book."""
    index, total = _position(project, volume)
    if index != total - 1:
        return None
    return plan_finale(dates_in_volume(project, volume), volume.get("time_span"), *_span(volume))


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


def unmet_newcomers(project: dict[str, Any], volume: dict[str, Any]) -> list[dict[str, Any]]:
    """People only the answers know, in the first volume where they can still be met before their secret is out."""
    start, _end = _span(volume)
    seen = " ".join(
        _chapter_event(item, number)
        for item in earlier_volumes(project, volume)
        for number in range(_span(item)[0], _span(item)[1] + 1)
    )
    people: dict[str, dict[str, Any]] = {}
    for answer in project.get("planning", {}).get("master", {}).get("mystery_answers", []):
        reveal = int(answer.get("reveal_chapter") or 0)
        for item in answer.get("newcomers", []):
            if item["name"] not in seen and (not reveal or reveal > start + 1):
                people.setdefault(item["name"], {**item, "until": reveal})
    return list(people.values())


def _mystery_duties(project: dict[str, Any], start: int, end: int, *, last: bool) -> list[dict[str, str]]:
    """A clue or an answer for every mystery an earlier volume has not already answered."""
    planning = project.get("planning", {})
    answers = planning.get("master", {}).get("mystery_answers", [])
    due, kept, _told = split_answers(answers, start, end, last_chapter(project, end))
    if not answers:
        due = [
            {"question": str(item.get("title", "")), "truth": "", "reveal_chapter": 0}
            for item in project.get("memory", {}).get("plot_threads", [])
            if isinstance(item, dict) and item.get("source") == "author" and item.get("status") != "closed" and item.get("title")
        ]
        due, kept = (due, []) if last else ([], due)
    rows = []
    for number, item in enumerate([*due, *kept][:6], start=1):
        revealed = item in due
        truth = f"真相：{item['truth']}" if item["truth"] else ""
        why = "；".join(reasons_in(item["truth"], planning.get("master", {}).get("reasons"))) if revealed else ""
        where = f"（约第 {item['reveal_chapter']} 章）" if item["reveal_chapter"] else ""
        aloud = not revealed and both_claimed(authors_words(project), item["truth"])
        meanwhile = (
            f"本卷不证实。{ALOUD}" if aloud else f"本卷不写他怎么选。{TORN}" if CHOICE.search(item["question"])
            else "本卷只留一条具体线索，不揭开：读者起了疑，还说不出是谁做的、东西在哪里"
        )
        rows.append({
            "code": f"M{number}", "kind": "M", "question": item["question"], "truth": item["truth"],
            "revealed": "yes" if revealed else "", "chapter": str(item["reveal_chapter"] or ""), "aloud": "yes" if aloud else "",
            "text": f"谜团“{item['question']}”：" + (
                f"本卷揭开{where}。{truth}{why and f'他自己的道理也要让人听见——{why}'}" if revealed
                else f"{meanwhile}。{truth and f'（只给你看的{truth}）'}"
            ),
        })
    return rows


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
        secret, danger = str(lead.get("secrets", "")).strip(), danger_duty(project)
        add("R", [f"第1-2章就让读者明白（书中旁人不知道）：{secret[:180]}" if secret else ""])
        duties += [{"code": f"R{len(duties) + 1}", "kind": "R", **danger}] if danger else []
        duties += [{"code": f"R{len(duties) + 1}", "kind": "R", **first}] if (first := opening_duty(project)) else []
    add("T", [str(item) for item in volume.get("turning_points", [])])
    add("S", [str(item) for item in volume.get("subplots", [])][:6])
    duties.extend(_mystery_duties(project, start, end, last=index == total - 1))
    add("D", [f"{item['date']}：{item['event'] or '作者写定的日子'}" for item in dates_in_volume(project, volume)])
    add("P", [
        *(f"让{item['name']}（{str(item.get('role', ''))[:40]}）出场，并且真正影响一件事" for item in unused_people(project, volume)),
        *(
            f"让{item['name']}（{item['identity'] or '书中人物'}）{f'在第 {until} 章之前' if (until := item['until']) else ''}"
            "以平常身份出场办一件事，看不出和谜团有关" for item in unmet_newcomers(project, volume)
        ),
    ])
    if index == total - 1:
        master = planning.get("master", {})
        ending = with_fates(
            str(master.get("ending_state") or volume.get("ending_state", "") or ""),
            [([item["name"]], "") for answer in master.get("mystery_answers", []) for item in answer.get("newcomers", [])],
        )
        finale = volume_finale(project, volume)
        chapters = len(finale.after) + 1 if finale else max(1, ending_chapters(start, end))
        people = [name for item in project.get("characters", []) if isinstance(item, dict) for name in _names(item)]
        for number, part in enumerate(ending_parts(ending, chapters, people), start=1):
            when = f"{finale.date}当天的结果" if finale and number == 1 else "高潮之后的后果，单独写一章"
            duties.append({"code": f"E{number}", "kind": "E", "text": f"{when}：{part}", "part": part})
    goals = unplaced_goals(
        volume, [text for item in duties for text in (item["text"], item.get("truth", ""))], character_name_bigrams(project)
    )
    duties += [
        {"code": f"G{number}", "kind": "G", "text": f"{GOAL_DUTY}，写明在哪天、怎么做成：{goal}", "part": goal}
        for number, goal in enumerate(goals, start=1)
    ]
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    return duties + work_duties(planning.get("volumes") or [volume], index, author)


def _numbers(value: Any, known: set[str]) -> list[str]:
    found = []
    for item in value if isinstance(value, list) else []:
        for code in re.findall(r"[RTSMDPEGW]\d{1,2}", str(item).upper()):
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
        item = {key: proper_days(value) if isinstance(value, str) else value for key, value in item.items()}
        match = re.search(r"\d+", str(item.get("number", "")))
        number = int(match.group()) if match else 0
        if number not in numbers or number in rows:
            continue
        rows[number] = {
            "number": number,
            "date": str(item.get("date", "") or "").strip()[:40],
            "scene": str(item.get("scene", "") or "").strip()[:100],
            "event": str(item.get("event", "") or "").strip()[:200],
            "method": move_kind(item.get("method")) or str(item.get("method", "") or "").strip()[:16],
            "covers": _numbers(item.get("covers"), codes),
            "gain": str(item.get("gain", "") or "").strip()[:80],
            "reader_learns": str(item.get("reader_learns", "") or "").strip()[:120],
            "climax": item.get("climax") is True,
        }
    empty = {"date": "", "scene": "", "event": "", "method": "", "covers": [], "gain": "", "reader_learns": "", "climax": False}
    return [rows.get(number) or {"number": number, **empty, "covers": []} for number in numbers]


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


def _step(duty: dict[str, str], last: bool, first: bool = False) -> str:
    """What one chapter does for a duty that may run through several chapters.

    The sheet's planner sees where a subplot ends and why a mystery happened;
    a single chapter told the same would deliver the whole of it at once.
    """
    if duty["kind"] == "S":
        name = re.split(r"[：:，,。；]", duty["text"], maxsplit=1)[0][:24]
        return f"支线“{name}”往前走一步，走到哪里以本章事件为准"
    if duty["kind"] == "M":
        if duty.get("revealed") and last:
            return reveal_duty(duty["question"]) + (f"：{duty['truth']}" if duty.get("truth") else "")
        if duty.get("aloud") or CHOICE.search(duty["question"]):
            return f"谜团“{duty['question']}”：{ALOUD if duty.get('aloud') else TORN}"
        return f"给谜团“{duty['question']}”留一条读者看得见的线索，不揭开"
    return work_step(duty, first) if duty["kind"] == "W" else duty["text"]


def saved_beats(beats: list[dict[str, Any]], duties: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Codes turned back into text, which is what the route step reads."""
    by_code = {item["code"]: item for item in duties}
    last = {code: item["number"] for item in beats for code in item["covers"]}
    first = {code: item["number"] for item in reversed(beats) for code in item["covers"]}
    rows = []
    for item in beats:
        covered = [by_code[code] for code in item["covers"] if code in by_code]
        rows.append({
            "number": item["number"], "date": item["date"], "scene": item["scene"], "event": item["event"],
            "method": item["method"], "gain": item["gain"] if still_won(item) else "",
            "reader_learns": item["reader_learns"], "climax": item["climax"],
            "turns": [duty["text"] for duty in covered if duty["kind"] == "T"],
            "duties": [
                _step(duty, last[duty["code"]] == item["number"], first[duty["code"]] == item["number"])
                for duty in covered if duty["kind"] != "T"
            ],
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


def _last_day(volumes: list[dict[str, Any]]) -> str:
    """The last day the sheets of these volumes reach."""
    return next(
        (
            str(row.get("date", "")) for item in reversed(volumes)
            for row in reversed(item.get("beats", [])) if parse_story_dates(row.get("date"))
        ),
        "",
    )


def beats_context(
    project: dict[str, Any], volume: dict[str, Any], duties: list[dict[str, str]],
    numbers: list[int], done: list[dict[str, Any]], incidents: list[str],
) -> str:
    index, total = _position(project, volume)
    start, end = _span(volume)
    master = project.get("planning", {}).get("master", {})
    volumes = project.get("planning", {}).get("volumes", [])
    people = "\n".join(
        f"- {item.get('name', '')}：{str(item.get('role', ''))[:60]}。{str(item.get('description', ''))[:120]}"
        + (f"绝不会做：{str(item['hard_limits'])[:80]}" if item.get("hard_limits") else "")
        for item in project.get("characters", [])[:16] if item.get("active", True) is not False
    )
    following = volumes[index + 1] if index + 1 < total else None
    ledger, now = told_before(project, volume), standing(project, end + 1, volume_text(volume))
    listed = "\n".join(f"- {item['code']}：{item['text']}" for item in duties)
    settled = "\n".join(f"第{number}章：{text}" for number in numbers if (text := settled_event(project, volume, number)))
    earlier_rows = "\n".join(f"第{item['number']}章 {item['date']}：{item['event']}" for item in done)
    happenings = "\n".join(f"{number}. {text}" for number, text in enumerate(incidents, start=1))
    finale = volume_finale(project, volume)
    division = "\n".join(finale_lines(finale, start, _last_day(volumes[:index]))) if finale else ""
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
{f"{now}{chr(10)}" if now else ''}【本卷】
第 {index + 1}/{total} 卷《{volume.get('title', '')}》，第 {start}-{end} 章{'；这是最后一卷' if index == total - 1 else ''}
时间跨度：{volume.get('time_span', '')}
{f"时令：{seasons}。天气、衣着、草木、活计都照这个写{chr(10)}" if (seasons := seasons_of(project, volume.get('time_span'))) else ''}\
主要场域：{volume.get('primary_arena', '')}
目标：{volume.get('goal', '')}
冲突：{volume.get('conflict', '')}
梗概：{volume.get('synopsis', '')}
人物的变化：{'；'.join(str(item) for item in volume.get('character_arcs', [])) or '没有单独写明'}
卷末状态：{volume.get('ending_state', '')}
{f"【章数和日子怎么分】{chr(10)}{division}{chr(10)}" if division else ''}【下一卷（本卷不得写到）】
{f"《{following.get('title', '')}》：{str(following.get('goal', ''))[:160]}" if following else '没有下一卷'}
【必排事项】
{listed or '无'}
{f"【可以用的现场事件（优先从里面挑，可以换日子、换人、合并，不必全用）】{chr(10)}{happenings}{chr(10)}" if happenings else ''}\
{f"【已经写定的章，event 照它写】{chr(10)}{settled}{chr(10)}" if settled else ''}【本次要排的章】
第 {numbers[0]}-{numbers[-1]} 章，共 {len(numbers)} 行{f'。前面各章已经排好：{chr(10)}{earlier_rows}' if done else ''}"""


def _checked_against(project: dict[str, Any], volume: dict[str, Any]) -> dict[str, Any]:
    """What a sheet is held against: the volumes ahead, the names, the author's last day."""
    index, total = _position(project, volume)
    ahead = earlier_volumes(project, volume)
    return {
        "span": _span(volume), "final": index == total - 1, "before": _last_day(ahead), "finale": volume_finale(project, volume),
        "names": character_name_bigrams(project), "known": known_words(project),
        "people": [name for item in project.get("characters", [])[1:] if isinstance(item, dict) for name in _names(item)],
        "earlier": [
            text for item in ahead for number in range(_span(item)[0], _span(item)[1] + 1) if (text := _chapter_event(item, number))
        ],
        "scenes": [(int(row["number"]), staged(row)) for item in ahead for row in item.get("beats", [])],
    }


def sheet_reading(
    project: dict[str, Any], volume: dict[str, Any], laid: list[dict[str, Any]], duties: list[dict[str, str]],
    kept: frozenset[int] = frozenset(),
) -> tuple[dict[str, Any], Reading]:
    """``(project, reading)`` for whoever reads a laid out sheet: every answer in its chapter, and what no correction may take away."""
    against = _checked_against(project, volume)
    (start, end), finale = against["span"], against["finale"]
    peak = finale.climax if finale else next((item["number"] for item in laid if item["climax"]), 0)
    sheet = with_reveals(project, {
        duty["question"]: max(numbers) for duty in duties if duty["kind"] == "M" and duty["revealed"]
        if (numbers := [item["number"] for item in laid if duty["code"] in item["covers"]])
    })

    def complaints(rows: list[dict[str, Any]]) -> list[str]:
        return review_beats(rows, duties, **against)

    return sheet, Reading(
        what=f"第 {_position(project, volume)[0] + 1} 卷的节拍表",
        rows=lambda rows: beat_rows(rows, {item["code"]: item.get("short") or item["text"] for item in duties if item["kind"] in "TEGW"}),
        faults=lambda rows: len(complaints(rows)) + owed_cut(rows, laid, duties, peak), complaints=complaints,
        lost=lambda rows: owed_lost(rows, laid, duties, peak),
        before="\n".join(part for part in (
            told_before(project, volume, 6000), standing(project, end + 1, volume_text(volume)),
            *(f"第{item['number']}章（已经写定）：{item['event']}" for item in laid if item["number"] in kept),
        ) if part),
        earlier=tuple(against["scenes"]), kept=kept, past=dated_before(project, volume), aims=volume_aims(volume),
        secrets=still_secret(sheet, start, end), asks=own_questions(project, duties, finale, end if against["final"] else 0),
    )


def closed_sheet(
    project: dict[str, Any], volume: dict[str, Any], beats: list[dict[str, Any]], duties: list[dict[str, str]]
) -> list[dict[str, Any]]:
    """A sheet nobody has anything to add to, as the volume keeps it."""
    against = _checked_against(project, volume)
    tell_danger(beats, duties)
    settle_climax(beats, span=against["span"], final=against["final"], finale=against["finale"])
    fixed = project.get("planning", {}).get("fixed_dates", [])
    carry_year(beats, _year_prefix(against["before"], volume.get("time_span"), *(item.get("date") for item in fixed)))
    return saved_beats(beats, duties)


async def plan_volume_beats(
    project: dict[str, Any], volume: dict[str, Any], completion: Completion
) -> tuple[list[dict[str, Any]], list[str]]:
    """``(beats, warnings)``; never raises for a bad model reply."""
    settings = project.get("settings", {})
    start, end = _span(volume)
    size = LOCAL_BATCH if is_local_endpoint(settings) else CLOUD_BATCH
    chapters = list(range(start, end + 1))
    groups = [chapters[offset: offset + size] for offset in range(0, len(chapters), size)]
    against = _checked_against(project, volume)
    finale = against["finale"]
    volume["turning_points"] = one_day_each(volume.get("turning_points") or [])
    if against["final"]:
        settle_ending(project, volume, finale.after[0] if finale else end)
    duties = volume_duties(project, volume)
    done: list[dict[str, Any]] = []
    settled = {number: text for number in chapters if (text := settled_event(project, volume, number))}
    incidents, warnings = await imagine_incidents(project, volume, [*against["earlier"], *settled.values()], completion)
    rounds = LOCAL_ROUNDS if is_local_endpoint(settings) else CLOUD_ROUNDS
    for batch, numbers in enumerate(groups):
        share = _share(duties, batch, len(groups))
        codes = {item["code"] for item in share}
        messages = [
            {"role": "system", "content": DIRECTOR_VOLUME_BEATS_PROMPT},
            {"role": "user", "content": beats_context(project, volume, share, numbers, done, incidents)},
        ]
        last_date = next((item["date"] for item in reversed(done) if item["date"]), against["before"])
        checks = {key: against[key] for key in ("span", "final", "names", "finale")} | {"before": last_date}
        told = against["earlier"] + [item["event"] for item in done]
        best: list[dict[str, Any]] | None = None
        found: list[str] = []
        for attempt in range(rounds):
            call = messages if best is None else [*messages, {"role": "user", "content": (
                "上一版节拍表如下：\n" + json.dumps({"beats": best}, ensure_ascii=False)
                + "\n需要改正：\n" + "\n".join(f"- {text}" for text in found[:12])
                + "\n只改有问题的章，其余照旧，完整返回全部各章。"
            )}]
            try:
                result, notes = await completion(
                    settings, call, temperature=0.4 + 0.05 * attempt,
                    max_tokens=900 + 240 * len(numbers), timeout_seconds=300,
                    validate=_validate_shape(numbers), token_ceiling=1600 + 360 * len(numbers),
                    schema=BEATS_SCHEMA, think=PLAN, think_tokens=LONG_READ_TOKENS,
                )
            except (ValueError, KeyError, TypeError) as exc:
                warnings.append(f"第 {numbers[0]}-{numbers[-1]} 章节拍表第 {attempt + 1} 次生成失败：{str(exc)[:120]}")
                break
            warnings.extend(notes)
            beats = normalize_beats(result, numbers, codes)
            problems = review_beats(
                beats, share, earlier=told, known=against["known"], people=against["people"],
                scenes=[*against["scenes"], *((item["number"], staged(item)) for item in done)], **checks,
            )
            if best is None or badness(problems) < badness(found):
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
        item["event"] = settled.get(item["number"]) or item["event"]
    sheet, reading = sheet_reading(project, volume, done, duties, frozenset(settled))
    laid = [dict(item) for item in done]
    done, notes = await read_through(sheet, done, reading, completion)
    broken = await rule_questions(sheet, done, completion, reading.kept)
    done, answered = await question_chapters(sheet, done, reading, completion, broken)
    done, cut = await cut_back(sheet, done, reading, completion)
    followed = follow_figures(project, volume, laid, done, duties)
    return closed_sheet(project, volume, done, duties), [*warnings, *notes, *answered, *cut, *followed]


def _validate_shape(numbers: list[int]) -> Callable[[dict[str, Any]], None]:
    def validate(result: dict[str, Any]) -> None:
        rows = [item for item in normalize_beats(result, numbers, set()) if len(item["event"]) >= 10]
        if len(rows) < max(1, math.ceil(len(numbers) * 0.7)):
            raise ValueError(f"节拍表应有 {len(numbers)} 行，只读到 {len(rows)} 行")
    return validate


def _own_lines(beat: dict[str, Any]) -> list[str]:
    """How one chapter is to be told: scene, means, duties, what the reader learns."""
    lines = [f"现场：{beat['scene']}"] if beat.get("scene") else []
    if beat.get("method"):
        lines.append(f"推进办法：{beat['method']}")
    lines += [f"必须写到：{item}" for item in beat.get("duties", [])]
    if beat.get("gain"):
        lines.append(f"主角这一章靠自己当场办成：{beat['gain']}")
    if beat.get("reader_learns"):
        lines.append(f"读者到章末要弄明白：{beat['reader_learns']}")
    if beat.get("climax"):
        lines.append("本章是全书高潮，后面各章只写结局和代价。")
    return lines


def later_events(volume: dict[str, Any], number: int, near: int = LATER_FULL, limit: int = LATER_LIMIT) -> list[str]:
    """What the volume keeps for later chapters, the next ones in full.

    Cut after sixty characters, an event had lost the very thing its chapter was
    there for: the words that stop on his tongue in chapter 13 stopped there in
    chapter 11, and six books were counted twice.
    """
    rows = [item for item in volume.get("beats", []) if int(item["number"]) > number and item.get("event")]
    return [
        f"第{item['number']}章（{item['date'] or '日期未定'}）：{item['event'] if order < near else item['event'][:LATER_LINE]}"
        for order, item in enumerate(rows[:limit])
    ]


def _in_danger(event: str, stage: set[str]) -> str:
    """The part of a later event that speaks of what is on this chapter's stage."""
    parts = [part for part in re.split(r"(?<=[。；！？])", event) if part.strip()]
    if len(event) <= RESERVED_LINE or len(parts) < 2:
        return event[:RESERVED_LINE]
    return max(parts, key=lambda part: len(_chinese_bigrams(part) & stage)).strip("。； ")[:2 * RESERVED_LINE]


def reserved_notes(
    project: dict[str, Any], volume: dict[str, Any], number: int, stage_text: str, limit: int = MAX_RESERVED
) -> list[str]:
    """Later events this chapter could spend by accident: its own people and things are in them.

    The writer sees a card that says what is sewn into a coat, not that the
    find belongs to another chapter.  An event that answers a mystery is
    named by its question only.  The next chapter comes first, and is judged by
    the sentence of it that is nearest: of the flood itself, two hundred words, a
    fifth was on this chapter's stage, so nothing was said of the sheet he pulls
    out of his sleeve there, and a plan had him show it two days before.
    """
    ignore, known = character_name_bigrams(project), known_words(project)
    own = _chinese_bigrams(str(volume_beat(volume, number).get("event", "")))
    stage = _chinese_bigrams(stage_text)
    answers = project.get("planning", {}).get("master", {}).get("mystery_answers", [])

    def in_common(text: str) -> tuple[float, int]:
        words = _chinese_bigrams(text) - ignore - own
        return len(words & stage) / max(1, len(words)), len(words & stage)

    rows = []
    for item in volume.get("beats", []):
        if int(item["number"]) <= number:
            continue
        event, next_one = str(item.get("event", "")), int(item["number"]) == number + 1
        share, shared = max(in_common(event), in_common(_in_danger(event, stage - ignore - own)) if next_one else (0.0, 0))
        if shared < RESERVED_WORDS or share < RESERVED_SHARE:
            continue
        answered = leaks([item["event"]], [{**answer, "reveal_chapter": 0} for answer in answers], known)
        what = f"“{answered[0][0]['question']}”的答案" if answered else _in_danger(event, stage - ignore - own)
        rows.append((not next_one, -share, int(item["number"]), what))
    return [what for *_order, what in sorted(rows)[:limit]]


def render_beats(volume: dict[str, Any], number: int) -> str:
    """This chapter's row plus its neighbours, for the route step."""
    rows = volume.get("beats", [])
    if not rows:
        return ""
    own = next((item for item in rows if int(item["number"]) == number), None)
    text: list[str] = []
    if own:
        lines = [
            f"第{item['number']}章（{item['date'] or '日期未定'}）：{item['event']}"
            for item in rows if number - 4 <= int(item["number"]) < number and item.get("event")
        ]
        text = [
            "【前几章的节拍】", *(lines or ["本卷开头，前面没有。"]),
            "【本章节拍（按它设计本章）】",
            f"日期：{own['date'] or '承接上一章'}",
            f"事件：{own['event'] or '按本卷梗概推进一步'}",
            *_own_lines(own),
        ]
    if following := later_events(volume, number):
        text += ["【后面各章的安排（留给它们，本章不得写到）】", *following]
    return "\n".join(text)


def render_batch_beats(volume: dict[str, Any], numbers: list[int]) -> str:
    """The rows of several chapters planned in one call, and what stays for later ones."""
    rows = {int(item["number"]): item for item in volume.get("beats", [])}
    own = [
        "；".join([f"第{number}章（{item['date'] or '承接上一章'}）：{item['event']}", *_own_lines(item)])
        for number in numbers if (item := rows.get(number)) and item.get("event")
    ]
    if not own:
        return ""
    later = later_events(volume, numbers[-1])
    return "\n".join([
        "【本批各章的节拍（按它设计，日期和事件不可改）】", *own,
        *(["【再往后各章的安排（留给它们，本批不得写到）】", *later] if later else []),
    ])


def chapter_beat_text(project: dict[str, Any], volume: dict[str, Any], number: int) -> str:
    """One chapter's beat, what later chapters keep, and the truth behind the mysteries."""
    beat = volume_beat(volume, number)
    lines: list[str] = []
    if beat:
        lines += ["【本章节拍】", f"事件：{beat.get('event', '')}", *_own_lines(beat)]
    if later := later_events(volume, number):
        lines += [
            "【留给后面各章的事（本章不得提前发生、提前发现或提前说破；人物身上带着的东西也要等到那一章才露出来）】", *later,
        ]
    answers = project.get("planning", {}).get("master", {}).get("mystery_answers", [])
    if answers:
        lines.append("【谜团真相（只供你安排线索；没到揭开时机，计划里不得让人物知道，也不得让旁白说破）】")
        lines += [
            f"- {item['question']}：{item['truth']}（揭开时机："
            + "，".join(part for part in (
                f"第{item['reveal_chapter']}章" if item.get("reveal_chapter") else "", item.get("reveal", "")
            ) if part) + "）" + (f"｜{ALOUD}" if both_claimed(authors_words(project), item["truth"]) else "")
            for item in answers
        ]
        reasons = project.get("planning", {}).get("master", {}).get("reasons")
        lines += [
            f"- 做这件事的人自己的缘故（揭开以前也照它写他的举动，只是不说破）：{line}"
            for line in reasons_in("".join(item["truth"] for item in answers), reasons)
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
