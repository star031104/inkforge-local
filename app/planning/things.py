"""Two things that look alike stay two.

A creditor comes to count the five registers that were copied for him.  He
opens them, finds a page with a cross on it and asks whether he is to be fobbed
off with a spoiled one.  The cross stands in the lead's own notebook, which he
keeps from everybody: whoever planned the volume had made one book of the two,
the planner copied it twice over, his reviewer struck out the one word that told
them apart, and so the chapter was written.  In a long book there are a dozen
papers, and any two of them can go this way.

Asked whether a plan mixes something up, the model says no.  So it only has to
say which is which: every thing with writing in it by its full name, every place
where the plan speaks of it, who opens it, and what that person had come for.
The comparing is done here.  The names go to the writer and the critics as well,
with the words the plan uses for each.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.plan_facts import plan_rows
from app.story.authority_text import render_settled

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Listing = dict[str, list[dict[str, Any]]]

OWN, GIVEN, NOTHING = "自己动手", "主人给的", "没有"
NAME_CHARS, HOLDS_CHARS, LINE_CHARS = 24, 30, 60
# So many of them a chapter's contract can hold before it becomes an inventory.
MOST = 5
_TEXT = {"type": "string"}
THINGS_SCHEMA = object_schema({
    "things": {"type": "array", "items": object_schema({
        "name": _TEXT, "holds": _TEXT, "words": {"type": "array", "items": object_schema({"code": _TEXT, "said": _TEXT})},
    })},
    "uses": {"type": "array", "items": object_schema({
        "code": _TEXT, "who": _TEXT, "thing": _TEXT, "how": {"type": "string", "enum": [OWN, GIVEN]}, "came_for": _TEXT,
    })},
}, ["things", "uses"])

THINGS_SYSTEM = f"""你替长篇小说管书里的东西。输入是已经写定的事实，和一章还没有动笔的计划，计划每一行前面有编号。写得长了，两样差不多的东西常常混成一样：来取甲的人翻开的是乙，乙里的一页说成了甲里的。请把计划里写着字、存着内容的东西（本子、单子、信、字条、契据、照片、录音之类）一样一样认清楚，不评好坏，不改计划。
先写 things，计划里有人拿着、翻看、写、念、点数、交出、收下、藏起的，每样一条：
- name：一看就知道是哪一样的名字，写明是谁的、记什么的，4 到 16 字，事实里有叫法的照着叫；两样不能同名；
- holds：里面写着什么，15 字以内；
- words：计划里说到它的每一处，code 抄那一行的编号，said 照抄那一行里叫它的那几个字。只说了一页、一行、一个记号的，先想清楚这是谁、在哪一场、为了什么事写上去的，写在哪一样里，就归到哪一样名下。
再写 uses，计划里每一处有人翻看、点数、念出、拿走、收下它：
- code 抄那一行的编号；who 谁，只写名字；
- thing 他碰的是哪一样，抄 name；
- how 自己翻到、点到、拿到的写“{OWN}”；主人递给他、念给他听的写“{GIVEN}”；
- came_for 他这一趟本来是冲哪一样来的（来取的、来点的、来查的），抄 name；不是冲哪一样来的，写“{NOTHING}”。
只输出 JSON：{{"things":[{{"name":"","holds":"","words":[{{"code":"","said":""}}]}}],"uses":[{{"code":"","who":"","thing":"","how":"{OWN}","came_for":"{NOTHING}"}}]}}"""


def _text(value: Any) -> str:
    return str(value or "").strip().strip("“”《》【】。；;")


async def tell_apart(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> Listing:
    """``{"things", "uses"}`` of the chapter as planned, only what really stands in its lines; empty when nobody could say."""
    rows = {code: (label, text) for code, label, text in plan_rows(plan)}
    listed = "\n".join(f"[{code}] {label}：{text}" for code, (label, text) in rows.items())
    if not rows:
        return {"things": [], "uses": []}
    found: Listing = {"things": [], "uses": []}

    def validate(result: dict[str, Any]) -> None:
        things = [
            {
                "name": _text(item.get("name")), "holds": _text(item.get("holds")),
                "words": [
                    {"code": word["code"], "said": _text(word.get("said"))} for word in item.get("words") or []
                    if isinstance(word, dict) and word.get("code") in rows and _text(word.get("said")) and _text(word.get("said")) in rows[word["code"]][1]
                ],
            }
            for item in result.get("things") or [] if isinstance(item, dict)
        ]
        names = [item["name"] for item in things]
        faults = [f"“{name}”写了两遍，两样东西不能同名" for name, times in Counter(names).items() if times > 1]
        faults += [f"“{item['name'][:20]}”的 name 要 4 到 16 字，holds 要写里面是什么" for item in things if not (item["name"] and item["holds"] and len(item["name"]) <= NAME_CHARS)]
        faults += [f"“{item['name']}”在计划哪一行、那一行里叫它什么，words 要照抄原话" for item in things if not item["words"]]
        uses = [
            {key: _text(item.get(key)) for key in ("code", "who", "thing", "how", "came_for")}
            for item in result.get("uses") or [] if isinstance(item, dict) and item.get("code") in rows
        ]
        faults += [
            f"uses 里的“{item[key]}”不在 things 里，抄 name" for item in uses for key in ("thing", "came_for")
            if item[key] not in names and not (key == "came_for" and item[key] in ("", NOTHING))
        ]
        if faults:
            raise ValueError("；".join(dict.fromkeys(faults)))
        found.update(things=things, uses=[item for item in uses if item["who"]])

    try:
        await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": THINGS_SYSTEM},
                {"role": "user", "content": f"{render_settled(project, listed, index, scale=0.6)}\n\n【第{index + 1}章的计划（还没有动笔）】\n{listed}"},
            ],
            temperature=0.1, max_tokens=1600, timeout_seconds=180, workload="planning", schema=THINGS_SCHEMA, validate=validate, think=CHECK,
        )
    except Exception:  # noqa: BLE001 - a plan nobody sorted is still a plan
        return {"things": [], "uses": []}
    return found


def _mix_ups(listing: Listing) -> list[dict[str, Any]]:
    """Every use in which somebody came for one thing and laid his own hand on another."""
    return [use for use in listing["uses"] if use["how"] == OWN and use["came_for"] not in ("", NOTHING, use["thing"])]


def mixed_up(plan: dict[str, Any], listing: Listing) -> list[str]:
    """What is to be put right, one line for everybody who opens the wrong thing."""
    rows = {code: (label, text) for code, label, text in plan_rows(plan)}
    holds = {item["name"]: item["holds"] for item in listing["things"]}
    lines: dict[tuple[str, str, str], str] = {}
    for use in _mix_ups(listing):
        who, thing, wanted = use["who"], use["thing"], use["came_for"]
        label, text = rows.get(use["code"], ("", ""))
        lines.setdefault((who, thing, wanted), (
            f"{who}是冲着“{wanted}”（{holds[wanted]}）来的，{label or '计划'}却写他自己翻到、拿到了“{thing}”（{holds[thing]}）。这是两样东西，“{thing}”不在“{wanted}”里。"
            f"把说到它的每一行改成他碰的是“{wanted}”，他挑的毛病、问的话也出在“{wanted}”上；计划真要他看见“{thing}”，写明它怎么会摆在他面前、主人怎么应付"
            f"（写在这一行：{text[:LINE_CHARS]}）"
        ))
    return list(lines.values())


def thing_lines(plan: dict[str, Any], listing: Listing) -> list[str]:
    """What the plan's words for them stand for, for the writer and the critics; nothing when there is only one to speak of."""
    rows = {code: text for code, _label, text in plan_rows(plan)}
    named: list[tuple[int, str]] = []
    for item in listing["things"]:
        words = [word["said"] for word in item["words"] if any(word["said"] in text for text in rows.values())]
        if not words:
            continue
        other = list(dict.fromkeys(word for word in words if word not in item["name"]))[:3]
        named.append((len(words), f"{item['name']}：{item['holds'][:HOLDS_CHARS]}" + (f"（计划里说的“{'”“'.join(other)}”就是它）" if other else "")))
    kept = sorted(named, key=lambda row: -row[0])[:MOST]
    return [line for _count, line in kept] if len(kept) > 1 else []


async def keep_apart(
    project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion,
    correct: Callable[[dict[str, Any], list[str]], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    """The plan ``correct`` makes of it when told what it mixes up, with ``things``: what is which in this chapter.

    What is still mixed up afterwards may at least not happen on the page.
    """
    listing = await tell_apart(project, index, plan, completion)
    mixed = mixed_up(plan, listing)
    plan = await correct(plan, mixed)
    if mixed:
        again = await tell_apart(project, index, plan, completion)
        listing = again if again["things"] else listing
        left = _mix_ups(listing)
        forbidden = [f"{use['who']}不翻看“{use['thing']}”，他来要的是“{use['came_for']}”" for use in left]
        plan = {
            **plan, "must_avoid": list(dict.fromkeys([*forbidden, *(plan.get("must_avoid") or [])]))[:8],
            "warnings": [*(plan.get("warnings") or []), *(f"计划里两样东西还是混在一起：{line}" for line in dict.fromkeys(forbidden))],
        }
    return {**plan, "things": thing_lines(plan, listing)}
