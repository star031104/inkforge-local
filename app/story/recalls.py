"""What a chapter says happened before, next to what the book really says.

上回在塘埂上我问过你大潮哪天来 sounds right and fails nobody, although no chapter
holds that question.  Summaries cannot settle it: they leave most of a scene
out.  For every sentence that calls something back, the closest passages of
the earlier prose are looked up, so that the claim is read against the text.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from app.story.epistemics import _active_character_names
from app.story.evidence import split_draft_units
from app.story.memory import terms

_RECALL = re.compile(
    r"上回|上次|上一回|那回|那次|前回|头回|早先|先前|早前|前几日|前些日子|前日|前天|昨日|昨天|昨夜|昨晚|前夜|"
    r"[一二两三四五六七八九十几]{1,3}(?:日|天|夜)前|说过|问过|答应过|讲过|交代过|提过|见过|给过|许过|还记得|当初"
)
_QUESTION = re.compile(r"(?:没有|没|吗|么)[？?]")
MAX_RECALLS = 6
MIN_WORDS = 5
PASSAGES = 2
PASSAGE_CHARS = 90


def _words(text: str, names: set[str]) -> set[str]:
    return {word for word in terms(text) if len(word) >= 2 and not any(word in name for name in names)}


def _names(project: dict[str, Any]) -> set[str]:
    cast = [item for item in project.get("characters", []) if isinstance(item, dict)]
    return {str(item.get("name", "")).strip() for item in cast} | _active_character_names(
        project, " ".join(str(item.get("name", "")) for item in cast)
    )


def recall_sentences(draft: str, names: set[str], limit: int = MAX_RECALLS) -> list[tuple[str, str]]:
    """``(id, sentence)`` of the sentences that call an earlier scene back."""
    found = [
        (unit, sentence) for unit, _start, sentence in split_draft_units(draft)
        if _RECALL.search(sentence) and not _QUESTION.search(sentence) and len(_words(sentence, names)) >= MIN_WORDS
    ]
    # Something said to have been said or asked is what readers check first.
    found.sort(key=lambda row: bool(re.search(r"上回|上次|说过|问过|答应过|交代过", row[1])), reverse=True)
    return found[:limit]


def closest_passages(project: dict[str, Any], index: int, sentences: list[str]) -> list[list[tuple[int, str]]]:
    """For each sentence, the earlier passages that share its rarest words."""
    names = _names(project)
    asked = [_words(sentence, names) for sentence in sentences]
    wanted = set().union(*asked)
    passages: list[tuple[int, str, set[str]]] = []
    for number, chapter in enumerate(project.get("chapters", [])[:index], start=1):
        content = str(chapter.get("content", "") or "")
        # Only the words asked for are looked up, so a long book stays quick.
        here = [word for word in wanted if word in content]
        units = [sentence for _unit, _start, sentence in split_draft_units(content)] if here else []
        for position in range(len(units)):
            passage = "".join(units[position: position + 2])
            if words := {word for word in here if word in passage}:
                passages.append((number, passage, words))
    seen = Counter(word for _number, _text, words in passages for word in words)
    total = len(passages) or 1
    results = []
    for own in asked:
        scored = sorted(
            (
                (sum(math.log(1 + total / seen[word]) for word in own & words), number, text)
                for number, text, words in passages if own & words
            ),
            reverse=True,
        )
        picked: list[tuple[int, str]] = []
        for _score, number, text in scored:
            if any(text[:20] in other or other[:20] in text for _number, other in picked):
                continue
            picked.append((number, text))
            if len(picked) == PASSAGES:
                break
        results.append(picked)
    return results


def render_recalls(project: dict[str, Any], index: int, draft: str) -> str:
    """Each callback of the draft with the closest earlier text under it."""
    rows = recall_sentences(draft, _names(project)) if index else []
    lines = []
    for (unit, sentence), passages in zip(rows, closest_passages(project, index, [text for _unit, text in rows]), strict=True):
        lines.append(f"[{unit}] {sentence[:120]}")
        lines += [f"  第{number}章原文：{text[:PASSAGE_CHARS]}" for number, text in passages] or ["  前文没有相近的句子"]
    return "\n".join(lines)
