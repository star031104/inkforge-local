"""The chapters the reader has just finished, word for word.

Whoever went on with the book saw the closing lines of the chapter before, a
summary of the last five and a handful of single records.  That is enough to
contradict nothing and too little to sound like the same book: how the people
stand with each other, which words are still in the air and which gesture has
been used up stands only in the pages themselves.
"""
from __future__ import annotations

import re
from typing import Any

NEAR_TITLE = "刚写完的章节原文（读者刚读完）"
NEAR_CHAPTERS, NEAR_CHARS = 2, 9000
# A smaller window holds the rules, the cards and the chapter itself, and no two chapters more.
ROOMY = 40000
# So many characters in a row are no turn of speech any more, they are the same sentence.
COPIED, MOST_COPIED = 12, 12
_MARKS = re.compile(r"[^\u4e00-\u9fffA-Za-z0-9]+")


def near_chapters(project: dict[str, Any], index: int) -> list[int]:
    """Numbers of the written chapters right before ``index``, oldest first, as many as fit."""
    if int(project.get("settings", {}).get("context_budget", 0) or 0) < ROOMY:
        return []
    chapters = project.get("chapters", [])
    found: list[int] = []
    size = 0
    for place in range(min(index, len(chapters)) - 1, max(-1, index - NEAR_CHAPTERS - 1), -1):
        text = str(chapters[place].get("content", "") or "").strip()
        size += len(text)
        if not text or (found and size > NEAR_CHARS):
            break
        found.insert(0, place + 1)
    return found


def _whole_paragraphs(text: str) -> str:
    """The end of a chapter too long to show, from the start of a paragraph."""
    if len(text) <= NEAR_CHARS:
        return text
    tail = text[-NEAR_CHARS:]
    return tail[tail.find("\n") + 1:].strip() or tail


def render_near(project: dict[str, Any], index: int) -> str:
    """``第3章《…》`` and its text, for every chapter of ``near_chapters``; ``""`` for none."""
    chapters = project.get("chapters", [])
    return "\n\n".join(
        f"第{number}章《{chapters[number - 1].get('title', '')}》\n{_whole_paragraphs(str(chapters[number - 1]['content']).strip())}"
        for number in near_chapters(project, index)
    )


def copied_from(near: str, draft: str) -> list[str]:
    """Runs of ``COPIED`` characters and more that a draft shares with the text before it, the longest first.

    摸到灯架东头，把红灯挂上去。灯晃了两晃，稳了 is a fine sentence, and stood in the
    chapter before: with two chapters in front of him the writer borrows.
    """
    old, new = _MARKS.sub("", near), _MARKS.sub("", draft)
    seen = {old[start:start + COPIED] for start in range(len(old) - COPIED + 1)}
    runs: list[str] = []
    start = 0
    while start <= len(new) - COPIED:
        end = start + COPIED
        if new[start:end] not in seen:
            start += 1
            continue
        while end < len(new) and new[end - COPIED + 1:end + 1] in seen:
            end += 1
        runs.append(new[start:end])
        start = end
    return sorted(dict.fromkeys(runs), key=len, reverse=True)[:MOST_COPIED]
