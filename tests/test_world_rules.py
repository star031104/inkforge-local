"""Executable world rules: forbidden co-occurrence and visible cost."""
from __future__ import annotations

from app.planning.preflight import deterministic_conflicts
from app.story.world_rules import check_world_rules, render_world_rules


def _project() -> dict:
    return {"world_entries": [{
        "id": "w", "title": "血契", "keys": ["血契"], "enabled": True, "content": "以血立约",
        "rule": {"cost": "每用一次折寿三年", "cost_terms": ["折寿", "咳血"], "failure": "契主死亡即反噬", "forbidden": ["白昼"]},
    }, {"id": "x", "title": "普通设定", "keys": ["渡口"], "content": "南岸"}]}


def test_forbidden_and_missing_cost_are_flagged():
    issues = check_world_rules(_project(), "白昼之下，她发动了血契。敌人倒下。")
    severities = sorted(item["severity"] for item in issues)
    assert severities == ["high", "medium"]


def test_cost_nearby_satisfies_rule_and_untriggered_rules_are_silent():
    assert check_world_rules(_project(), "夜里她发动血契。随即咳血不止。") == []
    assert check_world_rules(_project(), "她在渡口等船。") == []


def test_rules_render_for_critics_and_preflight():
    text = render_world_rules(_project(), "血契")
    assert "代价：每用一次折寿三年" in text and "白昼" in text
    project = {**_project(), "planning": {"volumes": [{"id": "v", "chapters": [
        {"number": 3, "title": "正午决战", "goal": "白昼当众以血契逼供", "conflict": "", "turning_point": "", "ending_hook": ""},
    ]}]}}
    conflicts = deterministic_conflicts(project)
    assert any(item["kind"] == "rule" and "血契" in item["detail"] for item in conflicts)
