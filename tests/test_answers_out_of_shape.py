"""An answer in another shape than asked for is brought into it, or asked for again: it never ends the run of a book."""
from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict

import httpx
import pytest

from app.core.schema_validation import into_shape, shape_of, whole_number
from app.llm import structured_output
from app.llm.client import _body_of
from app.llm.errors import planning_exception_detail
from app.llm.structured_output import shape_shown, structured_completion
from app.planning.opening import DIRECTOR_CHARACTER_CARD_PROMPT
from app.story.memory_extraction import MEMORY_STAGES, _stage_validator

SHAPE = {
    "type": "object",
    "properties": {
        "n": {"type": "integer"}, "say": {"type": "string"}, "ok": {"type": "boolean"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "rows": {"type": "array", "items": {"type": "object", "properties": {"n": {"type": "integer"}, "who": {"type": "string"}}}},
    },
}


def test_a_sound_answer_is_left_as_it_is():
    answer = {"n": 3, "say": "他没有应声。", "ok": False, "tags": ["灯", ""], "rows": [{"n": 1, "who": "许澄", "more": [1]}], "extra": {"x": None}}
    assert into_shape(answer, SHAPE) == answer
    assert into_shape(answer, {}) is answer


@pytest.mark.parametrize(("given", "read"), [
    ({"n": "第3章"}, {"n": 3}), ({"n": "7"}, {"n": 7}), ({"n": 2.0}, {"n": 2}), ({"n": [4]}, {"n": 4}),
    ({"n": "3到5"}, {}), ({"n": "三"}, {}), ({"n": None}, {}), ({"n": True}, {}), ({"n": float("nan")}, {}), ({"n": {"a": 1}}, {}),
    ({"say": 12}, {"say": "12"}), ({"say": ["灯灭了", "他没动"]}, {"say": "灯灭了；他没动"}), ({"say": {"谁": "许澄", "话": "走"}}, {"say": "许澄；走"}),
    ({"say": None}, {}), ({"say": []}, {}), ({"say": [None]}, {}), ({"say": False}, {}),
    ({"ok": "是"}, {"ok": True}), ({"ok": "false"}, {"ok": False}), ({"ok": 1}, {"ok": True}), ({"ok": "也许"}, {}),
    ({"tags": "灯"}, {"tags": ["灯"]}), ({"tags": None}, {"tags": []}), ({"tags": ["灯", None, ["塔", "渡口"], 3]}, {"tags": ["灯", "塔；渡口", "3"]}),
    ({"rows": {"n": "1", "who": ["许澄"]}}, {"rows": [{"n": 1, "who": "许澄"}]}), ({"rows": ["甲", None, {"n": 2}]}, {"rows": [{"n": 2}]}),
])
def test_what_can_be_read_one_way_is_read_and_the_rest_is_missing(given, read):
    assert into_shape(given, SHAPE) == read


def test_a_number_that_stands_alone_or_the_default():
    assert [whole_number(value, 3) for value in (5, "4 分", "一", None, [2], "　")] == [5, 4, 3, 3, 3, 3]


def test_the_example_in_a_prompt_is_the_shape_of_the_answer():
    assert shape_of({"n": 1, "rows": [{"who": "名字", "ok": True}], "any": None, "none": []}) == {
        "type": "object", "properties": {
            "n": {"type": "integer"}, "any": {}, "none": {"type": "array", "items": {}},
            "rows": {"type": "array", "items": {"type": "object", "properties": {"who": {"type": "string"}, "ok": {"type": "boolean"}}}},
        },
    }
    card = shape_shown(DIRECTOR_CHARACTER_CARD_PROMPT)["properties"]
    assert card["aliases"] == {"type": "array", "items": {"type": "string"}} and card["goal"] == {"type": "string"}
    assert shape_shown("没有例子的提示词") == {} == shape_shown("只要 {limit} 个字")


def _answers(monkeypatch, *raw: str) -> list[list[dict]]:
    asked: list[list[dict]] = []
    waiting = list(raw)

    async def chat_once(settings, messages, **_kwargs):
        asked.append(messages)
        return waiting.pop(0)

    monkeypatch.setattr(structured_output, "chat_once", chat_once)
    return asked


def _ask(prompt: str, **kwargs):
    return asyncio.run(structured_completion(
        {"model": "m", "context_budget": 32000}, [{"role": "system", "content": prompt}, {"role": "user", "content": "材料"}],
        max_tokens=500, timeout_seconds=30, temperature=0.2, **kwargs,
    ))


def test_a_call_without_a_schema_goes_by_the_example_it_shows(monkeypatch):
    asked = _answers(monkeypatch, json.dumps({"name": "许澄", "aliases": ["阿澄", ["小许"], None], "number": "第2卷"}, ensure_ascii=False))
    result, warnings = _ask('只返回：{"name":"名字","aliases":["别名"],"number":1}')
    assert result == {"name": "许澄", "aliases": ["阿澄", "小许"], "number": 2} and warnings == [] and len(asked) == 1


def test_a_check_that_stumbles_asks_again_like_one_that_finds_a_fault(monkeypatch):
    def validate(answer):
        assert {row["n"]: row for row in answer["rows"]}[1]["who"]

    asked = _answers(monkeypatch, '{"rows": [7]}', '{"rows": [{"n": 1, "who": "许澄"}]}')
    result, warnings = _ask("没有例子", validate=validate)
    assert result["rows"][0]["who"] == "许澄" and len(asked) == 2 and len(warnings) == 1
    assert "每个字段都要照约定的结构写" in asked[1][-1]["content"]

    _answers(monkeypatch, '{"rows": [7]}', '{"rows": [[]]}')
    with pytest.raises(ValueError, match="写成了别的类型"):
        _ask("没有例子", validate=validate)


def test_every_stage_of_the_memory_knows_what_its_fields_hold():
    for stage in MEMORY_STAGES:
        shape = shape_shown(stage.schema.format_map(defaultdict(int)))
        assert set(shape["properties"]) == set(stage.fields), stage.name
    facts = next(stage for stage in MEMORY_STAGES if stage.name == "facts")
    answer = {"facts": [{"text": ["许澄拿了灯"], "importance": "第三章", "tags": [["灯"], {"a": "塔"}]}, None], "description_updates": None}
    _stage_validator(facts)(answer)
    assert answer == {"facts": [{"text": "许澄拿了灯", "tags": ["灯", "塔"]}], "description_updates": []}


def test_the_words_of_python_are_not_what_the_author_reads(caplog):
    with caplog.at_level(logging.ERROR):
        said = planning_exception_detail(TypeError("unhashable type: 'list'"))
    assert said.startswith("模型这一次的回答不是约定的样子") and "再试一次多半就好" in said
    assert caplog.records and caplog.records[0].exc_info
    assert planning_exception_detail(ValueError("人物名单第 6 项缺少 core_conflict")) == "人物名单第 6 项缺少 core_conflict"


def test_a_page_of_the_gateway_is_no_answer():
    for page in (b"<html>gateway</html>", b"[1]"):
        with pytest.raises(ValueError, match="模型服务返回的不是约定的格式"):
            _body_of(httpx.Response(200, content=page))
    assert _body_of(httpx.Response(200, json={"choices": []})) == {"choices": []}
