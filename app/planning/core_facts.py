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

from collections.abc import Awaitable, Callable
from typing import Any

from app.core.text import where_changed
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.answers import settle_answers, unnamed_people
from app.planning.comparisons import SENTENCES, closing_words, stands_for, wanted_lines, with_sentences
from app.planning.conflicts import CONFLICT_SCHEMA, accepted_conflicts
from app.planning.danger import with_danger
from app.planning.limits import keep_limits
from app.planning.open_secret import settle_open_secrets
from app.planning.opening import author_block
from app.planning.planned_days import kept_day, planned_day
from app.planning.prompts import DIRECTOR_BIBLE_CHECK_PROMPT, DIRECTOR_CORE_FACTS_PROMPT
from app.planning.schedule import day_of_chapter
from app.planning.validation import _chinese_bigrams
from app.story.core_facts import authors_words, render_core_facts
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

TEXT_FIELDS = ("central_conflict", "story_engine", "ending_state", "main_plot", "theme_progression")
LIST_FIELDS = ("stakes_ladder", "major_character_arcs", "subplots", "historical_nodes")
# Written from the seed by the first step, never by the author of a book that has one.
PROJECT_FIELDS = ("premise", "author_intent")
MAX_FACTS = 8
CHECK_ROUNDS = 2
QUOTE_MATCH = 0.75

_TEXT = {"type": "string"}
CORE_FACTS_SCHEMA = object_schema({
    "facts": {
        "type": "array", "maxItems": MAX_FACTS,
        "items": object_schema(
            {"line": _TEXT, "wrong": _TEXT, "quote": _TEXT, "secret": {"type": "boolean"}}, ["line", "wrong", "quote"],
        ),
    },
})


def with_wanted(
    project: dict[str, Any], facts: list[dict[str, Any]], wanted: list[tuple[str, str, str]]
) -> list[dict[str, Any]]:
    """The author's sentence itself for a comparison no fact covers; the last fixed day comes first."""
    secrets = "".join(str(item.get("secrets", "") or "") for item in project.get("characters", []) if isinstance(item, dict))
    missing = [
        {"line": (sentence if len(sentence) <= 80 else clause).rstrip("。；！？"), "wrong": "", "secret": clause in secrets}
        for sentence, clause, word in wanted if not any(stands_for(item["line"], clause, word) for item in facts)
    ]
    day = closing_words(project)
    of_day = [clause_word for clause_word in wanted if day & _chinese_bigrams(clause_word[1])]
    return sorted(
        [*missing, *facts],
        key=lambda item: not any(stands_for(item["line"], clause, word) for _sentence, clause, word in of_day),
    )[:MAX_FACTS]


def _answers(bible: dict[str, Any]) -> str:
    rows = bible.get("mystery_answers") if isinstance(bible.get("mystery_answers"), list) else []
    return "\n".join(f"- {item.get('question', '')}{item.get('truth', '')}" for item in rows if isinstance(item, dict))


def _scheduled(project: dict[str, Any], bible: dict[str, Any]) -> tuple[str, list[str]]:
    """The answers with the chapter and the day each comes out on, and what becomes of whoever did it; and the days that are only reckoned."""
    total, fixed = int(project.get("narrative", {}).get("target_chapters", 0) or 0), project.get("planning", {}).get("fixed_dates")
    lines, reckoned = [], []
    for item in bible.get("mystery_answers") or []:
        if isinstance(item, dict):
            chapter = int(item.get("reveal_chapter") or 0)
            planned = planned_day(f"{item.get('question', '')}{item.get('truth', '')}{item.get('reveal', '')}", bible.get("main_plot"))
            about = day_of_chapter(fixed, total, chapter) if chapter and not planned else ""
            reckoned += [about] if about else []
            day = f"，主线写在{planned}，" if planned else f"，大约{about}，" if about else ""
            when = f"（第 {chapter} 章{day}才揭开）" if chapter else ""
            fates = "；".join(str(text).rstrip("。") for text in item.get("fates") or [])
            scene = str(item.get("reveal", "") or "").strip().rstrip("。")
            lines.append(
                f"- {item.get('question', '')}{item.get('truth', '')}{when}"
                + (f"揭开的场面：{scene}。" if scene else "") + (f"结局里：{fates}。" if fates else "")
            )
    return "\n".join([*lines, *(f"- 做这件事的人的缘故：{line}" for line in bible.get("reasons") or [])]), reckoned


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
        for number, part in enumerate(SENTENCES.findall(str(bible.get(key, "") or "")), start=1) if part.strip()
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
        for number, part in enumerate(SENTENCES.findall(str(own.get(key) or project.get(key, "") or "")), start=1)
        if part.strip() and part.strip() not in seed
    ]


def rewrite_bible(bible: dict[str, Any], changes: list[dict[str, str]], project: dict[str, Any] | None = None) -> dict[str, Any]:
    """The bible with its lines replaced; new wording for fields of the project waits under ``project_text``."""
    fixed = {**bible}
    texts: dict[str, dict[int, str]] = {}
    for change in changes:
        name, _, part = change["code"].partition(".")
        if name in PROJECT_FIELDS or name in TEXT_FIELDS:
            texts.setdefault(name, {})[int(part)] = change["after"]
        elif name in LIST_FIELDS:
            fixed[name] = [change["after"] if number == int(part) else item for number, item in enumerate(fixed[name], start=1)]
        else:
            wanted = int(name.removeprefix("answer"))
            fixed["mystery_answers"] = [
                {**item, part: change["after"]} if number == wanted else item
                for number, item in enumerate(fixed["mystery_answers"], start=1)
            ]
    for name, sentences in texts.items():
        if name in PROJECT_FIELDS:
            own = fixed.get("project_text") or {}
            fixed["project_text"] = {**own, name: with_sentences(own.get(name) or (project or {}).get(name), sentences)}
        else:
            fixed[name] = with_sentences(fixed.get(name), sentences)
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
        lost = [clause for _s, clause, word in wanted if not any(stands_for(item["line"], clause, word) for item in usable)]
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
    scheduled, reckoned = _scheduled(project, bible)
    settled = "\n".join(part for part in (
        _author(project),
        f"【不能写反的底】\n{facts}" if facts else "",
        f"【已经定下的谜底，和各在什么时候揭开】\n{scheduled}" if bible.get("mystery_answers") else "",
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
        found = [
            kept for item in accepted_conflicts(result, rows, settled, author=authors_words(project))
            if (kept := kept_day(item, reckoned, bible.get("main_plot")))["after"] != item["before"]
        ]
        if not found:
            break
        bible = rewrite_bible(bible, found, project)
        changes += found
    if changes:
        notes.insert(0, (
            f"全书规划有 {len(changes)} 句和作者原文或谜底相反，已改正："
            + "；".join(where_changed(item["before"], item["after"], 40) for item in changes[:3])
        ))
    return bible, notes


async def hold_to_limits(project: dict[str, Any], bible: dict[str, Any], completion: Completion) -> tuple[dict[str, Any], list[str]]:
    """``(bible, notes)`` with the lines written anew in which somebody can do again what the author says he never will."""
    changes, notes = await keep_limits(project, _author(project), project_rows(project, bible) + bible_rows(bible), completion)
    return rewrite_bible(bible, changes, project), notes


async def hold_what_was_seen(project: dict[str, Any], bible: dict[str, Any], completion: Completion) -> tuple[dict[str, Any], list[str]]:
    """``(bible, notes)`` in which whoever stood there in the last great scene knows afterwards what he has seen."""
    changes, facts, notes = await settle_open_secrets(project, bible, completion, bible_rows(bible))
    return {**rewrite_bible(bible, changes, project), **({"core_facts": facts} if facts else {})}, notes


async def settle_bible(
    project: dict[str, Any], bible: dict[str, Any], completion: Completion, affair: dict[str, Any] | None = None
) -> tuple[dict[str, Any], list[str]]:
    """Answers, core facts and the rest of the bible, each settled on the one before.

    No step can stop planning: without it the bible stays as it was.  What an
    earlier plan of the same book took for settled is left out: its answers
    would stand among the author's own words.
    """
    planning = project.get("planning", {})
    project = {**project, "planning": {**planning, "master": {**(planning.get("master") or {}), "core_facts": []}}}
    bible, notes = await settle_answers(project, bible, completion, affair)
    # The author's sentence that four people know would take the last step back again: it comes after everything is held against him.
    for step in (hold_to_limits, settle_core_facts, agree_with_author, hold_what_was_seen):
        bible, found = await step(project, bible, completion)
        notes = [*notes, *found]
    return bible, notes
