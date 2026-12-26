"""What a person knows when the first scene opens, and what he is to find out."""
import asyncio

import pytest

from app.director.incubator import _director_project_from_option
from app.planning.author_facts import drop_dated_events
from app.planning.first_knowledge import settle_first_knowledge
from app.planning.read_through import _limits
from app.story.epistemics import render_epistemic_context

SEED = "孟川醒来时成了书手宋九，二十三岁。宋九是被人推下望潮台的。崔守拙六十四岁，看见了是谁推的，却一直不说。那年的潮簿缺了三页。"
FACTS = {
    "units": [], "people": [], "rules": [], "dates": [],
    "mysteries": [{"question": "谁把宋九推下望潮台？", "ids": []}, {"question": "潮簿缺的三页写了什么？", "ids": []}],
}
CARDS = [
    {"name": "宋九", "role": "主角", "knowledge": "原身被人推下望潮台；潮簿缺三页；私算潮时是重罪", "state": "刚醒来，右手两指断了"},
    {"name": "崔守拙", "role": "守台人", "knowledge": "知道是谁推的宋九；知道鼓灯规矩"},
]
ANSWER = {"people": [
    {"name": "宋九", "knows": "自己是水文观测员孟川；醒来时右手两指断了，躺在潮房里", "later": ["有人推了他：崔守拙后来说出来", "潮簿缺三页：翻旧簿时发现", ""]},
    {"name": "崔守拙", "knows": "知道是谁推的宋九；知道鼓灯规矩", "later": []},
]}


def _settle(answer):
    asked: list[str] = []

    async def completion(_settings, messages, *, validate, **_options):
        asked.append(messages[-1]["content"])
        validate(answer)
        return answer, []

    cards, notes = asyncio.run(settle_first_knowledge({"settings": {}}, {"seed": SEED}, CARDS, FACTS, completion))
    return cards, notes, asked


def test_what_the_lead_is_to_find_out_leaves_his_card():
    cards, notes, asked = _settle(ANSWER)
    assert "潮簿缺的三页写了什么" in asked[0] and "原身被人推下望潮台" in asked[0] and SEED[:20] in asked[0]
    assert cards[0]["knowledge"].startswith("自己是水文观测员孟川") and "缺三页" not in cards[0]["knowledge"]
    assert cards[0]["learns_later"] == ["有人推了他：崔守拙后来说出来", "潮簿缺三页：翻旧簿时发现"]
    assert cards[1]["knowledge"] == CARDS[1]["knowledge"], "the old man did see it"
    assert len(notes) == 1 and "《宋九》还不知道：有人推了他" in notes[0] and "崔守拙》" not in notes[0]


@pytest.mark.parametrize("answer", [{"people": ANSWER["people"][:1]}, {"people": [{**ANSWER["people"][0], "knows": ""}, ANSWER["people"][1]]}])
def test_an_answer_that_leaves_somebody_out_changes_nothing(answer):
    cards, notes, _asked = _settle(answer)
    assert cards == CARDS and len(notes) == 1 and "没有核对" in notes[0]


def test_a_card_does_not_tell_what_the_book_is_about_to_tell():
    """五月初三上门，给宋九定下四十贯的账: on that day the book opens, and he has never been there."""
    author = "廖三：赌坊收账的，左耳缺了一块。四十贯的账六月三十到期。"
    told = "赌坊收账人，左耳缺了一块。定波七年五月初三上门，给宋九看了借据。四十贯六月三十到期。"
    assert drop_dated_events(told, author) == "赌坊收账人，左耳缺了一块。给宋九看了借据。四十贯六月三十到期。"
    assert drop_dated_events("五月初三上门时，揣着借据", author) == "揣着借据"
    assert drop_dated_events("他要在八月十八大潮前把塘修完。", author) == "他要在八月十八大潮前把塘修完。"
    assert drop_dated_events("三年前在死亡名册上签过字。", author) == "三年前在死亡名册上签过字。"


def test_the_first_chapter_is_told_what_he_does_not_know_yet():
    cards, _notes, _asked = _settle(ANSWER)
    project = _director_project_from_option({"id": "p", "title": "潮信"}, {"title": "潮信", "characters": cards}, {"seed": SEED})
    project["chapters"].append({**project["chapters"][0], "id": "second"})
    first = render_epistemic_context(project, 0, active_character_names={"宋九"})
    assert "还不知道（要用到，先写他怎么知道的）：有人推了他：崔守拙后来说出来；潮簿缺三页：翻旧簿时发现" in first
    assert "可作为行动依据：自己是水文观测员孟川" in first
    assert "还不知道（要用到" not in render_epistemic_context(project, 1, active_character_names={"宋九"}), "the ledger takes over"
    assert "开书时还不知道：有人推了他" in _limits(project)
