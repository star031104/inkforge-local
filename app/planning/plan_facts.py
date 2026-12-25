"""Check a chapter plan against what already happened, before any prose exists.

Routes are planned long before the chapters in front of them are written.
When one of those chapters hands over a key early or seals a letter into a
wall, the plan still asks for the old step.  The writer follows the plan, the
critics fail the chapter for it, and no revision can help.  One short call
compares the plan with the settled facts instead.  The model has to quote both
sides; a line is changed only when both quotes really exist.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from copy import deepcopy
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.providers import is_local_endpoint
from app.planning.plan_review import scene_beat
from app.planning.rolling_replan import route_is_locked
from app.story.authority_text import render_settled
from app.story.day_count import correct_day_counts
from app.story.evidence import verify_quote
from app.story.fact_slips import slip_lines
from app.story.matters import chapter_day

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

SINGLE_FIELDS = (
    ("goal", "目标"), ("conflict", "阻力"), ("turning_point", "转折"), ("ending_hook", "章末结果"),
    ("time_location", "时间地点"), ("opening_beat", "开场"), ("key_choice", "关键选择"),
    ("emotional_turn", "态度变化"),
)
LIST_FIELDS = (
    ("hard_facts", "fact", "不能写错的事实"), ("must_keep", "keep", "必须保持"),
    ("must_avoid", "avoid", "不能发生"), ("knowledge_limits", "limit", "谁还不知道"),
)
SCENE_FIELDS = (("place", "地点"), ("want", "想要"), ("obstacle", "受阻"), ("choice", "选择"), ("outcome", "结果"))
# These come from the chapter route, which the author may have locked.
ROUTE_FIELDS = ("goal", "conflict", "turning_point", "ending_hook", "must_keep", "must_avoid")
MAX_CONFLICTS = 8
QUOTE_MATCH = 0.75
MIN_FACT = 6

_TEXT = {"type": "string"}
CONFLICT_SCHEMA = object_schema({
    "conflicts": {
        "type": "array", "maxItems": MAX_CONFLICTS,
        "items": object_schema({"code": _TEXT, "quote": _TEXT, "fact": _TEXT, "rewrite": _TEXT}),
    },
})

PLAN_FACTS_SYSTEM = """你是长篇小说的连续性编辑。输入是截至上一章已经写定的事实，和一章还没有动笔的计划。找出计划里和事实直接冲突的行，把那一行改到不冲突。
只查这几种冲突：
1. 东西：计划让人交出、取走、打开、归还或拿到一件东西，而事实写明它已经不在此人手里、在别的地方，或者要先做某件事才拿得到。
2. 做过的事：计划把前面已经发生的事当作头一回再安排一遍（再交一次、再发现一次、再揭穿一次、再定一次期限）。
3. 人物：计划让人物做设定写明做不到的事，或者改了设定里的身份、数字、物件的来历和含义。
4. 知情：计划让人物用上他还不知道的事，或者忘了他已经知道的事。
5. 时间：计划的日期、早晚、还剩几天、第几夜、活计办到哪一步，和“日子、期限和没办完的事”里程序算好的对不上，或者和上一章结束的时间接不上。本章日期以程序给的为准，不要改早也不要改晚。
6. 提前：计划把“留给后面各章的事”里写明的事在本章就做掉了（提前找到、提前拿到、提前说破、提前摊牌）。改成只露出一点苗头，或者换成不碰那件事的一步；这时 fact 抄那一章的安排。
不算冲突：计划安排在本章当场发生的变化（交出、打开、说破、反悔、赶到）；事实里没有提到的事；写法可以更好。拿不准就不报。
改写要求：
- 只改冲突的部分，保留这一行原来要达到的目的和长短；目的已经达成过时，改成承接已有结果的下一步。
- 东西在别处时，写出怎样拿到它；拿不到就改用此人现在手里的东西。
- 同一处冲突出现在好几行时，每一行各报一条，改法保持一致。
- 只使用输入里已有的人物、地点和物件。
每条写：code（计划行前的编号，照抄）；quote（计划里冲突的原话，逐字照抄）；fact（事实里的原话，逐字照抄一句）；rewrite（改好的整行，不带编号和标签）。
没有冲突就返回空数组，最多 8 条。只输出 JSON：{"conflicts":[{"code":"","quote":"","fact":"","rewrite":""}]}"""


def plan_rows(plan: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Every line of the plan as ``(code, label, text)``."""
    rows = [(key, label, str(plan.get(key, "") or "").strip()) for key, label in SINGLE_FIELDS]
    for number, scene in enumerate(plan.get("scenes") or [], start=1):
        if isinstance(scene, dict):
            rows += [
                (f"scene{number}.{key}", f"第{number}场{label}", str(scene.get(key, "") or "").strip())
                for key, label in SCENE_FIELDS
            ]
    for key, code, label in LIST_FIELDS:
        rows += [
            (f"{code}{number}", label, str(item).strip()) for number, item in enumerate(plan.get(key) or [], start=1)
        ]
    return [row for row in rows if row[2]]


def _set_row(plan: dict[str, Any], code: str, text: str) -> None:
    if code.startswith("scene"):
        number, key = code.removeprefix("scene").split(".")
        plan["scenes"][int(number) - 1][key] = text
        return
    for key, prefix, _label in LIST_FIELDS:
        if code.startswith(prefix) and code[len(prefix):].isdigit():
            plan[key][int(code[len(prefix):]) - 1] = text
            return
    if code == "ending_hook" and plan.get("exit_state") == plan.get("ending_hook"):
        plan["exit_state"] = text
    plan[code] = text


def _count_days(project: dict[str, Any], index: int, plan: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """The plan with every 只剩几天 worked out from the chapter's own day."""
    today = chapter_day(project, index)
    fixed, changed = deepcopy(plan), []
    for code, label, text in plan_rows(plan):
        right = correct_day_counts(text, today)
        if right == text or (_route_field(code) and route_is_locked(project, project["chapters"][index])):
            continue
        _set_row(fixed, code, right)
        changed.append({"code": code, "label": label, "before": text, "after": right, "fact": f"本章是{today}，天数由程序算出"})
    if not changed:
        return plan, []
    if fixed.get("scenes"):
        fixed["scene_beats"] = [scene_beat(scene) for scene in fixed["scenes"]]
    return fixed, changed


def _route_field(code: str) -> str:
    """The route field a row belongs to, or ``""`` for the planner's own lines."""
    if code in ROUTE_FIELDS:
        return code
    return next(
        (key for key, prefix, _label in LIST_FIELDS
         if key in ROUTE_FIELDS and code.startswith(prefix) and code[len(prefix):].isdigit()),
        "",
    )


def accepted_conflicts(raw: Any, rows: list[tuple[str, str, str]], settled: str) -> list[dict[str, str]]:
    """Conflicts whose two quotes exist and whose rewrite is a usable line."""
    by_code = {code: (label, text) for code, label, text in rows}
    accepted: list[dict[str, str]] = []
    for item in raw.get("conflicts", []) if isinstance(raw, dict) and isinstance(raw.get("conflicts"), list) else []:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code", "")).strip().strip("[]")
        if code not in by_code or any(code == other["code"] for other in accepted):
            continue
        label, text = by_code[code]
        rewrite = str(item.get("rewrite", "") or "").strip()
        fact = str(item.get("fact", "") or "").strip().lstrip("- ")
        if not 4 <= len(rewrite) <= max(60, int(len(text) * 1.8)) or rewrite == text:
            continue
        if not verify_quote(text, item.get("quote"), QUOTE_MATCH)["verified"]:
            continue
        found = verify_quote(settled, fact, QUOTE_MATCH)
        if len(fact) < MIN_FACT or not found["verified"]:
            continue
        accepted.append({"code": code, "label": label, "before": text, "after": rewrite, "fact": found["quote"]})
    return accepted[:MAX_CONFLICTS]


async def check_plan_facts(
    project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion, later: list[str] | None = None
) -> dict[str, Any]:
    """The plan with contradicting lines corrected; ``plan["review"]`` says what changed.

    ``project`` is the chapter-local view and ``later`` what the volume keeps
    for the chapters after this one.  Lines of a route the author locked are
    reported and left alone.
    """
    plan, counted = _count_days(project, index, plan)
    rows = plan_rows(plan)
    review = dict(plan.get("review") or {})
    listed = "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows)
    slips = slip_lines(project, index, listed)
    if not rows or (index == 0 and not later and not slips):
        return {**plan, "review": {**review, "facts": counted}} if counted else plan
    settings = project.get("settings", {})
    settled = render_settled(project, listed, index, scale=0.55 if is_local_endpoint(settings) else 1.0)
    if slips:
        settled += "\n【程序算出来的（计划里写错了，逐行改正）】\n" + "\n".join(slips)
    if later:
        settled += "\n【留给后面各章的事】\n" + "\n".join(later)
    try:
        result, _warnings = await completion(
            settings,
            [
                {"role": "system", "content": PLAN_FACTS_SYSTEM},
                {"role": "user", "content": f"{settled}\n\n【第{index + 1}章的计划（还没有动笔）】\n{listed}"},
            ],
            temperature=0.1, max_tokens=1500, timeout_seconds=180, workload="planning", schema=CONFLICT_SCHEMA,
        )
    except Exception as exc:  # noqa: BLE001 - an unchecked plan is still usable
        return {**plan, "review": {**review, "facts": counted, "facts_error": str(exc)[:160]}}
    conflicts = accepted_conflicts(result, rows, settled)
    locked = bool(conflicts) and route_is_locked(project, project["chapters"][index])
    fixed = deepcopy(plan)
    applied, kept = list(counted), []
    for item in conflicts:
        if locked and _route_field(item["code"]):
            kept.append(item)
            continue
        _set_row(fixed, item["code"], item["after"])
        applied.append(item)
    if applied and fixed.get("scenes"):
        fixed["scene_beats"] = [scene_beat(scene) for scene in fixed["scenes"]]
    return {**fixed, "review": {**review, "facts": applied, "facts_locked": kept}}


def route_changes(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Route fields this check rewrote, as ``{field: {"before", "after"}}``."""
    changes: dict[str, dict[str, Any]] = {}
    for item in (plan.get("review") or {}).get("facts", []):
        key = _route_field(item["code"])
        if key in {"goal", "conflict", "turning_point", "ending_hook"}:
            changes[key] = {"before": item["before"], "after": item["after"]}
    return changes


def plan_facts_events(review: dict[str, Any], number: int) -> list[tuple[str, str]]:
    """What the check did to chapter ``number``, as ``(message, level)`` for the run log."""
    events = []
    applied, locked = review.get("facts") or [], review.get("facts_locked") or []

    def shown(items: list[dict[str, str]]) -> str:
        return "；".join(f"{item['label']}——依据“{item['fact'][:50]}”" for item in items[:2])

    if applied:
        events.append((f"第 {number} 章写前核对：计划有 {len(applied)} 处和前文对不上，已改正（{shown(applied)}）", "success"))
    if locked:
        events.append((
            f"第 {number} 章写前核对：你锁定的路线有 {len(locked)} 处和前文对不上，没有改动，请留意（{shown(locked)}）", "warning"
        ))
    if review.get("facts_error"):
        events.append((f"第 {number} 章写前核对没有完成，按原计划写：{review['facts_error']}", "warning"))
    return events
