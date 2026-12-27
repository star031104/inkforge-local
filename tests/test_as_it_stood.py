"""A chapter in the middle of a written book reads the open questions as they stood in front of it."""
from __future__ import annotations

from copy import deepcopy

from app.review.memory_settlement import _apply_director_memory
from app.story.memory_extraction import build_stage_inputs, thread_state_block
from app.story.temporal_context import chapter_context, invalidate_changed_manuscript

LINES = {
    1: "许澄在柜底摸到一封没有落款的信。", 2: "许澄认出信纸是县学的纸。", 3: "许澄问遍县学，没有人认这封信。",
    4: "陈娘子说那封信是她写的。", 5: "许澄把信还给陈娘子。",
}


def _prose(number: int) -> str:
    return "\n\n".join([*(f"第{number}夜第{i}更，许澄沿着河堤走了{i}步。" for i in range(1, 25)), LINES[number]])


def _thread(number: int, latest: str, status: str = "progressing", **more) -> dict:
    return {
        "title": "没有落款的信是谁写的", "status": status, "latest": latest,
        "stakeholders": ["许澄"], "knowledge_holders": ["许澄"], "evidence": LINES[number].rstrip("。"), **more,
    }


def _bond(number: int, state: str) -> dict:
    return {"left": "许澄", "right": "陈娘子", "state": state, "tension": "旧信", "trust": "低", "knowledge_gap": "", "evidence": LINES[number].rstrip("。")}


def _settle(project: dict, number: int, latest: str, bond: str = "", **more) -> None:
    chapter = project["chapters"][number - 1]
    _apply_director_memory(project, chapter, {
        "summary": f"第{number}章的事。", "plot_threads": [_thread(number, latest, **more)] if latest else [],
        "relationship_updates": [_bond(number, bond)] if bond else [], "scene_settlement": {"closing_state": "许澄回家"},
    })
    chapter["memory_status"] = "committed"


def _book() -> dict:
    project = {
        "chapters": [{"id": f"c{n}", "title": f"第{n}章", "content": _prose(n)} for n in LINES],
        "characters": [{"name": "许澄"}, {"name": "陈娘子"}], "memory": {}, "planning": {"volumes": []}, "settings": {},
    }
    _settle(project, 1, "信在许澄手里", status="open")
    _settle(project, 2, "信纸出自县学", "彼此不认得")
    _settle(project, 3, "县学没有人认")
    _settle(project, 4, "陈娘子认了是她写的", "许澄知道信是她写的")
    _settle(project, 5, "信还给了陈娘子", "两清")
    return project


def _asked(project: dict, number: int) -> list[tuple]:
    rows = chapter_context(project, number - 1)["memory"]["plot_threads"]
    return [(row["title"], row["status"], row["latest"], row["last_advanced_chapter"]) for row in rows]


def test_a_question_is_shown_as_the_chapters_in_front_left_it():
    project = _book()
    assert len(project["memory"]["plot_threads"]) == 1
    title = "没有落款的信是谁写的"
    assert _asked(project, 1) == [], "it is first asked in this chapter"
    assert _asked(project, 2) == [(title, "open", "信在许澄手里", 1)]
    assert _asked(project, 4) == [(title, "progressing", "县学没有人认", 3)]
    assert _asked(project, 6) == [(title, "progressing", "信还给了陈娘子", 5)]


def test_two_people_stand_to_each_other_as_they_did_then():
    project = _book()

    def bond(number: int) -> list[tuple]:
        return [(row["state"], row["last_chapter_number"]) for row in chapter_context(project, number - 1)["memory"]["relationships"]]

    assert bond(2) == [] and bond(3) == bond(4) == [("彼此不认得", 2)] and bond(5) == [("许澄知道信是她写的", 4)]
    assert bond(6) == [("两清", 5)]


def test_read_again_an_earlier_chapter_keeps_its_own_words_and_leaves_the_last_ones():
    project = _book()
    _settle(project, 2, "信纸是县学去年的纸", "点头之交")
    row = project["memory"]["plot_threads"][0]
    assert (row["latest"], row["last_advanced_chapter"]) == ("信还给了陈娘子", 5)
    assert project["memory"]["relationships"][0]["state"] == "两清"
    assert _asked(project, 3)[0][2] == "信纸是县学去年的纸"
    assert chapter_context(project, 2)["memory"]["relationships"][0]["state"] == "点头之交"


def test_what_rested_on_a_sentence_that_is_gone_is_not_said_any_more():
    project = _book()
    before = deepcopy(project)
    project["chapters"][2]["content"] = project["chapters"][2]["content"].replace(LINES[3], "许澄去了一趟邻县，天黑才回来。")
    invalidate_changed_manuscript(before, project)
    assert _asked(project, 4)[0][2:] == ("信纸出自县学", 2)


def test_an_older_book_shows_the_question_as_it_was_first_asked():
    project = _book()
    for chapter in project["chapters"]:
        for key in ("thread_updates", "relation_updates"):
            chapter["settlement"].pop(key)
    assert _asked(project, 4) == [("没有落款的信是谁写的", "open", "信在许澄手里", 1)]
    assert chapter_context(project, 3)["memory"]["relationships"] == []


def test_the_question_of_the_author_is_there_before_the_first_chapter():
    project = _book()
    project["memory"]["plot_threads"].append({
        "id": "own", "title": "河堤是谁修的", "source": "author", "status": "progressing", "latest": "是陈家修的",
        "setup": "", "created_chapter_number": 0, "last_advanced_chapter": 5, "last_chapter_id": "c5", "evidence": "许澄把信还给陈娘子",
    })
    assert _asked(project, 1) == [("河堤是谁修的", "open", "", 0)]


def test_a_copy_that_went_into_another_question_stays_away():
    project = _book()
    first = project["memory"]["plot_threads"][0]
    project["memory"]["plot_threads"].append({**first, "id": "copy", "title": "柜底那封信的来历", "status": "closed", "merged_into": first["id"]})
    assert [row[0] for row in _asked(project, 4)] == ["没有落款的信是谁写的"]
    # Whoever names the copy again means the one that stayed.
    chapter = project["chapters"][2]
    _apply_director_memory(project, chapter, {"summary": "", "plot_threads": [{**_thread(3, "县学不认"), "title": "柜底那封信的来历"}], "scene_settlement": {}})
    assert len(project["memory"]["plot_threads"]) == 2
    assert chapter["settlement"]["thread_updates"][0]["id"] == first["id"]


def test_the_reader_of_a_chapter_is_told_what_later_ones_have_opened():
    project = _book()
    _apply_director_memory(project, project["chapters"][3], {"summary": "", "scene_settlement": {}, "plot_threads": [
        _thread(4, "陈娘子认了是她写的"), {**_thread(4, "她不肯说"), "title": "陈娘子为何半夜出门"},
    ]})
    _apply_director_memory(project, project["chapters"][4], {"summary": "", "scene_settlement": {}, "plot_threads": [
        {**_thread(5, "还是不说"), "title": "陈娘子为何半夜出门"},
    ]})

    def shown(number: int) -> str:
        return build_stage_inputs(project, number - 1, _prose(number))[1]["plot_threads"]

    assert "后面的章已经记着的线索" in shown(2) and "陈娘子为何半夜出门" in shown(2)
    assert "她不肯说" not in shown(2), "what comes of it is not known there"
    assert "后面的章已经记着的线索" not in shown(5)
    assert "当前有 0 条未回收线索，本章最多新增 2 条" in thread_state_block([])
