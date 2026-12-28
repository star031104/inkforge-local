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

The whole book stands on that one answer, and no two are alike: of two that were
asked for with the same words, one let two secrets out in the same scene, and
had 众人认下 where the author had worked towards nothing else.  So two are thought
out at once, the program counts what it has against each of them, and the better
one is asked to do without what is left.
"""
from __future__ import annotations

import json
import re
import uuid
from collections.abc import Awaitable, Callable
from itertools import combinations
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.llm.together import every_outcome, is_roomy
from app.planning.answers import ANSWERS_SCHEMA, by_number, check_answers, fates_of, names_by_card, telltales
from app.planning.limits import Lifted, about, lifted, limits_text, told
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_AFFAIR_PROMPT
from app.planning.sides import cast_lines, cleared_lines, cleared_people
from app.story.clauses import pairs
from app.story.memory import lexical_similarity

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

PAST_LENGTH = (60, 500)
MOST_ANSWERS, SAME_QUESTION = 6, 0.5
# So much of one 揭开 stands in another: it is one scene.  With less than so much that the author has not written, nobody learns anything.
ONE_SCENE, NOTHING_NEW = 0.35, 0.65
# What is taken back of the author's own weighs more than everything the program finds odd.
TAKEN_BACK = 3
_HOW = re.compile(r"怎么办|怎么过|如何|怎样|能不能|能否|会不会")
_REFUSED = re.compile(r"不[认肯信服从准许]|不答应|不让|拦|喝[令止问]|驳|质问|追问|反对|发难|哗然|压下|不算")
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


def _asked(project: dict[str, Any], number: int, question: str) -> str:
    """A question with what it may not be answered by: 皇帝如何亲口念祭文 already takes it that he can."""
    limits = "；".join(str(limit) for limit in about(project, question))
    return f"{number}. {question}" + (f"（作者写死的：{limits}。到那一天还是这样；他还做得到的，由他自己做）" if limits else "")


def _rows(result: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Everything the explanation says, line by line."""
    answers = [
        (f"answer{number}.{key}", key, str(row.get(key, "") or "").strip()) for number, row in sorted(by_number(result).items()) for key in ("truth", "reveal")
    ]
    rows = [("past", "past", str(result.get("past", "") or "")), *answers, ("choice", "choice", str(result.get("choice", "") or ""))]
    return [*rows, *((f"sign{number}", "signs", line) for number, line in enumerate(_lines(result.get("signs"), 8, 80), start=1))]


def _lines(value: Any, most: int, size: int) -> list[str]:
    return [text[:size] for item in value if (text := str(item or "").strip())][:most] if isinstance(value, list) else []


def doubts_about(project: dict[str, Any], asked: list[str], result: dict[str, Any], author: str) -> list[str]:
    """What the program has against an explanation that holds, one line for each."""
    rows, known, lines = by_number(result), pairs(author), []
    reveals = {number: str(rows.get(number, {}).get("reveal", "") or "").strip() for number in range(1, len(asked) + 1)}
    for one, other in combinations((number for number, text in reveals.items() if text), 2):
        left, right = pairs(reveals[one]), pairs(reveals[other])
        if len(left & right) >= ONE_SCENE * min(len(left), len(right)):
            lines.append(
                f"第 {one} 条和第 {other} 条在同一个场面里揭开（“{reveals[one][:40]}”“{reveals[other][:40]}”）："
                "各给一个场面，隔一阵弄明白一件，后一件从前一件里生出来"
            )
    for number, question in enumerate(asked, start=1):
        told = f"{rows.get(number, {}).get('truth', '')}。{reveals[number]}"
        if len(pairs(told) - known) < NOTHING_NEW * len(pairs(told)):
            lines.append(f"第 {number} 条差不多都是作者写过的话，读者没有多知道一件事：写出事情到底怎样、谁做了什么")
        if _HOW.search(question) and about(project, question) and not _REFUSED.search(told):
            lines.append(f"第 {number} 条里没有一个人不认，事情一下就成了：写明当场谁不肯认、凭什么认了下来，这个凭什么读者前面见过")
    return lines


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
    signs, limits = "\n".join(f"- “{sign}”" for sign in telltales(seed)), limits_text(project)
    # The first step has read nothing but the author, and where he leaves no name it writes none: the way the book ends is his.
    ending = str(project.get("narrative", {}).get("ending_direction", "") or "").strip()[:400] if limits else ""
    check = check_answers(project, asked, cleared)

    def validate(result: dict[str, Any]) -> None:
        past = str(result.get("past", "") or "").strip()
        if not PAST_LENGTH[0] <= len(past) <= PAST_LENGTH[1]:
            raise ValueError("past 要把旧事按先后写清楚，150-300字")
        check(result)

    async def ask(messages: list[dict[str, str]]) -> dict[str, Any]:
        result, _warnings = await completion(
            project.get("settings", {}), messages,
            temperature=0.5, max_tokens=1400 + 440 * len(asked), timeout_seconds=300, workload="planning",
            schema=AFFAIR_SCHEMA, validate=validate, think=PLAN,
        )
        return result

    messages = [
        {"role": "system", "content": DIRECTOR_AFFAIR_PROMPT},
        {"role": "user", "content": "\n\n".join(part for part in (
            author_block(project, seed, 12000, 4000),
            f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
            f"【人物表】\n{cast_lines(project)}",
            f"【作者写明清白的人】\n{cleared_lines(cleared)}" if cleared else "",
            f"【作者给的认人的记号】\n{signs}" if signs else "",
            f"【作者写死的，到全书最后一页都算数】\n{limits}" if limits else "",
            f"【先写好的结局（大方向照它；它没有写到的人和缘故由你定，和作者原文不合的照原文）】\n{ending}" if ending else "",
            "【作者留下的谜团】\n" + "\n".join(_asked(project, number, item["question"]) for number, item in enumerate(asked, start=1)),
        ) if part)},
    ]
    named = [item["question"] for item in asked]

    async def weighed(given: list[dict[str, str]]) -> tuple[int, dict[str, Any], list[Lifted], list[str]]:
        made = await ask(given)
        back, odd = await lifted(project, _rows(made), completion), doubts_about(project, named, made, seed)
        return TAKEN_BACK * len(back) + len(odd), made, back, odd

    drafts = [weighed(messages), weighed(messages)] if is_roomy(project.get("settings", {})) else [weighed(messages)]
    outcomes = await every_outcome(*drafts)
    held = [outcome for outcome in outcomes if not isinstance(outcome, Exception)]
    if not held:
        return {"cleared": cleared}, [*notes, f"没有先把谜底单独想一遍，由故事圣经一起定：{str(outcomes[0])[:160]}"]
    best = min(held, key=lambda outcome: outcome[0])
    first, result, taken_back, odd = best
    if first:
        # He was given another medicine and could speak again: answers, signs and the choice at the end hang on that together.
        try:
            other = await weighed([
                *messages, {"role": "assistant", "content": json.dumps(result, ensure_ascii=False)},
                {"role": "user", "content": "\n".join(part for part in (
                    "这一套里，作者写死的事被拿掉了：\n" + "\n".join(f"- {line}" for line in told(taken_back[:6]))
                    + "\n那件事还在，他还是做不到；换一个样子把这一关过去，先到作者原文里找他还能怎么做，还做得到的由他自己做。"
                    "为老办法铺的东西，past、signs、choice、别的谜底里也一起去掉。" if taken_back else "",
                    "这一套里还有几处不够好：\n" + "\n".join(f"- {line}" for line in odd[:6]) if odd else "",
                    "别的照旧，整份重新写出来，格式不变。",
                ) if part)},
            ])
        except Exception:  # noqa: BLE001 - the first explanation stands, and the note says what is wrong with it
            other = best
        if other[0] < first:
            result = other[1]
            if len(other[2]) < len(taken_back):
                notes.append(f"第一回想的谜底把作者写死的“{taken_back[0].limit}”拿掉了（“{taken_back[0].quote[:40]}”），已经换了一套")
            notes += [f"谜底改过一处：{line}" for line in odd if line not in other[3]][:3]
        still = other[2] if other[0] < first else taken_back
        if still:
            notes.append(f"请留意：谜底里“{still[0].quote[:60]}”和作者写死的“{still[0].limit}”打架")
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
