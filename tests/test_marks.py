"""How a sign goes the first time is how it goes for the rest of the book."""
import asyncio

from app.llm.structured_output import CHECK
from app.review.memory_settlement import _apply_director_memory
from app.storage.schema.project import default_project
from app.story.authority_text import render_facts
from app.story.memory_extraction import MARK, MEMORY_STAGES, build_stage_inputs, extract_staged_memory, marks_as_facts

TEXT = (
    "“叩门三下，停一停，再叩一下，就是自己人。”老周说，“这暗号只有三个人知道。”他在桌沿上叩给他看。\n\n"
    "沈砚跟着叩了一遍，把暗号记下了。\n\n夜里有人叩门，暗号对不上，他没有开。"
)
KNOCK = {
    "what": "叩门的暗号", "looks": "叩三下，停一停，再叩一下", "means": "是自己人", "evidence": "叩门三下，停一停，再叩一下，就是自己人",
}
KEPT = "叩门的暗号：叩三下，停一停，再叩一下，意思是自己人"


def _book() -> dict:
    book = default_project("p", "旧账", "2026-01-01T00:00:00Z")
    book["chapters"] = [
        {"id": "c1", "title": "叩门", "content": TEXT, "summary": "老周教他暗号。"}, {"id": "c2", "title": "夜半", "content": "", "summary": ""},
    ]
    return book


def _asked(shared: str, answer: dict, only: list[str] | None = None) -> tuple[dict, dict[str, dict]]:
    calls: dict[str, dict] = {}

    async def fake(_settings, messages, *, validate, **options):
        said = messages[-1]["content"]
        calls[said.partition("：")[2].partition("】")[0]] = {"said": said, **options}
        given = answer if "marks" in said else {"summary": "他学了暗号。", "story_so_far": "他学了暗号。", "facts": [{"text": "老周在茶铺当伙计"}]}
        validate(given)
        return given, []

    return asyncio.run(extract_staged_memory({}, shared, {}, completion=fake, only=only)), calls


def test_a_chapter_that_shows_a_sign_is_asked_how_it_goes():
    shared, blocks = build_stage_inputs(_book(), 0, TEXT)
    assert blocks["marks"].endswith("暂无记录")
    result, calls = _asked(shared, {"marks": [KNOCK]})
    asked = calls["书里自己定的记号"]
    assert asked["think"] == CHECK and "一个一条，不合并" in asked["said"] and "最多12项" in asked["said"]
    assert [item["text"] for item in result["facts"]] == [KEPT, "老周在茶铺当伙计"] and "marks" not in result
    assert result["facts"][0]["importance"] == 4 and result["facts"][0]["evidence"] in TEXT and not result["failed_stages"]


def test_what_is_said_with_the_hands_is_asked_after_too():
    said = "他把拇指和食指搭成一个圈，比完一遍，又比了两遍。她认得：“所比的只有一个字。”"
    assert "书里自己定的记号" in _asked(build_stage_inputs(_book(), 0, said)[0], {"marks": []})[1]
    compared = "这一笔比上回少，比官历早，比谁都清楚。"
    assert "书里自己定的记号" not in _asked(build_stage_inputs(_book(), 0, compared * 3)[0], {"marks": []})[1]


def test_no_other_chapter_is_asked():
    """One 手势 in passing is what everybody makes."""
    book = _book()
    plain = "他做了个手势，叫他坐下。两个人对了一夜的账，天亮才散。"
    result, calls = _asked(build_stage_inputs(book, 0, plain)[0], {"marks": [KNOCK]})
    assert "书里自己定的记号" not in calls and len(calls) == len(MEMORY_STAGES) - 1
    assert [item["text"] for item in result["facts"]] == ["老周在茶铺当伙计"] and "marks" not in result


def test_the_plan_speaks_of_signs_and_the_chapter_does_not():
    book = _book()
    book["chapters"][0]["plan"] = {"goal": "老周教他暗号，暗号有三种，暗号不能写下来"}
    _result, calls = _asked(build_stage_inputs(book, 0, "他睡了一天。")[0], {"marks": [KNOCK]})
    assert "书里自己定的记号" not in calls


def test_a_sign_nobody_has_described_is_none():
    assert marks_as_facts([{"what": "暗号", "looks": ""}, {"what": "", "looks": "叩三下"}, {"what": "暗号", "looks": "暗号"}, "叩三下"]) == []
    [unexplained] = marks_as_facts([{**KNOCK, "means": ""}])
    assert unexplained["text"] == "叩门的暗号：叩三下，停一停，再叩一下" and unexplained["tags"] == [MARK, "叩门的暗号"]


def test_the_prompt_names_no_sign_of_a_test_book():
    [stage] = [item for item in MEMORY_STAGES if item.name == "marks"]
    for word in ("手语", "手势", "哑", "灯", "绳", "潮", "皇帝"):
        assert word not in stage.schema


def test_who_writes_the_next_chapter_has_it_before_him():
    book = _book()
    _apply_director_memory(book, book["chapters"][0], {
        "summary": "老周教沈砚暗号。", "story_so_far": "老周教沈砚暗号。",
        "facts": [*marks_as_facts([KNOCK]), {"text": "茶铺后院有一口井", "tags": ["茶铺"], "importance": 3, "evidence": "他在桌沿上叩给他看"}],
    })
    shown = render_facts(book, "夜半有人叩门，沈砚听那暗号对不对，再去开门", 2000)
    assert shown.splitlines()[0] == f"- 第1章：{KEPT}"
    assert build_stage_inputs(book, 1, "夜里又有人叩门。")[1]["marks"] == f"【前面定下的】\n- {KEPT}", "and the next chapter is not asked for it again"
