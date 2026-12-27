"""Three-level story recap: chapters → arcs → volumes.

A flat list of chapter summaries outgrows any budget, and cutting its middle
drops the causes that later chapters depend on.  Finished arcs and volumes are
represented by a digest written once; without one, their chapter summaries are
shortened instead of omitted.  A digest is used only while the summaries it was
written from are unchanged, and the digest of a volume only when those of its
arcs no longer fit: a book must not know less of its beginning on the day the
first volume is finished.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

ARC_CHAPTERS = 10
MIN_LAST_ARC = 5
RECENT_CHAPTERS = 6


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


def valid_digest(project: dict[str, Any], start: int, end: int) -> str:
    """Stored digest for exactly this range, if its sources did not change."""
    digests = (project.get("memory") or {}).get("digests", [])
    for item in digests if isinstance(digests, list) else []:
        if (
            isinstance(item, dict)
            and (_number(item.get("start")), _number(item.get("end"))) == (start, end)
            and str(item.get("text", "")).strip()
            and range_is_written(project, start, end)
            and item.get("source_hash") == source_hash(project, start, end)
        ):
            return str(item["text"]).strip()
    return ""


def store_digest(project: dict[str, Any], start: int, end: int, text: str) -> None:
    memory = project.setdefault("memory", {})
    digests = memory.get("digests")
    kept = [
        item for item in (digests if isinstance(digests, list) else [])
        if isinstance(item, dict) and (_number(item.get("start")), _number(item.get("end"))) != (start, end)
    ]
    kept.append({"start": start, "end": end, "text": text.strip(), "source_hash": source_hash(project, start, end)})
    memory["digests"] = sorted(kept, key=lambda item: (_number(item.get("start")), _number(item.get("end"))))


def pending_digests(project: dict[str, Any], through: int) -> list[tuple[int, int]]:
    """Finished arcs, then finished volumes, that still need a digest."""
    arcs = arc_ranges(project)
    wanted = [item for item in arcs if item[1] <= through]
    wanted += [
        (start, end) for start, end in volume_ranges(project)
        if end <= through and sum(1 for arc in arcs if start <= arc[0] and arc[1] <= end) > 1
    ]
    return [
        (start, end) for start, end in wanted
        if range_is_written(project, start, end) and not valid_digest(project, start, end)
    ]


def digest_sources(project: dict[str, Any], start: int, end: int) -> list[str]:
    """What the digest of this range is written from: the digests of its arcs, or the summaries of its chapters.

    Fifteen summaries did not go into one paragraph; two finished ones do.
    """
    arcs = [(first, last) for first, last in arc_ranges(project) if start <= first and last <= end and (first, last) != (start, end)]
    digests = [valid_digest(project, first, last) for first, last in arcs]
    if len(arcs) > 1 and all(digests):
        return [f"第{first}-{last}章：{text}" for (first, last), text in zip(arcs, digests, strict=True)]
    return [f"第{number}章：{_written_summary(project, number)}" for number in range(start, end + 1)]


def _shorten(summary: str, limit: int) -> str:
    if len(summary) <= limit:
        return summary
    text = ""
    for sentence in re.split(r"(?<=[。！？；])", summary):
        if text and len(text) + len(sentence) > limit:
            break
        text += sentence
    return text if len(text) <= limit else text[: max(1, limit - 1)] + "…"


def _line(project: dict[str, Any], number: int, limit: int = 0) -> str:
    summary = _written_summary(project, number)
    if not summary:
        return ""
    title = str(project["chapters"][number - 1].get("title", "")).strip() or f"第{number}章"
    return f"第{number}章·{title}：{_shorten(summary, limit) if limit else summary}"


def render_story_digest(project: dict[str, Any], max_chars: int = 4000) -> str:
    """Whole-book recap within ``max_chars``; no written chapter is left out."""
    total = len(project.get("chapters", []))
    full = "\n".join(line for number in range(1, total + 1) if (line := _line(project, number)))
    if len(full) <= max_chars:
        return full
    written = [number for number in range(1, total + 1) if _written_summary(project, number)]
    recent_from = written[-RECENT_CHAPTERS] if len(written) > RECENT_CHAPTERS else 1

    volumes = [item for item in volume_ranges(project) if item[1] < recent_from and valid_digest(project, *item)]
    rendered = ""
    for coarse in range(len(volumes) + 1):  # the oldest volumes give up their detail first
        blocks: list[tuple[int, str]] = []
        covered: set[int] = set()
        for start, end in [*volumes[:coarse], *arc_ranges(project)]:
            if end >= recent_from or start in covered:
                continue
            if text := valid_digest(project, start, end):
                blocks.append((start, f"第{start}-{end}章概要：{text}"))
                covered.update(range(start, end + 1))
        loose = [number for number in written if number < recent_from and number not in covered]
        limits = ((120, 0), (80, 260), (50, 200), (30, 140), (18, 90))
        for old_limit, recent_limit in limits if coarse == len(volumes) else limits[:2]:
            parts = [*blocks, *((number, _line(project, number, old_limit)) for number in loose)]
            parts += [(number, _line(project, number, recent_limit)) for number in written if number >= recent_from]
            rendered = "\n".join(text for _number_, text in sorted(parts))
            if len(rendered) <= max_chars:
                return rendered
    # Hundreds of chapters without digests: keep the latest part whole.
    return "…" + rendered[-(max_chars - 1):]
