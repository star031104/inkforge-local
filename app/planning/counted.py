"""What is gone through one by one: 一百一十八结 read out to the gate post, 四十二户 whose debts are called across a yard.

Every number with a noun behind it was taken for such a thing.  A man who owns up to his own offence so that 六十二户 are not drawn
into it was to take these sixty-two one after the other; told that this is not done at one stroke, and with nothing he could go
through, the model took the rope that lay on the table: a hundred and eighteen knots, name by name, on the morning after the chapter
in which they had been read out.

So the sentence has to say it.  Somebody 数, 念 or 点 them, or they are taken 一户一户.  And what one of the last two chapters has gone
through to the end is not gone through again: that they tally is one sentence.
"""
from __future__ import annotations

import re
from typing import Any

from app.planning.scenes import normalize_scenes

NUMERALS = r"零〇一二两三四五六七八九十百千\d"
_MANY = re.compile(rf"(?<!第)(?<![{NUMERALS}])([{NUMERALS}]{{2,}})个?([\u4e00-\u9fff])")
# Money, lengths and hours come in numbers, and nobody goes through them; nor through 三千 of anything.
_NO_SUCH = set("贯两文钱吊石斗斤里步丈尺寸天日年月岁更时刻分秒度元万亿多余来这那的之是和与及等为在到了也都就")
_THROUGH = "数念读点喊唱背验核翻抄画刻解拆系补缝扎插拔搬抬搜审敲拜磕敬"
_BEFORE = re.compile(rf"(?:[{_THROUGH}][完遍了过清齐出到]?|[把将])(?:这|那|剩下的?|全部)?$")
_EACH = re.compile(r"([一\u4e00-\u9fff])\1个|逐[个一户条]|一一|挨[个家户着]|从头|从第一|一([\u4e00-\u9fff])一\2")
_NOT = re.compile("[不没未别莫免]")
# 点头, 点灯, 数落 and 数目 are no counting.
_COUNTS = re.compile(
    r"(?:重新?|清|再|一起|当[堂众面场])(?:数(?![落说目十百千万])|点(?![头明破落着灯火香名]))|[数点](?:数|一遍|[完过齐清])|数[到下起]"
    rf"|从头[^，。；]{{0,3}}[数点念]|从第一[^次回天眼步面场章]|第[{NUMERALS}]+[\u4e00-\u9fff][^，。；]{{0,3}}往下|逐[个一户条]|挨[个家户]"
)
# So many of them by their number, the last one among them, and the reader has been through it.
SINGLE_ONES, LATELY = 4, 2


def _so_many(text: str) -> list[re.Match[str]]:
    return [many for many in _MANY.finditer(text) if many[2] not in _NO_SUCH and "千" not in many[1] and len(re.sub(r"\D", "", many[1])) < 4]


def one_by_one(deed: str) -> tuple[str, str]:
    """``("一百一十八结", "结")`` where the sentence has somebody go through them, ``("", "")`` where it only names so many."""
    for clause in re.split(r"[，。；：！？\n]", deed):
        for many in _so_many(clause):
            before, after = clause[: many.start()], clause[many.end():]
            taken = _BEFORE.search(before)
            if _NOT.search(before) or not (taken or _EACH.search(clause)):
                continue
            # 把 only says that something is done with them, 念 what it is.
            if not taken or taken[0][0] not in "把将" or _EACH.search(clause) or re.search(f"[{_THROUGH}]", after):
                return many[0], many[2]
    return "", ""


def lately(project: dict[str, Any], index: int, many: str) -> int:
    """The number of the chapter, of the last two, that went through all of them one by one; 0 where none did."""
    found = _MANY.search(many)
    if not found:
        return 0
    for number in range(index, max(0, index - LATELY), -1):
        singles = set(re.findall(rf"第([{NUMERALS}]+)个?{found[2]}", str(project["chapters"][number - 1].get("content", "") or "")))
        if len(singles) >= SINGLE_ONES and found[1] in singles:
            return number
    return 0


def gone_through(project: dict[str, Any], index: int, plan: dict[str, Any]) -> dict[str, int]:
    """What the plan takes up again and one of the last two chapters has gone through one by one, with the number of the chapter."""
    staged = [value for scene in normalize_scenes(plan.get("scenes")) for key, value in scene.items() if key != "tells"]
    said = "\n".join(str(line) for line in (*(plan.get(key) or "" for key in ("goal", "conflict", "turning_point", "ending_hook")), *(plan.get("must_keep") or []), *staged))
    return {many[0]: number for many in _so_many(said) if (number := lately(project, index, many[0]))}


def told_once(project: dict[str, Any], index: int, plan: dict[str, Any]) -> dict[str, Any]:
    """The plan with a line in ``must_avoid`` for what it takes up again and one of the last two chapters has gone through."""
    lines = [
        f"第{number}章刚把{many}一个一个过了一遍，读者看过：这一章再用到，只写数目对不对、有了什么结果，一句话带过，不再从头一个一个来"
        for many, number in gone_through(project, index, plan).items()
    ]
    held = [str(line) for line in plan.get("must_avoid") or []]
    return {**plan, "must_avoid": [*(line for line in lines if line not in held), *held]} if lines else plan


def counts(text: str) -> bool:
    """Whether somebody goes through a number of things in it, whatever they are and however many: 交绳重数, 把名单从头点一遍."""
    return bool(_COUNTS.search(text))
