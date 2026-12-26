"""The time of year of a chapter's day, and what belongs to another one.

五月初三, and a man comes in with 脸冻得发红，嘴里呼出白气: nothing in the
material said that the fifth month is summer, and no critic noticed, because
every sentence is fine on its own.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.calendar import parse_story_dates

# The old calendar runs about a month and a half behind the western one.
_OLD = (
    "正月，早春，天还冷", "二月，仲春，忽冷忽热", "三月，暮春，天暖了", "四月，初夏，天渐渐热", "五月，仲夏，天热", "六月，盛夏，最热的时候",
    "七月，初秋，白天还热，夜里渐凉", "八月，仲秋，天凉下来", "九月，深秋，早晚冷", "十月，初冬，冷了", "冬月，隆冬，很冷", "腊月，年底，最冷的时候",
)
_WESTERN = (
    "一月，隆冬，最冷的时候", "二月，冬末，还冷", "三月，初春，忽冷忽热", "四月，春天，天暖了", "五月，暮春，不冷不热", "六月，初夏，天热",
    "七月，盛夏，最热的时候", "八月，盛夏，还很热", "九月，初秋，夜里渐凉", "十月，深秋，天凉", "十一月，初冬，冷了", "十二月，隆冬，很冷",
)
_OLD_DAY = re.compile(r"初[一二三四五六七八九十]|正月|腊月|冬月|闰|[廿卅]")
_WESTERN_DAY = re.compile(r"\d|[〇零]|月[一二三四五六七八九十]{1,3}[日号]")
_HOT = {"old": (4, 5, 6, 7), "western": (6, 7, 8)}
_COLD = {"old": (11, 12, 1), "western": (12, 1, 2)}
_WINTRY = re.compile(
    r"冻(?:得(?!住)|[红僵疮裂硬透土墨])|(?:[呼呵哈喷吐]出?|嘴[里边角]|鼻孔里?)[^，。！？]{0,5}白[气雾]|结了?(?:一层|薄)*冰|冰[碴凌]"
    r"|[呵哈][了着]?(?:口|一口)?(?:热)?气[^，。！？]{0,2}[化暖焐捂]|呵[冻手]"
    r"|积雪|[下落]着?雪|雪[地花片]|风雪|踩着雪|[穿裹披套][^，。！？]{0,6}(?:棉[袄袍衣]|皮袄)|手炉|炭盆"
)
_SUMMERY = re.compile(
    r"蝉[鸣声叫]|知了|荷花|莲蓬|赤膊|赤着上身|光着膀子|汗流浃背|暑气|热浪|蒲扇|扇着扇子|[蚊飞]虫|蚊子|萤火虫"
)
# Another day, another place, or only a comparison.
_ELSEWHERE = re.compile(
    r"冬天|冬日|入冬|过冬|腊月|正月|夏天|夏日|入夏|三伏|去年|前年|那[年时]|当年|从前|以前|小时候|往年|来年|明年|等到|[梦像似]|仿佛|如同|好比|冰窖|冰柜|冷库|空调|山顶|高山"
    r"|没有|不[会见]|别|画"
)
# Worlds with weather of their own, and places that have none.
_OWN_WEATHER = re.compile(
    r"终年|常年(?:积雪|冰封|严寒|炎热|不化)|极寒|极[昼夜]|四季如|没有四季|四季颠倒|[寒雪冰]季|南半球|[冰雪]原|雪山|雪国|北境|太空|飞船|星际|星舰|空间站|异星|末日|末世|地下城"
)
_SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?[”」』]?")


def _month(today: Any) -> tuple[str, int]:
    """``("old" or "western", month)`` of a day; ``("", 0)`` when it names none."""
    text = str(today or "")
    day = next(iter(parse_story_dates(text)), None)
    if day is None or not 1 <= day.month <= 12:
        return "", 0
    return "western" if _WESTERN_DAY.search(text) and not _OLD_DAY.search(text) else "old", day.month


def _own_weather(project: dict[str, Any]) -> bool:
    told = "".join(str(project.get(key, "") or "") for key in ("production_spec", "premise", "genre", "book_rules"))
    return bool(_OWN_WEATHER.search(
        told + "".join(str(item.get("content", "")) for item in project.get("world_entries", []) or [] if isinstance(item, dict))
    ))


def season_line(project: dict[str, Any], today: Any) -> str:
    """What the month is like, and what does not belong into it."""
    calendar, month = _month(today)
    if not month or _own_weather(project):
        return ""
    line = f"时令：{(_OLD if calendar == 'old' else _WESTERN)[month - 1]}。冷热、衣着、草木照这个写"
    if month in _HOT[calendar]:
        return f"{line}；冻红的脸、嘴里的白气、棉衣炭盆、冰和雪是冬天的样子，这时候没有。"
    if month in _COLD[calendar]:
        return f"{line}；蝉声、荷花、蚊子、赤膊、扇子是夏天的样子，这时候没有。"
    return f"{line}。"


def season_slips(project: dict[str, Any], text: Any, today: Any) -> list[dict[str, str]]:
    """Sentences with the weather of the other half of the year: ``quote``, ``said`` and ``season``."""
    calendar, month = _month(today)
    if not month or _own_weather(project):
        return []
    wrong = _WINTRY if month in _HOT[calendar] else _SUMMERY if month in _COLD[calendar] else None
    found = []
    for match in _SENTENCE.finditer(str(text or "")) if wrong else ():
        sentence = match.group(0).strip()
        if (word := wrong.search(sentence)) and not _ELSEWHERE.search(sentence):
            found.append({"quote": sentence, "said": word.group(0), "season": (_OLD if calendar == "old" else _WESTERN)[month - 1]})
    return found


def seasons_of(project: dict[str, Any], span: Any) -> str:
    """五月，仲夏，天热；六月，盛夏，最热的时候: every month between the first day of ``span`` and the last, for whoever invents what happens in them."""
    calendar, first = _month(span)
    if not first or _own_weather(project):
        return ""
    last = parse_story_dates(str(span))[-1].month
    count = (last - first) % 12 + 1 if 1 <= last <= 12 else 1
    names = _OLD if calendar == "old" else _WESTERN
    return "；".join(names[(first - 1 + step) % 12] for step in range(count))


def out_of_season(project: dict[str, Any], text: Any, span: Any) -> bool:
    """Whether what happens cannot happen then: on the day it names, or else in no month of the span."""
    if parse_story_dates(str(text or "")):
        return bool(season_slips(project, text, text))
    calendar, first = _month(span)
    if not first:
        return False
    last = parse_story_dates(str(span))[-1].month
    mark = "初一" if calendar == "old" else "1日"
    months = [(first - 1 + step) % 12 + 1 for step in range((last - first) % 12 + 1 if 1 <= last <= 12 else 1)]
    return all(season_slips(project, text, f"{month}月{mark}") for month in months)
