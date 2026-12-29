"""PDF writer: cover, linked contents, bookmarks and Chinese line breaking.

The typeface ships with the app (``app/io/fonts``, Noto Serif SC cut
to the 8105 standard characters), so a PDF looks the same on every computer.  A
character the subset lacks is drawn with a font Windows already has.
"""
from __future__ import annotations

import io
import os
import re
import sys
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.io.book_document import Block, Book, clean_text

FONT_DIR = Path(__file__).resolve().parent / "fonts"
# (file, face inside a .ttc collection), tried in order.
_WINDOWS_FONTS = (
    ("simsun.ttc", 0), ("simsunb.ttf", 0), ("msyh.ttc", 0), ("simhei.ttf", 0),
    ("seguisym.ttf", 0), ("seguiemj.ttf", 0), ("malgun.ttf", 0), ("arial.ttf", 0),
)
_OTHER_FONTS = (
    ("/System/Library/Fonts/Supplemental/Songti.ttc", 0),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
)
_MISSING_GLYPH = "□"
# reportlab keeps its font registry in module globals.
_LOCK = threading.Lock()

_CLOSERS = set("，。、；：？！”’）》」』】〉〕…—～·,.;:?!)]}%")
_OPENERS = set("“‘（《「『【〈〔([{")
# Their ink fills only the left half, so half an em may hang past the margin.
_HALF_BLANK = set("，。、；：？！”’）》」』】〉〕")
_UNIT = re.compile(r"[A-Za-z0-9À-ɏ]+(?:['’.\-_][A-Za-z0-9À-ɏ]+)*|…+|—+|\s+|.", re.S)
_INVISIBLE = re.compile("[\u200b-\u200f\u2060\ufeff\ufe00-\ufe0f]")
_INK, _GREY = 0.08, 0.45


@dataclass(frozen=True)
class Page:
    width: float
    height: float
    size: float
    columns: int
    leading: float
    top: float
    bottom: float

    @property
    def measure(self) -> float:
        return self.size * self.columns

    @property
    def left(self) -> float:
        return (self.width - self.measure) / 2


PAGES = {
    "a4": Page(595.28, 841.89, 12, 36, 22, 84, 78),
    "a5": Page(419.53, 595.28, 10.5, 30, 19, 62, 56),
}


@dataclass
class Unit:
    text: str
    font: str
    width: float


@dataclass
class Line:
    """One laid out row; ``y`` is filled in when the row lands on a page."""

    units: list[Unit]
    x: float
    size: float
    spacing: float = 0.0
    grey: bool = False
    y: float = 0.0


@lru_cache(maxsize=None)
def _load_font(path: str, face: int) -> str | None:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if not os.path.isfile(path):
        return None
    name = f"ink-{Path(path).stem}-{face}"
    try:
        pdfmetrics.registerFont(TTFont(name, path, subfontIndex=face))
    except Exception:  # noqa: BLE001 - an odd system font must never stop an export
        return None
    return name


def _system_fonts() -> list[tuple[str, int]]:
    if sys.platform == "win32":
        folder = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        return [(str(folder / name), face) for name, face in _WINDOWS_FONTS]
    return list(_OTHER_FONTS)


class Fonts:
    """Picks a font for every character and measures it."""

    def __init__(self) -> None:
        self.regular = _load_font(str(FONT_DIR / "noto-serif-sc-400.ttf"), 0)
        self.bold = _load_font(str(FONT_DIR / "noto-serif-sc-600.ttf"), 0)
        if not self.regular or not self.bold:
            raise ValueError("PDF 字体文件缺失，请重新安装砚火")
        self.missing: set[str] = set()
        self._chosen: dict[tuple[str, str], tuple[str, str, float]] = {}

    @staticmethod
    def _face(name: str) -> Any:
        from reportlab.pdfbase import pdfmetrics

        return pdfmetrics.getFont(name).face

    def pick(self, char: str, primary: str) -> tuple[str, str, float]:
        """``(character to draw, font, width at 1pt)``."""
        key = (char, primary)
        if key not in self._chosen:
            self._chosen[key] = self._find(char, primary)
        return self._chosen[key]

    def _find(self, char: str, primary: str) -> tuple[str, str, float]:
        code = ord(char)
        face = self._face(primary)
        if code in face.charToGlyph:
            return char, primary, face.charWidths.get(code, face.defaultWidth) / 1000
        for path, index in _system_fonts():
            name = _load_font(path, index)
            if name and self._face(name).charToGlyph.get(code):
                fallback = self._face(name)
                return char, name, fallback.charWidths.get(code, fallback.defaultWidth) / 1000
        self.missing.add(char)
        return _MISSING_GLYPH, primary, face.charWidths.get(ord(_MISSING_GLYPH), face.defaultWidth) / 1000

    def units(self, text: str, size: float, *, bold: bool = False, limit: float = 0) -> list[Unit]:
        """Unbreakable pieces: a Latin word, a dash or ellipsis pair, or one character."""
        primary = self.bold if bold else self.regular
        result: list[Unit] = []
        for piece in _UNIT.findall(_INVISIBLE.sub("", clean_text(text))):
            if piece.isspace():
                piece = " "
            picked = [self.pick(char, primary) for char in piece]
            same_font = len({item[1] for item in picked}) == 1
            width = sum(item[2] for item in picked) * size
            if same_font and (not limit or width <= limit):
                result.append(Unit("".join(item[0] for item in picked), picked[0][1], width))
            else:
                result.extend(Unit(item[0], item[1], item[2] * size) for item in picked)
        return result


def _may_break_before(units: list[Unit], index: int) -> bool:
    return units[index].text[0] not in _CLOSERS and units[index - 1].text[-1] not in _OPENERS


def break_lines(units: list[Unit], measure: float, size: float, first: float = 0, rest: float = 0) -> list[Line]:
    """Greedy justified lines that never start with 。 or end with “."""
    lines: list[Line] = []
    start, count = 0, len(units)
    while start < count:
        if units[start].text == " " and lines:
            start += 1
            continue
        offset = rest if lines else first
        room = measure - offset
        end, width = start, 0.0
        while end < count and width + units[end].width <= room + 0.01:
            width += units[end].width
            end += 1
        if end < count and units[end].text != " ":
            hangs = units[end].text in _HALF_BLANK
            if hangs and width + units[end].width - size / 2 <= room + size / 2 + 0.01 and (
                end + 1 == count or _may_break_before(units, end + 1)
            ):
                end += 1  # squeeze one closing mark in instead of starting a line with it
            else:
                legal = end
                while legal > start + 1 and not _may_break_before(units, legal):
                    legal -= 1
                end = legal if legal > start + 1 else max(end, start + 1)
        row = units[start:end]
        while len(row) > 1 and row[-1].text == " ":
            row = row[:-1]
        width = sum(unit.width for unit in row)
        spacing = 0.0
        glyphs = sum(len(unit.text) for unit in row)
        if width > room + 0.01 and row[-1].text in _HALF_BLANK:
            width -= size / 2
        if glyphs > 1 and (end < count or width > room + 0.01):
            spacing = (room - width) / (glyphs - 1)
            if spacing > size * 0.35:  # a long web address follows: leave the row ragged
                spacing = 0.0
        lines.append(Line(row, offset, size, spacing))
        start = end
    return lines


def _centered(lines: list[Line], measure: float) -> list[Line]:
    for line in lines:
        line.spacing = 0.0
        line.x = (measure - sum(unit.width for unit in line.units)) / 2
    return lines


class _Layout:
    def __init__(self, book: Book, page: Page) -> None:
        self.book, self.page, self.fonts = book, page, Fonts()
        self.pages: list[list[Line]] = []
        self.owners: list[int] = []  # the section each page belongs to
        self.starts: list[int] = []  # the page each section starts on
        self.tops: list[float] = []
        self.y = 0.0

    def new_page(self, owner: int) -> None:
        self.pages.append([])
        self.owners.append(owner)
        self.y = self.page.height - self.page.top

    def heading_lines(self, text: str, size: float) -> list[Line]:
        measure = self.page.measure * 0.86
        return _centered(break_lines(self.fonts.units(text, size, bold=True, limit=measure), measure, size), self.page.measure)

    def put(self, lines: list[Line], owner: int, leading: float, keep: int = 1) -> None:
        for index, line in enumerate(lines):
            needed = leading * (keep if index == 0 else 1)
            if self.y - needed < self.page.bottom:
                self.new_page(owner)
            self.y -= leading
            line.y = self.y
            self.pages[-1].append(line)

    def block(self, block: Block, owner: int) -> None:
        page, size, fonts = self.page, self.page.size, self.fonts
        if block.kind == "break":
            self.y -= page.leading * 0.5
            self.put(_centered(break_lines(fonts.units(block.text, size), page.measure, size), page.measure), owner, page.leading)
            self.y -= page.leading * 0.5
        elif block.kind == "heading":
            self.y -= page.leading * 0.6
            lines = break_lines(fonts.units(block.text, size + 1.5, bold=True, limit=page.measure), page.measure, size + 1.5)
            for line in lines:
                line.spacing = 0.0
            self.put(lines, owner, page.leading * 1.15, keep=3)
        else:
            units = fonts.units(block.text, size, limit=page.measure - size * 2)
            first, rest = (size * 2 if self.book.indent else 0), 0.0
            if block.kind in {"field", "bullet"}:
                label = f"{block.label}：" if block.kind == "field" else "· "
                units = fonts.units(label, size, bold=True, limit=page.measure - size * 2) + units
                first, rest = 0.0, size
            self.put(break_lines(units, page.measure, size, first, rest), owner, page.leading)

    def body(self) -> None:
        page = self.page
        for index, section in enumerate(self.book.sections):
            follows = self.book.flowing and section.level > 1
            title_page = not section.blocks and not self.book.flowing
            size = page.size * (2 if title_page else 1.25 if follows else 1.5)
            if follows and self.y - page.leading * 7 >= page.bottom:
                self.y -= page.leading * 1.2
            else:
                self.new_page(index)
                self.y -= page.height * 0.28 if title_page else page.leading * (0 if follows else 1.6)
            self.starts.append(len(self.pages) - 1)
            self.tops.append(self.y)
            self.put(self.heading_lines(section.heading, size), index, size * 1.6)
            self.y -= page.leading * (0.5 if follows else 1.4)
            for block in section.blocks:
                self.block(block, index)

    def cover(self) -> list[Line]:
        page, lines = self.page, []
        y = page.height * 0.68
        title_size = page.size * 2.6
        for line in self.heading_lines(self.book.title, title_size):
            line.y = y
            y -= title_size * 1.5
            lines.append(line)
        if self.book.author:
            size = page.size * 1.2
            y -= page.leading
            for line in _centered(break_lines(self.fonts.units(self.book.author, size), page.measure, size), page.measure):
                line.y = y
                y -= size * 1.6
                lines.append(line)
        y -= page.leading * 2
        size, measure = page.size * 0.92, page.measure * 0.8
        for text in self.book.intro.splitlines():
            if not text.strip():
                continue
            for line in break_lines(self.fonts.units(text.strip(), size, limit=measure), measure, size, size * 2):
                if y < page.bottom:
                    return lines
                line.x += page.measure * 0.1
                line.y, line.grey = y, True
                y -= page.leading * 0.92
                lines.append(line)
        return lines


def write_pdf(book: Book, page_size: str = "a4") -> tuple[bytes, list[str]]:
    """Return the file and the characters no available font could draw."""
    try:
        with _LOCK:
            return _write_pdf(book, PAGES[page_size])
    except ImportError as exc:
        raise ValueError("导出 PDF 需要先更新砚火的依赖，请重新打开砚火再试") from exc


def _write_pdf(book: Book, page: Page) -> tuple[bytes, list[str]]:
    from reportlab.pdfgen.canvas import Canvas

    layout = _Layout(book, page)
    cover = layout.cover()
    layout.body()
    fonts = layout.fonts

    # Contents rows have a fixed height, so their page count is known up front.
    row_height = page.leading * 1.12
    first_row = page.height - page.top - page.leading * 3.4
    rows_first = int((first_row - page.bottom) / row_height) + 1
    rows_next = int((page.height - page.top - page.leading - page.bottom) / row_height) + 1
    entries = list(range(len(book.sections))) if len(book.sections) > 1 else []
    contents: list[list[int]] = []
    while entries:
        size = rows_first if not contents else rows_next
        contents.append(entries[:size])
        entries = entries[size:]
    offset = 1 + len(contents)

    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=(page.width, page.height), pageCompression=1)
    canvas.setTitle(book.title)
    canvas.setAuthor(book.author)
    canvas.setCreator("砚火 InkForge")

    def draw(line: Line, y: float | None = None) -> None:
        text = canvas.beginText(page.left + line.x, line.y if y is None else y)
        text.setFillGray(_GREY if line.grey else _INK)
        text.setCharSpace(line.spacing)
        index = 0
        while index < len(line.units):
            font, end = line.units[index].font, index
            while end < len(line.units) and line.units[end].font == font:
                end += 1
            text.setFont(font, line.size)
            text.textOut("".join(unit.text for unit in line.units[index:end]))
            index = end
        text.setCharSpace(0)
        canvas.drawText(text)

    def one_line(value: str, size: float, room: float, *, bold: bool = False) -> Line:
        units = fonts.units(value, size, bold=bold)
        if sum(unit.width for unit in units) > room:
            tail = fonts.units("…", size, bold=bold)
            while units and sum(unit.width for unit in units + tail) > room:
                units.pop()
            units += tail
        return Line(units, 0, size)

    def furniture(number: int, owner: int, opening: bool) -> None:
        small = page.size * 0.75
        footer = _centered([one_line(str(number), small, page.measure)], page.measure)[0]
        footer.grey = True
        draw(footer, page.bottom * 0.5)
        if opening:
            return
        left = one_line(book.title, small, page.measure * 0.45)
        right = one_line(book.sections[owner].heading, small, page.measure * 0.5)
        right.x = page.measure - sum(unit.width for unit in right.units)
        left.grey = right.grey = True
        top = page.height - page.top * 0.62
        draw(left, top)
        draw(right, top)
        canvas.setStrokeGray(0.8)
        canvas.setLineWidth(0.4)
        canvas.line(page.left, top - small * 0.7, page.left + page.measure, top - small * 0.7)

    for line in cover:
        draw(line)
    canvas.showPage()

    for sheet, rows in enumerate(contents):
        y = page.height - page.top - page.leading
        if sheet == 0:
            size = page.size * 1.5
            heading = layout.heading_lines("目录", size)[0]
            draw(heading, y)
            canvas.bookmarkPage("contents")
            canvas.addOutlineEntry("目录", "contents", 0)
            y = first_row
        for index in rows:
            section = book.sections[index]
            indent = page.size * 2 * (section.level - 1)
            number = one_line(str(layout.starts[index] + offset + 1), page.size, page.measure)
            number_width = sum(unit.width for unit in number.units)
            number.x = page.measure - number_width
            label = one_line(section.heading, page.size, page.measure - indent - number_width - page.size * 2,
                             bold=not section.blocks)
            label.x = indent
            draw(label, y)
            draw(number, y)
            dots_from = page.left + indent + sum(unit.width for unit in label.units) + page.size * 0.6
            dots_to = page.left + number.x - page.size * 0.6
            if dots_to > dots_from:
                canvas.setStrokeGray(0.6)
                canvas.setLineWidth(0.7)
                canvas.setLineCap(1)
                canvas.setDash([0.01, 4])
                canvas.line(dots_from, y + page.size * 0.25, dots_to, y + page.size * 0.25)
                canvas.setDash()
                canvas.setLineCap(0)
            canvas.linkRect("", f"section-{index}", (page.left, y - 5, page.left + page.measure, y + row_height - 7),
                            relative=0, thickness=0)
            y -= row_height
        canvas.showPage()

    openings: dict[int, list[int]] = {}
    for index, page_index in enumerate(layout.starts):
        openings.setdefault(page_index, []).append(index)
    for index, lines in enumerate(layout.pages):
        for opened in openings.get(index, []):
            section = book.sections[opened]
            canvas.bookmarkHorizontal(f"section-{opened}", 0, layout.tops[opened] + page.leading)
            canvas.addOutlineEntry(section.heading, f"section-{opened}", section.level - 1)
        for line in lines:
            draw(line)
        furniture(index + offset + 1, layout.owners[index], bool(openings.get(index)) and not book.flowing)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue(), sorted(fonts.missing)
