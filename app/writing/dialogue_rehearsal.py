"""Dialogue rehearsal: each major character improvises in the first person.

HoLLMwood (2024) found that letting characters "act out" a scene from their
own profile was the step that most improved interest, and novel-studio keeps
characters as agents that only see their own observations.  InkForge already
keeps a per-character knowledge ledger, so each rehearsal call receives only:

* the character's profile and voice samples,
* what that character knows as of this chapter (temporal view),
* the scene beat.

The resulting intents/lines/actions are injected into the prose prompt as
"对白演出素材" — raw material, not text to copy.  A deterministic guard drops
lines that echo facts the character cannot know (author-only/private facts
not in ``known_by``, or other characters' secrets).
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

from app.llm.json_schemas import REHEARSAL_SCHEMA
from app.llm.together import all_answers
from app.planning.confided import own_part
from app.planning.standoff import own_moves
from app.story.authority_text import people_named
from app.story.cast import names_of, on_stage
from app.story.chapter_contract import unsaid_lines
from app.story.epistemics import render_epistemic_context
from app.story.temporal_context import chapter_context
from app.writing.craft_settings import craft_setting

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# How much a scene counts for who is heard in it.
_WEIGHT = {"重头戏": 3, "普通": 2, "过场": 1}
LAST_LINE = "收束"

REHEARSAL_SYSTEM = (
    "你现在是小说中的一个人物，用第一人称为即将发生的场景做即兴排演。"
    "你只知道下面“你确实知道的事”，绝不能说出或暗示你不知道的信息；"
    "说话方式必须符合你的性格与声纹样本。不要写旁白、不要写其他人物的台词。"
    "只输出 JSON：{\"intent\":\"此场你想达成什么（20字内）\","
    "\"lines\":[\"你可能说出口的台词，最多4句\"],\"actions\":[\"你会做的具体动作，最多3个\"],"
    "\"withholds\":\"你刻意不说出口的事（可空）\"}"
)


def _text(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return "；".join(str(item) for item in value if str(item).strip())
    return str(value or "").strip()


def scene_beat(chapter: dict[str, Any]) -> str:
    route = chapter.get("route", {}) if isinstance(chapter.get("route"), dict) else {}
    plan = chapter.get("plan", {}) if isinstance(chapter.get("plan"), dict) else {}
    parts = []
    for key, label in (
        ("goal", "本场目标"), ("conflict", "阻力"), ("turning_point", "转折"), ("ending_hook", LAST_LINE),
    ):
        value = _text(route.get(key) or plan.get(key))
        if value:
            parts.append(f"{label}：{value}")
    return "\n".join(parts)


def _parts(project: dict[str, Any], chapter: dict[str, Any]) -> dict[str, float]:
    """How large a part everybody has in the scenes of this chapter's plan.

    Whoever sets a scene going, or is the first to be named where it says what
    stands in the way, faces the lead there.  The others may only be talked
    about: 以钟四娘全家连坐相逼 does not bring her into the room.
    """
    people = [(names[0], names) for item in project.get("characters", []) or [] if (names := names_of(item))]
    parts = {name: 0.0 for name, _names in people}
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    for scene in (scene for scene in plan.get("scenes") or [] if isinstance(scene, dict)):
        weight = _WEIGHT.get(str(scene.get("size", "")), 2)
        for key in ("starts", "obstacle"):
            text = str(scene.get(key, "") or "")
            found = {name: min(text.index(one) for one in names if one in text) for name, names in people if any(one in text for one in names)}
            if found:
                parts[min(found, key=found.__getitem__)] += 2 * weight
        text = "\n".join(str(scene.get(key, "") or "") for key in ("want", "choice", "outcome"))
        for name, names in people:
            parts[name] += weight / 2 * any(one in text for one in names)
    for name, names in people:
        parts[name] += len(own_moves(plan, names))
    return parts


def rehearsal_cast(project: dict[str, Any], chapter: dict[str, Any], limit: int = 4) -> list[dict[str, Any]]:
    """The lead and those with the largest parts in this chapter's scenes, or else in its route and plan (needs at least two)."""
    route_text = " ".join(
        str(chapter.get(key, "")) for key in ("route", "plan", "scene_goal", "summary")
    )
    pov = str((chapter.get("plan") or {}).get("pov_character", "")) if isinstance(chapter.get("plan"), dict) else ""
    named = on_stage(project, chapter) or people_named(project, f"{route_text}\n{pov}")
    parts, cast = _parts(project, chapter), []
    for character in project.get("characters", []):
        name = str(character.get("name", "")).strip()
        if name not in named or not character.get("active", True):
            continue
        lead = any(one in pov for one in names_of(character))
        major = str(character.get("importance", "supporting")) in {"main", "major"}
        cast.append(((not lead, -parts.get(name, 0.0), not major), character))
    # In card order the four that were left were the lead's friends, and the official who has him in for questioning was not heard.
    cast.sort(key=lambda item: item[0])
    there = [item[1] for item in cast if not item[0][0] or item[0][1]]
    selected = (there if len(there) >= 2 else [item[1] for item in cast])[:limit]
    return selected if len(selected) >= 2 else []


def forbidden_facts(view: dict[str, Any], name: str) -> list[str]:
    facts = view.get("memory", {}).get("facts", []) if isinstance(view.get("memory"), dict) else []
    forbidden = [
        str(item.get("text", "")).strip()
        for item in facts
        if isinstance(item, dict)
        and (item.get("author_only", False) or str(item.get("visibility", "objective")) == "private")
        and name not in [str(value) for value in item.get("known_by", [])]
        and str(item.get("text", "")).strip()
    ]
    for character in view.get("characters", []):
        if str(character.get("name", "")).strip() == name:
            continue
        secret = _text(character.get("secrets"))
        if secret:
            forbidden.append(secret)
    return forbidden


def _grams(text: str, size: int = 4) -> set[str]:
    compact = re.sub(r"[\s，。！？、；：,.!?;:'\"“”‘’—…（）()《》]", "", str(text or ""))
    return {compact[index:index + size] for index in range(len(compact) - size + 1)}


def leaked_secret(line: str, forbidden: list[str], allowed: str) -> str:
    """Return the forbidden fact a line echoes (≥2 shared 4-grams absent from allowed text)."""
    allowed_grams = _grams(allowed)
    line_grams = _grams(line) - allowed_grams
    if not line_grams:
        return ""
    for fact in forbidden:
        if len(line_grams & _grams(fact)) >= 2:
            return fact
    return ""


def _voice_samples(project: dict[str, Any], name: str, limit: int = 2) -> list[str]:
    samples = project.get("voice_lab", {}).get("samples", []) if isinstance(project.get("voice_lab"), dict) else []
    return [
        str(item.get("text", ""))[:160]
        for item in samples
        if isinstance(item, dict) and item.get("character") == name and item.get("polarity", "positive") == "positive"
    ][:limit]


def should_rehearse(project: dict[str, Any], *, director: bool, config: dict[str, Any] | None = None) -> bool:
    mode = craft_setting(project, "dialogue_rehearsal", config)
    return mode == "always" or (mode == "auto" and director)


async def rehearse_dialogue(
    project: dict[str, Any],
    index: int,
    settings: dict[str, Any],
    completion: Completion,
) -> dict[str, Any]:
    chapters = project.get("chapters", [])
    if not 0 <= index < len(chapters):
        return {"material": "", "cast": [], "dropped": [], "warnings": []}
    view = chapter_context(project, index)
    chapter = view["chapters"][index]
    cast = rehearsal_cast(view, chapter)
    report: dict[str, Any] = {"material": "", "cast": [], "dropped": [], "warnings": []}
    if not cast:
        return report
    beat = scene_beat(chapter)
    plan = chapter["plan"] if isinstance(chapter.get("plan"), dict) else {}
    unspoken = plan.get("unspoken")
    knows = {
        str(character.get("name", "")).strip(): render_epistemic_context(view, index, beat, {str(character.get("name", "")).strip()})
        for character in cast
    }

    async def ask(character: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        """What one person would say and do, asked without the others in the room."""
        name = str(character.get("name", "")).strip()
        # Heard apart from the others he would answer like any of them: his own words on the card say how he sounds.
        samples = _voice_samples(view, name) or [str(line).strip() for line in character.get("dialogue_examples") or [] if str(line).strip()][:3]
        others = "、".join(names_of(character)[1:4])
        # What another one says last in the chapter he has not heard yet: told of it, he says it first.
        ahead = "\n".join(line for line in beat.split("\n") if not line.startswith(LAST_LINE) or any(one in line for one in names_of(character)))
        user = (
            f"【你是】{name}{f'（旁人也叫你 {others}）' if others else ''}｜身份：{_text(character.get('role'))}\n"
            f"【性格】{_text(character.get('personality'))}\n"
            f"【说话方式】{_text(character.get('voice'))}\n"
            f"【绝不会做的事】{_text(character.get('hard_limits'))}\n"
            f"【此刻状态】{_text(character.get('state'))}；位置：{_text(character.get('location'))}\n"
            + (f"【声纹样本】\n" + "\n".join(f"- {item}" for item in samples) + "\n" if samples else "")
            + f"【你确实知道的事（截至本章开始）】\n{knows[name]}\n"
            # The sign the plan chose for him; without it he meets the man as he would meet a stranger.
            + "".join(f"【这一场你会露出来的一点，写进 actions】\n{line}\n" for line in map(str, unspoken or []) if line.startswith(name))
            + (f"【这一章里你要走的几步，一步想一句台词】\n{steps}\n" if (steps := "\n".join([*own_moves(plan, names_of(character)), *own_part(plan, names_of(character))])) else "")
            + "".join(f"【哪一句台词里都不能说漏的】\n{line}\n" for line in unsaid_lines(plan) if line.startswith(tuple(names_of(character))))
            + f"【即将发生的场景】\n{ahead or '按本章路线推进。'}"
        )
        try:
            return await completion(
                settings,
                [{"role": "system", "content": REHEARSAL_SYSTEM}, {"role": "user", "content": user}],
                temperature=0.85,
                max_tokens=420,
                timeout_seconds=90,
                workload="writing",
                schema=REHEARSAL_SCHEMA,
            )
        except Exception as exc:  # noqa: BLE001 - rehearsal is optional
            return {}, [f"{name} 的对白排演失败：{exc}"]

    blocks: list[str] = []
    answers = await all_answers(settings, [partial(ask, character) for character in cast])
    for character, (result, warnings) in zip(cast, answers, strict=True):
        report["warnings"].extend(warnings)
        name = str(character.get("name", "")).strip()
        allowed = "\n".join([
            knows[name], beat, _text(character.get("personality")), _text(character.get("role")),
            _text(character.get("knowledge_baseline", character.get("knowledge"))),
        ])
        forbidden = forbidden_facts(view, name)
        lines = []
        for line in result.get("lines", []) if isinstance(result.get("lines"), list) else []:
            text = str(line).strip()[:120]
            if not text:
                continue
            leak = leaked_secret(text, forbidden, allowed)
            if leak:
                report["dropped"].append({"character": name, "line": text, "secret": leak[:60]})
                continue
            lines.append(text)
        actions = [
            str(item).strip()[:80]
            for item in (result.get("actions", []) if isinstance(result.get("actions"), list) else [])
            if str(item).strip() and not leaked_secret(str(item), forbidden, allowed)
        ][:3]
        intent = str(result.get("intent", "")).strip()[:40]
        withholds = str(result.get("withholds", "")).strip()[:60]
        if not (lines or actions or intent):
            continue
        report["cast"].append(name)
        block = [f"【{name}】意图：{intent or '未说明'}"]
        if lines:
            block.append("可能的台词：" + " / ".join(f"“{item.strip('“”')}”" for item in lines[:4]))
        if actions:
            block.append("动作：" + "；".join(actions))
        if withholds:
            block.append("刻意不说：" + withholds)
        blocks.append("\n".join(block))
    if len(report["cast"]) >= 2:
        report["material"] = (
            "以下是各人物按自身知情范围即兴排演出的意图、台词与动作，只作素材：保留各自的口吻差异与"
            "信息差，可删改、可重新组织，不得照抄成对白清单，也不得让人物说出其不知道的事。\n\n"
            + "\n\n".join(blocks)
        )
    return report
