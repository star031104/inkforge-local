"""A length of time in the words of somebody who has neither minutes nor hours.

He was 二十分钟 late, six years ago and in another world; the headwoman he tells
it to lives by 时辰 and 刻.  Asked to put it her way, the model made 一支香烧到一半
of it, which is half as much again, or left it as it was.  What can be reckoned
is reckoned here, by the measures of the book.
"""
from __future__ import annotations

import re

from app.story.clock import _LENGTH, _length, in_hours
from app.story.day_count import han_number, read_number

_N = r"[零〇一二两三四五六七八九十百\d]{1,5}"
MODERN = re.compile(
    rf"(?:(?P<count>{_N})(?P<some>多|来|几)?个?(?P<half>半)?|(?P<only>半)个?|几)(?P<unit>分钟|小时|钟头|秒钟?)"
)
_MINUTES = {"分": 1.0, "小": 60.0, "钟": 60.0, "秒": 1 / 60}
QUARTER = 15
# 一支线香燃半个时辰，合四刻: the measure people of such a book hold up against a while.
_STICK = re.compile(r"一(?P<what>[支炷根]线?香)[^；。，]{0,4}(?:燃|烧|点)(?P<long>[^；。]{1,16})")
_SHARES = ((1 / 4, "四分之一"), (1 / 3, "三分之一"), (1 / 2, "一半"), (2 / 3, "三分之二"), (3 / 4, "四分之三"))
NEAR = 0.12


def _minutes(match: re.Match[str]) -> float:
    if not (match["count"] or match["only"]):
        return 0
    count = (read_number(match["count"]) if match["count"] else 0) + (0.5 if match["half"] or match["only"] else 0)
    return count * _MINUTES[match["unit"][0]]


def _quarters(minutes: float) -> str:
    """1.3 quarters as 一刻多, 1.8 as 快两刻."""
    whole, part = divmod(minutes / QUARTER, 1)
    if whole + part < 0.3:
        return "一会儿工夫"
    if whole + part < 1 - NEAR:
        return "不到一刻"
    if part >= 0.7:
        whole, part, almost = whole + 1, 0.0, "快" if part < 1 - NEAR else ""
    else:
        almost = ""
    count = int(whole)
    if count % 8 == 4 and count > 4:
        said = f"{han_number(count // 8)}个半时辰".replace("二个", "两个")
    else:
        said = in_hours(count) or f"{'两' if count == 2 else han_number(count)}刻"
    return f"{almost}{said}{'多' if part > NEAR and said.endswith('刻') else ''}"


def _of_a_stick(minutes: float, table: str) -> str:
    """二十分钟 as a third of a stick that burns for half a 时辰."""
    stick = _STICK.search(table)
    length = _LENGTH.search(stick["long"]) if stick else None
    if stick is None or length is None:
        return ""
    share = minutes * 2 / sum(_length(length))
    found = next((said for much, said in _SHARES if abs(share - much) <= NEAR * much), "")
    return f"一{stick['what']}烧掉{found}的工夫" if found else ""


def in_old_words(said: str, table: str = "") -> list[str]:
    """What 二十分钟 is called there, the plain word first; nothing for 几分钟."""
    match = MODERN.search(said)
    minutes = _minutes(match) if match else 0
    return [word for word in (_quarters(minutes), _of_a_stick(minutes, table)) if word] if minutes else []


def conversions(text: str, table: str, limit: int = 3) -> str:
    """One line for every modern length in ``text``: 二十分钟＝一刻多（一支线香烧掉三分之一的工夫）."""
    said = dict.fromkeys(match[0] for match in MODERN.finditer(text))
    lines = [f"{word}＝{called[0]}" + (f"（{called[1]}）" if len(called) > 1 else "") for word in said if (called := in_old_words(word, table))]
    return "；".join(lines[:limit])
