"""Sums a plan pays out without ever having earned them.

四十贯 are due in chapter fifteen and every chapter up to there says how much
is still missing; the last one pays all of it out of a day's wages.  No single
line is wrong, so the program adds up what the chapters before bring in and
asks the reader of the plan about the rest.
"""
from __future__ import annotations

import re

from app.planning.planned_days import undated
from app.story.day_count import read_number

_NUMBER = r"\d{1,6}|[一二两三四五六七八九十百千万零廿卅]{1,7}"
_AMOUNT = re.compile(rf"(?P<count>{_NUMBER})\s*(?P<unit>贯|两银|两黄金|吊|文钱|元|块钱|石粮|石米|石)")
_PAID = re.compile(r"还清|还上|还完|凑齐|凑足|凑够|凑成|付清|付足|交清|交足|交齐|缴清|缴足|收齐|补齐|补足|筹齐|筹足|筹够|攒齐|攒够|赎回|赎出|两清")
# 还差二十三贯 is what is missing, not what came in.
_MISSING = re.compile(r"(?:差|欠|缺|短|少|亏|不足|不够|花掉|花了|输了|付了|扣了|扣下)[了着]?$")
_CLAUSE = re.compile(r"[^，。；！？\n]+")
# 三名, 六十二户, 十刻: a number of these comes from the book, or somebody has made it up.  One and two of a thing are only things,
# and 三两句 is no weight of silver.
FIGURE = re.compile(r"(?:[零〇三四五六七八九十百千万\d][零〇一二两三四五六七八九十百千万\d]*)(?:多|来|几)?(?:年|岁|个月|日|天|夜|人|名|户|条|张|页|册|本|贯|文|两(?![句个下步口声天日人])|钱|刻|尺|丈|里|步|级|车|船|桶|袋)")


def figures(text: str) -> list[str]:
    """Every number of something in ``text``.  八月十一两回实测 is a day and two times; a scene was lost for its 十一两."""
    return FIGURE.findall(undated(text))


def amounts(text: str) -> list[tuple[int, str, str]]:
    """``(number, unit, as written)`` of every sum of money or grain in ``text`` that is not said to be missing."""
    return [
        (count, match["unit"][:1], match[0]) for match in _AMOUNT.finditer(text)
        if (count := read_number(match["count"])) and not _MISSING.search(text[: match.start()])
    ]


def unearned(chapters: dict[int, str], limit: int = 2) -> list[str]:
    """Sums that are paid although all the chapters together do not bring them in."""
    paid: dict[tuple[int, str], list[tuple[int, str]]] = {}
    # Each sum once, where it is first named: 十七贯 in three chapters is one income.
    came_in: dict[tuple[int, str], tuple[int, str]] = {}
    for number, text in sorted(chapters.items()):
        for clause in _CLAUSE.findall(text):
            for count, unit, said in amounts(clause) if _PAID.search(clause) else []:
                paid.setdefault((count, unit), []).append((number, said))
        for count, unit, said in amounts(text):
            came_in.setdefault((count, unit), (number, said))
    doubts = []
    for (count, unit), places in paid.items():
        last, said = places[-1]
        earned = {value: row for (value, kind), row in came_in.items() if kind == unit and value != count and row[0] <= last}
        if last == min(chapters) or sum(earned) >= count:
            continue
        doubts.append(
            f"第 {'、'.join(str(number) for number in dict.fromkeys(place[0] for place in places))} 章写到还清、凑齐{said}，"
            f"到那时各章写明的进账：{'、'.join(f'第{number}章{written}' for number, written in earned.values()) or '一笔也没有'}。"
            "加起来不够，就在交的那一章前面写明从哪里来、每次得了多少，或者改成交不齐时怎么办"
        )
    return doubts[:limit]
