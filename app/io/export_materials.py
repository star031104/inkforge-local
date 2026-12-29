"""规划、人物、世界书和线索，整理成一份可以导出的设定资料。

The GitHub backup already renders these records as Markdown; this turns the
same pages into a :class:`Book` so they export to every format.
"""
from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from app.io.book_document import Block, Book, Section, book_title, clean_text, count_words, safe_filename
from app.io.github_backup_layout import material_files

PARTS = (("00-设定/", "设定"), ("03-规划/", "规划"), ("02-人物卡/", "人物"), ("01-世界书/", "世界书"), ("05-记忆与线索/", "记忆与线索"))
# Settings the project stores as codes, in the words the interface uses.
_CODES = {
    "篇幅模式": {"long": "长篇/连载", "short": "短篇/中短篇"},
    "视角": {"auto": "从原文识别", "first": "第一人称", "third_limited": "第三人称限知", "omniscient": "全知视角"},
    "时态": {"auto": "从原文识别", "past": "过去/叙事时", "present": "现在时"},
    "状态": {"planned": "已规划", "written": "已写", "completed": "已完成"},
}
_FIELD = re.compile(r"^- \*\*(.+?)\*\*：(.*)$")
_HEADING = re.compile(r"^(#{1,6}) (.+)$")


def _blocks(markdown: str) -> tuple[str, list[Block]]:
    """Read back the small Markdown dialect ``github_backup_layout`` writes."""
    body = re.sub(r"\A---\n.*?\n---\n+", "", markdown, flags=re.S)
    title, blocks = "", []
    for raw in body.split("\n"):
        line = raw.strip()
        if not line or line == "（暂无内容）":
            continue
        if heading := _HEADING.match(line):
            if not title and len(heading[1]) == 1:
                title = heading[2]
            else:
                blocks.append(Block("heading", heading[2]))
        elif pair := _FIELD.match(line):
            blocks.append(Block("field", _CODES.get(pair[1], {}).get(pair[2], pair[2]), pair[1]))
        elif line.startswith("- "):
            blocks.append(Block("bullet", line[2:].strip()))
        else:
            blocks.append(Block("text", line.replace("**", "")))
    return title, blocks


def materials(project: dict[str, Any], options: dict[str, Any] | None = None) -> Book:
    options = options or {}
    files = material_files(deepcopy(project))
    title = book_title(project)
    book = Book(
        title=f"{title} · 设定资料", author=clean_text(options.get("author")).strip(),
        filename=safe_filename(f"{title}-设定资料"), indent=False, flowing=True,
    )
    for prefix, label in PARTS:
        pages = []
        for path, data in files.items():
            if path.startswith(prefix):
                heading, blocks = _blocks(clean_text(data.decode("utf-8", "replace")))
                if blocks:
                    pages.append(Section(heading, 2, blocks))
        if pages:
            book.sections += [Section(label), *pages]
            words = sum(count_words(block.label + block.text) for page in pages for block in page.blocks)
            book.stats.append({"number": len(book.stats) + 1, "title": label, "words": words})
    if not book.sections:
        raise ValueError("这部作品还没有可导出的设定资料")
    return book
