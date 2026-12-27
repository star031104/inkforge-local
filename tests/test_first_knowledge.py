"""What a person knows when the first scene opens, and what he is to find out."""
import asyncio

import pytest

from app.director.incubator import _director_project_from_option
from app.planning.author_facts import drop_dated_events
from app.planning.first_knowledge import settle_first_knowledge
from app.planning.read_through import _limits
from app.story.authority_text import character_card
from app.story.epistemics import NOT_YET_KNOWN, render_epistemic_context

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
    {"name": "宋九", "knows": "自己是水文观测员孟川；醒来时右手两指断了，躺在潮房里", "later": ["有人推了他：崔守拙后来说出来", "潮簿缺三页：翻旧簿时发现", ""],
     "goal": "先弄清自己在哪里", "state": "右手两指断了，躺在一间堆满簿子的屋里"},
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
    assert cards[0]["learns_later"] == ["有人推了他：崔守拙后来说出来", "潮簿缺三页：翻旧簿时发现", "谁把宋九推下望潮台：后来才一步步查明"], (
        "what the whole book asks he has to find out, and what is there already is not told twice"
    )
    assert cards[1]["knowledge"] == CARDS[1]["knowledge"], "the old man did see it"
    assert len(notes) == 1 and "《宋九》还不知道：有人推了他" in notes[0] and "崔守拙》" not in notes[0]


def test_a_man_in_another_mans_life_has_nothing_from_hearsay():
    """欠赌坊四十贯，六月三十到期 stood on his card; so nobody had to tell him, and the reader heard of it out of the blue."""
    seed = (
        "孟川是水文站观测员，在潮位站干了十四年。六年前他晚报二十分钟，同事老梁没能撤下来。"
        "他醒来时成了临潮府潮房的书手宋九，欠赌坊四十贯，人人都当他是混日子的。私自推算潮时都叫私潮，查实杖八十。"
    )
    units = [{"id": number, "section": "", "text": text + "。"} for number, text in enumerate(seed.rstrip("。").split("。"), start=1)]
    facts = {**FACTS, "units": units, "people": [{"name": "孟川", "aliases": ["宋九"], "on_stage": True, "ids": [1, 3], "hidden_ids": [2]}]}
    card = {
        "name": "孟川", "aliases": ["宋九"], "role": "主角", "knowledge": "欠赌坊四十贯；私潮是罪", "goal": "还清欠账，查清旧潮簿", "state": "欠赌坊四十贯",
        "secrets": "他是水文站观测员，六年前晚报二十分钟。原来的宋九是被人推下来的；人人都当他是混日子的。",
    }
    now = {"goal": "先弄清这是哪里", "state": "躺在一堆簿子中间，右手两指肿得发紫"}
    lived = [{"fact": "在潮位站干了十四年", "how": "经历"}, {"fact": "六年前晚报二十分钟，老梁没撤下来", "how": "经历"}]
    right = [*lived, {"fact": "右手两指断了，躺在一间堆满簿子的屋里", "how": "眼前"}]
    wrong = [
        *right, {"fact": "醒来成了书手宋九", "how": "经历"}, {"fact": "欠赌坊四十贯", "how": "眼前"},
        {"fact": "私自推算潮时要杖八十", "how": "经历"}, {"fact": "人人当他混日子", "how": "听说"},
    ]
    refused: list[str] = []

    def settle(*answers):
        async def completion(_settings, messages, *, validate, **_options):
            assert "孟川在第一个场面里才成了宋九" in messages[-1]["content"]
            for number, knows in enumerate(answers, start=1):
                answer = {"people": [{"name": "孟川", "knows": knows, "later": ["谁推的他：守台人后来说"], **now}]}
                try:
                    validate(answer)
                    return answer, []
                except ValueError as exc:
                    refused.append(str(exc))
                    if number == len(answers):
                        raise
            raise AssertionError

        return asyncio.run(settle_first_knowledge({"settings": {}}, {"seed": seed}, [card], facts, completion))[0][0]

    known = "在潮位站干了十四年；六年前晚报二十分钟，老梁没撤下来；右手两指断了，躺在一间堆满簿子的屋里"
    assert settle(right)["knowledge"] == known and refused == []
    # Refused for the words 推算潮时, his own trade went to what he is to learn: 翻旧潮簿时想起水文站十四年本事.
    trade = [*lived, {"fact": "自己懂潮位观测和推算潮时", "how": "经历"}, {"fact": "右手两指被人踩断了，不能握笔", "how": "眼前"}]
    assert settle(trade)["knowledge"].endswith("自己懂潮位观测和推算潮时；右手两指断了，不能握笔") and refused == [], "broken he sees, by whom he does not"
    settled = settle(wrong, right)
    assert settled["knowledge"] == known and settled["secrets"] == "他是水文站观测员，六年前晚报二十分钟。"
    assert (settled["first_goal"], settled["state"], settled["goal"]) == (now["goal"], now["state"], card["goal"])
    for fact in ("醒来成了书手宋九", "欠赌坊四十贯", "私自推算潮时要杖八十", "人人当他混日子"):
        assert fact in refused[0]
    assert "十四年" not in refused[0] and "右手" not in refused[0]
    kept = settle(wrong, wrong)
    assert kept["knowledge"] == known, "asked for twice in vain, the program takes it out"
    assert kept["learns_later"][:2] == ["醒来成了书手宋九：先要听人说起或亲眼看见", "欠赌坊四十贯：先要听人说起或亲眼看见"]
    assert kept["learns_later"][-3:] == ["谁推的他：守台人后来说", "谁把宋九推下望潮台：后来才一步步查明", "潮簿缺的三页写了什么：后来才一步步查明"]
    old_form = "在潮位站干了十四年；欠赌坊四十贯；人人都当他是混日子的"
    assert settle(old_form, old_form)["knowledge"] == "在潮位站干了十四年", "one line with semicolons is taken apart"
    nothing = settle("欠赌坊四十贯", "欠赌坊四十贯")
    assert nothing["knowledge"].startswith("只记得自己原来的事") and nothing["learns_later"][0].startswith("欠赌坊四十贯：")
    # A wish and a state that come from the other man's life are asked for again, then set aside.
    refused.clear()
    now.update(goal="还清赌坊四十贯，在潮房站稳", state="欠赌坊四十贯，六月三十到期")
    kept = settle(right, right)
    assert "goal 写孟川那一刻想的事" in refused[0] and "state 只写孟川那一刻身上" in refused[0]
    assert kept["first_goal"].startswith("先弄清楚自己在哪里") and kept["state"] == card["state"]
    first, later = character_card(kept, 1), character_card(kept, 2)
    assert "这时候想的：先弄清楚自己在哪里" in first and "查清旧潮簿" not in first
    assert "目标：还清欠账，查清旧潮簿" in later


def test_what_he_thinks_of_the_others_is_put_back_to_the_first_day():
    """敬他修塘不要命，又疑他签字压数: the writer of chapter 1 read that about a man he had not met yet."""
    cards = [
        {**CARDS[0], "relationships": "对崔守拙，觉得他像知道什么。欠着自己一个道歉。"},
        {**CARDS[1], "relationships": "对宋九，心里有愧，后来替他作证。对豆子，捡来养大的。"},
        {"name": "豆子", "role": "挂灯的孩子", "knowledge": "台阶有四十一级", "relationships": "对崔守拙，叫得亲。"},
    ]
    people = [
        {**ANSWER["people"][0], "ties": "对崔守拙，觉得他像知道什么。欠着自己一个道歉。"},
        {**ANSWER["people"][1], "ties": "对宋九，心里有愧。对豆子，捡来养大的。"},
        {"name": "豆子", "knows": "台阶有四十一级", "later": []},
    ]

    async def completion(_settings, messages, *, validate, **_options):
        assert "和别人：对宋九，心里有愧，后来替他作证" in messages[-1]["content"]
        validate({"people": people})
        return {"people": people}, []

    def settle(seed):
        return [card["relationships"] for card in asyncio.run(settle_first_knowledge({"settings": {}}, {"seed": seed}, cards, FACTS, completion))[0]]

    arrived = "孟川是水文站观测员。他醒来时成了书手宋九。崔守拙是守台人。"
    cards[0].update(name="孟川", aliases=["宋九"])
    people[0]["name"] = "孟川"
    assert settle(arrived) == ["欠着自己一个道歉。", "对宋九，心里有愧。对豆子，捡来养大的。", "对崔守拙，叫得亲。"], (
        "nobody here has a face for him yet; without an answer a card stays as it is"
    )
    people[1]["ties"] = "他" * 300
    assert settle(arrived)[1] == cards[1]["relationships"], "an essay is no line on a card"


def test_nobody_is_told_beforehand_who_he_really_is():
    """Six of eight cards had 宋九已换成孟川 among what they would learn; the author lets him tell one person at most."""
    seed = "孟川是水文站观测员。他醒来时成了书手宋九，欠赌坊四十贯。只有他自己知道自己是孟川。钟四娘管着六十二户盐户。"
    people = [
        {"name": "孟川", "aliases": ["宋九"], "on_stage": True, "ids": [1, 2], "hidden_ids": []},
        {"name": "钟四娘", "aliases": [], "on_stage": True, "ids": [4], "hidden_ids": []},
    ]
    units = [{"id": number, "section": "", "text": text + "。"} for number, text in enumerate(seed.rstrip("。").split("。"), start=1)]
    cards = [{"name": "孟川", "aliases": ["宋九"], "role": "主角", "knowledge": "在水文站当差"}, {"name": "钟四娘", "role": "段长", "knowledge": "管六十二户盐户"}]
    later = ["宋九已换成孟川：后来从言行察觉", "宋九像换了个人：后来认出", "宋九会算潮：后来见他推算"]
    answer = {"people": [
        {"name": "孟川", "knows": [{"fact": "在水文站当差", "how": "经历"}], "later": ["欠四十贯：听人讨债"], "goal": "先弄清这是哪里", "state": "躺在一堆簿子中间"},
        {"name": "钟四娘", "knows": [{"fact": "管六十二户盐户", "how": "经历"}], "later": later},
    ]}

    def settle(facts):
        async def completion(*_args, validate, **_options):
            validate(answer)
            return answer, []

        return asyncio.run(settle_first_knowledge({"settings": {}}, {"seed": seed}, cards, facts, completion))[0]

    facts = {**FACTS, "units": units, "people": people}
    assert settle(facts)[1]["learns_later"] == later[2:]
    # The author himself says that she will know.
    units[3]["text"] = "钟四娘管着六十二户盐户，后来知道他是孟川。"
    assert settle(facts)[1]["learns_later"] == later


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
    assert f"{NOT_YET_KNOWN}：有人推了他：崔守拙后来说出来；潮簿缺三页：翻旧簿时发现" in first
    assert "可作为行动依据：自己是水文观测员孟川" in first
    assert NOT_YET_KNOWN not in render_epistemic_context(project, 1, active_character_names={"宋九"}), "some of it he has learned, and nobody has looked it up"
    assert "开书时还不知道：有人推了他" in _limits(project)


def test_what_somebody_is_after_by_now_stands_on_his_card():
    """The debt collector's card said 六月三十前收齐四十贯 in the middle of August."""
    person = {"name": "廖三", "role": "收账的", "goal": "六月三十前收齐四十贯", "goal_history": [
        {"chapter_number": 9, "text": "七月初十来取头一批五册"}, {"chapter_number": 23, "text": "八月十三照数取五册"},
    ]}
    assert "当前目标（第23章起）：八月十三照数取五册（一开始想要的：六月三十前收齐四十贯）" in character_card(person, 24)
    assert "当前目标（第9章起）：七月初十来取头一批五册" in character_card(person, 23), "a chapter written again does not know its own end"
    assert "当前目标：六月三十前收齐四十贯" in character_card(person, 5)
    assert "可能已经实现或改变" in character_card({**person, "goal_history": []}, 15)
