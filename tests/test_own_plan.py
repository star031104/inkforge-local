"""What the author has planned or changed himself is what the chapter is written from."""
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import pytest

from app.api import container
from app.planning.scenes import normalize_scenes, scene_beat
from app.story.chapter_contract import plan_itself
from app.story.own_plan import MARK, said_of, stands, wish_of, with_his_wish
from tests.test_p0_continuity_and_audit import _run, book  # noqa: F401 - the fixture

ROOT = Path(__file__).resolve().parents[1]
MINE = {"goal": "作者自己排的这一章", "conflict": "没有船", MARK: {"after": 1, "edited": False, "wish": "写他在台阶下也够得着的地方"}}


def _project(plan: dict, **chapter) -> dict:
    return {"chapters": [{"id": "a", "content": "正文"}, {"id": "b", "content": "", "plan": plan, **chapter}]}


@pytest.mark.parametrize(("mark", "chapter", "holds"), [
    ({"after": 1}, {}, True),
    ({"after": 0}, {}, False),  # a chapter has been written since
    ({"after": 0, "edited": True}, {}, True),  # by hand counts whenever it was
    ({"after": 1}, {"plan_stale": {"by": 1}}, False),
    ({"after": 1}, {"content": "已经写了"}, False),
    (None, {}, False),
    ("坏数据", {}, False),
])
def test_when_his_plan_stands(mark, chapter, holds):
    assert stands(_project({"goal": "去渡口", MARK: mark}, **chapter), 1) is holds
    assert stands(_project({"goal": "", MARK: mark}), 1) is False
    assert stands(_project(None), 1) is False


def test_what_he_asked_for_is_taken_along_and_is_nothing_to_write_down():
    old = {"plan": MINE}
    assert wish_of(old) == "写他在台阶下也够得着的地方" and wish_of({"plan": None}) == ""
    assert with_his_wish({"goal": "新的"}, old) == {"goal": "新的", MARK: {"wish": "写他在台阶下也够得着的地方"}}
    assert with_his_wish({"goal": "新的"}, {}) == {"goal": "新的"}
    assert MARK not in plan_itself(MINE) and "goal" in plan_itself(MINE)
    late = _project({"goal": "去渡口", MARK: {"after": 0, "edited": True}})
    assert said_of(late, 1).startswith("第 2 章：照你改过的计划写，不重排（改的时候前面写到第 0 章，后来又写了 1 章")
    assert said_of(_project(MINE), 1) == "第 2 章：照你自己排的计划写，不重排"


@pytest.mark.parametrize("after", [0, 5])
def test_the_director_writes_from_it(book, monkeypatch, after):  # noqa: F811
    """After a pause he had the first chapter planned the way he wanted it, and the director planned it over again."""
    store, project, _replanned, _seen = book
    asked = []

    async def plan(body):
        asked.append((body.chapter_id, body.instruction))
        return {"goal": "导演排的计划"}

    monkeypatch.setattr(container, "chapter_plan", plan)
    project = store.get(project["id"])
    project["chapters"][0]["plan"] = {**MINE, MARK: {**MINE[MARK], "after": after}}
    project = store.save(project["id"], project, reason="chapter-plan")
    task = _run(store, project)
    first = store.get(project["id"])["chapters"][0]
    messages = [event["message"] for event in store.get_director_task(task["id"])["events"]]
    assert first["content"]
    if after == 0:
        assert first["plan"]["goal"] == "作者自己排的这一章" and "c1" not in [chapter for chapter, _said in asked]
        assert "第 1 章：照你自己排的计划写，不重排" in messages
    else:
        [said] = [said for chapter, said in asked if chapter == "c1"]
        assert first["plan"]["goal"] == "导演排的计划" and said.endswith("作者对这一章的要求：写他在台阶下也够得着的地方")
        assert wish_of(first) and not any("自己排的计划" in message for message in messages)
    assert all("作者对这一章的要求" not in said for chapter, said in asked if chapter != "c1")


def test_the_page_reads_the_lines_the_way_the_app_writes_them():
    """The lines on the page are made here and read back there: both have to mean the same."""
    scenes = normalize_scenes([
        {"when": "六月初三清早", "place": "驿站门口", "want": "领马；还要一副鞍", "obstacle": "驿丞不给", "choice": "陆七押下号牌", "outcome": "马牵出来了",
         "by": "驿丞点了头", "cost": "号牌留下", "tells": "他走不远", "size": "过场", "starts": "驿丞"},
        {"when": "傍晚", "choice": "陆七上船", "outcome": "船离了岸"},
    ])
    script = (
        "globalThis.window=globalThis;require('node:vm').runInThisContext(require('node:fs').readFileSync(process.argv[1],'utf8'));"
        "const [lines,scenes]=JSON.parse(process.argv[2]);console.log(JSON.stringify(lines.map((line,at)=>inkforgeOwnPlan.sceneOf(line,scenes[at]))))"
    )
    try:
        done = subprocess.run(
            ["node", "-e", script, str(ROOT / "static/js/features/planning/own-plan.js"), json.dumps([list(map(scene_beat, scenes)), scenes])],
            capture_output=True, text=True, encoding="utf-8", timeout=60, check=False,
        )
    except FileNotFoundError:
        pytest.skip("node 没有安装")
    assert done.returncode == 0, done.stderr[-400:]
    assert normalize_scenes(json.loads(done.stdout)) == scenes


def test_the_page_marks_what_is_his():
    source = (ROOT / "static/js/features/planning/planning.js").read_text(encoding="utf-8")
    assert source.count("inkforgeOwnPlan.mark(") == 3 and "inkforgeOwnPlan.scenesOf(" in source
    page = (ROOT / "static/index.html").read_text(encoding="utf-8")
    assert page.index("planning/own-plan.js") < page.index("planning/planning.js")
