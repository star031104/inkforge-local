"""The scene in which the book gives an answer is the one that chapter is there for.

是谁把宋九推下望潮台 had been asked for twenty-five chapters.  In one of four plans the keeper said it in a scene of
ordinary size, to people who had nothing against it, and the man he named came in one scene later to deny it: that was
the scene the plan had marked, so the exchange was worked out for neither of them.
"""
from __future__ import annotations

import re
from typing import Any

from app.planning.scenes import MAIN, scene_beat
from app.planning.validation import _chinese_bigrams, character_name_bigrams
from app.story.cast import card_names, names_of
from app.story.core_facts import CHOICE
from app.story.lead_names import lead_of

# What happens tells the answer; what the reader is to understand by it often says it once more in the next scene.
_HAPPENS, _TOLD = ("choice", "outcome", "by"), ("choice", "outcome", "by", "tells")
# With so much of it, and so much more than the scene the plan has marked, it is told there and nowhere else.
ENOUGH, CLEARLY = 10, 1.3
ORDINARY = "普通"
_PART = re.compile(r"[，。；：、,;:]+")


def due_answers(project: dict[str, Any], number: int) -> list[dict[str, Any]]:
    """The mysteries that chapter ``number`` is to solve; what somebody will decide is none."""
    answers = ((project.get("planning") or {}).get("master") or {}).get("mystery_answers")
    return [
        item for item in answers if isinstance(item, dict) and int(item.get("reveal_chapter") or 0) == number and str(item.get("truth", "") or "").strip()
        and not CHOICE.search(str(item.get("question", "") or ""))
    ] if isinstance(answers, list) else []


def answer_scene(project: dict[str, Any], index: int, scenes: list[dict[str, str]]) -> tuple[int, dict[str, Any]]:
    """The number of the scene that tells what the chapter is to solve, and the mystery; ``(0, {})`` where none clearly does."""
    names, marked = character_name_bigrams(project), [number for number, scene in enumerate(scenes, start=1) if MAIN in scene.get("size", "")]
    for answer in due_answers(project, index + 1):
        words = _chinese_bigrams(str(answer["truth"])) - names

        def told(scene: dict[str, str], words: set[str] = words) -> int:
            happens, said = (len(words & _chinese_bigrams("；".join(scene.get(key, "") for key in keys))) for keys in (_HAPPENS, _TOLD))
            return 2 * happens + said

        shares = list(map(told, scenes))
        best = max(range(1, len(scenes) + 1), key=lambda number: (shares[number - 1], -number), default=0)
        if best and shares[best - 1] >= ENOUGH and (not marked or best in marked or shares[best - 1] >= CLEARLY * max(shares[number - 1] for number in marked)):
            return best, answer
    return 0, {}


def _stands_in_the_way(project: dict[str, Any], scene: dict[str, str]) -> set[str]:
    names = card_names(project)
    parts = [part.strip().casefold() for part in _PART.split(scene.get("obstacle", ""))]
    return {name for alias, name in names.items() if any(part.startswith(alias) for part in parts) or scene.get("starts", "").casefold() == alias}


def told_beside(project: dict[str, Any], index: int, scenes: list[dict[str, str]]) -> str:
    """What is wrong with a plan in which the answer is told in one scene and another one has the room; empty when all is well."""
    number, answer = answer_scene(project, index, scenes)
    marked = [place for place, scene in enumerate(scenes, start=1) if MAIN in scene.get("size", "")]
    if not number or number in marked or not marked:
        return ""
    main, names = marked[0], card_names(project)
    accused = {name for alias, name in names.items() if len(alias) > 1 and alias in str(answer["truth"]).casefold()} - {*names_of(lead_of(project))}
    late = sorted((accused & _stands_in_the_way(project, scenes[main - 1])) - _stands_in_the_way(project, scenes[number - 1])) if main > number else []
    return (
        f"“{answer['question']}”读者等了很久，第 {number} 场把它说破，轻重却是“{scenes[number - 1].get('size') or ORDINARY}”，“{MAIN}”给了第 {main} 场。"
        f"说破的那一场才是重头戏：{number}.size 写“{MAIN}”，{main}.size 写“{ORDINARY}”"
        + (f"。{late[0]}到第 {main} 场才来不认：让他在第 {number} 场就在跟前，当面不认，{number}.obstacle 写他拿什么不认；"
           f"第 {main} 场从说破以后往下走，不把同一番话再争一遍" if late else "")
    )


def with_answer_first(project: dict[str, Any], index: int, plan: dict[str, Any]) -> dict[str, Any]:
    """The plan with the most room for the scene that tells the answer, and ``answer_scene``, its number."""
    scenes = [scene for scene in plan.get("scenes") or [] if isinstance(scene, dict)]
    number, _answer = answer_scene(project, index, scenes)
    if not number or not any(scene.get("size") for scene in scenes):
        return plan
    sized = [
        {**scene, "size": MAIN if place == number else ORDINARY if MAIN in scene.get("size", "") else scene.get("size", "")}
        for place, scene in enumerate(scenes, start=1)
    ]
    return {**plan, "scenes": sized, "scene_beats": list(map(scene_beat, sized)), "answer_scene": number}
