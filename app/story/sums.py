"""What a debt comes to in days of work, and how many days there are to pay it.

Forty strings of cash at eighty coins a day are five hundred days.  Every plan
of the book had them paid back in fifty-seven, out of wages, and nobody asked
where the money came from, since nobody had done the sum.  The author names
the debt and the day it falls due, the table of measures says what a day's
work brings; the program puts the three side by side for whoever plans.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from fractions import Fraction
from typing import Any

from app.story.calendar import days_between
from app.story.day_count import read_number

_N = r"[\d零〇一二两三四五六七八九十百千万]+"
_COIN = r"银元|大洋|贯|两|吊|文|元|块"
_MONEY = re.compile(rf"(?P<count>{_N})(?P<half>半)?(?P<coin>{_COIN})(?P<rest>半)?")
# 一贯合一千文, 一两银子换两贯: how one coin goes into another.
_CHANGE = re.compile(rf"一(?P<big>{_COIN})(?:银子|银|钱)?[：，]?(?:折合|合|折|兑|换|算|值|抵|当|是|等于)?(?P<count>{_N})(?P<small>{_COIN})")
_PAY = re.compile(r"做工|工钱|工价|一个工|[短长帮小零]工|月钱|月薪|月俸|月例|工资|薪水|薪俸")
_BY_MONTH = re.compile(r"[一每]个?月|月[钱薪俸例]|工资")
_OWED = re.compile(r"欠|债|赎|罚|赔|凑|还清|到期")
_CLAUSE = re.compile(r"[^，。；！？：\n]+")
# Nobody needs to be told that a few days' wages pay for a coat.
MANY_DAYS = 20
MOST_SUMS = 3


def _count(text: str) -> int:
    """四十, 一千二百, 3万 as a number; 0 when it cannot be read."""
    if text.isdigit():
        return int(text)
    total = 0
    for sign, worth in (("万", 10000), ("千", 1000)):
        head, found, rest = text.rpartition(sign)
        if found:
            total, text = total + (_count(head) or 1) * worth, rest
    text = text.strip("零〇")
    return total + (read_number(text) if text else 0)


def _money(text: str) -> Iterator[tuple[Fraction, str, str]]:
    """``(how many, of which coin, as written)`` for every sum."""
    for match in _MONEY.finditer(text):
        if count := _count(match["count"]):
            yield count + (Fraction(1, 2) if match["half"] or match["rest"] else 0), match["coin"], match[0]


def _worth(table: str) -> dict[str, Fraction]:
    """What the coins of the table are worth next to each other."""
    changes = [(match["big"], _count(match["count"]), match["small"]) for match in _CHANGE.finditer(table)]
    changes = [(big, count, small) for big, count, small in changes if count and big != small]
    worth = {changes[0][2]: Fraction(1)} if changes else {}
    for _turn in changes:
        for big, count, small in changes:
            if small in worth:
                worth.setdefault(big, worth[small] * count)
            elif big in worth:
                worth[small] = worth[big] / count
    return worth


def _wage(table: str, worth: dict[str, Fraction]) -> tuple[Fraction, str, str] | None:
    """The best paid day's work the table knows: ``(how much, of which coin, the row)``."""
    paid = []
    for row in table.split("；"):
        first = next(_money(row), None) if _PAY.search(row) else None
        if first:
            count, coin, _said = first
            paid.append((count * worth.get(coin, Fraction(1)) / (30 if _BY_MONTH.search(row) else 1), coin, row.strip(" 。")))
    return max(paid, default=None)


def work_sums(project: dict[str, Any], table: str) -> list[str]:
    """``四十贯：……要做 500 天工；从五月初三到六月三十只有 57 天`` for the sums somebody owes in the author's text."""
    worth = _worth(table)
    wage = _wage(table, worth)
    if not wage:
        return []
    a_day, coin, row = wage
    fixed = [
        (str(item.get("date", "")), str(item.get("event", ""))) for item in project.get("planning", {}).get("fixed_dates", []) or []
        if isinstance(item, dict)
    ]
    lines: dict[str, str] = {}
    for clause in _CLAUSE.findall(str(project.get("production_spec", "") or project.get("premise", ""))):
        for count, unit, said in _money(clause) if _OWED.search(clause) else ():
            if said in lines or unit != coin and not {unit, coin} <= worth.keys():
                continue
            days = round(count * worth.get(unit, Fraction(1)) / a_day)
            if days < MANY_DAYS:
                continue
            due = next((day for day, event in fixed[1:] if said in event or re.search(r"债|账|欠", event)), "")
            left = days_between(fixed[0][0], due) if due else None
            lines[said] = f"{said}：照“{row}”算，要做 {days} 天工" + (
                f"；从{fixed[0][0]}到{due}只有 {left} 天，光靠工钱凑不齐，钱从哪里来、拿什么换的要写明白"
                if left and 0 < left < days else ""
            )
    return list(lines.values())[:MOST_SUMS]
