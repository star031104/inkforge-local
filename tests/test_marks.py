"""How a sign goes the first time is how it goes for the rest of the book."""
import asyncio

from app.review.memory_settlement import _apply_director_memory
from app.storage.schema.project import default_project
from app.story.authority_text import render_facts
from app.story.memory_extraction import MEMORY_STAGES, extract_staged_memory, marks_as_facts

TEXT = "“叩门三下，停一停，再叩一下，就是自己人。”老周说完，在桌沿上叩给他看。沈砚跟着叩了一遍，记下了。"
KNOCK = {
    "what": "叩门的暗号", "looks": "叩三下，停一停，再叩一下", "means": "是自己人", "evidence": "叩门三下，停一停，再叩一下，就是自己人",
}
KEPT = "叩门的暗号：叩三下，停一停，再叩一下，意思是自己人"


def _facts_of(*answers: dict) -> tuple[dict, list[str]]:
    asked, given = [], list(answers)

    async def fake(_settings, messages, *, validate, **_options):
        asked.append(messages[-1]["content"])
        answer = given.pop(0)
        validate(answer)
        return answer, []

    return asyncio.run(extract_staged_memory({}, "S", {}, completion=fake, only=["facts"])), asked


def test_a_sign_is_asked_for_beside_the_facts_and_kept_as_one():
    result, asked = _facts_of({"facts": [{"text": "老周在茶铺当伙计"}], "marks": [KNOCK], "description_updates": []})
    assert "marks 最多8项" in asked[0] and "多数章节是空数组" in asked[0]
    assert [item["text"] for item in result["facts"]] == [KEPT, "老周在茶铺当伙计"] and "marks" not in result
    assert result["facts"][0]["importance"] == 4 and result["facts"][0]["evidence"] in TEXT


def test_an_answer_without_signs_is_as_good_as_before():
    result, _asked = _facts_of({"facts": [{"text": "老周在茶铺当伙计"}]})
    assert [item["text"] for item in result["facts"]] == ["老周在茶铺当伙计"] and not result["failed_stages"]


def test_a_sign_nobody_has_described_is_none():
    assert marks_as_facts([{"what": "暗号", "looks": ""}, {"what": "", "looks": "叩三下"}, {"what": "暗号", "looks": "暗号"}, "叩三下"]) == []
    [unexplained] = marks_as_facts([{**KNOCK, "means": ""}])
    assert unexplained["text"] == "叩门的暗号：叩三下，停一停，再叩一下"


def test_the_prompt_names_no_sign_of_a_test_book():
    [stage] = [item for item in MEMORY_STAGES if item.name == "facts"]
    assert "marks" in stage.fields and stage.caps["marks"] == 8
    for word in ("手语", "手势", "灯", "绳", "结", "潮"):
        assert word not in stage.schema


def test_who_writes_the_next_chapter_has_it_before_him():
    book = default_project("p", "旧账", "2026-01-01T00:00:00Z")
    book["chapters"] = [
        {"id": "c1", "title": "叩门", "content": TEXT, "summary": "老周教他暗号。"}, {"id": "c2", "title": "夜半", "content": "", "summary": ""},
    ]
    _apply_director_memory(book, book["chapters"][0], {
        "summary": "老周教沈砚暗号。", "story_so_far": "老周教沈砚暗号。",
        "facts": [*marks_as_facts([KNOCK]), {"text": "茶铺后院有一口井", "tags": ["茶铺"], "importance": 3, "evidence": "老周说完"}],
    })
    shown = render_facts(book, "夜半有人叩门，沈砚听那暗号对不对，再去开门", 2000)
    assert shown.splitlines()[0] == f"- 第1章：{KEPT}"
