"""What somebody finds out himself comes one step after the other, and stops him when it is there.

Since the first chapter the book had asked who has the other half of the plate.
In the twenty-fifth the lead lays his half on the drawing, it fits, and the
answer follows like one more entry of the register: 收存人三字：韩敬斋。  The
clerk shouts about the torn corner, the slip changes hands, and nobody on the
page, the lead included, has noticed who it was.  The plan did say 从疑心转为认定,
in the line for his mood; it has no place for how that comes about.

What one person tells another is worked out in ``confided``.  This is for what
is seen, read and fitted together: what he had thought until then, what he sees
first and what still is missing in it, what the name comes with at last, what
that does to his hands, and from whom he has to hide it.  The program looks
after the order: the words the answer hangs on stand in the last step and not in
the first, and nobody else says them for him.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.amounts import figures
from app.planning.opening import author_block
from app.planning.scenes import normalize_scenes, scene_beat
from app.story.authority_text import render_settled
from app.story.cast import card_names, names_of, person_meant
from app.story.chapter_contract import render_contract
from app.story.epistemics import gives_away, kept_past
from app.story.lead_names import seen_by

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

ANSWER_CHARS, KEY_CHARS, STEP_CHARS = (4, 60), (1, 16), (4, 90)
STEPS = ("guess", "first", "last", "shows", "hides", "after")
NOBODY_TO_HIDE_FROM = "没有"
# He is to see it himself: 书吏念出收存人三字 is somebody else's line.
_SAYS_IT = re.compile(r"(?:念|报|说|喊|叫|讲|道|告诉|点)(?:出|破|给|明|了|道|他|她|是|：|“)")
# What any man does in any book when he learns something.
_WORN = re.compile(r"瞳孔|心跳|心头一[震紧沉跳]|倒吸|凉气|[愣怔]住|脑[中子海]|呼吸一[滞窒]|如遭|浑身一[震僵颤]|后背[发一]")
_TEXT = {"type": "string"}
FOUND_SCHEMA = object_schema({"found": object_schema(
    {"scene": {"type": "integer"}, "who": _TEXT, "answer": _TEXT, "key": _TEXT, **{key: _TEXT for key in STEPS}}, ["scene"],
)}, ["found"])

FOUND_SYSTEM = f"""你是长篇小说的场面设计。下面是一章的计划，正文还没有写。这一章里有人要自己弄明白一件读者等了很久的事：看到、摸到、对上了一样东西，不是别人当面说破的。这样的一下最怕写成念清单：东西一摆出来，答案跟着就报出来，谁也没有停一停。请你把它一步一步揭开的次序排好。
只写一条 found。这一章里没有人自己弄明白这样一件事，或者那件事是别人开口告诉他的，scene 写 0，别的留空：
- scene 在第几场；who 自己弄明白的那个人，只写名字；answer 弄明白的是哪一件，照计划写，30 字以内；key 这个答案落在哪几个字上（一个名字、一个数、一样东西），照计划抄，越短越好；
- guess：在这以前他当是怎样。照资料里他已经知道的写：猜错了的，只敢疑心、说不准的，或者根本没有往那上头想的。10 到 40 字；
- first：他先看到、摸到的是哪一样，对上了一半，要紧的那一点还没有露出来；这里不能出现 key。10 到 45 字；
- last：末了是哪一下让他落到 key 上：他自己看见的、认出来的，把 key 写进来。别人念给他听、替他报出来都不算。10 到 45 字；
- shows：认出来的那一刻，旁人看得见他身上是什么样：手停在哪里，正做着的哪一件没有做完，话说到哪里没有接下去。用这一场里他手边的东西、他身上已经有的伤和习惯写，不写到处都能用的那几样。8 到 40 字；
- hides：在场的谁不能看出他认出来了，他拿什么遮过去。在场的都可以知道，写“{NOBODY_TO_HIDE_FROM}”。40 字以内；
- after：弄明白以后，他当场做了哪一件先前不会做的事，照计划里这一场的选择和代价写。8 到 40 字。
守住：计划写好的结果不改；资料里没有的人、东西、数目不要添；谁还不知道的事，他不能拿来用；后面的章才揭开的事，碰都不碰。
只输出严格 JSON：{{"found":{{"scene":1,"who":"","answer":"","key":"","guess":"","first":"","last":"","shows":"","hides":"","after":""}}}}"""


def _answers_a_question(plan: dict[str, Any]) -> bool:
    return plan.get("chapter_type") == "revelation" or any("payoff" in str(action) for action in plan.get("thread_actions") or [])


def _line(value: Any) -> str:
    return str(value or "").strip().strip("“”").rstrip("。；; ")


def _faults(row: dict[str, Any], others: list[str], plan_text: str) -> list[str]:
    """What is wrong with the order: the answer too early, out of another mouth, or not in the plan at all."""
    key, faults = row["key"], []
    short = [name for name in ("guess", "first", "last", "shows", "after") if not STEP_CHARS[0] <= len(row[name]) <= STEP_CHARS[1]]
    if short:
        faults.append(f"{'、'.join(short)} 没有写，或者长短不合")
    if key not in plan_text:
        faults.append(f"key“{key}”计划里没有，照计划抄")
    if key in row["first"]:
        faults.append(f"first 里已经有“{key}”：先看到的那一样还不能露出它，换成只对上一半的")
    if key not in row["last"]:
        faults.append(f"last 里没有“{key}”：写他自己怎样落到这几个字上")
    elif (said := _SAYS_IT.search(row["last"])) and any(name in row["last"][:said.start()] for name in others):
        faults.append(f"last 是别人“{said[0]}”的：换成{row['who']}自己看见、认出来的那一下")
    if worn := _WORN.search(row["shows"]):
        faults.append(f"shows 里的“{worn[0]}”哪本书里都有：写他手上、眼前这一场才有的")
    return faults


async def settle_findings(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> dict[str, Any]:
    """The plan with ``found``: ``{"scene", "who", "answer", "key", "guess", "first", "last", "shows", "hides", "after"}`` or ``{}``.

    Only for the one through whose eyes we look, and not where somebody tells it him or he tells it himself.
    """
    scenes, names = normalize_scenes(plan.get("scenes")), card_names(project)
    told = [row for row in plan.get("confided") or [] if isinstance(row, dict)]
    if plan.get("debate") or not scenes or not _answers_a_question(plan) or any(row.get("lead") and row.get("own", True) for row in told):
        return {**plan, "found": {}}
    listed = "\n".join(f"第 {number} 场：{scene_beat(scene)}" for number, scene in enumerate(scenes, start=1))
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    contract = render_contract({**project["chapters"][index], "plan": plan})
    pov = seen_by(project, plan, names)
    user = "\n\n".join(part for part in (
        author_block(project, author, 3000, 600), render_settled(project, listed, index),
        f"【第{index + 1}章的合同】\n{contract}", f"【这一章的场次】\n{listed}", f"【我们跟着谁看】{pov}" if pov else "",
    ) if part)
    unknown = {names_of(card)[0]: kept_past(card, index + 1) for card in project.get("characters") or [] if isinstance(card, dict) and names_of(card)}
    held: dict[str, Any] = {}

    def validate(result: dict[str, Any]) -> None:
        given = result.get("found") if isinstance(result.get("found"), dict) else {}
        number, who = given.get("scene"), person_meant(names, _line(given.get("who")))
        held.clear()
        if number not in range(1, len(scenes) + 1) or who != pov or any(row.get("scene") == number and row.get("to") == who for row in told):
            return  # nobody finds it, somebody else does, or he is told
        row = {"scene": number, "who": who, **{key: _line(given.get(key)) for key in ("answer", "key", *STEPS)}}
        row["hides"] = "" if row["hides"].startswith(NOBODY_TO_HIDE_FROM) else row["hides"]
        if not ANSWER_CHARS[0] <= len(row["answer"]) <= ANSWER_CHARS[1] or not KEY_CHARS[0] <= len(row["key"]) <= KEY_CHARS[1]:
            raise ValueError("answer 或者 key 没有写，或者长短不合")
        others = [alias for alias, name in names.items() if name != who and len(alias) > 1 and alias != row["key"]]
        faults = _faults(row, others, f"{listed}\n{contract}")
        if figure := next((found for found in figures("，".join(row[key] for key in STEPS)) if found not in user), ""):
            faults.append(f"“{figure}”资料里没有，数目不要自己添")
        if early := gives_away("，".join(row[key] for key in ("answer", "last", "after")), unknown.get(who, [])):
            faults.append(f"{who}还不知道“{early}”，后面的章才揭开，这里碰都不碰")
        if faults:
            raise ValueError("；".join(faults[:5]))
        held.update(row)

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": FOUND_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.6, max_tokens=900, timeout_seconds=200, workload="planning", schema=FOUND_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception:  # noqa: BLE001 - without it the scene is written as planned
        held.clear()
    return {**plan, "found": dict(held)}


def found_in(plan: dict[str, Any], number: int) -> dict[str, Any]:
    """What somebody finds out in that scene; empty for most."""
    row = plan.get("found") if isinstance(plan.get("found"), dict) else {}
    return row if row.get("scene") == number and row.get("key") and row.get("last") else {}


def found_line(plan: dict[str, Any], number: int) -> str:
    """The order it comes out in, for whoever works out the exchange around it."""
    row = found_in(plan, number)
    return "" if not row else (
        f"【第 {number} 场里要揭开的】{row['who']}自己弄明白：{row['answer']}。先是{row['first']}；末了{row['last']}；认出来的那一刻{row['shows']}。"
        f"排在哪一手由你定，这个次序不改；在那以前谁也不说出“{row['key']}”，也不由别人替他报"
    )


def found_note(plan: dict[str, Any], number: int) -> str:
    """For the writer of the scene in which it comes out."""
    row = found_in(plan, number)
    if not row:
        return ""
    who = row["who"]
    return (
        f"这一场里{who}自己弄明白了一件读者等了很久的事：{row['answer']}。给它留够地方，照这个次序写：\n"
        f"- 在这以前他当是：{row['guess']}。不必说出来，从他先去看哪里看得出就行；\n"
        f"- 先看到的：{row['first']}。要紧的那几个字这时还没有露出来，写他接着往下对；\n"
        f"- 末了：{row['last']}。“{row['key']}”由他自己看见，不由旁人替他报，旁白也不先说；\n"
        f"- 认出来的那一刻停一停：{row['shows']}。只写看得见的，旁白不解释他心里怎么想，这时候旁人先不出声；\n"
        + (f"- 有人不能看出来：{row['hides']}；\n" if row.get("hides") else "")
        + f"- 然后旁人的话和动作才跟上来。他接着做的：{row['after']}。\n"
        "这里写的是意思，话和动作由你来写，不照抄。"
    )
