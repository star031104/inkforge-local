"""Find what a plan tells a second time.

A later volume is planned with the earlier ones in view, and the easiest thing
to write is their result again: the debt is paid once more, the witness speaks
once more.  Whole fields differ enough to pass a similarity check, so clauses
are compared with the sentences that already told the event.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.planning.validation import _chinese_bigrams

CLAUSE_WORDS, CLAUSE_SHARE = 5, 0.7
SENTENCE_WORDS, SENTENCE_SHARE = 8, 0.55
SCENE_WORDS, SCENE_SHARE = 14, 0.28
MATTER_WORDS, MATTER_SHARE = 9, 0.25
_NUMERAL = re.compile(r"[零一二两三四五六七八九十百千万半]")
_SENTENCE = re.compile(r"[^。；！？\n]+")
_CLAUSE = re.compile(r"[^，、：:。；！？\n]+")
TOLD_FIELDS = ("synopsis", "goal", "ending_state", "irreversible_change")
TOLD_LISTS = ("turning_points", "subplots")


def _words(text: str, ignore: set[str]) -> set[str]:
    """Bigrams without names and numbers: every chapter may say 一百一十八 again."""
    return {pair for pair in _chinese_bigrams(text) if not _NUMERAL.search(pair)} - ignore


def told_sentences(volumes: Iterable[dict[str, Any]]) -> list[str]:
    """Every sentence in which an earlier volume says what happens in it."""
    found: list[str] = []
    for volume in volumes:
        texts = [str(volume.get(key, "") or "") for key in TOLD_FIELDS]
        texts += [str(item) for key in TOLD_LISTS for item in volume.get(key, []) if isinstance(volume.get(key), list)]
        texts += [str(item.get("event", "")) for item in volume.get("beats", []) if isinstance(item, dict)]
        found += [part.strip() for text in texts for part in _SENTENCE.findall(text) if len(part.strip()) >= 6]
    return list(dict.fromkeys(found))


def _covered(text: str, told: list[set[str]], ignore: set[str], least: int, share: float) -> bool:
    words = _words(text, ignore)
    return len(words) >= least and any(len(words & other) >= share * len(words) for other in told)


def retold(
    texts: Iterable[Any], told: list[str], ignore: set[str], *, words: int = CLAUSE_WORDS, share: float = CLAUSE_SHARE
) -> list[str]:
    """The sentences and clauses that repeat something ``told`` already contains.

    ``words`` and ``share`` are what a clause has to have in common with one
    told sentence; a short list of single events may be read more strictly.
    """
    known = [_words(sentence, ignore) for sentence in told]
    found: list[str] = []
    for text in texts if known else []:
        for sentence in _SENTENCE.findall(str(text or "")):
            if _covered(sentence, known, ignore, SENTENCE_WORDS, SENTENCE_SHARE):
                found.append(sentence.strip())
                continue
            found += [
                clause.strip() for clause in _CLAUSE.findall(sentence)
                if _covered(clause, known, ignore, words, share)
            ]
    return list(dict.fromkeys(found))


def same_scene(left: str, right: str, ignore: set[str]) -> bool:
    """Whether two chapters stage the same moment: the same steps, the same rope, the same broken lamp.

    Two accidents told in other words are far apart as sentences; what they
    share is most of the things on stage, so scene and event are compared together.
    """
    first, second = _words(left, ignore), _words(right, ignore)
    shared = len(first & second)
    return shared >= SCENE_WORDS and shared >= SCENE_SHARE * min(len(first), len(second))


def one_matter(left: str, right: str, ignore: set[str]) -> bool:
    """Whether two items of a plan, an answer and a turning point, are about the same event."""
    first, second = _words(left, ignore), _words(right, ignore)
    shared = len(first & second)
    return shared >= MATTER_WORDS and shared >= MATTER_SHARE * min(len(first), len(second))


def repeat_notes(found: list[str], limit: int = 8) -> list[str]:
    if not found:
        return []
    listed = "；".join(f"“{text[:50]}”" for text in found[:limit])
    return [
        f"前面各卷已经写过这些：{listed}。已经发生的事不能再发生一次，换成它带来的后果，或者本卷自己的新事件；"
        "前面只是预告、到本卷才真正发生的，就写清当场发生了什么"
    ]


def without_retelling(
    items: list[str], told: list[str], ignore: set[str], keep: int, *, share: float = 0.0
) -> tuple[list[str], list[str]]:
    """``(kept, dropped)`` list entries; at least ``keep`` entries always stay.

    ``share`` asks for more than the usual overlap: a thread that goes on
    under its old name repeats half of its words and still says how it ends.
    """
    dropped: list[str] = []
    kept = list(items)
    known = [_words(sentence, ignore) for sentence in told]
    for item in items:
        if len(kept) <= keep:
            break
        sentences = [part for part in _SENTENCE.findall(item) if part.strip()]
        repeated = [
            part for part in sentences if (
                _covered(part, known, ignore, CLAUSE_WORDS, share) if share else retold([part], told, ignore) == [part.strip()]
            )
        ]
        if sentences and len(repeated) == len(sentences):
            kept.remove(item)
            dropped.append(item)
    return kept, dropped


def trim_retelling(text: str, told: list[str], ignore: set[str], minimum: int) -> str:
    """Drop whole sentences that only repeat, as long as ``minimum`` characters remain."""
    parts = re.findall(r"[^。；！？\n]+[。；！？\n]?", str(text or ""))
    result = "".join(parts)
    for part in parts:
        bare = part.rstrip("。；！？\n").strip()
        if retold([bare], told, ignore) == [bare] and len(result) - len(part) >= minimum:
            result = result.replace(part, "", 1)
    return result.strip()
