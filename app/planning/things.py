"""Two things that look alike stay two.

A creditor comes to count the five registers that were copied for him.  He
opens them, finds a page with a cross on it and asks whether he is to be fobbed
off with a spoiled one.  The cross stands in the lead's own notebook, which he
keeps from everybody: whoever planned the volume had made one book of the two,
the planner copied it twice over, his reviewer struck out the one word that told
them apart, and so the chapter was written.  In a long book there are a dozen
papers, and any two of them can go this way.

Asked whether a plan mixes something up, the model says no.  Asked to sort every
word of the plan under a thing, it put the crossed page among the registers in
three plans out of six, because that is where the plan has it found.  So it is
asked two questions about every page that hangs in the air, and each by itself:
what was he doing who wrote on it, and what lay before him; and what had the
other one come to look through when he found it.  The comparing is done here,
and so is the looking after it: a line that still has him find that page goes
back once more.

What the plan's words stand for goes to the writer and the critics as well.
Who opens what was asked for every thing at first.  Nothing came of it but
false alarms: a man who came for a plate and opened his own register was told
to look at the plate.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.plan_facts import plan_rows
from app.story.authority_text import render_settled
from app.story.cast import card_names, person_meant

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Listing = dict[str, list[dict[str, Any]]]
Correct = Callable[[dict[str, Any], list[str]], Awaitable[dict[str, Any]]]

NAME_CHARS, HOLDS_CHARS = 24, 30
# So many of them a chapter's contract can hold before it becomes an inventory.
MOST = 5
# A plan is put right, and what was overlooked is put right after it.
ROUNDS = 2
_NOBODY = ("", "没有", "无")
_SCENE = re.compile(r"scene(\d+)\.")
_BRACKET = re.compile(r"[（(].*?[）)]")
_TEXT = {"type": "string"}
_TEXTS = {"type": "array", "items": _TEXT}
THINGS_SCHEMA = object_schema({
    "things": {"type": "array", "items": object_schema({"name": _TEXT, "whose": _TEXT, "holds": _TEXT, "called": _TEXTS})},
    "pages": {"type": "array", "items": object_schema({
        "said": _TEXTS, "made": _TEXT, "doing": _TEXT, "of": _TEXT, "found": _TEXT, "who": _TEXT, "inside": _TEXT,
    })},
}, ["things", "pages"])

THINGS_SYSTEM = """你替长篇小说管书里的东西。输入是已经写定的事实，和一章还没有动笔的计划，计划每一行前面有编号。写得长了，两样差不多的东西常常混成一样：来取甲的人翻开的是乙，乙里的一页说成了甲里的。请把计划里写着字、存着内容的东西（本子、单子、信、字条、契据、照片、录音之类）一样一样认清楚，不评好坏，不改计划。
先写 things，计划里有人拿着、翻看、写、念、点数、交出、收下、藏起的，每样一条：
- name：一看就知道是哪一样的名字，写明是谁的、记什么的，4 到 16 字，事实里有叫法的照着叫；两样不能同名；
- whose：它是谁的、归谁管，只写名字；
- holds：里面写着什么，15 字以内；
- called：计划里对它的各种叫法，逐字照抄，一种叫法一次。
再写 pages。计划里只说一页、一行、一处记号，没说它是哪一样里的，每一处写一条；自己就是一整样的（一封信、一张字条）不写。每一条分两头想，前一头想完再想后一头：
- said：计划里对它、对写在它上面的字和记号的各种叫法，逐字照抄，一种叫法一次；
- made：写上去、画上去、作废掉它的是哪一行，抄编号；计划里没有这一行，留空；
- doing：写它的人那时正在办什么事，10 字以内；
- of：办那件事，摊在他面前的是哪一样，抄 name。只看这件事本来记在哪里，后来谁翻到了它，这里不管；
- found：另一个人自己翻到它、指着它问话的是哪一行，抄编号；没有这样的人，后面三格都留空；
- who：那个人是谁，只写名字；
- inside：他这一趟是来点、来取、来查哪一样，才翻到它的，抄 name。of 和 inside 各写各的，对不上就照实写，不要凑成一样。
只输出 JSON：{"things":[{"name":"","whose":"","holds":"","called":[""]}],"pages":[{"said":[""],"made":"","doing":"","of":"","found":"","who":"","inside":""}]}"""


def _text(value: Any) -> str:
    return str(value or "").strip().strip("“”《》【】[]。；;")


def _standing(raw: Any, plan: str, least: int = 1) -> list[str]:
    """The words among these that really stand in the plan, each once."""
    return [said for said in dict.fromkeys(_text(item) for item in (raw if isinstance(raw, list) else [])) if len(said) >= least and said in plan]


def _sorted_out(result: dict[str, Any], rows: dict[str, tuple[str, str]], names: dict[str, str]) -> tuple[Listing, list[str]]:
    """What holds of an answer, and what is wrong with the rest."""
    plan, faults = "\n".join(text for _label, text in rows.values()), []
    things: list[dict[str, Any]] = []
    for item in result.get("things") or []:
        if not isinstance(item, dict):
            continue
        name, holds, called = _text(item.get("name")), _text(item.get("holds")), _standing(item.get("called"), plan)
        if name in [other["name"] for other in things]:
            faults.append(f"“{name}”写了两遍，两样东西不能同名")
        elif not name or not holds or len(name) > NAME_CHARS:
            faults.append(f"“{name[:20]}”的 name 要 4 到 16 字，holds 要写里面是什么")
        elif not called:
            faults.append(f"“{name}”在计划里叫什么，called 要照抄原话")
        else:
            things.append({"name": name, "whose": person_meant(names, _text(item.get("whose"))), "holds": holds, "called": called})
    known, pages = [item["name"] for item in things], []
    for item in result.get("pages") or []:
        if not isinstance(item, dict):
            continue
        said, of, who, inside = _standing(item.get("said"), plan, 2), *(_text(item.get(key)) for key in ("of", "who", "inside"))
        written = "、".join(map(str, item.get("said") or [])) if isinstance(item.get("said"), list) else ""
        if not said:
            faults.append(f"pages 里的“{written[:24]}”计划里没有，said 要照抄原话")
        elif of not in known:
            faults.append(f"“{said[0]}”的 of 写的“{of}”不在 things 里，抄 name")
        elif inside not in (*_NOBODY, *known):
            faults.append(f"“{said[0]}”的 inside 写的“{inside}”不在 things 里，抄 name")
        else:
            seen = who not in _NOBODY and inside not in _NOBODY
            pages.append({
                "said": said, "of": of, "doing": _text(item.get("doing")),
                **{key: code if (code := _text(item.get(key))) in rows else "" for key in ("made", "found")},
                "who": person_meant(names, who) if seen else "", "inside": inside if seen else "",
            })
    return {"things": things, "pages": pages}, faults


async def tell_apart(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> Listing | None:
    """``{"things", "pages"}`` of the chapter as planned, only what really stands in it; ``None`` when nobody could say."""
    rows = {code: (label, text) for code, label, text in plan_rows(plan)}
    listed = "\n".join(f"[{code}] {label}：{text}" for code, (label, text) in rows.items())
    if not rows:
        return {"things": [], "pages": []}
    names, held = card_names(project), []

    def validate(result: dict[str, Any]) -> None:
        listing, faults = _sorted_out(result, rows, names)
        held.append(listing)
        if faults:
            raise ValueError("；".join(dict.fromkeys(faults)))

    try:
        await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": THINGS_SYSTEM},
                {"role": "user", "content": f"{render_settled(project, listed, index, scale=0.6)}\n\n【第{index + 1}章的计划（还没有动笔）】\n{listed}"},
            ],
            temperature=0.1, max_tokens=1600, timeout_seconds=180, workload="planning", schema=THINGS_SCHEMA, validate=validate, think=CHECK,
        )
    except Exception:  # noqa: BLE001 - what holds of the last answer is better than nothing
        return held[-1] if held and held[-1]["things"] else None
    return held[-1] if held else None


def _scene(code: str) -> str:
    found = _SCENE.match(code)
    return found[1] if found else ""


def _has_it_so(page: dict[str, Any], people: list[str], names: list[str], code: str, text: str) -> bool:
    """Whether a line of the plan has ``people`` find the page, and does not say itself by one of ``names`` what it is in.

    In the scene in which it was written on, it belongs.
    """
    here, written, seen = _scene(code), _scene(page["made"]), _scene(page["found"])
    if code == page["made"] or code.startswith("avoid") or here and here == written != seen or any(name in text for name in names):
        return False
    return any(
        any(said in part for said in page["said"]) and (here and here == seen or any(name in part.casefold() for name in people))
        for part in re.split(r"[；。]", text)
    )


def _mix_ups(project: dict[str, Any], plan: dict[str, Any], listing: Listing) -> list[tuple[dict[str, Any], list[str]]]:
    """Every page somebody finds in a thing it is no part of, with the codes of the lines that have it so.

    There is nothing wrong with a man who opens what is his own.
    """
    rows, things = plan_rows(plan), {item["name"]: item for item in listing["things"]}
    cards, found = card_names(project), []
    for page in listing["pages"]:
        who, of, inside = page["who"], page["of"], page["inside"]
        if not who or of == inside or things[of]["whose"] == who:
            continue
        people = [who, *(alias for alias, name in cards.items() if name == who)]
        bare = _BRACKET.sub("", of)
        names = [bare, *(
            word for word in things[of]["called"] if len(word) > 1 and word not in things[inside]["called"]
            and (word in bare or not any(word in said or said in word for said in page["said"]))
        )]
        if codes := [code for code, _label, text in rows if _has_it_so(page, people, names, code, text)]:
            found.append((page, codes))
    return found


def mixed_up(project: dict[str, Any], plan: dict[str, Any], listing: Listing) -> list[str]:
    """What is to be put right, one line for every page that is found in the wrong thing."""
    holds = {item["name"]: item["holds"] for item in listing["things"]}
    return [
        f"{page['who']}是来看“{page['inside']}”（{holds[page['inside']]}）的，计划却让他翻到了“{page['said'][0]}”。"
        f"那是{page['doing'] or '另一回'}的时候写在“{page['of']}”（{holds[page['of']]}）里的，“{page['inside']}”里没有。"
        f"他挑的毛病、问的话、听到的解释都改成“{page['inside']}”自己身上的，“{page['of']}”不摆到他面前。要改的是这几行，一行不漏：{'、'.join(codes)}"
        for page, codes in _mix_ups(project, plan, listing)
    ]


def thing_lines(plan: dict[str, Any], listing: Listing) -> list[str]:
    """What the plan's words for them stand for, for the writer and the critics; nothing when there is only one to speak of.

    A word used for two of them says nothing about either.
    """
    texts = [text for _code, _label, text in plan_rows(plan)]
    pages = {said: page["of"] for page in listing["pages"] for said in page["said"]}
    used = Counter(word for item in listing["things"] for word in item["called"])
    named: list[tuple[int, str]] = []
    for item in listing["things"]:
        words = [word for word in item["called"] if len(word) > 1 and used[word] == 1 and pages.get(word, item["name"]) == item["name"]]
        parts = [said for said, of in pages.items() if of == item["name"]]
        times = sum(any(word in text for word in (item["name"], *item["called"], *parts)) for text in texts)
        if not times:
            continue
        standing = [[word for word in some if any(word in text for text in texts)][:3] for some in ([word for word in words if word not in item["name"] and word not in parts], parts)]
        notes = [f"“{'”“'.join(some)}”{what}" for some, what in zip(standing, ("就是它", "写在它里面"), strict=True) if some]
        named.append((times, f"{item['name']}：{item['holds'][:HOLDS_CHARS]}" + (f"（计划里说的{'，'.join(notes)}）" if notes else "")))
    kept = sorted(named, key=lambda row: -row[0])[:MOST]
    return [line for _times, line in kept] if len(kept) > 1 else []


async def keep_apart(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion, correct: Correct) -> dict[str, Any]:
    """The plan ``correct`` makes of it when told what it mixes up, with ``things``: what is which in this chapter.

    What is still mixed up afterwards may at least not happen on the page.
    """
    listing = await tell_apart(project, index, plan, completion)
    if listing is None:
        plan = await correct(plan, [])
        return {**plan, "things": [], "warnings": [*(plan.get("warnings") or []), "计划里的几样东西没有分清（问了模型没有答好），写出来以后留意有没有两样混成一样"]}
    for _round in range(ROUNDS):
        before, mixed = plan_rows(plan), mixed_up(project, plan, listing)
        plan = await correct(plan, mixed)
        if not mixed or plan_rows(plan) == before or not _mix_ups(project, plan, listing):
            break
    if left := _mix_ups(project, plan, listing):
        forbidden = [f"{page['who']}不会翻到“{page['said'][0]}”，那写在“{page['of']}”里，他来看的是“{page['inside']}”" for page, _codes in left]
        plan = {
            **plan, "must_avoid": list(dict.fromkeys([*forbidden, *(plan.get("must_avoid") or [])]))[:8],
            "warnings": [*(plan.get("warnings") or []), *(f"计划里两样东西还是混在一起：{line}" for line in dict.fromkeys(forbidden))],
        }
    return {**plan, "things": thing_lines(plan, listing)}
