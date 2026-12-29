"""The few facts of a book that are easy to write the wrong way round.

真正的潮比官历早 is one line in the author's text, and one slip in chapter two,
with the drum three quarters late instead of early, turns the whole evidence
of the book against itself once the memory has stored it.  The bible names
such facts with the wrong version next to them, and planner, writer, critics
and memory all read the same lines.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.lead_names import identity_fact
from app.story.memory import lexical_similarity, nearness, terms

ALWAYS = 2
PER_CHAPTER = 5
# How much of an answer's wording a secret must share to be told with it.
SAME_ANSWER = 0.12
# How much of a fact a character's own secret must hold to be the same thing.
SAME_SECRET = 0.5
# 他会不会开口 asks what somebody will choose; its answer is the plot, not a secret.
CHOICE = re.compile(r"会不会|能不能|要不要|是否会|能否|会.{1,24}吗|能.{1,24}吗")
_FIGURE = re.compile(r"[零〇一二两三四五六七八九十百千万\d]{2,}")
_SENTENCE = re.compile(r"[^。！？；\n]+")
_CLAIMS = re.compile(r"[报说称讲写认]")


def _master(project: dict[str, Any]) -> dict[str, Any]:
    planning = project.get("planning", {}) if isinstance(project.get("planning"), dict) else {}
    return planning.get("master") or {}


def both_claimed(author: Any, text: Any) -> bool:
    """官府报死三十一人，盐户们说是一百一十八人: each side says its figure aloud, and only the proof is kept back.

    Counted as a secret, the widow was not allowed to say what every household
    of hers knows until the book was two thirds over.
    """
    figures = set(_FIGURE.findall(str(text or "")))
    for sentence in _SENTENCE.findall(str(author or "")):
        told = [set(_FIGURE.findall(clause)) for clause in re.split("[，、,]", sentence) if _CLAIMS.search(clause) and _FIGURE.search(clause)]
        claimed = set().union(*told)
        if len(told) > 1 < len(claimed) and claimed <= figures:
            return True
    return False


def authors_words(project: dict[str, Any]) -> str:
    """What the author wrote himself, and nothing that was made out of it."""
    return str(project.get("production_spec", "") or project.get("premise", "") or "")


def _on_its_day(project: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    """A fact that begins or ends with a mystery's answer goes where the answer goes.

    The bible had the emperor stand before the court in chapter 15, the beats in chapter 14: for that one chapter everybody who had
    just seen him write instead of speaking was held not to know.
    """
    answers = _master(project).get("mystery_answers", []) if item.get("answer") else []
    now = next((int(row.get("reveal_chapter") or 0) for row in answers if isinstance(row, dict) and row.get("question") == item["answer"]), 0)
    was = int(item.get("from") or item.get("until") or 0)
    if not now or now == was:
        return item
    line = str(item["line"]).replace(f"第 {was} 章", f"第 {now} 章")
    return {**item, "line": line, **{key: now for key in ("from", "until") if item.get(key)}}


def core_facts(project: dict[str, Any]) -> list[dict[str, Any]]:
    """The facts of the book's list, and second among them who knows whom when the lead goes on with another's life."""
    rows = _master(project).get("core_facts", [])
    facts = [_on_its_day(project, item) for item in rows if isinstance(item, dict) and item.get("line")] if isinstance(rows, list) else []
    acquaintances = identity_fact(project) if facts else None
    return [*facts[:1], acquaintances, *facts[1:]] if acquaintances else facts


def fact_line(item: dict[str, Any]) -> str:
    wrong = str(item.get("wrong", "") or "").strip()
    return f"{item['line']}" + (f"（写反的样子：{wrong}）" if wrong else "")


def _answer_with(project: dict[str, Any], item: dict[str, Any]) -> dict[str, Any] | None:
    """The mystery whose answer contains a fact; a question of what somebody will choose is none."""
    answers = _master(project).get("mystery_answers", [])
    near = [
        (lexical_similarity(str(item["line"]), f"{answer.get('question', '')}{answer.get('truth', '')}"), order, answer)
        for order, answer in enumerate(answers if isinstance(answers, list) else [])
        if isinstance(answer, dict) and not CHOICE.search(str(answer.get("question", "")))
    ]
    share, _order, answer = max(near, default=(0.0, 0, None), key=lambda row: (row[0], row[1]))
    return answer if share >= SAME_ANSWER else None


def told_in(project: dict[str, Any], item: dict[str, Any]) -> int:
    """The chapter whose answer contains a secret fact; 0 when no answer does."""
    return int((_answer_with(project, item) or {}).get("reveal_chapter") or 0)


def _kept_by_somebody(project: dict[str, Any], line: str) -> bool:
    """Whether a character other than the lead hides this very thing."""
    said = {word for word in terms(line) if len(word) > 1}
    return bool(said) and any(
        len(said & terms(str(person.get("secrets", "") or ""))) >= SAME_SECRET * len(said)
        for person in project.get("characters", [])[1:] if isinstance(person, dict)
    )


def is_over(item: dict[str, Any], number: int) -> bool:
    """Whether a fact held only until an earlier chapter: 只有四个人知道 ends where the whole court has seen it."""
    until = int(item.get("until") or 0)
    return bool(until) and number >= until


def is_hidden(project: dict[str, Any], item: dict[str, Any], number: int) -> bool:
    """Whether the reader may not know this fact yet in chapter ``number`` (0 while planning).

    A list drawn up by a model calls half of what the author wrote a secret,
    the danger the whole book runs towards among it.  A secret is only what a
    mystery answers later or what somebody else keeps to himself; what the
    lead knows, the reader may know with him.
    """
    if begins := int(item.get("from") or 0):
        return number < begins
    if not item.get("secret"):
        return False
    answer = _answer_with(project, item)
    if answer is None:  # without any answers yet nobody can tell
        return not _master(project).get("mystery_answers") or _kept_by_somebody(project, str(item["line"]))
    chapter = int(answer.get("reveal_chapter") or 0)
    return not number or not chapter or number < chapter


def render_core_facts(project: dict[str, Any], number: int = 0) -> str:
    """One line per fact for planners and critics; what the reader may not know yet is marked, and what he learns in this very chapter.

    第 26 章揭开之前不能说破 stood over the plan of chapter 26 itself, and the check of it took the name out of the
    mouth of the witness for whom the book had waited.
    """
    lines = []
    for item in core_facts(project):
        if is_over(item, number):
            continue
        if begins := int(item.get("from") or 0):
            lines.append(f"- {fact_line(item)}" + (
                f"｜第 {begins} 章才发生，在那以前谁也不能先明白" if number < begins
                else "｜就在这一章当着众人发生：在场的人看见了什么、当场怎么样，要写出来，不用谁来讲明白" if number == begins else ""
            ))
            continue
        hidden = is_hidden(project, item, number)
        chapter = told_in(project, item) if item.get("secret") else 0
        if number and chapter == number:
            lines.append(f"- {fact_line(item)}｜就在这一章揭开：该说破的说破，写明是谁、做了什么，不再瞒着")
            continue
        until = f"第 {chapter} 章揭开之前" if chapter else "揭开之前"
        kept = (
            f"｜两边各说各的，当面说、当面争都可以；{until}谁也拿不出证据，不能写成已经证实" if hidden and both_claimed(authors_words(project), item["line"])
            else f"｜{until}读者和人物都不知道，只能照它埋线索，不能说破" if hidden else ""
        )
        ends = f"｜管到第 {item['until']} 章为止" if item.get("until") and not number else ""
        lines.append(f"- {fact_line(item)}{kept}{ends}")
    return "\n".join(lines)


def chapter_core_facts(project: dict[str, Any], text: str, number: int, limit: int = PER_CHAPTER) -> list[str]:
    """What the writer of chapter ``number`` must not turn around: the first ones, then those it touches."""
    known = [item for item in core_facts(project) if not is_over(item, number) and not is_hidden(project, item, number)]
    extra = 1 if identity_fact(project) in known else 0
    others = known[ALWAYS + extra:]
    near = sorted(
        ((score, item) for score, item in zip(nearness(text, [str(item["line"]) for item in others]), others, strict=True) if score > 0),
        key=lambda row: row[0], reverse=True,
    )
    return [fact_line(item) for item in [*known[:ALWAYS + extra], *(item for _score, item in near)][:limit + extra]]
