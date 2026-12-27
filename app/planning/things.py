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
other one come to look through when he found it.  The comparing is done here.

It is not to think it over.  With time to think it makes everything agree with
the plan, and saw the one page in one answer out of six; answering at once it
saw it in five, for a tenth of the money.  Two answers are asked for, and the
one that sees something counts.

A plan that has it wrong has it wrong all over: in the scene, in what is at
stake, in what the reader is to learn.  Told to put the listed lines right, the
model left some of them out, or had the man leaf through registers he had taken
home weeks ago.  Now it goes through every line that is about him, says which of
the two each one shows him, and rewrites it where it is the wrong one; then it
goes through them all once more, until none is left.

What the plan's words stand for goes to the writer and the critics as well.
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
from app.planning.plan_facts import plan_rows, rewritten, route_field
from app.planning.rolling_replan import route_is_locked
from app.planning.standoff import FIGURE
from app.story.authority_text import render_settled
from app.story.cast import card_names, person_meant

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Row = tuple[str, str, str]

NAME_CHARS, HOLDS_CHARS = 24, 30
# So many of them a chapter's contract can hold before it becomes an inventory.
MOST = 5
ANSWERS = 2
# A plan is put right, and looked through again.
ROUNDS = 3
# 缘由, 页角: said of the page, and as well of whatever stands there instead of it.
SHORT = 2
WRITTEN, BLANK = "有字", "没字"
FIRST, OTHER, NEITHER = "甲", "乙", "都不是"
_NOBODY = ("", "没有", "无")
_SCENE = re.compile(r"scene(\d+)\.")
_BRACKET = re.compile(r"[（(].*?[）)]")
# 作废页 is one page and nothing that has pages.
_ONE_PAGE = re.compile(r"[页行]$")
# 画叉那页 in one line is 画叉页 in the next.
_POINTING = re.compile(r"[那这的]")
_COUNT = re.compile(r"^[零〇一二两三四五六七八九十百千万\d]+(?:多|来|几)?")
# The title of the thread and what is done to it, and then what happens in this chapter.
_THREAD = re.compile(r"(?s)(.*?(?:plant|advance|payoff)[\s—+：:，-]*)(.+)")
_TEXT = {"type": "string"}
_TEXTS = {"type": "array", "items": _TEXT}
THINGS_SCHEMA = object_schema({
    "things": {"type": "array", "items": object_schema({
        "name": _TEXT, "whose": _TEXT, "marks": {"type": "string", "enum": [WRITTEN, BLANK]}, "holds": _TEXT, "called": _TEXTS,
    })},
    "pages": {"type": "array", "items": object_schema({
        "said": _TEXTS, "made": _TEXT, "doing": _TEXT, "of": _TEXT, "found": _TEXT, "who": _TEXT, "inside": _TEXT,
    })},
}, ["things", "pages"])
SHOWN_SCHEMA = object_schema({
    "instead": _TEXT,
    "lines": {"type": "array", "items": object_schema({"code": _TEXT, "shows": {"type": "string", "enum": [FIRST, OTHER, NEITHER]}, "rewrite": _TEXT})},
}, ["instead", "lines"])

THINGS_SYSTEM = f"""你替长篇小说管书里的东西。输入是已经写定的事实，和一章还没有动笔的计划，计划每一行前面有编号。写得长了，两样差不多的东西常常混成一样：来取甲的人翻开的是乙，乙里的一页说成了甲里的。请把这份计划里写着字、存着内容的东西（本子、单子、信、字条、契据、照片、录音之类）一样一样认清楚，不评好坏，不改计划。只认计划里提到的；事实里有、计划里没有提到的，一样也不写。
先写 things，最多 8 样：计划里有人拿着、翻看、写、念、点数、交出、收下、藏起的，每样一条。一本里的某一页不单列成一样，放到 pages 里；那一页写在哪一本里，计划没有点名，也替那一本补一条。
- name：写明是谁的、记什么的，4 到 16 字。计划里怎么叫、有几件，就照计划写：计划写三封信，就是三封，不拿事实里早先的几封来顶。计划里没有点名的，才照事实里的叫法。一样写一条，两样不能同名；
- whose：它是谁的、归谁管，只写名字；
- marks：上面有字、有内容，写“{WRITTEN}”；灯、钥匙、碗、钟表这样的，写“{BLANK}”；
- holds：里面写着什么，15 字以内；没字的留空；
- called：计划里对它的各种叫法，逐字照抄，一种叫法一次；计划里没有点名的，留空。
再写 pages，最多 6 处：计划里只说一页、一行、一处记号，没说它是哪一样里的，每一处写一条；自己就是一整样的（一封信、一张字条）不写。每一条分两头想，前一头想完再想后一头：
- said：计划里对它、对写在它上面的字和记号的各种叫法，逐字照抄，一种叫法一次；
- made：写上去、画上去、作废掉它的是哪一行，抄编号；计划里没有这一行，留空；
- doing：写它的人那时正在办什么事，10 字以内；
- of：办这种事，前面几章一直记在哪一样里，抄 name。只看事实和 made 那一行，后来谁翻到了它，这里不管；
- found：另一个人自己翻到它、指着它问话的是哪一行，抄编号；没有这样的人，后面三格都留空；
- who：那个人是谁，只写名字；
- inside：他这一趟是来点、来取、来查哪一样，才翻到它的，抄 name。of 和 inside 各写各的，对不上就照实写，不要凑成一样。
只输出 JSON：{{"things":[{{"name":"","whose":"","marks":"{WRITTEN}","holds":"","called":[""]}}],"pages":[{{"said":[""],"made":"","doing":"","of":"","found":"","who":"","inside":""}}]}}"""

SHOWN_SYSTEM = f"""一章的计划（还没有动笔）把两样东西写混了：有人是来看甲的，计划却让他翻到了乙里的一页。输入写明了这个人、甲和乙，后面是计划里和他有关的每一行，前面有编号。
先写 instead：甲自己身上的哪一处小毛病、小疑点，能顶替乙那一页，让他照样有话要问，照样被一句解释打发走。15 字以内，不写数目，不提前面的章节。输入里已经写了“顶替的”，照抄。
再一行一行答，每个编号都要有：
- shows：照这一行现在写的，摆到他面前的、他指着问的、别人解释给他听的，是哪一样。说的是乙那一页，或者那一页上的字、记号，或者那一页是怎么来的，写“{OTHER}”；只说到甲，写“{FIRST}”；没有说他看什么、问什么，或者只是别人自己在弄乙，没有摆到他面前，写“{NEITHER}”；
- rewrite：写“{OTHER}”的，把整行改好：乙那一页换成 instead 那一处，解释换成那一处是怎么来的，乙那一页的事没有人对他提起。别的人、别的事、数目、先后和结果一个都不动，长短差不多。写别的两样的，留空。
只输出 JSON：{{"instead":"","lines":[{{"code":"","shows":"{NEITHER}","rewrite":""}}]}}"""


@dataclass(frozen=True)
class Listing:
    """What is what in a plan."""

    things: list[dict[str, Any]]
    pages: list[dict[str, Any]]


@dataclass(frozen=True)
class MixUp:
    """Somebody who has come for one thing finds a page in it that stands in another."""

    who: str
    people: list[str]  # all his names
    came_for: dict[str, Any]
    stands_in: dict[str, Any]
    said: list[str]  # what the plan calls the page
    doing: str
    made: str  # the lines in which it is written on, and found
    found: str

    @property
    def title(self) -> str:
        return max(self.said, key=lambda said: (len(said) <= HOLDS_CHARS, len(said)))

    def is_about_him(self, code: str, text: str) -> bool:
        return bool(_scene(code)) and _scene(code) == _scene(self.found) or any(name in text.casefold() for name in self.people)

    def codes(self, rows: list[Row], least: int = SHORT) -> list[str]:
        """The lines that have him find it, by words of ``least`` letters, and do not say themselves what it is in.

        In the scene in which it is written on, it belongs.
        """
        said = [word for word in (_POINTING.sub("", word) for word in self.said) if len(word) >= least]
        own = [] if _ONE_PAGE.search(_bare(self.stands_in["name"])) else [_bare(self.stands_in["name"]), *(
            word for word in self.stands_in["called"] if word not in self.came_for["called"]
            and (word in self.stands_in["name"] or not any(word in one or one in word for one in self.said))
        )]
        return [
            code for code, _label, text in rows
            if code != self.made and _happens(code) and not _scene(code) == _scene(self.made) != _scene(self.found)
            and not any(name in text for name in own)
            and any(self.is_about_him(code, part) and any(word in _POINTING.sub("", part) for word in said) for part in re.split(r"[；。]", text))
        ]


def _happens(code: str) -> bool:
    """What somebody does or sees there; not what is forbidden, nor the hour and the place."""
    return not code.startswith("avoid") and not code.endswith((".when", ".place"))


def _text(value: Any) -> str:
    return str(value or "").strip().strip("“”《》【】[]。；;")


def _items(raw: Any) -> list[dict[str, Any]]:
    return [item for item in (raw if isinstance(raw, list) else []) if isinstance(item, dict)]


def _bare(name: str) -> str:
    return _BRACKET.sub("", name)


def _standing(raw: Any, plan: str) -> list[str]:
    """The words among these that really stand in the plan, each once."""
    return [said for said in dict.fromkeys(_text(item) for item in (raw if isinstance(raw, list) else [])) if len(said) >= SHORT and said in plan]


def _named(name: str, names: list[str]) -> str:
    """The one of ``names`` that is meant, whatever stands in brackets behind it."""
    bare = _bare(name)
    return next((one for one in names if one == name), "") or next((one for one in names if bare and _bare(one) == bare), "") if name else ""


def _by_its_number(item: dict[str, Any], plan: str) -> dict[str, Any]:
    """The thing with the number the plan has for it.

    Five copies are to be fetched tomorrow; the six that were taken away last
    month stand in the facts, and the five came out under their name.
    """
    counted = min(item["called"], key=lambda word: (not FIGURE.search(word), -len(word)), default="")
    units = {_COUNT.sub("", figure) for figure in FIGURE.findall(counted)}

    def another(text: str) -> bool:
        return any(figure not in plan and _COUNT.sub("", figure) in units for figure in FIGURE.findall(text))

    if another(item["name"]):
        return {**item, "name": counted, "holds": ""}
    return {**item, "holds": ""} if another(item["holds"]) else item


def _sorted_out(result: dict[str, Any], lines: dict[str, str], names: dict[str, str]) -> tuple[Listing, list[str]]:
    """What holds of an answer, and which page found by somebody could not be placed."""
    plan, faults = "\n".join(lines.values()), []
    listed = [item for item in _items(result.get("things")) if item.get("marks") != BLANK and _text(item.get("name"))]
    placed = {_bare(_text(page.get(key))) for page in _items(result.get("pages")) for key in ("of", "inside")}
    things: dict[str, dict[str, Any]] = {}
    for item in listed:
        name, called = _text(item["name"])[:NAME_CHARS], _standing(item.get("called"), plan)
        if name in things:
            things[name]["called"] = list(dict.fromkeys([*things[name]["called"], *called]))
        elif called or _bare(name) in placed:
            things[name] = {"name": name, "whose": person_meant(names, _text(item.get("whose"))), "holds": _text(item.get("holds")), "called": called}
    planned = {name: _by_its_number(item, plan) for name, item in things.items()}
    pages = []
    for item in _items(result.get("pages")):
        said, who = _standing(item.get("said"), plan), _text(item.get("who"))
        of, inside = (_named(_text(item.get(key))[:NAME_CHARS], list(planned)) for key in ("of", "inside"))
        if not said:
            continue  # it stands in an earlier chapter
        if who not in _NOBODY and _text(item.get("inside")) not in _NOBODY and not (of and inside):
            faults.append(f"“{said[0]}”的 of 写的“{_text(item.get('of'))}”、inside 写的“{_text(item.get('inside'))}”，都要抄 things 里的 name，没有的先在 things 里补一条")
        elif of:
            seen = who not in _NOBODY and inside
            pages.append({
                "said": said, "of": planned[of]["name"], "doing": _text(item.get("doing")),
                **{key: code if (code := _text(item.get(key))) in lines else "" for key in ("made", "found")},
                "who": person_meant(names, who) if seen else "", "inside": planned[inside]["name"] if seen else "",
            })
    return Listing(list({item["name"]: item for item in planned.values()}.values()), pages), faults


async def tell_apart(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> Listing | None:
    """What is what in the chapter as planned, only what really stands in it; ``None`` when nobody could say."""
    rows = plan_rows(plan)
    if not rows:
        return Listing([], [])
    listed = "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows)
    lines, names, held = {code: text for code, _label, text in rows}, card_names(project), []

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
            temperature=0.3, max_tokens=2600, timeout_seconds=180, workload="planning", schema=THINGS_SCHEMA, validate=validate,
        )
    except Exception:  # noqa: BLE001 - what holds of the last answer is better than nothing
        pass
    return held[-1] if held else None


async def _sort(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> Listing | None:
    """The answer that sees something mixed up and knows in which book the page stands, or the first one."""
    settings = project.get("settings", {})
    asked = [partial(tell_apart, project, index, plan, completion)] * (ANSWERS if is_roomy(settings) else 1)

    def worth(listing: Listing) -> tuple[bool, bool]:
        mixed = mixed_up(project, plan, listing)
        return bool(mixed), not any(_ONE_PAGE.search(_bare(mix.stands_in["name"])) for mix in mixed)

    return max((listing for listing in await all_answers(settings, asked) if listing), key=worth, default=None)


def _scene(code: str) -> str:
    found = _SCENE.match(code)
    return found[1] if found else ""


def mixed_up(project: dict[str, Any], plan: dict[str, Any], listing: Listing) -> list[MixUp]:
    """The pages found by one man in one thing though they are part of another; those of the same two things as one."""
    things, cards, rows = {item["name"]: item for item in listing.things}, card_names(project), plan_rows(plan)
    found: dict[tuple[str, str, str], MixUp] = {}
    for page in listing.pages:
        who, of, inside = page["who"], page["of"], page["inside"]
        if not who or of == inside or things[of]["whose"] == who:  # what is his own he may open
            continue
        before = found.get((who, of, inside))
        alone = things[of]["called"] if _ONE_PAGE.search(_bare(of)) else []
        found[who, of, inside] = MixUp(
            who, [who.casefold(), *(alias for alias, name in cards.items() if name == who)], things[inside], things[of],
            list(dict.fromkeys([*(before.said if before else []), *page["said"], *alone])),
            before.doing if before else page["doing"], before.made if before and before.made else page["made"],
            before.found if before and before.found else page["found"],
        )
    return [mix for mix in found.values() if mix.codes(rows)]


def _rows(plan: dict[str, Any]) -> list[Row]:
    """Every line of the plan, with what the chapter does for a thread."""
    actions = [_THREAD.fullmatch(str(action)) for action in plan.get("thread_actions") or []]
    return [*plan_rows(plan), *((f"thread{number}", "处理的伏笔", action[2]) for number, action in enumerate(actions, start=1) if action)]


def _with(plan: dict[str, Any], lines: dict[str, str]) -> dict[str, Any]:
    actions = list(plan.get("thread_actions") or [])
    for code, text in lines.items():
        if code.startswith("thread"):
            place = int(code.removeprefix("thread")) - 1
            actions[place] = _THREAD.fullmatch(str(actions[place]))[1] + text
    return {**rewritten(plan, {code: text for code, text in lines.items() if not code.startswith("thread")}), "thread_actions": actions}


def _setting_out(mix: MixUp, instead: str) -> str:
    """Who has come for what, and what he does not get to see."""
    def told(item: dict[str, Any]) -> str:
        return f"（{item['holds']}）" if item["holds"] else ""

    first, other = mix.came_for, mix.stands_in
    called = [word for word in first["called"] if word not in other["called"] and word not in mix.said] or [first["name"]]
    whole = f"{other['whose']}{'的' if other['whose'] else ''}“{other['name']}”{told(other)}"
    return "\n".join([
        f"【这个人】{mix.who}",
        f"【{FIRST}】计划里叫“{'”“'.join(called[:3])}”{told(first)}，{mix.who}这一趟是冲它来的",
        f"【{OTHER}】{whole}{'' if _ONE_PAGE.search(_bare(other['name'])) else '里的一页'}，计划里叫“{'”“'.join(mix.said[:6])}”；是{mix.doing or '办另一件事'}的时候写的，{mix.who}没有见过，这一章里也见不到",
        *([f"【顶替的】{instead}"] if instead else []),
    ])


async def _shown(
    project: dict[str, Any], mix: MixUp, rows: list[Row], plan: str, instead: str, completion: Completion,
) -> tuple[str, dict[str, str]] | None:
    """What takes the place of the page, and every line that shows it to him, put right; ``None`` when nobody could say."""
    held: list[tuple[str, dict[str, str]]] = []
    plain = [word for word in (_POINTING.sub("", word) for word in mix.said) if len(word) > SHORT]
    clear = mix.codes(rows, SHORT + 1)

    def validate(result: dict[str, Any]) -> None:
        answers = {_text(item.get("code")): item for item in _items(result.get("lines"))}
        lines, faults = {}, []
        for code, _label, before in rows:
            answer = answers.get(code) or {}
            shows, after = answer.get("shows"), str(answer.get("rewrite") or "").strip()
            if shows not in (FIRST, OTHER, NEITHER):
                faults.append(f"{code} 没有答")
            elif shows != OTHER:
                if code in clear:
                    faults.append(f"{code} 里说的就是{OTHER}那一页，要改")
            elif not after or after == before:
                faults.append(f"{code} 写了“{OTHER}”，rewrite 要写改好的整行")
            elif word := next((word for word in plain if word in _POINTING.sub("", after)), ""):
                faults.append(f"{code} 改过以后还有“{word}”，那是{OTHER}那一页")
            elif figure := next((figure for figure in FIGURE.findall(after) if figure not in plan), ""):
                faults.append(f"{code} 里的“{figure}”计划里没有，数目不要自己添")
            elif len(after) > 1.5 * len(before) + 20:
                faults.append(f"{code} 写长了，长短照原来的")
            else:
                lines[code] = after
        held.append((instead or _text(result.get("instead"))[:HOLDS_CHARS], lines))
        if faults:
            raise ValueError("；".join(faults[:8]))

    listed = "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows)
    try:
        await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": SHOWN_SYSTEM},
                {"role": "user", "content": f"{_setting_out(mix, instead)}\n【计划里和{mix.who}有关的每一行】\n{listed}"},
            ],
            temperature=0.3, max_tokens=600 + 3 * len(listed), timeout_seconds=180, workload="planning", schema=SHOWN_SCHEMA, validate=validate,
        )
    except Exception:  # noqa: BLE001 - the lines that are right are better than none
        pass
    return held[-1] if held else None


async def _put_right(project: dict[str, Any], index: int, plan: dict[str, Any], mix: MixUp, completion: Completion) -> dict[str, Any]:
    """The plan in which he sees only what he has come for; looked through again until no line shows him the other."""
    locked, instead, changed = route_is_locked(project, project["chapters"][index]), "", []
    for _round in range(ROUNDS):
        rows = [
            row for row in _rows(plan)
            if _happens(row[0]) and mix.is_about_him(row[0], row[2]) and not (locked and route_field(row[0]))
        ]
        answer = await _shown(project, mix, rows, "\n".join(text for _code, _label, text in _rows(plan)), instead, completion)
        if not answer or not answer[1]:
            break
        instead, lines = answer
        fact = f"{mix.who}来看的是“{mix.came_for['name']}”，“{mix.title}”在“{mix.stands_in['name']}”里"
        changed += [{"code": code, "label": label, "before": text, "after": lines[code], "fact": fact} for code, label, text in rows if code in lines]
        plan = _with(plan, lines)
    if not changed:
        return plan
    review = dict(plan.get("review") or {})
    return {**plan, "review": {**review, "facts": [*(review.get("facts") or []), *changed]}}


def thing_lines(plan: dict[str, Any], listing: Listing) -> list[str]:
    """What the plan's words for them stand for, for the writer and the critics; nothing when there is only one to speak of.

    A word used for two of them says nothing about either.
    """
    texts = [text for _code, _label, text in plan_rows(plan)]
    pages = {said: page["of"] for page in listing.pages for said in page["said"]}
    used = Counter(word for item in listing.things for word in item["called"])
    named: list[tuple[int, str]] = []
    for item in listing.things:
        words = [word for word in item["called"] if used[word] == 1 and pages.get(word, item["name"]) == item["name"]]
        parts = [said for said, of in pages.items() if of == item["name"] and len(said) > SHORT]
        times = sum(any(word in text for word in (item["name"], *item["called"], *parts)) for text in texts)
        standing = [[word for word in some if any(word in text for text in texts)][:3] for some in ([word for word in words if word not in item["name"] and word not in parts], parts)]
        notes = [f"“{'”“'.join(some)}”{what}" for some, what in zip(standing, ("就是它", "写在它里面"), strict=True) if some]
        if times and (item["holds"] or notes):
            holds = f"：{item['holds'][:HOLDS_CHARS]}" if item["holds"] else ""
            named.append((times, item["name"] + holds + (f"（计划里说的{'，'.join(notes)}）" if notes else "")))
    kept = sorted(named, key=lambda row: -row[0])[:MOST]
    return [line for _times, line in kept] if len(kept) > 1 else []


async def keep_apart(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> dict[str, Any]:
    """The plan with nothing in it that makes one thing of two, and with ``things``: what is which in this chapter.

    What is still mixed up afterwards may at least not happen on the page.
    """
    listing = await _sort(project, index, plan, completion)
    if listing is None:
        return {**plan, "things": [], "warnings": [*(plan.get("warnings") or []), "计划里的几样东西没有分清（问了模型没有答好），写出来以后留意有没有两样混成一样"]}
    for mix in mixed_up(project, plan, listing):
        if not mix.codes(plan_rows(plan)):
            continue  # put right together with the one before
        plan = await _put_right(project, index, plan, mix, completion)
        if mix.codes(plan_rows(plan), SHORT + 1):
            line = f"{mix.who}不会翻到“{mix.title}”，那写在“{mix.stands_in['name']}”里，{mix.who}来看的是“{mix.came_for['name']}”"
            plan = {
                **plan, "must_avoid": list(dict.fromkeys([line, *(plan.get("must_avoid") or [])]))[:8],
                "warnings": [*(plan.get("warnings") or []), f"计划里两样东西还是混在一起：{line}"],
            }
    return {**plan, "things": thing_lines(plan, listing)}
