"""导出的书：每种格式都要有书名、目录、章节和缩进，中文排版不能出错。"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from xml.dom import minidom

import pytest
from pypdf import PdfReader

from app.io import export_formats, export_pdf
from app.io.book_document import Block, Book, SCENE_BREAK, Section, chapter_paragraphs, manuscript
from app.io.export_materials import materials

DEMO = json.loads((Path(__file__).resolve().parents[1] / "app" / "demo" / "dukoudeng.json").read_text(encoding="utf-8"))


def _render(fmt: str, book: Book, **options):
    return export_formats.WRITERS[fmt](book, options)


def _two_volumes() -> dict:
    return {
        "id": "b1", "title": "雾港", "premise": "一封信",
        "planning": {"volumes": [
            {"id": "v1", "number": 1, "title": "第一卷 潮起", "chapter_start": 1, "chapter_end": 1},
            {"id": "v2", "number": 2, "title": "潮落", "chapter_start": 2, "chapter_end": 3},
        ]},
        "chapters": [
            {"id": "c1", "title": "雾起", "content": "她来了。\n\n***\n\n天亮了。", "volume_id": "v1"},
            {"id": "c2", "title": "旧信", "content": "她拆开信。", "volume_id": "v2"},
            {"id": "c3", "title": "渡口", "content": "船走了。"},
        ],
    }


def _pdf_text(content: bytes) -> list[str]:
    return [page.extract_text() for page in PdfReader(io.BytesIO(content)).pages]


def test_scene_breaks_survive_markdown_stripping():
    assert chapter_paragraphs("甲\n\n***\n乙\n---\n丙\n＊ ＊ ＊\n——他说") == [
        "甲", SCENE_BREAK, "乙", SCENE_BREAK, "丙", SCENE_BREAK, "——他说"
    ]


def test_volumes_become_the_upper_level_only_when_there_are_two():
    book = manuscript(_two_volumes())
    assert [(item.level, item.heading) for item in book.sections] == [
        (1, "第一卷 潮起"), (2, "第一章 雾起"), (1, "第二卷 潮落"), (2, "第二章 旧信"), (2, "第三章 渡口")
    ]
    one = manuscript(_two_volumes(), {"start": 2, "end": 3})
    assert [item.level for item in one.sections] == [1, 1] and one.filename == "雾港-第2至3章"
    assert manuscript(_two_volumes(), {"start": 1, "end": 1}).filename == "雾港-第一章 雾起"


def test_markdown_has_contents_that_link_to_the_headings():
    text = _render("md", manuscript(_two_volumes(), {"include_intro": True, "author": "作者"}))["content"]
    assert text.startswith("# 雾港\n\n作者：作者\n\n> 一封信\n\n## 目录\n\n- [第一卷 潮起](#第一卷-潮起)\n  - [第一章 雾起](#第一章-雾起)")
    assert "### 第一章 雾起\n\n　　她来了。\n\n* * *\n\n　　天亮了。" in text


def test_markdown_escapes_what_the_author_typed():
    book = Book("书", sections=[Section("一", 1, [Block("text", "# 不是标题 [x] 3*4*5"), Block("text", "1. 他说")])], indent=False)
    text = _render("md", book)["content"]
    assert "\\# 不是标题 \\[x\\] 3\\*4\\*5" in text and "1\\. 他说" in text


def test_docx_has_a_filled_in_contents_field_and_indented_body():
    content = _render("docx", manuscript(_two_volumes(), {"author": "作者"}))["content"]
    archive = zipfile.ZipFile(io.BytesIO(content))
    for name in archive.namelist():
        minidom.parseString(archive.read(name))
    document = archive.read("word/document.xml").decode()
    styles = archive.read("word/styles.xml").decode()
    assert "TOC \\o" in document and document.count('fldCharType="begin"') == document.count('fldCharType="end"') == 1
    assert document.count("<w:hyperlink ") == 5 == document.count("<w:bookmarkStart ")
    assert document.count('w:val="Heading1"') == 2 and document.count('w:val="Heading2"') == 3
    assert 'w:firstLineChars="200"' in styles and "PAGE" in archive.read("word/footer1.xml").decode()
    assert "updateFields" not in archive.read("word/settings.xml").decode()  # Word would ask on open


def test_pdf_has_cover_contents_bookmarks_and_embedded_fonts():
    result = _render("pdf", manuscript(_two_volumes(), {"author": "作者"}))
    reader = PdfReader(io.BytesIO(result["content"]))
    pages = _pdf_text(result["content"])
    assert result["missing_characters"] == [] and reader.metadata.title == "雾港"
    assert "雾港" in pages[0] and "作者" in pages[0]
    assert "目录" in pages[1] and "第二章 旧信" in pages[1]
    assert len(reader.pages[1]["/Annots"]) == 5
    number = next(i for i, text in enumerate(pages[2:], 3) if "她拆开信。" in text)
    assert reader.get_destination_page_number(reader.outline[-1][0]) + 1 == number
    fonts = {
        str(font.get_object()["/BaseFont"]).split("+")[-1]
        for page in reader.pages for font in page["/Resources"]["/Font"].values()
        if "/FontDescriptor" in font.get_object()
    }
    assert fonts == {"InkForgeSong-Regular", "InkForgeSong-SemiBold"}


def test_pdf_lines_fill_the_measure_and_obey_line_breaking_rules():
    fonts = export_pdf.Fonts()
    text = "".join(str(item["content"]) for item in DEMO["chapters"]).replace("\n", "") + "“hello-world”，2026年——……"
    size, measure = 12, 432
    lines = export_pdf.break_lines(fonts.units(text, size), measure, size, first=24)
    assert "".join(unit.text for line in lines for unit in line.units).replace(" ", "") == text.replace(" ", "")
    for index, line in enumerate(lines):
        first, last = line.units[0].text, line.units[-1].text
        assert index == 0 or first[0] not in export_pdf._CLOSERS
        assert last[-1] not in export_pdf._OPENERS
        glyphs = sum(len(unit.text) for unit in line.units)
        width = line.x + sum(unit.width for unit in line.units) + line.spacing * (glyphs - 1)
        assert width <= measure + size / 2 + 0.1
        if index < len(lines) - 1:
            assert width >= measure - size / 2 - 0.1 and -0.4 < line.spacing < size * 0.35


def test_long_words_and_closing_mark_runs_never_hang_the_layout():
    fonts = export_pdf.Fonts()
    for text in ("https://example.com/" + "a" * 400, "。" * 200, "“" * 200, "……" * 60, " " * 90 + "字"):
        lines = export_pdf.break_lines(fonts.units(text, 12, limit=400), 432, 12)
        assert "".join(unit.text for line in lines for unit in line.units).strip() == text.strip()


def test_characters_nobody_can_draw_are_reported(monkeypatch):
    monkeypatch.setattr(export_pdf, "_system_fonts", lambda: [])
    project = {"title": "书", "chapters": [{"title": "一", "content": "𠮷走了。"}]}
    assert _render("pdf", manuscript(project))["missing_characters"] == ["𠮷"]


@pytest.mark.parametrize("fmt", sorted(export_formats.WRITERS))
def test_materials_export_to_every_format_without_secrets(fmt):
    project = {**DEMO, "characters": [*DEMO["characters"], {"name": "甲", "secrets": "sk-" + "a" * 30}]}
    result = _render(fmt, materials(project), page_size="a5")
    assert result["filename"] == f"渡口灯-设定资料.{fmt}" and result["total_words"] > 1000
    if fmt in {"txt", "md"}:
        assert "沈砚秋" in result["content"] and "第三人称限知" in result["content"]
        assert "sk-" not in result["content"] and "（暂无内容）" not in result["content"]
        assert "---\n" not in result["content"]


def test_the_bundled_typeface_covers_the_demo_and_common_names():
    face = export_pdf.Fonts._face(export_pdf.Fonts().regular)
    text = "".join(str(item["content"]) for item in DEMO["chapters"]) + "拃喆镕犇珺翀玥旻"
    assert [char for char in dict.fromkeys(text) if char != "\n" and ord(char) not in face.charToGlyph] == []
