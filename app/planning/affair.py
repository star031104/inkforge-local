"""What happened before the book began, thought out on its own before anything is built on it.

The bible invented it in passing, in one breath with a theme, an ending and
eight character arcs, and took the nearest thing: a gambling den lets a clerk
push a man off a tower, because the man has found pages that the clerk had
torn out, because the den told him to.  Nobody in it wanted anything before
the first crime, the half of a tally by which the author lets him be known
lay forgotten on the steps, and the old disaster had nothing to do with the
coming one.  A judge who reads such answers one by one can only mend them.

So one step thinks about nothing else: several complete explanations, held
against each other, and one that carries every mystery the author has left.
The bible copies it and only decides in which chapter it comes out.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.answers import ANSWERS_SCHEMA, by_number, check_answers, fates_of, names_by_card, telltales
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_AFFAIR_PROMPT
from app.planning.sides import cast_lines, cleared_lines, cleared_people
from app.story.memory import lexical_similarity

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

PAST_LENGTH = (60, 500)
MOST_ANSWERS, SAME_QUESTION = 6, 0.5
# The world entry that tells why people who see an error every day have never spoken of it.
SILENCE, SILENCE_LENGTH = "为什么一向没有人说破", (20, 200)
_TEXT, _LINES = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
AFFAIR_SCHEMA = object_schema(
    {"past": _TEXT, "answers": ANSWERS_SCHEMA["properties"]["answers"], "signs": _LINES, "choice": _TEXT, "silence": _TEXT, "dropped": _LINES},
    ["past", "answers"],
)


def questions(project: dict[str, Any]) -> list[str]:
    """The mysteries the author has left open, as the first step wrote them down."""
    found = (
        str(item.get("title", "") or "").strip() for item in project.get("memory", {}).get("plot_threads", []) or []
        if isinstance(item, dict) and item.get("source") == "author"
    )
    return list(dict.fromkeys(title for title in found if title))[:MOST_ANSWERS]


def _lines(value: Any, most: int, size: int) -> list[str]:
    return [text[:size] for item in value if (text := str(item or "").strip())][:most] if isinstance(value, list) else []


async def design_affair(project: dict[str, Any], completion: Completion) -> tuple[dict[str, Any], list[str]]:
    """``(affair, notes)``: ``past``, ``answers``, ``signs``, ``choice``, ``silence``, ``fates``, ``doers`` and whom the author clears; ``{}`` when there is none.

    Never stops the run: without it the bible finds its own answers, as before.
    """
    asked = [{"question": question} for question in questions(project)]
    if not asked:
        return {}, []
    notes: list[str] = []
    try:
        cleared = await cleared_people(project, completion)
    except Exception as exc:  # noqa: BLE001 - it is thought out without the list
        cleared = {}
        notes.append(f"没有分清人物各站在哪一边：{str(exc)[:120]}")
    seed = str(project.get("production_spec", "") or project.get("premise", "") or "")
    signs = "\n".join(f"- “{sign}”" for sign in telltales(seed))
    check = check_answers(project, asked, cleared)

    def validate(result: dict[str, Any]) -> None:
        past = str(result.get("past", "") or "").strip()
        if not PAST_LENGTH[0] <= len(past) <= PAST_LENGTH[1]:
            raise ValueError("past 要把旧事按先后写清楚，150-300字")
        check(result)

    try:
        result, _warnings = await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIRECTOR_AFFAIR_PROMPT},
                {"role": "user", "content": "\n\n".join(part for part in (
                    author_block(project, seed, 12000, 4000),
                    f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
                    f"【人物表】\n{cast_lines(project)}",
                    f"【作者写明清白的人】\n{cleared_lines(cleared)}" if cleared else "",
                    f"【作者给的认人的记号】\n{signs}" if signs else "",
                    "【作者留下的谜团】\n" + "\n".join(f"{number}. {item['question']}" for number, item in enumerate(asked, start=1)),
                ) if part)},
            ],
            temperature=0.5, max_tokens=1400 + 440 * len(asked), timeout_seconds=300, workload="planning",
            schema=AFFAIR_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception as exc:  # noqa: BLE001 - the bible finds its own answers
        return {"cleared": cleared}, [*notes, f"没有先把谜底单独想一遍，由故事圣经一起定：{str(exc)[:160]}"]
    rows = by_number(result)
    # Two answers about one man each say what becomes of him; the fuller sentence stays.
    ends: dict[str, str] = {}
    doers: list[list[str]] = []
    for row in rows.values():
        for names, text in fates_of(row.get("people"), str(row.get("truth", "") or ""), names_by_card(project)):
            ends[names[0]] = max(ends.get(names[0], ""), text, key=len)
            if names not in doers:
                doers.append(names)
    affair = {
        "past": str(result["past"]).strip(),
        "answers": [
            {
                **item, "truth": str(rows[number]["truth"]).strip(), "reveal": str(rows[number].get("reveal", "") or "").strip(),
            }
            for number, item in enumerate(asked, start=1)
        ],
        "signs": _lines(result.get("signs"), 8, 80), "choice": str(result.get("choice", "") or "").strip()[:160], "cleared": cleared,
        "silence": _unnamed(str(result.get("silence", "") or ""), doers), "fates": [text for text in ends.values() if text], "doers": doers,
    }
    dropped = _lines(result.get("dropped"), 2, 80)
    return affair, [
        *notes, f"谜底已经先单独想好：{affair['past'][:160]}", *(f"没有用的另一种解释：{line}" for line in dropped),
    ]


def _unnamed(text: str, doers: list[list[str]]) -> str:
    """The sentences that name nobody who is to be found out: every chapter's writer reads this."""
    names = [name for group in doers for name in group]
    return "".join(line for line in re.findall(r"[^。！？]+[。！？]?", text.strip()) if not any(name in line for name in names)).strip()


def silence_entry(affair: dict[str, Any] | None) -> dict[str, Any] | None:
    """The world entry with what people say and do about an error they meet every day; ``None`` when there is no such error.

    Asked for among the first entries of the world book it was left out every
    time: nobody had thought about the matter yet when those were written.
    """
    text = str((affair or {}).get("silence", "") or "")[:SILENCE_LENGTH[1]]
    if len(text) < SILENCE_LENGTH[0]:
        return None
    return {
        "id": str(uuid.uuid4()), "title": SILENCE, "category": "人情与规矩", "keys": [], "content": text,
        "canon": "hard", "constant": True, "enabled": True, "order": 6, "source": "affair",
    }


def affair_text(affair: dict[str, Any] | None) -> str:
    """What the bible has to build on."""
    if not affair or not affair.get("answers"):
        return ""
    answers = "\n".join(
        f"{number}. {item['question']}\n   真相：{item['truth']}\n   怎样揭开：{item['reveal']}"
        for number, item in enumerate(affair["answers"], start=1)
    )
    signs = "\n".join(f"- {line}" for line in affair.get("signs") or [])
    fates = "\n".join(f"- {line}" for line in affair.get("fates") or [])
    return "\n".join(part for part in (
        "【谜底（已经单独想好，照它写，不要另想一套）】",
        "mystery_answers 里这几条的 question、truth 照抄，你只定在第几章揭开，reveal 可以照你排的场面改。别处写到从前的事、写到谁做了什么，都照这一套。",
        f"书开始以前：{affair['past']}", answers,
        f"真相揭开时逼主角选的：{affair['choice']}" if affair.get("choice") else "",
        f"作者写过的细节各是怎么回事：\n{signs}" if signs else "",
        f"做了这件事的人最后怎么样（ending_state 照它写）：\n{fates}" if fates else "",
    ) if part)


def with_affair(bible: dict[str, Any], affair: dict[str, Any] | None) -> dict[str, Any]:
    """The bible with the past, the answers and the signs that were thought out; of its own it keeps the chapter, and a question more."""
    given = [item for item in bible.get("mystery_answers") or [] if isinstance(item, dict) and item.get("question")]
    if not affair or not affair.get("answers"):
        return bible
    answers = []
    for item in affair["answers"]:
        alike = [(lexical_similarity(str(own["question"]), item["question"]), place) for place, own in enumerate(given)]
        likeness, place = max(alike, default=(0.0, -1))
        own = given.pop(place) if likeness >= SAME_QUESTION else {}
        answers.append({
            **item, "reveal": str(own.get("reveal", "") or "").strip() or item["reveal"], "reveal_chapter": own.get("reveal_chapter", 0),
        })
    return {
        **bible, "mystery_answers": [*answers, *given][:max(MOST_ANSWERS, len(answers))],
        "past": affair.get("past", ""), "signs": affair.get("signs") or [],
    }
