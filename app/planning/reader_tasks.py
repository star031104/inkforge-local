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
from app.story.cast import cast_names

# A clause is on the page when this share of its pairs of characters is; the ones the critics
# found missing had none to a sixth of them, and most of those they found had a third and more.
TOLD = 0.2
# A scene's plan speaks of something when it has this share of it.
SPOKEN_OF = 0.3
FEWEST_PAIRS = 4
# What a scene has to make clear besides its own business needs lines of its own.
ROOM_PER_TASK, MOST_ROOM = 0.25, 1.5
FEWEST_CHARS = 320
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
