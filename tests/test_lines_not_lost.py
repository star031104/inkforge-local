"""What a chapter said and the books did not keep: a speech with a gesture in it, a deadline of the same evening, a man under a second name."""
from __future__ import annotations

from copy import deepcopy

import pytest

from app.review.memory_settlement import _apply_director_memory
from app.story.cast import use_card_names
from app.story.clock import clock_notes
from app.story.evidence import ASIDE, verify_quote
from app.story.matters import render_reckoning, unsaid
from tests.test_grounds_and_first_words import _dated, _matter
from tests.test_memory_check import run
from tests.test_names_and_standing_errors import _project

PAGE = (
    "她把绳子放在案上。“一百一十八个结。”她的手从绳头捋到绳尾，“一个结一条命。”\n\n"
    "“今日抄齐，”他把册子推回来，看了看窗外，“戌时我来收。”\n\n" + "雨下了一夜，檐下的水桶满了又倒，倒了又满。" * 6 + "“天亮再说。”"
)


# -- quotations ------------------------------------------------------------

def test_a_speech_the_page_interrupts_is_still_a_quotation():
    found = verify_quote(PAGE, "“一百一十八个结。一个结一条命。”", aside=True)
    assert found["verified"] and found["match"] == "aside" and found["quote"].startswith("一百一十八个结") and found["quote"].endswith("一个结一条命")
    assert PAGE[found["start"]:].startswith(found["quote"]) and found["model_quote"] == "“一百一十八个结。一个结一条命。”"
    assert verify_quote(PAGE, "今日抄齐，戌时我来收", aside=True)["verified"]
    assert not verify_quote(PAGE, "今日抄齐，戌时我来收")["verified"], "whoever puts something in its place needs the line as it stands"


@pytest.mark.parametrize("quote", [
    "一个结一条命。一百一十八个结", "一百一十八个结，一个结两条命", "戌时我来收，天亮再说", "戌时，天亮", "“……”",
])
def test_the_pieces_stand_word_for_word_in_order_and_close_together(quote):
    assert len("雨下了一夜，檐下的水桶满了又倒，倒了又满。" * 6) > ASIDE
    assert not verify_quote(PAGE, quote, aside=True)["verified"]


def test_the_book_keeps_what_was_said_with_a_hand_on_the_rope():
    project = _project()
    chapter = project["chapters"][0]
    chapter["content"] = PAGE
    warnings = _apply_director_memory(project, chapter, {
        "summary": "四娘交出绳子。", "character_updates": [],
        "facts": [{"text": "绳上一百一十八个结，一个结是一条命", "tags": ["钟四娘"], "importance": 5, "confidence": "confirmed",
                   "visibility": "objective", "evidence": "一百一十八个结。一个结一条命。"}],
    })
    [fact] = project["memory"]["facts"]
    assert "一百一十八" in fact["text"] and not any("一百一十八" in str(line) for line in warnings or [])


# -- the evening of the same day -------------------------------------------------

def test_what_was_due_the_same_evening_is_asked_for_too():
    project = _dated()
    evening = _matter(what="戌时来收抄好的册子", who="陈文寿", to="孟川", due="定波七年五月初三", count=0, progress="")
    project["memory"]["matters"] = [evening]
    [line] = unsaid(project, 1, {"孟川"})
    assert line.startswith("戌时来收抄好的册子：定波七年五月初三已经过了，那天的结果还没有交代")
    assert "那天的结果正文还没有交代" in render_reckoning(project, 1)
    # 宽限 among the outcomes to choose from became 底下批的是“宽限一日” in a chapter where nobody had granted anything.
    assert "前文写过缘由的照前文说" in line and "宽限" not in line and "宽限" not in render_reckoning(project, 1)
    project["memory"]["matters"] = [evening, {**evening, "code": "K2", "what": "今日把剩下两张抄齐"}, {**evening, "code": "K3", "who": "廖三", "what": "来收利钱"}]
    assert [line.partition("：")[0] for line in unsaid(project, 1, {"孟川"})] == ["戌时来收抄好的册子", "来收利钱"], "one outcome for the two of them"
    # Written about on a later day: whoever told it told the outcome.
    project["memory"]["matters"] = [{**evening, "date": "定波七年五月初四"}]
    assert unsaid(project, 1, {"孟川"}) == [] and "那天的结果正文还没有交代" not in render_reckoning(project, 1)


# -- one man, two names ------------------------------------------------------------

def _met(name: str, who: str, look: str = "") -> dict:
    return {"minor_people": [{"name": name, "who": who, "look": look, "did": "收了灯"}], "matters": [{"who": "孟川", "to": name}]}


def test_somebody_called_by_surname_and_title_is_the_one_on_the_card():
    project = {"characters": [
        {"name": "孟川"}, {"name": "钟四娘", "role": "盐户的段长"},
        {"name": "崔守拙", "role": "望潮台守台人", "appearance": "左眼灰白，背微驼，手背全是旧疤"},
    ]}
    result = _met("崔爷爷", "望潮台守台人", "左眼灰白，背微驼")
    use_card_names(project, result)
    assert result == {"minor_people": [], "matters": [{"who": "孟川", "to": "崔守拙"}]}
    for name, who, look in (("钟伯", "盐户老人，瘸了一条腿", "满头白发"), ("崔爷爷", "", ""), ("吴小乙", "望潮台守台人", "左眼灰白")):
        other = _met(name, who, look)
        kept = deepcopy(other)
        use_card_names(project, other)
        assert other == kept, name


def test_two_people_of_one_surname_are_not_guessed_at():
    project = {"characters": [{"name": "周平", "role": "渡口撑船的"}, {"name": "周安", "role": "渡口撑船的"}]}
    result = _met("老周", "渡口撑船的")
    use_card_names(project, result)
    assert result["minor_people"][0]["name"] == "老周" and result["matters"][0]["to"] == "老周"


# -- the plan is no witness ------------------------------------------------------

def test_the_check_of_the_books_reads_the_chapter_and_not_its_plan():
    _result, calls = run({"wrong": [], "missing": []}, shared="【本章】\n本章计划：他当众把责任揽下来\n正文：\n他没有说话。")
    message = calls[0]["messages"][1]["content"]
    assert "他没有说话" in message and "揽下来" not in message
    assert "指不出来就是记错" in calls[0]["text"]


# -- how far apart two times are ----------------------------------------------------

def test_times_given_to_the_quarter_are_so_many_quarters_apart():
    assert clock_notes("五年记午时二刻，官历未时三刻") == ["午时二刻比未时三刻早九刻（一个时辰零一刻）"]
    assert clock_notes("酉时一刻到，酉时三刻走") == ["酉时一刻比酉时三刻早两刻"]
    # The two the text compares come before the others it names.
    assert clock_notes("辰时五刻开场。午时二刻比未时三刻早了多少，他算不出。", limit=1) == ["午时二刻比未时三刻早九刻（一个时辰零一刻）"]
