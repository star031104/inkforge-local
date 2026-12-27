"""Recap of a book within a budget: every written chapter is in it, the oldest in the fewest words.

A flat list of chapter summaries outgrows any budget, and cutting its middle
drops the causes that later chapters depend on.  When an arc of about ten
chapters is finished, each of its chapters gets one short line; in a long book
that outgrows those as well, the oldest arcs get one line as a whole.  As long
as there is room the recap is made of whole summaries, and then the oldest
chapters give up their detail first, one after the other.  A line counts only
while the summaries it was written from are unchanged.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from typing import Any

ARC_CHAPTERS = 10
MIN_LAST_ARC = 5
RECENT_CHAPTERS = 6
RECAP_CHARS = 4000
# Without a line of its own an older chapter keeps this much of its summary, and so much when that is too long as well.
CUT_TO = 120
CUT_FURTHER = ((80, 260), (50, 200), (30, 140), (18, 90))


def _number(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _split(start: int, end: int) -> list[tuple[int, int]]:
    arcs = []
    while start <= end:
        stop = start + ARC_CHAPTERS - 1
        if end - stop < MIN_LAST_ARC:
            stop = end
        arcs.append((start, stop))
        start = stop + 1
    return arcs


def volume_ranges(project: dict[str, Any]) -> list[tuple[int, int]]:
    """Planned volumes in order; overlapping or empty ranges are skipped."""
    ranges: list[tuple[int, int]] = []
    volumes = project.get("planning", {}).get("volumes", []) if isinstance(project.get("planning"), dict) else []
    for volume in volumes if isinstance(volumes, list) else []:
        if not isinstance(volume, dict):
            continue
        start, end = _number(volume.get("chapter_start")), _number(volume.get("chapter_end"))
        if start >= 1 and end >= start and (not ranges or start > ranges[-1][1]):
            ranges.append((start, end))
    return ranges


def arc_ranges(project: dict[str, Any]) -> list[tuple[int, int]]:
    """Arcs of about ten chapters that never cross a volume boundary."""
    total = max(len(project.get("chapters", [])), _number((project.get("narrative") or {}).get("target_chapters")))
    arcs: list[tuple[int, int]] = []
    position = 1
    for start, end in volume_ranges(project):
        if start > position:
            arcs.extend(_split(position, start - 1))
        arcs.extend(_split(start, end))
        position = end + 1
    if position <= total:
        arcs.extend(_split(position, total))
    return arcs


def _written_summary(project: dict[str, Any], number: int) -> str:
    chapters = project.get("chapters", [])
    if not 1 <= number <= len(chapters) or not isinstance(chapters[number - 1], dict):
        return ""
    chapter = chapters[number - 1]
    return str(chapter.get("summary", "")).strip() if str(chapter.get("content", "")).strip() else ""


def range_is_written(project: dict[str, Any], start: int, end: int) -> bool:
    return all(_written_summary(project, number) for number in range(start, end + 1))


def source_hash(project: dict[str, Any], start: int, end: int) -> str:
    text = "\x1f".join(_written_summary(project, number) for number in range(start, end + 1))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _digest(project: dict[str, Any], start: int, end: int) -> dict[str, Any]:
    """What is stored for exactly this arc, if the summaries it was written from did not change."""
    digests = (project.get("memory") or {}).get("digests", [])
    for item in digests if isinstance(digests, list) else []:
        if (
            isinstance(item, dict)
            and (_number(item.get("start")), _number(item.get("end"))) == (start, end)
            and range_is_written(project, start, end)
            and item.get("source_hash") == source_hash(project, start, end)
        ):
            return item
    return {}


def chapter_lines(project: dict[str, Any], start: int, end: int) -> list[str]:
    """The line of each chapter of this arc; empty unless every one has its own."""
    lines = _digest(project, start, end).get("lines")
    lines = [str(line or "").strip() for line in lines] if isinstance(lines, list) else []
    return lines if len(lines) == end - start + 1 and all(lines) else []


def arc_line(project: dict[str, Any], start: int, end: int) -> str:
    """The arc in one line; ``""`` as long as the lines of its chapters fit."""
    return str(_digest(project, start, end).get("whole", "") or "").strip()


def store_digest(project: dict[str, Any], start: int, end: int, lines: list[str], whole: str = "") -> None:
    memory = project.setdefault("memory", {})
    digests = memory.get("digests")
    kept = [
        item for item in (digests if isinstance(digests, list) else [])
        if isinstance(item, dict) and (_number(item.get("start")), _number(item.get("end"))) != (start, end)
        and isinstance(item.get("lines"), list)
    ]
    kept.append({
        "start": start, "end": end, "lines": [line.strip() for line in lines],
        **({"whole": whole.strip()} if whole.strip() else {}), "source_hash": source_hash(project, start, end),
    })
    memory["digests"] = sorted(kept, key=lambda item: (_number(item.get("start")), _number(item.get("end"))))


def next_digest(project: dict[str, Any], through: int) -> tuple[int, int, bool] | None:
    """The next arc whose chapters need their lines, or with ``True`` the next one that needs a line as a whole."""
    finished = [item for item in arc_ranges(project) if item[1] <= through and range_is_written(project, *item)]
    for start, end in finished:
        if not chapter_lines(project, start, end):
            return start, end, False
    older = _older(_written(project))
    *_longer, shortest = _recaps(project)
    if len(shortest) > RECAP_CHARS:
        for start, end in finished:
            if older and end <= older[-1] and not arc_line(project, start, end):
                return start, end, True
    return None


def _shorten(summary: str, limit: int) -> str:
    if len(summary) <= limit:
        return summary
    text = ""
    for sentence in re.split(r"(?<=[。！？；])", summary):
        if text and len(text) + len(sentence) > limit:
            break
        text += sentence
    return text if len(text) <= limit else text[: max(1, limit - 1)] + "…"


def _line(project: dict[str, Any], number: int, limit: int = 0, line: str = "") -> str:
    """A chapter in the recap: its own ``line`` when it has one, else its summary, cut to ``limit``."""
    summary = _written_summary(project, number)
    told = line if line and len(line) < len(summary) else summary
    title = str(project["chapters"][number - 1].get("title", "")).strip() or f"第{number}章"
    return f"第{number}章·{title}：{_shorten(told, limit) if limit else told}"


def _written(project: dict[str, Any]) -> list[int]:
    return [number for number in range(1, len(project.get("chapters", [])) + 1) if _written_summary(project, number)]


def _older(written: list[int]) -> list[int]:
    """The chapters that may give up their detail."""
    return written[:-RECENT_CHAPTERS] if len(written) > RECENT_CHAPTERS else []


def _recaps(project: dict[str, Any], further: tuple[tuple[int, int], ...] = ()) -> Iterator[str]:
    """The recap in ever fewer words: the oldest chapters in a line each, the oldest arcs in one, then everything cut."""
    written, arcs = _written(project), arc_ranges(project)
    older = _older(written)
    lines = {
        number: line for start, end in arcs for number, line in enumerate(chapter_lines(project, start, end), start=start)
    }
    rows = {number: _line(project, number) for number in written}
    yield "\n".join(rows.values())
    for number in older:
        rows[number] = _line(project, number, CUT_TO, lines.get(number, ""))
        yield "\n".join(rows.values())
    folded: set[int] = set()
    for start, end in arcs:
        if older and end <= older[-1] and (whole := arc_line(project, start, end)):
            rows[start] = f"第{start}-{end}章：{whole}"
            rows = {number: row for number, row in rows.items() if not start < number <= end}
            folded.update(range(start, end + 1))
            yield "\n".join(rows.values())
    for cut_to, recent in further:
        for number in written:
            if number not in folded:
                old = number in older
                rows[number] = _line(project, number, cut_to if old else recent, lines.get(number, "") if old else "")
        yield "\n".join(rows.values())


def render_story_digest(project: dict[str, Any], max_chars: int = RECAP_CHARS) -> str:
    """Whole-book recap within ``max_chars``; no written chapter is left out."""
    recap = ""
    for recap in _recaps(project, CUT_FURTHER):
        if len(recap) <= max_chars:
            return recap
    # Hundreds of chapters without digests: keep the latest part whole.
    return "…" + recap[-(max_chars - 1):]
