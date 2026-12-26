"""The hour in which the lead finds himself in the life of somebody else.

Such a book is opened for this hour, and a plan is the first to lose it.  The
first chapter of one began with a clerk scolding 宋九 for his crooked writing;
that he had been somebody else until that morning stood in half a line of the
second.  Whether the book begins with it is not for the plan to say, it stands
in what the author wrote, and so it is read there.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.cast import names_of
from app.story.core_facts import authors_words
from app.story.lead_names import former_name, lead_of

WAKES = re.compile(r"醒来|醒过来|醒了|惊醒|睁开眼|睁眼|穿越|穿到|重生|附身|夺舍|回过神")
_BECOMES = r"成了|成为|变成|穿成|附在|附身|占了|用着"
_COUNT = r"第?[零一二两三四五六七八九十百半几数\d]+多?个?(?:天|日|旬|月|年|载)"
# 来潮房已经三个月, 三年前醒来, 穿越后第二年: it lies behind him when the book begins.
_LONG_SINCE = re.compile(
    rf"(?:已经?|来了|过了|混了|待了|呆了|当了|做了|活了|住了|熬了){_COUNT}|已[^，。；！？\n]{{0,6}}{_COUNT}"
    rf"|{_COUNT}(?:以|之)?前[^，。；！？\n]{{0,6}}(?:醒|穿|重生|附|成了|来到)"
    rf"|(?:穿越|醒来|重生|过来|来到)[^，。；！？\n]{{0,8}}(?:(?:以|之)?后[^，。；！？\n]{{0,3}}{_COUNT}|{_COUNT}(?:以|之)?后)"
)
_SENTENCES = re.compile(r"[^。！？!?\n]+")
_LABEL = re.compile(r"^(?:【[^】]*】|[\s\d.、]+)+")
LINE_CHARS = 90


def long_since(text: Any) -> bool:
    """Whether a text says that he has been there for a while."""
    return bool(_LONG_SINCE.search(str(text or "")))


def crossing(project: dict[str, Any]) -> dict[str, str] | None:
    """``{"lead", "name", "line"}``: who, into whose life, and the author's sentence for it.

    ``None`` for a lead who has always been himself, and for one who has been
    there for a while when the book begins.
    """
    name = former_name(project)
    if not name:
        return None
    became = re.compile(rf"(?:{_BECOMES})[^。；！？\n]{{0,24}}{re.escape(name)}")
    for sentence in _SENTENCES.findall(authors_words(project)):
        if name in sentence and (WAKES.search(sentence) or became.search(sentence)):
            line = _LABEL.sub("", sentence).strip(" ，；")
            return None if long_since(line) else {"lead": names_of(lead_of(project))[0], "name": name, "line": line[:LINE_CHARS]}
    return None


def begins_with_it(project: dict[str, Any], texts: list[str]) -> dict[str, str] | None:
    """The same, unless the plan of the first chapter says that it lies behind him."""
    found = crossing(project)
    return None if found and any(long_since(text) for text in texts) else found


def waking(row: dict[str, Any]) -> bool:
    """Whether a planned chapter shows him coming to."""
    return any(WAKES.search(str(row.get(key, "") or "")) for key in ("scene", "event"))
