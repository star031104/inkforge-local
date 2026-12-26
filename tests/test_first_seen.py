"""Whoever comes on stage for the first time is made known to the reader, not only named."""
from __future__ import annotations

from app.planning.reader_tasks import first_seen, reader_note, reader_tasks
from app.story.chapter_contract import build_contract
from app.story.lead_names import strangers_line

SPEC = "孟川醒来时成了书手宋九。原来的宋九欠赌坊四十贯。"


def _scene(choice: str, outcome: str, place: str = "潮房") -> dict:
    return {"when": "清早", "place": place, "want": "", "obstacle": "", "choice": choice, "outcome": outcome, "tells": ""}


def _project(*earlier: dict, timeline: list | None = None) -> dict:
    return {
        "production_spec": SPEC, "memory": {"timeline": timeline or []}, "planning": {"volumes": []},
        "characters": [
            {"name": "孟川", "aliases": ["宋九"], "role": "主角，水文观测员"},
            {"name": "廖三", "role": "赌坊收账的，左耳缺了一块", "description": "说哪天来就哪天来。"},
            {"name": "豆子", "role": "十一岁，崔守拙捡来的孩子，夜里挂灯"},
            {"name": "崔守拙", "role": "望潮台守台人", "appearance": "左眼瞎，手背全是旧疤"},
            {"name": "裴让之", "role": "司潮监巡使，暗中销毁潮簿的人"},
        ],
        "chapters": [*earlier, {"id": "now", "content": "", "plan": {}}],
    }


PLAN = {"scenes": [
    _scene("宋九低头抄历，廖三在门口报数目", "廖三把日子定在六月三十"),
    _scene("他上台去找崔守拙", "豆子在台上数台阶", "望潮台"),
    _scene("裴让之问他天气", "他只答了日子"),
]}


def test_everybody_new_on_stage_gets_a_line_in_the_order_they_come():
    lines = first_seen(_project(), 0, PLAN)
    assert [line[7:].partition("：")[0] for line in lines] == ["廖三", "崔守拙", "豆子"], "three at most, and never the lead"
    assert "他是谁（赌坊收账的）" in lines[0] and "孟川不认得他的话，先写看见的样子" in lines[0]
    assert "他是谁（崔守拙捡来的孩子）" in lines[2], "an age says nothing"


def test_what_a_card_hides_is_not_told():
    project = _project(timeline=[{"chapter_number": 1, "participants": ["廖三", "豆子", "崔守拙"]}])
    project["chapters"].insert(0, {"id": "before", "content": ""})
    (line,) = first_seen(project, 1, PLAN)
    assert line.startswith("书里头一次写到裴让之：读者要当场看明白他是谁、和眼前的事")


def test_whoever_was_there_before_is_not_introduced_again():
    before = {"id": "c1", "content": "廖三把借据摊开。廖三指了指日子。“崔守拙，崔守拙，崔守拙！”廖三走了。"}
    names = [line[7:].partition("：")[0] for line in first_seen(_project(before), 1, PLAN)]
    assert "廖三" not in names and "崔守拙" in names, "shouted for, not met"


def test_the_line_is_a_task_for_the_scene_he_comes_in():
    project = _project()
    chapter = project["chapters"][0]
    chapter["plan"] = {**PLAN, "introduce": first_seen(project, 0, PLAN)}
    tasks = [task["text"] for task in build_contract(chapter)["tasks"] if task["kind"] == "读者要知道"]
    assert len(tasks) == 3 and tasks[0].startswith("书里头一次写到廖三")
    scenes = PLAN["scenes"]
    assert "廖三" in reader_note(project, 0, chapter, scenes, 1) and "廖三" not in reader_note(project, 0, chapter, scenes, 2, "赌坊来收账的人左耳缺了一块。“廖三，赌坊的。”")
    task = next(task for task in reader_tasks(project, 0, chapter) if "崔守拙" in task.text)
    assert not task.told("他在望潮台上看见崔守拙。"), "the name of the place says nothing about the man"
    assert task.told("台上的老头左眼瞎了，手背上全是疤。有人喊他崔守拙。")


def test_a_lead_in_anothers_life_names_nobody_at_first_sight():
    assert strangers_line(_project()).startswith("孟川头一次见到的人，叙述里先写看得见的样子")
    assert strangers_line({**_project(), "production_spec": "孟川是个书手。"}) == ""
