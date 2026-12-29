"""One chapter contract shared by the planner, the writer and the critics.

The writer used to read the plan while the critics read the raw route, so a
chapter could follow its instructions and still fail.  Both now read the same
numbered items; the critics answer for every task (C1, C2 …) and for every
fact that may not be written wrong (F1, F2 …).
"""
from __future__ import annotations

import re
from typing import Any

from app.story.evidence import verify_quote
from app.story.memory import normalize_thread_status
from app.story.own_plan import wish_lines
from app.story.taken_out import KEPT, speaks_of

CORE_KEYS = ("goal", "conflict", "turning_point", "ending_hook")
# What a task says beside itself when part of it was taken out of the chapter on request.
LET_GO = "（里面有一处已经照要求删去，见“删去的”那几行：那一处没写到不算缺失，不要补）"
STATUS_LABELS = {"done": "完成", "partial": "部分完成", "missing": "未完成"}
# What is missing is named in the words of the task, near enough.
LACKS = 0.8
# What the chapter is there for.  When it is missing it is no matter of a sentence put in somewhere.
STEP_BY_STEP = "一步一步写出来"
WHAT_IT_IS_FOR = ("目标", "转折", STEP_BY_STEP)
AT_LENGTH = "这是这一章的大事：缺的写成一小段，看得见谁在做、在场最要紧的那一个怎样应他，不用一句话交代"
# So many steps of what somebody goes on doing in the main scene are named in the contract.
MOST_STEPS = 5
# What the checks of a plan noted on it; a line they have corrected still stands there as it was.
# What he wrote into 这次想怎么写 went to whoever planned the chapter, and to nobody after him.
HIS_WISH = "作者交代"
PLAN_NOTES = ("review", "warnings", "fallback", "reminders", "known_before", "told_by", "stands", "weighed", "pleas", "answer_scene", "by_author")
# Checked one by one: a fact among twenty lines of plan is easily read over.
FACT_KEYS = {
    "grounds": "全书的底，写到时不能反过来（没写到不算缺失）",
    "keep": "必须保持的事实",
    "facts": "不能写错的时间、数字和物品归属",
    "things": "这一章里写着字的几样东西，各是各的，写到时要让人分得清是哪一样（没写到不算缺失）",
    "figures": "这一章要新写出来的数目（已经和前面的数目算过，写到时照这个写；没写到不算缺失）",
    "marks": "人物身上不会变的记号（写到时不能换地方、换样子；不必特意去写）",
}


def _strings(value: Any, limit: int) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))[:limit]


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def plan_itself(plan: Any) -> dict[str, Any]:
    """The plan as models are to read it: without the notes of its checks, empty fields and a second list of its scenes."""
    plan = _dict(plan)
    left_out = {*PLAN_NOTES, *(("scene_beats",) if plan.get("scenes") else ())}
    return {key: value for key, value in plan.items() if key not in left_out and value not in ("", [], {}, None)}


def still_to_learn(route: Any, plan: Any) -> list[str]:
    """What the route wants the reader to know, thing by thing, without what earlier chapters have told."""
    told = set(_dict(plan).get("known_before") or [])
    parts = [part.strip(" ，、") for part in re.split(r"[；。\n]", str(_dict(route).get("reader_learns", "") or ""))]
    return [part for part in parts if part and part not in told]


def contract_threads(project: dict[str, Any], chapter: dict[str, Any]) -> list[dict[str, Any]]:
    """Open threads named (by id or title) in the plan's thread actions."""
    actions = _strings(_dict(chapter.get("plan")).get("thread_actions"), 5)
    found = []
    for thread in project.get("memory", {}).get("plot_threads", []):
        if not isinstance(thread, dict) or normalize_thread_status(thread.get("status")) == "closed":
            continue
        thread_id, title = str(thread.get("id", "")), str(thread.get("title", "")).strip()
        if any((thread_id and thread_id in action) or (title and title in action) for action in actions):
            found.append(thread)
    return found


def unsaid_lines(plan: Any) -> list[str]:
    """What somebody present may not say before somebody else, from the exchange worked out for the main scene."""
    return [
        f"{item.get('who', '')}" + (f"当着{item['before']}" if item.get("before") else "") + f"不能说出口：{item['what']}"
        for row in _dict(plan).get("rounds") or [] if isinstance(row, dict)
        for item in row.get("unsaid") or [] if isinstance(item, dict) and item.get("what")
    ]


def build_contract(chapter: dict[str, Any]) -> dict[str, Any]:
    """Structured contract from the chapter's plan and route.

    The plan wins, because it is built from the route and is what the author
    edits.  Once later re-planning has marked the plan stale, the newer route
    wins instead.
    """
    plan, route = _dict(chapter.get("plan")), _dict(chapter.get("route"))
    order = (route, plan) if chapter.get("plan_stale") else (plan, route)

    def first(key: str) -> Any:
        return next((source[key] for source in order if source.get(key) not in (None, "", [])), "")

    core = {key: str(first(key) or "").strip() for key in CORE_KEYS}
    core["goal"] = core["goal"] or str(chapter.get("scene_goal", "") or "").strip()
    tasks: list[dict[str, Any]] = []
    gone = _strings(chapter.get("taken_out"), KEPT)

    def let_go(text: str) -> bool:
        return any(speaks_of(text, passage) for passage in gone)

    def task(kind: str, text: str) -> None:
        if text and all(text != item["text"] for item in tasks):
            tasks.append({"id": f"C{len(tasks) + 1}", "kind": kind, "text": text, **({"let_go": True} if let_go(text) else {})})

    task("目标", core["goal"])
    for line in wish_lines(chapter):
        task(HIS_WISH, line)
    task("读者要知道", "；".join(still_to_learn(route, plan)))
    task("读者要知道", str(plan.get("danger", "") or "").strip())
    task("读者要知道", str(plan.get("explain", "") or "").strip())
    for line in _strings(plan.get("introduce"), 3):
        task("读者要知道", line)
    for line in _strings(plan.get("unspoken"), 2):
        task("不说破", line)
    task("关键选择", str(plan.get("key_choice", "") or "").strip())
    task("人物心里", str(plan.get("past", "") or "").strip())
    task("读者快忘了", str(plan.get("recall", "") or "").strip())
    for line in _strings(plan.get("owed"), 3):
        task("还没有交代", line)
    for row in plan.get("confided") if isinstance(plan.get("confided"), list) else []:
        if isinstance(row, dict) and row.get("asks"):
            task("说破以后", (
                f"{row.get('to', '')}头一回听{row.get('who', '')}说出这件事（{'；'.join(_strings([row.get('what') or '', row.get('then') or ''], 2))}），当场先接这件事本身，再谈别的"
                f"（追问一句，或者拿自己的事去比，都算接了），{row.get('who', '')}回了话"
            ))
            if (once := _dict(row.get("once"))).get("words"):
                task("说破以后", (
                    f"{row.get('who', '')}第{once.get('chapter')}章对{once.get('to')}说过“{once.get('spoken') or once['words']}”，那回没有照实说；这一章说出来的和它对不上是有意的，"
                    f"由{row.get('who', '')}自己认下来"
                ))
    if (row := _dict(plan.get("found"))).get("key"):
        task("自己弄明白", (
            f"{row.get('who', '')}自己弄明白的这件事（{row.get('answer', '')}）是一步一步揭开的：先是{row.get('first', '')}，接着{row.get('last', '')}；"
            f"“{row['key']}”由他自己看见，不由旁人或者旁白先报出来；认出来的那一刻看得见他停了一停"
        ))
    if (row := _dict(plan.get("arrival"))).get("here"):
        task("等到的这一天", (
            f"读者从第 {row.get('since', '')} 章起就在等{row.get('date', '')}（{row.get('event', '')}），它来的那一下写成了一场：到跟前{row['here']}；"
            f"带走的，{row.get('takes', '')}；过去以后{row.get('left', '')}"
        ))
    for row in plan.get("rounds") if isinstance(plan.get("rounds"), list) else []:
        if (own := _dict(_dict(row).get("underway"))).get("steps"):
            seen = "；".join(str(_dict(step).get("does", "")) for step in own["steps"][:MOST_STEPS])
            task(STEP_BY_STEP, f"{own.get('who', '')}{own.get('deed', '')}，当着众人做了一阵子，读者看得见其中几步，没有一句话带过去（计划里的几步：{seen}）")
    if (row := _dict(plan.get("penalty"))).get("steps"):
        seen = "；".join(str(_dict(step).get("does", "")) for step in row["steps"][:MOST_STEPS])
        task(STEP_BY_STEP, (
            f"{row.get('what', '')}落到{row.get('who', '')}身上（读者从第 {row.get('since', '')} 章起就知道犯了要这样），看得见它怎样落下来，"
            f"没有一句话带过去（计划里的几步：{seen}）"
        ))
    task("转折", core["turning_point"])
    task("章末结果", core["ending_hook"])
    for action in _strings(plan.get("thread_actions"), 3):
        task("伏笔", action)
    keep = _strings(first("must_keep"), 8)
    return {
        "tasks": tasks,
        "conflict": core["conflict"],
        "stake": str(plan.get("stake", "") or "").strip(),
        "grounds": _strings(plan.get("grounds"), 6),
        "keep": keep,
        "facts": [item for item in _strings(plan.get("hard_facts"), 10) if item not in keep],
        "things": _strings(plan.get("things"), 5),
        "figures": _strings(plan.get("figures"), 4),
        "marks": _strings(plan.get("marks"), 5),
        "knowledge": _strings(plan.get("knowledge_limits"), 4),
        "unsaid": unsaid_lines(plan),
        "forbid": _strings(first("must_avoid"), 8),
        "reserved": _strings(plan.get("reserved"), 4),
        "defer": _strings(plan.get("may_defer"), 3),
        "remind": [line for line in _strings(plan.get("reminders"), 2) if not let_go(line)],
        "gone": gone,
    }


def render_contract(chapter: dict[str, Any]) -> str:
    """The text both the writer and the critics receive."""
    contract = build_contract(chapter)
    lines: list[str] = []
    if asked := _strings(chapter.get("asked_for"), 8):
        lines.append("作者读完这一章以后要求改过的，和下面哪一条对不上，都以这里为准：\n- " + "\n- ".join(asked))
    if any(item["kind"] == HIS_WISH for item in contract["tasks"]):
        lines.append(f"作者动笔以前交代过这一章怎么写（下面标着“{HIS_WISH}”的几条）：和下面别的哪一条对不上，都以它为准；照它写出来的不算毛病。")
    if contract["tasks"]:
        lines.append("要完成的事（评审会逐项核对）：")
        lines.extend(f"{item['id']} {item['kind']}：{item['text']}{LET_GO if item.get('let_go') else ''}" for item in contract["tasks"])
    if contract["conflict"]:
        lines.append(f"主要阻力：{contract['conflict']}")
    if contract["stake"]:
        lines.append(f"今天办不成会怎样（早些让读者看出来，不用旁白讲道理）：{contract['stake']}")
    number = 0
    for key, label in FACT_KEYS.items():
        if contract[key]:
            lines.append(f"{label}：")
            lines.extend(f"F{number + place} {item}" for place, item in enumerate(contract[key], 1))
            number += len(contract[key])
    for key, label in (
        ("knowledge", "谁还不知道什么"),
        ("unsaid", "什么话不能当着谁说（心里可以清楚，嘴上说出来就是说漏了）"),
        ("forbid", "本章不能发生"),
        ("reserved", "后面的章才发生，本章不能提前写到（人物身上带着相关的东西，也还没有发现）"),
        ("gone", "读完以后照要求从这一章删去的（没写到不算缺失，也不要换个地方补回来）"),
        ("defer", "可以留到后面（没写到不算缺失）"),
        ("remind", "读者快忘了的事，合适时用一个动作、一样东西或一个念头带到（不解释设定；没写到不算缺失）"),
    ):
        if contract[key]:
            lines.append(f"{label}：\n- " + "\n- ".join(contract[key]))
    if not lines:
        return ""
    lines.append(
        "说明：章末结果里写明的动作，在最后一场发生就是正确交付，即使“不能发生”里限制了它的提前出现。"
        "章末结果里说它意味着什么、心里压着什么、手里还剩什么的半句，只说明停在什么处境：当场的事写出来就算完成，不用旁白再讲一遍。"
        "“读者要知道”写明的事一定要让读者明白；“不能发生”里若像是不许写它，指的是不许说给别的人物听、不许提前成真，视角人物自己心里可以清楚。"
        "“不说破”写明的那个动作、那半句话，正文里要看得见；缘故不写，也不让在场的人想明白。"
        "合同只规定结果，怎样写到这个结果由正文决定。"
    )
    return "\n".join(lines)


def contract_report(chapter: dict[str, Any], statuses: Any) -> list[dict[str, Any]]:
    """Critics' answers matched to the contract; unknown ids are ignored."""
    answers = {
        str(item.get("id", "")).strip().upper(): item
        for item in (statuses if isinstance(statuses, list) else [])
        if isinstance(item, dict)
    }
    report = []
    for task in build_contract(chapter)["tasks"]:
        answer = answers.get(task["id"])
        status = str((answer or {}).get("status", "")).strip().lower()
        if status in STATUS_LABELS:
            lacks = str((answer or {}).get("lacks", "") or "").strip(" “”。；") if status == "partial" else ""
            report.append({
                **task, "status": status, "quote": str((answer or {}).get("quote", ""))[:120],
                **({"lacks": lacks} if lacks and verify_quote(task["text"], lacks, LACKS)["verified"] else {}),
            })
    return report


def unfinished_items(report: Any) -> list[str]:
    """Revision instructions for contract items that are not done, but for what was taken out on purpose.

    Told that the goal of the chapter was done in part, and that what is missing goes in with a sentence or two, somebody had a
    hundred and eighteen names read out in one: so the line says what is missing, and that this is no matter of a sentence.
    """
    return [
        f"{item.get('kind', '')}“{item.get('text', '')}”{STATUS_LABELS[item['status']]}，"
        + (f"缺的是“{item['lacks']}”，" if item.get("lacks") else "") + "请在正文里写出来"
        + (f"。{AT_LENGTH}" if item.get("kind") in WHAT_IT_IS_FOR else "")
        for item in (report if isinstance(report, list) else [])
        if isinstance(item, dict) and item.get("status") in {"partial", "missing"} and not item.get("let_go")
    ]
