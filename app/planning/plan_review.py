"""Check a chapter plan before any prose is written.

A weak plan costs a draft, an audit and a rewrite; fixing it costs one short
call.  The checks are deterministic and look for plans that repeat recent
chapters, hold more than the chapter can carry, or leave the character nothing
to decide.  The model is asked again only when a check fires, and it may change
only the staging: the route stays the author's.  Whether the plan contradicts
what already happened is checked separately, in ``plan_facts``.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.planning.model import find_planning_for_chapter
from app.planning.route_validation import volume_beat
from app.story.chapter_moves import MOVE_KINDS, about_records, move_kind, overused_means, plan_means
from app.story.memory import lexical_similarity

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

SCENE_KEYS = ("when", "place", "want", "obstacle", "choice", "outcome")
MAX_SCENES = 6
CHARS_PER_SCENE = 450
MAX_THREAD_ACTIONS = 2
SAME_OUTCOME = 0.6
SAME_AS_EARLIER = 0.55
LOOKBACK = 6
STAGING_FIELDS = ("scenes", "key_choice", "opening_beat", "emotional_turn", "thread_actions", "may_defer")

_TEXT = {"type": "string"}
SCENE_SCHEMA = object_schema({key: _TEXT for key in SCENE_KEYS}, ["choice", "outcome"])
REVIEW_SCHEMA = object_schema(
    {
        "scenes": {"type": "array", "items": SCENE_SCHEMA, "maxItems": MAX_SCENES},
        "key_choice": _TEXT, "opening_beat": _TEXT, "emotional_turn": _TEXT, "means_kind": _TEXT,
        "thread_actions": {"type": "array", "items": _TEXT},
        "may_defer": {"type": "array", "items": _TEXT},
    },
    ["scenes", "key_choice"],
)

REVIEW_SYSTEM = """你是长篇小说的章节规划编辑。下面的章节计划还没有动笔，检查出了几处问题。只调整场景安排来解决它们。
目标、阻力、转折、章末结果和各项禁令已经定稿，不能改，也不能用新的安排绕开。
每场戏写清：什么时候、在哪里、人物想要什么、什么挡住了他、他怎样选择、因此发生了什么。when 照原来的计划写，不改日子。相邻两场的选择和结果必须不同；关键选择要让人物放弃或承担一样具体的东西。
要求换手段时，目标和结果照旧，换的是人物用什么办法得到它：把翻册子、核对换成当面开口、亲手去做、去现场试、求人、冒险、救人；一章里至少一半的场次离开纸面和账目。
装不下的内容放进 may_defer，不要硬塞。只使用计划里已经出现的人物、地点和物品。每个字段不超过60字。
means_kind 写调整后本章主要靠什么推进，从这些里选一个：""" + "、".join(MOVE_KINDS) + """。
只输出 JSON：{"scenes":[{"when":"","place":"","want":"","obstacle":"","choice":"","outcome":""}],"key_choice":"","opening_beat":"","emotional_turn":"","means_kind":"","thread_actions":[],"may_defer":[]}"""


def normalize_scenes(value: Any) -> list[dict[str, str]]:
    """Complete scenes only: a scene without a choice or an outcome says nothing."""
    scenes = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        scene = {key: str(item.get(key, "") or "").strip()[:160] for key in SCENE_KEYS}
        if scene["choice"] and scene["outcome"]:
            scenes.append(scene)
    return scenes[:MAX_SCENES + 2]


def scene_beat(scene: dict[str, str]) -> str:
    parts = [
        f"想要{scene['want']}" if scene.get("want") else "",
        f"受阻于{scene['obstacle']}" if scene.get("obstacle") else "",
        f"选择：{scene.get('choice', '')}",
        f"结果：{scene.get('outcome', '')}",
    ]
    text = "；".join(part for part in parts if part)
    where = "，".join(part for part in (scene.get("when"), scene.get("place")) if part)
    return f"{where}——{text}" if where else text


def scene_capacity(target_words: int) -> int:
    """How many scenes fit without turning each into a summary."""
    return max(2, min(MAX_SCENES, round(target_words / CHARS_PER_SCENE)))


def _earlier_texts(project: dict[str, Any], index: int) -> list[tuple[int, str]]:
    rows = []
    chapters = project.get("chapters", [])
    for number in range(max(0, index - LOOKBACK), index):
        chapter = chapters[number]
        plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
        text = f"{plan.get('goal', '')} {plan.get('turning_point', '')}".strip()
        if text and str(chapter.get("content", "")).strip():
            rows.append((number + 1, text))
    return rows


def _drifts_to_paper(project: dict[str, Any], index: int, scenes: list[dict[str, str]]) -> str:
    """The chapter's dated event when it happens on site but most scenes stay with documents."""
    event = str(volume_beat(find_planning_for_chapter(project, index)[0] or {}, index + 1).get("event", "") or "").strip()
    if not event or about_records(event, 1):
        return ""
    paper = [str(number) for number, scene in enumerate(scenes, start=1) if about_records(" ".join(scene.values()))]
    if len(paper) * 2 <= len(scenes):
        return ""
    return (
        f"这一章安排的是“{event[:80]}”，第 {'、'.join(paper)} 场却都围着簿册、抄件、账目转；"
        "把这件事放回现场，由人物当场去做，纸面的东西最多留一场"
    )


def review_plan(
    project: dict[str, Any], index: int, plan: dict[str, Any], target_words: int
) -> list[dict[str, str]]:
    """Findings as ``{"kind", "message"}``; an empty list means go ahead."""
    findings: list[dict[str, str]] = []

    def add(kind: str, message: str) -> None:
        findings.append({"kind": kind, "message": message})

    scenes = normalize_scenes(plan.get("scenes"))
    capacity = scene_capacity(target_words)
    if len(scenes) > capacity:
        add("过满", f"安排了 {len(scenes)} 场戏，约 {target_words} 字最多写好 {capacity} 场")
    if len(plan.get("thread_actions") or []) > MAX_THREAD_ACTIONS:
        add("过满", f"同时处理 {len(plan['thread_actions'])} 条伏笔，本章最多处理 {MAX_THREAD_ACTIONS} 条")
    if not str(plan.get("key_choice", "")).strip():
        add("缺少选择", "没有写明主要人物在本章要做的、需要付出代价的选择")
    for position in range(1, len(scenes)):
        if any(
            lexical_similarity(scenes[position]["outcome"], earlier["outcome"]) >= SAME_OUTCOME
            for earlier in scenes[:position]
        ):
            add("场景重复", f"第 {position + 1} 场的结果和前面的场次几乎一样")
            break
    current = f"{plan.get('goal', '')} {plan.get('turning_point', '')}".strip()
    repeated = [
        number for number, text in _earlier_texts(project, index)
        if current and lexical_similarity(current, text) >= SAME_AS_EARLIER
    ]
    if repeated:
        add("重复前文", f"目标和转折与第 {'、'.join(map(str, repeated))} 章很接近，本章必须写出不同的过程和新的结果")
    drifted = _drifts_to_paper(project, index, scenes)
    if drifted:
        add("偏离安排", drifted)
    staged = " ".join(scene["choice"] for scene in scenes) or " ".join(plan.get("scene_beats") or [])
    for name in sorted(plan_means(plan, staged) & set(overused_means(project, index))):
        add("手段重复", f"最近几章多次靠“{name}”推进，本章的关键场景换一种手段")
    return findings


async def improve_plan(
    project: dict[str, Any],
    index: int,
    plan: dict[str, Any],
    target_words: int,
    completion: Completion,
) -> dict[str, Any]:
    """Return the plan, restaged once when that leaves fewer findings.

    ``plan["review"]`` records what was found.  Remaining findings are advice
    and never stop the chapter.
    """
    findings = review_plan(project, index, plan, target_words)
    if not findings:
        return {**plan, "review": {"revised": False, "findings": []}}
    fixed = "\n".join(
        f"{label}：{plan.get(key)}"
        for key, label in (
            ("goal", "目标"), ("conflict", "阻力"), ("turning_point", "转折"), ("ending_hook", "章末结果"),
            ("must_keep", "必须保持"), ("must_avoid", "不能发生"),
        )
        if plan.get(key)
    )
    staging = {key: plan.get(key) for key in STAGING_FIELDS if plan.get(key)}
    user = (
        f"【已定稿，不能改】\n{fixed}\n\n【当前场景安排】\n{staging}\n\n"
        f"【篇幅】约 {target_words} 字，最多 {scene_capacity(target_words)} 场\n\n【要解决的问题】\n"
        + "\n".join(f"- {item['kind']}：{item['message']}" for item in findings)
    )
    try:
        result, _warnings = await completion(
            project.get("settings", {}),
            [{"role": "system", "content": REVIEW_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.4,
            max_tokens=1300,
            timeout_seconds=150,
            workload="planning",
            schema=REVIEW_SCHEMA,
        )
    except Exception as exc:  # noqa: BLE001 - the original plan is still usable
        return {**plan, "review": {"revised": False, "findings": findings, "error": str(exc)[:160]}}
    candidate = {**plan}
    scenes = normalize_scenes(result.get("scenes"))
    if len(scenes) >= 2:
        candidate["scenes"] = scenes
        candidate["scene_beats"] = [scene_beat(item) for item in scenes]
    for key in ("key_choice", "opening_beat", "emotional_turn"):
        if str(result.get(key, "") or "").strip():
            candidate[key] = str(result[key]).strip()[:200]
    if move_kind(result.get("means_kind")):
        candidate["means_kind"] = move_kind(result["means_kind"])
    known = plan.get("thread_actions") or []
    if isinstance(result.get("thread_actions"), list):
        # It may drop thread work, not invent new work.
        kept = [item for item in known if item in result["thread_actions"]]
        candidate["thread_actions"] = kept or known[:MAX_THREAD_ACTIONS]
    if isinstance(result.get("may_defer"), list):
        candidate["may_defer"] = [str(item).strip()[:120] for item in result["may_defer"] if str(item).strip()][:3]
    remaining = review_plan(project, index, candidate, target_words)
    if len(remaining) < len(findings):
        return {**candidate, "review": {"revised": True, "findings": remaining, "resolved": len(findings) - len(remaining)}}
    return {**plan, "review": {"revised": False, "findings": findings}}
