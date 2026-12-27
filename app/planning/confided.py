"""Whoever is told at last what was kept from him takes it up before anything else.

For twenty-three chapters nobody had heard from the lead who he was.  In the
twenty-fourth he says it, to the woman whose people he wants up on the high
ground, and she asks who is going to pay for the lost day.  That was no slip of
the writer: the exchange had been worked out beforehand, what he says was one
card in it among others, and the one who stands in the way is not to accept the
card that should settle it.  Nobody had been asked what she makes of it.

So that is asked first: in which scene somebody says for the first time what he
has kept back, what the other one takes it for, who knows only a world of his
own, the one thing in it he asks about, what is answered in words he has, and
what he does otherwise from that moment on.  A plan is full of people who tell
each other something; whether it had been kept back, and whether it comes out,
is picked from a list for every scene in which somebody speaks up, with the
words of the plan that say so.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.amounts import FIGURE
from app.planning.opening import author_block
from app.planning.scenes import normalize_scenes, scene_beat
from app.story.authority_text import render_settled
from app.story.cast import card_names, person_meant
from app.story.chapter_contract import render_contract
from app.story.chapter_moves import move_kind
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

FIRST_TIME, KNOWN, NEWS, UNSAID = "头一回说破", "早就知道", "报信传话", "没有说出口"
HEART_TO_HEART = "谈心交底"
# Nobody confides more than twice in a chapter, or none of it is the moment the book has waited for.
AT_MOST = 2
WHAT_CHARS, LINE_CHARS = (4, 60), (6, 90)
LINES = ("takes", "asks", "answer", "after")
# Somebody opens his mouth there; whether it is news or a secret is for the model to say.
_SAYS = re.compile(r"[说讲答]|告诉|开口")
_SPEAKS_UP = re.compile(
    r"说(?:出|破|穿|明|清|开|实话|真话)|坦白|交(?:底|代|心)|吐(?:露|出|实)|道(?:出|破)|认(?:下|了|错)|承认|告诉|透露|摊牌|亮明|"
    r"讲(?:给|出|明)|招(?:认|供|了)|托出|松口|开口|不再(?:瞒|隐瞒)|实情|底细|身份"
)
_TEXT = {"type": "string"}
CONFIDED_SCHEMA = object_schema({
    "scenes": {"type": "array", "items": object_schema({
        "scene": {"type": "integer"}, "who": _TEXT, "to": _TEXT, "quote": _TEXT,
        "kind": {"type": "string", "enum": [FIRST_TIME, KNOWN, NEWS, UNSAID]},
    }, ["scene", "kind"])},
    "told": {"type": "array", "items": object_schema({"scene": {"type": "integer"}, "what": _TEXT, **{key: _TEXT for key in LINES}})},
}, ["scenes", "told"])

CONFIDED_SYSTEM = f"""你是长篇小说的场面设计。下面是一章的计划，正文还没有写。有的场里，有人把一直瞒着的一件事头一回当面说给了人听。这样的一下读者等了很久，最怕他说完了，听的人像没听见，接着谈别的。请你先认出来，再替听的人想好他怎么接。
先写 scenes，输入里问到的每一场答一条，说的是这一场里最要紧的那一次开口：
- who 说的人，to 听的人，只写名字；quote 计划里写他说出口的那几个字，逐字照抄；
- kind 从四个里选一个：
  “{FIRST_TIME}”：他自己的来历身份、做过的亏心事、藏着的东西、心里真正的打算，或者他亲眼看见却一直不肯说的事，这一场里头一回当面说给一个不知道的人；
  “{KNOWN}”：听的人已经知道，或者早就拿住了他；
  “{NEWS}”：告诉一个消息、一个数目，转一句话，讲一个道理；
  “{UNSAID}”：话到嘴边没有说，或者瞒过去了。
再写 told，每一场“{FIRST_TIME}”写一条，没有就留空：
- what：说破的是哪一件事，照资料写，30 字以内；
- takes：听的人头一个念头把它当成什么。从他自己过的日子、他懂的事去想；他没见过的，他只会往他见过的上面靠。10 到 40 字；
- asks：他当场追问哪一处：这件事里他最听不懂的，或者和他自己最要紧的那件事碰上了的。问的是这件事本身，不是问谁担责、要什么凭据。写意思，不写台词，10 到 45 字；
- answer：说的人怎么答这一问：只用听的人懂的东西讲，讲得比他想说的短。10 到 45 字；
- after：从这一刻起，听的人待他哪一样和先前不同，要当场看得见：一个动作，一个叫法，给他或者不再给他的一样东西。10 到 40 字。
守住：计划写好的结果不改；资料里没有的人、东西、数目不要添，资料里写定的数目和东西的样子不要动；谁还不知道的事，他不能拿来问；后面的章才揭开的事，碰都不碰。
只输出严格 JSON：{{"scenes":[{{"scene":1,"who":"","to":"","quote":"","kind":"{NEWS}"}}],"told":[{{"scene":1,"what":"","takes":"","asks":"","answer":"","after":""}}]}}"""


def _speaking(plan: dict[str, Any]) -> list[int]:
    """The numbers of the scenes in which somebody speaks up, going by the words of the plan.

    她说这些信是她自己写的: in a chapter that answers a question of the book, or is carried by people opening
    their hearts to each other, it takes no more than that he says something.
    """
    if plan.get("debate"):
        return []
    answers = (
        plan.get("chapter_type") == "revelation" or move_kind(plan.get("means_kind")) == HEART_TO_HEART
        or any("payoff" in str(action) for action in plan.get("thread_actions") or [])
    )
    said = _SAYS if answers else _SPEAKS_UP
    return [
        number for number, scene in enumerate(normalize_scenes(plan.get("scenes")), start=1)
        if said.search("；".join(scene[key] for key in ("choice", "outcome", "tells")))
    ]


def _line(value: Any) -> str:
    return str(value or "").strip().strip("“”").rstrip("。；; ")


async def settle_confidences(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> dict[str, Any]:
    """The plan with ``confided``: ``[{"scene", "who", "to", "what", "takes", "asks", "answer", "after"}]``.

    Without it the scene is written as the plan has it.
    """
    numbers = _speaking(plan)
    if not numbers:
        return {**plan, "confided": []}
    scenes, names = normalize_scenes(plan.get("scenes")), card_names(project)
    listed = "\n".join(f"第 {number} 场：{scene_beat(scene)}" for number, scene in enumerate(scenes, start=1))
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    user = "\n\n".join(part for part in (
        author_block(project, author, 3000, 600),
        render_settled(project, listed, index, scale=0.6),
        f"【第{index + 1}章的合同】\n{render_contract({**project['chapters'][index], 'plan': plan})}",
        f"【这一章的场次】\n{listed}",
        f"【要答的】第 {'、'.join(map(str, numbers))} 场",
    ) if part)
    held: list[dict[str, Any]] = []

    def validate(result: dict[str, Any]) -> None:
        spoken = {row.get("scene"): row for row in result.get("scenes") or [] if isinstance(row, dict) and row.get("scene") in numbers}
        faults = [f"第 {number} 场没有答" for number in numbers if number not in spoken]
        told = {row.get("scene"): row for row in result.get("told") or [] if isinstance(row, dict)}
        rows = []
        for number, row in spoken.items():
            if row.get("kind") != FIRST_TIME:
                continue
            who, to = (person_meant(names, _line(row.get(key))) for key in ("who", "to"))
            if who == to or {who, to} - set(names.values()) or not verify_quote(scene_beat(scenes[number - 1]), row.get("quote"))["verified"]:
                continue  # nobody of the book says it there, whatever has been picked
            lines = {key: _line((told.get(number) or {}).get(key)) for key in ("what", *LINES)}
            short = [key for key, (least, most) in {"what": WHAT_CHARS, **dict.fromkeys(LINES, LINE_CHARS)}.items() if not least <= len(lines[key]) <= most]
            figure = next((found for found in FIGURE.findall("，".join(lines.values())) if found not in user), "")
            if short:
                faults.append(f"第 {number} 场的 {'、'.join(short)} 没有写，或者长短不合")
            elif figure:
                faults.append(f"第 {number} 场里的“{figure}”资料里没有，数目不要自己添")
            else:
                rows.append({"scene": number, "who": who, "to": to, **lines})
        held[:] = rows[:AT_MOST]
        if faults:
            raise ValueError("；".join(faults[:6]))

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": CONFIDED_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.6, max_tokens=1400, timeout_seconds=200, workload="planning",
            schema=CONFIDED_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception:  # noqa: BLE001 - what holds of the answer is better than nothing, and nothing is the plan as it was
        pass
    return {**plan, "confided": list(held)}


def confided_in(plan: dict[str, Any], number: int) -> dict[str, Any]:
    """What somebody says there for the first time, and how it is taken; empty for most scenes."""
    rows = plan.get("confided") if isinstance(plan.get("confided"), list) else []
    return next((row for row in rows if isinstance(row, dict) and row.get("scene") == number and row.get("asks")), {})


def course_of(row: dict[str, Any], obstacle: str, pov: str) -> tuple[str, ...]:
    """The six moves of a scene in which it comes out, the odd ones his who stands in the way."""
    who, to = row["who"], row["to"]
    held_by_hearer = to in obstacle if (to in obstacle) != (who in obstacle) else who == pov
    begun = (
        "拦的人拿计划里“受阻”写的那一样拦住他",
        "他拿面上说得过去的理由应付，不管用",
    )
    if held_by_hearer:
        return (
            *begun,
            f"拦的人加码：换一样凭的，逼到{who}一直绕开的那一处",
            f"{who}把瞒着的事说出了口（{row['what']}），只说最短的一两句，计划里的“结果”就是靠它来的；在场还有听不得的人，写明他怎么只让{to}一个人听见",
            f"{to}先接这件事本身，不许当没听见、转去谈别的：头一个念头是{row['takes']}，追问的是{row['asks']}。这一手最难接",
            f"{who}答这一问：{row['answer']}；计划里“代价”写的那一样也在这时候丢掉",
        )
    return (
        *begun,
        "拦的人加码：换一样凭的，或者不说话先动手",
        "他拿出真正管用的那一样，拦的人守不住了",
        f"{who}把一直瞒着的事说出了口（{row['what']}），说得最短，不是服了，是再瞒不下去",
        f"{to}先接这件事本身，不转去谈别的：头一个念头是{row['takes']}，追问的是{row['asks']}；{who}答：{row['answer']}",
    )


def confided_note(plan: dict[str, Any], number: int) -> str:
    """For the writer of the scene in which it comes out."""
    row = confided_in(plan, number)
    if not row:
        return ""
    who, to = row["who"], row["to"]
    return (
        f"这一场里{who}把一直瞒着的一件事头一回说给了{to}：{row['what']}。这是读者等了很久的一下，给它留够地方。\n"
        f"- {who}说得短，说完停住，不接着讲道理；\n"
        f"- {to}先接这件事本身，再谈别的。头一个念头：{row['takes']}；追问的：{row['asks']}；\n"
        f"- {who}答：{row['answer']}；\n"
        f"- 从这一刻起{to}待{who}有一样和先前不同：{row['after']}。\n"
        "这里写的是意思，话由你来写，不照抄；写成话、停顿和动作，旁白不解释他们心里怎么想。"
    )


def own_part(plan: dict[str, Any], names: list[str]) -> list[str]:
    """What one person says or asks when it comes out, for his rehearsal."""
    lines = []
    for row in plan.get("confided") or []:
        if not isinstance(row, dict) or not row.get("asks"):
            continue
        if any(name and name in str(row.get("who", "")) for name in names):
            lines.append(f"把一直瞒着的事说给{row['to']}：{row['what']}，只说一两句；对方追问，你答：{row['answer']}")
        elif any(name and name in str(row.get("to", "")) for name in names):
            lines.append(f"头一回听{row['who']}说：{row['what']}。你头一个念头：{row['takes']}；你追问：{row['asks']}")
    return lines
