"""How each chapter moved the plot: scene, obstacle, means, news, result.

Single chapters can all look fine while five in a row are solved by checking
another document.  The record comes from memory settlement; chapters settled
before it existed are classified from their summary.  Everything here is a
reminder for the planner and never blocks a chapter.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.obstacles import another_trouble

MOVE_LABELS = {
    "scene": "场景", "obstacle": "阻力", "means": "手段", "new_info": "新信息", "result": "结果",
}
MEANS_KEYWORDS: dict[str, tuple[str, ...]] = {
    "查阅文书账目": (
        "账册", "账簿", "账目", "查账", "文书", "簿册", "名册", "卷宗", "竹简", "木牍", "档案",
        "封泥", "印记", "笔迹", "核对", "比对", "核验", "日志", "记录", "旧簿", "抄本", "抄录", "翻册",
        "对账", "查证", "比照", "逐条",
    ),
    "盘问对质": ("盘问", "审问", "讯问", "质问", "对质", "逼问", "套话", "问话", "口供"),
    "谈判交易": ("谈判", "交易", "交换条件", "讨价", "说服", "劝说", "结盟", "条件交换"),
    "跟踪潜入": ("跟踪", "尾随", "潜入", "偷听", "窃听", "监视", "埋伏"),
    "武力冲突": ("交手", "搏斗", "厮杀", "打斗", "刺杀", "激战", "动手", "突围"),
    "逃离转移": ("逃离", "逃走", "逃亡", "脱身", "转移", "躲藏", "藏匿"),
    "公开论辩": ("辩论", "论辩", "廷议", "当众", "争辩", "公堂"),
}
# The settlement and the plan name one of these; keywords only fill in for
# chapters recorded before that, or for a plan that names none.
MOVE_KINDS = (*MEANS_KEYWORDS, "动手做成", "救人照料", "谈心交底", "外出奔走", "应付意外")
# Chapters carried by people sitting down with each other or with a document.
SEATED_KINDS = frozenset({"查阅文书账目", "盘问对质", "谈判交易", "公开论辩", "谈心交底"})
# Records of any age.  A chapter may contain one; a story told through them
# reads like office work, whatever each chapter is called.
_RECORDS = re.compile(
    r"簿|册(?!封)|账目|账本|对账|查账|抄[录写件本单]|誊|文书|文牍|公文|批文|呈文|卷宗|档案|存根|字据|借据|契书|契约|单子|清单|"
    r"名录|记录|笔录|供状|缺页|夹页|底稿|签条|封条|封套|纸条|合同|文件|报告|报表|邮件|截图|录音|录像|数据"
)
RECORDS_IN_EVENT = 2
# A plan that claims another kind but is full of these words is still that kind.
STRONG_KEYWORDS = 3
RECENT_LIMIT = 8
REPEAT_WINDOW = 5
REPEAT_COUNT = 3


def move_kind(value: Any) -> str:
    """The listed kind named in ``value``, or ``""``."""
    text = str(value or "")
    return next((name for name in MOVE_KINDS if name in text), "")


def normalize_moves(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    moves = {key: str(value.get(key, "") or "").strip()[:80] for key in MOVE_LABELS if str(value.get(key, "") or "").strip()}
    kind = move_kind(value.get("kind"))
    return {"kind": kind, **moves} if kind else moves


def about_records(text: Any, at_least: int = RECORDS_IN_EVENT) -> bool:
    """Whether a planned event turns on documents: who has, reads, copies or hides them."""
    return len(_RECORDS.findall(str(text or ""))) >= at_least


def means_in(text: Any, at_least: int = 1) -> set[str]:
    value = str(text or "")
    return {name for name, words in MEANS_KEYWORDS.items() if sum(word in value for word in words) >= at_least}


def plan_means(plan: dict[str, Any], staged: str) -> set[str]:
    """How a planned chapter moves: the kind it names, checked against its scenes."""
    kind = move_kind(plan.get("means_kind"))
    return {kind} | means_in(staged, STRONG_KEYWORDS) if kind else means_in(staged)


def chapter_moves(chapter: dict[str, Any]) -> dict[str, str]:
    settlement = chapter.get("settlement")
    return normalize_moves(settlement.get("moves")) if isinstance(settlement, dict) else {}


def chapter_means(chapter: dict[str, Any]) -> set[str]:
    """Means used by a written chapter, from its record or else its summary."""
    moves = chapter_moves(chapter)
    return {moves["kind"]} if moves.get("kind") else means_in(moves.get("means") or chapter.get("summary", ""))


def recent_chapters(project: dict[str, Any], index: int, limit: int = RECENT_LIMIT) -> list[tuple[int, dict[str, Any]]]:
    chapters = project.get("chapters", [])
    start = max(0, index - limit)
    return [
        (number + 1, chapters[number])
        for number in range(start, min(index, len(chapters)))
        if isinstance(chapters[number], dict) and str(chapters[number].get("summary", "")).strip()
    ]


def overused_means(project: dict[str, Any], index: int) -> dict[str, list[int]]:
    """Means that carried at least three of the last five chapters."""
    used: dict[str, list[int]] = {}
    for number, chapter in recent_chapters(project, index, REPEAT_WINDOW):
        for name in chapter_means(chapter):
            used.setdefault(name, []).append(number)
    return {name: numbers for name, numbers in used.items() if len(numbers) >= REPEAT_COUNT}


def what_stopped_him(project: dict[str, Any], index: int) -> list[tuple[int, str]]:
    """What made the last chapters hard, as ``(chapter, line)``: the route's own words, or what the settlement found."""
    return [
        (number, str((chapter.get("route") or {}).get("conflict") or (chapter.get("plan") or {}).get("conflict") or chapter_moves(chapter).get("obstacle", "") or ""))
        for number, chapter in recent_chapters(project, index)
    ]


def repeated_ending(project: dict[str, Any], index: int) -> str:
    """The ending type shared by the last three chapters, or ``""``."""
    kinds = [
        str((chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}).get("ending_type", "") or "").strip()
        for _number, chapter in recent_chapters(project, index, 3)
    ]
    return kinds[0] if len(kinds) == 3 and kinds[0] and len(set(kinds)) == 1 else ""


def render_recent_moves(project: dict[str, Any], index: int) -> str:
    """Recent chapters side by side, plus the means that need a rest."""
    lines = []
    for number, chapter in recent_chapters(project, index):
        moves = chapter_moves(chapter)
        if moves:
            detail = "；".join(
                ([f"推进方式：{moves['kind']}"] if moves.get("kind") else [])
                + [f"{label}：{moves[key]}" for key, label in MOVE_LABELS.items() if moves.get(key)]
            )
        else:
            names = "、".join(sorted(chapter_means(chapter)))
            detail = f"手段：{names}" if names else ""
        if detail:
            lines.append(f"- 第{number}章：{detail}")
    endings = repeated_ending(project, index)
    if endings:
        lines.append(f"- 提醒：最近三章都以“{endings}”收尾，本章换一种结尾。")
    for name, numbers in sorted(overused_means(project, index).items()):
        lines.append(
            f"- 提醒：第{'、'.join(str(number) for number in numbers)}章都靠“{name}”推进，"
            "本章优先换一种推进手段；确需沿用时，结果必须明显不同。"
        )
    if again := another_trouble(what_stopped_him(project, index), settled=True):
        lines.append(f"- 提醒：{again}。")
    return "\n".join(lines)
