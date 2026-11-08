"""Web-novel progression checks: cultivation realms / levels and payoff pacing.

Chinese web fiction readers notice two things English consistency taxonomies
do not cover: a character's realm (境界/等级) going backwards or jumping
several levels with no build-up, and long stretches with no payoff beat
(爽点).  Both are checked deterministically against the book's own data:

* ``project.governance.power_system`` = ``{"enabled", "name", "levels": [...],
  "max_jump": 1, "allow_regression": false, "payoff_gap": 3}``.  Levels are
  the author's own ladder, lowest first; nothing is built in.
* A character's level is folded from accepted chapters before the current
  one (sentences naming the character and a level, with progression verbs),
  starting from ``character.power_level`` when the author set one.
* Regression is allowed when the sentence explains it (跌落、散功、被废…).

The checks only produce audit issues; they never edit prose or state.
"""
from __future__ import annotations

import re
from typing import Any

PROMOTE = re.compile(
    r"突破|晋入|晋升|踏入|迈入|跨入|进阶|成就|晋级|步入|升至|达到|跻身|冲上|稳固"
    r"|成功|结成|凝成|凝结|破境|跨过|入了"
)
REGRESS_CONTEXT = re.compile(r"跌落|跌回|散功|被废|废去|修为尽失|境界倒退|掉落|降为|封印|压制|伪装|隐藏|假装|曾经|当年|梦")
PAYOFF = re.compile(
    r"打脸|反杀|逆袭|碾压|震惊|目瞪口呆|突破|晋升|夺得|赢下|大获全胜|兑现|揭穿|翻盘|报仇|雪耻|扬眉吐气|拍卖|收获|奖励|升级"
)
SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?")
WEB_GENRES = ("玄幻", "修仙", "仙侠", "都市", "系统", "网文", "异能", "无限", "末世", "游戏", "高武", "武侠")


def power_settings(project: dict[str, Any]) -> dict[str, Any]:
    governance = project.get("governance", {}) if isinstance(project.get("governance"), dict) else {}
    raw = governance.get("power_system", {}) if isinstance(governance.get("power_system"), dict) else {}
    levels = raw.get("levels", [])
    if isinstance(levels, str):
        levels = re.split(r"[,，、\n>＞→]+", levels)
    clean_levels = [str(item).strip() for item in levels if str(item).strip()]
    return {
        "enabled": bool(raw.get("enabled", bool(clean_levels))),
        "name": str(raw.get("name", "") or "境界"),
        "levels": clean_levels,
        "max_jump": max(1, int(raw.get("max_jump", 1) or 1)),
        "allow_regression": bool(raw.get("allow_regression", False)),
        "payoff_gap": max(0, int(raw.get("payoff_gap", 3) if raw.get("payoff_gap") is not None else 3)),
    }


def _names(character: dict[str, Any]) -> list[str]:
    names = [str(character.get("name", "")).strip()]
    names += [str(item).strip() for item in character.get("aliases", []) or []]
    return [name for name in names if len(name) >= 2]


def _level_in(sentence: str, levels: list[str]) -> int | None:
    found = None
    for rank, level in enumerate(levels):
        if level and level in sentence:
            found = rank if found is None else max(found, rank)
    return found


def _mentions(text: str, names: list[str], levels: list[str]) -> list[tuple[str, int, bool, bool]]:
    """``(sentence, level, promoted, explained_regression)`` for one character."""
    found = []
    for match in SENTENCE.finditer(text):
        sentence = match.group(0)
        if not any(name in sentence for name in names):
            continue
        level = _level_in(sentence, levels)
        if level is None:
            continue
        found.append((sentence.strip(), level, bool(PROMOTE.search(sentence)), bool(REGRESS_CONTEXT.search(sentence))))
    return found


def character_levels(project: dict[str, Any], before_index: int) -> dict[str, dict[str, Any]]:
    """Each character's level after the chapters before ``before_index``."""
    settings = power_settings(project)
    levels = settings["levels"]
    result: dict[str, dict[str, Any]] = {}
    if not levels:
        return result
    for character in project.get("characters", []) or []:
        if not isinstance(character, dict) or not character.get("name"):
            continue
        start = str(character.get("power_level", "") or "").strip()
        state = {"level": levels.index(start) if start in levels else None, "chapter": 0, "source": "设定" if start in levels else ""}
        names = _names(character)
        for number, chapter in enumerate(project.get("chapters", [])[:before_index], start=1):
            if not isinstance(chapter, dict):
                continue
            for _sentence, level, promoted, explained in _mentions(str(chapter.get("content", "")), names, levels):
                current = state["level"]
                if current is None or promoted and level > current or explained:
                    state = {"level": level, "chapter": number, "source": f"第{number}章"}
        if state["level"] is not None:
            result[str(character["name"])] = {**state, "label": levels[state["level"]]}
    return result


def check_power_system(project: dict[str, Any], index: int, draft: str) -> list[dict[str, Any]]:
    settings = power_settings(project)
    if not settings["enabled"] or not settings["levels"]:
        return []
    levels, issues = settings["levels"], []
    known = character_levels(project, index)
    for character in project.get("characters", []) or []:
        if not isinstance(character, dict) or str(character.get("name", "")) not in known:
            continue
        name = str(character["name"])
        prior = known[name]
        best_promotion = prior["level"]
        for sentence, level, promoted, explained in _mentions(draft, _names(character), levels):
            if level < prior["level"] and not explained and not settings["allow_regression"] and not promoted:
                issues.append(_issue(
                    "high",
                    f"{name}的{settings['name']}倒退：此前（{prior['source']}）为{prior['label']}，本章写成{levels[level]}",
                    "补写跌落原因，或改回原有等级",
                    sentence,
                ))
            if promoted and level - best_promotion > settings["max_jump"]:
                issues.append(_issue(
                    "medium",
                    f"{name}从{levels[best_promotion]}直接到{levels[level]}，跨过 {level - best_promotion - 1} 个{settings['name']}",
                    "补足中间阶段或铺垫越级的代价",
                    sentence,
                ))
            if promoted and level > best_promotion:
                best_promotion = level
    return issues


def payoff_gap_issue(project: dict[str, Any], index: int, draft: str) -> list[dict[str, Any]]:
    """Low-severity hint when this and the previous chapters lack any payoff beat."""
    settings = power_settings(project)
    genre = str(project.get("genre", ""))
    if not settings["payoff_gap"] or not (settings["enabled"] or any(word in genre for word in WEB_GENRES)):
        return []
    if PAYOFF.search(draft):
        return []
    dry = 1
    for chapter in reversed(project.get("chapters", [])[:index]):
        if not isinstance(chapter, dict) or not str(chapter.get("content", "")).strip():
            continue
        if PAYOFF.search(str(chapter.get("content", ""))):
            break
        dry += 1
    if dry <= settings["payoff_gap"]:
        return []
    return [_issue(
        "low",
        f"已连续 {dry} 章没有明显的兑现或爽点",
        "安排一次小胜、收获或反转，兑现前面积累的期待",
        "",
        category="爽点节奏",
    )]


def _issue(severity: str, message: str, suggestion: str, quote: str, *, category: str = "等级体系") -> dict[str, Any]:
    return {
        "severity": severity,
        "category": category,
        "message": message,
        "suggestion": suggestion,
        "evidence": [quote[:60]] if quote else [],
        "source": "power_system",
    }
