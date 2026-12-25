"""A new person does not get a name that sounds like somebody else's."""
from __future__ import annotations

from app.storage.schema.project import ensure_project_defaults
from app.story.names_apart import keep_apart, later_people, look_alikes, names_taken, render_later_people

CLERK = "主事周德贵把抄样推过来。“快些。”周德贵说。老周从不多话，周主事的印却按得很重。钟四娘在门外等。"


def _project(**extra) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "潮", "characters": [{"id": "a", "name": "孟川", "aliases": ["宋九"]}, {"id": "b", "name": "钟四娘"}],
        "planning": {"master": {"mystery_answers": [{
            "question": "谁推的", "truth": "闸官周德海推的", "newcomers": [{"name": "周德海", "identity": "闸官"}],
        }]}},
        "chapters": [{"id": f"c{n}", "title": f"第{n}章", "content": ""} for n in range(1, 5)], **extra,
    })


def test_a_clerk_named_like_the_culprit_gets_another_surname_everywhere():
    project = _project()
    text, changes = keep_apart(project, 0, CLERK)
    [(old, new, like)] = changes
    assert (old, like) == ("周德贵", "周德海") and new.endswith("德贵") and not new.startswith("周")
    assert "周" not in text and f"老{new[0]}从不多话，{new[0]}主事的印" in text and "钟四娘" in text
    assert keep_apart(project, 0, CLERK)[0] == text, "the same name every time"
    assert keep_apart(project, 0, text) == (text, [])


def test_the_other_one_keeps_his_own_forms_of_address():
    text, changes = keep_apart(_project(), 2, CLERK + "周德海进来了。老周把闸牌一搁，周闸官的嗓门一向大。")
    assert changes and "周德海进来了。老周把闸牌一搁，周闸官的嗓门" in text and "周主事" not in text


def test_known_people_kin_and_chance_words_are_left_alone():
    project = _project()
    project["memory"]["minor_people"] = [{"name": "周德贵", "who": "主事", "chapter_number": 1, "source_chapter_id": "c1"}]
    assert keep_apart(project, 2, CLERK) == (CLERK, []), "he already has that name in an earlier chapter"
    assert keep_apart(project, 0, CLERK)[1], "but not before he was met"
    for fine in (
        "周德贵是周德海的亲弟弟。周德贵一早就来了。", "钟二娘先走一步。钟二娘是她姑母。钟二娘住在塘外。",
        "周德贵来过一次。", "周围海面一片白。周围海风很大。", "",
    ):
        assert keep_apart(_project(), 0, fine) == (fine, []), fine
    assert look_alikes("陈三来了。陈三走了。", {"陈四"}) == {}


def test_planners_hear_the_names_that_are_still_to_come():
    project = _project()
    assert later_people(project, 0) == ["周德海"] and "周德海" in names_taken(project, 0)
    assert "起名也要避开的：周德海" in render_later_people(project, 0)
    project["chapters"][1]["content"] = "周德海坐在闸房门口。"
    assert later_people(project, 1) == ["周德海"] and later_people(project, 2) == [] and render_later_people(project, 2) == ""
