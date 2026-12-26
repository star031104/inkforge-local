"""Read a finished volume plan from first to last chapter before anything is written.

Every step so far looked at one chapter with its neighbours cut short, so the
same copy is handed over in six chapters, an admission is made twice, and the
answer to a riddle comes from nowhere.  Reading the whole plan in one go shows
all of that.  The reader quotes the line and what it clashes with; a rewrite
is taken only when both quotes exist and the program's own checks do not get
worse.  At the same time chapters that look alike are judged pair by pair,
every thing, promise and secret is followed from its first chapter to its last,
and a beat sheet is asked what comes of every chapter.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from app.llm.errors import planning_exception_detail
from app.llm.json_schemas import object_schema
from app.llm.providers import is_local_endpoint
from app.llm.structured_output import CHECK, LONG_READ_TOKENS
from app.planning.beat_review import CUT, by_words_only, owed_route_cut, owed_route_lost
from app.planning.carried import ROUTE_TOLD, carry_over
from app.planning.causes import find_loose_ends
from app.planning.conflicts import CONFLICT_SCHEMA, SENTENCE, accepted_conflicts
from app.planning.danger import keep_told, let_him_think
from app.planning.doubts import (
    BEAT_FIELDS,
    LEARNS,
    ROUTE_LISTS,
    Row,
    by_chapter,
    chapter_of,
    forbids,
    people_of,
    program_doubts,
    route_rows,
    told_early,
)
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_READ_THROUGH_PROMPT
from app.planning.repeats import LESS_ALIKE, Pair, Verdict, alike, half_done, judge_pairs, likeness, told_anew
from app.planning.reveals import secrets_text, still_secret
from app.planning.rolling_replan import route_is_locked
from app.planning.route_validation import _audit_route_checkpoint_prefix, _director_routes_before_volume
from app.planning.traces import find_breaks, rename
from app.planning.validation import character_name_bigrams
from app.planning.written import standing, volume_text, written_events
from app.story.core_facts import authors_words

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

ROUNDS = 2
OLDER_LENGTH = 80
MAX_PEOPLE, LIMIT_LENGTH = 14, 110
# So many readers in a row have to want the same line changed before a check that only counts shared words gives way.
INSISTED = 3
OBJECTION = 160
READ_SCHEMA = object_schema({
    "checked": {"type": "array", "items": object_schema(
        {"number": {"type": "integer"}, "real": {"type": "boolean"}, "why": {"type": "string"}}, ["number", "real"],
    )},
    **CONFLICT_SCHEMA["properties"],
}, ["conflicts"])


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
    # The chapters in front with their days: what was promised there may fall due here.
    past: tuple[tuple[int, str, str], ...] = ()
    # What the volume is to bring about.  With it, the reading also asks what comes of every chapter.
    aims: str = ""
    # The answers still to come, each with the chapter that brings it.
    secrets: tuple[dict[str, Any], ...] = ()
    # What the program has to say against a plan, in words; without it a refusal cannot say what was wrong.
    complaints: Callable[[list[dict[str, Any]]], list[str]] | None = None
    # What each chapter has lost of what it is there for, by number.
    lost: Callable[[list[dict[str, Any]]], dict[int, str]] | None = None
    # What the program itself asks of the plan when it is told to a listener.
    asks: Callable[[list[dict[str, Any]]], list[dict[str, str]]] | None = None
    # Filled while reading: the other name of a minor person, and the one that stays.
    renamed: dict[str, str] = field(default_factory=dict)
    # Filled while reading: how often one check has refused to have one line changed.
    refused: dict[tuple[str, str], int] = field(default_factory=dict)
    # Filled while reading: what a listener has asked, with the answer that stands in the lines now.
    answered: list[str] = field(default_factory=list)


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


def _limits(project: dict[str, Any]) -> str:
    """What everybody will never do, and what everybody knows when the book opens."""
    lines = []
    for item in project.get("characters", [])[:MAX_PEOPLE]:
        if not isinstance(item, dict) or item.get("active", True) is False:
            continue
        later = "、".join(str(text) for text in item.get("learns_later") or [])
        known = "；".join(
            f"{label}：{text[:LIMIT_LENGTH]}" for text, label in (
                (str(item.get("hard_limits", "") or "").strip(), "绝不会做"), (str(item.get("knowledge", "") or "").strip(), "知道"),
                (later, "开书时还不知道"), (str(item.get("secrets", "") or "").strip(), "瞒着"),
            ) if text
        )
        if known:
            lines.append(f"- {item.get('name', '')}｜{known}")
    return "\n".join(lines)


def reading_context(project: dict[str, Any], before: str, secrets: Iterable[dict[str, Any]] = ()) -> str:
    limits = _limits(project)
    return "\n".join(part for part in (
        author_block(project, project.get("production_spec", "") or project.get("premise", ""), 9000, 2600),
        f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
        f"【各人的底线，和开书时知道的事】\n{limits}" if limits else "",
        secrets_text(secrets),
        f"【前面已经定下，不能改】\n{before}" if before else "",
    ) if part)


def listed_rows(rows: Iterable[Row]) -> str:
    return "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows)


async def find_clashes(
    project: dict[str, Any], rows: list[Row], *, before: str, doubts: list[str], completion: Completion,
    secrets: Iterable[dict[str, Any]] = (),
) -> list[dict[str, str]]:
    """The accepted rewrites of one reading.  Raises what the model call raises."""
    settled = reading_context(project, before, secrets)
    listed = listed_rows(rows)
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
    return accepted_conflicts(result, rows, f"{settled}\n{listed}", SENTENCE, authors_words(project))


def _lines(rows: Iterable[Row]) -> dict[int, dict[str, str]]:
    lines: dict[int, dict[str, str]] = {}
    for code, _label, text in rows:
        lines.setdefault(chapter_of(code), {})[code.split(".")[1]] = text
    return lines


async def find_repeats(
    project: dict[str, Any], rows: list[Row], reading: Reading, done: set[Pair], again: set[Pair], completion: Completion,
) -> list[Verdict]:
    """Verdicts on the chapters that look alike; ``done`` learns which pairs were judged.

    ``again`` are pairs called the same event whose rewrite was too timid.
    """
    names, lines = character_name_bigrams(project), _lines(rows)
    texts = {**dict(reading.earlier), **by_chapter(rows)}
    free = set(lines) - reading.kept
    pairs = alike(texts, names, free, done)
    if not pairs:
        return []

    def shown(number: int) -> str:
        own = [row for row in rows if chapter_of(row[0]) == number and not forbids(row[0])]
        return listed_rows(own) if number in free else f"第{number}章（不能改）：{texts[number]}"

    found = await judge_pairs(
        project.get("settings", {}), f"{reading_context(project, reading.before, reading.secrets)}\n\n【这一卷的计划（还没有动笔）】\n{listed_rows(rows)}",
        pairs, lines, shown, free, again, completion,
    )
    done.update(pairs)
    return found


def _tell_apart(
    items: list[dict[str, Any]], reading: Reading, verdicts: list[Verdict], names: set[str], done: set[Pair]
) -> tuple[list[dict[str, Any]], list[dict[str, str]], set[Pair]]:
    """``(items, taken, refused)``: the rewrites that make two chapters tell different things without spoiling the plan."""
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
            likeness({**dict(reading.earlier), **by_chapter(reading.rows(version))}, names).get(verdict.pair, 0.0)
            for version in (items, trial)
        )
        before = _lines(reading.rows(items))[verdict.chapter]
        apart = new <= old * LESS_ALIKE or told_anew(before, verdict.rewrite, names)
        if not apart or half_done(before, verdict.rewrite, names) or reading.faults(trial) > reading.faults(items):
            refused.add(verdict.pair)
            continue
        first = next(iter(verdict.rewrite))
        taken.append({"label": f"第{verdict.chapter}章", "before": before[first], "after": verdict.rewrite[first]})
        items = trial
        changed.add(verdict.chapter)
    done -= refused | {pair for pair in done if changed & set(pair)}
    return items, taken, refused


def objection(items: list[dict[str, Any]], trial: list[dict[str, Any]], reading: Reading, code: str) -> str:
    """Why a rewrite may not stand, in words its reader can act on; ``""`` when it may.

    The climax had lost what the lead did.  Four readers put it back seven
    times, and seven times they were told that something was missing, when all
    the program had against it were the words it shared with a later chapter.
    """
    worse = reading.faults(trial) - reading.faults(items)
    if worse <= 0:
        return ""
    known = set(reading.complaints(items)) if reading.complaints else set()
    new = [text for text in reading.complaints(trial) if text not in known] if reading.complaints else []
    if worse >= CUT or not new:
        gone = reading.lost(trial).get(chapter_of(code), "") if reading.lost else ""
        return "丢了这一章必须写到的事" + (f"：“{gone}”" if gone else "")
    reading.refused[(code, new[0])] = reading.refused.get((code, new[0]), 0) + 1
    if all(by_words_only(text) for text in new) and reading.refused[(code, new[0])] >= INSISTED:
        return ""
    return f"照它改了，{new[0][:OBJECTION]}"


def correct_lines(
    items: list[dict[str, Any]], reading: Reading, clashes: list[dict[str, str]]
) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[str]]:
    """``(items, taken, open)``: ``open`` are the clashes that still want an answer.

    Either the program has something against the rewrite, or the line was rewritten a moment ago.
    """
    taken: list[dict[str, str]] = []
    left: list[str] = []
    for change in clashes:
        number, key = change["code"].split(".")
        if _lines(reading.rows(items)).get(int(number), {}).get(key) != change["before"]:
            left.append(
                f"[{change['code']}] 和“{change['fact'][:60]}”打架，本来要改成“{change['after'][:120]}”，"
                "这一行刚好换了写法：看新的写法还打不打架，还打架就照这个意思再改一次"
            )
            continue
        trial = with_line(items, change["code"], change["after"])
        if against := objection(items, trial, reading, change["code"]):
            left.append(
                f"[{change['code']}] 和“{change['fact'][:60]}”打架，上一次改成“{change['after'][:120]}”，没有采用：{against}。"
                "这一章必须写到的事留着，只改打架的地方，再改一次"
            )
            continue
        items = trial
        taken.append(change)
    return items, taken, left


def _one_name(
    items: list[dict[str, Any]], reading: Reading, renamed: dict[str, str]
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """The plan with every minor person called by one name, unless that costs a chapter what it is there for."""
    taken: list[dict[str, str]] = []
    for other, name in renamed.items():
        trial = [item if int(item["number"]) in reading.kept else rename(item, {other: name}) for item in items]
        if trial != items and reading.faults(trial) <= reading.faults(items):
            items = trial
            reading.renamed[other] = name
            taken.append({"label": "同一个人的名字", "before": other, "after": name})
    return items, taken


async def _follow(
    project: dict[str, Any], items: list[dict[str, Any]], reading: Reading, completion: Completion
) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[str], list[str]]:
    """``(items, taken, open, notes)`` after a closer look at the plan as it now stands.

    One reader follows every thing, promise and secret; at the same time
    another asks what comes of each chapter.  A line both rewrite goes to the
    second one, whose repairs hold the plot together.
    """
    rows = [row for row in reading.rows(items) if chapter_of(row[0]) not in reading.kept]
    settings, settled, listed = project.get("settings", {}), reading_context(project, reading.before, reading.secrets), listed_rows(rows)
    people = people_of(project)
    readers = [find_breaks(
        settings, rows, settled=settled, listed=listed, carded=[name for person in people for name in person], completion=completion,
        author=authors_words(project),
    )]
    if reading.aims:
        readers.append(find_loose_ends(
            settings, rows, settled=settled, listed=listed, aims=reading.aims, people=people, completion=completion,
            author=authors_words(project),
        ))
    found = await asyncio.gather(*readers, return_exceptions=True)
    notes: list[str] = []
    for failed, what in zip(found, ("没有跟完线", "没有查完因果"), strict=False):
        if isinstance(failed, asyncio.CancelledError):
            raise failed
        if isinstance(failed, BaseException):
            notes.append(f"{reading.what}{what}，照原计划继续：{planning_exception_detail(failed)[:120]}")
    mended, renamed = found[0] if isinstance(found[0], tuple) else ([], {})
    joined = found[1] if len(found) > 1 and isinstance(found[1], list) else []
    items, taken, left = correct_lines(items, reading, joined)
    items, more, still = correct_lines(items, reading, mended)
    items, named = _one_name(items, reading, renamed)
    return items, [*taken, *more, *named], [*left, *still], notes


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
        rows = [row for row in every if chapter_of(row[0]) not in reading.kept]
        if not rows:
            break
        dates = {int(item["number"]): str(item.get("date") or item.get("story_date") or "") for item in items}
        twins, clashes = await asyncio.gather(
            find_repeats(project, every, reading, judged, again, completion),
            find_clashes(
                project, rows, before=reading.before, completion=completion, secrets=reading.secrets,
                doubts=told_early(rows, reading.secrets, project) + program_doubts(rows, dates, fixed, names, project, reading.past) + left,
            ),
            return_exceptions=True,
        )
        for failed in (twins, clashes):
            if isinstance(failed, asyncio.CancelledError):
                raise failed
            if isinstance(failed, BaseException):
                notes.append(f"{reading.what}没有通读完，照原计划继续：{planning_exception_detail(failed)[:120]}")
        items, taken, again = _tell_apart(items, reading, twins if isinstance(twins, list) else [], names, judged)
        items, corrected, left = correct_lines(items, reading, clashes if isinstance(clashes, list) else [])
        taken += corrected
        if turn < ROUNDS:  # after the clashes, so that one gap is not closed in two places
            items, mended, open_steps, missed = await _follow(project, items, reading, completion)
            taken += mended
            left += open_steps
            notes += missed
        changes += taken
        if not taken and not again and not left:
            break
    if left:
        notes.append(f"{reading.what}还有 {len(left)} 处读出来了、没有改成：" + "；".join(text[:110] for text in left[:3]))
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


def dated_before(project: dict[str, Any], volume: dict[str, Any]) -> tuple[tuple[int, str, str], ...]:
    """``(number, day, what it tells)`` of every chapter ahead of a volume."""
    written = written_events(project, int(volume["chapter_start"]))
    return tuple(
        (
            number := int(item.get("number", 0) or 0), str(item.get("story_date", "") or ""),
            written.get(number) or "。".join(str(text) for text in (
                *(item.get(key, "") for key in ROUTE_TOLD), *(item.get("must_keep") or []),
            ) if text),
        )
        for item in _director_routes_before_volume(project, volume)
    )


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
    routes = carry_over(routes, list(beats.values()), people_of(project), kept)
    items = [
        {**item, **{key: beats.get(int(item["number"]), {}).get(key) or item.get(key, "") for key, _label in BEAT_FIELDS}}
        for item in routes
    ]

    def plain(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The routes without what only their beats hold; what the reader learns stands in both."""
        kept_out = {key for key, _label in BEAT_FIELDS} - {LEARNS[0]}
        return [{key: value for key, value in row.items() if key not in kept_out and (value or key != LEARNS[0])} for row in rows]

    reading = Reading(
        what=f"第 {volume.get('number', '')} 卷的逐章路线",
        rows=route_rows,
        faults=lambda rows: owed_route_cut(rows, routes, volume) - _audit_route_checkpoint_prefix(project, volume, plain(rows))[0],
        lost=lambda rows: owed_route_lost(rows, routes, volume),
        before="\n".join(part for part in (
            *(f"第{number}章：{text}" for number, text in [*earlier, *bound]),
            standing(project, end + 1, volume_text(volume)),
        ) if part),
        earlier=tuple(earlier), kept=kept, past=dated_before(project, volume),
        secrets=still_secret(project, int(volume["chapter_start"]), end),
    )
    before = items
    items, notes = await read_through(project, items, reading, completion)
    items = keep_told(project, items, before)
    read = {int(item["number"]): item for item in items}
    settled = [
        {**rename(beat, reading.renamed), **{key: read[number][key] for key, _label in BEAT_FIELDS if read[number][key]}}
        if (number := int(beat["number"])) in read and number not in kept else beat
        for beat in volume.get("beats") or []
    ]
    routes = [
        item if int(item["number"]) in kept else {**item, "must_avoid": let_him_think(item.get("must_avoid") or [], project)}
        for item in carry_over(plain(items), settled, people_of(project), kept)
    ]
    return routes, settled, notes
