"""Read a finished volume plan from first to last chapter before anything is written.

Every step so far looked at one chapter with its neighbours cut short, so the
same copy is handed over in six chapters, an admission is made twice, and the
answer to a riddle comes from nowhere.  Reading the whole plan in one go shows
all of that.  The reader quotes the line and what it clashes with; a rewrite
is taken only when both quotes exist and the program's own checks do not get
worse.  Chapters that look alike are judged pair by pair at the same time.
"""
from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable, Iterable
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from app.llm.errors import planning_exception_detail
from app.llm.json_schemas import object_schema
from app.llm.providers import is_local_endpoint
from app.llm.structured_output import CHECK, LONG_READ_TOKENS
from app.planning.amounts import unearned
from app.planning.answers import unnamed_people
from app.planning.beat_review import owed_route_cut
from app.planning.conflicts import CONFLICT_SCHEMA, accepted_conflicts
from app.planning.custody import out_of_custody
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_READ_THROUGH_PROMPT
from app.planning.repeats import Pair, Verdict, alike, judge_pairs, likeness
from app.planning.rolling_replan import route_is_locked
from app.planning.route_validation import _audit_route_checkpoint_prefix, _director_routes_before_volume
from app.planning.validation import _chinese_bigrams, character_name_bigrams
from app.planning.written import standing, volume_text, written_events
from app.story.cast import names_of
from app.story.clock import clock_problems
from app.story.day_count import day_slips
from app.story.deadlines import countdown_doubts
from app.story.names_apart import later_people

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Row = tuple[str, str, str]

# The beat a route was made from is read along with it, or the two would part.
BEAT_FIELDS = (("scene", "现场"), ("event", "要发生的事"))
ROUTE_FIELDS = (("title", "章名"), ("goal", "目标"), ("conflict", "阻力"), ("turning_point", "转折"), ("ending_hook", "章末"))
ROUTE_LISTS = (("keep", "must_keep", "必须保持"), ("avoid", "must_avoid", "不能写"))
ROUNDS = 2
MAX_DOUBTS = 14
OLDER_LENGTH = 80
# A rewritten chapter has to share this much less with its twin.
LESS_ALIKE = 0.8
READ_SCHEMA = object_schema({
    "checked": {"type": "array", "items": object_schema(
        {"number": {"type": "integer"}, "real": {"type": "boolean"}, "why": {"type": "string"}}, ["number", "real"],
    )},
    **CONFLICT_SCHEMA["properties"],
}, ["conflicts"])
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
            for key, label in BEAT_FIELDS if str(item.get(key, "") or "").strip()
        ]
        rows += [
            (f"{item['number']}.{key}", f"第{item['number']}章{label}{date}", str(item[key]).strip())
            for key, label in ROUTE_FIELDS if str(item.get(key, "") or "").strip()
        ]
        rows += [
            (f"{item['number']}.{code}{order}", f"第{item['number']}章{label}", str(text).strip())
            for code, key, label in ROUTE_LISTS
            for order, text in enumerate(item.get(key) or [], start=1) if str(text).strip()
        ]
    return rows


def _chapter(code: str) -> int:
    return int(code.split(".")[0])


def _forbids(code: str) -> bool:
    return code.split(".")[1].startswith("avoid")


def _by_chapter(rows: Iterable[Row]) -> dict[int, str]:
    """What happens in each chapter; what it must not tell belongs to another one."""
    chapters: dict[int, str] = {}
    for code, _label, text in rows:
        if not _forbids(code):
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


def _people(project: dict[str, Any]) -> list[list[str]]:
    """The names of everybody with a card, and of the culprits the answers bring in."""
    return [
        names for item in project.get("characters", []) if isinstance(item, dict) and (names := names_of(item))
    ] + [[name] for name in later_people(project, 0)]


def program_doubts(
    rows: list[Row], dates: dict[int, str], fixed: list[tuple[str, str]], names: set[str], project: dict[str, Any] | None = None,
) -> list[str]:
    """What the program finds suspicious; the reader decides about each line."""
    chapters = _by_chapter(rows)
    doubts = clock_problems(text for _code, _label, text in rows)
    dated = [(number, dates.get(number, ""), text) for number, text in chapters.items()]
    doubts += [
        f"第{number}章：{date}到{item['day']}还有{item['right']}，不是{item['said']}"
        for number, date, text in dated for item in day_slips(text, date)
    ]
    doubts += countdown_doubts(dated, fixed) + unearned(chapters) + out_of_custody(chapters, _people(project or {}))
    doubts += _firsts(chapters, names) + _handed_around(chapters, names)
    doubts += [
        f"第 {number} 章里{'、'.join(found)}，说的是不是这个人" for number, text in chapters.items()
        if project and (found := unnamed_people(project, text))
    ]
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
    listed = next(((field, key.removeprefix(name)) for name, field, _label in ROUTE_LISTS if key.startswith(name)), None)
    if listed:
        item[listed[0]][int(listed[1]) - 1] = text
    else:
        item[key] = text
    return fixed


def _context(project: dict[str, Any], before: str) -> str:
    return "\n".join(part for part in (
        author_block(project, project.get("production_spec", "") or project.get("premise", ""), 9000, 2600),
        f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
        f"【前面已经定下，不能改】\n{before}" if before else "",
    ) if part)


def _listed(rows: Iterable[Row]) -> str:
    return "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows)


async def find_clashes(
    project: dict[str, Any], rows: list[Row], *, before: str, doubts: list[str], completion: Completion,
) -> list[dict[str, str]]:
    """The accepted rewrites of one reading.  Raises what the model call raises."""
    settled = _context(project, before)
    listed = _listed(rows)
    numbered = "\n".join(f"{number}. {text}" for number, text in enumerate(doubts, start=1))

    def validate(result: dict[str, Any]) -> None:
        judged = {str(item.get("number")) for item in result.get("checked") or [] if isinstance(item, dict)}
        if missing := [str(number) for number in range(1, len(doubts) + 1) if str(number) not in judged]:
            raise ValueError(f"程序找到的可疑处，第 {'、'.join(missing)} 条没有写进 checked")

    result, _warnings = await completion(
        project.get("settings", {}),
        [
            {"role": "system", "content": DIRECTOR_READ_THROUGH_PROMPT},
            {"role": "user", "content": f"{settled}\n\n【这一卷的计划（还没有动笔）】\n{listed}" + (
                f"\n\n【程序找到的可疑处（逐条判断，属实就改）】\n{numbered}" if doubts else ""
            )},
        ],
        temperature=0.1, max_tokens=3000, timeout_seconds=240, workload="planning", schema=READ_SCHEMA,
        validate=validate, think=CHECK, think_tokens=LONG_READ_TOKENS,
    )
    return accepted_conflicts(result, rows, f"{settled}\n{listed}")


def _lines(rows: Iterable[Row]) -> dict[int, dict[str, str]]:
    lines: dict[int, dict[str, str]] = {}
    for code, _label, text in rows:
        lines.setdefault(_chapter(code), {})[code.split(".")[1]] = text
    return lines


async def find_repeats(
    project: dict[str, Any], rows: list[Row], reading: Reading, done: set[Pair], again: set[Pair], completion: Completion,
) -> list[Verdict]:
    """Verdicts on the chapters that look alike; ``done`` learns which pairs were judged.

    ``again`` are pairs called the same event whose rewrite was too timid.
    """
    names, lines = character_name_bigrams(project), _lines(rows)
    texts = {**dict(reading.earlier), **_by_chapter(rows)}
    free = set(lines) - reading.kept
    pairs = alike(texts, names, free, done)
    if not pairs:
        return []

    def shown(number: int) -> str:
        own = [row for row in rows if _chapter(row[0]) == number and not _forbids(row[0])]
        return _listed(own) if number in free else f"第{number}章（不能改）：{texts[number]}"

    found = await judge_pairs(
        project.get("settings", {}), f"{_context(project, reading.before)}\n\n【这一卷的计划（还没有动笔）】\n{_listed(rows)}",
        pairs, lines, shown, free, again, completion,
    )
    done.update(pairs)
    return found


def _tell_apart(
    items: list[dict[str, Any]], reading: Reading, verdicts: list[Verdict], names: set[str], done: set[Pair]
) -> tuple[list[dict[str, Any]], list[dict[str, str]], set[Pair]]:
    """``(items, taken, refused)``: the rewrites that make two chapters less alike without spoiling the plan."""
    taken: list[dict[str, str]] = []
    changed: set[int] = set()
    refused: set[Pair] = set()
    for verdict in verdicts:
        if verdict.chapter in changed:
            done.discard(verdict.pair)  # its other half was just rewritten: look again
            continue
        trial = items
        for key, text in verdict.rewrite.items():
            trial = with_line(trial, f"{verdict.chapter}.{key}", text)
        old, new = (
            likeness({**dict(reading.earlier), **_by_chapter(reading.rows(version))}, names).get(verdict.pair, 0.0)
            for version in (items, trial)
        )
        if new > old * LESS_ALIKE or reading.faults(trial) > reading.faults(items):
            refused.add(verdict.pair)
            continue
        before = _lines(reading.rows(items))[verdict.chapter]
        first = next(iter(verdict.rewrite))
        taken.append({"label": f"第{verdict.chapter}章", "before": before[first], "after": verdict.rewrite[first]})
        items = trial
        changed.add(verdict.chapter)
    done -= refused | {pair for pair in done if changed & set(pair)}
    return items, taken, refused


def _correct(
    items: list[dict[str, Any]], reading: Reading, clashes: list[dict[str, str]]
) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[str]]:
    """``(items, taken, open)``: ``open`` are the clashes whose rewrite cost the chapter what it is there for."""
    taken: list[dict[str, str]] = []
    left: list[str] = []
    for change in clashes:
        number, key = change["code"].split(".")
        if _lines(reading.rows(items)).get(int(number), {}).get(key) != change["before"]:
            continue  # rewritten a moment ago
        trial = with_line(items, change["code"], change["after"])
        if reading.faults(trial) > reading.faults(items):
            left.append(
                f"[{change['code']}] 和“{change['fact'][:60]}”打架，上一次改成“{change['after'][:60]}”，"
                "丢了这一章必须写到的事，没有采用。留着那件事，只改打架的地方，再改一次"
            )
            continue
        items = trial
        taken.append(change)
    return items, taken, left


async def read_through(
    project: dict[str, Any], items: list[dict[str, Any]], reading: Reading, completion: Completion
) -> tuple[list[dict[str, Any]], list[str]]:
    """``(items, notes)`` after up to two readings; a failed call leaves the plan as it is.

    A clash that was found and proven but badly rewritten is worth a third one.
    """
    if is_local_endpoint(project.get("settings", {})):
        return items, []  # the whole volume next to the author's text does not fit a small context
    names = character_name_bigrams(project)
    fixed = [
        (str(item.get("date", "")), str(item.get("event", ""))) for item in project.get("planning", {}).get("fixed_dates", [])
    ]
    changes: list[dict[str, str]] = []
    notes: list[str] = []
    judged: set[Pair] = set()
    again: set[Pair] = set()
    left: list[str] = []
    for turn in range(ROUNDS + 1):
        if turn == ROUNDS and not left:
            break
        every = reading.rows(items)
        rows = [row for row in every if _chapter(row[0]) not in reading.kept]
        if not rows:
            break
        dates = {int(item["number"]): str(item.get("date") or item.get("story_date") or "") for item in items}
        twins, clashes = await asyncio.gather(
            find_repeats(project, every, reading, judged, again, completion),
            find_clashes(
                project, rows, before=reading.before, completion=completion,
                doubts=program_doubts(rows, dates, fixed, names, project) + left,
            ),
            return_exceptions=True,
        )
        for failed in (twins, clashes):
            if isinstance(failed, asyncio.CancelledError):
                raise failed
            if isinstance(failed, BaseException):
                notes.append(f"{reading.what}没有通读完，照原计划继续：{planning_exception_detail(failed)[:120]}")
        items, taken, again = _tell_apart(items, reading, twins if isinstance(twins, list) else [], names, judged)
        items, corrected, left = _correct(items, reading, clashes if isinstance(clashes, list) else [])
        taken += corrected
        changes += taken
        if not taken and not again and not left:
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


def _told_before(project: dict[str, Any], volume: dict[str, Any]) -> list[tuple[int, str]]:
    """The chapters ahead of a volume: what their text tells, or else what they are planned to tell.

    The volume right in front is told in full, older ones in a few words.
    """
    start = int(volume["chapter_start"])
    written = written_events(project, start)
    volumes = project.get("planning", {}).get("volumes", [])
    near = max((int(item.get("chapter_start", 0) or 0) for item in volumes if int(item.get("chapter_end", 0) or 0) < start), default=1)
    return [
        (number, text if number >= near else f"{text[:OLDER_LENGTH]}…" if len(text) > OLDER_LENGTH else text)
        for number, planned in _told_routes(_director_routes_before_volume(project, volume))
        if (text := written.get(number, planned))
    ]


async def read_routes(
    project: dict[str, Any], volume: dict[str, Any], routes: list[dict[str, Any]], completion: Completion
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """``(routes, beats, notes)`` of one volume after a reading from its first to its last chapter.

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
    end = int(volume["chapter_end"])
    earlier, written = _told_before(project, volume), written_events(project, end + 1)
    bound = [(number, written.get(number, text)) for number, text in _told_routes(item for item in routes if int(item["number"]) in kept)]
    beats = {int(item["number"]): item for item in volume.get("beats") or []}
    items = [{**item, **{key: beats.get(int(item["number"]), {}).get(key, "") for key, _label in BEAT_FIELDS}} for item in routes]

    def plain(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{key: value for key, value in row.items() if key not in dict(BEAT_FIELDS)} for row in rows]

    items, notes = await read_through(project, items, Reading(
        what=f"第 {volume.get('number', '')} 卷的逐章路线",
        rows=route_rows,
        faults=lambda rows: owed_route_cut(rows, routes, volume) - _audit_route_checkpoint_prefix(project, volume, plain(rows))[0],
        before="\n".join(part for part in (
            *(f"第{number}章：{text}" for number, text in [*earlier, *bound]),
            standing(project, end + 1, volume_text(volume)),
        ) if part),
        earlier=tuple(earlier), kept=kept,
    ), completion)
    read = {int(item["number"]): item for item in items}
    settled = [
        {**beat, **{key: read[number][key] for key, _label in BEAT_FIELDS if read[number][key]}} if (number := int(beat["number"])) in read
        else beat for beat in volume.get("beats") or []
    ]
    return plain(items), settled, notes
