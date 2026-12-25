"""同一细纲对照: does the full pipeline beat one plain call with the same plan?

The plain version gets the chapter contract, the scenes, the previous ending
and a short recap, and nothing else.  The author then picks blind.
"""
from __future__ import annotations

from typing import Any

from app.story.chapter_boundary import previous_ending_text
from app.story.chapter_contract import render_contract
from app.story.memory_integrity import chapter_content_hash
from app.story.story_digest import render_story_digest
from app.story.temporal_context import chapter_context
from app.writing.branch_trials import stream_prose
from app.writing.prose import _effective_prose_settings, _prose_char_count

MIN_SHARE = 0.5


def direct_messages(project: dict[str, Any], index: int) -> tuple[list[dict[str, str]], int]:
    """The plain prompt and the target length (that of the chapter it is compared with)."""
    chapter = project["chapters"][index]
    contract = render_contract(chapter)
    if not contract:
        raise ValueError("这一章没有计划，无法按同一细纲对照")
    target = max(600, min(10000, _prose_char_count(str(chapter.get("content", "")))))
    before = chapter_context(project, index)
    recap = render_story_digest({**before, "chapters": before.get("chapters", [])[:index]})
    named = [
        f"{item.get('name', '')}：{item.get('role', '')}；说话方式：{item.get('speech_style') or item.get('speech') or '自然'}"
        for item in before.get("characters", [])
        if isinstance(item, dict) and str(item.get("name", "")).strip() and str(item["name"]) in contract
    ]
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    parts = {
        "作品": f"《{project.get('title', '')}》 {project.get('genre', '')}\n{str(project.get('premise', ''))[:400]}",
        "前情": recap[-1500:],
        "上一章结尾": previous_ending_text(before, index),
        "出场人物": "\n".join(named[:6]),
        "本章合同": contract,
        "场景": "\n".join(f"- {item}" for item in plan.get("scene_beats", []) or []),
        "要求": f"写完整的一章，约 {target} 字，从上一章结尾自然接下去，只输出小说正文。",
    }
    return [
        {"role": "system", "content": "你是经验丰富的中文小说作者。写有画面、有潜台词、让人想读下去的正文。"},
        {"role": "user", "content": "\n\n".join(f"【{name}】\n{text}" for name, text in parts.items() if text.strip())},
    ], target


async def write_direct_draft(project: dict[str, Any], index: int) -> dict[str, Any]:
    """The record stored as ``chapter["flow_trial"]``."""
    chapter = project["chapters"][index]
    if not str(chapter.get("content", "")).strip():
        raise ValueError("这一章还没有正文，先用完整流程写完再对照")
    messages, target = direct_messages(project, index)
    settings = _effective_prose_settings(project.get("settings", {}), target, "prose")
    text, outcome = await stream_prose(settings, messages)
    if outcome.truncated or _prose_char_count(text) < target * MIN_SHARE:
        raise ValueError("直接写的稿子太短或被截断，不适合对照，请重试")
    return {
        "first": text[:30000], "final_hash": chapter_content_hash(chapter.get("content", "")),
        "model": str(settings.get("model", "")), "choice": "",
    }
