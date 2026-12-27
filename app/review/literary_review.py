"""An editor's reading of a finished chapter that never decides anything.

The consistency critics answer "is it wrong"; nobody answered "is it alive".
One call rates character, tension, rhythm and freshness and quotes what to
improve.  It runs after acceptance is settled, so it cannot fail a chapter; the
advice reaches the next chapter's planner.

He thinks before he writes.  Asked for four marks at once, he gave 23 times out
of 24 a four; with room to think he told a slack chapter from a tight one.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.core.clock import utc_now
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.story.evidence import verify_quote
from app.story.memory_integrity import chapter_content_hash
from app.writing.candidate_selection import judge_excerpt

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

DIMENSIONS = {"character": "人物", "tension": "张力", "rhythm": "节奏", "freshness": "新鲜感"}
MAX_NOTES = 3
EXCERPT_CHARS = 9000

_TEXT = {"type": "string"}
SCHEMA = object_schema(
    {
        "scores": object_schema({key: {"type": "integer", "minimum": 1, "maximum": 5} for key in DIMENSIONS}),
        "best": _TEXT,
        "notes": {
            "type": "array",
            "maxItems": MAX_NOTES,
            "items": object_schema(
                {"dimension": _TEXT, "quote": _TEXT, "problem": _TEXT, "next_time": _TEXT}, ["quote", "problem", "next_time"]
            ),
        },
    },
    ["scores", "notes"],
)

SYSTEM = """你是资深小说编辑，只评这一章好不好看，不查设定和事实错误，也不决定它能不能通过。
四项各打 1-5 分，3 分是合格的商业连载水平：
character 人物：有没有做出只有他会做的选择，说话能不能分辨出是谁；
tension 张力：读者是否始终想知道下一步，阻力是否真的难；
rhythm 节奏：重要的地方是否展开，过场是否压缩；
freshness 新鲜感：场面、解决办法和细节是否少见，是否又用了常见套路。
notes 最多 3 条，只写对下一章最有用的。quote 必须逐字抄正文 10-40 字；problem 说清读者会有什么感受；next_time 写下一章可以怎样做得更好，不要要求重写本章。没有值得说的就返回空数组。
best 用一句话写本章最好的地方。
只输出 JSON：{"scores":{"character":3,"tension":3,"rhythm":3,"freshness":3},"best":"","notes":[{"dimension":"tension","quote":"","problem":"","next_time":""}]}"""


def _score(value: Any) -> int:
    try:
        return max(1, min(5, int(value)))
    except (TypeError, ValueError):
        return 0


async def review_chapter(
    chapter: dict[str, Any], settings: dict[str, Any], completion: Completion
) -> dict[str, Any]:
    """The review record stored on the chapter; quotes must exist in the text."""
    text = str(chapter.get("content", ""))
    result, _warnings = await completion(
        settings,
        [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"【{chapter.get('title', '本章')}】\n{judge_excerpt(text, EXCERPT_CHARS)}"},
        ],
        temperature=0.3,
        max_tokens=1000,
        timeout_seconds=240,
        workload="critic",
        schema=SCHEMA,
        think=CHECK,
    )
    raw_scores = result.get("scores") if isinstance(result.get("scores"), dict) else {}
    scores = {key: _score(raw_scores.get(key)) for key in DIMENSIONS}
    if not all(scores.values()):
        raise ValueError("文学评审没有给全四项评分")
    notes = []
    for item in result.get("notes", []) if isinstance(result.get("notes"), list) else []:
        if not isinstance(item, dict):
            continue
        evidence = verify_quote(text, item.get("quote"), aside=True)
        advice = str(item.get("next_time", "") or "").strip()[:160]
        if evidence["verified"] and advice:
            notes.append({
                "dimension": DIMENSIONS.get(str(item.get("dimension", "")), str(item.get("dimension", ""))[:12]),
                "quote": evidence["quote"],
                "problem": str(item.get("problem", "") or "").strip()[:160],
                "next_time": advice,
            })
    return {
        "scores": scores,
        "best": str(result.get("best", "") or "").strip()[:160],
        "notes": notes[:MAX_NOTES],
        "content_hash": chapter_content_hash(text),
        "at": utc_now(),
    }


def literary_advice(project: dict[str, Any], index: int) -> str:
    """The previous chapter's advice, while its text is still the reviewed one."""
    if index <= 0 or index > len(project.get("chapters", [])):
        return ""
    chapter = project["chapters"][index - 1]
    review = chapter.get("literary_review")
    if not isinstance(review, dict) or review.get("content_hash") != chapter_content_hash(chapter.get("content", "")):
        return ""
    return "\n".join(
        f"- {note.get('dimension', '')}：{note.get('problem', '')}；{note.get('next_time', '')}"
        for note in review.get("notes", [])[:MAX_NOTES]
        if isinstance(note, dict)
    )
