"""Name the facts that are easy to turn around, and bring the story bible in line with them.

A bible is written by a model that has just read ten thousand characters: the
rope whose knots are the dead becomes the list of people to evacuate, and
every later step builds on it.  First the answers are judged one by one, then
a call lists what must not be turned around, each with a quote; the program
sees to it that the author's own comparisons are on that list.  Last, the
bible is read line by line next to the author's text, and only lines whose
conflict can be quoted are rewritten.  What the first step of the book wrote
in the author's name is read along: 三年前他迟报二十分钟, where it was six, would
stand before the writer in every chapter.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.answers import settle_answers, unnamed_people
from app.planning.conflicts import CONFLICT_SCHEMA, accepted_conflicts
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_BIBLE_CHECK_PROMPT, DIRECTOR_CORE_FACTS_PROMPT
from app.planning.validation import _chinese_bigrams
from app.story.core_facts import core_facts, is_hidden, render_core_facts
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

TEXT_FIELDS = ("central_conflict", "story_engine", "ending_state", "main_plot", "theme_progression")
LIST_FIELDS = ("stakes_ladder", "major_character_arcs", "subplots", "historical_nodes")
# Written from the seed by the first step, never by the author of a book that has one.
PROJECT_FIELDS = ("premise", "author_intent")
MAX_FACTS = 8
MAX_WANTED = 4
CHECK_ROUNDS = 2
QUOTE_MATCH = 0.75
# How much of an author's clause a fact must repeat to stand for it.
COVERED = 0.5
_SENTENCE = re.compile(r"[^。！？；\n]+[。！？；]?")
_CLAUSE = re.compile(r"[^，。！？；：\n]+")
_NUMBER = "[\\d零一二两三四五六七八九十百千半几多整]"
# 真正的大潮会早来一个多时辰, 晚了二十分钟, 一个结是一条命: turned around, they spoil the book.
_DIRECTION = re.compile(
    r"(?:真正|实际|其实)[^，。！？；：\n]{0,12}?(?P<real>早|晚|多|少|高|低|先|后)"
    rf"|(?P<time>早|晚|提前|推迟)(?:来|到|了|出)?{_NUMBER}"
    r"|比[^，。！？；：\n]{1,14}?(?P<than>早|晚|多|少|高|低|大|小|长|短)"
    r"|一个[^，。！？；：\n]{1,4}就?是(?P<each>一[条个户年天人])"
)

# 迟报二十分钟 says the same as 晚了二十分钟.
_SAME_WAY = (("早", "提前"), ("晚", "迟", "推迟"))

# 不得提前写出 is how a ban begins, not a word about the tide; what he may not say to others stays banned.
_AHEAD = re.compile(r"(?:提前|过早)(?=[写揭说透兑让完出发知交给把将有公表解讲])")
_SAID_ALOUD = re.compile(r"(?:让|叫|使|由)[^，。；！？\n]{0,16}(?:说出|说破|说起|公开|告诉|告知|当众|当场|惊动|透露|声张|承认|交给)")
THOUGHTS = "（主角心里的推算和担心可以写，读者早就知道；只是还没有证实，也没有当众说破）"

_TEXT = {"type": "string"}
CORE_FACTS_SCHEMA = object_schema({
    "facts": {
        "type": "array", "maxItems": MAX_FACTS,
        "items": object_schema(
            {"line": _TEXT, "wrong": _TEXT, "quote": _TEXT, "secret": {"type": "boolean"}}, ["line", "wrong", "quote"],
        ),
    },
})


def direction_lines(author: str) -> list[tuple[str, str, str]]:
    """``(sentence, clause, direction)`` for the comparisons the author states."""
    found = []
    for sentence in _SENTENCE.findall(author):
        for clause in _CLAUSE.findall(sentence):
            if match := _DIRECTION.search(clause):
                word = next(value for value in match.groupdict().values() if value)
                found.append((sentence.strip(), clause.strip(), word))
    return found


def _stands_for(line: str, clause: str, direction: str) -> bool:
    wanted = _chinese_bigrams(clause)
    said = next((words for words in _SAME_WAY if direction in words), (direction,))
    return any(word in line for word in said) and len(wanted & _chinese_bigrams(line)) >= COVERED * len(wanted)


def wanted_lines(project: dict[str, Any], author: str) -> list[tuple[str, str, str]]:
    """The author's comparisons a book must not turn around, those of its last fixed day first."""
    day = _closing_words(project)
    lines = {clause: (sentence, clause, word) for sentence, clause, word in direction_lines(author)}
    return sorted(lines.values(), key=lambda row: not day & _chinese_bigrams(row[1]))[:MAX_WANTED]


def _closing_words(project: dict[str, Any]) -> set[str]:
    fixed = project.get("planning", {}).get("fixed_dates", [])
    return _chinese_bigrams(str(fixed[-1].get("event", ""))) if fixed else set()


def greatest_danger(project: dict[str, Any]) -> tuple[str, str, str]:
    """``(line, clause, direction)`` of what the author says about the day everything runs towards.

    Empty when there is no such day, no such line, or when the reader is only
    to find out later.
    """
    day = _closing_words(project)
    return next((
        (str(item["line"]), clause, word)
        for item in core_facts(project) if not is_hidden(project, item, 1)
        for _sentence, clause, word in direction_lines(str(item["line"])) if day & _chinese_bigrams(clause)
    ), ("", "", ""))


def with_danger(project: dict[str, Any], bible: dict[str, Any]) -> list[dict[str, Any]]:
    """The reader's anchors with the greatest danger first; its day alone does not say what goes wrong on it."""
    anchors = [item for item in bible.get("reader_anchors") or [] if isinstance(item, dict)]
    line, clause, direction = greatest_danger({**project, "planning": {**project.get("planning", {}), "master": bible}})
    if not line or any(_stands_for(str(item.get("text", "")), clause, direction) for item in anchors):
        return anchors
    how_much = clause.partition(direction)[2].lstrip("来到了出")
    mark = how_much if 2 <= len(how_much) <= 12 else clause[-12:]
    return [{"text": line, "words": [mark]}, *anchors]


def let_him_think(lines: list[str], project: dict[str, Any]) -> list[str]:
    """Bans of a plan that would also keep the greatest danger from the reader, told where they end.

    不得提前写出大潮提前的推算 is meant for the day it comes true.  A writer
    who takes it at its word lets the lead measure the water for twenty
    chapters without a reason.
    """
    _line, _clause, direction = greatest_danger(project)
    if not direction:
        return lines
    day = _closing_words(project)
    said = next((words for words in _SAME_WAY if direction in words), (direction,))

    def muzzles(text: str) -> bool:
        bare = _AHEAD.sub("", text)
        return any(word in bare for word in said) and bool(day & _chinese_bigrams(bare)) and not _SAID_ALOUD.search(bare)

    return [f"{text.rstrip('。')}{THOUGHTS}" if THOUGHTS not in text and muzzles(text) else text for text in lines]


def with_wanted(
    project: dict[str, Any], facts: list[dict[str, Any]], wanted: list[tuple[str, str, str]]
) -> list[dict[str, Any]]:
    """The author's sentence itself for a comparison no fact covers; the last fixed day comes first."""
    secrets = "".join(str(item.get("secrets", "") or "") for item in project.get("characters", []) if isinstance(item, dict))
    missing = [
        {"line": (sentence if len(sentence) <= 80 else clause).rstrip("。；！？"), "wrong": "", "secret": clause in secrets}
        for sentence, clause, word in wanted if not any(_stands_for(item["line"], clause, word) for item in facts)
    ]
    day = _closing_words(project)
    of_day = [clause_word for clause_word in wanted if day & _chinese_bigrams(clause_word[1])]
    return sorted(
        [*missing, *facts],
        key=lambda item: not any(_stands_for(item["line"], clause, word) for _sentence, clause, word in of_day),
    )[:MAX_FACTS]


def _answers(bible: dict[str, Any]) -> str:
    rows = bible.get("mystery_answers") if isinstance(bible.get("mystery_answers"), list) else []
    return "\n".join(f"- {item.get('question', '')}{item.get('truth', '')}" for item in rows if isinstance(item, dict))


def usable_core_facts(raw: Any, author: str, answers: str) -> list[dict[str, Any]]:
    """Facts whose quote exists; one that only the answers support is a secret whatever the model says."""
    facts: list[dict[str, Any]] = []
    for item in raw.get("facts", []) if isinstance(raw, dict) and isinstance(raw.get("facts"), list) else []:
        if not isinstance(item, dict):
            continue
        line, wrong = str(item.get("line", "") or "").strip(), str(item.get("wrong", "") or "").strip()
        quote = str(item.get("quote", "") or "").strip()
        if len(line) < 6 or line == wrong or len(quote) < 4 or any(line == other["line"] for other in facts):
            continue
        written = verify_quote(author, quote, QUOTE_MATCH)["verified"]
        if not written and not verify_quote(answers, quote, QUOTE_MATCH)["verified"]:
            continue
        facts.append({"line": line[:80], "wrong": wrong[:60], "secret": item.get("secret") is True or not written})
    return facts[:MAX_FACTS]


def bible_rows(bible: dict[str, Any]) -> list[tuple[str, str, str]]:
    """The bible sentence by sentence as ``(code, label, text)``."""
    rows = [
        (f"{key}.{number}", key, part.strip())
        for key in TEXT_FIELDS
        for number, part in enumerate(_SENTENCE.findall(str(bible.get(key, "") or "")), start=1) if part.strip()
    ]
    rows += [
        (f"{key}.{number}", key, str(item).strip())
        for key in LIST_FIELDS if isinstance(bible.get(key), list)
        for number, item in enumerate(bible[key], start=1) if str(item).strip()
    ]
    answers = bible.get("mystery_answers") if isinstance(bible.get("mystery_answers"), list) else []
    return rows + [
        (f"answer{number}.{key}", label, str(item[key]).strip())
        for number, item in enumerate(answers, start=1) if isinstance(item, dict)
        for key, label in (("truth", "谜底"), ("reveal", "怎样揭开")) if str(item.get(key, "") or "").strip()
    ]


def project_rows(project: dict[str, Any], bible: dict[str, Any]) -> list[tuple[str, str, str]]:
    """What the first step wrote about the book, sentence by sentence; nothing the author wrote himself."""
    if not (seed := str(project.get("production_spec", "") or "")):
        return []
    own = bible.get("project_text") or {}
    return [
        (f"{key}.{number}", key, part.strip())
        for key in PROJECT_FIELDS
        for number, part in enumerate(_SENTENCE.findall(str(own.get(key) or project.get(key, "") or "")), start=1)
        if part.strip() and part.strip() not in seed
    ]


def _with_sentence(text: Any, position: int, sentence: str) -> str:
    pieces = _SENTENCE.findall(str(text or ""))
    end = pieces[position].strip()[-1:]
    pieces[position] = sentence if sentence[-1:] in "。！？；" else sentence + (end if end in "。！？；" else "。")
    return "".join(pieces)


def rewrite_bible(bible: dict[str, Any], changes: list[dict[str, str]], project: dict[str, Any] | None = None) -> dict[str, Any]:
    """The bible with its lines replaced; new wording for fields of the project waits under ``project_text``."""
    fixed = {**bible}
    for change in changes:
        name, _, part = change["code"].partition(".")
        if name in PROJECT_FIELDS:
            own = fixed.get("project_text") or {}
            text = _with_sentence(own.get(name) or (project or {}).get(name), int(part) - 1, change["after"])
            fixed["project_text"] = {**own, name: text}
        elif name in TEXT_FIELDS:
            fixed[name] = _with_sentence(fixed.get(name), int(part) - 1, change["after"])
        elif name in LIST_FIELDS:
            fixed[name] = [change["after"] if number == int(part) else item for number, item in enumerate(fixed[name], start=1)]
        else:
            wanted = int(name.removeprefix("answer"))
            fixed["mystery_answers"] = [
                {**item, part: change["after"]} if number == wanted else item
                for number, item in enumerate(fixed["mystery_answers"], start=1)
            ]
    return fixed


def _author(project: dict[str, Any]) -> str:
    return "\n".join(part for part in (
        author_block(project, project.get("production_spec", "") or project.get("premise", ""), 12000, 4000),
        f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
    ) if part)


async def settle_core_facts(
    project: dict[str, Any], bible: dict[str, Any], completion: Completion
) -> tuple[dict[str, Any], list[str]]:
    """``(bible, notes)`` with ``core_facts``; the author's own comparisons are on the list in any case."""
    author, answers = _author(project), _answers(bible)
    wanted = wanted_lines(project, str(project.get("production_spec", "") or project.get("premise", "")))
    asked = "\n".join(f"- {sentence}" for sentence in dict.fromkeys(row[0] for row in wanted))
    usable: list[dict[str, Any]] = []

    def validate(result: dict[str, Any]) -> None:
        usable[:] = usable_core_facts(result, author, answers)
        lost = [clause for _s, clause, word in wanted if not any(_stands_for(item["line"], clause, word) for item in usable)]
        if lost:
            raise ValueError(f"facts 里还缺这几句，方向和数字照作者的写：{'；'.join(lost)}")

    notes: list[str] = []
    try:
        await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIRECTOR_CORE_FACTS_PROMPT},
                {"role": "user", "content": "\n\n".join(part for part in (
                    author, f"【已经定下的谜底】\n{answers or '没有。'}", f"【必须写进来的句子】\n{asked}" if asked else "",
                ) if part)},
            ],
            temperature=0.2, max_tokens=1400, timeout_seconds=180, workload="planning", schema=CORE_FACTS_SCHEMA,
            validate=validate, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - the author's sentences stand in for the list
        if not usable:
            notes.append(f"没有列出“不能写反的底”，照原规划继续：{str(exc)[:120]}")
    bible = {**bible, "core_facts": with_wanted(project, usable, wanted)}
    anchors = with_danger(project, bible)
    return {**bible, **({"reader_anchors": anchors} if anchors else {})}, notes


async def agree_with_author(
    project: dict[str, Any], bible: dict[str, Any], completion: Completion
) -> tuple[dict[str, Any], list[str]]:
    """``(bible, notes)`` with the lines rewritten that clash with the author, the answers or the core facts."""
    facts = render_core_facts({**project, "planning": {"master": bible}})
    settled = "\n".join(part for part in (
        _author(project),
        f"【不能写反的底】\n{facts}" if facts else "",
        f"【已经定下的谜底】\n{_answers(bible)}" if bible.get("mystery_answers") else "",
    ) if part)
    changes: list[dict[str, str]] = []
    notes: list[str] = []
    for _round in range(CHECK_ROUNDS):
        rows = project_rows(project, bible) + [row for row in bible_rows(bible) if not row[0].startswith("answer")]
        listed = "\n".join(f"[{code}] {text}" for code, _label, text in rows)
        doubts = "\n".join(f"- [{code}] {doubt}" for code, _label, text in rows for doubt in unnamed_people(project, text))
        try:
            result, _warnings = await completion(
                project.get("settings", {}),
                [
                    {"role": "system", "content": DIRECTOR_BIBLE_CHECK_PROMPT},
                    {"role": "user", "content": f"{settled}\n\n【全书规划】\n{listed}" + (
                        f"\n\n【程序对照人物表找到的（说的是不是这个人，逐条核对）】\n{doubts}" if doubts else ""
                    )},
                ],
                temperature=0.1, max_tokens=1800, timeout_seconds=180, workload="planning", schema=CONFLICT_SCHEMA, think=CHECK,
            )
        except Exception as exc:  # noqa: BLE001 - an unchecked bible is still usable
            notes.append(f"全书规划没有和作者原文逐句核对：{str(exc)[:120]}")
            break
        found = accepted_conflicts(result, rows, settled)
        if not found:
            break
        bible = rewrite_bible(bible, found, project)
        changes += found
    if changes:
        notes.insert(0, (
            f"全书规划有 {len(changes)} 句和作者原文或谜底相反，已改正："
            + "；".join(f"“{item['before'][:40]}”改成“{item['after'][:40]}”" for item in changes[:3])
        ))
    return bible, notes


async def settle_bible(
    project: dict[str, Any], bible: dict[str, Any], completion: Completion
) -> tuple[dict[str, Any], list[str]]:
    """Answers, core facts and the rest of the bible, each settled on the one before.

    No step can stop planning: without it the bible stays as it was.  What an
    earlier plan of the same book took for settled is left out: its answers
    would stand among the author's own words.
    """
    planning = project.get("planning", {})
    project = {**project, "planning": {**planning, "master": {**(planning.get("master") or {}), "core_facts": []}}}
    notes: list[str] = []
    for step in (settle_answers, settle_core_facts, agree_with_author):
        bible, found = await step(project, bible, completion)
        notes += found
    return bible, notes
