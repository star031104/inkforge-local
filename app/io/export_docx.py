"""Word (DOCX) writer: cover, contents, headings, indented body, page numbers.

Standard library only.  The contents list is a real Word field that is already
filled in with links, so nothing asks to be updated when the file opens.
"""
from __future__ import annotations

import io
import zipfile

from app.io.book_document import Block, Book, xml_safe

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_OFFICE = "application/vnd.openxmlformats-officedocument.wordprocessingml"
_RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _run(text: str, props: str = "") -> str:
    # The hint keeps “ ” … — in the Chinese typeface; Word would otherwise draw them narrow.
    return f'<w:r><w:rPr><w:rFonts w:hint="eastAsia"/>{props}</w:rPr><w:t xml:space="preserve">{xml_safe(text)}</w:t></w:r>'


def _paragraph(style: str, content: str, props: str = "") -> str:
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/>{props}</w:pPr>{content}</w:p>'


def _field_char(kind: str) -> str:
    return f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>'


def _instruction(text: str) -> str:
    return f'<w:r><w:instrText xml:space="preserve"> {text} </w:instrText></w:r>'


def _style(style_id: str, name: str, paragraph: str = "", run: str = "", based_on: str = "Normal", extra: str = "") -> str:
    return (
        f'<w:style w:type="paragraph" w:styleId="{style_id}"><w:name w:val="{name}"/>'
        f'<w:basedOn w:val="{based_on}"/>{extra}'
        f"<w:pPr>{paragraph}</w:pPr><w:rPr>{run}</w:rPr></w:style>"
    )


def _heading_style(level: int, size: int, before: int, after: int, center: bool) -> str:
    return _style(
        f"Heading{level}", f"heading {level}",
        f'<w:keepNext/><w:keepLines/><w:spacing w:before="{before}" w:after="{after}"/>'
        f'{"<w:jc w:val=" + chr(34) + "center" + chr(34) + "/>" if center else ""}<w:outlineLvl w:val="{level - 1}"/>',
        f'<w:b/><w:sz w:val="{size}"/>',
        extra='<w:next w:val="NovelBody"/><w:qFormat/>',
    )


def _styles(indent: bool) -> str:
    first_line = '<w:ind w:firstLineChars="200" w:firstLine="480"/>' if indent else ""
    return (
        f"{_HEAD}<w:styles {_W}>"
        '<w:docDefaults><w:rPrDefault><w:rPr>'
        '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="宋体" w:cs="Times New Roman"/>'
        '<w:sz w:val="24"/><w:lang w:val="en-US" w:eastAsia="zh-CN"/></w:rPr></w:rPrDefault>'
        '<w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="400" w:lineRule="atLeast"/></w:pPr></w:pPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
        + _style("NovelBody", "小说正文", f'<w:spacing w:after="60"/>{first_line}<w:jc w:val="both"/>', extra="<w:qFormat/>")
        + _style("SceneBreak", "场景分隔", '<w:spacing w:before="200" w:after="200"/><w:jc w:val="center"/>')
        + _style("ListItem", "资料条目", '<w:spacing w:after="60"/><w:ind w:left="240" w:hanging="240"/>')
        + _style("Title", "Title", '<w:spacing w:before="4200" w:after="480"/><w:jc w:val="center"/>', '<w:b/><w:sz w:val="56"/>')
        + _style("Author", "作者", '<w:spacing w:after="900"/><w:jc w:val="center"/>', '<w:sz w:val="28"/>')
        + _style("Intro", "简介", f"{first_line}", '<w:color w:val="555555"/>')
        + _style("TOCHeading", "TOC Heading", '<w:spacing w:before="480" w:after="360"/><w:jc w:val="center"/>', '<w:b/><w:sz w:val="32"/>')
        + _style("TOC1", "toc 1", '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9026"/></w:tabs><w:spacing w:after="60"/>')
        + _style("TOC2", "toc 2", '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9026"/></w:tabs><w:spacing w:after="60"/><w:ind w:left="480"/>')
        + _heading_style(1, 32, 480, 360, True)
        + _heading_style(2, 30, 480, 360, True)
        + _heading_style(3, 26, 240, 120, False)
        + _style("Header", "header", '<w:jc w:val="center"/>', '<w:color w:val="777777"/><w:sz w:val="18"/>')
        + _style("Footer", "footer", '<w:jc w:val="center"/>', '<w:color w:val="777777"/><w:sz w:val="18"/>')
        + "</w:styles>"
    )


def _block(block: Block) -> str:
    if block.kind == "break":
        return _paragraph("SceneBreak", _run(block.text))
    if block.kind == "heading":
        return _paragraph("Heading3", _run(block.text))
    if block.kind == "field":
        return _paragraph("ListItem", _run(f"{block.label}：", "<w:b/>") + _run(block.text))
    if block.kind == "bullet":
        return _paragraph("ListItem", _run(f"· {block.text}"))
    return _paragraph("NovelBody", _run(block.text))


def _contents(book: Book) -> str:
    rows = [_paragraph("TOCHeading", _run("目录"), "<w:pageBreakBefore/>")]
    last = len(book.sections)
    for number, section in enumerate(book.sections, start=1):
        link = f'<w:hyperlink w:anchor="_Toc{number:06d}" w:history="1">{_run(section.heading)}</w:hyperlink>'
        if number == 1:
            link = _field_char("begin") + _instruction('TOC \\o "1-2" \\h \\z \\u') + _field_char("separate") + link
        if number == last:
            link += _field_char("end")
        rows.append(_paragraph(f"TOC{section.level}", link))
    return "".join(rows)


def write_docx(book: Book) -> bytes:
    body = [_paragraph("Title", _run(book.title))]
    if book.author:
        body.append(_paragraph("Author", _run(book.author)))
    body.extend(_paragraph("Intro", _run(line.strip())) for line in book.intro.splitlines() if line.strip())
    if len(book.sections) > 1:
        body.append(_contents(book))
    for number, section in enumerate(book.sections, start=1):
        bookmark = f'<w:bookmarkStart w:id="{number}" w:name="_Toc{number:06d}"/>'
        body.append(_paragraph(
            f"Heading{section.level}",
            f'{bookmark}{_run(section.heading)}<w:bookmarkEnd w:id="{number}"/>',
            "" if book.flowing and section.level > 1 else "<w:pageBreakBefore/>",
        ))
        body.extend(_block(block) for block in section.blocks)
    document = (
        f"{_HEAD}<w:document {_W} {_R}><w:body>{''.join(body)}"
        '<w:sectPr><w:headerReference w:type="default" r:id="rId2"/><w:footerReference w:type="default" r:id="rId3"/>'
        '<w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="850" w:footer="850" w:gutter="0"/>'
        "<w:titlePg/></w:sectPr></w:body></w:document>"
    )
    footer = _field_char("begin") + _instruction("PAGE") + _field_char("separate") + _run("1") + _field_char("end")
    parts = {
        "[Content_Types].xml": (
            f'{_HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/word/document.xml" ContentType="{_OFFICE}.document.main+xml"/>'
            f'<Override PartName="/word/styles.xml" ContentType="{_OFFICE}.styles+xml"/>'
            f'<Override PartName="/word/settings.xml" ContentType="{_OFFICE}.settings+xml"/>'
            f'<Override PartName="/word/header1.xml" ContentType="{_OFFICE}.header+xml"/>'
            f'<Override PartName="/word/footer1.xml" ContentType="{_OFFICE}.footer+xml"/>'
            '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            f'{_HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{_RELS}/officeDocument" Target="word/document.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            "</Relationships>"
        ),
        "word/_rels/document.xml.rels": (
            f'{_HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{_RELS}/styles" Target="styles.xml"/>'
            f'<Relationship Id="rId2" Type="{_RELS}/header" Target="header1.xml"/>'
            f'<Relationship Id="rId3" Type="{_RELS}/footer" Target="footer1.xml"/>'
            f'<Relationship Id="rId4" Type="{_RELS}/settings" Target="settings.xml"/></Relationships>'
        ),
        "docProps/core.xml": (
            f'{_HEAD}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f"<dc:title>{xml_safe(book.title)}</dc:title><dc:creator>{xml_safe(book.author)}</dc:creator></cp:coreProperties>"
        ),
        "word/document.xml": document,
        "word/styles.xml": _styles(book.indent),
        "word/settings.xml": (
            f'{_HEAD}<w:settings {_W}><w:characterSpacingControl w:val="compressPunctuation"/><w:compat>'
            '<w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/>'
            "</w:compat></w:settings>"
        ),
        "word/header1.xml": f'{_HEAD}<w:hdr {_W}>{_paragraph("Header", _run(book.title))}</w:hdr>',
        "word/footer1.xml": f'{_HEAD}<w:ftr {_W}>{_paragraph("Footer", footer)}</w:ftr>',
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return buffer.getvalue()
