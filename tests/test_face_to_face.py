"""Whoever has waited for something and comes himself does not go home without a word about it."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.planning.face_to_face import still_to_hand_over
from app.planning.plan_review import NOT_GIVEN, REVIEW_SYSTEM, improve_plan, review_plan
from app.planning.scenes import normalize_scenes
from app.storage.schema.project import ensure_project_defaults

PROMISED = {
    "code": "K1", "what": "抄好药方全本，送到南门茶棚", "who": "陆安", "to": "秦婶", "status": "open", "due": "",
    "progress": "药方全本昨夜已抄好，压在柜台底下，雨大没有送去南门茶棚", "chapter_number": 1, "set_chapter": 1,
}


def _scene(who: str, choice: str, outcome: str, **extra: str) -> dict:
    return {
        "when": "上午", "place": "药铺", "want": f"陆安想让{who}答应今晚不进山", "obstacle": f"{who}不信他看的天色", "choice": choice, "outcome": outcome,
        "by": "", "starts": who, "cost": "他把唯一一盏灯借了出去", "size": "普通", "tells": "", **extra,
    }


SCENES = [_scene("伙计", "陆安把灯借给他", "伙计留在铺子里"), _scene("秦婶", "陆安说方子抄好了，在柜台底下", "秦婶答应今晚不进山")]


def _project(**matter: str) -> dict:
    return ensure_project_defaults({
        "title": "药铺", "characters": [{"name": "陆安", "importance": "main"}, {"name": "秦婶"}, {"name": "伙计"}],
        "chapters": [{"id": "one", "title": "雨夜", "content": "他抄了一夜。"}, {"id": "two", "title": "来人", "content": ""}],
        "memory": {"matters": [PROMISED | matter]},
    })


def _plan(scenes: list[dict]) -> dict:
    return {"goal": "秦婶答应今晚不进山", "key_choice": "陆安把灯借出去，自己摸黑", "scenes": normalize_scenes(scenes)}


def test_the_thing_lies_ready_and_she_goes_home_without_it():
    found = still_to_hand_over(_project(), 1, normalize_scenes(SCENES))
    assert found.startswith("秦婶等着陆安办的这件事：抄好药方全本") and "第 2 场里秦婶自己来了" in found
    assert [item["kind"] for item in review_plan(_project(), 1, _plan(SCENES), 1200)].count(NOT_GIVEN) == 1 and f"“{NOT_GIVEN}”" in REVIEW_SYSTEM


@pytest.mark.parametrize("progress", [
    "药方全本昨夜已抄好，压在柜台底下，雨大没有送去南门茶棚", "药方全本昨夜已抄好，压在柜台底下，因伙计守着门，未送南门茶棚",
])
def test_why_it_was_not_taken_to_her_is_no_reason_once_she_has_come(progress):
    """Shown the old reason, the model gave it a second time: she went home without it because somebody sat at the front door."""
    found = still_to_hand_over(_project(progress=progress), 1, normalize_scenes(SCENES))
    assert "药方全本昨夜已抄好，压在柜台底下）" in found
    assert not any(word in found for word in ("雨", "守着门", "没有送", "未送", "为什么"))
    line = next(line for line in REVIEW_SYSTEM.splitlines() if line.startswith(f"说“{NOT_GIVEN}”"))
    assert "交到他手里" in line and "不作数" in line and not any(word in line for word in ("给不成", "改到", "不肯"))


@pytest.mark.parametrize("said", [
    "秦婶把方子全本收进怀里", "秦婶不拿全本，说雨天带在身上要湿，改到明早让伙计送去",
    "陆安说全本这会儿给不成，掌柜在跟前，定十三由伙计送去", "全本约好明早送到茶棚",
    "他答全本抄好了还没有送。伙计守着门，改到十五由掌柜送去", "他答全本抄好了还没有送；雨里出不了门，十三他送",
])
def test_given_or_put_off_with_a_word_is_settled(said):
    scenes = deepcopy(SCENES)
    scenes[1]["outcome"] += f"；{said}"
    assert not still_to_hand_over(_project(), 1, normalize_scenes(scenes))


@pytest.mark.parametrize("matter", [
    {"status": "done"}, {"progress": "药方抄了一半，没有送去"}, {"what": "不把药方交给外人看"}, {"to": "掌柜"}, {"to": "陆安"},
])
def test_nobody_is_asked_about_what_is_not_ready_or_not_owed_to_who_is_there(matter):
    assert not still_to_hand_over(_project(**matter), 1, normalize_scenes(SCENES))
    assert not still_to_hand_over(_project(), 1, normalize_scenes(SCENES[:1])), "she is not there"


def test_sent_for_in_the_first_scene_she_is_there_in_the_second():
    scenes = deepcopy(SCENES)
    scenes[0]["choice"] = "陆安托伙计带话，请秦婶来铺子一趟"
    assert "第 2 场里秦婶自己来了" in still_to_hand_over(_project(), 1, normalize_scenes(scenes))


def test_who_is_to_go_where_on_that_day_is_another_matter():
    scenes = deepcopy(SCENES)
    scenes[1]["outcome"] = "她问起全本，他说在柜台底下。秦婶应下十八午前带六户人下山"
    assert still_to_hand_over(_project(), 1, normalize_scenes(scenes))


def test_the_plan_is_put_right_before_anything_is_written():
    async def completion(_settings, messages, **_options):
        user = messages[1]["content"]
        number = next(line.partition(".")[0] for line in user.splitlines() if f". {NOT_GIVEN}：" in line)
        return {"changes": [{"problem": int(number), "code": "2.outcome", "rewrite": "秦婶答应今晚不进山，把方子全本收进怀里带走"}]}, []

    plan = asyncio.run(improve_plan(_project(), 1, _plan(SCENES), 1200, completion))
    assert "收进怀里带走" in plan["scenes"][1]["outcome"] and plan["review"]["revised"]
    assert not any(item["kind"] == NOT_GIVEN for item in plan["review"]["findings"])
