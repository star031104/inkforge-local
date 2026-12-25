"""上下文查看器: what the writer was really given for a chapter.

Reads a stored prompt snapshot; nothing is rebuilt, so the report shows the
context that produced the text even after the project has changed.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.chapter_boundary import PREVIOUS_ENDING_TITLE

# The cached prefixes are sent under 【name】 instead of a ``##`` heading.
PREFIXES = ("稳定项目前缀", "稳定章节前缀")
GROUPS: dict[str, tuple[str, ...]] = {
    "本章任务": ("章节合同", "本章执行计划", "本次任务", "本章作者临时注", "章节场景契约"),
    "衔接": (PREVIOUS_ENDING_TITLE, "续写边界锚点", "当前章节与最近正文", "待承接的章末钩子"),
    "前情": (
        "全书滚动进展", "最近章节摘要", "相关长期记忆", "待确认连续性备注", "系列前作回顾（已发生，只作背景，不得改写）",
        "前文回查摘录（原文，仅用于核对前后一致，不得照抄）",
    ),
    "人物": (
        "人物权威状态", "人物与读者知情边界", "物品与伤势状态", "事件溯源人物与关系状态", "本场人物对白范例",
        "对白演出素材", "同人角色原作正典锁",
    ),
    "伏笔": ("伏笔与暗线治理议程",),
    "写法": (
        "样本文风约束", "参考写法", "原文局部文风指纹", "文笔执行简报", "激活写作 Skills", "描写去重复约束",
        "近期反复出现的小问题", "跨书审校经验提示", "作者确认的写作偏好",
    ),
}
OTHER_GROUP = "设定与规则"
STATUS = {"included": "已发送", "trimmed": "已裁剪", "omitted": "没有发送"}


def _group(name: str) -> str:
    return next((group for group, names in GROUPS.items() if name in names), OTHER_GROUP)


def _section_texts(messages: Any, names: list[str]) -> dict[str, str]:
    """Split the sent messages back into the sections they were joined from."""
    known = set(names)
    texts: dict[str, list[str]] = {}
    for message in messages if isinstance(messages, list) else []:
        current = ""
        for line in str(message.get("content", "")).split("\n"):
            heading = re.fullmatch(r"## (.+)", line) or re.fullmatch(rf"【({'|'.join(PREFIXES)})】", line)
            if heading and heading.group(1) in known:
                current = heading.group(1)
                texts.setdefault(current, [])
            elif current:
                texts[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in texts.items()}


def context_report(snapshot: dict[str, Any]) -> dict[str, Any]:
    diagnostics = snapshot.get("diagnostics") if isinstance(snapshot.get("diagnostics"), dict) else {}
    recorded = [item for item in diagnostics.get("sections", []) if isinstance(item, dict)]
    texts = _section_texts(snapshot.get("messages"), [str(item.get("name", "")) for item in recorded])
    sections = []
    for item in recorded:
        name = str(item.get("name", ""))
        sent = bool(texts.get(name)) and item.get("status") != "omitted"
        sections.append({
            "name": name,
            "group": _group(name),
            "status": STATUS.get(str(item.get("status", "")), "已发送") if sent else STATUS["omitted"],
            "tokens": int(item.get("tokens_after") or 0) if sent else 0,
            "tokens_before": int(item.get("tokens_before") or 0),
            "reason": str(item.get("reason", "") or ""),
            "required": bool(item.get("required")),
            "content": texts.get(name, ""),
        })
    total = sum(item["tokens"] for item in sections) or 1
    order = [*GROUPS, OTHER_GROUP]
    groups = []
    for group in order:
        members = [item for item in sections if item["group"] == group]
        if members:
            tokens = sum(item["tokens"] for item in members)
            groups.append({"name": group, "tokens": tokens, "share": round(tokens / total, 3), "sections": members})
    mode = str((snapshot.get("request") or {}).get("mode", ""))
    return {
        "id": snapshot.get("id", ""),
        "chapter_id": snapshot.get("chapter_id", ""),
        "created_at": snapshot.get("created_at", ""),
        "reason": snapshot.get("reason", ""),
        "model": str((diagnostics.get("runtime") or {}).get("model", "")),
        "estimated_tokens": int(diagnostics.get("estimated_tokens", 0) or 0),
        "groups": groups,
        "notes": _notes(sections, mode),
        "budget_warnings": [str(item) for item in diagnostics.get("budget_warnings", [])],
    }


def _notes(sections: list[dict[str, Any]], mode: str) -> list[str]:
    """The gaps that most often explain a chapter going wrong."""
    sent = {item["name"] for item in sections if item["content"]}
    notes = []
    if mode in {"instruction", "continue"}:
        if "章节合同" not in sent:
            notes.append("没有章节合同：写手不知道这一章必须完成什么")
        if not sent & {PREVIOUS_ENDING_TITLE, "续写边界锚点"}:
            notes.append("没有上一章的真实结尾（第一章属于正常情况）")
        if not sent & {"全书滚动进展", "最近章节摘要"}:
            notes.append("没有前情概要（第一章属于正常情况）")
    notes.extend(f"必需内容没有发送：{item['name']}" for item in sections if item["required"] and not item["content"])
    notes.extend(f"内容因预算被裁剪：{item['name']}" for item in sections if item["status"] == STATUS["trimmed"])
    return notes[:10]


def compare_reports(left: dict[str, Any], right: dict[str, Any]) -> list[dict[str, Any]]:
    """Section size changes from ``left`` to ``right``, largest first."""
    def sizes(report: dict[str, Any]) -> dict[str, int]:
        return {item["name"]: item["tokens"] for group in report["groups"] for item in group["sections"]}

    before, after = sizes(left), sizes(right)
    rows = [
        {"name": name, "before": before.get(name, 0), "after": after.get(name, 0)}
        for name in dict.fromkeys([*before, *after])
        if before.get(name, 0) != after.get(name, 0)
    ]
    return sorted(rows, key=lambda item: -abs(item["after"] - item["before"]))[:15]
