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
what was he doing who wrote on it, and where has that been kept all along; and
what had the other one come to look through when he found it.  The comparing is
done here.  The list of things may hold what the plan does not name: told to keep
to the plan, the model left out the one book the plan had forgotten, and put the
page into the wrong one again.  Asked for the pages before the things, it
answered both questions with the same book in every third plan.

It is not to think it over.  With time to think it makes everything agree with
the plan, and saw the one page in one answer out of six; answering at once it
saw it in five, for a tenth of the money.  Two answers are asked for, and the
one that sees something counts.

A plan that has it wrong has it wrong all over: in the scene, in what is at
stake, in what the reader is to learn.  To put that right does want thinking.
What would a man who has come for five registers hold on to in them?  Told to
swap one page for another without a thought, the model had him find a blot, and
had the lead write his secret measurements into the creditor's books.  So it is
shown only what is about this man, thinks of what he would find fault with, and
says which words may not turn up any more; the program sees to it that they do not.

What the plan's words stand for goes to the writer and the critics as well.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from functools import partial
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.llm.together import all_answers, is_roomy
from app.planning.plan_facts import plan_rows, rewritten, route_stands
from app.planning.standoff import FIGURE
from app.story.authority_text import render_settled
from app.story.cast import card_names, person_meant

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Row = tuple[str, str, str]

NAME_CHARS, HOLDS_CHARS = 24, 30
# So many of them a chapter's contract can hold before it becomes an inventory.
MOST = 5
ANSWERS = 2
# 缘由, 页角: said of the page, and as well of whatever stands there instead of it.
SHORT = 2
WRITTEN, BLANK = "有字", "没字"
_NOBODY = ("", "没有", "无")
_SCENE = re.compile(r"scene(\d+)\.")
_BRACKET = re.compile(r"[（(].*?[）)]")
# 作废页 is one page and nothing that has pages.
_ONE_PAGE = re.compile(r"[页行]$")
# 画叉那页 in one line is 画叉页 in the next.
_POINTING = re.compile(r"[那这的]")
_COUNT = re.compile(r"^[零〇一二两三四五六七八九十百千万\d]+(?:多|来|几)?")
_SENTENCE, _CLAUSE = re.compile(r"(?<=[；。])"), re.compile(r"(?<=[，：])")
_ENDING = "，；。"
_HE = re.compile(r"[他她](?!们|人)")
# 周敏不知道座机夜里会响: as true after a plan is put right as before, and what keeps the reader waiting.
_NOT_KNOWN = re.compile(r"不知|不晓得|不清楚|(?:没有?|还?未曾?)(?:发现|察觉|看[见到]|见过|听[说见到]|想到|料到)")
# So many letters of a clause that stands in the line already are no accident.
AGAIN = 6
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
PUT_RIGHT_SCHEMA = object_schema({
    "instead": _TEXT, "gone": _TEXTS, "lines": {"type": "array", "items": object_schema({"code": _TEXT, "rewrite": _TEXT})},
}, ["instead", "gone", "lines"])

THINGS_SYSTEM = f"""你替长篇小说管书里的东西。输入是已经写定的事实，和一章还没有动笔的计划，计划每一行前面有编号。写得长了，两样差不多的东西常常混成一样：来取甲的人翻开的是乙，乙里的一页说成了甲里的。请把计划里写着字、存着内容的东西（本子、单子、信、字条、契据、照片、录音之类）一样一样认清楚，不评好坏，不改计划。
先写 things，计划里有人拿着、翻看、写、念、点数、交出、收下、藏起的，每样一条。一本里的某一页不单列成一样，放到 pages 里。计划里没有点名、可是 pages 里那一页其实写在它里面的那一本，也补一条：
- name：一看就知道是哪一样的名字，写明是谁的、记什么的，4 到 16 字，事实里有叫法的照着叫；一样写一条，两样不能同名；
- whose：它是谁的、归谁管，只写名字；
- marks：上面有字、有内容，写“{WRITTEN}”；灯、钥匙、碗、钟表这样的，写“{BLANK}”；
- holds：里面写着什么，15 字以内；没字的留空；
- called：计划里对它的各种叫法，逐字照抄，一种叫法一次；计划里没有点名的，留空。
再写 pages。计划里只说一页、一行、一处记号，没说它是哪一样里的，每一处写一条；自己就是一整样的（一封信、一张字条）不写。每一条分两头想，前一头想完再想后一头：
- said：计划里对它、对写在它上面的字和记号的各种叫法，逐字照抄，一种叫法一次；
- made：写上去、画上去、作废掉它的是哪一行，抄编号；计划里没有这一行，留空；
- doing：写它的人那时正在办什么事，10 字以内；
- of：办这种事，前面几章一直记在哪一样里，抄 name。只看事实和 made 那一行，后来谁翻到了它，这里不管；
- found：另一个人自己翻到它、指着它问话的是哪一行，抄编号；没有这样的人，后面三格都留空；
- who：那个人是谁，只写名字；
- inside：他这一趟是来点、来取、来查哪一样，才翻到它的，抄 name。of 和 inside 各写各的，对不上就照实写，不要凑成一样。
只输出 JSON：{{"things":[{{"name":"","whose":"","marks":"{WRITTEN}","holds":"","called":[""]}}],"pages":[{{"said":[""],"made":"","doing":"","of":"","found":"","who":"","inside":""}}]}}"""

PUT_RIGHT_SYSTEM = """一章的计划（还没有动笔）把两样东西写混了：有人是冲着甲来的，计划却让他翻到了乙里的一页。输入先写明这个人、甲和乙，再是已经写定的事实、整份计划，最后是要改的几处，每处前面有编号。请把这几处改成他从头到尾只看见甲。
先写 instead：他翻看甲的时候，真会按住不放的是哪一处。从他自己的算盘想：他怕吃什么亏，照前面讲定的规矩他能拿什么说事；这一处得是甲自己身上的，写明是怎么来的，对方当场拿什么答他。只用输入里有的人、事和规矩；事实里早先交出去、收走的，不是甲；数目不添。60 字以内。
再写 gone：乙那一页的叫法，它上面的字和记号，它是怎么来的，计划里用过哪些说法，逐字抄 2 到 8 个，每个至少 3 个字。改完以后，要改的几处里一个都不该再有。
最后写 lines：要改的几处每个编号一条，rewrite 写改好的整处，不带编号和栏目名。
- 乙那一页换成 instead 那一处，来历、问的话、答的话都跟着换；乙里的事没有人对他说起。
- 这一处原来要他松手、认下、起疑、留一句话，还是照样；别的人、别的事、先后、结果和数目都不动，长短差不多。
- 写乙的人自己在乙上写、画，他不在跟前的，照抄不改；一处里没有乙的事的，也照抄。
只输出 JSON：{"instead":"","gone":[""],"lines":[{"code":"","rewrite":""}]}"""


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
    others: list[str]  # and those of everybody else
    came_for: dict[str, Any]
    stands_in: dict[str, Any]
    said: list[str]  # what the plan calls the page
    doing: str
    made: str  # the scene in which it is written on
    found: frozenset[str]  # and those in which he finds it

    @property
    def title(self) -> str:
        return max(self.said, key=lambda said: (len(said) <= HOLDS_CHARS, len(said)))

    def words(self, least: int = SHORT + 1) -> list[str]:
        """What the page is called, in words of ``least`` letters."""
        return [word for word in map(_plain, self.said) if len(word) >= least]

    def names(self, text: str) -> bool:
        return any(name in text.casefold() for name in self.people)

    def finds_in(self, code: str) -> bool:
        """Whether the line belongs to a scene in which he finds the page."""
        return _scene(code) in self.found

    def _first(self, sentence: str, known: bool, words: list[str] | None = None) -> int:
        """Where the clause begins that speaks of him, or has one of ``words``; its length when none does.

        Once he is ``known`` he may be called 他, as long as nobody else has been named since.
        """
        start = 0
        for clause in _CLAUSE.split(sentence):
            he = _HE.search(clause) if known else None
            if self.names(clause) or he and not any(name in sentence[:start + he.start()].casefold() for name in self.others):
                return start
            if any(word in _plain(clause) for word in words or []):
                return start
            start += len(clause)
        return start

    def _sentences(self, text: str) -> list[tuple[str, bool, int]]:
        """Every sentence with whether he has been named before it, and where it begins to speak of him."""
        found, known = [], False
        for sentence in _SENTENCE.split(text):
            found.append((sentence, known, self._first(sentence, known)))
            known = known or self.names(sentence)
        return found

    def told(self, code: str, text: str) -> str:
        """What a line says of him; in a scene in which he finds the page that is all of it."""
        if code.startswith("limit"):
            return self.part(code, text)[1]
        return text if self.finds_in(code) else "".join(sentence[start:] for sentence, _known, start in self._sentences(text))

    def part(self, code: str, text: str) -> tuple[str, str, str]:
        """A line in three pieces, with all that is about him in the middle; what he does not know stays outside."""
        if self.finds_in(code):
            return "", text, ""
        if code.startswith("limit"):
            clauses = re.split(r"(?<=[，；。])", text)
            first = next((place for place, clause in enumerate(clauses) if clause and not _NOT_KNOWN.search(clause)), len(clauses))
            last = next((place for place in range(first, len(clauses)) if _NOT_KNOWN.search(clauses[place])), len(clauses))
            return ("".join(clauses[:first]), "".join(clauses[first:last]), "".join(clauses[last:])) if self.names(text) else (text, "", "")
        sentences = self._sentences(text)
        his = [place for place, (sentence, _known, start) in enumerate(sentences) if start < len(sentence)]
        if not his:
            return text, "", ""
        first, known, _start = sentences[his[0]]
        lengths = [len(sentence) for sentence, _known, _start in sentences]
        start, end = sum(lengths[:his[0]]) + self._first(first, known, self.words()), sum(lengths[:his[-1] + 1])
        return text[:start], text[start:end], text[end:]

    def codes(self, rows: list[Row], least: int = SHORT) -> list[str]:
        """The lines that have him find it, by words of ``least`` letters, and do not say themselves what it is in.

        In the scene in which it is written on, it belongs.
        """
        own = [] if _ONE_PAGE.search(_bare(self.stands_in["name"])) else [_bare(self.stands_in["name"]), *(
            word for word in self.stands_in["called"] if word not in self.came_for["called"]
            and (word in self.stands_in["name"] or not any(word in one or one in word for one in self.said))
        )]
        return [
            code for code, _label, text in rows
            if _happens(code) and (self.finds_in(code) or not self.made or _scene(code) != self.made)
            and not any(name in text for name in own)
            and any(word in _plain(self.told(code, text)) for word in self.words(least))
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


def _plain(text: str) -> str:
    return _POINTING.sub("", text)


def _standing(raw: Any, plan: str) -> list[str]:
    """The words among these that really stand in the plan, each once."""
    return [said for said in dict.fromkeys(_text(item) for item in (raw if isinstance(raw, list) else [])) if len(said) >= SHORT and said in plan]


def _named(name: str, names: list[str]) -> str:
    """The one of ``names`` that is meant, whatever stands in brackets behind it or is left out in front."""
    bare = _bare(name)
    within = [one for one in names if len(bare) > SHORT and (bare in one or _bare(one) in bare)]
    return next((one for one in names if name and one == name), "") or next((one for one in names if bare and _bare(one) == bare), "") or (
        within[0] if len(within) == 1 else ""
    )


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
            temperature=0.3, max_tokens=4000, timeout_seconds=180, workload="planning", schema=THINGS_SCHEMA, validate=validate,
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
    pages: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for page in listing.pages:
        who, of, inside = page["who"], page["of"], page["inside"]
        if who and of != inside and things[of]["whose"] != who:  # what is his own he may open
            pages.setdefault((who, of, inside), []).append(page)
    found = []
    for (who, of, inside), same in pages.items():
        alone = things[of]["called"] if _ONE_PAGE.search(_bare(of)) else []
        mix = MixUp(
            who, [who.casefold(), *(alias for alias, name in cards.items() if name == who)], [alias for alias, name in cards.items() if name != who],
            things[inside], things[of], list(dict.fromkeys([*(said for page in same for said in page["said"]), *alone])), same[0]["doing"],
            next((_scene(page["made"]) for page in same if _scene(page["made"])), ""), frozenset(_scene(page["found"]) for page in same) - {""},
        )
        found.append(_placed(mix, rows))
    return [mix for mix in found if mix.codes(rows)]


def _placed(mix: MixUp, rows: list[Row]) -> MixUp:
    """The mix-up with the scenes nobody has given: a page is written before it is found, and found where he is."""
    lines: dict[str, str] = {}
    for code, _label, text in rows:
        lines[_scene(code)] = lines.get(_scene(code), "") + text
    spoken = [scene for scene, text in lines.items() if scene and any(word in _plain(text) for word in mix.words(SHORT))]
    made = mix.made or next((scene for scene in spoken if len(spoken) > 1 and scene not in mix.found), "")
    return replace(mix, made=made, found=mix.found or frozenset(scene for scene in spoken if scene != made and mix.names(lines[scene])))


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


def _said_once(new: str, before: str, after: str) -> str:
    """A rewritten piece without what the rest of the line says already."""
    def clauses(text: str) -> list[str]:
        return [clause for clause in re.split(r"(?<=[，：；。])", text) if clause]

    def again(clause: str) -> bool:
        return len(bare := clause.strip(_ENDING)) >= AGAIN and (bare in before or bare in after)

    parts = clauses(new)
    while len(parts) > 1 and parts[0].strip(_ENDING) in before:
        parts.pop(0)  # he has begun with the words that are not his to change
    whole = "".join(parts)
    left = [sentence for sentence in _SENTENCE.split(whole) if sentence and not any(map(again, clauses(sentence)))]
    return "".join(left) or "".join(clause for clause in parts if not again(clause)) or whole


def _setting_out(mix: MixUp) -> str:
    """Who has come for what, and what he does not get to see."""
    def told(item: dict[str, Any]) -> str:
        return f"（{item['holds']}）" if item["holds"] else ""

    first, other = mix.came_for, mix.stands_in
    called = [word for word in first["called"] if word not in other["called"] and word not in mix.said] or [first["name"]]
    whole = f"{other['whose']}{'的' if other['whose'] else ''}“{other['name']}”{told(other)}"
    return "\n".join([
        f"【这个人】{mix.who}",
        f"【甲】计划里叫“{'”“'.join(called[:3])}”{told(first)}，{mix.who}这一趟是冲它来的",
        f"【乙】{whole}{'' if _ONE_PAGE.search(_bare(other['name'])) else '里的一页'}，计划里叫“{'”“'.join(mix.said[:6])}”；是{mix.doing or '办另一件事'}的时候写的，{mix.who}没有见过，这一章里也见不到",
    ])


async def _put_right(project: dict[str, Any], index: int, plan: dict[str, Any], mix: MixUp, completion: Completion) -> dict[str, Any]:
    """The plan in which he sees only what he has come for; of a line that cannot be put right the old one stays."""
    rows, held = _rows(plan), {}
    his = mix.codes(rows)
    listed = "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows)
    parts = {
        code: (label, *mix.part(code, text)) for code, label, text in rows
        if _happens(code) and mix.part(code, text)[1] and not route_stands(project, index, code)
    }

    def validate(result: dict[str, Any]) -> None:
        rewrites = {_text(item.get("code")): str(item.get("rewrite") or "").strip() for item in _items(result.get("lines"))}
        kept = "，".join([str(result.get("instead") or ""), mix.came_for["name"], *mix.came_for["called"], *mix.people])
        words = [*mix.words(), *(_plain(word) for word in _standing(result.get("gone"), listed) if len(word) > SHORT and word not in kept)]
        lines, faults = {}, []
        for code, (label, before, part, after) in parts.items():
            if not (mix.finds_in(code) or code.startswith("limit") or code in his or any(word in _plain(part) for word in words)):
                continue  # there is nothing of that page in it, whatever has been made of it
            new = _said_once(rewrites.get(code, "").removeprefix(f"[{code}]").strip().removeprefix(f"{label}："), before, after).strip().rstrip(_ENDING)
            new = new or part.rstrip(_ENDING)
            whole = before + new + part[len(part.rstrip(_ENDING)):] + after
            if left := next((word for word in words if word in _plain(mix.told(code, whole))), ""):
                faults.append(f"{code} 里还有“{left}”，那是乙那一页的")
            elif mix.names(part) and not mix.names(new):
                faults.append(f"{code} 改过以后没有{mix.who}了")
            elif figure := next((figure for figure in FIGURE.findall(new) if figure not in listed), ""):
                faults.append(f"{code} 里的“{figure}”计划里没有，数目不要自己添")
            elif len(new) > 1.5 * len(part) + 20:
                faults.append(f"{code} 写长了，长短照原来的")
            elif new != part.rstrip(_ENDING):
                lines[code] = whole
            elif code in his:
                faults.append(f"{code} 说的就是乙那一页，还没有改")
        held.clear()
        held.update(lines)
        if faults:
            raise ValueError("；".join(faults[:8]))

    offered = "\n".join(f"[{code}] {part}" for code, (_label, _before, part, _after) in parts.items())
    try:
        await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": PUT_RIGHT_SYSTEM},
                {"role": "user", "content": "\n\n".join([
                    _setting_out(mix), render_settled(project, listed, index, scale=0.6), f"【整份计划】\n{listed}", f"【要改的几处】\n{offered}",
                ])},
            ],
            temperature=0.3, max_tokens=3000, timeout_seconds=240, workload="planning", schema=PUT_RIGHT_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception:  # noqa: BLE001 - the lines that are right are better than none
        pass
    if not held:
        return plan
    review = dict(plan.get("review") or {})
    fact = f"{mix.who}来看的是“{mix.came_for['name']}”，“{mix.title}”在“{mix.stands_in['name']}”里"
    changed = [{"code": code, "label": label, "before": text, "after": held[code], "fact": fact} for code, label, text in rows if code in held]
    return {**_with(plan, held), "review": {**review, "facts": [*(review.get("facts") or []), *changed]}}


def thing_lines(plan: dict[str, Any], listing: Listing) -> list[str]:
    """What the plan's words for them stand for, for the writer and the critics; nothing when there is only one to speak of.

    A word used for two of them, or for part of another, says nothing about either.
    """
    texts = [text for _code, _label, text in plan_rows(plan)]
    pages = {said: page["of"] for page in listing.pages for said in page["said"]}

    def part_of_another(item: dict[str, Any]) -> bool:
        """作废页 as a thing of its own, and 作废那页的页角 in the notebook: one page, and it has its place."""
        own = [word for word in map(_plain, (_bare(item["name"]), *item["called"])) if len(word) > SHORT]
        return bool(_ONE_PAGE.search(_bare(item["name"]))) and any(of != item["name"] and word in _plain(said) for said, of in pages.items() for word in own)

    named: list[tuple[int, str]] = []
    for item in listing.things:
        if part_of_another(item):
            continue
        others = [word for other in listing.things if other is not item for word in (other["name"], *other["called"])]
        words = [word for word in item["called"] if pages.get(word, item["name"]) == item["name"] and not any(word in other or other in word for other in others)]
        parts = [said for said, of in pages.items() if of == item["name"] and len(said) > SHORT]
        times = sum(any(word in text for word in (item["name"], *item["called"], *parts)) for text in texts)
        times += sum(page["of"] == item["name"] and bool(page["made"]) for page in listing.pages)
        standing = [[word for word in some if any(word in text for text in texts)][:3] for some in ([word for word in words if word not in item["name"] and word not in parts], parts)]
        notes = [f"“{'”“'.join(some)}”{what}" for some, what in zip(standing, ("就是它", "写在它里面"), strict=True) if some]
        holds = item["holds"][:HOLDS_CHARS] or (f"{item['whose']}的" if item["whose"] and item["whose"] not in item["name"] else "")
        if times:
            named.append((times, item["name"] + (f"：{holds}" if holds else "") + (f"（计划里说的{'，'.join(notes)}）" if notes else "")))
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
