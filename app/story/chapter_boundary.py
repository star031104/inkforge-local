"""What the previous chapter actually ended on, read from its prose."""
from __future__ import annotations

import re
from typing import Any

from app.story.calendar import days_between, find_dates
from app.story.matters import chapter_day

PREVIOUS_ENDING_MIN_CHARS = 400
PREVIOUS_ENDING_MAX_CHARS = 1000
PREVIOUS_ENDING_TITLE = "上一章真实结尾（只用于承接，不复述、不重写）"
# 五月初十清早，… and 天刚亮，…: a chapter that opens by reading out the calendar.
_CALENDAR = re.compile(
    r"^[^，。！？“]{0,8}?(?:[正一二三四五六七八九十冬腊\d]{1,3}月[初十廿二三\d]|第[一二三四五六七八九十\d]+[天日夜]|[次翌当]日|[当这][天夜晚]"
    r"|清[晨早]|傍晚|晌午|天(?:刚|还没|色|光|一亮|亮)|[子丑寅卯辰巳午未申酉戌亥]时)"
)
# 他得赶在单子递上去之前问清, 明早去翻: somebody goes to bed on something he has to do at once.
_AT_ONCE = re.compile(
    r"赶在|抢在|明[天日早晚]|明儿|[今当][夜晚](?:就|要|得)|天(?:一)?亮(?:就|前|以?后)|天黑(?:之|以)?前|(?<!没)(?:马上|立刻)|这就|得先|必须先|先得|不能再?等|来不及"
)
_SPOKEN_OF_LATER = 2
# The books a chapter closes on: a sum of money, or how many days are left.
_SUM = re.compile(r"[零一二三四五六七八九十百千两\d]+(?:[贯两文钱块元]|万(?:贯|两|元|块)?)(?![天日年月点刻里])")
_LEFT = re.compile(r"(?:还有|还剩|只剩|剩下?|不足|不到)[零一二三四五六七八九十百两\d]+(?:来|多)?[天日]|[零一二三四五六七八九十百\d]{2,}天")
DAYS_LEFT = "还剩几天"
# This close to the day the count belongs into the story.
NEAR_DAYS = 6
CLOSING_CHARS = 260
# 塘丁在窄条上添了一行, 他左手蘸墨歪歪地写: four chapters running stopped on somebody's pen.
_PEN = re.compile(r"笔|[蘸研磨]墨|写[下了着上进]|[记添画划抄誊][下了上进]|[记添画划]一[笔行道]")
PEN_CHARS = 110


def previous_ending_text(project: dict[str, Any], index: int) -> str:
    """Whole closing paragraphs of the chapter before ``index``; ``""`` when unwritten."""
    chapters = project.get("chapters", [])
    if not 0 < index < len(chapters):
        return ""
    paragraphs = [
        item.strip()
        for item in re.split(r"\n+", str(chapters[index - 1].get("content", "") or ""))
        if item.strip()
    ]
    chosen: list[str] = []
    size = 0
    for paragraph in reversed(paragraphs):
        if chosen and (
            size >= PREVIOUS_ENDING_MIN_CHARS or size + len(paragraph) > PREVIOUS_ENDING_MAX_CHARS
        ):
            break
        chosen.append(paragraph)
        size += len(paragraph)
    text = "\n".join(reversed(chosen))
    if len(text) <= PREVIOUS_ENDING_MAX_CHARS:
        return text
    # One oversized paragraph: start at the first sentence inside the window.
    tail = text[-PREVIOUS_ENDING_MAX_CHARS:]
    boundary = re.search(r"[。！？!?][”’」』]?", tail)
    return tail[boundary.end():].strip() if boundary and boundary.end() < len(tail) else tail


def previous_closing_state(project: dict[str, Any], index: int) -> str:
    """Closing state from the written chapter; its plan only when nothing is settled."""
    chapters = project.get("chapters", [])
    if not 0 < index < len(chapters):
        return ""
    previous = chapters[index - 1]
    settlement = previous.get("settlement") if isinstance(previous.get("settlement"), dict) else {}
    plan = previous.get("plan") if isinstance(previous.get("plan"), dict) else {}
    written = settlement.get("closing_state") or previous.get("summary")
    if str(written or "").strip():
        return str(written).strip()
    planned = str(plan.get("exit_state") or plan.get("ending_hook") or "").strip()
    if planned and str(previous.get("content", "")).strip():
        return f"{planned}（仅为原计划，与上一章真实结尾不一致时以真实结尾为准）"
    return planned


def last_lines(project: dict[str, Any], index: int, back: int = 3, chars: int = 44) -> list[tuple[int, str]]:
    """``(chapter number, its last sentence)`` of the chapters just before this one, the oldest first."""
    rows = []
    for number, chapter in list(enumerate(project.get("chapters", [])[:max(0, index)], start=1))[-back:]:
        text = str(chapter.get("content", "") or "").strip()
        if sentences := [item.strip() for item in re.findall(r"[^。！？!?\n]+[。！？!?”’」』]*", text) if item.strip()]:
            rows.append((number, sentences[-1][-chars:]))
    return rows


def first_lines(project: dict[str, Any], index: int, back: int = 3, chars: int = 24) -> list[tuple[int, str]]:
    """``(chapter number, how it opens)`` of the chapters just before this one, the oldest first."""
    rows = []
    for number, chapter in list(enumerate(project.get("chapters", [])[:max(0, index)], start=1))[-back:]:
        if text := str(chapter.get("content", "") or "").strip():
            rows.append((number, text.split("\n", 1)[0].strip()[:chars]))
    return rows


def opens_on(line: str) -> str:
    """The first words of a line when they say what day or hour it is, 巳时前 or 六月初五清早; otherwise ``""``."""
    said = _CALENDAR.match(line.strip())
    return said[0] if said else ""


def opening_note(project: dict[str, Any], index: int) -> str:
    """How the last chapters opened, and another way to begin when the last one, or two of them, read out the day first.

    Told only 换一种开法 after one chapter that did, the next one began 五月廿三辰时前 again.
    """
    lines = first_lines(project, index)
    if len(lines) < 2:
        return ""
    listed = "；".join(f"第{number}章「{line}」" for number, line in lines)
    dated = [number for number, line in lines if opens_on(line)]
    if len(dated) < 2 and dated != [lines[-1][0]]:
        return f"前几章的开头：{listed}。这一章换一种开法。"
    return (
        f"{'前几章都' if len(dated) > 1 else '上一章'}是先报日子、时辰再开场：{listed}。这一章的第一句不报日子，也不写天色，"
        "从一句话、一个动作或者一件正在变的东西开始；是哪一天、中间隔了几天，放到第二三句以后顺手带出来。"
    )


def left_hanging(project: dict[str, Any], index: int) -> str:
    """What the last chapter closed on somebody having to do at once, when days have gone by since.

    他得赶在那张单子递上去之前问清; the next chapter begins three days later,
    he asks in passing, and nobody ever speaks of the list again.
    """
    chapters = project.get("chapters", [])
    if not 0 < index < len(chapters):
        return ""
    gap = days_between(chapter_day(project, index - 1), chapter_day(project, index)) or 0
    sentences = re.findall(r"[^。！？!?\n]+[。！？!?”’」』]*", str(chapters[index - 1].get("content", "") or "").strip()[-CLOSING_CHARS:])
    meant = next((item.strip() for item in reversed(sentences[-5:]) if _AT_ONCE.search(item)), "")
    if gap < _SPOKEN_OF_LATER or not meant:
        return ""
    return (
        f"上一章停在「{meant.replace('：', '，')}」：到今天已经过了{gap}天，写清这件事后来办了没有、为什么耽搁、赶没赶上，"
        "落下什么后果；开头几句就够"
    )


def _counted(text: str, today: str) -> set[str]:
    """The sums and far-off days a closing passage reads out."""
    days = {
        text[start:end].strip() for date, start, end in find_dates(text)
        if date.exact and (days_between(today, text[start:end]) or NEAR_DAYS + 1) > NEAR_DAYS
    }
    return days | set(_SUM.findall(text)) | ({DAYS_LEFT} if _LEFT.search(text) else set())


def counted_again(project: dict[str, Any], index: int, back: int = 3) -> list[str]:
    """Sums and days at least two of the last chapters have closed on."""
    closings = [
        _counted(str(chapter.get("content", "") or "").strip()[-CLOSING_CHARS:], chapter_day(project, place))
        for place, chapter in list(enumerate(project.get("chapters", [])[:max(0, index)]))[-back:]
    ]
    return sorted({item for closing in closings for item in closing if sum(item in other for other in closings) >= 2})


def penned_again(project: dict[str, Any], index: int, back: int = 3) -> list[int]:
    """The chapters just before this one that stop while somebody writes something down: two of them at least, or none."""
    numbers = [
        number for number, chapter in list(enumerate(project.get("chapters", [])[:max(0, index)], start=1))[-back:]
        if _PEN.search(str(chapter.get("content", "") or "").strip()[-PEN_CHARS:])
    ]
    return numbers if len(numbers) > 1 else []


def closing_note(project: dict[str, Any], index: int) -> str:
    """Another way to close when the last chapters all ended on the same sums, or on somebody's pen."""
    lines = []
    if again := counted_again(project, index):
        lines.append(f"前几章末尾都在盘账：{'、'.join(again)}。这一章结尾不再报这些，也不清点手里还剩什么；停在这一章新发生的事上。")
    if penned := penned_again(project, index):
        lines.append(
            f"第{'、'.join(map(str, penned))}章末了都有人动笔，往纸上记一条、写一行。这一章结尾谁也不写字、不记账、不收纸；"
            "停在一句话、一个动作，或者一样东西变了样子上。"
        )
    return "".join(lines)


def without_count(ending: str, again: list[str]) -> str:
    """A planned ending without the clauses that only read out ``again``; an ending that is nothing else stays."""
    if not again:
        return ending
    clauses = re.findall(r"[^，；。]+[，；。]?", ending)
    words = [item for item in again if item != DAYS_LEFT]
    kept = [
        clause for clause in clauses
        if not (any(word in clause for word in words) or (DAYS_LEFT in again and _LEFT.search(clause)))
    ]
    text = "".join(kept).strip("，；")
    return ending if len(text) < 6 else text if text.endswith("。") or not ending.endswith("。") else f"{text}。"
