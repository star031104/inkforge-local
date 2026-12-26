"""A second look at a volume's contract, synopsis and turning points.

Each step is planned with the whole book in view, which invites three faults
no format check can see: an answer that belongs to a later volume, an event
an earlier volume already finished, and turning points that are all records
being found.  The faulty lines are named and asked for once more; the version
with fewer of them is kept, and planning never stops here.
"""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any

from app.planning.retelling import repeat_notes, retold, told_sentences
from app.planning.reveals import known_words, leak_notes, leaks, split_answers
from app.planning.validation import _chinese_bigrams, character_name_bigrams
from app.llm.structured_output import PLAN
from app.story.chapter_moves import about_records
from app.story.clock import clock_problems

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

CONTRACT_TEXTS = (
    "goal", "conflict", "ending_state", "bridge_to_next", "irreversible_change", "character_choice", "new_story_question",
)
DETAIL_LISTS = ("turning_points", "subplots", "must_keep")
# A list may lose the line that gives an answer away while this many stay.
KEEP_AT_LEAST = {"turning_points": 3, "subplots": 1, "must_keep": 2}
RECORD_SENTENCES = 1


@dataclass(frozen=True)
class VolumeScope:
    """What one volume may not say yet, and what it may not say again."""

    kept: list[dict[str, Any]]
    told: list[str]
    known: set[str]
    names: set[str]

    def leaks(self, texts: Iterable[Any]) -> list[tuple[dict[str, Any], str]]:
        return leaks(texts, self.kept, self.known)

    def notes(self, texts: list[Any]) -> list[str]:
        return leak_notes(self.leaks(texts)) + repeat_notes(retold(texts, self.told, self.names)) + clock_problems(texts)


def volume_scope(
    project: dict[str, Any], answers: Any, spec: dict[str, int], total: int, earlier: list[dict[str, Any]]
) -> VolumeScope:
    _due, kept, _told = split_answers(answers, int(spec["chapter_start"]), int(spec["chapter_end"]), total)
    # Whoever only the answers name has to be met before he is unmasked: who he is gives nothing away.
    met = {
        word for item in answers or [] if isinstance(item, dict) for person in item.get("newcomers") or []
        for word in _chinese_bigrams(f"{person.get('identity', '')}{person.get('name', '')}")
    }
    return VolumeScope(kept, told_sentences(earlier), known_words(project) | met, character_name_bigrams(project))


def without_leaks(details: dict[str, Any], scope: VolumeScope) -> tuple[dict[str, Any], list[str]]:
    """``(details, notes)`` without the lines that still give a later answer away, as long as enough of them stay.

    One subplot that named the culprit too early moved two answers to the
    middle of the book, and the second half had nothing left to find out.
    """
    kept, notes = {**details}, []
    for key, least in KEEP_AT_LEAST.items():
        for line in list(kept.get(key) or []):
            if len(kept[key]) > least and scope.leaks([line]):
                kept[key] = [other for other in kept[key] if other is not line]
                notes.append(f"去掉一条提前说出谜底的内容：{str(line)[:60]}")
    return kept, notes


def record_notes(texts: list[Any], what: str) -> list[str]:
    """Name the lines that turn on documents when there are more than one."""
    found = [str(text).strip() for text in texts if about_records(text)]
    if len(found) <= RECORD_SENTENCES:
        return []
    listed = "；".join(f"“{text[:50]}”" for text in found)
    return [
        f"{what}里有 {len(found)} 处靠簿册、记录、抄件成立：{listed}。最多留一处，其余改成人在现场做了收不回来的事，或者当场出了事"
    ]


async def revise_step(
    completion: Completion,
    settings: dict[str, Any],
    messages: list[dict[str, str]],
    result: dict[str, Any],
    key: str,
    problems_of: Callable[[dict[str, Any]], list[str]],
    *,
    validate: Callable[[dict[str, Any]], None],
    max_tokens: int,
    token_ceiling: int,
) -> tuple[dict[str, Any], list[str]]:
    """``result`` with fewer problems when one more call manages that."""
    problems = problems_of(result[key])
    if not problems:
        return result, []
    request = {"role": "user", "content": (
        "上一版如下：\n" + json.dumps({key: result[key]}, ensure_ascii=False)
        + "\n需要改正：\n" + "\n".join(f"- {text}" for text in problems)
        + "\n只改有问题的句子，其余照旧，完整返回全部字段，只输出闭合 JSON。"
    )}
    try:
        revised, notes = await completion(
            settings, [*messages, request], temperature=0.45, max_tokens=max_tokens,
            timeout_seconds=240, validate=validate, token_ceiling=token_ceiling, think=PLAN,
        )
    except (ValueError, KeyError, TypeError) as exc:
        return result, [f"有 {len(problems)} 处需要改正但没有改成，沿用上一版：{str(exc)[:120]}"]
    if len(problems_of(revised[key])) < len(problems):
        return revised, notes
    return result, notes
