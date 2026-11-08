"""Middle-window metrics and first-vs-last-third chapter signals."""
from __future__ import annotations

from app.evaluation.longform import chapter_curve, chapter_rows, evaluate_project, middle_metrics


def _book() -> dict:
    calm = "她推门进屋，点亮油灯，把账册放在桌上。窗外的雨停了。\n" * 20
    tired = ("仿佛一切都静止了。\n他深吸一口气。\n像被雷击中一样。\n嘴角勾起一抹笑。\n") * 20
    chapters = [{"id": f"c{i}", "title": f"第{i}章", "content": calm} for i in range(1, 7)]
    chapters += [{"id": f"c{i}", "title": f"第{i}章", "content": tired} for i in range(7, 10)]
    return {"id": "p", "chapters": chapters, "memory": {}}


def test_middle_window_counts_only_located_conflicts():
    project = _book()
    rows = chapter_rows(project)
    conflicts = [{"chapter": 5, "category": "人物记忆"}, {"chapter": 1, "category": "人物记忆"}]
    middle = middle_metrics(rows, conflicts, [])
    assert middle["conflicts"] == 1 and 4 <= middle["from_chapter"] <= middle["to_chapter"] <= 6


def test_curve_flags_late_decline_and_report_includes_it():
    project = _book()
    curve = chapter_curve(project, chapter_rows(project), [], [])
    assert len(curve["points"]) == 9
    assert {"simile_per_1k", "single_sentence_paragraphs", "slop_per_1k"} <= set(curve["worsening"])
    report = evaluate_project(project, include_derived=False)
    assert "middle" in report["metrics"] and "chapter_curve" in report["metrics"]
    assert any(card["key"] == "middle_conflict_rate" for card in report["cards"])
