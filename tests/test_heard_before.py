"""Whoever has been told a thing already does not hear it for the first time when a later chapter brings it out."""
from __future__ import annotations

import pytest

from app.planning.reader_tasks import reader_tasks, unplaced
from app.story.heard_before import LATELY, TOLD_BEFORE, heard_before, takes_it_up

CAST = [{"name": "林知遥", "importance": "main"}, {"name": "周院长"}, {"name": "苏敏"}, {"name": "何平"}]
WARNED = {"text": "林知遥当面对周院长说：三号药柜的针剂过了期，周五夜里还要用。", "tags": ["林知遥", "周院长"], "valid_from_chapter": 4}
BEAT = "林知遥在晨会上当着周院长和何平说出三号药柜的针剂过了期，周五夜里已经用过。"


def _project(*facts: dict, chapters: int = 7) -> dict:
    return {
        "characters": CAST, "memory": {"facts": list(facts)}, "planning": {"volumes": []},
        "chapters": [{"id": f"c{number}", "content": "正文。", "story_date": f"2031年5月{number}日", "plan": {}} for number in range(1, chapters + 1)],
    }


def test_the_planner_is_told_who_knows_already_and_since_when():
    line = heard_before(_project(WARNED), 6, BEAT)
    assert line.startswith(f"{TOLD_BEFORE}：5月4日当着周院长，“林知遥当面对周院长说：三号药柜的针剂过了期，周五夜里还要用”")
    assert "拿它怎么办了" in line and "为什么到今天才在这里又说" in line and "第4章" not in line, "a number of a chapter would end up on the page"


@pytest.mark.parametrize("fact", [
    WARNED | {"text": "林知遥对何平说：这个月的班表排错了，周五夜里没有人。"},           # another matter
    WARNED | {"text": "林知遥发现三号药柜的针剂过了期，没有对人说。"},                   # told nobody
    WARNED | {"text": "林知遥对苏敏说：三号药柜的针剂过了期，周五夜里还要用。", "tags": ["林知遥", "苏敏"]},  # she is not there today
    WARNED | {"valid_from_chapter": 7},                                             # it is this chapter's own
])
def test_nothing_is_said_where_nobody_there_has_heard_it(fact):
    assert heard_before(_project(fact), 6, BEAT) == ""


def test_what_was_heard_long_ago_is_let_rest():
    far = _project(WARNED, chapters=20)
    assert heard_before(far, 4 + LATELY - 1, BEAT) and heard_before(far, 4 + LATELY, BEAT) == ""
    assert heard_before(_project(WARNED), 6, "林知遥把针剂搬到楼下。") == "", "nothing is brought out in this chapter"


def test_an_hour_named_to_the_quarter_is_the_same_matter_whatever_the_words():
    fact = {"text": "孟川当众报大潮午时初刻到，韩敬斋不认，裴让之记下。", "tags": ["孟川", "韩敬斋", "裴让之"], "valid_from_chapter": 5}
    project = _project(fact) | {"characters": [{"name": "孟川", "importance": "main"}, {"name": "韩敬斋"}, {"name": "裴让之"}]}
    line = heard_before(project, 6, "他把午时初刻报给知府和裴让之")
    assert "5月5日当着韩敬斋、裴让之，“孟川当众报大潮" in line
    modern = {"text": "苏敏告诉何平：二十点四十分断电。", "tags": ["苏敏", "何平"], "valid_from_chapter": 5}
    assert "当着何平" in heard_before(_project(modern), 6, "苏敏冲进来，对何平说二十点四十分要断电")


def test_the_page_takes_it_up_when_it_speaks_of_that_and_not_of_anything_said():
    line = heard_before(_project(WARNED), 6, BEAT)
    for text in ("周院长想起来，她前天就报过。", "针剂过了期的事，她四号就说过一回，没有人理会。", "这句话周院长压下了，谁也没有告诉。"):
        assert takes_it_up(line, text), text
    for text in ("何平说过他不吃辣。", "周院长抬起头。针剂过了期。", ""):
        assert not takes_it_up(line, text), text


def test_a_plan_that_forgets_it_is_asked_and_one_that_remembers_is_not():
    project = _project(WARNED)
    line = heard_before(project, 6, BEAT)
    scene = {"when": "早上", "place": "会议室", "want": "让人停用三号药柜", "obstacle": "周院长要先看记录", "choice": "把空针剂摆到桌上", "outcome": "何平去封柜"}
    plan = {"scenes": [scene], "owed": [line]}
    project["chapters"][6]["plan"] = plan
    assert unplaced(project, 6, plan) == [line]
    better = {**plan, "scenes": [scene | {"tells": "周院长四号就听她报过，压下了没有查，怕评级受影响"}]}
    assert unplaced(project, 6, better) == [] and [task.text for task in reader_tasks(project, 6, project["chapters"][6])] == [line]
