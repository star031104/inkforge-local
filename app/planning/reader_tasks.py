"""Which scene of a chapter tells the reader what.

Every step of the plot had its scene in the plan; what the reader has to
understand had none.  In twenty plans two thirds of it stood in no scene, and
a chapter written scene by scene showed each scene the same list of tasks,
which each left to another: five first drafts told it only in part, and a man
out of another time was never called one.  So a scene of the plan says what
the reader understands after it, and the plan is asked again about whatever
has no scene.  What its scene leaves out is asked for until it stands on the
page, and in the last scene for good.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.planning.comparisons import closing_words
from app.planning.danger import danger_passage, greatest_danger, tells
from app.planning.scenes import normalize_scenes, scene_beat
from app.planning.validation import _chinese_bigrams
from app.story.anchors import lead_past, touches
from app.story.calendar import days_between, find_dates, parse_story_dates
from app.story.cast import cast_names
from app.story.matters import chapter_day

# A clause is on the page when this share of its pairs of characters is; the ones the critics
# found missing had none to a sixth of them, and most of those they found had a third and more.
TOLD = 0.2
# A scene's plan speaks of something when it has this share of it.
SPOKEN_OF = 0.3
FEWEST_PAIRS = 4
# What a scene has to make clear besides its own business needs lines of its own.
ROOM_PER_TASK, MOST_ROOM = 0.25, 1.5
FEWEST_CHARS = 320
# The first word about a day has explained it when it names whose day it is and this share of what happens on it.
EXPLAINED = 0.3
# 昨夜又量了一道, 第三夜, 断了一夜: a word about the days nobody saw.
_BETWEEN = re.compile(r"[昨前][天日夜晚]|[这那][几两三][天日夜晚]|第[一二三四五六七八九十百零\d]+[天日夜晚]|[夜天日]{2}|连着|照旧|照样|断了|落下")
_BRACKETS = re.compile(r"（[^（）]*）|\([^()]*\)")


@dataclass(frozen=True)
class ReaderTask:
    text: str
    told: Callable[[str], bool]
    near: Callable[[str], float]


def _longest_first(project: dict[str, Any]) -> list[str]:
    return sorted(cast_names(project), key=len, reverse=True)


def _learned(part: str, names: list[str]) -> ReaderTask | None:
    """One thing from the route's list of what the reader gets to know."""
    def pairs(text: str) -> set[str]:
        for name in names:
            text = text.replace(name, "|")
        return _chinese_bigrams(text)

    plain = _BRACKETS.sub("", part)
    clauses = [found for clause in plain.split("，") if len(found := pairs(clause)) >= FEWEST_PAIRS]
    if not clauses:
        return None
    whole = set().union(*clauses)

    def told(text: str) -> bool:
        there = pairs(text)
        return all(len(clause & there) >= TOLD * len(clause) for clause in clauses)

    return ReaderTask(part, told, lambda text: len(whole & pairs(text)) / len(whole))


def _named(text: str, there: Callable[[str], bool]) -> ReaderTask:
    return ReaderTask(text, there, lambda beat: float(there(beat)))


def _chore(line: str, what: str, asked: str) -> ReaderTask:
    """Work or a deadline the days since the last chapter have passed over."""
    words = _chinese_bigrams(what)

    def near(text: str) -> float:
        return len(words & _chinese_bigrams(text)) / max(1, len(words))

    return ReaderTask(line, lambda text: near(text) >= TOLD and bool(_BETWEEN.search(text) or "已经过了" in asked), near)


def _names_day(text: Any, day: Any) -> bool:
    return any(date.exact and (date.month, date.day) == (day.month, day.day) for date, _start, _end in find_dates(text))


def _explains(event: str, names: set[str]) -> Callable[[str], bool]:
    people, words = [name for name in names if name in event], _chinese_bigrams(event)
    return lambda text: all(name in text for name in people) and len(words & _chinese_bigrams(text)) >= EXPLAINED * len(words)


def first_told(project: dict[str, Any], index: int, planned: str, lesson: str = "") -> str:
    """The day chapter ``index + 1`` is the first to speak of, and what the reader has to be told about it.

    Everybody in the book knows what 六月三十 is.  A first chapter that closes
    on 六月三十，四十贯，还剩五十七天 and never says who wants the money tells
    its reader nothing.
    """
    written = [str(chapter.get("content", "") or "") for chapter in project.get("chapters", [])[:index]]
    elsewhere, names, today = f"{lesson}\n{danger_passage(project)}", cast_names(project), chapter_day(project, index)
    for item in project.get("planning", {}).get("fixed_dates", []) or []:
        written_as, event = (str(item.get(key, "") or "").strip() for key in ("date", "event")) if isinstance(item, dict) else ("", "")
        day = next((date for date in parse_story_dates(written_as) if date.exact), None) if event else None
        if day is None or not _names_day(planned, day) or _names_day(elsewhere, day):
            continue
        if (days_between(today, written_as) or 0) <= 0 and today:
            continue  # what happens today or happened long ago is told by the chapter itself
        if any(_names_day(text, day) for text in written) or _explains(event, names)("\n".join(written)):
            continue
        return f"{written_as}是什么日子：{event}（书里第一次说到，让读者看明白是谁、为了什么、到那天办不成会怎样）"
    return ""


def reader_tasks(project: dict[str, Any], index: int, chapter: dict[str, Any]) -> list[ReaderTask]:
    """What chapter ``index + 1`` has to make its reader understand, thing by thing."""
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    route = chapter.get("route") if isinstance(chapter.get("route"), dict) else {}
    names, longest_first = cast_names(project), _longest_first(project)
    parts = [part.strip(" ，、") for part in re.split(r"[；。\n]", str(route.get("reader_learns", "") or ""))]
    tasks = [task for part in parts if (task := _learned(part, longest_first))]
    if plan.get("danger") and (known := greatest_danger(project))[0]:
        _line, clause, direction = known
        day = closing_words(project)
        tasks.append(ReaderTask(
            f"{danger_passage(project).rstrip('。；')}（差多少、那天谁会在那里，都说清）",
            lambda text: tells(text, clause, direction, day),
            lambda beat: float(tells(beat, clause, direction)),
        ))
    past = lead_past(project)
    if index and plan.get("past") and past:
        tasks.append(_named(
            f"他想起自己的旧事：{past['text']}（一两句念头或一个动作，因此多犹豫一下，或者反而快一步）",
            lambda text: touches(text, past, names),
        ))
    if explain := str(plan.get("explain", "") or ""):
        event = explain.partition("：")[2].partition("（")[0]
        tasks.append(_named(explain, _explains(event, names)))
    for line in plan.get("owed") or []:
        what, _colon, asked = str(line).partition("：")
        tasks.append(_chore(str(line), what, asked))
    recall = str(plan.get("recall", "") or "")
    for anchor in project.get("planning", {}).get("master", {}).get("reader_anchors", []) if recall else []:
        words = [word for word in anchor["words"] if word not in names]
        if words and recall.startswith(anchor["text"]):
            tasks.append(_named(
                f"{anchor['text']}（一个动作、一样东西或一句话带到）",
                lambda text, words=words: any(word in text for word in words),
            ))
            break
    return tasks


def _scene_of(task: ReaderTask, scenes: list[dict[str, str]]) -> int:
    """The number of the scene whose plan speaks of it most; 0 when none does."""
    shares = [task.near(scene_beat(scene)) for scene in scenes]
    best = max(shares, default=0.0)
    return shares.index(best) + 1 if best >= SPOKEN_OF else 0


def unplaced(project: dict[str, Any], index: int, plan: dict[str, Any]) -> list[str]:
    """What chapter ``index + 1`` has to tell its reader and no scene of ``plan`` speaks of."""
    chapter = {**project["chapters"][index], "plan": plan}
    scenes = normalize_scenes(plan.get("scenes"))
    return [task.text for task in reader_tasks(project, index, chapter) if not _scene_of(task, scenes)]


def _wakes_as_another(index: int, chapter: dict[str, Any]) -> str:
    """The task of the very first scene, when the lead wakes up in the life of somebody else."""
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    return "" if index else str(plan.get("past", "") or "").strip()


def scene_lengths(
    project: dict[str, Any], index: int, chapter: dict[str, Any], scenes: list[dict[str, str]], target: int,
) -> list[int]:
    """The chapter's length shared out: a scene that has more to make clear gets more of it."""
    placed = [_scene_of(task, scenes) for task in reader_tasks(project, index, chapter)]
    weights = [min(MOST_ROOM, 1 + ROOM_PER_TASK * placed.count(number)) for number in range(1, len(scenes) + 1)]
    if scenes and _wakes_as_another(index, chapter):
        weights[0] = MOST_ROOM
    return [max(FEWEST_CHARS, round(target * weight / sum(weights))) for weight in weights]


def reader_note(
    project: dict[str, Any], index: int, chapter: dict[str, Any], scenes: list[dict[str, str]], number: int, written: str = "",
) -> str:
    """What scene ``number`` makes clear to the reader, after what ``written`` has told."""
    lines = []
    if number == 1 and (shock := _wakes_as_another(index, chapter)):
        lines.append(f"这一场要做到：{shock}。")
    left = [task for task in reader_tasks(project, index, chapter) if not task.told(written)]
    placed = [_scene_of(task, scenes) for task in left]
    own = scenes[number - 1].get("tells", "")
    lesson = _learned(own, _longest_first(project))
    here = [own] if lesson and not lesson.told(written) else []
    here += [task.text for task, scene in zip(left, placed, strict=True) if scene == number and task.near(own) < SPOKEN_OF]
    missed = [task.text for task, scene in zip(left, placed, strict=True) if scene < number]
    if here:
        lines.append(f"这一场还要让读者弄明白：{'；'.join(here)}。")
    if missed:
        lines.append(f"读者到这里还没有弄明白：{'；'.join(missed)}。" + (
            "这是最后一场，要在这里讲清楚；前面已经写明白的不再说。" if number == len(scenes) else
            "这一场里正好碰得上就讲清楚；要等后面的场才查出来、才发生的，这里不提。"
        ))
    if here or missed:
        lines.append("讲清楚靠他的一个念头、一句话或一个动作，不停下来讲解。")
    return "\n".join(lines)
