"""Who has found out by now what his card says he only learns later.

In chapter 24 the lead tells a woman who he is, and she asks what became of the
other one.  In two plans of three he answered that the man had been pushed off
the tower.  His card says so, because whoever wrote it knows the whole story;
beside it stands that he learns it later, and in twenty-three chapters nobody
had told him.  From the second chapter on that list was not shown any more,
since a good part of it had been learned.

Which part cannot be told from the words: “望潮台上跌一回，回来就成老爷了” has as much
of the thing in it as a line that says it outright.  So the model gets what
somebody does not know yet and the lines of the book about him, and names for
each thing the line in which he learns it; a line that is not there counts for
nothing.  What has been learned stays learned, with its chapter, on his card.
The rest is asked again before the next chapter, and only where the book has
said something new of him since.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from copy import deepcopy
from functools import partial
from typing import Any, NamedTuple

from app.llm.json_schemas import object_schema
from app.llm.together import all_answers
from app.story.cast import names_of
from app.story.epistemics import lines_about, not_yet_known
from app.story.lead_names import lead_of
from app.story.memory import nearness

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

KNOWS, NOT_YET = "已经知道", "还不知道"
# Of all the book has of somebody, so many lines for each thing, and whatever the last chapters say.
LINES, LAST = 12, 2
# So many things to a call.
AT_ONCE = 16
LEARNED_SCHEMA = object_schema({"items": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "line": {"type": "integer"}, "verdict": {"type": "string", "enum": [KNOWS, NOT_YET]}}, ["n", "line", "verdict"],
)}}, ["items"])

LEARNED_SYSTEM = f"""长篇小说的人物卡上记着每个人开篇时还不知道、后来才会知道的几件事。下面按人列出这些事，再按先后列出书里写过的、和这个人有关的每一行。一件一件答：写到现在，他自己是不是已经知道了。
- line：哪一行写着他当场看见、当面听见、有人告诉了他、他自己查了出来，或者他自己说了出来，写那一行方括号里的号；没有这样的一行，写 0；
- verdict：那一行说的就是这件事，写“{KNOWS}”；没有这样的一行，或者那一行只沾一点边、只够他起疑、说的是另一件事，写“{NOT_YET}”。
一件事问的是谁、在哪、多少、为什么、是这样还是那样，那一行里要有了答案才算知道；只知道有这回事、还没有答案，是“{NOT_YET}”。一件事里说了两三样，最要紧的那一样他知道了，就算知道。
只返回 JSON：{{"items":[{{"n":1,"line":0,"verdict":"{NOT_YET}"}}]}}"""


class _Asked(NamedTuple):
    name: str
    called: str
    things: list[str]
    lines: list[tuple[int, str]]


def _to_ask(project: dict[str, Any], index: int, card: dict[str, Any]) -> _Asked | None:
    """What is still open for one of the cast, and the lines it could stand in; ``None`` where nothing can have changed."""
    names, upto = names_of(card), int(card.get("learned_upto", 0) or 0)
    settled = {str(item.get("text", "")).strip() for item in card.get("learned") or [] if isinstance(item, dict)}
    things = [text for item in card.get("learns_later") or [] if (text := str(item).strip()) and text not in settled]
    lines = lines_about(project, index, names[0])
    if not things or not any(number > upto for number, _text in lines):
        return None
    kept = {place for place, (number, _text) in enumerate(lines) if number > max(upto, index - LAST)}
    for thing in things:
        near = nearness(thing, [text for _number, text in lines])
        kept.update(sorted(range(len(lines)), key=lambda place: -near[place])[:LINES])
    called = f"{names[0]}，也叫{'、'.join(names[1:4])}" if len(names) > 1 else names[0]
    return _Asked(names[0], called, things, [lines[place] for place in sorted(kept)])


def _in_calls(asked: list[_Asked]) -> list[list[_Asked]]:
    """Several people to a call, as long as it does not get too long a list."""
    calls: list[list[_Asked]] = []
    for one in asked:
        if calls and sum(len(item.things) for item in calls[-1]) + len(one.things) <= AT_ONCE:
            calls[-1].append(one)
        else:
            calls.append([one])
    return calls


async def _ask(project: dict[str, Any], index: int, people: list[_Asked], completion: Completion) -> dict[str, dict[str, int]]:
    """By name: what each has learned, with the chapter; nobody whose answers did not come."""
    things = [(one.name, thing) for one in people for thing in one.things]
    lines = [(one.name, *line) for one in people for line in one.lines]
    blocks, thing_at, line_at = [], 0, 0
    for one in people:
        blocks.append("\n".join([
            f"【{one.called}】", "这几件事：",
            *(f"{number}. {re.sub('[：:]', '（', thing, count=1)}{'）' if re.search('[：:]', thing) else ''}" for number, thing in enumerate(one.things, thing_at + 1)),
            "书里和他有关的：",
            *(f"[{number}] {f'第{chapter}章' if chapter else '开篇前'}：{text}" for number, (chapter, text) in enumerate(one.lines, line_at + 1)),
        ]))
        thing_at, line_at = thing_at + len(one.things), line_at + len(one.lines)
    learned: dict[str, dict[str, int]] = {}
    unanswered: list[int] = []

    def validate(result: dict[str, Any]) -> None:
        answers = {item.get("n"): item for item in result.get("items") or [] if isinstance(item, dict)}
        learned.clear()
        unanswered[:] = [number for number in range(1, len(things) + 1) if number not in answers]
        faults = [f"第 {number} 件没有答" for number in unanswered]
        for number, (name, thing) in enumerate(things, start=1):
            answer = answers.get(number) or {}
            found = learned.setdefault(name, {})
            if answer.get("verdict") != KNOWS:
                continue
            place = answer.get("line")
            held = isinstance(place, int) and 0 < place <= len(lines) and lines[place - 1][0] == name
            # Where he cannot name the line, it is at least not said of him that he does not know.
            found[thing] = lines[place - 1][1] if held else index
            if not held:
                faults.append(f"第 {number} 件写了“{KNOWS}”，line 不是{name}名下的一行：找不到那一行，就是“{NOT_YET}”")
        if faults:
            raise ValueError("；".join(faults[:6]))

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": LEARNED_SYSTEM}, {"role": "user", "content": "\n\n".join(blocks)}],
            temperature=0.1, max_tokens=300 + 40 * len(things), timeout_seconds=150, workload="planning",
            schema=LEARNED_SCHEMA, validate=validate,
        )
    except Exception:  # noqa: BLE001 - what nobody has looked up is not said of him, and asked again before the next chapter
        return {} if unanswered or not learned else learned
    return learned


async def look_up(project: dict[str, Any], index: int, completion: Completion) -> tuple[list[dict[str, Any]], list[str]]:
    """The cast with ``learned`` and ``learned_upto`` brought up to the chapters in front of the one at ``index``, and a line for the log."""
    cast = deepcopy(project.get("characters") or [])
    waiting = {
        names_of(card)[0]: card for card in cast
        if isinstance(card, dict) and names_of(card) and card.get("learns_later") and int(card.get("learned_upto", 0) or 0) < index
    }
    asked = [one for card in waiting.values() if (one := _to_ask(project, index, card))]
    open_still = {one.name for one in asked}
    for found in await all_answers(project.get("settings", {}), [
        partial(_ask, project, index, people, completion) for people in _in_calls(asked)
    ]):
        for name, things in found.items():
            waiting[name]["learned"] = [
                *(waiting[name].get("learned") or []), *({"text": text, "chapter_number": chapter} for text, chapter in things.items()),
            ]
            open_still.discard(name)
    for name, card in waiting.items():
        if name not in open_still:
            card["learned_upto"] = index
    lead = lead_of({**project, "characters": cast})
    unknown = [re.split("[：:]", text)[0] for text in not_yet_known(lead, index + 1)] if lead in waiting.values() else []
    name = (names_of(lead) or [""])[0]
    return cast, [f"对着前面写好的正文查过，{name}到第 {index + 1} 章还不知道：{'；'.join(unknown[:6])}"] if unknown else []
