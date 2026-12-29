"""What everybody has stood before and seen is not known to four people only.

知道他真的哑了的只有四个人, an author wrote of a boy emperor, and on the last great day of the book the boy has to say a prayer before
the whole court.  Two plans out of three let him lift his hands in the temple and sign it, with all officials and princes looking
on.  Both then closed on the author's own sentence: 知道皇帝真哑的仍只有四人, and the first minister, who had stood there and had told
him to speak up, 仍不知皇帝失声.  A model writes what the author says of the beginning into the end as well.  And the sentence stood
first among the facts of the book, so that writer and critics of the last three chapters were told that nobody had noticed.

So when the bible is written, the author's sentences that say who alone knows of something are laid beside the last great scene.
Asked whether they know it afterwards a small model says no, because the author has written so.  Therefore it says first what
they see there, and may only leave them in the dark if it can quote what else the book lets them believe.  When they know, the
sentence holds until that chapter and another one takes its place among the facts, and the lines that close on 仍不知 are
written anew: what he makes of it.

All of them are asked about in one go.  By itself 编过一套手势，只有他们两个懂 was answered with the muteness of the emperor, two times
out of three, and two answers would have written the same line.  And what somebody is able to do nobody learns by looking on: a
sentence with 懂 is not asked about at all.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.core.text import where_changed
from app.llm.json_schemas import object_schema
from app.llm.providers import is_local_endpoint
from app.llm.structured_output import CHECK
from app.planning.answers import great_day
from app.planning.comparisons import SENTENCES
from app.planning.rule_breaks import Rule, of_one_secret, rules_to_keep
from app.story.clauses import pairs
from app.story.evidence import verify_quote
from app.story.told_since import KNOWING, OF_THE_SECRET

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Row = tuple[str, str, str]

KNOW, IN_THE_DARK, ELSEWHERE = "心里明白了", "还蒙在鼓里", "不沾边"
THERE, AWAY = "在场", "不在场"
# So many lines are written anew, and so long may the new half sentence be.
MOST_LINES, HALF_SENTENCE = 8, 60
SECRET, FACTS = 24, 8
_MATTER = re.compile(
    r"(?:知道|晓得|清楚)[^，。；]{0,16}只有|只有[^，。；]{1,24}(?:知道|晓得|清楚)|最多[^，。；]{1,14}(?:知道|晓得|清楚)|没有(?:第[二三四五]个|别的?|旁)人(?:知道|晓得)"
)
_UNAWARE = re.compile(
    r"(?:仍旧?|还|始终|一直|依旧|依然|照旧|终究|至今|到最后|从头到尾)(?:都|也|是)?(?:不|没有?|未|无人|没人)(?:曾|再|能|人)?(?:知道?|晓得|明白|察觉|看出|看破|识破|发觉|认出|听说)"
    r"|(?:知道|晓得|明白|清楚)[^，。；]{0,16}的?(?:仍旧?|还是?|始终|依旧|依然)[^，。；]{0,4}只有"
)
_IGNORANT = re.compile(r"(?:不|未|没有?)(?:知道?|晓得|明白|看出|查出|认出)|只有[^，。；]{1,24}(?:知道|晓得|清楚)|(?:知道|晓得|清楚)[^，。；]{0,16}只有")
# 装作不知 is what somebody does who knows.
_PRETENDS = re.compile(r"(?:装作?|佯装|假装|只当|权当|推说|只说)[^，。；]{0,3}(?:不知道?|不晓得|没看[出见]|不明白)")
_KNOWS = re.compile(r"明白|知道|心知|知晓|晓得|清楚|看出|看穿|看破|懂|有数")
_PIECES = re.compile(r"[^，。；！？→\n]+")
_SOMEBODY = re.compile(r"^(?:从那天起)?(?:他们?|她们?|其|此人)")
_TEXT, _NUMBER = {"type": "string"}, {"type": "integer"}
SEEN_SCHEMA = object_schema({
    "items": {"type": "array", "items": object_schema(
        {"n": _NUMBER, "secret": _TEXT, "sees": _TEXT, "quote": _TEXT, "cover": _TEXT, "know": {"type": "string", "enum": [KNOW, IN_THE_DARK, ELSEWHERE]}},
        ["n", "secret", "sees", "know"],
    )},
    "lines": {"type": "array", "items": object_schema(
        {"n": _NUMBER, "of": _NUMBER, "there": {"type": "string", "enum": [THERE, AWAY]}, "after": _TEXT}, ["n", "of", "there"],
    )},
}, ["items"])

SEEN_SYSTEM = f"""小说的作者写明了，有几件事只有谁知道。书走到最后有一场大事，是当着许多人的面发生的。书还没有动笔，你没有参加写，只核对一件事：作者没有写到的那些人，站在那里从头看到尾，心里会明白其中哪一件吗？
items：作者写的一句一条，一条一条分开看，一句里的事不要拿去答另一句。
- secret：这一句说的是谁的什么事，照他的话写，20 字以内，不写有几个人知道；
- sees：他们在那一场里亲眼看见、亲耳听见了什么，跟这件事有关的，只写看得见、听得见的，30 字以内；那一场跟这件事没有关系，写“{ELSEWHERE}”；
- quote：写它的几个字，从【最后那场大事】里逐字照抄；{ELSEWHERE}就留空；
- cover：书里当场给了他们另一个人人肯信的说法，把那个说法从【最后那场大事】里逐字照抄；没有写这样的说法，留空；
- know：从“{KNOW}”“{IN_THE_DARK}”“{ELSEWHERE}”里选一个。看见的已经容不下别的解释，哪怕谁也没有说破，也是“{KNOW}”；只有 cover 写得出来，才是“{IN_THE_DARK}”。
lines：【书里写着到最后还有人不知道的】一条一条答。
- of：引号里说他不知道的，是上面第几件事，写那一条的号；都不是，写 0；
- there：引号里说的那个人，那一场“{THERE}”还是“{AWAY}”；说的是所有的人，写“{THERE}”；
- after：那件事是“{KNOW}”，他又{THERE}，才写：把引号里那半句换成他从那天起心里明白了，拿它怎么办（说破、压下、装作不知，照他的身份和他要的东西来），30 字以内。写着“整句”的，写出是谁，用名字或者“在场的人”；别的接得上前半句就行。书到这里就完了，不起新的事，不再写他不知道。别的 after 留空。
只输出 JSON：{{"items":[{{"n":1,"secret":"","sees":"","quote":"","cover":"","know":""}}],"lines":[{{"n":1,"of":1,"there":"","after":""}}]}}"""


@dataclass(frozen=True)
class Closing:
    """Half a sentence of the bible that lets somebody know nothing of it to the last page; ``whole`` when nothing in front of it says who."""

    code: str
    text: str
    clause: str
    whole: bool = False


@dataclass
class Seen:
    """One thing that comes to be known in the great scene, by the author's sentence about who alone knows of it."""

    rule: Rule
    secret: str


def closings(rows: list[Row], rules: list[Rule]) -> list[Closing]:
    """Where the ending, or the last step of somebody's way, says that he still does not know one of these things."""
    about, found = set[str]().union(*(pairs(rule.text) for rule in rules)) - KNOWING, []
    for code, _label, text in rows:
        if code.partition(".")[0] not in {"ending_state", "major_character_arcs"}:
            continue
        last = text.rpartition("→")[2]
        found += [
            Closing(code, text, piece.group().strip(), not last[:piece.start()].strip("，。；！？ ") or last[:piece.start()].rstrip()[-1:] in "。；！？")
            for piece in _PIECES.finditer(last) if _UNAWARE.search(piece.group()) and about & (pairs(piece.group()) - KNOWING)
        ]
    return found[:MOST_LINES]


def _scene(project: dict[str, Any], bible: dict[str, Any]) -> tuple[int, str, str]:
    """``(chapter, text, question)`` of the last great scene: its answers, what the plot says of that day, and how the book ends."""
    answers = [item for item in bible.get("mystery_answers") or [] if isinstance(item, dict)]
    chapter, on_that_day, question = great_day(project, answers)
    told = [str(item.get(key, "") or "") for item in answers if int(item.get("reveal_chapter") or 0) >= chapter for key in ("truth", "reveal")]
    plot = [part.strip() for part in SENTENCES.findall(str(bible.get("main_plot", "") or "")) if part.strip()]
    told += [part for place, part in enumerate(plot, start=1) if place > len(plot) - 2 or on_that_day(part)]
    return chapter, "\n".join(dict.fromkeys(part for part in (*told, str(bible.get("ending_state", "") or "")) if part)), question


def _known(item: dict[str, Any], number: int, scene: str) -> bool:
    """Whether they know this one afterwards; a ``ValueError`` when the answer does not bear out what it says."""
    know = str(item.get("know", "") or "")
    if know == ELSEWHERE:
        return False
    if not verify_quote(scene, item.get("quote"))["verified"]:
        raise ValueError(f"items 第 {number} 条的 quote 要从【最后那场大事】里逐字照抄；那一场跟这件事没有关系，know 写“{ELSEWHERE}”")
    if know == IN_THE_DARK and not verify_quote(scene, item.get("cover"))["verified"]:
        raise ValueError(f"items 第 {number} 条的 cover 里没有书里给他们的另一个说法。他们亲眼看见了“{str(item.get('sees', ''))[:40]}”，没有人给过别的说法，就是“{KNOW}”")
    return know != IN_THE_DARK


async def _look(project: dict[str, Any], rules: list[Rule], scene: str, rows: list[Row], completion: Completion) -> tuple[list[Seen], dict[Closing, str]]:
    """``(what they know afterwards, the lines written anew)``; neither when nobody answers."""
    lines = closings(rows, rules)
    listed = "\n".join(f"{number}. “{line.clause}”{'（整句）' if line.whole else ''}——{line.text}" for number, line in enumerate(lines, start=1))
    known: list[Seen] = []
    changed: dict[Closing, str] = {}

    def validate(result: dict[str, Any]) -> None:
        known.clear()
        changed.clear()
        items, given = ({item.get("n"): item for item in result.get(key) or [] if isinstance(item, dict)} for key in ("items", "lines"))
        if missing := [str(number) for number in range(1, len(rules) + 1) if number not in items]:
            raise ValueError(f"items 里第 {'、'.join(missing)} 条没有答")
        seen = {
            number: Seen(rule, str(items[number].get("secret", "") or "").strip("。 ")[:SECRET])
            for number, rule in enumerate(rules, start=1) if _known(items[number], number, scene)
        }
        for number, line in enumerate(lines, start=1):
            row = given.get(number) or {}
            if row.get("of") not in seen or AWAY in str(row.get("there", "")):
                continue
            after = str(row.get("after", "") or "").strip().strip("“”").rstrip("。；，")
            said = _PRETENDS.sub("", after)
            if not after or len(after) > HALF_SENTENCE or _IGNORANT.search(said):
                raise ValueError(f"lines 第 {number} 条“{line.clause}”要换成他明白了以后怎么办，30 字以内，不再写他不知道")
            if not _KNOWS.search(said):
                raise ValueError(f"lines 第 {number} 条的 after 只写了他怎么办，没有写他明白了什么：“{after}”")
            if line.whole and _SOMEBODY.search(after):
                raise ValueError(f"lines 第 {number} 条是整句，前面没有说是谁，after 里写出名字，或者“在场的人”")
            changed[line] = after
        known.extend(item for item in seen.values() if item.secret)

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": SEEN_SYSTEM}, {"role": "user", "content": "\n\n".join((
                "【作者写明的】\n" + "\n".join(f"{number}. {rule.text}" for number, rule in enumerate(rules, start=1)), f"【最后那场大事】\n{scene}",
                f"【书里写着到最后还有人不知道的】\n{listed}" if listed else "【书里写着到最后还有人不知道的】没有，lines 留空。",
            ))}],
            temperature=0.1, max_tokens=700 + 300 * len(rules), timeout_seconds=150, workload="planning", schema=SEEN_SCHEMA, validate=validate, think=CHECK,
        )
    except Exception:  # noqa: BLE001 - nobody looked: the plan is as good as it was
        return [], {}
    return known, changed


def facts_after(facts: list[dict[str, Any]], seen: Seen, chapter: int, question: str = "") -> list[dict[str, Any]]:
    """The facts of the book with the one that holds until ``chapter`` and the one that holds from there on.

    With the ``question`` that is answered there: when its chapter is settled anew, both go with it.
    """
    kept, place, there = [], 0, {"answer": question} if question else {}
    for item in facts:
        line = str(item.get("line", "") or "")
        same = of_one_secret(seen.rule.text, line) or len((pairs(line) & pairs(seen.secret)) - KNOWING) >= OF_THE_SECRET
        over = not item.get("from") and same and _IGNORANT.search(line)
        kept.append({**item, "until": chapter, **there} if over else item)
        place = place or (len(kept) if over else 0)
    new = {
        "line": f"{seen.secret}：第 {chapter} 章当着众人发生以后，在场的人心里都明白了，作者写的“只有谁知道”管到那时为止"[:80],
        "wrong": "那以后在场的人还像不知道一样", "secret": True, "from": chapter, "rule": seen.rule.text[:80], **there,
    }
    return [*kept[:place or 1], new, *kept[place or 1:]][:FACTS]


async def settle_open_secrets(project: dict[str, Any], bible: dict[str, Any], completion: Completion, rows: list[Row]) -> tuple[list[dict[str, str]], list[dict[str, Any]], list[str]]:
    """``(changes, facts, notes)``: lines of the bible written anew, the facts of the book, and what the author is told.  Never stops planning."""
    facts = [item for item in bible.get("core_facts") or [] if isinstance(item, dict)]
    rules: list[Rule] = []
    for rule in rules_to_keep(project):
        # The author's sentence and the rule that was made of it are about one thing.
        if rule.alone and _MATTER.search(rule.text) and not any(of_one_secret(rule.text, other.text) for other in rules):
            rules.append(rule)
    chapter, scene, question = _scene(project, bible)
    if not rules or not chapter or not scene or is_local_endpoint(project.get("settings", {})):
        return [], facts, []
    known, changed = await _look(project, rules, scene, rows, completion)
    texts = {code: text for code, _label, text in rows}
    for line, after in changed.items():
        texts[line.code] = texts[line.code].replace(line.clause, after, 1)
    for seen in known:
        facts = facts_after(facts, seen, chapter, question)
    notes = [f"“{seen.secret}”到第 {chapter} 章当着众人发生了，从那一章起，在场的人都按明白了来写" for seen in known]
    changes = [{"code": code, "before": text, "after": texts[code]} for code, _label, text in rows if texts[code] != text]
    return changes, facts, [*notes, *(f"结尾改了一句：{where_changed(item['before'], item['after'], 40)}" for item in changes[:2])]
