"""拆书与文风学习: turn admired passages into a short card of usable techniques.

The source text is only read here.  The writer receives the techniques, never
the passages, names or plot; anything that repeats the source wording is
dropped.  Studying the book's own approved chapters keeps its voice steady.
"""
from __future__ import annotations

import re
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any

from app.core.clock import utc_now
from app.llm.json_schemas import object_schema
from app.review.local_quality import local_quality_check
from app.story.evidence import verify_quote
from app.story.references import split_reference

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

MIN_SOURCE_CHARS = 1500
SEGMENT_CHARS = 2400
SEGMENTS_PER_CALL = 5
MAX_CALLS = 3
MAX_TECHNIQUES = 8
MAX_CARDS = 12
COPIED_SPAN = 10
CARD_CHARS = 1100
OWN_BOOK = "own"

_TEXT = {"type": "string"}
SCHEMA = object_schema(
    {
        "structure": _TEXT, "pacing": _TEXT, "dialogue": _TEXT, "information": _TEXT, "endings": _TEXT,
        "techniques": {
            "type": "array",
            "maxItems": MAX_TECHNIQUES,
            "items": object_schema({"name": _TEXT, "how": _TEXT, "when": _TEXT, "quote": _TEXT}, ["name", "how", "quote"]),
        },
        "avoid": {"type": "array", "items": _TEXT, "maxItems": 4},
    },
    ["structure", "pacing", "techniques"],
)
SYSTEM = """你是小说写作教练。阅读几段样文，总结作者是怎么写的，让另一位作者能把这些方法用在完全不同的故事里。
只写可以照着做的方法，不写“文笔优美”这类评价，也不复述情节。
structure 场面怎样开始、升级、转折和收住；pacing 哪里展开、哪里一笔带过，长短句和段落怎样变化；
dialogue 对白怎样推进冲突、怎样藏潜台词；information 什么时候让读者知道什么；endings 章或场面怎样收尾。每项不超过 90 字。
techniques 给 3-6 个具体技法：how 写做法，when 写适合用在什么场面，quote 逐字抄一句能证明它的原文（10-40 字，只供核对）。
除 quote 外，任何一项都不得出现样文里的人名、地名、专有名词、情节或原句。
avoid 写模仿这种写法时最容易犯的错。
只输出 JSON：{"structure":"","pacing":"","dialogue":"","information":"","endings":"","techniques":[{"name":"","how":"","when":"","quote":""}],"avoid":[""]}"""
FIELD_LABELS = {
    "structure": "场面结构", "pacing": "节奏", "dialogue": "对白", "information": "信息揭示", "endings": "收尾",
}


def source_text(project: dict[str, Any], source_ids: list[str]) -> tuple[str, str]:
    """``(name, text)`` of the chosen style references, or of the approved chapters."""
    if source_ids == [OWN_BOOK]:
        chapters = [
            item for item in project.get("chapters", [])
            if isinstance(item, dict) and str(item.get("content", "")).strip()
            and str(item.get("authority_state", "")) in {"locked", "accepted"}
        ]
        return "本书已定稿章节", "\n\n".join(str(item["content"]) for item in chapters)
    chosen = [
        item for item in project.get("references", [])
        if isinstance(item, dict) and item.get("kind") == "style" and str(item.get("id", "")) in set(source_ids)
    ]
    name = "、".join(str(item.get("name", "")) for item in chosen[:3])
    return name, "\n\n".join(str(item.get("text", "")) for item in chosen)


def pick_segments(text: str) -> list[str]:
    """Passages spread evenly over the source, at most what the calls can read."""
    segments = [part for part in split_reference(text, max_chars=SEGMENT_CHARS) if len(part) >= 200]
    limit = SEGMENTS_PER_CALL * MAX_CALLS
    if len(segments) <= limit:
        return segments
    step = (len(segments) - 1) / (limit - 1)
    return [segments[round(position * step)] for position in range(limit)]


def copies_source(value: str, source: str) -> bool:
    compact = re.sub(r"\W", "", value)
    return any(
        compact[start:start + COPIED_SPAN] in source for start in range(max(0, len(compact) - COPIED_SPAN + 1))
    )


def rule_check(segments: list[str]) -> list[dict[str, Any]]:
    """Our own text rules run on the sample.

    A rule that keeps firing on prose the author admires is too strict for
    this author; the panel shows it so its findings can be read with care.
    """
    fired: Counter[str] = Counter()
    for segment in segments:
        report = local_quality_check(segment, target_words=len(re.sub(r"\s", "", segment)))
        fired.update({
            str(item.get("category", "")) for item in report.get("issues", []) if str(item.get("category", "")) != "长度"
        })
    return [
        {"category": category, "segments": count, "total": len(segments), "strict": count / len(segments) > 0.3}
        for category, count in fired.most_common()
    ]


async def study_source(
    project: dict[str, Any], source_ids: list[str], completion: Completion
) -> dict[str, Any]:
    """A new, switched-off card; the author reads it before it affects writing."""
    name, text = source_text(project, source_ids)
    if len(re.sub(r"\s", "", text)) < MIN_SOURCE_CHARS:
        raise ValueError(f"样文至少需要 {MIN_SOURCE_CHARS} 字，才能看出稳定的写法")
    segments = pick_segments(text)
    compact = re.sub(r"\W", "", text)
    card: dict[str, Any] = {key: "" for key in FIELD_LABELS}
    techniques: list[dict[str, str]] = []
    avoid: list[str] = []
    for start in range(0, len(segments), SEGMENTS_PER_CALL):
        batch = segments[start:start + SEGMENTS_PER_CALL]
        result, _warnings = await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": "\n\n".join(f"【样文 {i}】\n{part}" for i, part in enumerate(batch, start=1))},
            ],
            temperature=0.2,
            max_tokens=2000,
            timeout_seconds=240,
            workload="reasoning",
            schema=SCHEMA,
        )
        for key in FIELD_LABELS:
            value = str(result.get(key, "") or "").strip()[:160]
            if value and not card[key] and not copies_source(value, compact):
                card[key] = value
        for item in result.get("techniques", []) if isinstance(result.get("techniques"), list) else []:
            if not isinstance(item, dict):
                continue
            title, how, when = (str(item.get(key, "") or "").strip()[:140] for key in ("name", "how", "when"))
            proof = verify_quote("\n".join(batch), item.get("quote"))
            if not title or not how or not proof["verified"] or copies_source(f"{title}{how}{when}", compact):
                continue
            if all(title != known["name"] for known in techniques):
                techniques.append({"name": title, "how": how, "when": when, "quote": proof["quote"][:80]})
        avoid.extend(
            str(item).strip()[:100] for item in result.get("avoid", []) or []
            if str(item).strip() and not copies_source(str(item), compact)
        )
    if not techniques:
        raise ValueError("没有得到可以核对的写法，请换一段更完整的样文再试")
    return {
        "id": uuid.uuid4().hex[:12],
        "name": name or "样文",
        "kind": "own" if source_ids == [OWN_BOOK] else "reference",
        "enabled": False,
        **card,
        "techniques": techniques[:MAX_TECHNIQUES],
        "avoid": list(dict.fromkeys(avoid))[:4],
        "rule_check": rule_check(segments),
        "segments": len(segments),
        "created_at": utc_now(),
    }


def active_cards(project: dict[str, Any]) -> list[dict[str, Any]]:
    cards = project.get("craft_studies")
    return [item for item in (cards if isinstance(cards, list) else []) if isinstance(item, dict) and item.get("enabled")]


def render_craft_cards(project: dict[str, Any]) -> str:
    """The techniques in use, for the writer; quotes and source names stay out."""
    lines: list[str] = []
    for card in active_cards(project)[:2]:
        lines.extend(f"{label}：{card[key]}" for key, label in FIELD_LABELS.items() if card.get(key))
        lines.extend(
            f"技法·{item.get('name', '')}：{item.get('how', '')}" + (f"（适合：{item['when']}）" if item.get("when") else "")
            for item in card.get("techniques", [])
        )
        lines.extend(f"避免：{item}" for item in card.get("avoid", []))
    text = ""
    for line in dict.fromkeys(lines):
        if len(text) + len(line) > CARD_CHARS:
            break
        text += f"- {line}\n"
    return f"本章挑最合适的一两种来用，不要全部套上：\n{text}".strip() if text else ""


def render_structure_hints(project: dict[str, Any]) -> str:
    """Only what helps staging, for the planner."""
    return "\n".join(
        f"- {FIELD_LABELS[key]}：{card[key]}"
        for card in active_cards(project)[:2] for key in ("structure", "information", "endings") if card.get(key)
    )
