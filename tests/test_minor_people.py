"""People without a card keep their name, their trade and what they did."""
from __future__ import annotations

from app.storage.schema.project import ensure_project_defaults
from app.story.authority_text import render_people
from app.story.cast import cast_names
from app.story.memory_extraction import MEMORY_STAGES, build_stage_inputs
from app.story.minor_people import (
    apply_minor_people,
    minor_named,
    minor_states,
    render_minor_people,
    render_roster,
)
from app.story.temporal_context import chapter_context
from app.writing.context_builder import build_prompt


def _settle(memory: dict, number: int, content: str, *people: dict) -> list[str]:
    return apply_minor_people(
        memory, {"id": f"c{number}"}, number, {"minor_people": list(people)}, lambda quote: (str(quote), str(quote) in content), {"宋九"}
    )


def _memory() -> tuple[dict, list[str]]:
    memory: dict = {}
    warnings = _settle(
        memory, 3, "李观保把盐担子放下，说他家住宇字塘。瘦脸书手催他交册。",
        {"name": "李观保", "who": "宇字塘盐户", "look": "左腿有点瘸", "did": "说出他家少了两口人", "evidence": "李观保把盐担子放下"},
        {"name": "瘦脸书手", "who": "潮房同僚", "did": "催宋九交册", "evidence": "瘦脸书手催他交册"},
        {"name": "宋九", "who": "有卡片的人", "evidence": "李观保把盐担子放下"},
        {"name": "过客", "who": "没有证据", "evidence": "正文里没有这句"},
    )
    warnings += _settle(
        memory, 9, "李观保从韩敬斋身后走出来，手里捧着卷宗。",
        {"name": "李观保", "who": "韩敬斋的幕僚", "did": "送来卷宗", "clash": "第3章是盐户，这里是幕僚", "evidence": "李观保从韩敬斋身后走出来"},
    )
    return memory, warnings


def _project(memory: dict) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "memory": memory,
        "characters": [{"id": "a", "name": "宋九", "aliases": ["孟川"], "role": "潮房书手", "description": "二十三岁"}],
        "chapters": [{"id": f"c{number}", "title": f"第{number}章", "content": ""} for number in range(1, 12)],
    })


def test_the_first_description_stays_and_a_second_person_of_that_name_is_reported():
    memory, warnings = _memory()
    states = minor_states(memory)
    assert set(states) == {"李观保", "瘦脸书手"}
    assert states["李观保"]["who"] == "宇字塘盐户" and states["李观保"]["did"] == "送来卷宗"
    assert (states["李观保"]["first"], states["李观保"]["last"]) == (3, 9)
    assert minor_states(memory, 9)["李观保"]["did"] == "说出他家少了两口人", "chapter nine is not known before chapter nine"
    assert "“过客”缺少可核验正文证据" in warnings[0] and "身份前后不一：第3章是盐户，这里是幕僚" in warnings[1]
    _settle(memory, 9, "没有人", )
    assert minor_states(memory)["李观保"]["last"] == 3, "settling a chapter again replaces its people"


def test_planner_writer_and_critics_know_the_names_already_used():
    memory, _warnings = _memory()
    project = _project(memory)
    assert cast_names(project) == {"宋九", "孟川"}
    assert render_roster(project, 10) == "李观保（宇字塘盐户）、瘦脸书手（潮房同僚）" and render_roster(project, 1) == ""
    line = render_minor_people(project, 10, "瘦脸书手又来了").splitlines()[0]
    assert line == "- 瘦脸书手：潮房同僚（第3章出场；第3章：催宋九交册）"
    assert minor_named(project, 10, "李观保走进来") == ["李观保"]
    cards = render_people(project, "宋九去找李观保", 11, 3000)
    assert "没有卡片的配角（身份照旧）：\n- 李观保：宇字塘盐户，左腿有点瘸" in cards and "瘦脸书手" not in cards
    built = build_prompt(project, {"chapter_id": "c11", "mode": "continue", "instruction": "写李观保"})
    prompt = "\n".join(item["content"] for item in built.messages)
    assert "名字和身份照旧，新出场的人另起名字" in prompt and "李观保：宇字塘盐户" in prompt


def test_the_extractor_sees_who_has_been_met_before_this_chapter():
    memory, _warnings = _memory()
    project = _project(memory)
    _shared, blocks = build_stage_inputs(project, 8, "李观保来了")
    assert "说出他家少了两口人" in blocks["minor_people"] and "送来卷宗" not in blocks["minor_people"]
    assert [item["chapter_number"] for item in chapter_context(project, 8)["memory"]["minor_people"]] == [3, 3]
    assert "people" in [stage.name for stage in MEMORY_STAGES]
