"""A stock of small things out of the lead's old days, for the chapters that have to bring them back.

The card says it once: he read a gauge for fourteen years; he reported twenty
minutes too late, and a man did not come back.  A writer who is asked every few
chapters to touch on it has nothing but that sentence, and writes it again.  So
one call takes the sentence apart before the first chapter that needs it: what
stood on the sill, what the other man always said when he came off his shift.
Seven for the life he had, four for the thing that weighs on him; when they are
used up, which in a long novel they will be, there is another call.

What calls such a thing up has to happen where he lives now, so the call is
given the places of the chapters so far and the things that lie about there:
left to itself it had somebody tear open a paper sachet over his tea, under a
dynasty that has none.  And every third line was about food, so three have to do.

They are put on his card.  Whatever a chapter makes of one of them, the next
chapters know it, and the author can change the list before it is used.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_OLD_DAYS_PROMPT
from app.planning.scenes import normalize_scenes
from app.story.anchors import former_life, lead_past, reader_anchors, touches
from app.story.cast import cast_names
from app.story.continuity_state import item_states
from app.story.lead_names import lead_of
from app.story.old_days import EVERY_DAY, FIELD, OLD_MATTER, Side, not_given, old_days

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# How many of each kind are asked for, and how many make the call worth its answer.
WANTED = {OLD_MATTER: 4, EVERY_DAY: 7}
ENOUGH = {OLD_MATTER: 2, EVERY_DAY: 4}
WHAT_CHARS, WHEN_CHARS = (8, 60), (2, 30)
# So much of a line stands in another one: it is the same thing once more.
SAME = 0.5
TOLD_LINES, TOLD_CHARS = 12, 90
# Where he goes in and out now, and what lies about there.
PLACES, THINGS = 12, 24
# So many of a list may be about eating and drinking.
MEALS = 3
_MEAL = re.compile(r"[吃喝嚼饭粥汤菜饼糖酒茶]|馒头|面条|泡面|包子|饺子")
_SENTENCES = re.compile(r"[^。！？\n]+")
_WORDS = re.compile(r"\W+")
# 十四年, 二十分钟: a number of these is a fact of his life and stands on his card, or it is wrong.
_FACT = re.compile(r"[零〇一二两三四五六七八九十百千万\d]+(?:多|来|几)?(?:年|岁|分钟|小时|条命|个人|里地|公里)")
_TEXT = {"type": "string"}
OLD_DAYS_SCHEMA = object_schema({"sides": {"type": "array", "items": object_schema(
    {"side": {"type": "string", "enum": [OLD_MATTER, EVERY_DAY]}, "what": _TEXT, "when": _TEXT}, ["side", "what", "when"],
)}}, ["sides"])


def _grounds(project: dict[str, Any]) -> dict[str, str]:
    """What the card says of each kind; a kind it says nothing of is not asked for."""
    past = lead_past(project)
    return {kind: text for kind, text in ((OLD_MATTER, past["text"] if past else ""), (EVERY_DAY, former_life(project))) if text}


def run_out(project: dict[str, Any], index: int) -> list[str]:
    """The kinds of which nothing is left for chapter ``index + 1`` and those after it."""
    lead = lead_of(project)
    return [kind for kind in _grounds(project) if not not_given(project, index, lead, kind)] if index else []


def _pairs(text: str) -> set[str]:
    packed = _WORDS.sub("", text)
    return {packed[at:at + 2] for at in range(len(packed) - 1)}


def _alike(one: str, other: str) -> bool:
    left, right = _pairs(one), _pairs(other)
    return bool(left and right) and len(left & right) >= SAME * min(len(left), len(right))


def _sorted_out(
    raw: Any, kinds: dict[str, str], stock: list[Side], taken: list[Side], names: Iterable[str], known: str
) -> tuple[list[Side], list[str]]:
    """``(the lines that can stand, what is wrong with the others)``; ``stock`` was there before, ``taken`` is of this call."""
    good: list[Side] = []
    faults: list[str] = []
    facts = set(_FACT.findall(known))
    for row in raw if isinstance(raw, list) else []:
        if not isinstance(row, dict):
            continue
        what, when = (str(row.get(key, "") or "").strip().strip("。；;（）()") for key in ("what", "when"))
        side = Side(str(row.get("side", "")).strip(), re.sub(r"[（(][^（）()]*[）)]", "", what), when.removesuffix("的时候"))
        shown = side.what[:16]
        if side.of not in kinds:
            faults.append(f"“{shown}”的 side 只能写{'、'.join(kinds)}")
        elif not WHAT_CHARS[0] <= len(side.what) <= WHAT_CHARS[1]:
            faults.append(f"“{shown}”的 what 要写 15 到 40 个字")
        elif not WHEN_CHARS[0] <= len(side.when) <= WHEN_CHARS[1]:
            faults.append(f"“{shown}”的 when 要写 8 到 20 个字")
        elif name := next((name for name in names if name in side.what + side.when), ""):
            faults.append(f"“{shown}”里写到了{name}：书里现在的人，从前还不认得")
        elif fact := next((found for found in _FACT.findall(side.what) if found not in facts), ""):
            faults.append(f"“{shown}”里的“{fact}”卡片和原文里都没有，数目不要自己添")
        elif _alike(side.what, kinds[side.of]):
            faults.append(f"“{shown}”就是卡片上的那一句，要写的是那一句里头一样看得见的小东西")
        elif same := next((other for other in (*stock, *taken, *good) if _alike(side.what, other.what)), None):
            faults.append(f"“{shown}”和“{same.what[:16]}”是同一件，换一件")
        elif _MEAL.search(side.what) and sum(bool(_MEAL.search(other.what)) for other in (*taken, *good)) >= MEALS:
            faults.append(f"“{shown}”又是吃的喝的，已经有 {MEALS} 件了，换一样")
        else:
            good.append(side)
    return good, faults


def _told(project: dict[str, Any], index: int) -> list[str]:
    """What the chapters already written have said of his old days."""
    past, former, names = lead_past(project), former_life(project), cast_names(project)
    words = [word for anchor in reader_anchors(project, names) for word in anchor["words"] if word in former]
    return list(dict.fromkeys(
        sentence.strip()[:TOLD_CHARS] for chapter in project.get("chapters", [])[:index]
        for sentence in _SENTENCES.findall(str(chapter.get("content", "") or ""))
        if any(word in sentence for word in words) or past and touches(sentence, past, names)
    ))[-TOLD_LINES:]


def _life_now(project: dict[str, Any], index: int) -> str:
    """Where the chapters so far took place and what he has to do with there: something of it calls the old days up."""
    places = Counter(
        scene["place"] for chapter in project.get("chapters", [])[:index]
        for scene in normalize_scenes((chapter.get("plan") or {}).get("scenes")) if scene["place"]
    )
    things = dict.fromkeys(re.split(r"[（(]", name)[0].strip() for name in item_states(project.get("memory", {}), index + 1))
    return "\n".join(part for part in (
        f"- 他进出的地方：{'、'.join(place for place, _count in places.most_common(PLACES))}" if places else "",
        f"- 他碰得到的东西：{'、'.join([*things][-THINGS:])}" if things else "",
    ) if part)


async def stock_old_days(project: dict[str, Any], index: int, completion: Completion) -> tuple[list[dict[str, Any]], list[str]]:
    """``(all cards, notes)``: the lead's with new lines where chapter ``index + 1`` finds none left.  Never stops the book."""
    cards, lead = list(project.get("characters", []) or []), lead_of(project)
    grounds = _grounds(project)
    kinds = {kind: grounds[kind] for kind in run_out(project, index)}
    if not kinds:
        return cards, []
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    stock = old_days(lead)
    known = "\n".join([author, *(str(value) for value in lead.values() if isinstance(value, str))])
    told, now = _told(project, index), _life_now(project, index)
    names = [name for name in cast_names(project) if len(name) > 1 and not any(name in text for text in grounds.values())]
    taken: list[Side] = []

    def validate(result: dict[str, Any]) -> None:
        good, faults = _sorted_out(result.get("sides"), kinds, stock, taken, names, known)
        taken.extend(good)
        short = [f"{kind}要 {WANTED[kind]} 件，合用的只有 {count} 件" for kind in kinds if (count := sum(side.of == kind for side in taken)) < ENOUGH[kind]]
        if short:
            raise ValueError("；".join([*short, *faults[:8]]))

    try:
        await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIRECTOR_OLD_DAYS_PROMPT},
                {"role": "user", "content": "\n\n".join(part for part in (
                    author_block(project, author, 5000, 1800),
                    f"【主角】{lead.get('name', '')}：{lead.get('role', '')}。{lead.get('description', '')}\n脾气：{lead.get('personality', '')}",
                    "【要备的，side 照抄头两个字】\n" + "\n".join(f"- {kind}，{WANTED[kind]} 件。卡片上只有这一句：{text}" for kind, text in kinds.items()),
                    f"【他现在的日子】\n{now}" if now else "",
                    "【前面的章里已经写过的，不再写】\n" + "\n".join(f"- {line}" for line in told) if told else "",
                    "【已经备过的，不再写】\n" + "\n".join(f"- {side.what}" for side in stock) if stock else "",
                    "【书里现在的人，一个也不写进去】\n" + "、".join(names[:40]) if names else "",
                ) if part)},
            ],
            temperature=0.8, max_tokens=300 + 90 * sum(WANTED[kind] for kind in kinds), timeout_seconds=240, workload="planning",
            schema=OLD_DAYS_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception as exc:  # noqa: BLE001 - the chapter can be written with the sentence on the card
        if not taken:
            return cards, [f"主角从前的小事没有备成，照人物卡上的那一句写：{str(exc)[:120]}"]
    lines = [side.line for kind in kinds for side in [side for side in taken if side.of == kind][:WANTED[kind]]]
    whole = "\n".join(part for part in (str(lead.get(FIELD, "") or "").strip(), *lines) if part)
    return [{**card, FIELD: whole} if card is lead else card for card in cards], [
        f"给主角备了 {len(lines)} 件从前的小事，写在人物卡上，隔几章想起一件（{lines[0]}；{lines[-1]}）"
    ]
