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

Asked only which thing he finds out, the model found one in every chapter that
is called a revelation: that the files stay shut for now, or a suspicion that
belongs to a chapter five weeks on.  So nothing is asked where no question of
the book is answered; the model says first how he comes to know what this
chapter has to tell the reader, and only what he has seen for himself goes on;
and the words are to be found in just those lines.  What he does then is copied
from the plan: left to itself it had him ask the inspector to his face.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.amounts import figures
from app.planning.opening import author_block
from app.planning.reveals import last_chapter, split_answers
from app.planning.scenes import normalize_scenes, scene_beat
from app.planning.validation import _chinese_bigrams
from app.story.authority_text import render_settled
from app.story.cast import card_names, names_of, person_meant
from app.story.chapter_contract import render_contract
from app.story.epistemics import gives_away, kept_past
from app.story.evidence import verify_quote
from app.story.lead_names import seen_by

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

ANSWER_CHARS, KEY_CHARS, STEP_CHARS = (4, 60), (1, 16), (4, 90)
STEPS = ("guess", "first", "last", "shows", "hides", "after")
NOBODY_TO_HIDE_FROM = "没有"
SEEN_HIMSELF, SUSPECTS, STOPPED, HEARD_OF_IT, NOT_YET = "自己查实", "只起疑心", "没有查成", "听人说的", "他还不知道"
# So much of a step is in the one before it: he does the same thing twice, and the second time it is no news.
SAME_AGAIN = 0.6
# He is to see it himself: 书吏念出收存人三字 is somebody else's line.
_SAYS_IT = re.compile(r"(?:念|报|说|喊|叫|讲|道|告诉|点)(?:出|破|给|明|了|道|他|她|是|：|“)")
# 指腹摸到收存人三字: ink on paper is seen; what is cut into a thing can be felt.
_FELT, _CUT = re.compile(r"[摸触]"), re.compile(r"[刻凿凸凹铸烙]")
_CLAUSE = re.compile(r"[^，。；：、]+")
_SEVERAL = re.compile(r"[、，,；;和与及]")
_MARKS = re.compile(r"[“”「」『』\"']")
# 空白角撕到一半: he has only just read the name; what he does about it comes after.
_DEED = re.compile(r"[撕扯砸摔烧剪割]|(?:交|递|塞|推)[给到进]")
# What any man does in any book when he learns something.
_WORN = re.compile(r"瞳孔|心跳|心头一[震紧沉跳]|倒吸|凉气|[愣怔]住|脑[中子海]|呼吸一[滞窒]|如遭|浑身一[震僵颤]|后背[发一]")
_TEXT = {"type": "string"}
FOUND_SCHEMA = object_schema({"found": object_schema({
    "how": {"type": "string", "enum": [SEEN_HIMSELF, SUSPECTS, STOPPED, HEARD_OF_IT, NOT_YET]}, "scene": {"type": "integer"},
    "who": _TEXT, "answer": _TEXT, "key": _TEXT, **{key: _TEXT for key in STEPS},
}, ["how"])}, ["found"])

FOUND_SYSTEM = f"""你是长篇小说的场面设计。下面是一章的计划，正文还没有写。“这一章要让读者明白的”写着读者等了很久的一件事。要是我们跟着看的那个人自己把它查实了，这样的一下最怕写成念清单：东西一摆出来，答案跟着就报出来，谁也没有停一停。请你把它一步一步揭开的次序排好。
先写 how：那件事，他在这一章的计划里是怎样知道的。
- {SEEN_HIMSELF}：他自己看见、对上了，从此断定；
- {SUSPECTS}：他心里疑到了，还没有凭据；
- {STOPPED}：他碰了壁，只知道接下去要办什么；
- {HEARD_OF_IT}：别人开口告诉他的；
- {NOT_YET}：到章末他还不知道，或者只有读者看得出来。
不是“{SEEN_HIMSELF}”，别的都留空。是“{SEEN_HIMSELF}”，接着写：
- scene 在第几场；who 只写他的名字；answer 他弄明白的是哪一件，照计划写，30 字以内；key 这个答案落在哪几个字上（一个名字、一个数、一样东西），从“这一章要让读者明白的”里照抄连着的几个字，越短越好，不带引号；
- guess：在这以前他当是怎样。照资料里他已经知道的写：猜错了的，只敢疑心、说不准的，或者根本没有往那上头想的。10 到 40 字；
- first：他先看到的是哪一样，对上了一半，要紧的那一点还没有露出来；这里不能出现 key。10 到 45 字；
- last：接着是哪一下让他落到 key 上：他自己看见的、认出来的，把 key 写进来。first 里做过的不再做一遍；别人念给他听、替他报出来都不算；写在纸上的字是看见的，摸不出来。10 到 45 字；
- shows：认出来的那一刻，旁人看得见他身上是什么样：手停在哪里，正做着的哪一件没有做完，话说到哪里没有接下去。用这一场里他手边的东西、他身上已经有的伤和习惯写，不写到处都能用的那几样；after 那一件这时还没有动手。8 到 40 字；
- hides：在场的谁不能看出他认出来了，只写名字。都可以知道，写“{NOBODY_TO_HIDE_FROM}”；
- after：弄明白以后他当场做的那一件，从计划的这一场里照抄写他做的那几个字，不另编一件。4 到 40 字。
守住：计划写好的结果不改；资料里没有的人、东西、数目不要添；谁还不知道的事，他不能拿来用；后面的章才揭开的事，碰都不碰。
只输出严格 JSON：{{"found":{{"how":"","scene":1,"who":"","answer":"","key":"","guess":"","first":"","last":"","shows":"","hides":"","after":""}}}}"""


def _questions(project: dict[str, Any], index: int) -> list[str]:
    """The questions of the book that this chapter answers."""
    answers = project.get("planning", {}).get("master", {}).get("mystery_answers", [])
    total = max(last_chapter(project, index + 1), len(project["chapters"]), int(project.get("narrative", {}).get("target_chapters", 0) or 0))
    return [str(item["question"]) for item in split_answers(answers, index + 1, index + 1, total)[0]]


def _paid(plan: dict[str, Any]) -> list[str]:
    return [str(action) for action in plan.get("thread_actions") or [] if "payoff" in str(action)]


def _line(value: Any) -> str:
    return str(value or "").strip().strip("“”").rstrip("。；; ")


def _to_tell(plan: dict[str, Any], lesson: str) -> str:
    """What this chapter is to make clear, as the route has it; without a route, what the plan answers and where it is going."""
    return "\n".join([line for line in (lesson.strip(), *_paid(plan)) if line] or [str(plan.get(key, "") or "") for key in ("goal", "turning_point")])


def _faults(row: dict[str, Any], others: list[str], to_tell: str) -> list[str]:
    """What the order cannot have: the answer too early, out of another mouth, or not what the chapter has to tell."""
    key, faults = row["key"], []
    short = [name for name in ("guess", "first", "last") if not STEP_CHARS[0] <= len(row[name]) <= STEP_CHARS[1]]
    if short:
        faults.append(f"{'、'.join(short)} 没有写，或者长短不合")
    if _MARKS.search(key) or key not in to_tell:
        faults.append(f"key“{key}”不是【这一章要让读者明白的】里连着的几个字：从那几行里抄一处，不带引号")
    if key in row["first"]:
        faults.append(f"first 里已经有“{key}”：先看到的那一样还不能露出它，换成只对上一半的")
    if key not in row["last"]:
        faults.append(f"last 里没有“{key}”：写他自己怎样落到这几个字上")
    elif (said := _SAYS_IT.search(row["last"])) and any(name in row["last"][:said.start()] for name in others):
        faults.append(f"last 是别人“{said[0]}”的：换成{row['who']}自己看见、认出来的那一下")
    return faults


def _blemishes(row: dict[str, Any], beat: str) -> tuple[list[str], dict[str, str]]:
    """What is asked for once more, and what is left out when it comes back no better: the order is worth having without it."""
    faults, without = [], {}
    if any("字" in clause and _FELT.search(clause) and not _CUT.search(clause) for clause in _CLAUSE.findall(row["last"])):
        faults.append("last 里的字是写在纸上的，摸不出来：写他怎样看见")
    did, does = _chinese_bigrams(row["first"]), _chinese_bigrams(row["last"])
    if len(did & does) > SAME_AGAIN * len(does):
        faults.append("last 把 first 又做了一遍：first 停在对上一半的地方，last 接着往下走")
    worn, deed = _WORN.search(row["shows"]), _DEED.search(row["shows"])
    if deed and deed[0] in row["first"] + row["last"]:
        deed = None
    if worn or deed or not STEP_CHARS[0] <= len(row["shows"]) <= STEP_CHARS[1]:
        without["shows"] = ""
        faults.append(
            f"shows 里的“{worn[0]}”哪本书里都有：写他手上、眼前这一场才有的" if worn
            else f"shows 里的“{deed[0]}”是认出来以后才做的：这一刻只写他停下来的样子" if deed else "shows 没有写，或者长短不合"
        )
    if not verify_quote(beat, row["after"])["verified"]:
        without["after"] = ""
        faults.append(f"after“{row['after'][:24]}”计划的这一场里没有：从他的“选择”和“结果”里照抄几个字")
    return faults, without


async def settle_findings(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion, lesson: str = "") -> dict[str, Any]:
    """The plan with ``found``: ``{"scene", "who", "answer", "key", "guess", "first", "last", "shows", "hides", "after"}`` or ``{}``.

    ``lesson`` is what the route has the reader learn in this chapter.  Only for the one through whose eyes we look, and
    not where somebody tells it him or he tells something of his own.
    """
    scenes, names = normalize_scenes(plan.get("scenes")), card_names(project)
    told = [row for row in plan.get("confided") or [] if isinstance(row, dict)]
    questions = _questions(project, index)
    if plan.get("debate") or not scenes or not (questions or _paid(plan)) or any(row.get("lead") and row.get("own", True) for row in told):
        return {**plan, "found": {}}
    listed = "\n".join(f"第 {number} 场：{scene_beat(scene)}" for number, scene in enumerate(scenes, start=1))
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    contract = render_contract({**project["chapters"][index], "plan": plan})
    pov, to_tell = seen_by(project, plan, names), _to_tell(plan, lesson)
    user = "\n\n".join(part for part in (
        author_block(project, author, 3000, 600, number=index + 1), render_settled(project, listed, index),
        f"【第{index + 1}章的合同】\n{contract}", f"【这一章的场次】\n{listed}", f"【我们跟着谁看】{pov}" if pov else "",
        f"【读者一直等着的问题】\n{chr(10).join(questions)}" if questions else "", f"【这一章要让读者明白的】\n{to_tell}",
    ) if part)
    unknown = {names_of(card)[0]: kept_past(card, index + 1) for card in project.get("characters") or [] if isinstance(card, dict) and names_of(card)}
    held: dict[str, Any] = {}
    asked_again: list[str] = []

    def there(person: str, beat: str) -> bool:
        return person in beat or any(alias in beat.casefold() for alias, name in names.items() if name == person and len(alias) > 1)

    def validate(result: dict[str, Any]) -> None:
        given = result.get("found") if isinstance(result.get("found"), dict) else {}
        number, who = given.get("scene"), person_meant(names, _line(given.get("who")))
        if given.get("how") != SEEN_HIMSELF or number not in range(1, len(scenes) + 1) or who != pov or any(row.get("scene") == number and row.get("to") == who for row in told):
            held.clear()
            return  # nobody finds it, somebody else does, or he is told
        beat = scene_beat(scenes[number - 1])
        row = {"scene": number, "who": who, **{key: _line(given.get(key)) for key in ("answer", "key", *STEPS)}}
        # Names only: how he hides it the plan says, or nobody does.
        row["hides"] = "、".join(dict.fromkeys(
            person for part in _SEVERAL.split(row["hides"]) if (person := person_meant(names, part.strip())) and person != who and there(person, beat)
        ))
        if not ANSWER_CHARS[0] <= len(row["answer"]) <= ANSWER_CHARS[1] or not KEY_CHARS[0] <= len(row["key"]) <= KEY_CHARS[1]:
            raise ValueError("answer 或者 key 没有写，或者长短不合")
        others = [alias for alias, name in names.items() if name != who and len(alias) > 1 and alias != row["key"]]
        faults = _faults(row, others, to_tell)
        if figure := next((found for found in figures("，".join(row[key] for key in STEPS)) if found not in user), ""):
            faults.append(f"“{figure}”资料里没有，数目不要自己添")
        if early := gives_away("，".join(row[key] for key in ("answer", "last", "after")), unknown.get(who, [])):
            faults.append(f"{who}还不知道“{early}”，后面的章才揭开，这里碰都不碰")
        blemishes, without = _blemishes(row, beat)
        if not faults:
            held.clear()
            held.update(row | without)
        if faults or blemishes and not asked_again:
            asked_again.append(row["key"])
            raise ValueError("；".join([*faults, *blemishes][:5]))

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": FOUND_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.6, max_tokens=900, timeout_seconds=200, workload="planning", schema=FOUND_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception:  # noqa: BLE001 - what was good enough is kept; without it the scene is written as planned
        pass
    return {**plan, "found": dict(held)}


def found_in(plan: dict[str, Any], number: int) -> dict[str, Any]:
    """What somebody finds out in that scene; empty for most."""
    row = plan.get("found") if isinstance(plan.get("found"), dict) else {}
    return row if row.get("scene") == number and row.get("key") and row.get("last") else {}


def found_line(plan: dict[str, Any], number: int) -> str:
    """The order it comes out in, for whoever works out the exchange around it."""
    row = found_in(plan, number)
    return "" if not row else (
        f"【第 {number} 场里要揭开的】{row['who']}自己弄明白：{row['answer']}。先是{row['first']}；接着{row['last']}。"
        f"认出“{row['key']}”的那一下单独占{row['who']}的一手，那一手里不做别的：先看到的归前面的手，撕、抢、交出去这样的动作归后面的手。"
        f"在那以前谁也不说出“{row['key']}”，要提到就换别的叫法；也不由别人替他报出来"
    )


def found_note(plan: dict[str, Any], number: int) -> str:
    """For the writer of the scene in which it comes out."""
    row = found_in(plan, number)
    if not row:
        return ""
    who, shows = row["who"], f"{row['shows']}。" if row.get("shows") else ""
    return (
        f"这一场里{who}自己弄明白了一件读者等了很久的事：{row['answer']}。给它留够地方，照这个次序写：\n"
        f"- 在这以前他当是：{row['guess']}。不必说出来，从他先去看哪里看得出就行；\n"
        f"- 先看到的：{row['first']}。要紧的那几个字这时还没有露出来，写他接着往下对。在这以前，这一场里不出现“{row['key']}”，要提到就换别的叫法；\n"
        f"- 接着：{row['last']}。“{row['key']}”由他自己看见，不由旁人替他报，旁白也不先说；\n"
        f"- 认出来的那一刻停一停：{shows}只写看得见的，旁白不解释他心里怎么想，这时候旁人先不出声；\n"
        + (f"- {row['hides']}不能看出他认出了什么；\n" if row.get("hides") else "")
        + "- 然后旁人的话和动作才跟上来。" + (f"他接着做的：{row['after']}。" if row.get("after") else "") + "\n"
        "这里写的是意思，话和动作由你来写，不照抄。"
    )
