"""Export writers: TXT, Markdown and EPUB here, Word and PDF in their own modules.

Everything except PDF is built with the standard library.  The GitHub backup
reuses the same exporters.
"""

from __future__ import annotations

import io
import re
import uuid
import zipfile
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from app.io.book_document import (  # noqa: F401 - helpers re-exported for callers and tests
    Block,
    Book,
    chapter_heading,
    chapter_paragraphs,
    chinese_number,
    count_words,
    manuscript,
    xml_safe,
)
from app.io.export_docx import write_docx
from app.io.export_pdf import write_pdf


def packed(book: Book, extension: str, mime: str, content: str | bytes, **extra: Any) -> dict[str, Any]:
    return {
        "filename": f"{book.filename}.{extension}",
        "mime": mime,
        "content": content,
        "chapters": book.stats,
        "total_words": book.total_words,
        **extra,
    }


# ------------------------------------------------------------------ TXT


def write_txt(book: Book, options: dict[str, Any]) -> dict[str, Any]:
    indent = "　　" if book.indent else ""
    blank_line = options.get("blank_line", True)
    separator = "\n\n" if blank_line else "\n"

    def line(block: Block) -> str:
        if block.kind == "break":
            return "　　　　" + block.text
        if block.kind == "heading":
            return f"【{block.text}】"
        if block.kind == "field":
            return f"{block.label}：{block.text}"
        return ("· " if block.kind == "bullet" else indent) + block.text

    parts: list[str] = []
    if options.get("include_title", True):
        parts.append(book.title + (f"\n作者：{book.author}" if book.author else ""))
        if book.intro:
            parts.append("简介：" + book.intro)
    for section in book.sections:
        parts.append(separator.join([section.heading, *(line(block) for block in section.blocks)]))
    text = ("\n\n\n" if blank_line else "\n\n").join(parts).strip() + "\n"
    return packed(book, "txt", "text/plain;charset=utf-8", text)


# ------------------------------------------------------------------ Markdown

_MD_INLINE = re.compile(r"([\\`*_\[\]<>~|])")
_MD_LEADING = re.compile(r"^([#+\-=]|\d+(?=[.)]))")


def _md_text(text: str, *, starts_line: bool = True) -> str:
    text = _MD_INLINE.sub(r"\\\1", text)
    if not starts_line:
        return text
    return _MD_LEADING.sub(lambda m: m[0] + "\\" if m[0].isdigit() else "\\" + m[0], text)


def _md_anchor(heading: str, used: dict[str, int]) -> str:
    """The anchor GitHub, VS Code and Typora derive from a heading."""
    slug = re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
    count = used.get(slug, 0)
    used[slug] = count + 1
    return f"{slug}-{count}" if count else slug


def write_markdown(book: Book, options: dict[str, Any]) -> dict[str, Any]:
    indent = "　　" if book.indent else ""
    lines = [f"# {_md_text(book.title, starts_line=False)}"]
    if book.author:
        lines.append(f"作者：{_md_text(book.author, starts_line=False)}")
    if book.intro:
        lines.append("\n".join(f"> {_md_text(line)}" for line in book.intro.splitlines() if line.strip()))
    if len(book.sections) > 1:
        used: dict[str, int] = {}
        _md_anchor(book.title, used)
        _md_anchor("目录", used)
        contents = []
        for section in book.sections:
            label = _md_text(section.heading, starts_line=False)
            contents.append(f"{'  ' * (section.level - 1)}- [{label}](#{_md_anchor(section.heading, used)})")
            for block in section.blocks:
                if block.kind == "heading":
                    _md_anchor(block.text, used)
        lines += ["## 目录", "\n".join(contents)]
    for section in book.sections:
        lines.append(f"{'#' * (section.level + 1)} {_md_text(section.heading, starts_line=False)}")
        bullets: list[str] = []
        for block in section.blocks:
            text = _md_text(block.text, starts_line=block.kind == "text" and not indent)
            if block.kind in {"field", "bullet"}:
                label = f"**{_md_text(block.label, starts_line=False)}**：" if block.kind == "field" else ""
                bullets.append(f"- {label}{text}")
                continue
            if bullets:
                lines.append("\n".join(bullets))
                bullets = []
            if block.kind == "break":
                lines.append("* * *")
            elif block.kind == "heading":
                lines.append(f"{'#' * min(6, section.level + 2)} {text}")
            else:
                lines.append(indent + text)
        if bullets:
            lines.append("\n".join(bullets))
    return packed(book, "md", "text/markdown;charset=utf-8", "\n\n".join(lines) + "\n")


# ------------------------------------------------------------------ EPUB


def _xhtml(title: str, body: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="zh-CN" xml:lang="zh-CN">\n'
        f"<head><meta charset=\"utf-8\"/><title>{xml_safe(title)}</title>"
        '<link rel="stylesheet" type="text/css" href="style.css"/></head>\n'
        f"<body>{body}</body></html>\n"
    )


EPUB_CSS = """body{font-family:serif;line-height:1.8;margin:0 5%;}
h1{font-size:1.4em;text-align:center;margin:2em 0 1.5em;}
h2{font-size:1.1em;margin:1.5em 0 .6em;}
p{text-indent:2em;margin:0 0 .6em;}
p.plain,p.item{text-indent:0;}
p.break{text-indent:0;text-align:center;margin:1.2em 0;}
.volume h1{margin-top:35%;font-size:1.8em;}
.cover h1{margin-top:30%;font-size:2em;}
.cover p{text-indent:0;text-align:center;color:#555;}"""


def _epub_block(block: Block, indent: bool) -> str:
    text = xml_safe(block.text)
    if block.kind == "heading":
        return f"<h2>{text}</h2>"
    if block.kind == "break":
        return f'<p class="break">{text}</p>'
    if block.kind == "field":
        return f'<p class="item"><b>{xml_safe(block.label)}：</b>{text}</p>'
    if block.kind == "bullet":
        return f'<p class="item">· {text}</p>'
    return f"<p>{text}</p>" if indent else f'<p class="plain">{text}</p>'


def write_epub(book: Book, options: dict[str, Any]) -> dict[str, Any]:
    author = book.author or "佚名"
    book_id = f"urn:uuid:{book.identifier or uuid.uuid4()}"
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)

        def write(name: str, data: str) -> None:
            archive.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)

        write(
            "META-INF/container.xml",
            '<?xml version="1.0" encoding="utf-8"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        )
        write("OEBPS/style.css", EPUB_CSS)
        write(
            "OEBPS/cover.xhtml",
            _xhtml(book.title, f'<section class="cover"><h1>{xml_safe(book.title)}</h1><p>{xml_safe(author)}</p>'
                   + (f"<p>{xml_safe(book.intro)}</p>" if book.intro else "") + "</section>"),
        )
        manifest = ['<item id="css" href="style.css" media-type="text/css"/>',
                    '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
                    '<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>']
        spine = ['<itemref idref="cover"/>']
        nav: list[tuple[str, list[str]]] = []
        for position, section in enumerate(book.sections, start=1):
            body = f"<h1>{xml_safe(section.heading)}</h1>" + "".join(
                _epub_block(block, book.indent) for block in section.blocks
            )
            if not section.blocks:
                body = f'<section class="volume">{body}</section>'
            name = f"chapter-{position:04d}.xhtml"
            write(f"OEBPS/{name}", _xhtml(section.heading, body))
            manifest.append(f'<item id="c{position}" href="{name}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="c{position}"/>')
            link = f'<a href="{name}">{xml_safe(section.heading)}</a>'
            if section.level > 1 and nav:
                nav[-1][1].append(f"<li>{link}</li>")
            else:
                nav.append((link, []))
        items = "".join(
            f"<li>{link}{'<ol>' + ''.join(children) + '</ol>' if children else ''}</li>" for link, children in nav
        )
        write(
            "OEBPS/nav.xhtml",
            _xhtml("目录", f'<nav epub:type="toc" id="toc"><h1>目录</h1><ol>{items}</ol></nav>'),
        )
        write(
            "OEBPS/content.opf",
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" xml:lang="zh-CN">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<dc:identifier id="bookid">{xml_safe(book_id)}</dc:identifier>'
            f"<dc:title>{xml_safe(book.title)}</dc:title><dc:creator>{xml_safe(author)}</dc:creator>"
            f'<dc:language>zh-CN</dc:language><meta property="dcterms:modified">{modified}</meta></metadata>'
            f"<manifest>{''.join(manifest)}</manifest><spine>{''.join(spine)}</spine></package>",
        )
    return packed(book, "epub", "application/epub+zip", buffer.getvalue())


# ------------------------------------------------------------------ registry


def _write_docx(book: Book, options: dict[str, Any]) -> dict[str, Any]:
    return packed(
        book, "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", write_docx(book)
    )


def _write_pdf(book: Book, options: dict[str, Any]) -> dict[str, Any]:
    content, missing = write_pdf(book, "a5" if options.get("page_size") == "a5" else "a4")
    return packed(book, "pdf", "application/pdf", content, missing_characters=missing)


WRITERS: dict[str, Callable[[Book, dict[str, Any]], dict[str, Any]]] = {
    "txt": write_txt, "md": write_markdown, "docx": _write_docx, "pdf": _write_pdf, "epub": write_epub,
}


def export_txt(project: dict[str, Any], options: dict[str, Any] | None = None) -> dict[str, Any]:
    return write_txt(manuscript(project, options), options or {})


def export_epub(project: dict[str, Any], options: dict[str, Any] | None = None) -> dict[str, Any]:
    return write_epub(manuscript(project, {"include_intro": True, **(options or {})}), options or {})


def export_docx(project: dict[str, Any], options: dict[str, Any] | None = None) -> dict[str, Any]:
    return _write_docx(manuscript(project, options), options or {})
