"""What happened before the book began is thought out on its own, and everything else is built on it."""
from __future__ import annotations

import asyncio
import json

import pytest

from app.planning.affair import affair_text, design_affair, doubts_about, silence_entry, with_affair
from app.planning.answers import check_answers, settle_answers, told_by_another, two_doers
from app.planning.prompts import DIRECTOR_AFFAIR_PROMPT
from app.planning.reveals import schedule_text
from app.story.unexplained import SILENCE

SPEC = (
    "宋九是在望潮台上被人推下来的。钟四娘三年前被逼着按了手印，认下是盐户偷工。那一年的潮簿缺了三页。"
    "宋九夹层里有半块木潮牌，另外半块在谁手里，就是谁约他上的望潮台。"
)
PROJECT = {
    "settings": {}, "production_spec": SPEC, "narrative": {"target_chapters": 30}, "planning": {"volumes": []},
    "characters": [
        {"name": "孟川", "aliases": ["宋九"], "role": "主角，潮房书手"},
        {"name": "钟四娘", "role": "宇字塘段长", "description": "宇字塘段长，不识字"},
        {"name": "韩敬斋", "role": "塘务通判", "description": "塘务通判，清廉"},
    ],
    "memory": {"plot_threads": [
        {"title": "是谁把宋九推下望潮台？", "source": "author"}, {"title": "缺的三页是谁撕的？", "source": "author"}, {"title": "渡口的灯", "source": "chapter"},
    ]},
}
PAST = (
    "定波四年八月十七，宇字塘闸官冯七照官颁潮历的时刻开闸，海水早来一个时辰，塘垮了。他只是照历办事，可按律要他全家抵罪，"
    "他便撕了当天的三页潮簿。三年后宋九翻到撕剩的页根，拿这件事向他要四十贯。"
)
GUILTY = {"name": "冯七", "identity": "宇字塘闸官", "harm": True, "why": "照历开闸淹死了人，按律全家抵罪", "fate": "冯七在塘上认下开闸的事"}
DESIGNED = {
    "past": PAST, "signs": ["半块潮牌：开闸的凭证，他不敢扔，丢了牌就是私开塘闸"], "choice": "说出冯七，还是用他手里的闸牌开闸救人",
    "dropped": ["赌坊叫人推的：和大潮没有关系", "崔守拙推的：和他后来作证对不上"],
    "answers": [
        {"number": 1, "people": [GUILTY], "truth": "冯七约宋九上望潮台，争夺中把他推了下去，怕开闸的事被翻出来", "reveal": "冯七拿出另外半块潮牌"},
        {"number": 2, "people": [GUILTY], "truth": "冯七撕了三页潮簿，上面记着海水早来一个时辰", "reveal": "崔守拙记得那天的鼓点"},
    ],
}
SIDES = {"people": [{"name": "钟四娘", "side": "受害", "quote": "钟四娘三年前被逼着按了手印"}, {"name": "韩敬斋", "side": "不明", "quote": ""}]}


def _model(designed: dict, asked: list, refused: list):
    async def ask(_settings, messages, *, schema, validate, **options):
        asked.append((messages[0]["content"][:20], messages[1]["content"], options["think"]))
        if "people" in schema["properties"]:
            validate(SIDES)
            return SIDES, []
        try:
            validate(designed)
        except ValueError as exc:
            refused.append(str(exc))
            raise
        return designed, []
    return ask


def test_the_old_affair_is_thought_out_before_the_bible():
    asked, refused = [], []
    affair, notes = asyncio.run(design_affair(PROJECT, _model(DESIGNED, asked, refused)))
    told = asked[1][1]
    assert "1. 是谁把宋九推下望潮台？\n2. 缺的三页是谁撕的？" in told and "渡口的灯" not in told, "only what the author has left open"
    assert "【作者写明清白的人】\n- 钟四娘" in told and "- “另外半块在谁手里，就是谁约他上的望潮台”" in told and asked[1][2]
    assert affair["past"] == PAST and [item["question"] for item in affair["answers"]] == ["是谁把宋九推下望潮台？", "缺的三页是谁撕的？"]
    assert notes[0].startswith("谜底已经先单独想好：定波四年") and "赌坊叫人推的" in notes[1] and not refused
    text = affair_text(affair)
    assert "照它写，不要另想一套" in text and f"书开始以前：{PAST}" in text and "真相揭开时逼主角选的：说出冯七" in text
    assert "最后怎么样（ending_state 照它写）：\n- 冯七在塘上认下开闸的事" in text and affair["fates"] == [GUILTY["fate"]], "said once for both answers"


CLOUD = {"base_url": "https://api.example.test/v1", "api_key": "k", "model": "m"}


def _with_reveals(*reveals: str) -> dict:
    return {**DESIGNED, "answers": [{**item, "reveal": reveal} for item, reveal in zip(DESIGNED["answers"], reveals, strict=True)]}


IN_ONE = _with_reveals("塘上点名那天，冯七拿出另外半块潮牌，当众认了", "塘上点名那天，冯七拿出另外半块潮牌，说出潮簿")


def _designing(*designs: dict | None):
    """A model that thinks out one after the other; ``None`` is an answer that nobody can use."""
    asked, left = [], list(designs)

    async def ask(_settings, messages, *, schema, validate, **_options):
        if "past" not in schema["properties"]:
            validate(SIDES)
            return SIDES, []
        asked.append(messages)
        if (design := left.pop(0)) is None:
            raise ValueError("回答读不出来")
        validate(design)
        return design, []
    return ask, asked


def test_two_are_thought_out_and_the_better_one_is_taken():
    model, asked = _designing(IN_ONE, DESIGNED)
    affair, _notes = asyncio.run(design_affair({**PROJECT, "settings": CLOUD}, model))
    assert len(asked) == 2 and asked[0] == asked[1], "both at once, with the same words, and nothing is left to mend"
    assert [item["reveal"] for item in affair["answers"]] == ["冯七拿出另外半块潮牌", "崔守拙记得那天的鼓点"]
    model, asked = _designing(None, DESIGNED)
    assert asyncio.run(design_affair({**PROJECT, "settings": CLOUD}, model))[0]["past"] == PAST, "one of them is enough"
    model, asked = _designing(DESIGNED)
    assert asyncio.run(design_affair({**PROJECT, "settings": {**CLOUD, "base_url": "http://127.0.0.1:11434/v1"}}, model))[0]["past"] == PAST
    assert len(asked) == 1, "a model on this machine thinks for many minutes"


def test_what_is_still_odd_about_it_is_asked_about_once():
    model, asked = _designing(IN_ONE, IN_ONE, DESIGNED)
    affair, notes = asyncio.run(design_affair({**PROJECT, "settings": CLOUD}, model))
    again = asked[2]
    assert json.loads(again[2]["content"]) == IN_ONE and "第 1 条和第 2 条在同一个场面里揭开" in again[3]["content"] and "整份重新写出来" in again[3]["content"]
    assert affair["answers"][1]["reveal"] == "崔守拙记得那天的鼓点" and any(note.startswith("谜底改过一处：第 1 条和第 2 条") for note in notes)
    for worse in (None, IN_ONE):
        model, _asked = _designing(IN_ONE, IN_ONE, worse)
        affair, notes = asyncio.run(design_affair({**PROJECT, "settings": CLOUD}, model))
        assert affair["answers"][1]["reveal"] == IN_ONE["answers"][1]["reveal"] and not any("改过一处" in note for note in notes)


MUTE = {
    "production_spec": "半年前一场高热以后，他再也说不出话。正月十五，皇帝要在太庙当着百官亲口念祭文，念不出来，宗室就能请太后另立。",
    "book_rules": "穆珩：他再也说不出话。到全书最后一页都是这样，哪一章都不写穆珩出声说话。",
    "characters": [{"name": "林听", "aliases": ["阿蘅"], "importance": "main"}, {"name": "穆珩", "aliases": ["皇帝"]}, {"name": "拾儿"}],
}


@pytest.mark.parametrize(("truth", "reveal", "odd"), [
    ("穆珩自己抬手比新简式，林听站到帘外译出，宗室不认，顾延之拿出她抄过的旧例压住", "祭文起首，他张口无声，抬手就比", []),
    ("穆珩自己抬手比新简式，林听站到帘外译出，顾延之看见他自己比", "祭文起首，他张口无声，抬手就比，众人认下", ["没有一个人不认"]),
    ("正月十五，皇帝要在太庙当着百官亲口念祭文，他念不出来", "宗室请太后另立，他说不出话", ["没有多知道一件事", "没有一个人不认"]),
])
def test_an_answer_tells_something_and_somebody_has_to_be_won_over(truth, reveal, odd):
    found = doubts_about(MUTE, ["正月十五皇帝念不出祭文怎么办？"], {"answers": [{"number": 1, "truth": truth, "reveal": reveal}]}, MUTE["production_spec"])
    assert len(found) == len(odd) and all(words in line for words, line in zip(odd, found, strict=True))


def test_who_keeps_something_to_himself_has_done_no_harm():
    """The emperor had hidden from everybody that he is mute: twice he was 做这件事的人, and the whole explanation was lost."""
    cleared = {"穆珩": {"side": "同伴", "quote": "皇帝比手势，阿蘅说出来"}}

    def checked(question: str, truth: str, *people: dict) -> dict:
        answer = {"answers": [{"number": 1, "truth": truth, "reveal": "太庙上", "people": list(people)}]}
        check_answers(MUTE, [{"question": question}], cleared)(answer)
        return answer["answers"][0]

    together = "穆珩抬手比新简式，林听站到帘外一句一句译出"
    assert checked("皇帝念不出祭文怎么办？", together, {"name": "穆珩", "harm": True})["people"][0]["harm"] is False
    with pytest.raises(ValueError, match="穆珩被写成了做这件事的人"):
        checked("是谁烧了旧档？", together, {"name": "穆珩", "harm": True})
    with pytest.raises(ValueError, match="穆珩被写成了做这件事的人"):
        checked("旧档去了哪里？", "穆珩夜里进了档房，烧掉了那一册旧档", {"name": "穆珩", "harm": True})


def test_a_name_in_passing_is_asked_about_once():
    check = check_answers(MUTE, [{"question": "冯安知道什么？"}], {"穆珩": {"side": "同伴", "quote": "皇帝比手势"}})
    answer = {"answers": [{"number": 1, "truth": "冯安知道太后命他锁殿，穆珩高热一夜后失声", "reveal": "他自己说", "people": []}]}
    with pytest.raises(ValueError, match="没有写他在这件事里做了什么"):
        check(answer)
    check(answer)


def test_the_bible_keeps_only_the_chapters_of_its_own_answers():
    affair = asyncio.run(design_affair(PROJECT, _model(DESIGNED, [], [])))[0]
    bible = {"theme": "说早了", "mystery_answers": [
        {"question": "缺的三页潮簿是谁撕的？", "truth": "钱有德撕的", "reveal": "塘塌以前从夹墙里找出来", "reveal_chapter": 22},
        {"question": "裴让之是来做什么的？", "truth": "来查错的", "reveal": "他自己说", "reveal_chapter": 12},
    ]}
    first, second, own = with_affair(bible, affair)["mystery_answers"]
    assert first["truth"].startswith("冯七约宋九") and first["reveal_chapter"] == 0 and first["reveal"] == "冯七拿出另外半块潮牌"
    assert second["truth"].startswith("冯七撕了三页") and second["reveal_chapter"] == 22 and second["reveal"] == "塘塌以前从夹墙里找出来"
    assert own["question"] == "裴让之是来做什么的？", "a question of its own stays"
    assert with_affair(bible, affair)["signs"] == DESIGNED["signs"], "for the cards"
    assert with_affair(bible, {"cleared": {}}) is bible and affair_text({"cleared": {}}) == ""


def test_why_nobody_ever_spoke_of_an_error_everybody_meets():
    told = "塘工见水比鼓早，只当敲鼓的打了瞌睡；报上去的人挨过板子，说是妄议官历，后来就没有人再报。冯七见了也不说。"
    affair = asyncio.run(design_affair(PROJECT, _model({**DESIGNED, "silence": told}, [], [])))[0]
    entry = silence_entry(affair)
    assert entry["title"] == SILENCE and entry["constant"] and entry["canon"] == "hard" and entry["enabled"]
    assert entry["content"].endswith("后来就没有人再报。"), "who is to be found out is not named to the writer of every chapter"
    assert silence_entry(asyncio.run(design_affair(PROJECT, _model(DESIGNED, [], [])))[0]) is None is silence_entry({}) is silence_entry({"silence": "没有。"})
    assert "为什么一向没有说出来" in DIRECTOR_AFFAIR_PROMPT and "差多少、错在哪里不写" in DIRECTOR_AFFAIR_PROMPT


def test_an_affair_that_accuses_the_wronged_is_sent_back():
    accused = {**DESIGNED, "answers": [{**DESIGNED["answers"][0], "people": [{**GUILTY, "name": "钟四娘"}], "truth": "钟四娘约宋九上望潮台，把他推了下去"}, DESIGNED["answers"][1]]}
    refused: list[str] = []
    affair, notes = asyncio.run(design_affair(PROJECT, _model(accused, [], refused)))
    assert "钟四娘被写成了做这件事的人" in refused[0]
    assert "answers" not in affair and affair["cleared"]["钟四娘"]["side"] == "受害" and "由故事圣经一起定" in notes[0]
    assert asyncio.run(design_affair({**PROJECT, "memory": {}}, _model(DESIGNED, [], []))) == ({}, []), "no mystery, no call"


def test_the_judge_reads_the_answers_beside_the_past_they_come_from():
    affair, _notes = asyncio.run(design_affair(PROJECT, _model(DESIGNED, [], [])))
    asked: list = []

    async def judge(_settings, messages, *, schema, validate, **_options):
        asked.append(messages[1]["content"])
        assert "answers" in schema["properties"], "who is cleared is known already"
        validate(DESIGNED)
        return DESIGNED, []

    bible = with_affair({"mystery_answers": [], "ending_state": "大潮早到。"}, affair)
    settled, _notes = asyncio.run(settle_answers(PROJECT, bible, judge, affair))
    assert len(asked) == 1 and f"【先单独想好的旧事，各条谜底都从它来】\n{PAST}" in asked[0]
    assert settled["mystery_answers"][0]["newcomers"] == [{"name": "冯七", "identity": "宇字塘闸官"}]
    assert settled["ending_state"] == "大潮早到。冯七在塘上认下开闸的事。" and settled["signs"] == DESIGNED["signs"]


def test_why_he_did_it_stays_with_the_answers_as_long_as_it_is_the_same_man():
    """The judge mended two answers about something else, and the man who had tried everything first lost his reasons."""
    affair, _notes = asyncio.run(design_affair(PROJECT, _model(DESIGNED, [], [])))
    assert affair["doers"] == [["冯七"]]
    why = "他一家七口都靠这份差事；先去求过塘务衙门改历，没有人听，那天不照历开闸就是抗命"
    first, second = DESIGNED["answers"]

    def settle(verdict: dict) -> dict:
        async def judge(_settings, _messages, *, validate, **_options):
            validate(verdict)
            return verdict, []
        return asyncio.run(settle_answers(PROJECT, with_affair({"mystery_answers": [], "ending_state": "大潮早到。"}, affair), judge, affair))[0]

    mended = settle({"answers": [first, {**second, "truth": "冯七撕了三页潮簿，上面只有守台人记下的真潮时", "people": [{**GUILTY, "why": f"{why}。"}]}]})
    assert mended["signs"] == DESIGNED["signs"] and mended["past"] == PAST, "another wording, the same man"
    assert mended["reasons"] == [f"冯七：{why}"], "the fuller one of two"
    other = {**GUILTY, "name": "钱有德", "identity": "赌坊东家"}
    changed = settle({"answers": [{**first, "people": [other], "truth": "钱有德约宋九上望潮台，把他推了下去，怕赌账露底"}, second]})
    assert changed["signs"] == [] and changed["past"] == "", "thought out around another man"
    text = schedule_text(mended["mystery_answers"], 16, 30, 30, mended["reasons"])
    assert f"揭开时让读者听见他自己的道理，不写成单为害人）：冯七：{why}" in text
    assert "缘故" not in schedule_text(mended["mystery_answers"], 1, 15, 30, mended["reasons"]), "an early volume is not told why"


HAN = {"name": "韩敬斋", "identity": "塘务通判", "harm": True, "why": "停了修塘的银子，八段塘都要垮", "fate": "韩敬斋摘了官帽，自己走进大牢"}
LU = {"name": "陆五", "identity": "通判署书办", "harm": True, "why": "撕页的是他，查出来要抵罪", "fate": "陆五被押上刺配的船"}
HE_PUSHED = {"number": 1, "people": [HAN, LU], "truth": "韩敬斋签字压数后，书办陆五经手撕页，持另半块潮牌约宋九上望潮台，把他推下", "reveal": "崔守拙说出来"}


def test_one_deed_has_one_doer_in_all_answers():
    """The judge gave the tower to 陆五 and left the pages with 韩敬斋."""
    he_tore = {"number": 2, "people": [HAN], "truth": "韩敬斋撕去三页，上面记着一百一十八人，他好把决口推给盐户", "reveal": "纸茬"}
    assert two_doers({1: HE_PUSHED, 2: he_tore}) == [
        "第 1 条里“撕”的是陆五（韩敬斋签字压数后，书办陆五经手撕页，持另半块潮牌约宋九上望潮台，把他推下）；"
        "第 2 条里“撕”的是韩敬斋（韩敬斋撕去三页，上面记着一百一十八人，他好把决口推给盐户）"
    ], "and 推给盐户 is no push"
    agreed = {**he_tore, "people": [HAN, LU], "truth": "韩敬斋压数以后，撕去三页的是陆五"}
    assert two_doers({1: HE_PUSHED, 2: agreed}) == [], "said the other way round it is the same man"
    asked, verdicts = [], [{"answers": [HE_PUSHED, he_tore]}, {"answers": [HE_PUSHED, agreed]}]

    async def judge(_settings, messages, *, validate, **_options):
        asked.append(messages[1]["content"])
        verdict = verdicts[min(len(asked), len(verdicts)) - 1]
        validate(verdict)
        return verdict, []

    bible: dict = {"ending_state": "大潮早到。韩敬斋辞了官。", "mystery_answers": [
        {"question": "是谁把宋九推下望潮台？", "truth": "韩敬斋推的，他怕旧事翻出来"}, {"question": "缺的三页是谁撕的？", "truth": he_tore["truth"]},
    ]}
    settled, _notes = asyncio.run(settle_answers(PROJECT, bible, judge, {"cleared": {"钟四娘": {"side": "受害", "quote": "被逼着按了手印"}}}))
    assert len(asked) == 2 and "同一件事写成了两个人做的" in asked[1] and "就定下一个人" in asked[1] and "同一件事写成了" not in asked[0]
    assert [item["truth"] for item in settled["mystery_answers"]] == [HE_PUSHED["truth"], agreed["truth"]]
    assert settled["mystery_answers"][0]["fates"] == [HAN["fate"], LU["fate"]], "the ending is read against what becomes of them"
    assert "signs" not in settled
    asked.clear()
    verdicts[1] = verdicts[0]
    bible["signs"] = ["韩敬斋每月十五叫人送药"]
    settled, _notes = asyncio.run(settle_answers(PROJECT, bible, judge, {"cleared": {"钟四娘": {"side": "受害", "quote": "被逼着按了手印"}}}))
    assert len(asked) == 2 and settled["mystery_answers"][1]["truth"] == he_tore["truth"], "asked once more, never refused"
    assert settled["signs"] == [], "thought out for another culprit"


HOLDS = {
    "number": 1, "people": [HAN], "truth": "另外半块潮牌一直在韩敬斋的图匣底层，约宋九上望潮台时用它对牌",
    "reveal": "六月三十廖三上门，韩敬斋取出另半块牌", "chapter": 15,
}
PUSHED = {"number": 2, "people": [HAN], "truth": "韩敬斋约宋九上望潮台，把他推下，踩断两指", "reveal": "崔守拙当众说出来", "chapter": 27}
ASKED = ["另外半块潮牌在谁手里？", "是谁把宋九推下望潮台？"]
SIGNS = ["另外半块在谁手里，就是谁约他上的望潮台"]


def test_an_answer_that_names_the_man_of_a_later_one():
    """Who holds the tally came out in chapter 15, who pushed him in 27: for twelve chapters nobody may see what the reader knows."""
    rows, chapters = {1: HOLDS, 2: PUSHED}, {1: 15, 2: 27}
    assert told_by_another(rows, ASKED, chapters, []) == [(1, 2, "韩敬斋")], "it tells the very deed"
    silent = {**HOLDS, "truth": "另外半块潮牌在韩敬斋的图匣底层，他怕销毁了反露痕迹"}
    assert told_by_another({1: silent, 2: PUSHED}, ASKED, chapters, SIGNS) == [(1, 2, "韩敬斋")], "the author says what it means"
    assert told_by_another({1: silent, 2: PUSHED}, ASKED, chapters, []) == []
    for early, late in ((27, 27), (25, 27), (28, 27), (0, 27)):
        assert told_by_another(rows, ASKED, {1: early, 2: late}, SIGNS) == []
    tore = {**HOLDS, "truth": "韩敬斋撕了三页潮簿，锁在图匣里"}
    both = {**PUSHED, "truth": "韩敬斋撕了三页潮簿，又约宋九上望潮台，把他推下"}
    assert told_by_another({1: tore, 2: both}, ["缺的三页写了什么？", ASKED[1]], chapters, SIGNS) == [], "one man, another deed"
    other = {**HOLDS, "people": [{**HAN, "name": "冯七"}], "truth": "另外半块潮牌在闸官冯七手里，是他捡去的"}
    assert told_by_another({1: other, 2: PUSHED}, ASKED, chapters, SIGNS) == [], "another man"
    assert told_by_another(rows, [ASKED[0], "望潮台上那天出了什么事？"], chapters, SIGNS) == [], "it asks for no name"


def test_two_answers_that_are_one_come_out_together():
    asked: list[str] = []

    def settle(*verdicts):
        async def judge(_settings, messages, *, validate, **_options):
            asked.append(messages[1]["content"])
            verdict = verdicts[min(len(asked), len(verdicts)) - 1]
            validate(verdict)
            return verdict, []

        asked.clear()
        bible: dict = {"ending_state": "大潮早到。韩敬斋辞了官。", "mystery_answers": [
            {"question": question, "truth": row["truth"], "reveal_chapter": row["chapter"]} for question, row in zip(ASKED, (HOLDS, PUSHED), strict=True)
        ]}
        return asyncio.run(settle_answers(PROJECT, bible, judge, {"cleared": {"钟四娘": {"side": "受害", "quote": "被逼着按了手印"}}}))

    mended = {**HOLDS, "chapter": 27, "reveal": "崔守拙说完，韩敬斋把另半块牌放在案上"}
    settled, notes = settle({"answers": [HOLDS, PUSHED]}, {"answers": [mended, PUSHED]})
    assert len(asked) == 2 and "第 1 条（第 15 章）一揭开，读者就知道第 2 条（第 27 章）问的是韩敬斋" in asked[1] and "说破了另一条" not in asked[0]
    assert [item["reveal_chapter"] for item in settled["mystery_answers"]] == [27, 27] and settled["mystery_answers"][0]["reveal"] == mended["reveal"]
    assert not any("挪到第" in note for note in notes)
    settled, notes = settle({"answers": [HOLDS, PUSHED]})
    first = settled["mystery_answers"][0]
    assert first["reveal_chapter"] == 27 and first["reveal"] == f"和“{ASKED[1]}”在同一章揭开", "asked twice, the program moves it"
    assert any(f"谜底“{ASKED[0]}”挪到第 27 章" in note for note in notes)
