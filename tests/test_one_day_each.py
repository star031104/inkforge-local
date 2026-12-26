"""A turning point tells one day, the climax tells what the lead does, and good corrections are not refused for a false reason."""
from __future__ import annotations

import asyncio

import pytest

from app.planning import prompts
from app.planning.beat_review import CUT, by_words_only, complete_beats, review_beats
from app.planning.beats import normalize_beats, volume_duties
from app.planning.read_through import INSISTED, Reading, correct_lines
from app.planning.schedule import Finale, date_problems, fixed_day_of, misdated, one_day_each
from app.planning.validation import character_name_bigrams

CLIMAX = "八月十八，宋九把午时初刻报给知府和裴让之，祭典撤下，三千民夫和百姓避开；次日钟四娘在旧闸口点名，韩敬斋当众认数。"
FINALE = Finale("定波七年八月十八", "大潮", 27, (28, 29, 30))
CAST = {"characters": [{"name": name} for name in ("宋九", "裴让之", "钟四娘", "韩敬斋")]}


def _beat(number: int, date: str, event: str, *covers: str, **extra) -> dict:
    return {
        "number": number, "date": date, "scene": "塘上站满了人", "event": event, "method": "动手做成",
        "covers": list(covers), "gain": "", "reader_learns": "", "climax": False, **extra,
    }


DUTIES = [
    {"code": "T1", "kind": "T", "text": "八月十八，宋九把午时初刻报给知府和裴让之，祭典撤下，三千民夫和百姓避开。"},
    {"code": "T2", "kind": "T", "text": "八月十九，钟四娘在旧闸口点名，韩敬斋当众认数。"},
    {"code": "D1", "kind": "D", "text": "八月十八：大潮与祭潮大典"},
]
TOLD = "宋九把实测的午时初刻报给知府和裴让之，知府下令撤下祭典，三千民夫和百姓退上高坡，塘上只剩他一个人没走"
EMPTY = "大潮提前拍到天字塘，三千民夫和百姓抢上高坡，鼓灯大乱，塘没有决"


@pytest.mark.parametrize("point, parts", [
    (CLIMAX, ["八月十八，宋九把午时初刻报给知府和裴让之，祭典撤下，三千民夫和百姓避开。", "八月十九，钟四娘在旧闸口点名，韩敬斋当众认数。"]),
    ("八月初一，他把信交到掌柜手里，第二天，掌柜带人搬空了铺子，三天后，铺子在夜里烧成了一片白地。",
     ["八月初一，他把信交到掌柜手里。", "八月初二，掌柜带人搬空了铺子。", "八月初五，铺子在夜里烧成了一片白地。"]),
    ("五月初三，宋九醒来，右手两指已断，六月三十到期的四十贯压在身上。", ["五月初三，宋九醒来，右手两指已断，六月三十到期的四十贯压在身上。"]),
    ("八月十八，大潮到；次日退。", ["八月十八，大潮到；次日退。"]),
    ("他等了一夜，次日她来了，把钥匙放在桌上就走。", ["他等了一夜，次日她来了，把钥匙放在桌上就走。"]),
])
def test_a_turning_point_that_runs_into_the_next_day_becomes_two(point, parts):
    assert one_day_each([point, ""]) == parts


def test_what_a_turning_point_tells_of_the_authors_day_belongs_into_its_chapter():
    beats = [_beat(27, "定波七年八月十八", TOLD, "D1"), _beat(28, "定波七年八月二十", "钟四娘在旧闸口点名，韩敬斋当众认数", "T1", "T2")]
    assert [(item["number"], duty["code"]) for item, duty, _days in misdated(beats, DUTIES)] == [(28, "T1")], "T2 may lie a day beside its own"
    assert "只能排在那一天的章" in date_problems(beats, DUTIES)[0] and fixed_day_of(DUTIES[1], DUTIES) == ""
    done = complete_beats(beats, DUTIES, span=(27, 28), final=False)
    assert done[0]["covers"] == ["D1", "T1"] and done[1]["covers"] == ["T2"]
    vague = [DUTIES[0], {"code": "D1", "kind": "D", "text": "八月：收潮银"}]
    assert not misdated([_beat(27, "定波七年八月十六", TOLD, "T1")], vague), "八月 is no day that would bind a chapter"


def _problems(event: str, **extra) -> list[str]:
    beats = [_beat(27, "定波七年八月十八", event, "D1", "T1", **extra), _beat(28, "定波七年八月十九", "钟四娘在旧闸口点名，韩敬斋当众认数", "T2")]
    return [text for text in review_beats(
        beats, DUTIES, span=(27, 30), final=True, names=character_name_bigrams(CAST), finale=FINALE,
    ) if "却没有写到" in text]


def test_the_climax_tells_what_the_lead_does_and_not_only_what_comes_over_him():
    assert _problems(TOLD) == []
    [problem] = _problems(EMPTY)
    assert "T1" in problem and "午时初刻报给知府" in problem and "高潮这一天谁做了这件事" in problem
    assert "三千民夫" not in problem, "only what is missing is named"
    assert _problems(EMPTY, gain="宋九当面把午时初刻报给知府，祭典撤下") == [], "it may stand in any line the chapter is built from"


def _reading(*new: str, robbed: bool = False) -> Reading:
    """A plan against whose rewritten line the program has something to say."""
    def complaints(items):
        return list(new) if "报给知府" in items[0]["event"] else []

    return Reading(
        what="第 2 卷的节拍表", rows=lambda items: [("27.event", "第27章事件", items[0]["event"])],
        faults=lambda items: len(complaints(items)) + (CUT if robbed and complaints(items) else 0), complaints=complaints,
    )


WORDS = "第 27 章把第 29 章的关键转折提前写掉了（八月十八，宋九把午时初刻），它只能写到那之前的一步"


def _insist(reading: Reading, times: int = INSISTED) -> tuple[list[str], list[str]]:
    """``(the event in the end, what the readers were told)`` after so many readers wanted the same line changed."""
    items, told = [_beat(27, "定波七年八月十八", EMPTY)], []
    for _reader in range(times):
        items, _taken, left = correct_lines(items, reading, [{"code": "27.event", "before": items[0]["event"], "after": TOLD, "fact": "确认午时初刻报潮撤典"}])
        told += left
    return items[0]["event"], told


def test_a_refusal_says_what_it_is_that_the_program_has_against_the_line():
    event, told = _insist(_reading(WORDS), times=1)
    assert event == EMPTY and "第 29 章的关键转折提前写掉了" in told[0] and "丢了这一章" not in told[0]
    assert "丢了这一章必须写到的事" in _insist(_reading(WORDS, robbed=True), times=1)[1][0]


def test_three_readers_who_say_the_same_are_right_against_a_count_of_words():
    assert by_words_only(WORDS) and not by_words_only("第 27 章把谜团“是谁推的”的答案写出来了，这一章只能露出一条线索")
    event, told = _insist(_reading(WORDS))
    assert event == TOLD and len(told) == INSISTED - 1
    assert _insist(_reading(WORDS), times=INSISTED - 1)[0] == EMPTY
    assert _insist(_reading(WORDS, robbed=True), times=9)[0] == EMPTY, "nobody may take out what the chapter is there for"
    leak = "第 27 章把谜团“是谁推的”的答案写出来了，这一章只能露出一条线索"
    assert _insist(_reading(leak), times=9)[0] == EMPTY, "an answer given away is no matter of opinion"
    assert _insist(_reading(WORDS, leak), times=9)[0] == EMPTY


def test_a_day_written_in_figures_is_written_out():
    [row] = normalize_beats({"beats": [{"number": 27, "date": "定波七年八月18", "event": "八月18，潮到塘下，八月初十九，水退"}]}, [27], set())
    assert row["date"] == "定波七年八月十八" and row["event"] == "八月十八，潮到塘下，八月十九，水退"


def test_the_volume_itself_carries_the_turning_points_one_day_each():
    from app.planning.beats import plan_volume_beats
    from app.storage.schema.project import ensure_project_defaults

    project = ensure_project_defaults({
        **CAST, "id": "p", "title": "t", "settings": {"base_url": "https://api.example.test/v1", "api_key": "k", "model": "m"}, "planning": {
            "master": {"ending_state": "塘保住了。"}, "fixed_dates": [{"date": "定波七年八月十八", "event": "大潮与祭潮大典"}],
            "volumes": [{"id": "v", "number": 1, "title": "下", "chapter_start": 1, "chapter_end": 8, "chapters": [], "time_span": "定波七年七月初一至八月二十五", "turning_points": [CLIMAX]}],
        },
    })

    dates = ("七月初一", "七月初十", "七月二十", "七月廿八", "八月初八", "八月十八", "八月十九", "八月廿五")
    sheet = [_beat(number, f"定波七年{date}", f"他在第{number}处塘段做成一件不同的事") for number, date in enumerate(dates, start=1)]
    sheet[5]["event"], sheet[6]["event"], sheet[6]["covers"] = TOLD, "钟四娘在旧闸口点名，韩敬斋当众认数", ["T1"]

    async def model(_settings, _messages, *, validate=None, **_options):
        for answer in ({"beats": sheet}, {"conflicts": [], "traces": [], "same_person": [], "links": []}):
            try:
                if validate:
                    validate(answer)
                return answer, []
            except (ValueError, KeyError, TypeError):
                continue
        raise ValueError("没有回答")

    volume = project["planning"]["volumes"][0]
    beats, _notes = asyncio.run(plan_volume_beats(project, volume, model))
    assert volume["turning_points"] == one_day_each([CLIMAX]) and [item["text"] for item in volume_duties(project, volume) if item["kind"] == "T"] == volume["turning_points"]
    height = next(item for item in beats if item["climax"])
    assert height["date"].endswith("八月十八") and height["turns"] == volume["turning_points"][:1], "the lead's part of that day stands in the chapter of that day"


def test_the_prompts_ask_for_the_lead_at_the_height_and_name_no_book():
    beats, reader = prompts.DIRECTOR_VOLUME_BEATS_PROMPT, prompts.DIRECTOR_READ_THROUGH_PROMPT
    assert "高潮那一章的 event 从主角写起" in beats and "写明是谁准的" in beats and "写在墙上的字揣不走" in reader
    assert not [word for word in ("绳结", "潮", "塘", "知府") if word in (beats + reader).replace("高潮", "")]
