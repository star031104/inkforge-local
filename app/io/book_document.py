"""One neutral shape for everything the author can export.

``manuscript`` turns the written chapters into a :class:`Book`; every file
format (TXT, Markdown, Word, PDF, EPUB) is a writer that takes a ``Book`` and
knows nothing about projects.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Any

_CN_DIGITS = "零一二三四五六七八九"
# XML 1.0 forbids most C0 controls, lone surrogates and U+FFFE/U+FFFF; a single
# one (common in text pasted from web pages) makes EPUB/DOCX unreadable.
_XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
SCENE_BREAK = "＊　＊　＊"


@dataclass
class Block:
    """``text``, ``break`` (a scene break), ``field`` (label + text), ``bullet`` or ``heading``."""

    kind: str
    text: str = ""
    label: str = ""


@dataclass
class Section:
    heading: str
    level: int = 1
    blocks: list[Block] = field(default_factory=list)


@dataclass
class Book:
    title: str
    author: str = ""
    intro: str = ""
    sections: list[Section] = field(default_factory=list)
    filename: str = "inkforge"
    identifier: str = ""
    indent: bool = True
    flowing: bool = False  # second-level sections follow on instead of opening a page
    stats: list[dict[str, Any]] = field(default_factory=list)

    @property
    def total_words(self) -> int:
        return sum(item["words"] for item in self.stats)


def clean_text(value: Any) -> str:
    return _XML_ILLEGAL.sub("", str(value or ""))


def xml_safe(value: Any) -> str:
    """Strip XML-illegal characters, then escape for element/attribute text."""
    return html.escape(clean_text(value))


def chinese_number(value: int) -> str:
    """1 → 一, 12 → 十二, 105 → 一百零五 (up to 9999)."""
    if value <= 0:
        return str(value)
    if value >= 10000:
        return str(value)
    units = [(1000, "千"), (100, "百"), (10, "十")]
    result = ""
    remainder = value
    zero_pending = False
    for size, unit in units:
        digit, remainder = divmod(remainder, size)
        if digit:
            if zero_pending:
                result += "零"
                zero_pending = False
            result += ("" if (size == 10 and digit == 1 and not result) else _CN_DIGITS[digit]) + unit
        elif result:
            zero_pending = True
    if remainder:
        if zero_pending:
            result += "零"
        result += _CN_DIGITS[remainder]
    return result


# A line that is nothing but *** or --- separates two scenes; readers need to see it.
_SCENE_LINE = re.compile(r"^[ \t　]*(?:[*＊][ \t　]*){3,}$|^[ \t　]*(?:-[ \t　]*){3,}$|^[ \t　]*(?:_[ \t　]*){3,}$", re.M)
_MARKDOWN_PATTERNS = (
    (re.compile(r"^\s{0,3}#{1,6}\s*", re.M), ""),
    (re.compile(r"\*\*(.+?)\*\*"), r"\1"),
    (re.compile(r"__(.+?)__"), r"\1"),
    (re.compile(r"(?<!\*)\*(?!\*)([^*\n]+)\*(?!\*)"), r"\1"),
    (re.compile(r"^\s*>\s?", re.M), ""),
    (re.compile(r"^\s*[-*+]\s+", re.M), ""),
    (re.compile(r"`([^`]*)`"), r"\1"),
)
_NUMERAL = r"[0-9０-９零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]+"
_HEADING_PREFIX = re.compile(rf"^\s*(第\s*{_NUMERAL}\s*[章回节话]|chapter\s+\d+)[\s:：、.．\-—]*", re.I)
_VOLUME_PREFIX = re.compile(rf"^\s*(第\s*{_NUMERAL}\s*[卷部]|卷\s*{_NUMERAL})[\s:：、.．\-—]*")


def strip_markdown(text: str) -> str:
    for pattern, replacement in _MARKDOWN_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def chapter_paragraphs(content: Any) -> list[str]:
    text = clean_text(content).replace("\r\n", "\n").replace("\r", "\n")
    text = strip_markdown(_SCENE_LINE.sub(SCENE_BREAK, text))
    return [
        SCENE_BREAK if line.strip() == SCENE_BREAK else line.replace("　", " ").strip()
        for line in text.split("\n") if line.strip()
    ]


def count_words(text: str) -> int:
    """Word count: CJK characters + Latin words (punctuation excluded)."""
    cjk = len(re.findall(r"[一-鿿㐀-䶿]", text))
    latin = len(re.findall(r"[A-Za-z0-9]+", text))
    return cjk + latin


def chapter_heading(number: int, title: Any, style: str = "cn") -> str:
    clean = _HEADING_PREFIX.sub("", clean_text(title)).strip()
    prefix = f"第{chinese_number(number)}章" if style == "cn" else f"第{number}章"
    return f"{prefix} {clean}".strip()


def volume_heading(number: int, title: Any, style: str = "cn") -> str:
    clean = _VOLUME_PREFIX.sub("", clean_text(title)).strip()
    prefix = f"第{chinese_number(number)}卷" if style == "cn" else f"第{number}卷"
    return f"{prefix} {clean}".strip()


def safe_filename(value: Any) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', "_", clean_text(value)).strip(" .")
    return name[:80] or "inkforge"


def _whole(value: Any, fallback: int) -> int:
    try:
        return int(value or fallback)
    except (TypeError, ValueError):
        return fallback


def selected_chapters(project: dict[str, Any], options: dict[str, Any]) -> list[tuple[int, dict[str, Any]]]:
    chapters = list(enumerate(project.get("chapters", []), start=1))
    start = _whole(options.get("start"), 1)
    end = _whole(options.get("end"), len(chapters))
    chosen = [
        (number, chapter)
        for number, chapter in chapters
        if start <= number <= end and str(chapter.get("content") or "").strip()
    ]
    if options.get("only_locked"):
        chosen = [item for item in chosen if item[1].get("authority_state") == "locked"]
    return chosen


def _volume_starts(
    project: dict[str, Any], chosen: list[tuple[int, dict[str, Any]]], style: str
) -> dict[int, str]:
    """``{chapter number: volume heading}``; empty unless the chapters span two volumes."""
    planning = project.get("planning") if isinstance(project.get("planning"), dict) else {}
    volumes = [item for item in planning.get("volumes") or [] if isinstance(item, dict)]
    starts: dict[int, str] = {}
    seen: set[int] = set()
    for number, chapter in chosen:
        index = next(
            (i for i, item in enumerate(volumes) if item.get("id") and item["id"] == chapter.get("volume_id")),
            None,
        )
        if index is None:
            index = next(
                (i for i, item in enumerate(volumes)
                 if 0 < _whole(item.get("chapter_start"), 0) <= number <= _whole(item.get("chapter_end"), 0)),
                None,
            )
        if index is not None and index not in seen:
            seen.add(index)
            starts[number] = volume_heading(
                _whole(volumes[index].get("number"), index + 1), volumes[index].get("title"), style
            )
    return starts if len(starts) > 1 else {}


def book_title(project: dict[str, Any]) -> str:
    return clean_text(project.get("title")).strip() or "未命名作品"


def manuscript(project: dict[str, Any], options: dict[str, Any] | None = None) -> Book:
    options = options or {}
    style = "arabic" if options.get("number_style") == "arabic" else "cn"
    chosen = selected_chapters(project, options)
    if not chosen:
        raise ValueError("没有可导出的正文章节")
    volumes = _volume_starts(project, chosen, style)
    title = book_title(project)
    book = Book(
        title=title,
        author=clean_text(options.get("author")).strip(),
        intro=clean_text(project.get("premise")).strip() if options.get("include_intro") else "",
        identifier=str(project.get("id") or ""),
        indent=bool(options.get("indent", True)),
    )
    for number, chapter in chosen:
        if number in volumes:
            book.sections.append(Section(volumes[number]))
        heading = chapter_heading(number, chapter.get("title"), style)
        paragraphs = chapter_paragraphs(chapter.get("content"))
        book.sections.append(Section(
            heading,
            2 if volumes else 1,
            [Block("break" if item == SCENE_BREAK else "text", item) for item in paragraphs],
        ))
        book.stats.append({"number": number, "title": heading, "words": count_words("".join(paragraphs))})
    written = sum(1 for item in project.get("chapters", []) if str(item.get("content") or "").strip())
    name = title
    if len(chosen) == 1 and written > 1:
        name = f"{title}-{book.stats[0]['title']}"
    elif len(chosen) < written:
        name = f"{title}-第{chosen[0][0]}至{chosen[-1][0]}章"
    book.filename = safe_filename(name)
    return book
