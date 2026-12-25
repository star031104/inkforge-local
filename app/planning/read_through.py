"""Read a finished volume plan from first to last chapter before anything is written.

Every step so far looked at one chapter with its neighbours cut short, so the
same copy is handed over in six chapters, an admission is made twice, and the
answer to a riddle comes from nowhere.  Reading the whole plan in one go shows
all of that.  The reader quotes the line and what it clashes with; a rewrite
is taken only when both quotes exist and the program's own checks do not get
worse.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from app.llm.providers import is_local_endpoint
from app.planning.conflicts import CONFLICT_SCHEMA, accepted_conflicts
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_READ_THROUGH_PROMPT
from app.planning.retelling import same_scene
from app.planning.rolling_replan import route_is_locked
from app.planning.route_validation import _audit_route_checkpoint_prefix, _director_routes_before_volume
from app.planning.validation import _chinese_bigrams, character_name_bigrams
from app.story.clock import clock_problems
from app.story.day_count import day_slips
from app.story.deadlines import countdown_doubts

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Row = tuple[str, str, str]

ROUTE_FIELDS = (("title", "章名"), ("goal", "目标"), ("conflict", "阻力"), ("turning_point", "转折"), ("ending_hook", "章末"))
ROUNDS = 2
MAX_DOUBTS = 14
_GIVE = r"交给|交出|交到|递给|递到|送到|送给|收下|收走|收回|取走|取回|归还|还给|换给|换得|换出|拿走|带走|留下"
HANDED = re.compile(rf"(?:把|将)(?P<before>[^，。；！？\n把将]{{2,14}}?)(?:{_GIVE})|(?:{_GIVE})了?(?P<after>[^，。；！？\n]{{2,12}})")
HANDED_CHAPTERS = 3
_FIRST = re.compile(r"(?:第一次|头一回|头一次|首次)[^，。；！？\n]*")
FIRST_WORDS = 4


def beat_rows(beats: list[dict[str, Any]], turns: dict[str, str]) -> list[Row]:
    """A beat sheet as ``(code, label, text)``; ``turns`` are the texts its codes stand for."""
    rows = []
    for item in beats:
        bound = "；".join(turns[code] for code in item.get("covers", []) if code in turns)
        about = "；".join(part for part in (item.get("date", ""), f"这一章必须写成：{bound}" if bound else "") if part)
        rows += [
            (f"{item['number']}.{key}", f"第{item['number']}章{label}{f'（{note}）' if note else ''}", str(item[key]))
            for key, label, note in (("scene", "现场", ""), ("event", "事件", about)) if str(item.get(key, "") or "").strip()
        ]
    return rows


def route_rows(routes: list[dict[str, Any]]) -> list[Row]:
    rows = []
    for item in routes:
        date = f"（{item['story_date']}）" if item.get("story_date") else ""
        rows += [
            (f"{item['number']}.{key}", f"第{item['number']}章{label}{date}", str(item[key]).strip())
            for key, label in ROUTE_FIELDS if str(item.get(key, "") or "").strip()
        ]
        rows += [
            (f"{item['number']}.keep{order}", f"第{item['number']}章必须保持", str(text).strip())
            for order, text in enumerate(item.get("must_keep") or [], start=1) if str(text).strip()
        ]
    return rows


def _chapter(code: str) -> int:
    return int(code.split(".")[0])


def _by_chapter(rows: Iterable[Row]) -> dict[int, str]:
    chapters: dict[int, str] = {}
    for code, _label, text in rows:
        chapters[_chapter(code)] = f"{chapters.get(_chapter(code), '')}{text}。"
    return chapters


def _handed_around(chapters: dict[int, str], names: set[str]) -> list[str]:
    """Things that change hands in many chapters: usually one hand-over told again."""
    seen: dict[str, set[int]] = {}
    for number, text in chapters.items():
        for match in HANDED.finditer(text):
            for word in _chinese_bigrams(match["before"] or match["after"]) - names:
                seen.setdefault(word, set()).add(number)
    doubts: list[str] = []
    taken: set[tuple[int, ...]] = set()
    for word, numbers in sorted(seen.items(), key=lambda row: (-len(row[1]), row[0])):
        places = tuple(sorted(numbers))
        if len(places) < HANDED_CHAPTERS or places in taken:
            continue
        taken.add(places)
        doubts.append(f"“{word}”在第 {'、'.join(map(str, places))} 章都被交出、收走或取回，逐次核对：同一份东西只能交一次")
    return doubts[:3]


def _firsts(chapters: dict[int, str], names: set[str]) -> list[str]:
    claims = [
        (number, claim, _chinese_bigrams(claim) - names - {"第一", "一次"})
        for number, text in chapters.items() for claim in _FIRST.findall(text)
    ]
    return [
        f"第 {number} 章“{claim[:30]}”和第 {other} 章“{earlier[:30]}”都说是第一次，只能留一处"
        for position, (number, claim, words) in enumerate(claims)
        for other, earlier, known in claims[:position]
        if number != other and len(words & known) >= FIRST_WORDS
    ][:3]


def program_doubts(
    rows: list[Row], dates: dict[int, str], fixed: list[tuple[str, str]], names: set[str], *,
    earlier: list[tuple[int, str]] | None = None,
) -> list[str]:
    """What the program finds suspicious; the reader decides about each line."""
    chapters = _by_chapter(rows)
    doubts = clock_problems(text for _code, _label, text in rows)
    dated = [(number, dates.get(number, ""), text) for number, text in chapters.items()]
    doubts += [
        f"第{number}章：{date}到{item['day']}还有{item['right']}，不是{item['said']}"
        for number, date, text in dated for item in day_slips(text, date)
    ]
    doubts += countdown_doubts(dated, fixed) + _firsts(chapters, names) + _handed_around(chapters, names)
    order = [*(earlier or []), *chapters.items()]
    for position, (number, text) in enumerate(order):
        twin = next(
            (other for other, before in order[:position] if number in chapters and number - other > 1 and same_scene(text, before, names)), 0
        )
        if twin:
            doubts.append(f"第 {number} 章和第 {twin} 章的场面很像，看是不是同一件事又写了一遍")
    titles: dict[str, int] = {}
    for code, _label, text in rows:
        if code.endswith(".title"):
            if text in titles:
                doubts.append(f"第 {_chapter(code)} 章和第 {titles[text]} 章的章名一样")
            titles.setdefault(text, _chapter(code))
    return list(dict.fromkeys(doubts))[:MAX_DOUBTS]


@dataclass(frozen=True)
class Reading:
    """One plan to be read: how it becomes lines, and what may not get worse."""

    what: str
    rows: Callable[[list[dict[str, Any]]], list[Row]]
    # Fewer is better; a rewrite that raises it is refused.
    faults: Callable[[list[dict[str, Any]]], int]
    before: str = ""
    earlier: tuple[tuple[int, str], ...] = ()
    kept: frozenset[int] = frozenset()


def with_line(items: list[dict[str, Any]], code: str, text: str) -> list[dict[str, Any]]:
    """The plan with one line replaced."""
    number, key = code.split(".")
    fixed = deepcopy(items)
    item = next(row for row in fixed if int(row["number"]) == int(number))
    if key.startswith("keep"):
        item["must_keep"][int(key.removeprefix("keep")) - 1] = text
    else:
        item[key] = text
    return fixed


async def find_clashes(
    project: dict[str, Any], rows: list[Row], *, before: str, doubts: list[str], completion: Completion,
) -> list[dict[str, str]]:
    """The accepted rewrites of one reading.  Raises what the model call raises."""
    author = author_block(project, project.get("production_spec", "") or project.get("premise", ""), 9000, 2600)
    listed = "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows)
    settled = "\n".join(part for part in (
        author,
        f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
        f"【前面已经定下，不能改】\n{before}" if before else "",
        "【程序找到的可疑处（逐条判断，属实就改）】\n" + "\n".join(f"- {text}" for text in doubts) if doubts else "",
    ) if part)
    result, _warnings = await completion(
        project.get("settings", {}),
        [
            {"role": "system", "content": DIRECTOR_READ_THROUGH_PROMPT},
            {"role": "user", "content": f"{settled}\n\n【这一卷的计划（还没有动笔）】\n{listed}"},
        ],
        temperature=0.1, max_tokens=2600, timeout_seconds=240, workload="planning", schema=CONFLICT_SCHEMA,
    )
    return accepted_conflicts(result, rows, f"{settled}\n{listed}")


async def read_through(
    project: dict[str, Any], items: list[dict[str, Any]], reading: Reading, completion: Completion
) -> tuple[list[dict[str, Any]], list[str]]:
    """``(items, notes)`` after up to two readings; a failed call leaves the plan as it is."""
    if is_local_endpoint(project.get("settings", {})):
        return items, []  # the whole volume next to the author's text does not fit a small context
    names = character_name_bigrams(project)
    fixed = [
        (str(item.get("date", "")), str(item.get("event", ""))) for item in project.get("planning", {}).get("fixed_dates", [])
    ]
    changes: list[dict[str, str]] = []
    notes: list[str] = []
    for _round in range(ROUNDS):
        rows = [row for row in reading.rows(items) if _chapter(row[0]) not in reading.kept]
        if not rows:
            break
        dates = {int(item["number"]): str(item.get("date") or item.get("story_date") or "") for item in items}
        doubts = program_doubts(rows, dates, fixed, names, earlier=list(reading.earlier))
        try:
            found = await find_clashes(project, rows, before=reading.before, doubts=doubts, completion=completion)
        except Exception as exc:  # noqa: BLE001 - a plan nobody read through can still be written
            notes.append(f"{reading.what}没有通读完，照原计划继续：{str(exc)[:120]}")
            break
        taken = []
        for change in found:
            trial = with_line(items, change["code"], change["after"])
            if reading.faults(trial) <= reading.faults(items):
                items = trial
                taken.append(change)
        changes += taken
        if not taken:
            break
    if changes:
        notes.insert(0, f"通读{reading.what}，改正 {len(changes)} 处前后打架或重复：" + "；".join(
            f"{item['label']}“{item['before'][:36]}”改成“{item['after'][:36]}”" for item in changes[:4]
        ))
    return items, notes


def _told_routes(routes: Iterable[dict[str, Any]]) -> list[tuple[int, str]]:
    return [
        (int(item.get("number", 0) or 0), "；".join(str(item.get(key, "")) for key in ("goal", "turning_point", "ending_hook")))
        for item in routes
    ]


async def read_routes(
    project: dict[str, Any], volume: dict[str, Any], routes: list[dict[str, Any]], completion: Completion
) -> tuple[list[dict[str, Any]], list[str]]:
    """The routes of one volume after a reading from its first to its last chapter.

    A chapter that is written, or whose route the author locked, is read but
    never rewritten.
    """
    chapters = project.get("chapters", [])
    kept = frozenset(
        number for item in routes
        if (number := int(item["number"])) <= len(chapters) and (
            str(chapters[number - 1].get("content", "")).strip()
            or (chapters[number - 1].get("route") and route_is_locked(project, chapters[number - 1]))
        )
    )
    earlier = _told_routes(_director_routes_before_volume(project, volume))
    bound = _told_routes(item for item in routes if int(item["number"]) in kept)
    return await read_through(project, routes, Reading(
        what=f"第 {volume.get('number', '')} 卷的逐章路线",
        rows=route_rows,
        faults=lambda rows: -_audit_route_checkpoint_prefix(project, volume, rows)[0],
        before="\n".join(f"第{number}章：{text}" for number, text in [*earlier, *bound]),
        earlier=tuple(earlier), kept=kept,
    ), completion)
