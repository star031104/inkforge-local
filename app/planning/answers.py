"""Settle who stands behind each mystery before anything is built on the answer.

The bible writes its answers in one breath with everything else, and an
office slips in where a person belongs: 宇字塘段长与闸官 pushed the hero, and
宇字塘段长 is the woman who helps him for thirty chapters.  Every volume then
follows that answer.  So each answer is judged on its own: who did it, why,
how and in which chapter it comes out.  The program knows which office belongs
to whom and refuses an answer that names only the office, and it refuses one
that makes a culprit of somebody the author clears.  A culprit the ending says
nothing about gets a sentence in it, or nobody ever hears of him again.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_ANSWERS_PROMPT
from app.planning.sides import cast_lines, cleared_lines, cleared_people, names_of

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

_CLAUSE_END = re.compile(r"[，,。；;、：:（(\s]")
_SENTENCE = re.compile(r"[^。；！？\n]+")
_ENDED = re.compile(r"[^。！？\n]+[。！？\n]*")
# 十一岁, 敲了四十年潮鼓 say something about a person, but do not name one.
_NO_TITLE = re.compile(r"[岁年\d]|人物|主角|角色")
_CHINESE = re.compile(r"[\u4e00-\u9fff]+")
TITLE_LENGTH = (3, 12)
TRUTH_LENGTH = (12, 160)
FATE_LENGTH = (6, 60)
# 另外半块在谁手里，就是谁约他上的台: how the author lets a reader tell who it was.
_TELLTALE = re.compile(r"[^，,。；;！？\n]{2,20}在谁(?:的?手[里上]|身上|那里|家里?)[，,]?(?:那?就是|便是)谁[^，,。；;！？\n]{2,24}")
# Chapters a book keeps for what its climax costs.
AFTERMATH = 0.1
TRIES = 2
# 钟四娘与冯七合谋 accuses her; 钟四娘发现冯七与人合谋 does not.
_PLOT = r"[^，,。；;]{0,12}?(?:合谋|同谋|串通|联手|指使|主使|授意)"
_ONLOOKER = re.compile(r"发现|看见|撞见|知道|识破|揭|指认|怀疑|听|被|遭|逼")

_TEXT = {"type": "string"}
ANSWERS_SCHEMA = object_schema({
    "answers": {
        "type": "array",
        "items": object_schema(
            {
                "number": {"type": "integer"},
                "people": {"type": "array", "items": object_schema(
                    {"name": _TEXT, "identity": _TEXT, "harm": {"type": "boolean"}, "why": _TEXT, "fate": _TEXT},
                )},
                "problem": _TEXT, "truth": _TEXT, "reveal": _TEXT, "chapter": {"type": "integer"},
            },
            ["number", "people", "truth", "reveal"],
        ),
    },
})


def titles(project: dict[str, Any]) -> dict[str, list[str]]:
    """What a card calls its person before the first comma: ``{宇字塘段长: [钟四娘]}``.

    A title two cards share names nobody and is left out.
    """
    found: dict[str, list[str]] = {}
    shared: set[str] = set()
    for item in project.get("characters", []):
        if not isinstance(item, dict) or not (names := names_of(item)):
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


def _bare_titles(project: dict[str, Any], text: Any) -> dict[str, str]:
    """``{title: name}`` for every title in a sentence that does not say whose it is."""
    known = titles(project)
    return {
        title: names[0]
        for sentence in _SENTENCE.findall(str(text or ""))
        for title, names in known.items()
        if title in sentence and not any(name in sentence for name in names)
    }


def unnamed_people(project: dict[str, Any], text: Any) -> list[str]:
    """``“宇字塘段长”就是钟四娘`` for every bare title in the text."""
    return [f"“{title}”就是{name}" for title, name in _bare_titles(project, text).items()]


def _own_name(name: str, identity: str) -> str:
    """冯七 for 闸官冯七, when the identity says 闸官 as well."""
    if not _CHINESE.fullmatch(name):
        return name
    return next((name[cut:] for cut in range(len(name) - 2, 1, -1) if name[:cut] in identity), name)


def _newcomers(project: dict[str, Any], people: Any, truth: str) -> list[dict[str, str]]:
    """The guilty whom neither a card nor the author's text knows; they have to be met before they are unmasked."""
    known = {name for item in project.get("characters", []) if isinstance(item, dict) for name in names_of(item)}
    author = f"{project.get('production_spec', '')}{project.get('premise', '')}"
    rows: list[dict[str, str]] = []
    for item in people if isinstance(people, list) else []:
        if not isinstance(item, dict) or item.get("harm") is not True:
            continue
        identity = str(item.get("identity", "") or "").strip()
        name = _own_name(str(item.get("name", "") or "").strip(), identity)
        if not 2 <= len(name) <= 6 or name not in truth or name in author:
            continue
        if not any(name in other or other in name for other in known):
            rows.append({"name": name, "identity": identity[:40]})
    return rows


def with_fates(ending: str, fates: Iterable[tuple[list[str], str]]) -> str:
    """The ending with a sentence for every culprit it says nothing about, right behind the day of the climax.

    ``fates`` are ``(names of one person, what becomes of them)``.
    """
    sentences = _ENDED.findall(ending)
    # Two answers about one man each say what becomes of him; he is punished once, and the fuller sentence stays.
    missing: dict[str, str] = {}
    for names, text in fates:
        if not any(name in ending for name in names):
            missing[names[0]] = max(missing.get(names[0], ""), text or "", key=len)
    told = [f"{(text or f'{name}为自己做过的事受到追究').rstrip('。；！？')}。" for name, text in missing.items()]
    return "".join([*sentences[:1], *told, *sentences[1:]])


def _fates(people: Any, truth: str, aliases: dict[str, list[str]]) -> list[tuple[list[str], str]]:
    rows = []
    for item in people if isinstance(people, list) else []:
        if not isinstance(item, dict) or item.get("harm") is not True:
            continue
        name = _own_name(str(item.get("name", "") or "").strip(), str(item.get("identity", "") or ""))
        if not 2 <= len(name) <= 6 or name not in truth:
            continue
        names = next((known for known in aliases.values() if name in known), [name])
        fate = str(item.get("fate", "") or "").strip()
        usable = FATE_LENGTH[0] <= len(fate) <= FATE_LENGTH[1]
        rows.append((names, fate if usable and name in fate else f"{name}{fate}" if usable else ""))
    return rows


def _accused(row: dict[str, Any], cleared: dict[str, dict[str, str]], aliases: dict[str, list[str]]) -> list[str]:
    """People the author clears whom this answer makes guilty, or names without saying what they did."""
    truth = str(row.get("truth", "") or "")
    judged = {str(item.get("name", "")).strip(): item for item in row.get("people", []) if isinstance(item, dict)}
    found = []
    for person in cleared:
        names = aliases.get(person, [person])
        entries = [item for name, item in judged.items() if any(own in name for own in names)]
        plots = [match[0] for name in names for match in re.finditer(re.escape(name) + _PLOT, truth)]
        if any(item.get("harm") is True for item in entries) or any(not _ONLOOKER.search(plot) for plot in plots):
            found.append(f"{person}被写成了做这件事的人，可作者写的是“{cleared[person]['quote']}”，换成另一个人")
        elif not entries and any(name in truth for name in names):
            found.append(f"truth 提到{person}，people 里没有写他在这件事里做了什么")
    return found


def check_answers(
    project: dict[str, Any], answers: list[dict[str, Any]], cleared: dict[str, dict[str, str]]
) -> Callable[[dict[str, Any]], None]:
    aliases = {names[0]: names for item in project.get("characters", []) if isinstance(item, dict) and (names := names_of(item))}

    def validate(result: dict[str, Any]) -> None:
        rows = by_number(result)
        for number, answer in enumerate(answers, start=1):
            truth = str(rows.get(number, {}).get("truth", "") or "").strip()
            if not TRUTH_LENGTH[0] <= len(truth) <= TRUTH_LENGTH[1]:
                raise ValueError(f"第 {number} 条谜底没有给出结论：{answer['question']}")
            if doubts := unnamed_people(project, truth):
                raise ValueError(
                    f"第 {number} 条谜底里{'、'.join(doubts)}：真是这个人做的就写名字，不是就另写一个人的名字和身份"
                )
            if accused := _accused(rows[number], cleared, aliases):
                raise ValueError(f"第 {number} 条谜底：{'；'.join(accused)}")
    return validate


def by_number(result: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {
        int(item["number"]): item for item in result.get("answers", [])
        if isinstance(item, dict) and str(item.get("number", "")).strip().isdigit()
    }


def telltales(text: Any) -> list[str]:
    """Where the author says by what a person will be known: 另外半块在谁手里，就是谁约他上的台."""
    return list(dict.fromkeys(_TELLTALE.findall(str(text or ""))))


def _doubts(project: dict[str, Any], answers: list[dict[str, Any]], cleared: dict[str, dict[str, str]]) -> list[str]:
    """What the program sees in the first answers: whose office stands there, and whether the author clears them."""
    lines = []
    for number, item in enumerate(answers, start=1):
        for title, name in _bare_titles(project, item["truth"]).items():
            lines.append(
                f"- 第 {number} 条写的“{title}”是{name}的职务，写的时候没有认出来。作者写明{name}是清白的："
                f"这一条里害人、灭证、瞒人的事不是{name}做的，换成另一个人；只有受害、作证的地方才写{name}"
                if name in cleared else
                f"- 第 {number} 条写的“{title}”是{name}的职务：真是这个人做的就写名字，不是就换成另一个人"
            )
    for sign in telltales(project.get("production_spec", "") or project.get("premise", "")):
        lines.append(f"- 作者给了认人的记号：“{sign}”。哪一条谜底写这样东西丢了、被别人捡走、转到了别人手里，就改成到揭开时还在他手里")
    return lines


def _frame(project: dict[str, Any], bible: dict[str, Any]) -> str:
    """How long the book is, where its last fixed day falls, and how it ends."""
    total = _chapters(project)
    fixed = project.get("planning", {}).get("fixed_dates", [])
    day = f"{fixed[-1].get('date', '')}（{fixed[-1].get('event', '')}）" if fixed else "高潮"
    length = f"全书 {total} 章，{day}大约在第 {total - max(1, round(total * AFTERMATH))} 章，后面几章写它的后果。" if total else ""
    return "\n".join(part for part in (length, f"结局：{bible['ending_state']}" if bible.get("ending_state") else "") if part)


def _chapters(project: dict[str, Any]) -> int:
    return int(project.get("narrative", {}).get("target_chapters", 0) or 0)


def _chapter(row: dict[str, Any], total: int, before: Any) -> int:
    """The chapter a judged answer names, or the one it had."""
    named = row.get("chapter")
    return named if isinstance(named, int) and not isinstance(named, bool) and 1 <= named <= total else int(before or 0)


async def settle_answers(
    project: dict[str, Any], bible: dict[str, Any], completion: Completion, affair: dict[str, Any] | None = None
) -> tuple[dict[str, Any], list[str]]:
    """``(bible, notes)`` with every answer judged; a failed call leaves the answers as they were.

    ``affair`` is what was thought out before the bible: the past the answers
    come from, and whom the author clears.
    """
    raw = bible.get("mystery_answers") if isinstance(bible.get("mystery_answers"), list) else []
    answers = [item for item in raw if isinstance(item, dict) and item.get("question") and item.get("truth")]
    if not answers:
        return bible, []
    notes: list[str] = []
    affair = affair or {}
    try:
        cleared = affair["cleared"] if affair.get("cleared") else await cleared_people(project, completion)
    except Exception as exc:  # noqa: BLE001 - the answers are judged without the list
        cleared = {}
        notes.append(f"没有分清人物各站在哪一边：{str(exc)[:120]}")
    author = author_block(project, project.get("production_spec", "") or project.get("premise", ""), 12000, 4000)
    listed = "\n".join(
        f"{number}. 问：{item['question']}\n   初步的答案：{item['truth']}\n   怎样揭开：{item.get('reveal', '')}"
        + (f"\n   初定在第 {item['reveal_chapter']} 章揭开" if item.get("reveal_chapter") else "")
        for number, item in enumerate(answers, start=1)
    )
    doubts, frame = _doubts(project, answers, cleared), _frame(project, bible)
    context = "\n".join(part for part in (
        author,
        f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
        f"【人物表】\n{cast_lines(project)}",
        f"【作者写明清白的人】\n{cleared_lines(cleared)}" if cleared else "",
        f"【全书的长短和结局】\n{frame}" if frame else "",
        f"【先单独想好的旧事，各条谜底都从它来】\n{affair['past']}" if affair.get("past") else "",
        f"【初步写好的谜底】\n{listed}",
        "【程序对照原文和人物表找到的】\n" + "\n".join(doubts) if doubts else "",
    ) if part)
    for attempt in range(1, TRIES + 1):
        try:
            result, _warnings = await completion(
                project.get("settings", {}),
                [{"role": "system", "content": DIRECTOR_ANSWERS_PROMPT}, {"role": "user", "content": context}],
                temperature=0.2, max_tokens=800 + 440 * len(answers), timeout_seconds=240, workload="planning",
                schema=ANSWERS_SCHEMA, validate=check_answers(project, answers, cleared), think=CHECK,
            )
            break
        except Exception as exc:  # noqa: BLE001 - the book can be planned on the first answers
            if attempt == TRIES:
                return bible, [*notes, f"谜底没有逐条核对，照原来的继续：{str(exc)[:200]}", *(f"请留意：{line[2:]}" for line in doubts)]
            context += f"\n【上一次的结论没有通过检查】\n{str(exc)[:400]}"
    judged = by_number(result)
    settled = []
    fates: list[tuple[list[str], str]] = []
    aliases = {names[0]: names for item in project.get("characters", []) if isinstance(item, dict) and (names := names_of(item))}
    for number, item in enumerate(answers, start=1):
        row = judged[number]
        truth = str(row["truth"]).strip()
        settled.append({
            **item, "truth": truth, "reveal": str(row.get("reveal", "") or "").strip() or item.get("reveal", ""),
            "reveal_chapter": _chapter(row, _chapters(project), item.get("reveal_chapter")),
            "newcomers": _newcomers(project, row.get("people"), truth),
        })
        fates += _fates(row.get("people"), truth, aliases)
        problem = str(row.get("problem", "") or "").strip().rstrip("。")
        if truth != str(item["truth"]).strip() and problem:
            notes.append(f"谜底“{item['question']}”改过：{problem[:80]}。现在是：{truth[:100]}")
    ending = str(bible.get("ending_state", "") or "")
    return {**bible, "mystery_answers": settled, "ending_state": with_fates(ending, fates) if ending else ending}, notes
