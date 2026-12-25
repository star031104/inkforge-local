"""Name the facts that are easy to turn around, and check the story bible against them.

A bible is written by a model that has just read ten thousand characters: the
rope whose knots are the dead becomes the list of people to evacuate, and
every later step builds on it.  One call lists what must not be turned
around, each with a quote; a second reads the bible line by line next to the
author's text and rewrites only lines whose conflict it can quote.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.planning.conflicts import CONFLICT_SCHEMA, accepted_conflicts
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_BIBLE_CHECK_PROMPT, DIRECTOR_CORE_FACTS_PROMPT
from app.story.core_facts import render_core_facts
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

TEXT_FIELDS = ("central_conflict", "story_engine", "ending_state", "main_plot", "theme_progression")
LIST_FIELDS = ("stakes_ladder", "major_character_arcs", "subplots", "historical_nodes")
MAX_FACTS = 8
QUOTE_MATCH = 0.75
_SENTENCE = re.compile(r"[^。！？；\n]+[。！？；]?")

_TEXT = {"type": "string"}
CORE_FACTS_SCHEMA = object_schema({
    "facts": {
        "type": "array", "maxItems": MAX_FACTS,
        "items": object_schema(
            {"line": _TEXT, "wrong": _TEXT, "quote": _TEXT, "secret": {"type": "boolean"}}, ["line", "wrong", "quote"],
        ),
    },
})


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


def rewrite_bible(bible: dict[str, Any], changes: list[dict[str, str]]) -> dict[str, Any]:
    fixed = {**bible}
    for change in changes:
        name, _, part = change["code"].partition(".")
        if name in TEXT_FIELDS:
            pieces = _SENTENCE.findall(str(fixed.get(name, "") or ""))
            position = int(part) - 1
            end = pieces[position].strip()[-1:]
            text = change["after"]
            pieces[position] = text if text[-1:] in "。！？；" else text + (end if end in "。！？；" else "。")
            fixed[name] = "".join(pieces)
        elif name in LIST_FIELDS:
            fixed[name] = [change["after"] if number == int(part) else item for number, item in enumerate(fixed[name], start=1)]
        else:
            wanted = int(name.removeprefix("answer"))
            fixed["mystery_answers"] = [
                {**item, part: change["after"]} if number == wanted else item
                for number, item in enumerate(fixed["mystery_answers"], start=1)
            ]
    return fixed


async def settle_core_facts(
    project: dict[str, Any], bible: dict[str, Any], completion: Completion
) -> tuple[dict[str, Any], list[str]]:
    """``(bible, notes)``: the bible with ``core_facts`` and in agreement with the author.

    Neither call can stop planning: without them the bible stays as it was.
    """
    settings, notes = project.get("settings", {}), []
    author = "\n".join(part for part in (
        author_block(project, project.get("production_spec", "") or project.get("premise", ""), 12000, 4000),
        f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
    ) if part)
    answers = _answers(bible)
    try:
        result, _warnings = await completion(
            settings,
            [
                {"role": "system", "content": DIRECTOR_CORE_FACTS_PROMPT},
                {"role": "user", "content": f"{author}\n\n【已经定下的谜底】\n{answers or '没有。'}"},
            ],
            temperature=0.2, max_tokens=1400, timeout_seconds=180, workload="planning", schema=CORE_FACTS_SCHEMA,
        )
        bible = {**bible, "core_facts": usable_core_facts(result, author, answers)}
    except Exception as exc:  # noqa: BLE001 - the book can be planned without this list
        notes.append(f"没有列出“不能写反的底”，照原规划继续：{str(exc)[:120]}")
    rows = bible_rows(bible)
    listed = "\n".join(f"[{code}] {text}" for code, _label, text in rows)
    facts = render_core_facts({"planning": {"master": bible}})
    settled = author + (f"\n【不能写反的底】\n{facts}" if facts else "")
    try:
        result, _warnings = await completion(
            settings,
            [
                {"role": "system", "content": DIRECTOR_BIBLE_CHECK_PROMPT},
                {"role": "user", "content": f"{settled}\n\n【全书规划】\n{listed}"},
            ],
            temperature=0.1, max_tokens=1800, timeout_seconds=180, workload="planning", schema=CONFLICT_SCHEMA,
        )
    except Exception as exc:  # noqa: BLE001 - an unchecked bible is still usable
        return bible, [*notes, f"全书规划没有和作者原文逐句核对：{str(exc)[:120]}"]
    changes = accepted_conflicts(result, rows, settled)
    if changes:
        notes.append(
            f"全书规划有 {len(changes)} 句和作者原文相反，已改正："
            + "；".join(f"“{item['before'][:40]}”改成“{item['after'][:40]}”" for item in changes[:3])
        )
    return rewrite_bible(bible, changes), notes
