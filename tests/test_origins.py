"""What turns a scene has come from somewhere, and was as good when he got it."""
from __future__ import annotations

import asyncio

from app.planning import prompts
from app.planning.chapter_questions import question_chapters
from app.planning.doubts import beat_rows
from app.planning.origins import TRACED, unfounded
from app.planning.read_through import Reading
from app.storage.schema.project import ensure_project_defaults

CLOUD = {"base_url": "https://api.example.test/v1", "api_key": "k", "model": "m"}
BEFORE = "第12章（定波七年七月二十）：宋九从纸茬上认出‘十七’‘涨’‘收’‘点’几个残字，收尸数目不全，他当场写出残文。"


def _beat(number: int, date: str, event: str) -> dict:
    return {
        "number": number, "date": f"定波七年{date}", "scene": "旧闸口", "event": event, "method": "", "covers": [],
        "gain": "", "reader_learns": "", "climax": False,
    }


SHEET = [
    _beat(16, "七月廿七", "闸官卡死宇字塘，宋九拿半块牌逼他放人取水"),
    _beat(17, "七月廿九", "裴让之验过半牌，把登记簿的抄件给了宋九一份"),
    _beat(18, "八月初二", "新垒的塘脚塌了，宋九照登记簿的抄件指出接缝无夯窝"),
    _beat(19, "八月初四", "宋九逐字念残页前半，三十一个名字一个结一个结对上"),
]
NAMES = {"code": "19.event", "quote": "念残页前半，三十一个名字", "source": "收尸数目不全，他当场写出残文", "more": "那时只有几个残字，这里是三十一个名字"}


def _asked(*holds: dict, told: str = BEFORE) -> list[dict]:
    return unfounded({"holds": list(holds)}, beat_rows(SHEET, {}), told)


def test_what_has_grown_since_he_got_it_is_asked():
    question, = _asked(NAMES)
    assert question["code"] == "19.event" and question["key"] == "unfounded 19"
    assert question["ask"] == (
        "“念残页前半，三十一个名字”，可他得来的时候写的是“收尸数目不全，他当场写出残文”。那时只有几个残字，这里是三十一个名字：多出来的从哪里来？"
    )
    for nothing in ("", "无", "没有多", "一样多。"):
        assert _asked({**NAMES, "more": nothing}) == [], nothing


def test_what_came_from_nowhere_is_asked():
    for source in ("", "裴让之在行馆给了他整份名单"):
        question, = _asked({**NAMES, "source": source, "more": ""})
        assert question["ask"].endswith("这是什么时候、从谁手里、怎么得来的？"), source or "blank"
    copy = {"code": "18.event", "quote": "照登记簿的抄件指出接缝无夯窝", "source": "把登记簿的抄件给了宋九一份", "more": ""}
    assert _asked(copy) == []
    assert _asked({**copy, "code": "16.event", "quote": "拿半块牌逼他"})[0]["code"] == "16.event", "he had it after that day"


def test_a_few_of_a_volume_and_one_of_a_chapter():
    many = [{"code": f"{row['number']}.event", "quote": row["event"][:10], "source": "", "more": ""} for row in SHEET]
    assert [item["code"] for item in _asked(*many, *many)] == [f"{number}.event" for number in range(16, 16 + TRACED)]
    assert _asked(None, {}, {"code": "40.event", "quote": "没有这一章"}) == []
    assert unfounded(None, []) == unfounded({"holds": "19"}, []) == []


def test_the_author_is_asked_and_the_answer_goes_into_the_chapter():
    asked, whole = [], "宋九摊开封簿前夜照着纸背洇痕描下的前半页，三十一个名字一个结一个结对上"
    turns = [
        {"waits": [], "holds": [NAMES], "questions": []},
        {"answers": [{"number": 1, "settled": "", "answer": "那是他封簿前夜照着纸背洇过来的墨痕描下来的。", "edits": [
            {"code": "19.event", "quote": SHEET[3]["event"], "rewrite": whole},
        ]}]},
    ]

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return turns.pop(0) if turns else {"questions": []}, []

    project = ensure_project_defaults({
        "id": "p", "title": "t", "settings": CLOUD, "production_spec": "【主角】书手宋九。", "characters": [{"name": "宋九", "importance": "main"}],
        "planning": {"master": {}, "fixed_dates": [], "volumes": []},
    })
    reading = Reading(what="第 2 卷的节拍表", rows=lambda rows: beat_rows(rows, {}), faults=lambda _rows: 0, before=BEFORE)
    items, notes = asyncio.run(question_chapters(project, [dict(item) for item in SHEET], reading, completion))
    assert items[3]["event"] == whole and len(notes) == 1
    assert "1. “念残页前半，三十一个名字”，可他得来的时候写的是" in asked[1]
    assert "上一遍问过的" in asked[2] and "照着纸背洇过来的墨痕" in asked[2]


def test_the_listener_makes_the_list_before_he_asks():
    prompt = prompts.DIRECTOR_CHAPTER_QUESTIONS_PROMPT
    assert prompt.index("先写 waits") < prompt.index("接着写 holds") < prompt.index("再写 questions")
    assert '"holds":[{"code":"","quote":"","source":"","more":""}]' in prompt
    assert not [word for word in ("潮", "塘", "知府", "绳结", "书手", "盐户", "宋九", "缺页", "调查", "证据", "证物") if word in prompt]
