"""Every volume's beat sheet has to reach the project, not only the first one's."""
from __future__ import annotations

import asyncio

from app.api import container
from app.storage.project_store import ProjectStore


def _volume(number: int, start: int) -> dict:
    return {
        "id": f"v{number}", "number": number, "title": f"第{number}卷的事", "chapter_start": start, "chapter_end": start + 1,
        "goal": f"第{number}卷的目标", "conflict": "债主催逼", "synopsis": "", "turning_points": [], "chapters": [],
    }


def test_the_second_volume_keeps_its_beats_and_plans_its_routes_from_them(monkeypatch, tmp_path):
    store = ProjectStore(tmp_path / "volumes.db")
    monkeypatch.setattr(container, "store", store)
    project = store.create("两卷")
    project["planning"] = {"master": {"theme": "记忆"}, "volumes": [_volume(1, 1), _volume(2, 3)]}
    project = store.save(project["id"], project, reason="fixture")

    async def beats(_project, volume):
        return [
            {"number": number, "date": f"定波七年七月初{number}", "event": f"第{number}天塘上出的事", "method": "动手做成",
             "reader_learns": "", "climax": False, "turns": [], "duties": []}
            for number in range(volume["chapter_start"], volume["chapter_end"] + 1)
        ], []

    async def route(_project, volume, number, _done):
        beat = next(item for item in volume["beats"] if item["number"] == number)
        return {
            "number": number, "title": f"第{number}日", "goal": beat["event"], "conflict": f"第{number}章的阻力",
            "turning_point": f"第{number}章的转折", "ending_hook": f"第{number}章的钩子",
            "must_keep": [], "must_avoid": [], "story_date": beat["date"],
        }, []

    async def stop_before_writing(_body):
        raise RuntimeError("只测规划，不写正文")

    monkeypatch.setattr(container, "director_volume_beats", beats)
    monkeypatch.setattr(container, "director_plan_chapter_route", route)
    monkeypatch.setattr(container, "chapter_plan", stop_before_writing)
    task = store.create_director_task(project["id"], {
        "phase": "volumes", "message": "", "events": [], "completed_chapters": 0, "quality_debts": [], "planning_debts": [],
        "config": {"target_words": 300, "quality_threshold": 80, "max_revision_attempts": 0, "continue_on_quality_debt": True},
    })
    asyncio.run(container._run_auto_director(task["id"]))

    task, project = store.get_director_task(task["id"]), store.get(project["id"])
    assert task["phase"] == "chapters", task.get("error")
    for volume in project["planning"]["volumes"]:
        assert [item["number"] for item in volume["beats"]] == [volume["chapter_start"], volume["chapter_end"]]
        assert [item["story_date"] for item in volume["chapters"]] == [item["date"] for item in volume["beats"]]
    assert len(project["chapters"]) == 4
