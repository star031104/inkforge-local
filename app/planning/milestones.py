"""What a volume sets out to do and none of its turning points mentions.

宋九连续实测满十五天，推算出大潮早一个多时辰 is the goal of a volume and the state
it ends in, yet whoever plans the chapters is only held to the turning points,
and every chapter but the last is told not to fulfil the goal.  So nobody ever
finishes the fifteen days, and the book acts on a result no chapter brings.
The program finds such a goal and hands it out like a turning point.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.planning.validation import _chinese_bigrams

# How a duty that hands out a goal begins.
GOAL_DUTY = "本卷要做成的事"
MAX_GOALS = 3
MIN_CLAUSE = 5
# A clause is spoken for when one text that has its place says this much of it.
SPOKEN_FOR = 0.4
# An event tells of a goal when it holds this much of one of its clauses.
TOLD = 0.3
_SENTENCE = re.compile(r"[^。；！？\n]+")
_PART = re.compile(r"[^，。；：！？\n]+")
_CLAUSE = re.compile(r"[^，、。；：！？\n]+")
_JOINT = re.compile(r"^(?:并且?|而且|再|又|然后|最终|最后|从而|以及)(?=[\u4e00-\u9fff]{4})")
# 右手仍未痊愈 is how things stay, not something somebody brings about.
_STAYS = re.compile(r"仍|尚未|还没|还未|没有|依旧|照旧|不再|未愈|未能|继续|无法|不得|不许|不能|不敢|不提|不说|不交|否则|只[在有剩]")
# 手里有实测私簿、旧闸水痕和缺页登记 is what other events have brought him: one chapter told to
# bring it about hands over again what the next one is there for.
_HOLDS = re.compile(r"^[^，。；：成变]{0,4}?(?:手[里中上头]|身上|怀里|身边)(?:已经?|只|还)?(?:有|握|攥|留|存|多了)")
# 满十五天 can be looked for in an event; 让一个人相信他 is told in words of its own.
_COUNTED = re.compile(r"[二三四五六七八九十百千半\d]|一个多")


def _clauses(sentence: str, names: set[str]) -> list[set[str]]:
    words = [_chinese_bigrams(clause) - names for clause in _CLAUSE.findall(sentence) if not _STAYS.search(clause)]
    return [item for item in words if len(item) >= MIN_CLAUSE]


def _share(words: set[str], text: set[str]) -> float:
    return len(words & text) / len(words)


def unplaced_goals(volume: dict[str, Any], placed: Iterable[Any], names: set[str], limit: int = MAX_GOALS) -> list[str]:
    """What no placed text speaks for in the goal, then in the last state, a line for each sentence.

    Only the open part of a sentence is handed out.  A goal that also named
    the climax and the sentence behind it went to the last chapter as a whole,
    which then told the volume over again.
    """
    told = [_chinese_bigrams(str(text)) for text in placed]
    found: list[str] = []
    for key in ("goal", "ending_state"):
        for sentence in _SENTENCE.findall(str(volume.get(key, "") or "")):
            open_parts = _open_parts(sentence, told, names)
            if open_parts:
                found.append(_JOINT.sub("", "，".join(open_parts)))
                told.append(_chinese_bigrams(sentence))
    return found[:limit]


def _open_parts(sentence: str, told: list[set[str]], names: set[str]) -> list[str]:
    """The parts of a sentence no text speaks for, with those too short to be judged; nothing when all is told."""
    parts, untold = [], False
    for part in _PART.findall(sentence):
        if _HOLDS.match(part.strip()):
            continue
        clauses = _clauses(part, names)
        missing = any(all(_share(clause, text) < SPOKEN_FOR for text in told) for clause in clauses)
        untold = untold or missing
        if missing or not clauses:
            parts.append(part.strip())
    return parts if untold else []


def tells_goal(text: str, goal: str, names: set[str]) -> bool:
    """Whether a planned event brings a goal its chapter has taken on; only an amount can be looked for by its words."""
    words = _chinese_bigrams(text)
    counted = [clause for part in _CLAUSE.findall(goal) if _COUNTED.search(part) for clause in _clauses(part, names)]
    return not counted or any(_share(clause, words) >= TOLD for clause in counted)
