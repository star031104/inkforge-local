"""Realm ladder regressions / jumps and payoff pacing are checked from the book's data."""
from __future__ import annotations

from app.story.power_system import character_levels, check_power_system, payoff_gap_issue


def _project(**power) -> dict:
    return {
        "genre": "修仙",
        "governance": {"power_system": {"levels": ["炼气", "筑基", "金丹", "元婴", "化神"], **power}},
        "characters": [{"name": "林远", "power_level": "炼气"}],
        "chapters": [
            {"id": "c1", "content": "林远在后山苦修三月，终于突破至筑基。"},
            {"id": "c2", "content": "林远以筑基修为与人交手，险胜一场。"},
            {"id": "c3", "content": ""},
        ],
    }


def test_levels_fold_from_setting_and_accepted_chapters():
    levels = character_levels(_project(), 2)
    assert levels["林远"]["label"] == "筑基" and levels["林远"]["chapter"] == 1


def test_regression_without_reason_is_high_and_explained_regression_is_fine():
    project = _project()
    issues = check_power_system(project, 2, "林远运起炼气期的微弱灵力，勉强挡下一击。")
    assert issues and issues[0]["severity"] == "high" and "倒退" in issues[0]["message"]
    assert check_power_system(project, 2, "林远被废去修为，境界跌落回炼气。") == []


def test_multi_level_jump_needs_build_up():
    issues = check_power_system(_project(), 2, "一夜之间，林远竟直接突破到元婴！")
    assert any(item["severity"] == "medium" and "跨过" in item["message"] for item in issues)
    assert check_power_system(_project(max_jump=3), 2, "林远突破到元婴。") == []


def test_disabled_without_levels():
    project = _project()
    project["governance"]["power_system"] = {}
    assert check_power_system(project, 2, "林远运起炼气期的灵力。") == []


def test_payoff_gap_hint_for_web_genres():
    project = {"genre": "玄幻", "governance": {}, "chapters": [
        {"content": "他赢下了比试，扬眉吐气。"}, {"content": "雨夜赶路。"}, {"content": "继续赶路。"}, {"content": "还在赶路。"},
    ]}
    hint = payoff_gap_issue(project, 4, "仍旧赶路，无事发生。")
    assert hint and hint[0]["severity"] == "low" and hint[0]["category"] == "爽点节奏"
    assert payoff_gap_issue({**project, "genre": "现实"}, 4, "无事发生。") == []


def test_common_breakthrough_phrasings_are_recognised():
    project = _project()
    project["chapters"][0]["content"] = "那一夜，林远终于筑基成功。"
    project["chapters"][1]["content"] = "三年后林远结成金丹。"
    assert character_levels(project, 2)["林远"]["label"] == "金丹"


def test_refined_quarantined_chapter_status_is_repaired():
    from app.storage.schema.project import ensure_project_defaults

    project = ensure_project_defaults({"chapters": [
        {"id": "a", "content": "正文", "memory_status": "quarantined",
         "execution": {"status": "accepted", "refined_by_ai": True}},
        {"id": "b", "content": "正文", "memory_status": "quarantined", "execution": {"status": "failed"}},
    ]})
    assert [c["memory_status"] for c in project["chapters"]] == ["committed", "quarantined"]
