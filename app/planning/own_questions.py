"""What the program itself asks of a volume, whatever else its listener finds.

Three holes no reader of a sheet has minded, all of them where a reader of the
book looks first.  On the day of the great tide everybody was warned, persuaded
by a page four years old and led away from the dyke, and no line said that the
tide came.  The man who had pushed the lead was named before witnesses and gave
orders two days later.  The last chapter told what became of the creditor, the
watchman and the boy, and the man the whole book is about was a name on a list
of debts.

A fourth is asked wherever it applies.  The first time the lead speaks up, he
talks sixty-two families into leaving their work for a small tide.  A listener
who makes a list of what has no end yet missed it in one hearing of three, and
in another he asked for the rubbing they gave the lead afterwards.  Whether
the tide came is not left to him.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from app.planning.doubts import Row, chapter_of
from app.planning.schedule import Finale
from app.story.cast import names_of
from app.story.evidence import verify_quote
from app.story.lead_names import lead_of

Question = dict[str, str]

_CLAUSE = re.compile(r"[^，、；;。：:！？\n]+")
# 是谁推的, 谁抽走了那三页; 在谁手里 and 替谁做事 ask for something else.
_WHO_DID = re.compile(r"(?<![在替给向跟和同为对帮])(?:谁|什么人|何人|哪个人)(?!的)")
# He talks somebody into getting out of the way of something: 劝六十二户停工避小潮.
_WARNED = re.compile(r"(?:劝|说服|说动)[^。；]{0,16}?(?<![没不])[避躲]")
# It came or stayed away, early or late.  当场照做, 事后交水痕, 宁白停半日 and 后来 say nothing of the kind.
_CAME = re.compile(r"(?<![后原从本以将])来|(?<![收拿得等])到|[早晚迟]了|比[^，。；]*[早晚]|准[了时]|漫|淹|塌|响|落空|果然|(?<![宁愿可肯])白[忙停等]")
QUOTE, FORETOLD = 40, 2


def _row(items: list[dict[str, Any]], number: int) -> dict[str, Any]:
    return next((item for item in items if int(item["number"]) == number and str(item.get("event", "") or "").strip()), {})


def _about(row: dict[str, Any], key: str, ask: str, why: str, *, here: bool = True) -> Question:
    """A question about what happens in a chapter; ``here`` when the answer has to stand in that very line."""
    code = f"{row['number']}.event"
    asked = {"key": key, "code": code, "quote": str(row["event"]).strip()[:QUOTE], "ask": ask, "why": why}
    return asked | ({"within": code} if here else {})


def awaited(items: list[dict[str, Any]], finale: Finale) -> Question | None:
    """What came of the day everything runs towards, and what made the others give way."""
    row = _row(items, finale.climax)
    return _about(
        row, "awaited",
        f"{finale.date}（{finale.event}）是全书一直在等的那一天：它当场来了没有？来的那一刻在场的人看见了什么，跟主角事先说的是不是一回事？"
        "原来不肯的人，又是当场亲眼看见了什么才改的主意？",
        "只讲大家怎么准备、怎么争、怎么避开，还不算讲完：读者等的是它到来的那一刻，和主角攒了一整本书的本事当场派上用场。"
        "靠别人替他说话、靠一张从前的纸，证明不了眼前的事。“事件”里已经写了的，settled 照抄写到它到来的那半句；没有写，就写进这一章的“事件”",
    ) if row else None


def exposed(items: list[dict[str, Any]], duties: list[dict[str, str]], people: list[str]) -> Question | None:
    """Where the culprit is between the chapter that names him and the next one he appears in."""
    for duty in reversed(duties):
        if duty.get("kind") != "M" or not duty.get("revealed") or not _WHO_DID.search(duty.get("question", "")):
            continue
        name = min((name for name in people if name in duty["truth"]), key=duty["truth"].index, default="")
        told = max((int(item["number"]) for item in items if duty["code"] in item.get("covers", [])), default=0)
        row = _row(items, told)
        later = next((
            int(item["number"]) for item in items if int(item["number"]) > told and name in f"{item.get('scene', '')}{item.get('event', '')}"
        ), 0) if name else 0
        if row and later:
            return _about(
                row, "exposed",
                f"第{told}章说破了“{duty['question']}”，是{name}。到第{later}章{name}再出场，这中间{name}在哪里、手里还有没有权？"
                f"知道了的人为什么没有当场拿{name}、告{name}，{name}自己又为什么没有走、没有先动手？",
                f"谁做的一说破，读者下一句就问：那{name}现在怎么样了。缘由写进说破的那一章，或者后面{name}在场的那一章，半句就够",
                here=False,
            )
    return None


def left_out(items: list[dict[str, Any]], last: int, names: list[str]) -> Question | None:
    """Where the lead is when the book closes, unless the last chapter has him do something."""
    row = _row(items, last)
    if not row or not names or any(clause.strip().startswith(tuple(names)) for clause in _CLAUSE.findall(str(row["event"]))):
        return None
    # The sheet calls him by one of his names, and the question should as well.
    name = max(names, key=lambda item: sum(item in str(other.get("event", "")) for other in items))
    return _about(
        row, "left_out",
        f"全书停在这一章，可是“事件”里没有{name}自己做的事。合上书以前，读者最后看见{name}在哪里、手里在做什么、自己拿定了什么主意？",
        f"读者跟了一整本书的是{name}，别人的去处都讲完了，{name}只在别人嘴里出现。让{name}到场，亲手做一件小事就够，不添新的事端",
    )


def foretold(items: list[dict[str, Any]], day: str = "") -> list[Question]:
    """Whether what he warned of came, for every chapter in which somebody gets out of its way on his word.

    What he foretells for the last fixed ``day`` is asked in the chapter of that
    day, and what he says while a volume closes belongs to the next one.
    """
    found = []
    for item in items[:-1]:
        event = str(item.get("event", "") or "").strip()
        if event and _WARNED.search(f"{event}。{item.get('gain', '')}") and not (day and day in f"{item.get('date', '')}{event}"):
            found.append(_about(
                item, f"foretold {item['number']}",
                "他劝人躲，人也照着做了，这才讲了一半。到了他说的那一刻，那件事到底来了没有，比他说的早还是晚？照着做的人当场躲开了什么，或者白忙了什么？",
                "读者等着看他说得准不准，从前应验过几回不算。当天见分晓的，把来的那一刻和当场的样子写进这一章的“事件”，半句就够；过几天才见分晓的，"
                "写进到了那一天的那一章；后面的章已经写到的，settled 照抄那半句", here=False,
            ) | {"since": str(item["number"])})
    return found[:FORETOLD]


def came(question: Question, said: str, edits: list[dict[str, str]], rows: list[Row]) -> bool:
    """Whether what happens from that chapter on tells that the thing he warned of came or stayed away.

    ``said`` are words the plan has already, ``edits`` lines that have been
    written for it.  In the chapter itself only what follows his warning counts:
    见水痕比官历早 is why they believe him, and it was a week ago.
    """
    since = int(question["since"])
    if any(
        edit["code"].endswith(".event") and chapter_of(edit["code"]) >= since
        and any(_CAME.search(clause) for clause in _CLAUSE.findall(edit["after"]) if clause not in edit["before"]) for edit in edits
    ):
        return True
    for code, _label, text in rows if _CAME.search(said) else []:
        if code.endswith(".event") and chapter_of(code) >= since:
            warned = _WARNED.search(text) if chapter_of(code) == since else None
            if verify_quote(text[warned.end():] if warned else text, said, 0.75)["verified"]:
                return True
    return False


def own_questions(
    project: dict[str, Any], duties: list[dict[str, str]], finale: Finale | None, last: int
) -> Callable[[list[dict[str, Any]]], list[Question]]:
    """What the program asks of this volume; ``last`` is the last chapter of the book, 0 while volumes follow."""
    lead = names_of(lead_of(project))
    people = [
        name for person in project.get("characters", []) or [] if isinstance(person, dict)
        for name in names_of(person) if len(name) > 1 and name not in lead
    ]

    fixed = project.get("planning", {}).get("fixed_dates") or [{}]
    day = str(finale.date if finale else fixed[-1].get("date", "") or "").split("年")[-1]

    def asks(items: list[dict[str, Any]]) -> list[Question]:
        found = [
            awaited(items, finale) if finale else None, exposed(items, duties, people), left_out(items, last, lead) if last else None,
            *foretold(items, day),
        ]
        return [question for question in found if question]

    return asks
