"""A day reckoned from the number of a chapter is an estimate, and no proof against a day somebody planned."""
from __future__ import annotations

import asyncio

from app.planning.planned_days import day_doubts, kept_day, planned_day
from app.planning.prompts import DIRECTOR_VOLUMES_CHECK_PROMPT
from app.planning.schedule import day_in_volume, last_fixed_day
from app.planning.volume_agree import agree_volumes

FIXED = [
    {"date": "定波七年五月初三", "event": "醒来"}, {"date": "定波七年八月十八", "event": "大潮"}, {"date": "八月", "event": "收潮银"},
    {"date": "六月三十", "event": "还赌债"},
]
SPAN = "定波七年七月初一至定波七年八月二十五"
CAST = [{"name": "宋九", "role": "主角，书手"}, {"name": "韩敬斋", "role": "塘务通判"}, {"name": "裴让之", "role": "巡使"}]
ANSWERS = [
    {"question": "是谁把宋九推下望潮台？", "truth": "韩敬斋推的，怕修塘的银子断了。", "reveal_chapter": 28, "reveal": "韩敬斋在塌了的塘上认下"},
    {"question": "裴让之是来做什么的？", "truth": "来查错的。", "reveal_chapter": 8, "reveal": "他拿出司潮监的密令"},
]
VOLUMES = [
    {
        "chapter_count": 15, "time_span": "定波七年五月初三至六月三十", "goal": "量满十五天，还上赌债。",
        "turning_points": ["六月十二，裴让之拿出密令，说破来意。"], "must_avoid": ["六月十二以前，不得写裴让之的来意。", "六月十二以前，不得写廖三上门。"],
    },
    {
        "chapter_count": 15, "time_span": SPAN, "goal": "大潮以前把人撤下来。",
        "turning_points": ["八月十八，大潮早到，塘塌。", "八月二十，韩敬斋认下推人的事。", "宋九把真潮时写进新历。"],
    },
]


def _project() -> dict:
    return {"settings": {}, "production_spec": "", "characters": CAST, "world_entries": [], "chapters": [], "planning": {"fixed_dates": FIXED}}


def _read(*found: dict) -> tuple[list[dict], list[str], str]:
    """The volumes after one reading that brings ``found``; ``(volumes, notes, what was asked)``."""
    asked: list[str] = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return {"conflicts": list(found) if len(asked) == 1 else []}, []

    volumes, notes = asyncio.run(agree_volumes(_project(), {"mystery_answers": ANSWERS}, VOLUMES, completion))
    return volumes, notes, asked[0]


def test_the_days_of_a_volume_are_spread_before_and_after_the_height_of_the_book():
    assert last_fixed_day(FIXED) == "定波七年八月十八" and last_fixed_day([]) == last_fixed_day(None) == "" == last_fixed_day([{"date": "八月"}])
    height = (27, "定波七年八月十八")
    days = [day_in_volume(SPAN, 16, 30, chapter, height) for chapter in (16, 21, 26, 27, 28, 30)]
    assert days == ["七月初一", "七月廿二", "八月十四", "八月十八", "八月二十", "八月廿五"]
    assert day_in_volume(SPAN, 16, 30, 28) == "八月十七", "without the height the chapter after the flood lies before it"
    assert day_in_volume("七月至八月", 16, 30, 20, height) == "" == day_in_volume(SPAN, 16, 30, 31, height)
    assert day_in_volume("定波七年五月初三至六月三十", 1, 15, 15, height).endswith("六月三十"), "the height lies in another volume"


def test_a_guess_does_not_move_what_follows_the_flood_in_front_of_it():
    moved = {
        "code": "2.turning_points.2", "quote": "八月二十，韩敬斋认下推人的事", "fact": "第 28 章（大约八月二十）才揭开：是谁把宋九推下望潮台？",
        "rewrite": "八月十六，韩敬斋认下推人的事。",
    }
    volumes, _notes, asked = _read(moved)
    assert "第 28 章（大约八月二十）才揭开" in asked, "two days after the flood"
    assert volumes[1]["turning_points"][0].startswith("八月十六"), "a day nobody reckoned is the reader's own business"
    closer = {**moved, "quote": "八月二十，韩敬斋认下推人的事", "rewrite": "定波七年八月二十，韩敬斋在塌了的塘上认下推人的事。"}
    assert _read(closer)[0][1]["turning_points"][1] == "定波七年八月二十，韩敬斋在塌了的塘上认下推人的事。"


def test_an_estimated_day_never_takes_the_place_of_a_planned_one():
    # Chapter eight of fifteen lies near 六月初一; the plan has the scene on 六月十二 for reasons of its own.
    guess = {"code": "1.turning_points.1", "quote": "六月十二，裴让之拿出密令", "fact": "第 8 章（大约六月初二）才揭开：裴让之是来做什么的？"}
    asked = _read()[2]
    day = asked.split("第 8 章（大约")[1].split("）")[0]
    assert day == "六月初一"
    far = _read({**guess, "fact": f"第 8 章（大约{day}）才揭开", "rewrite": f"{day}，裴让之拿出密令，说破来意。"})[0]
    assert far[0]["turning_points"][0].startswith(day), "eleven days off is no matter of a rough estimate"
    near = [{**VOLUMES[0], "turning_points": ["六月初七，裴让之拿出密令，说破来意。"]}, VOLUMES[1]]

    async def completion(_settings, _messages, **_options):
        return {"conflicts": [{
            "code": "1.turning_points.1", "quote": "六月初七，裴让之拿出密令", "fact": f"第 8 章（大约{day}）才揭开", "rewrite": f"{day}，裴让之拿出密令，当面说破来意。",
        }]}, []

    volumes, _notes = asyncio.run(agree_volumes(_project(), {"mystery_answers": ANSWERS}, near, completion))
    assert volumes[0]["turning_points"] == ["六月初七，裴让之拿出密令，当面说破来意。"], "the rest of the line is taken over"
    [undated] = [{"code": "2.turning_points.3", "quote": "宋九把真潮时写进新历", "fact": "第 28 章（大约八月二十）才揭开", "rewrite": "八月二十，宋九把真潮时写进新历。"}]
    volumes, notes, _asked = _read(undated)
    assert volumes == VOLUMES and not notes, "nothing but a guess was put in"


def test_a_day_that_was_moved_does_not_stay_among_what_is_forbidden():
    late = {
        "code": "1.turning_points.1", "quote": "六月十二，裴让之拿出密令", "fact": "量满十五天，还上赌债",
        "rewrite": "六月廿五，裴让之拿出密令，说破来意。",
    }
    volumes, _notes, _asked = _read(late)
    assert volumes[0]["must_avoid"] == ["六月廿五以前，不得写裴让之的来意。", "六月十二以前，不得写廖三上门。"], "the other line is about somebody else"
    assert VOLUMES[0]["must_avoid"][0].startswith("六月十二"), "the plan handed in is not touched"


def test_the_reader_is_told_what_an_estimate_is_worth():
    assert "前后差几天都对" in DIRECTOR_VOLUMES_CHECK_PROMPT and "它的后果都在那一天以后" in DIRECTOR_VOLUMES_CHECK_PROMPT
    assert "在场的人当场就会明白、会追问" in DIRECTOR_VOLUMES_CHECK_PROMPT


SPINE = "五月初三，宋九醒来。七月下旬，宋九对出潮簿缺的三页；八月十二他对钟四娘说出老梁的事；八月十六崔守拙说出看见韩敬斋推宋九下望潮台。"
TOLD = [
    {"question": "孟川会说出老梁的事吗？", "truth": "会，他对钟四娘说出老梁的事。", "reveal": "宋九在潮房对钟四娘说出来。", "reveal_chapter": 24},
    {"question": "是谁把宋九推下望潮台？", "truth": "韩敬斋。", "reveal": "崔守拙说出看见韩敬斋推宋九下望潮台。", "reveal_chapter": 26},
    {"question": "裴让之是来做什么的？", "truth": "来查错的。", "reveal": "他拿出司潮监的密令", "reveal_chapter": 20},
]
LATER = [VOLUMES[0], {
    **VOLUMES[1], "must_keep": ["宋九左手写字；八月十六对钟四娘说出老梁的事，说完才睡得着。"],
    "turning_points": ["八月十六，宋九在潮房对钟四娘说出六年前晚报的事，老梁没撤下来。", "八月十七，崔守拙当场说出看见韩敬斋推宋九下望潮台。", "八月十八，大潮早到，塘塌。"],
}]


def test_a_day_the_spine_names_is_worth_more_than_an_estimate():
    """The reading that put 八月十六 right was stopped, because all it had to go by was 大约八月十二."""
    assert [planned_day(item["question"] + item["truth"] + item["reveal"], SPINE) for item in TOLD] == ["八月十二", "八月十六", ""]
    asked: list[str] = []
    right = {
        "code": "2.turning_points.1", "quote": "八月十六，宋九在潮房对钟四娘说出", "fact": "第 24 章（主线写在八月十二）才揭开：孟川会说出老梁的事吗？",
        "rewrite": "八月十二，宋九在潮房对钟四娘说出六年前晚报的事，老梁没撤下来。",
    }

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return {"conflicts": [right] if len(asked) == 1 else []}, []

    volumes, _notes = asyncio.run(agree_volumes(_project(), {"mystery_answers": TOLD, "main_plot": SPINE}, LATER, completion))
    assert volumes[1]["turning_points"][0].startswith("八月十二"), "the spine has it on that day"
    assert "第 24 章（主线写在八月十二）才揭开" in asked[0] and "第 20 章（大约" in asked[0]
    doubts = asked[0].split("【程序照全书主线对出来的日子")[1]
    assert [line[2:].split(" ")[0] for line in doubts.splitlines()[1:]] == ["[2.turning_points.1]", "[2.turning_points.2]", "[2.must_keep.1]"]
    assert "写的是八月十七，主线里写在八月十六：“八月十六崔守拙说出看见" in doubts
    assert "[2.turning_points.1]" not in asked[1].split("【程序照全书主线对出来的日子")[1], "what has been put right is no doubt any more"


def test_a_day_that_is_only_reckoned_does_not_narrow_down_a_planned_one():
    moved = {"before": "七月下旬从装订线里对出缺页", "after": "七月二十从装订线里对出缺页"}
    assert kept_day(moved, ["七月二十"])["after"] == moved["before"]
    assert kept_day(moved, ["七月十八"])["after"] == moved["after"] == kept_day(moved, ["七月二十"], "七月二十，宋九从装订线里对出缺页。")["after"]
    assert planned_day("宋九从潮簿对出缺的三页", SPINE) == "七月下旬" and planned_day("宋九从潮簿对出缺的三页", SPINE.replace("下旬", "")) == "", "a whole month is no day"


def test_lines_on_the_day_of_the_spine_are_no_doubt():
    rows = [("甲", "七月廿三，宋九对出潮簿缺的三页。"), ("乙", "八月十二到八月十六，他对钟四娘说出老梁的事。"), ("丙", "他对钟四娘说出老梁的事。"), ("丁", "八月初二，钟四娘说绳子要收。")]
    assert day_doubts(rows, SPINE) == [] == day_doubts(rows, "") == day_doubts(rows, None)
