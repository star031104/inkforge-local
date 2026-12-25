"""Two names one character apart are one person to a reader.

A scene needs a clerk and the model calls him 周德贵; two chapters later the
gate officer 周德海 walks in, the culprit the plan has named all along.  The
model that wrote the clerk cannot know, and a critic only shrugs.  Whoever is
new and sounds like somebody who already has a name gets another surname
before the chapter is read by anybody.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.story.cast import cast_names
from app.story.fact_slips import OFFICES, surname_of
from app.story.minor_people import minor_states

# Common enough for any period; the first one nobody in the book has is taken.
FRESH = "冯许曹严魏陶姜范彭鲁苗方袁柳史薛雷罗郝康顾孔谢苏潘葛田邓洪石龚程陆翁段"
_ADDRESS = ("大人", "老爷", "先生", "师傅", "掌柜", "管事", "大哥", "大叔", "大伯", "爷", "公", "某", "头", "兄", "叔", "伯", "婶", "嫂")
_HAN = "\u3400-\u9fff"
# 周德贵说 once may be a chance cut through other words; a name comes back.
OFTEN = 2
# Brothers share a character on purpose, and so do 大娘 and 四娘 of one house.
_KIN = re.compile(r"兄|弟|哥|姐|姊|妹|叔|侄|堂亲|族|同宗|本家|父|爹|儿子|女儿|孪生")
_ORDER = set("大小老幺一二三四五六七八九十")
_SENTENCE = re.compile(r"[^。！？!?\n]+")


def later_people(project: dict[str, Any], index: int) -> list[str]:
    """People the plan brings in, whom no chapter before ``index + 1`` has shown."""
    planning = project.get("planning", {}) if isinstance(project.get("planning"), dict) else {}
    answers = (planning.get("master") or {}).get("mystery_answers", [])
    written = "\n".join(str(chapter.get("content", "")) for chapter in project.get("chapters", [])[:index])
    names = [
        str(person.get("name", "")).strip()
        for answer in (answers if isinstance(answers, list) else []) if isinstance(answer, dict)
        for person in answer.get("newcomers") or [] if isinstance(person, dict)
    ]
    return [name for name in dict.fromkeys(names) if name and name not in written]


def render_later_people(project: dict[str, Any], index: int) -> str:
    names = later_people(project, index)
    return f"；后面才出场、起名也要避开的：{'、'.join(names)}" if names else ""


def names_taken(project: dict[str, Any], index: int) -> set[str]:
    """Everybody who has a name before chapter ``index + 1`` is written, or is going to get one."""
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    return cast_names(project) | set(minor_states(memory, index + 1)) | set(later_people(project, index))


def look_alikes(text: str, taken: Iterable[str], often: int = OFTEN) -> dict[str, str]:
    """``{new name: the known name it is mistaken for}`` for full names one character apart."""
    known = set(taken)
    found: dict[str, str] = {}
    for name in sorted(known):
        surname = surname_of(name)
        if not surname or len(name) - len(surname) != 2:
            continue
        first, second = name[-2:]
        for pattern, times in (
            (rf"{surname}{first}[{_HAN}]", often),
            # 周…海 also stands in 周围海面: only a word that keeps coming back is a name.
            (rf"{surname}[{_HAN}]{second}", often + 1),
        ):
            for other in sorted(set(re.findall(pattern, text)) - known):
                if text.count(other) >= times and not _related(text, other, name):
                    found.setdefault(other, name)
    return found


def _related(text: str, other: str, name: str) -> bool:
    if {other[-2], name[-2]} <= _ORDER:
        return True
    return any(other in line[0] and _KIN.search(line[0]) for line in _SENTENCE.finditer(text))


def _fresh_surname(name: str, taken: Iterable[str]) -> str:
    used = {surname_of(other) for other in taken}
    start = sum(map(ord, name)) % len(FRESH)
    return next((char for char in FRESH[start:] + FRESH[:start] if char not in used), "")


def keep_apart(project: dict[str, Any], index: int, text: str) -> tuple[str, list[tuple[str, str, str]]]:
    """``text`` with new look-alikes renamed, and ``(old, new, sounded like)`` for each."""
    taken = names_taken(project, index)
    changes = []
    for old, like in look_alikes(text, taken).items():
        surname = surname_of(like)
        fresh = _fresh_surname(old, {*taken, *(new for _old, new, _like in changes)})
        if not fresh:
            continue
        offices = [office for office in OFFICES if f"{office}{old}" in text or f"{old}{office}" in text]
        text = text.replace(old, fresh + old[len(surname):])
        # 周主事 and 老周 are the clerk as well, unless the other 周 is in the room.
        calls = [surname + title for title in ((*OFFICES, *_ADDRESS) if like not in text else offices)]
        for call in calls:
            text = text.replace(call, fresh + call[len(surname):])
        if like not in text:
            text = re.sub(rf"(?<=[老小]){surname}(?![{_HAN}]{{0,2}}(?:围|边))", fresh, text)
        changes.append((old, fresh + old[len(surname):], like))
    return text, changes
