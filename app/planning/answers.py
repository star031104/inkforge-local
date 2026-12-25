"""Settle who stands behind each mystery before anything is built on the answer.

The bible writes its answers in one breath with everything else, and an
office slips in where a person belongs: 宇字塘段长与闸官 pushed the hero, and
宇字塘段长 is the woman who helps him for thirty chapters.  Every volume then
follows that answer.  So each answer is judged on its own: who did it, why,
what the author's text says against it.  The program knows which office
belongs to whom and refuses an answer that names only the office.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_ANSWERS_PROMPT

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

_CLAUSE_END = re.compile(r"[，,。；;、：:（(\s]")
_SENTENCE = re.compile(r"[^。；！？\n]+")
# 十一岁, 敲了四十年潮鼓 say something about a person, but do not name one.
_NO_TITLE = re.compile(r"[岁年\d]|人物|主角|角色")
TITLE_LENGTH = (3, 12)
TRUTH_LENGTH = (12, 160)

_TEXT = {"type": "string"}
ANSWERS_SCHEMA = object_schema({
    "answers": {
        "type": "array",
        "items": object_schema(
            {
                "number": {"type": "integer"},
                "people": {"type": "array", "items": object_schema(
                    {"name": _TEXT, "identity": _TEXT, "why": _TEXT, "against": _TEXT}, ["name", "identity", "why"],
                )},
                "problem": _TEXT, "truth": _TEXT, "reveal": _TEXT,
            },
            ["number", "people", "truth", "reveal"],
        ),
    },
})


def _names(item: dict[str, Any]) -> list[str]:
    aliases = item.get("aliases") if isinstance(item.get("aliases"), list) else []
    return [name for name in (str(item.get("name", "")).strip(), *(str(value).strip() for value in aliases)) if name]


def titles(project: dict[str, Any]) -> dict[str, list[str]]:
    """What a card calls its person before the first comma: ``{宇字塘段长: [钟四娘]}``.

    A title two cards share names nobody and is left out.
    """
    found: dict[str, list[str]] = {}
    shared: set[str] = set()
    for item in project.get("characters", []):
        if not isinstance(item, dict) or not (names := _names(item)):
            continue
        for key in ("role", "description"):
            title = _CLAUSE_END.split(str(item.get(key, "") or "").strip(), maxsplit=1)[0]
            if not TITLE_LENGTH[0] <= len(title) <= TITLE_LENGTH[1] or _NO_TITLE.search(title):
                continue
            if any(name in title for name in names):
                continue
            if found.get(title, names) != names:
                shared.add(title)
            found[title] = names
    return {title: names for title, names in found.items() if title not in shared}


def unnamed_people(project: dict[str, Any], text: Any) -> list[str]:
    """``“宇字塘段长”就是钟四娘`` for every title in a sentence that does not say whose it is."""
    known = titles(project)
    return list(dict.fromkeys(
        f"“{title}”就是{names[0]}"
        for sentence in _SENTENCE.findall(str(text or ""))
        for title, names in known.items()
        if title in sentence and not any(name in sentence for name in names)
    ))


def _cast(project: dict[str, Any]) -> str:
    return "\n".join(
        f"- {'／'.join(_names(item))}：{str(item.get('role', ''))[:60]}。{str(item.get('description', ''))[:160]}"
        for item in project.get("characters", [])[:16] if isinstance(item, dict) and item.get("active", True) is not False
    )


def _newcomers(project: dict[str, Any], people: Any, truth: str) -> list[dict[str, str]]:
    """People of an answer who have no card yet; they have to be met before they are unmasked."""
    known = {name for item in project.get("characters", []) if isinstance(item, dict) for name in _names(item)}
    rows = []
    for item in people if isinstance(people, list) else []:
        name = str(item.get("name", "") or "").strip() if isinstance(item, dict) else ""
        if 2 <= len(name) <= 6 and name in truth and not any(name in other or other in name for other in known):
            rows.append({"name": name, "identity": str(item.get("identity", "") or "").strip()[:40]})
    return rows


def _check(project: dict[str, Any], answers: list[dict[str, Any]]) -> Callable[[dict[str, Any]], None]:
    def validate(result: dict[str, Any]) -> None:
        rows = {
            int(item["number"]): item for item in result.get("answers", [])
            if isinstance(item, dict) and str(item.get("number", "")).strip().isdigit()
        }
        for number, answer in enumerate(answers, start=1):
            truth = str(rows.get(number, {}).get("truth", "") or "").strip()
            if not TRUTH_LENGTH[0] <= len(truth) <= TRUTH_LENGTH[1]:
                raise ValueError(f"第 {number} 条谜底没有给出结论：{answer['question']}")
            if doubts := unnamed_people(project, truth):
                raise ValueError(
                    f"第 {number} 条谜底里{'、'.join(doubts)}：真是这个人做的就写名字，不是就另写一个人的名字和身份"
                )
    return validate


async def settle_answers(
    project: dict[str, Any], bible: dict[str, Any], completion: Completion
) -> tuple[dict[str, Any], list[str]]:
    """``(bible, notes)`` with every answer judged; a failed call leaves the answers as they were."""
    raw = bible.get("mystery_answers") if isinstance(bible.get("mystery_answers"), list) else []
    answers = [item for item in raw if isinstance(item, dict) and item.get("question") and item.get("truth")]
    if not answers:
        return bible, []
    author = author_block(project, project.get("production_spec", "") or project.get("premise", ""), 12000, 4000)
    listed = "\n".join(
        f"{number}. 问：{item['question']}\n   真相：{item['truth']}\n   怎样揭开：{item.get('reveal', '')}"
        for number, item in enumerate(answers, start=1)
    )
    doubts = [
        f"- 第 {number} 条写的{text}"
        for number, item in enumerate(answers, start=1) for text in unnamed_people(project, item["truth"])
    ]
    context = "\n".join(part for part in (
        author,
        f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
        f"【人物表】\n{_cast(project)}",
        f"【初步写好的谜底】\n{listed}",
        "【程序对照人物表找到的】\n" + "\n".join(doubts) if doubts else "",
    ) if part)
    try:
        result, _warnings = await completion(
            project.get("settings", {}),
            [{"role": "system", "content": DIRECTOR_ANSWERS_PROMPT}, {"role": "user", "content": context}],
            temperature=0.2, max_tokens=700 + 380 * len(answers), timeout_seconds=240, workload="planning",
            schema=ANSWERS_SCHEMA, validate=_check(project, answers), think=True,
        )
    except Exception as exc:  # noqa: BLE001 - the book can be planned on the first answers
        return bible, [f"谜底没有逐条核对，照原来的继续：{str(exc)[:160]}"]
    judged = {int(item["number"]): item for item in result["answers"] if str(item.get("number", "")).strip().isdigit()}
    settled, notes = [], []
    for number, item in enumerate(answers, start=1):
        row = judged[number]
        truth = str(row["truth"]).strip()
        settled.append({
            **item, "truth": truth, "reveal": str(row.get("reveal", "") or "").strip() or item.get("reveal", ""),
            "newcomers": _newcomers(project, row.get("people"), truth),
        })
        problem = str(row.get("problem", "") or "").strip()
        if truth != str(item["truth"]).strip() and problem:
            notes.append(f"谜底“{item['question']}”改过：{problem[:80]}。现在是：{truth[:100]}")
    return {**bible, "mystery_answers": settled}, notes
