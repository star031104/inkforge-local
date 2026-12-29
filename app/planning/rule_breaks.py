"""What the rules of the book say to the deeds a plan has people do.

An author wrote 故意说错叫“矫诏”，斩.  In the seventh chapter of the plan the lead says before the whole court that she has passed
on another word than the emperor's, three people "do not want to make a scene", and from there on the rule frightens nobody.
He also wrote 知道他真的哑了的只有四个人.  In the fourteenth chapter an old servant tells it to all officials and princes, and two
chapters later the plan says that still only four know.

Nobody who read the plan had anything against either.  They hold its lines against each other and against days, figures and
names; asked whether it breaks a rule of the author's, a small model says no.  So each rule that punishes something, and each
that says who alone knows of something, is laid beside the chapters by itself, with one question about every chapter: has
somebody done it here, and who saw it?  Whether that has consequences in the plan the program finds out, from the words quoted
for them.  What is missing is put to the author's place like everything else the program asks (``own_questions``): it is his to
say whether she is punished, why not, or that nobody was there.

What only four people know may be given away before there is a plan.  传话女官立于帘边，听皇帝手势后向殿上诸臣出声转述, a model wrote
into the world of the same book, as an office of the court; from then on everybody had always seen the emperor's hands, and in
the last chapters that office was what saved him.  So the entries it adds are read against those sentences as well (``told_to_all``).
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.providers import is_local_endpoint
from app.llm.structured_output import CHECK
from app.llm.together import all_answers
from app.story.cast import card_names, person_meant
from app.story.clauses import pairs
from app.story.core_facts import core_facts
from app.story.day_count import read_number
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Question = dict[str, str]

# So many rules are looked at for one volume, and so many questions come of them.
MOST_RULES, MOST_BREAKS, OF_ONE_RULE = 6, 3, 2
QUOTE = 40
NOBODY = "没有人"
# 知道, 不知道 and 只有 stand in every sentence about who alone knows; so many other pairs of characters make two of them one secret.
KNOWING, OF_ONE_SECRET = pairs("知道") | pairs("不知道") | pairs("只有") | pairs("仍不知"), 3
_PUNISHED = re.compile(
    r"斩|[杀砍]头|处[死决斩]|死罪|掉脑袋|杖|板子|刺配|流放|充军|下狱|坐牢|收监|[问论治定]罪|有罪|按律|革[职去差]|除名|开除|逐出|赶出|抄家|连坐|受罚|罚|戴枷|没收|反噬|折寿"
)
_ALONE = re.compile(
    r"只有[^，。；]{1,16}(?:知道|晓得|清楚|懂|认得|见过)|(?:知道|晓得|懂|见过)[^，。；]{0,14}只有|没有(?:第[二三四五]个|别的?|旁)人(?:知道|晓得|懂)|最多(?:只)?(?:能|让|有|告诉)?[^，。；]{1,8}知道"
)
_AT_MOST = re.compile(r"最多(?:只)?(?:能|让|有|告诉)?(?P<count>\d+|[一二两三四五六七八九十]+)个?人?")
# 叫“错诏”, 叫“矫诏”: two names, and what is done to somebody depends on which it is.
_NAMED = re.compile(r"“([^”]{1,6})”")
# 三天前刚挨过二十板子 tells what has been, and what has been nobody can break.
_PAST = "历史"
_LISTED = re.compile(r"\s*[、，,；;/／和与及]\s*")
_TEXT = {"type": "string"}
BREAK_SCHEMA = object_schema({"rows": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "deed": _TEXT, "who": _TEXT, "seen": _TEXT, "price": _TEXT, "spared": _TEXT}, ["n", "deed", "who", "seen", "price", "spared"],
)}})
TOLD_SCHEMA = object_schema({"secret": _TEXT, "rows": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "told": _TEXT, "who": _TEXT}, ["n", "told", "who"],
)}}, ["secret", "rows"])

BREAK_SYSTEM = f"""小说的作者给书里的世界立了一条规矩。下面是一卷的逐章安排，一条是一章，还没有动笔。你没有参加写，只管一章一章对着这条规矩看：有没有人犯了它？
- deed：这一章里有人做了规矩要罚的那件事，或者亲口认了做过，把写它的几个字从这一章里逐字照抄；没有就留空，后面几样也留空；
- who：是谁做的，写名字；
- seen：当场看见、听见的人里，管得着他的是谁，写名字；管得着的一个也不在、谁也不知道，写“{NOBODY}”；
- price：他因此怎么样了：挨了罚，丢了什么，落了什么在人手里。哪一章写了，就从那一章里逐字照抄几个字；哪一章都没有写，留空；
- spared：没有罚他的，管得着的人为什么放过他，照样逐字照抄；没有写缘故，留空。
只认写出来的字，不替它想理由。从前受过的罚、嘴上拿规矩吓人、照着规矩办的事，都不是犯规矩。每一章都要答一条。
只输出 JSON：{{"rows":[{{"n":1,"deed":"","who":"","seen":"","price":"","spared":""}}]}}"""

TOLD_SYSTEM = """小说的作者写明了，有一件事只有谁知道。下面是一卷的逐章安排，一条是一章，还没有动笔。你没有参加写，只管一章一章看：这一章里，又有人知道了那件事吗？
先写 secret：作者说的“那件事”是哪一件，照他的话写，20 字以内。书里别的秘密被说破，不算这一件。
- told：当着他的面说出来、做出来，让他看见，或者有人告诉了他，把写它的几个字从这一章里逐字照抄；没有就留空，后面也留空；
- who：又知道了的是谁，在场听得见、看得见的都算，写名字或者身份，用顿号隔开。
只是起疑、只猜到一半、只听见一句听不出底细的话，都不算知道。作者写明本来就知道的人不用写。只认写出来的字。每一章都要答一条。
只输出 JSON：{"secret":"","rows":[{"n":1,"told":"","who":""}]}"""

# The same question about what a model adds to the world of the book, which everybody in it lives by from then on.
SHOWN_SYSTEM = """小说的作者写明了，有一件事只有谁知道。有人替这本书补了几条设定，往后全书都照它写。你没有参加写，只管一条一条看：照这一条写的，作者没有写到的人，也看得见、听得见那件事吗？
先写 secret：作者说的“那件事”是哪一件，照他的话写，20 字以内。
- told：让他们看见、听见的那几个字，从这一条里逐字照抄；没有就留空，后面也留空；
- who：看见、听见了的是谁，写身份，用顿号隔开。
只写了外面的人看到的样子，没有说到那件事的，不算；写的是谁瞒着、谁不知道的，也不算。只认写出来的字。每一条都要答一条。
只输出 JSON：{"secret":"","rows":[{"n":1,"told":"","who":""}]}"""


@dataclass(frozen=True)
class Rule:
    """A sentence of the author's; ``alone`` when it says who alone knows of something."""

    text: str
    alone: bool = False


def rules_to_keep(project: dict[str, Any]) -> list[Rule]:
    """What the author has written that somebody could break, in his words: who alone knows of it, and what is punished."""
    entries = [item for item in project.get("world_entries") or [] if isinstance(item, dict) and item.get("enabled", True)]
    own = [item for item in entries if item.get("source") == "author"] or [item for item in entries if item.get("canon") == "hard"]
    given = [(str(item.get("content", "") or "").strip(), str(item.get("category", "") or "")) for item in own]
    found: list[Rule] = []
    for text, category in [*given, *((line.strip(), "") for line in str(project.get("book_rules", "") or "").splitlines())]:
        alone = bool(_ALONE.search(text))
        if not text or not alone and (category == _PAST or not _PUNISHED.search(text)):
            continue
        # Two sentences of the author's are two rules; among the rules of the book a model has put some of them once more.
        if any(rule.text == text[:200] for rule in found) or (text, category) not in given and any(_alike(text, other) for other, _kind in given):
            continue
        found.append(Rule(text[:200], alone))
    return found[:MOST_RULES]


def _alike(one: str, other: str) -> bool:
    """Whether two sentences say the same in nearly the same words."""
    left, right = pairs(one), pairs(other)
    return bool(left and right) and len(left & right) >= 0.5 * min(len(left), len(right))


def of_one_secret(one: str, other: str) -> bool:
    """Whether two sentences about who alone knows of something speak of one thing: they name the same people and the same matter."""
    return len((pairs(one) & pairs(other)) - KNOWING) >= OF_ONE_SECRET


def _known_from(project: dict[str, Any], rule: Rule) -> int:
    """The chapter in which everybody comes to see what this rule keeps for a few (``open_secret``); 0 when there is none."""
    return next((int(item["from"]) for item in core_facts(project) if item.get("from") and of_one_secret(rule.text, str(item.get("rule", "")))), 0)


def _chapters(items: list[dict[str, Any]]) -> list[tuple[int, str]]:
    """What each chapter of a sheet tells, in one piece."""
    return [
        (int(item["number"]), text) for item in items
        if (text := "。".join(part for key in ("event", "gain", "reader_learns") if (part := str(item.get(key, "") or "").strip().rstrip("。"))))
    ]


async def _asked(
    project: dict[str, Any], rule: Rule, chapters: list[tuple[int, str]], completion: Completion, entries: bool = False,
) -> list[tuple[int, dict[str, str]]]:
    """``(chapter, answer)`` where the words quoted for the deed stand in the chapter; none when nobody answers.

    With ``entries`` it is no chapters that are read, but what is to go into the world of the book.
    """
    key, system, schema = ("told", SHOWN_SYSTEM if entries else TOLD_SYSTEM, TOLD_SCHEMA) if rule.alone else ("deed", BREAK_SYSTEM, BREAK_SCHEMA)
    listed = "\n".join(f"{place}. {'' if entries else f'（第{number}章）'}{text}" for place, (number, text) in enumerate(chapters, start=1))
    whole, found = "\n".join(text for _number, text in chapters), []

    def validate(result: dict[str, Any]) -> None:
        given = {item.get("n"): item for item in result.get("rows") or [] if isinstance(item, dict)}
        secret = str(result.get("secret", "") or "").strip()[:QUOTE]
        if missing := [str(place) for place in range(1, len(chapters) + 1) if place not in given]:
            raise ValueError(f"第 {'、'.join(missing[:12])} 条没有答")
        found.clear()
        for place, (number, text) in enumerate(chapters, start=1):
            answer = {name: str(given[place].get(name, "") or "").strip() for name in (key, "who", "seen", "price", "spared")}
            quote = verify_quote(text, answer[key])
            if len(answer[key]) >= 3 and quote["verified"]:
                written = {name: answer[name] if len(answer[name]) >= 3 and verify_quote(whole, answer[name])["verified"] else "" for name in ("price", "spared")}
                found.append((number, {**answer, "quote": quote["quote"], "secret": secret, **written}))

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": system}, {"role": "user", "content": f"【作者{'写明的' if entries else '立的'}】{rule.text}\n\n【{'补的设定' if entries else '逐章安排'}】\n{listed}"}],
            temperature=0.1, max_tokens=500 + 110 * len(chapters), timeout_seconds=180, workload="planning", schema=schema, validate=validate, think=CHECK,
        )
    except Exception:  # noqa: BLE001 - nobody looked: the plan is as good as it was
        return []
    return found


def _outsiders(project: dict[str, Any], rule: Rule, who: str) -> list[str]:
    """Those who have learned of it and are not among the ones the author names, by the name on their card where they have one."""
    names = card_names(project)
    inside = {name for alias, name in names.items() if alias in rule.text}
    return [
        name for written in _LISTED.split(who)
        if written and NOBODY not in written and (name := person_meant(names, written)) not in inside and written not in rule.text
    ]


def _called(rule: Rule, text: str) -> str:
    """挪这一字就是错诏, a plan said of a word that was changed on purpose; by the author that is 矫诏, and she dies for it."""
    names = list(dict.fromkeys(_NAMED.findall(rule.text)))
    used = [name for name in names if name in text]
    if len(names) < 2 or len(used) != 1:
        return ""
    return f"这一章把它叫“{used[0]}”，照作者的话，它到底算{'还是'.join(f'“{name}”' for name in names)}？"


def _unpaid(rule: Rule, number: int, answer: dict[str, str], text: str) -> Question:
    who, seen, spared = answer["who"] or "他", answer["seen"], answer["spared"]
    code = f"{number}.event"
    done = f"第{number}章{who}“{answer['quote'][:QUOTE]}”，{seen or '在场的人'}当场看见了。作者立的规矩是“{rule.text[:90]}”。{_called(rule, text)}"
    if spared:
        return {
            "key": f"rule {rule.text[:24]}", "code": code, "quote": answer["quote"][:QUOTE], "within": code,
            "ask": f"{done}规划里放过{who}的缘故只有“{spared[:QUOTE]}”。管得着的人自己也要担不办的干系，这一句够不够重？往后这件事拿在谁手里？",
            "why": "作者写明要罚的事，轻轻一句就放过去了，读者往后就不怕它了。够重的，settled 照抄规划里的那半句；嫌轻的，换成这个人自己更丢不起的一样东西，"
                   "或者写明他当场扣下了什么、哪一天要拿出来算。写进这一章的“事件”，半句就够",
        }
    return {
        "key": f"rule {rule.text[:24]}", "code": code, "quote": answer["quote"][:QUOTE], "within": code,
        "ask": f"{done}能照这一条办的人是谁，当场办了没有？没有办，他是没有听出来，还是另有更要紧的，还是留着以后算？",
        "why": "规矩写明了要罚，犯了的人却什么事也没有，读者往后就不怕它了。照规矩罚的，写罚成什么样，后面几章身上带着；没有罚的，写明是谁、为了什么按下来；"
               "本来不该让人看见的，改成管得着的人不在场。写进这一章的“事件”，半句就够；已经写明白的，settled 照抄那半句",
    }


def _spread(rule: Rule, number: int, answer: dict[str, str], people: list[str]) -> Question:
    code, who = f"{number}.event", "、".join(people[:4])
    return {
        "key": f"rule {rule.text[:24]}", "code": code, "quote": answer["quote"][:QUOTE], "within": code,
        "ask": f"第{number}章“{answer['quote'][:QUOTE]}”，{who}都听见了、看见了。作者写的是“{rule.text[:90]}”。真要在这里让他们知道吗？知道了以后，他们当场怎么样，后面几章还有谁当作不知道？",
        "why": "这种事一说破就收不回来。真要在这里说破，在场的人当场要有个样子，后面写着“仍不知道”“只有几个人知道”的行都跟着改；不该说破的，换成只有该听见的人在的地方，"
               "或者只说到外人听不出来为止。写进这一章的“事件”；已经写明白的，settled 照抄那半句",
    }


def _nearest(asked: list[tuple[Rule, int, dict[str, str], list[str]]]) -> list[tuple[Rule, int, dict[str, str], list[str]]]:
    """One row for each thing that comes out: the one whose secret it is.

    冯安 tells the whole court that the emperor is mute.  That was asked about for the four who know it, for the signs that only
    two can read, and for who the girl really is.
    """
    kept: list[tuple[Rule, int, dict[str, str], list[str]]] = []
    for row in asked:
        told = pairs(row[2]["quote"])
        same = [other for other in asked if other[1] == row[1] and told & pairs(other[2]["quote"])]
        words = set("".join(other[2]["quote"] for other in same))
        if row is max(same, key=lambda other: len(words & set(other[2]["secret"] or other[0].text))):
            kept.append(row)
    return kept


async def rule_questions(
    project: dict[str, Any], items: list[dict[str, Any]], completion: Completion, kept: frozenset[int] = frozenset(),
) -> list[Question]:
    """What a volume leaves open towards the rules of the book, ``MOST_BREAKS`` questions at most.  Never stops planning.

    A chapter in ``kept`` is read like the others, and nothing is asked about it: it is written.
    """
    chapters, rules = _chapters(items), rules_to_keep(project)
    if not chapters or not rules or is_local_endpoint(project.get("settings", {})):
        return []
    looked = await all_answers(project.get("settings", {}), [partial(_asked, project, rule, chapters, completion) for rule in rules])
    out: list[tuple[Rule, int, dict[str, str], list[str]]] = []
    broken: list[tuple[bool, Question]] = []
    for rule, answers in zip(rules, looked, strict=True):
        if not rule.alone:
            broken += [
                (bool(answer["spared"]), _unpaid(rule, number, answer, dict(chapters)[number])) for number, answer in answers
                if number not in kept and answer["seen"] and NOBODY not in answer["seen"] and not answer["price"]
            ][:OF_ONE_RULE]
            continue
        may, know, until = _AT_MOST.search(rule.text), [], _known_from(project, rule)
        for number, answer in answers:
            if until and number >= until:
                break  # there everybody sees it, and the plan of the whole book says so
            new = [name for name in _outsiders(project, rule, answer["who"]) if name not in know]
            know += new
            if new and number not in kept and len(know) > (read_number(may["count"]) if may else 0):
                out.append((rule, number, answer, new))
                break
    # What nobody has answered for comes before a reason that may be too light.
    told = [_spread(*row) for row in _nearest(out)]
    return [*told, *(question for _light, question in sorted(broken, key=lambda item: item[0]))][:MOST_BREAKS]


async def told_to_all(project: dict[str, Any], own: list[dict[str, Any]], added: list[Any], completion: Completion) -> list[str]:
    """What the entries a model has ``added`` to the world let everybody see, though the author's ``own`` name the few who know of it."""
    rows = [(place, content) for place, item in enumerate(added) if isinstance(item, dict) and (content := str(item.get("content", "") or "").strip())]
    if not rows or is_local_endpoint(project.get("settings", {})):
        return []
    return [
        f"“{answer['quote'][:QUOTE]}”：照这样写，{'、'.join(others[:3])}都看得见、听得见，作者写的是“{rule.text[:90]}”"
        for rule in known_to_few(own) for _place, answer in await _asked(project, rule, rows, completion, entries=True)
        if (others := _outsiders(project, rule, answer["who"]))
    ]


def known_to_few(own: list[dict[str, Any]]) -> list[Rule]:
    """The author's sentences that say who alone knows of something."""
    return [rule for rule in rules_to_keep({"world_entries": own}) if rule.alone]
