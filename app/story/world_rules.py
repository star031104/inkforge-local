"""Executable world rules: trigger / cost / failure / forbidden on world entries.

novel-studio keeps mechanisms as data with triggers, costs and failure
conditions rather than prose.  A world-book entry may carry an optional
``rule`` object::

    {"trigger": ["血契"],            # words that mean the mechanism is used
     "cost": "折寿三年",              # what using it costs (for prompts/critics)
     "cost_terms": ["折寿", "咳血"],  # at least one must appear near a use
     "failure": "契主死亡则反噬",       # failure condition (prompts/critics)
     "forbidden": ["白昼"],           # must never co-occur with the trigger
     "window": 2}                     # sentences around a use searched for cost

Checks are deterministic and run on the draft: a forbidden co-occurrence is
a high-severity world-rule violation; a use with no visible cost nearby is a
medium one.  The rule text is also rendered for the world-rule critic and the
preflight, so the model sees the same constraints the checker enforces.
"""
from __future__ import annotations

import re
from typing import Any

SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?")


def _terms(value: Any) -> list[str]:
    if isinstance(value, str):
        value = re.split(r"[,，、\n]+", value)
    return [str(item).strip() for item in value or [] if str(item).strip()]


def rule_of(entry: dict[str, Any]) -> dict[str, Any] | None:
    raw = entry.get("rule")
    if not isinstance(raw, dict) or not entry.get("enabled", True):
        return None
    trigger = _terms(raw.get("trigger")) or [key for key in _terms(entry.get("keys")) if not key.startswith("/")]
    rule = {
        "title": str(entry.get("title", "")),
        "trigger": trigger,
        "cost": str(raw.get("cost", "") or "").strip(),
        "cost_terms": _terms(raw.get("cost_terms")),
        "failure": str(raw.get("failure", "") or "").strip(),
        "forbidden": _terms(raw.get("forbidden")),
        "window": max(0, min(5, int(raw.get("window", 2) or 2))),
    }
    if not rule["trigger"] or not (rule["cost_terms"] or rule["forbidden"] or rule["cost"] or rule["failure"]):
        return None
    return rule


def world_rules(project: dict[str, Any]) -> list[dict[str, Any]]:
    return [rule for entry in project.get("world_entries", []) or [] if isinstance(entry, dict) and (rule := rule_of(entry))]


def render_world_rules(project: dict[str, Any], text: str = "") -> str:
    """Rules whose trigger appears in ``text`` (all rules when ``text`` is empty)."""
    lines = []
    for rule in world_rules(project):
        if text and not any(term in text for term in rule["trigger"]):
            continue
        parts = [f"【规则·{rule['title']}】触发：{'、'.join(rule['trigger'])}"]
        if rule["cost"]:
            parts.append(f"代价：{rule['cost']}")
        if rule["failure"]:
            parts.append(f"失败条件：{rule['failure']}")
        if rule["forbidden"]:
            parts.append(f"不得与之同时出现：{'、'.join(rule['forbidden'])}")
        lines.append("；".join(parts))
    return "\n".join(lines)


def check_world_rules(project: dict[str, Any], draft: str) -> list[dict[str, Any]]:
    rules = world_rules(project)
    if not rules or not draft:
        return []
    sentences = [match.group(0).strip() for match in SENTENCE.finditer(draft) if match.group(0).strip()]
    issues: list[dict[str, Any]] = []
    for rule in rules:
        uses = [index for index, sentence in enumerate(sentences) if any(term in sentence for term in rule["trigger"])]
        if not uses:
            continue
        for index in uses:
            sentence = sentences[index]
            clash = [term for term in rule["forbidden"] if term in sentence]
            if clash:
                issues.append({
                    "severity": "high", "category": "世界规则",
                    "message": f"违反「{rule['title']}」：{'、'.join(rule['trigger'][:2])}与{'、'.join(clash)}同时出现",
                    "suggestion": "改写场景，避开禁止条件，或交代规则为何此时失效",
                    "evidence": [sentence[:60]], "source": "world_rule",
                })
                break
        if rule["cost_terms"]:
            paid = any(
                any(term in " ".join(sentences[max(0, index - rule["window"]): index + rule["window"] + 1]) for term in rule["cost_terms"])
                for index in uses
            )
            if not paid:
                issues.append({
                    "severity": "medium", "category": "世界规则",
                    "message": f"使用了「{rule['title']}」却没有体现代价（{rule['cost'] or '、'.join(rule['cost_terms'])}）",
                    "suggestion": "在使用前后写出代价，或改用别的手段",
                    "evidence": [sentences[uses[0]][:60]], "source": "world_rule",
                })
    return issues
