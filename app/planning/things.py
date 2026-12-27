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

It is not to think it over.  With time to think it makes everything agree with
the plan, and saw the one page in one answer out of six; answering at once it
saw it in five, for a tenth of the money.  Two answers are asked for, and the
one that sees something counts.

What the plan's words stand for goes to the writer and the critics as well.
Who opens what was asked for every thing at first.  Nothing came of it but
false alarms: a man who came for a plate and opened his own register was told
to look at the plate.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.together import all_answers, is_roomy
from app.planning.plan_facts import plan_rows
from app.story.authority_text import render_settled
from app.story.cast import card_names, person_meant

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Correct = Callable[[dict[str, Any], list[str]], Awaitable[dict[str, Any]]]

NAME_CHARS, HOLDS_CHARS = 24, 30
# So many of them a chapter's contract can hold before it becomes an inventory.
MOST = 5
ANSWERS = 2
# A plan is put right, and what was overlooked is put right after it.
ROUNDS = 2
# 缘由, 页角: said of the page, and once the plan has been put right of whatever stands there instead.
SHORT = 2
_NOBODY = ("", "没有", "无")
_SCENE = re.compile(r"scene(\d+)\.")
_BRACKET = re.compile(r"[（(].*?[）)]")
# 作废页 is one page and nothing that has pages.
_ONE_PAGE = re.compile(r"[页行]$")
# 画叉那页 in one line is 画叉页 in the next.
_POINTING = re.compile(r"[那这的]")
_TEXT = {"type": "string"}
_TEXTS = {"type": "array", "items": _TEXT}
THINGS_SCHEMA = object_schema({
    "things": {"type": "array", "items": object_schema({"name": _TEXT, "whose": _TEXT, "holds": _TEXT, "called": _TEXTS})},
    "pages": {"type": "array", "items": object_schema({
        "said": _TEXTS, "made": _TEXT, "doing": _TEXT, "of": _TEXT, "found": _TEXT, "who": _TEXT, "inside": _TEXT,
    })},
}, ["things", "pages"])

THINGS_SYSTEM = """你替长篇小说管书里的东西。输入是已经写定的事实，和一章还没有动笔的计划，计划每一行前面有编号。写得长了，两样差不多的东西常常混成一样：来取甲的人翻开的是乙，乙里的一页说成了甲里的。请把计划里写着字、存着内容的东西（本子、单子、信、字条、契据、照片、录音之类）一样一样认清楚，不评好坏，不改计划。
先写 things，计划里有人拿着、翻看、写、念、点数、交出、收下、藏起的，每样一条。没有写字的（灯、钥匙、碗）不写。一本里的某一页不单列成一样，放到 pages 里。计划里没有点名、可是 pages 里那一页其实写在它里面的那一本，也补一条：
- name：一看就知道是哪一样的名字，写明是谁的、记什么的，4 到 16 字，事实里有叫法的照着叫；一样写一条，两样不能同名；
- whose：它是谁的、归谁管，只写名字；
- holds：里面写着什么，15 字以内；
- called：计划里对它的各种叫法，逐字照抄，一种叫法一次；计划里没有点名的，留空。
再写 pages。计划里只说一页、一行、一处记号，没说它是哪一样里的，每一处写一条；自己就是一整样的（一封信、一张字条）不写。每一条分两头想，前一头想完再想后一头：
- said：计划里对它、对写在它上面的字和记号的各种叫法，逐字照抄，一种叫法一次；
- made：写上去、画上去、作废掉它的是哪一行，抄编号；计划里没有这一行，留空；
- doing：写它的人那时正在办什么事，10 字以内；
- of：办这种事，前面几章一直记在哪一样里，抄 name。只看事实和 made 那一行，后来谁翻到了它，这里不管；
- found：另一个人自己翻到它、指着它问话的是哪一行，抄编号；没有这样的人，后面三格都留空；
- who：那个人是谁，只写名字；
- inside：他这一趟是来点、来取、来查哪一样，才翻到它的，抄 name。of 和 inside 各写各的，对不上就照实写，不要凑成一样。
只输出 JSON：{"things":[{"name":"","whose":"","holds":"","called":[""]}],"pages":[{"said":[""],"made":"","doing":"","of":"","found":"","who":"","inside":""}]}"""


@dataclass(frozen=True)
class Listing:
    """What is what in a plan, and the lines of the plan as they were when it was read."""

    things: list[dict[str, Any]]
    pages: list[dict[str, Any]]
    lines: dict[str, str]


def _text(value: Any) -> str:
    return str(value or "").strip().strip("“”《》【】[]。；;")


def _standing(raw: Any, plan: str, least: int = 1) -> list[str]:
    """The words among these that really stand in the plan, each once."""
    return [said for said in dict.fromkeys(_text(item) for item in (raw if isinstance(raw, list) else [])) if len(said) >= least and said in plan]


def _items(raw: Any) -> list[dict[str, Any]]:
    return [item for item in (raw if isinstance(raw, list) else []) if isinstance(item, dict)]


def _sorted_out(result: dict[str, Any], lines: dict[str, str], names: dict[str, str]) -> tuple[Listing, list[str]]:
    """What holds of an answer, and what is wrong with the rest."""
    plan, faults = "\n".join(lines.values()), []
    needed = {_text(item.get(key)) for item in _items(result.get("pages")) for key in ("of", "inside")}
    held: dict[str, dict[str, Any]] = {}
    for item in _items(result.get("things")):
        name, holds, called = _text(item.get("name")), _text(item.get("holds")), _standing(item.get("called"), plan)
        if name in held:
            held[name]["called"] = list(dict.fromkeys([*held[name]["called"], *called]))
        elif not name or not holds or len(name) > NAME_CHARS:
            faults.append(f"“{name[:20]}”的 name 要 4 到 16 字，holds 要写里面是什么")
        elif called or name in needed:
            held[name] = {"name": name, "whose": person_meant(names, _text(item.get("whose"))), "holds": holds, "called": called}
    things, known, pages = list(held.values()), list(held), []
    for item in _items(result.get("pages")):
        said, of, who, inside = _standing(item.get("said"), plan, SHORT), *(_text(item.get(key)) for key in ("of", "who", "inside"))
        written = "、".join(map(str, item.get("said") or [])) if isinstance(item.get("said"), list) else ""
        if not said:
            faults.append(f"pages 里的“{written[:24]}”计划里没有，said 要照抄原话")
        elif of not in known:
            faults.append(f"“{said[0]}”的 of 写的“{of}”不在 things 里，抄 name；计划里没有点名的那一样，先在 things 里补一条")
        elif inside not in (*_NOBODY, *known):
            faults.append(f"“{said[0]}”的 inside 写的“{inside}”不在 things 里，抄 name")
        else:
            seen = who not in _NOBODY and inside not in _NOBODY
            pages.append({
                "said": said, "of": of, "doing": _text(item.get("doing")),
                **{key: code if (code := _text(item.get(key))) in lines else "" for key in ("made", "found")},
                "who": person_meant(names, who) if seen else "", "inside": inside if seen else "",
            })
    return Listing(things, pages, lines), faults


async def tell_apart(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> Listing | None:
    """What is what in the chapter as planned, only what really stands in it; ``None`` when nobody could say."""
    rows = plan_rows(plan)
    lines = {code: text for code, _label, text in rows}
    if not rows:
        return Listing([], [], {})
    listed = "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows)
    names, held = card_names(project), []

    def validate(result: dict[str, Any]) -> None:
        listing, faults = _sorted_out(result, lines, names)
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
            temperature=0.3, max_tokens=3000, timeout_seconds=180, workload="planning", schema=THINGS_SCHEMA, validate=validate,
        )
    except Exception:  # noqa: BLE001 - what holds of the last answer is better than nothing
        return held[-1] if held and held[-1].things else None
    return held[-1] if held else None


async def _sort(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> Listing | None:
    """The answer that sees something mixed up, or the first one that holds."""
    settings = project.get("settings", {})
    asked = [partial(tell_apart, project, index, plan, completion)] * (ANSWERS if is_roomy(settings) else 1)
    held = [listing for listing in await all_answers(settings, asked) if listing]
    return max(held, key=lambda listing: bool(_mix_ups(project, plan, listing)), default=None)


def _scene(code: str) -> str:
    found = _SCENE.match(code)
    return found[1] if found else ""


def _has_it_so(page: dict[str, Any], said: list[str], people: list[str], names: list[str], code: str, text: str) -> bool:
    """Whether a line of the plan has ``people`` find what is ``said`` of the page, and does not tell by one of ``names`` what it is in.

    In the scene in which it was written on, it belongs.
    """
    here, written, seen = _scene(code), _scene(page["made"]), _scene(page["found"])
    if code == page["made"] or code.startswith("avoid") or here and here == written != seen or any(name in text for name in names):
        return False
    return any(
        any(word in _POINTING.sub("", part) for word in said) and (here and here == seen or any(name in part.casefold() for name in people))
        for part in re.split(r"[；。]", text)
    )


def _together(listing: Listing) -> list[dict[str, Any]]:
    """The pages found by one man in one thing though they are part of another, those of the same two things as one."""
    things, found = {item["name"]: item for item in listing.things}, {}
    for page in listing.pages:
        who, of, inside = page["who"], page["of"], page["inside"]
        if who and of != inside and things[of]["whose"] != who:  # what is his own he may open
            one = found.setdefault((who, of, inside), {**page, "said": []})
            alone = things[of]["called"] if _ONE_PAGE.search(_BRACKET.sub("", of)) else []
            one["said"] = list(dict.fromkeys([*one["said"], *page["said"], *(word for word in alone if len(word) >= SHORT)]))
            one["made"], one["found"] = one["made"] or page["made"], one["found"] or page["found"]
    return list(found.values())


def _mix_ups(project: dict[str, Any], plan: dict[str, Any], listing: Listing) -> list[tuple[dict[str, Any], list[str]]]:
    """Every page somebody finds in a thing it is no part of, with the codes of the lines that have it so."""
    rows, things, cards = plan_rows(plan), {item["name"]: item for item in listing.things}, card_names(project)
    put_right = {code: text for code, _label, text in rows} != listing.lines
    found = []
    for page in _together(listing):
        of, inside = page["of"], page["inside"]
        people = [page["who"], *(alias for alias, name in cards.items() if name == page["who"])]
        bare = _BRACKET.sub("", of)
        names = [] if _ONE_PAGE.search(bare) else [bare, *(
            word for word in things[of]["called"] if len(word) >= SHORT and word not in things[inside]["called"]
            and (word in bare or not any(word in said or said in word for said in page["said"]))
        )]
        said = [word for word in (_POINTING.sub("", word) for word in page["said"]) if len(word) >= SHORT + put_right]
        if codes := [code for code, _label, text in rows if _has_it_so(page, said, people, names, code, text)]:
            found.append((page, codes))
    return found


def _title(page: dict[str, Any]) -> str:
    return max(page["said"], key=lambda said: (len(said) <= HOLDS_CHARS, len(said)))


def mixed_up(project: dict[str, Any], plan: dict[str, Any], listing: Listing) -> list[str]:
    """What is to be put right, one line for every page that is found in the wrong thing."""
    holds = {item["name"]: item["holds"] for item in listing.things}
    return [
        f"{page['who']}是来看“{page['inside']}”（{holds[page['inside']]}）的，计划却让他翻到了“{_title(page)}”。"
        f"那是{page['doing'] or '另一回'}的时候写在“{page['of']}”（{holds[page['of']]}）里的，“{page['inside']}”里没有。"
        f"他挑的毛病、问的话、听到的解释都改成“{page['inside']}”自己身上的；“{page['of']}”不摆到他面前，那一页的事也没有人对他提起。"
        f"要改的是这几行，一行不漏：{'、'.join(codes)}"
        for page, codes in _mix_ups(project, plan, listing)
    ]


def thing_lines(plan: dict[str, Any], listing: Listing) -> list[str]:
    """What the plan's words for them stand for, for the writer and the critics; nothing when there is only one to speak of.

    A word used for two of them says nothing about either.
    """
    texts = [text for _code, _label, text in plan_rows(plan)]
    pages = {said: page["of"] for page in listing.pages for said in page["said"]}
    used = Counter(word for item in listing.things for word in item["called"])
    named: list[tuple[int, str]] = []
    for item in listing.things:
        words = [word for word in item["called"] if len(word) >= SHORT and used[word] == 1 and pages.get(word, item["name"]) == item["name"]]
        parts = [said for said, of in pages.items() if of == item["name"] and len(said) > SHORT]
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
    listing = await _sort(project, index, plan, completion)
    if listing is None:
        plan = await correct(plan, [])
        return {**plan, "things": [], "warnings": [*(plan.get("warnings") or []), "计划里的几样东西没有分清（问了模型没有答好），写出来以后留意有没有两样混成一样"]}
    for _round in range(ROUNDS):
        before, mixed = plan_rows(plan), mixed_up(project, plan, listing)
        plan = await correct(plan, mixed)
        if not mixed or plan_rows(plan) == before or not _mix_ups(project, plan, listing):
            break
    if left := _mix_ups(project, plan, listing):
        forbidden = [f"{page['who']}不会翻到“{_title(page)}”，那写在“{page['of']}”里，他来看的是“{page['inside']}”" for page, _codes in left]
        plan = {
            **plan, "must_avoid": list(dict.fromkeys([*forbidden, *(plan.get("must_avoid") or [])]))[:8],
            "warnings": [*(plan.get("warnings") or []), *(f"计划里两样东西还是混在一起：{line}" for line in dict.fromkeys(forbidden))],
        }
    return {**plan, "things": thing_lines(plan, listing)}
