"""The one he has told who he is does not drop out of the book before it closes."""
from __future__ import annotations

from copy import deepcopy

import pytest

from app.planning.reader_tasks import reader_note, reader_tasks
from app.planning.scenes import normalize_scenes
from app.story.chapter_contract import build_contract
from app.planning.plan_review import FAREWELL, REVIEW_SYSTEM, review_plan
from app.story.last_meeting import LAST_MEETING, last_meeting, met, only_business, whom_he_told

TOLD = {"scene": 2, "who": "陆七", "to": "柳三娘", "lead": True, "own": True, "what": "军报是他拆的"}
SCENES = [
    {"when": "天没亮", "place": "驿站门口", "choice": "陆七交回号牌", "outcome": "曹驿丞收了号牌，放他出门"},
    {"when": "辰时", "place": "渡口", "want": "柳三娘等着还他一样东西", "choice": "陆七接过柳三娘那只旧水囊", "outcome": "船离了岸"},
]


def _project(*rows: dict, target: int = 9) -> dict:
    chapters = [{"id": str(number), "title": f"第{number}程", "content": "陆七把马喂了。陆七锁上门。陆七睡了。"} for number in range(1, 9)]
    chapters[5]["plan"] = {"confided": list(rows)}
    chapters.append({"id": "9", "title": "渡口", "content": ""})
    return {
        "chapters": chapters, "narrative": {"target_chapters": target}, "settings": {}, "memory": {},
        "characters": [{"name": name, "importance": "main" if name == "陆七" else "side"} for name in ("陆七", "柳三娘", "曹驿丞")],
    }


def test_the_last_chapter_owes_the_two_of_them_a_meeting():
    line = last_meeting(_project(TOLD), 8)
    assert line.startswith(f"{LAST_MEETING}，柳三娘：陆七没有对人说过的那件事，头一个说给了柳三娘（第6章）。")
    assert "有一样就够：一两句只有他们两个人懂的话，或者前面写过的一样东西递到手里，临时捡来的不算" in line
    assert whom_he_told(_project(TOLD), 8) == ("柳三娘", 6)
    assert last_meeting(_project(TOLD), 7) == "", "the book goes on"
    assert last_meeting(_project(TOLD, target=0), 8) == "", "nobody knows how long it is to be"


@pytest.mark.parametrize("rows", [
    [],
    [TOLD | {"lead": False, "who": "曹驿丞"}],  # somebody else has spoken up
    [TOLD | {"own": False}],  # what he has seen, and not who he is
    [TOLD | {"to": "看热闹的人"}],
])
def test_where_he_has_told_nobody_there_is_nobody_to_meet(rows):
    assert last_meeting(_project(*rows), 8) == ""


def test_her_scene_has_it_and_the_contract_asks_for_it():
    project = _project(TOLD)
    line = last_meeting(project, 8)
    plan = {"goal": "陆七上船", "scenes": deepcopy(SCENES), "owed": [line]}
    chapter = {**project["chapters"][8], "plan": plan}
    project["chapters"][8] = chapter
    task = next(task for task in reader_tasks(project, 8, chapter) if task.text == line)
    page = "柳三娘站在渡口。\n“水囊还你。”\n柳三娘没有问他去哪里。"
    assert task.told(page) and not task.told("有人提起柳三娘。") and met(line, page) == 1
    scenes = normalize_scenes(plan["scenes"])
    assert reader_note(project, 8, chapter, scenes, 2) == f"这一场里还要写到：{line}。" and line not in reader_note(project, 8, chapter, scenes, 1)
    assert [item["text"] for item in build_contract(chapter)["tasks"] if item["kind"] == "还没有交代"] == [line]


ASKED = [
    {"choice": "陆七把债认在自己名下，不转给柳三娘", "outcome": "债主收了欠据", "want": "", "obstacle": "", "cost": ""},
    {"choice": "陆七只问那桩案子销了没有，柳三娘答一句就走", "outcome": "柳三娘说案子销了，转身回了渡口", "want": "", "obstacle": "", "cost": ""},
]


@pytest.mark.parametrize(("scene", "said"), [
    ({}, True),
    ({"cost": "柳三娘把那截缰绳塞进他手里"}, False),
    ({"choice": "陆七接过柳三娘那只旧水囊"}, False),
    ({"outcome": "柳三娘替他把号牌系在腰上，没有说话"}, False),
    ({"tells": "柳三娘只把“渡口的灯我自己添”再说一遍，说完先走"}, False),  # what they said to each other before
    ({"tells": "柳三娘说“销了”"}, True),
])
def test_the_last_meeting_is_no_question_of_the_office(scene, said):
    """He asked whether the bond was in the file, she said it was: the clerk could have told him."""
    scenes = [ASKED[0], ASKED[1] | scene]
    found = only_business(_project(TOLD), 8, scenes)
    assert bool(found) == said and ("第 2 场是柳三娘在这本书里的最后一面" in found) == said
    assert only_business(_project(TOLD), 7, scenes) == only_business(_project(), 8, scenes) == only_business(_project(TOLD), 8, []) == ""


def test_whoever_reads_the_plan_is_told():
    project, plan = _project(TOLD), {"goal": "陆七上船", "scenes": ASKED}
    assert FAREWELL in [item["kind"] for item in review_plan(project, 8, plan, 3000)] and f"说“{FAREWELL}”的" in REVIEW_SYSTEM
    warm = {**plan, "scenes": [ASKED[0], ASKED[1] | {"cost": "柳三娘把那截缰绳塞进他手里"}]}
    assert FAREWELL not in [item["kind"] for item in review_plan(project, 8, warm, 3000)]


def test_the_scene_that_only_speaks_of_her_is_not_the_meeting():
    """不转给柳三娘 stood in the first scene three times; she came in the second, once."""
    spoken_of = {"choice": "陆七不把债推给柳三娘", "outcome": "欠据挂着，不转柳三娘", "cost": "", "tells": "债不落到柳三娘头上"}
    assert "第 2 场" in only_business(_project(TOLD), 8, [spoken_of, {"choice": "陆七点了点头", "outcome": "柳三娘说案子销了"}])
    assert only_business(_project(TOLD), 8, [spoken_of, {"choice": "陆七上船", "outcome": "船离了岸"}]) == "", "that she is missing is somebody else's to say"
    assert only_business(_project(TOLD), 8, [spoken_of, {"choice": "陆七上船", "outcome": "柳三娘先走", "tells": "柳三娘只说“水囊里是新添的”"}]) == ""
