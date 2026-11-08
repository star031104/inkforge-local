"""Chapter × character / thread matrix flags long absences."""
from __future__ import annotations

from app.story.planning_matrix import build_planning_matrix


def test_matrix_marks_presence_plans_and_alerts():
    chapters = [{"id": f"c{i}", "title": f"第{i}章", "content": ("沈鸢走过渡口。" if i in (1, 2) else "雨下着。") + "正文" * 10}
                for i in range(1, 11)]
    chapters[9]["content"] = ""
    chapters[9]["route"] = {"goal": "沈鸢回到渡口", "thread_actions": ["推进：师父为何诈死"]}
    project = {
        "chapters": chapters,
        "characters": [{"name": "沈鸢", "importance": "main"}, {"name": "老周", "importance": "supporting"}],
        "memory": {"plot_threads": [{"title": "师父为何诈死", "status": "open", "created_chapter_number": 1}],
                   "hook_ledger": []},
    }
    matrix = build_planning_matrix(project)
    shen = next(item for item in matrix["characters"] if item["name"] == "沈鸢")
    assert shen["cells"]["1"] == "written" and shen["cells"]["10"] == "planned"
    assert shen["absent_chapters"] == 7 and shen["alert"] is True
    assert matrix["alerts"]["characters"] == ["沈鸢"]
    thread = matrix["threads"][0]
    assert thread["cells"]["1"] == "planted" and thread["cells"]["10"] == "planned"
    assert matrix["written_upto"] == 9
