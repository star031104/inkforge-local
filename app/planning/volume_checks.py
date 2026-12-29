"""A second look at a volume's contract, synopsis and turning points.

Each step is planned with the whole book in view, which invites faults no
format check can see: an answer that belongs to a later volume, an event an
earlier volume already finished, turning points that are all records being
found, one that does not say on which day it happens, and an answer due in
this volume that none of them brings.  The faulty lines are named and asked
for once more; the version with fewer of them is kept, and planning never
stops here.
"""
from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any

from app.planning.retelling import repeat_notes, retold, told_sentences
from app.planning.reveals import known_words, leak_notes, leaks, split_answers
from app.planning.validation import _chinese_bigrams, character_name_bigrams
from app.llm.structured_output import PLAN
from app.planning.schedule import long_silence
from app.story.calendar import find_dates, leading_date, parse_story_dates, span_text
from app.story.chapter_moves import about_records
from app.story.clock import clock_problems
from app.story.core_facts import authors_words, both_claimed

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

CONTRACT_TEXTS = (
    "goal", "conflict", "ending_state", "bridge_to_next", "irreversible_change", "character_choice", "new_story_question",
)
DETAIL_LISTS = ("turning_points", "subplots", "must_keep")
# A list may lose the line that gives an answer away while this many stay.
KEEP_AT_LEAST = {"turning_points": 3, "subplots": 1, "must_keep": 2}
RECORD_SENTENCES = 1
# Who has what against whom: a book in which every scene is got through that way had them thirteen times in one contract, another one twice.
_HOLDS = re.compile(r"把柄|拿捏|钳制|要挟|反制|挟制|拿住[他她]|被[^，。；]{0,6}拿住|[握攥捏]着[^，。；]{0,6}(?:短处|旧事|秘密)")
MOST_HOLDS = 3
# A turning point brings an answer when it says this much of it, names aside: 0.16 and more where it did, 0.09 at most where not.
ANSWER_TOLD = 0.12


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
    kept = [item for item in kept if not both_claimed(authors_words(project), item["truth"])]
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


def hold_notes(texts: Iterable[Any]) -> list[str]:
    """Everybody has something against everybody: thirteen times 把柄, 反制 and 钳制 in the contract of one volume.

    Asked what each side forces the other with, the model answers so for all of them, and from the contract it goes into every
    chapter: whoever stands in the way gives way because he is afraid of being found out, and all of them are one man.
    """
    text = "；".join(json.dumps(item, ensure_ascii=False) if isinstance(item, (dict, list)) else str(item or "") for item in texts)
    found = [match[0] for match in _HOLDS.finditer(text)]
    if len(found) <= MOST_HOLDS:
        return []
    return [
        f"{'、'.join(dict.fromkeys(found))}这类说法写了 {len(found)} 处：人人靠攥着别人的短处过关，一处新鲜，处处都是就分不出谁是谁了。"
        "最多留一处，其余换成：那个人自己的缘故（他要什么，看不下去什么，信了谁，欠着谁的情），主角拿得出手的本事，或者当场赔出去的一样东西"
    ]


def undated_notes(points: Iterable[Any], time_span: Any) -> list[str]:
    """Turning points that name no day, in a volume whose days are known: the chapters are laid out along them."""
    if len([date for date in parse_story_dates(span_text(time_span)) if date.exact]) < 2:
        return []
    bare = [text for point in points if (text := str(point).strip()) and not any(date.month for date, _start, _end in find_dates(text))]
    listed = "；".join(f"“{text[:40]}”" for text in bare)
    return [
        f"turning_points 里有 {len(bare)} 条没有写是哪一天：{listed}。每一条开头写明几月几日，都在{time_span}以内，按先后排"
    ] if bare else []


def silent_notes(points: Iterable[Any]) -> list[str]:
    """Turning points that all fall into the first days of a volume and the last ones, with nothing between them."""
    days = [day for point in points if (day := leading_date(str(point).strip()))]
    if not (found := long_silence(days)):
        return []
    place, gap, whole = found
    return [
        f"turning_points 从{days[place]}到{days[place + 1]}空着 {gap} 天，这几条前后一共才 {whole} 天：这段日子里至少要有一条。"
        f"写主角自己动手做成或者做坏的一件事，别人因此变了主意；该有的节令照写。可以把挤在{days[place]}以前的一条挪过来，也可以另添一条"
    ]


def answer_told(text: Any, answer: dict[str, Any], names: set[str]) -> float:
    """How much of an answer, and of the way it comes out, a line tells: a share of its words, names aside."""
    words = _chinese_bigrams(f"{answer['truth']}。{answer.get('reveal', '')}") - names
    return len(words & _chinese_bigrams(str(text))) / len(words) if words else 1.0


def unanswered_notes(points: Iterable[Any], due: Iterable[dict[str, Any]], names: set[str], day_of: Callable[[int], str]) -> list[str]:
    """Answers that come out in this volume and that no turning point brings.

    Two of five mysteries were due in the second volume, none of its turning
    points said a word about them, and the beats made up how they came out.
    """
    lines, points = [], list(points)
    for item in due:
        if any(answer_told(point, item, names) >= ANSWER_TOLD for point in points):
            continue
        day = day_of(item["reveal_chapter"])
        lines.append(
            f"“{item['question']}”本卷要揭开（约第 {item['reveal_chapter']} 章{f'，大约{day}' if day else ''}），turning_points 里没有一条写到："
            f"补上那天谁当场说出、拿出什么，答案怎么露出来的（{item['truth'][:90]}）。条数不够就换掉最不要紧的一条，两个谜团在同一场里揭开可以写成一条"
        )
    return lines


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
