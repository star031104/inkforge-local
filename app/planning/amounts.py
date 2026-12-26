"""Sums a plan pays out without ever having earned them.

四十贯 are due in chapter fifteen and every chapter up to there says how much
is still missing; the last one pays all of it out of a day's wages.  No single
line is wrong, so the program adds up what the chapters before bring in and
asks the reader of the plan about the rest.
"""
from __future__ import annotations

import re

from app.story.day_count import read_number

_NUMBER = r"\d{1,6}|[一二两三四五六七八九十百千万零廿卅]{1,7}"
_AMOUNT = re.compile(rf"(?P<count>{_NUMBER})\s*(?P<unit>贯|两银|两黄金|吊|文钱|元|块钱|石粮|石米|石)")
_PAID = re.compile(r"还清|还上|还完|凑齐|凑足|凑够|凑成|付清|付足|交清|交足|交齐|缴清|缴足|收齐|补齐|补足|筹齐|筹足|筹够|攒齐|攒够|赎回|赎出|两清")
# 还差二十三贯 is what is missing, not what came in.
_MISSING = re.compile(r"(?:差|欠|缺|短|少|亏|不足|不够|花掉|花了|输了|付了|扣了|扣下)[了着]?$")
_CLAUSE = re.compile(r"[^，。；！？\n]+")


def amounts(text: str) -> list[tuple[int, str, str]]:
    """``(number, unit, as written)`` of every sum of money or grain in ``text`` that is not said to be missing."""
    return [
        (count, match["unit"][:1], match[0]) for match in _AMOUNT.finditer(text)
        if (count := read_number(match["count"])) and not _MISSING.search(text[: match.start()])
    ]


def unearned(chapters: dict[int, str], limit: int = 2) -> list[str]:
    """Chapters that pay a sum the chapters before them do not add up to."""
    doubts: list[str] = []
    seen: set[tuple[int, str]] = set()
    # Each sum once, where it is first named: 十七贯 in three chapters is one income.
    came_in: dict[tuple[int, str], str] = {}
    for number, text in sorted(chapters.items()):
        for clause in _CLAUSE.findall(text):
            paid = _PAID.search(clause)
            for count, unit, said in amounts(clause) if paid and came_in else []:
                earned = {value: where for (value, kind), where in came_in.items() if kind == unit and value != count}
                if (count, unit) in seen or sum(earned) >= count:
                    continue
                seen.add((count, unit))
                doubts.append(
                    f"第 {number} 章要{paid[0]}{said}；前面各章写明的进账：{'、'.join(earned.values()) or '一笔也没有'}。"
                    "加起来不够，就在前面合适的章里写明从哪里来、每次得了多少，或者把这一章改成交不齐时怎么办"
                )
        for count, unit, said in amounts(text):
            came_in.setdefault((count, unit), f"第{number}章{said}")
    return doubts[:limit]
