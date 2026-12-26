"""Whoever acts on somebody's word is heard of again: what was foretold came, or did not."""
from __future__ import annotations

import asyncio

from app.planning import prompts
from app.planning.chapter_questions import question_chapters
from app.planning.doubts import beat_rows
from app.planning.outcomes import MOST, untold
from app.planning.read_through import Reading
from app.storage.schema.project import ensure_project_defaults

CLOUD = {"base_url": "https://api.example.test/v1", "api_key": "k", "model": "m"}


def _beat(number: int, date: str, event: str, **extra) -> dict:
    return {
        "number": number, "date": f"定波七年{date}", "scene": "塘上", "event": event, "method": "", "covers": [],
        "gain": "", "reader_learns": "", "climax": False, **extra,
    }


SHEET = [
    _beat(9, "六月三十", "廖三来收四十贯，宋九拿铺保顶了四贯，约好每月交十五册"),
    _beat(10, "七月初十", "宋九劝钟四娘让六十二户停工避小潮，钟四娘宁白停半日，当场照做", gain="劝成六十二户停工避小潮"),
    _beat(11, "七月十三", "廖三来取抄账，宋九交了六册，还差九册"),
    _beat(12, "七月二十", "宋九押上自己的潮牌，借旧簿一夜"),
    _beat(13, "七月廿三", "豆子把旧簿送回，潮牌没有还"),
    _beat(14, "七月廿四", "裴让之约宋九后天对旧簿"),
    _beat(15, "七月廿六", "宋九把私记交给裴让之，等他回话"),
]
STOPPED = {"code": "10.event", "quote": "让六十二户停工避小潮", "awaits": "那天的小潮到底来没来？", "outcome": ""}


def _rows(sheet=None):
    return beat_rows(sheet or SHEET, {})


def _asked(*waits: dict) -> list[str]:
    return [item["code"] for item in untold({"waits": list(waits)}, _rows())]


def test_what_was_done_on_his_word_and_never_heard_of_again_is_asked():
    question, = untold({"waits": [STOPPED]}, _rows())
    assert question["code"] == "10.event" and question["key"] == "untold 10"
    assert question["ask"] == "“让六十二户停工避小潮”，后来怎样了？那天的小潮到底来没来？"
    plain, = untold({"waits": [{**STOPPED, "awaits": ""}]}, _rows())
    assert plain["ask"].startswith("“让六十二户停工避小潮”，后来怎样了？说的那件事来没来")
    assert _asked({**STOPPED, "outcome": "小潮午后漫过了闸口"}) == ["10.event"], "words that stand nowhere"
    assert _asked({**STOPPED, "quote": "六十二户停工避小潮，钟四娘宁白停半日，当场照做", "outcome": "钟四娘宁白停半日，当场照做"}) == ["10.event"], (
        "that she did it is not what came of it"
    )


def test_that_she_did_as_she_was_told_is_no_outcome():
    """The third time he quoted the first half of the line, and the second half, 当场照做, for what came of it."""
    for agreed in ("当场照做", "钟四娘宁白停半日，当场照做。", "当场照做，"):
        assert _asked({**STOPPED, "outcome": agreed}) == ["10.event"], agreed
    sheet = [*SHEET[:2], {**SHEET[2], "event": "廖三点头应下，六十二户的盐担一担没丢"}, *SHEET[3:]]
    for text, asked in (("廖三点头应下", ["10.event"]), ("六十二户的盐担一担没丢", [])):
        assert [item["code"] for item in untold({"waits": [{**STOPPED, "outcome": text}]}, _rows(sheet))] == asked, text


def test_what_stands_in_front_of_it_in_the_line_has_not_come_of_it():
    """见水痕比官历早 is why she believes him, a week before the tide he warns her of."""
    sheet = [SHEET[0], {**SHEET[1], "event": f"七月初三那回她见水痕比官历早，才信他；{SHEET[1]['event']}，天黑前潮漫过闸口"}, *SHEET[2:]]
    for text, asked in (("她见水痕比官历早", ["10.event"]), ("天黑前潮漫过闸口", [])):
        assert [item["code"] for item in untold({"waits": [{**STOPPED, "outcome": text}]}, _rows(sheet))] == asked, text


def test_what_the_volume_tells_the_end_of_is_left_alone():
    agreed = {"code": "9.event", "quote": "约好每月交十五册"}
    assert _asked({**agreed, "outcome": "宋九交了六册，还差九册"}) == []
    assert _asked({"code": "12.event", "quote": "押上自己的潮牌", "outcome": "潮牌没有还"}) == []
    assert _asked({"code": "11.event", "quote": "廖三来取抄账", "outcome": "廖三来收四十贯"}) == ["11.event"], "it ended before it was agreed upon"
    bound = beat_rows([{**SHEET[1], "covers": ["T1"]}, *SHEET[2:]], {"T1": "当日午后小潮漫过闸口，人都在高处"})
    assert "当日午后小潮漫过闸口" in bound[0][1] + bound[1][1]
    assert untold({"waits": [{**STOPPED, "outcome": "当日午后小潮漫过闸口"}]}, bound) == [], "what the chapter is bound to will be told"


def test_what_a_closing_volume_leaves_open_belongs_to_the_next_one():
    assert _asked(
        {"code": "14.event", "quote": "约宋九后天对旧簿", "outcome": ""}, {"code": "15.event", "quote": "把私记交给裴让之", "outcome": ""},
    ) == []


def test_one_question_a_chapter_and_a_handful_of_a_volume():
    many = [{"code": f"{number}.event", "quote": row["event"][:12], "outcome": ""} for number, row in zip(range(9, 16), SHEET)]
    assert _asked(*many, *many) == [f"{number}.event" for number in range(9, 9 + MOST)]
    assert untold({"waits": [None, {"code": "99.event", "quote": "没有这一章", "outcome": ""}, {}]}, _rows()) == []
    assert untold({}, _rows()) == untold(None, _rows()) == untold({"waits": "10"}, _rows()) == []


def _project() -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "t", "settings": CLOUD, "production_spec": "【主角】书手宋九。", "characters": [{"name": "宋九", "importance": "main"}],
        "planning": {"master": {}, "fixed_dates": [], "volumes": []},
    })


def _hear(*turns):
    asked, waiting = [], list(turns)

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return waiting.pop(0) if waiting else {"questions": []}, []

    reading = Reading(what="第 1 卷的节拍表", rows=_rows, faults=lambda _rows: 0)
    items, notes = asyncio.run(question_chapters(_project(), [dict(item) for item in SHEET], reading, completion))
    assert len(reading.answered) == len([note for note in notes if note.startswith("听众追问")]), "whoever cuts the lines back is told"
    return items, notes, asked


def test_what_came_of_it_is_written_into_the_chapter_and_not_asked_twice():
    came = f"{SHEET[1]['event']}；未时小潮漫过旧闸，盐担子都已经在高处"
    answer = {"number": 1, "settled": "", "answer": "小潮未时就到，六十二户一担盐没有丢。", "edits": [{"code": "10.event", "quote": SHEET[1]["event"], "rewrite": came}]}
    items, notes, asked = _hear({"waits": [STOPPED], "questions": []}, {"answers": [answer]}, {"waits": [STOPPED], "questions": []})
    assert items[1]["event"] == came and len(asked) == 3 and len(notes) == 1
    assert "1. “让六十二户停工避小潮”，后来怎样了" in asked[1] and "答：小潮未时就到" in asked[2]


def test_a_list_nobody_answers_is_put_again():
    _items, notes, asked = _hear({"waits": [STOPPED], "questions": []}, {"answers": []}, {"waits": [], "questions": []}, {"answers": []}, {"answers": []})
    assert "后来怎样了" in asked[1] and "后来怎样了" in asked[3] and notes[-1].startswith("第 1 卷的节拍表还有 1 处问出来了、没有写进去")


def test_the_listener_lists_before_he_asks():
    text = prompts.DIRECTOR_CHAPTER_QUESTIONS_PROMPT
    assert text.index("先写 waits") < text.index("再写 questions") and text.rstrip().endswith('"why":""}]}')
    assert text.index("- awaits：") < text.index("- outcome：") and '{"waits":[{"code":"","quote":"","awaits":"","outcome":""}]' in text
