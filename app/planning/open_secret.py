"""What everybody has stood before and seen is not known to four people only.

知道他真的哑了的只有四个人, an author wrote of a boy emperor, and on the last great day of the book the boy has to say a prayer before
the whole court.  Two plans out of three let him lift his hands in the temple and sign it, with all officials and princes looking
on.  Both then closed on the author's own sentence: 知道皇帝真哑的仍只有四人, and the first minister, who had stood there and had told
him to speak up, 仍不知皇帝失声.  A model writes what the author says of the beginning into the end as well.  And the sentence stood
first among the facts of the book, so that writer and critics of the last three chapters were told that nobody had noticed.

So when the bible is written, every sentence of the author's that says who alone knows of something is laid beside the last great
scene.  Asked whether they know it afterwards a small model says no, because the author has written so.  Therefore it says first
what they see there, and may only leave them in the dark if it can quote what else the book lets them believe.  When they know,
the sentence holds until that chapter and another one takes its place among the facts, and the lines that close on 仍不知 are
written anew: what he makes of it.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from app.core.text import where_changed
from app.llm.json_schemas import object_schema
from app.llm.providers import is_local_endpoint
from app.llm.structured_output import CHECK
from app.llm.together import all_answers
from app.planning.answers import great_day
from app.planning.comparisons import SENTENCES
from app.planning.rule_breaks import KNOWING, Rule, of_one_secret, rules_to_keep
from app.story.clauses import pairs
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Row = tuple[str, str, str]

KNOW, IN_THE_DARK, ELSEWHERE = "心里明白了", "还蒙在鼓里", "不沾边"
THERE, AWAY, ANOTHER = "在场", "不在场", "说的是别的事"
# So many lines are written anew for one secret, and so long may the new half sentence be.
MOST_LINES, HALF_SENTENCE = 6, 60
SECRET, FACTS = 24, 8
# So many pairs of characters has a fact in common with what the secret is called.
OF_THE_SECRET = 2
_UNAWARE = re.compile(
    r"(?:仍旧?|还|始终|一直|依旧|依然|照旧|终究|至今|到最后|从头到尾)(?:都|也|是)?(?:不|没有?|未|无人|没人)(?:曾|再|能|人)?(?:知道?|晓得|明白|察觉|看出|看破|识破|发觉|认出|听说)"
    r"|(?:知道|晓得|明白|清楚)[^，。；]{0,16}的?(?:仍旧?|还是?|始终|依旧|依然)[^，。；]{0,4}只有"
)
_IGNORANT = re.compile(r"(?:不|未|没有?)(?:知道?|晓得|明白|看出|查出|认出)|只有[^，。；]{1,24}(?:知道|晓得|清楚)|(?:知道|晓得|清楚)[^，。；]{0,16}只有")
_PIECES = re.compile(r"[^，。；！？→\n]+")
_TEXT = {"type": "string"}
SEEN_SCHEMA = object_schema({
    "secret": _TEXT, "sees": _TEXT, "quote": _TEXT, "cover": _TEXT, "know": {"type": "string", "enum": [KNOW, IN_THE_DARK, ELSEWHERE]},
    "lines": {"type": "array", "items": object_schema({"n": {"type": "integer"}, "there": {"type": "string", "enum": [THERE, AWAY, ANOTHER]}, "after": _TEXT}, ["n", "there"])},
}, ["secret", "sees", "know"])

SEEN_SYSTEM = f"""小说的作者写明了，有一件事只有谁知道。书走到最后有一场大事，是当着许多人的面发生的。书还没有动笔，你没有参加写，只核对一件事：作者没有写到的那些人，站在那里从头看到尾，心里会明白那件事吗？
- secret：作者说的“那件事”是哪一件，照他的话写，20 字以内；
- sees：他们在那一场里亲眼看见、亲耳听见了什么，跟那件事有关的，只写看得见、听得见的，30 字以内；那一场跟那件事没有关系，写“{ELSEWHERE}”；
- quote：写它的几个字，从【最后那场大事】里逐字照抄；{ELSEWHERE}就留空；
- cover：书里当场给了他们另一个人人肯信的说法，把那个说法从【最后那场大事】里逐字照抄；没有写这样的说法，留空；
- know：从“{KNOW}”“{IN_THE_DARK}”“{ELSEWHERE}”里选一个。看见的已经容不下别的解释，哪怕谁也没有说破，也是“{KNOW}”；只有 cover 写得出来，才是“{IN_THE_DARK}”；
- lines：【书里写着到最后还有人不知道的】一条一条答。there 写引号里说的那个人，那一场“{THERE}”还是“{AWAY}”；说的是所有的人，写“{THERE}”；引号里说的不是那件事，写“{ANOTHER}”。know 是“{KNOW}”而他又{THERE}，就写 after：把引号里那半句换成他从那天起心里明白了，拿它怎么办（追问、压下、装作不知、当面说破，照他的身份和他要的东西来），30 字以内，接得上前后的话，不再写他不知道；别的 after 留空。
只输出 JSON：{{"secret":"","sees":"","quote":"","cover":"","know":"","lines":[{{"n":1,"there":"","after":""}}]}}"""


@dataclass(frozen=True)
class Closing:
    """Half a sentence of the bible that lets somebody know nothing of it to the last page."""

    code: str
    text: str
    clause: str


@dataclass
class Seen:
    """One thing that comes to be known in the great scene, by the author's sentence about who alone knows of it."""

    rule: Rule
    secret: str
    changed: dict[Closing, str] = field(default_factory=dict)


def closings(rows: list[Row], rule: Rule) -> list[Closing]:
    """Where the ending, or the last step of somebody's way, says that he still does not know."""
    about, found = pairs(rule.text) - KNOWING, []
    for code, _label, text in rows:
        if code.partition(".")[0] not in {"ending_state", "major_character_arcs"}:
            continue
        found += [
            Closing(code, text, piece.strip()) for piece in _PIECES.findall(text.rpartition("→")[2])
            if _UNAWARE.search(piece) and about & (pairs(piece) - KNOWING)
        ]
    return found[:MOST_LINES]


def _scene(project: dict[str, Any], bible: dict[str, Any]) -> tuple[int, str]:
    """``(chapter, text)`` of the last great scene: its answers, what the plot says of that day, and how the book ends."""
    answers = [item for item in bible.get("mystery_answers") or [] if isinstance(item, dict)]
    chapter, on_that_day = great_day(project, answers)
    told = [str(item.get(key, "") or "") for item in answers if int(item.get("reveal_chapter") or 0) >= chapter for key in ("truth", "reveal")]
    plot = [part.strip() for part in SENTENCES.findall(str(bible.get("main_plot", "") or "")) if part.strip()]
    told += [part for place, part in enumerate(plot, start=1) if place > len(plot) - 2 or on_that_day(part)]
    return chapter, "\n".join(dict.fromkeys(part for part in (*told, str(bible.get("ending_state", "") or "")) if part))


async def _look(project: dict[str, Any], rule: Rule, scene: str, rows: list[Row], completion: Completion) -> Seen | None:
    """What is known afterwards; ``None`` when they still do not know it, and when nobody answers."""
    lines, found = closings(rows, rule), Seen(rule, "")
    listed = "\n".join(f"{number}. “{line.clause}”——{line.text}" for number, line in enumerate(lines, start=1))

    def validate(result: dict[str, Any]) -> None:
        found.secret, found.changed = "", {}
        know, given = str(result.get("know", "") or ""), {item.get("n"): item for item in result.get("lines") or [] if isinstance(item, dict)}
        if know == ELSEWHERE:
            return
        if not verify_quote(scene, result.get("quote"))["verified"]:
            raise ValueError(f"quote 要从【最后那场大事】里逐字照抄；那一场跟那件事没有关系，know 写“{ELSEWHERE}”")
        if know == IN_THE_DARK:
            if not verify_quote(scene, result.get("cover"))["verified"]:
                raise ValueError(f"cover 里没有书里给他们的另一个说法。他们亲眼看见了“{str(result.get('sees', ''))[:40]}”，没有人给过别的说法，就是“{KNOW}”")
            return
        changed: dict[Closing, str] = {}
        for number, line in enumerate(lines, start=1):
            row = given.get(number) or {}
            after = str(row.get("after", "") or "").strip().strip("“”").rstrip("。；，")
            if any(word in str(row.get("there", "")) for word in (AWAY, ANOTHER)):
                continue
            if not after or len(after) > HALF_SENTENCE or _IGNORANT.search(after):
                raise ValueError(f"lines 第 {number} 条“{line.clause}”要换成他明白了以后怎么办，30 字以内，不再写他不知道")
            changed[line] = after
        found.secret, found.changed = str(result.get("secret", "") or "").strip("。 ")[:SECRET], changed

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": SEEN_SYSTEM}, {"role": "user", "content": "\n\n".join(part for part in (
                f"【作者写明的】{rule.text}", f"【最后那场大事】\n{scene}",
                f"【书里写着到最后还有人不知道的】\n{listed}" if listed else "【书里写着到最后还有人不知道的】没有，lines 留空。",
            ) if part)}],
            temperature=0.1, max_tokens=900, timeout_seconds=150, workload="planning", schema=SEEN_SCHEMA, validate=validate, think=CHECK,
        )
    except Exception:  # noqa: BLE001 - nobody looked: the plan is as good as it was
        return None
    return found if found.secret else None


def facts_after(facts: list[dict[str, Any]], seen: Seen, chapter: int) -> list[dict[str, Any]]:
    """The facts of the book with the one that holds until ``chapter`` and the one that holds from there on."""
    kept, place = [], 0
    for item in facts:
        line = str(item.get("line", "") or "")
        same = of_one_secret(seen.rule.text, line) or len((pairs(line) & pairs(seen.secret)) - KNOWING) >= OF_THE_SECRET
        over = not item.get("from") and same and _IGNORANT.search(line)
        kept.append({**item, "until": chapter} if over else item)
        place = place or (len(kept) if over else 0)
    new = {
        "line": f"{seen.secret}：第 {chapter} 章当着众人发生以后，在场的人心里都明白了，作者写的“只有谁知道”管到那时为止"[:80],
        "wrong": "那以后在场的人还像不知道一样", "secret": True, "from": chapter, "rule": seen.rule.text[:80],
    }
    return [*kept[:place or 1], new, *kept[place or 1:]][:FACTS]


async def settle_open_secrets(project: dict[str, Any], bible: dict[str, Any], completion: Completion, rows: list[Row]) -> tuple[list[dict[str, str]], list[dict[str, Any]], list[str]]:
    """``(changes, facts, notes)``: lines of the bible written anew, the facts of the book, and what the author is told.  Never stops planning."""
    facts = [item for item in bible.get("core_facts") or [] if isinstance(item, dict)]
    rules = [rule for rule in rules_to_keep(project) if rule.alone]
    chapter, scene = _scene(project, bible)
    if not rules or not chapter or not scene or is_local_endpoint(project.get("settings", {})):
        return [], facts, []
    looked = await all_answers(project.get("settings", {}), [partial(_look, project, rule, scene, rows, completion) for rule in rules])
    texts, told, notes = {code: text for code, _label, text in rows}, list[Seen](), list[str]()
    for seen in (item for item in looked if item):
        for line, after in seen.changed.items():
            texts[line.code] = texts[line.code].replace(line.clause, after, 1)
        # The author's sentence and the rule that was made of it are about one thing.
        if any(of_one_secret(seen.rule.text, other.rule.text) for other in told):
            continue
        told.append(seen)
        facts = facts_after(facts, seen, chapter)
        notes.append(f"“{seen.secret}”到第 {chapter} 章当着众人发生了，从那一章起，在场的人都按明白了来写")
    changes = [{"code": code, "before": text, "after": texts[code]} for code, _label, text in rows if texts[code] != text]
    return changes, facts, [*notes, *(f"结尾改了一句：{where_changed(item['before'], item['after'], 40)}" for item in changes[:2])]
