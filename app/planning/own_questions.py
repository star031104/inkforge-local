"""What the program itself asks of a volume, whatever else its listener finds.

Three holes no reader of a sheet has minded, all of them where a reader of the
book looks first.  On the day of the great tide everybody was warned, persuaded
by a page four years old and led away from the dyke, and no line said that the
tide came.  The man who had pushed the lead was named before witnesses and gave
orders two days later.  The last chapter told what became of the creditor, the
watchman and the boy, and the man the whole book is about was a name on a list
of debts.

A fourth one the readings make themselves.  Each of them ties one more thread
to the chapter where it fits, and in the end one chapter had a borrowed clock,
a ditch, a half tally, a boy on the stairs, a visitor and an old man's nod.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from app.planning.schedule import Finale
from app.story.cast import names_of
from app.story.lead_names import lead_of

Question = dict[str, str]

_CLAUSE = re.compile(r"[^，、；;。：:！？\n]+")
# 是谁推的, 谁抽走了那三页; 在谁手里 and 替谁做事 ask for something else.
_WHO_DID = re.compile(r"(?<![在替给向跟和同为对帮])(?:谁|什么人|何人|哪个人)(?!的)")
QUOTE = 40
# A chapter of three thousand characters plays two or three things out; a line this long names twice as many.
CROWDED, ROOMY, MOST_CROWDED = 200, 140, 2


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


def crowded(items: list[dict[str, Any]]) -> list[Question]:
    """Chapters that are to tell more than a chapter holds; the fullest first.

    ``anew`` names the line that comes back shorter, whatever it was: nothing
    of it is to be saved as the rest of a line of which a piece was rewritten.
    """
    full = sorted((item for item in items if len(str(item.get("event", "") or "")) > CROWDED), key=lambda item: -len(str(item["event"])))
    return [
        _about(
            row, f"crowded.{row['number']}",
            f"第{row['number']}章这一行排了一长串事，一章的篇幅哪一件都演不开。非当场演出来不可的是哪两三件？别的哪几件挪到前后哪一章，哪几件去掉了后面也照样讲得通？",
            "一章里件件一两句带过，读者什么也记不住。这一条不受“原来写的别的事一件也不少”的限制：rewrite 只留要当场演的两三件和这一章必须写成的那件事，"
            f"整行缩到{ROOMY}字以内；后面还用得着的，挪进前后哪一章的行里，写半句",
        ) | {"anew": f"{row['number']}.event"} for row in full[:MOST_CROWDED]
    ]


def own_questions(
    project: dict[str, Any], duties: list[dict[str, str]], finale: Finale | None, last: int
) -> Callable[[list[dict[str, Any]]], list[Question]]:
    """What the program asks of this volume; ``last`` is the last chapter of the book, 0 while volumes follow."""
    lead = names_of(lead_of(project))
    people = [
        name for person in project.get("characters", []) or [] if isinstance(person, dict)
        for name in names_of(person) if len(name) > 1 and name not in lead
    ]

    def asks(items: list[dict[str, Any]]) -> list[Question]:
        found = [awaited(items, finale) if finale else None, exposed(items, duties, people), left_out(items, last, lead) if last else None]
        return [*(question for question in found if question), *crowded(items)]

    return asks
