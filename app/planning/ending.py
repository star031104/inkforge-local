"""The end of the book as the volumes have left it.

The bible writes the ending before any volume is planned.  When the last
volume gets its chapters, two things have often happened to it.  A reading of
the volumes found a sentence that does not hold, a debt of forty strings torn
up for one last wage, and put it right in the volume only.  And an answer the
ending tells, the old drummer says whom he saw, has got a day of its own
before the climax.  The sheet then owed both versions and told the secret
twice; the reader of the sheet saw that it may come out only once, and made
the chapter it belonged to keep silent.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.planning.validation import _chinese_bigrams, character_name_bigrams

# The volume speaks for the ending when it holds this much of what the bible wrote.
SAME_ENDING = 0.5
# A sentence tells an answer again when so much of it stands in the answer and in the turns of the volume.
TOLD_AGAIN = 0.4
_SENTENCE = re.compile(r"[^。；;！？\n]+")
_SAYS = re.compile(r"说出|说破|说明|说清|讲出|讲明|道出|供出|指认|作证|承认|揭开|揭破|点破|点名")
_THAT_DAY = re.compile(r"^[^，、]{0,8}(?:当夜|当天|当日|当晚)")


def _told_before(sentence: str, answers: Iterable[dict[str, Any]], turns: str, people: list[str], names: set[str]) -> bool:
    """Whether the sentence only has somebody say what an earlier chapter has already brought out."""
    here = [name for name in people if name in sentence]
    words = _chinese_bigrams(sentence) - names
    if not here or not words or not _SAYS.search(sentence):
        return False
    return any(
        all(name in f"{answer.get('truth', '')}{turns}" for name in here)
        and any(name in str(answer.get("truth", "")) for name in here)
        and len(words & _chinese_bigrams(f"{answer.get('truth', '')}。{turns}")) >= TOLD_AGAIN * len(words)
        for answer in answers
    )


def settled_ending(project: dict[str, Any], volume: dict[str, Any], after: int) -> str:
    """The ending the last chapters are planned on; ``after`` is the first chapter behind the climax.

    What happens on the day itself stands in one sentence, in front of what comes of it.
    """
    master = project.get("planning", {}).get("master", {})
    written, agreed = (str(item.get("ending_state", "") or "").strip() for item in (master, volume))
    names = character_name_bigrams(project)
    words = _chinese_bigrams(written) - names
    text = agreed if words and len(words & _chinese_bigrams(agreed)) >= SAME_ENDING * len(words) else written or agreed
    sentences = [part.strip() for part in _SENTENCE.findall(text) if part.strip()]
    people = [
        name for item in project.get("characters", []) if isinstance(item, dict)
        for name in (str(item.get("name", "")).strip(), *map(str, item.get("aliases") or [])) if len(name) >= 2
    ]
    told = [item for item in master.get("mystery_answers", []) if 0 < int(item.get("reveal_chapter") or 0) < after]
    turns = "。".join(str(item) for item in volume.get("turning_points", []))
    later = [part for part in sentences[1:] if not _told_before(part, told, turns, people, names)]
    day = [*sentences[:1], *(part for part in later if _THAT_DAY.search(part))]
    return "".join(f"{part}。" for part in ("；".join(day), *(part for part in later if part not in day)) if part)


def settle_ending(project: dict[str, Any], volume: dict[str, Any], after: int) -> None:
    """Bible and last volume with one ending between them."""
    if text := settled_ending(project, volume, after):
        project["planning"].setdefault("master", {})["ending_state"] = volume["ending_state"] = text
