"""What happened before the book began is thought out on its own, and everything else is built on it."""
from __future__ import annotations

import asyncio

from app.planning.affair import affair_text, design_affair, with_affair
from app.planning.answers import settle_answers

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
    assert with_affair(bible, {"cleared": {}}) is bible and affair_text({"cleared": {}}) == ""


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
    assert settled["ending_state"] == "大潮早到。冯七在塘上认下开闸的事。"
