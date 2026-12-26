"""What somebody has just settled is not talked away by the reading that follows."""
from __future__ import annotations

import asyncio

from app.planning.prompts import DIRECTOR_VOLUMES_CHECK_PROMPT
from app.planning.volume_agree import agree_volumes, dropped_clauses, new_lines, rewrite_volumes, volume_rows

SPINE = "六月初六，韩敬斋拿段长连坐压他停测。七月二十从装订线的纸茬对出旧潮簿缺的三页。八月十六崔守拙说出看见韩敬斋推宋九下望潮台。"
PAGES = {
    "question": "旧潮簿缺的三页写了什么？", "truth": "缺的三页记着八月十七的涨潮时刻、收尸点数和宇十七牌交接。", "reveal_chapter": 12,
    "reveal": "宋九从旧潮簿装订线的纸茬对出三页写过什么",
}
PUSHED = {
    "question": "是谁把宋九推下望潮台？", "truth": "韩敬斋推的，怕修塘的银子断了。", "reveal_chapter": 26, "reveal": "崔守拙说出看见韩敬斋推宋九下望潮台",
}
THREAT = "六月初六，韩敬斋扣下报潮单，以私潮杖八十和宇字塘段长钟四娘全家连坐逼他停测；见他右手已废，留在眼皮底下比调走稳妥。"
FOUND = "七月初八，宋九从旧潮簿装订线的纸茬对出缺页写过涨潮时刻、收尸点数一栏、宇十七牌号，当场写出；收尸数目没有对出。"
SAID = "八月十七，崔守拙说出看见韩敬斋推宋九下望潮台，他先前不说，是怕韩敬斋断了他守台的口粮。"
BEFORE = [
    {
        "chapter_count": 15, "time_span": "定波七年五月初三至七月廿六", "conflict": "韩敬斋拿私潮杖八十和钟四娘全家连坐逼他停测。",
        "turning_points": ["六月初六，韩敬斋扣下报潮单，逼他停测。", "七月初八，宋九对出缺页。"], "must_keep": ["缺页抄录记有涨潮时刻、收尸点数、宇十七闸牌交接签收。"],
    },
    {"chapter_count": 15, "time_span": "定波七年七月廿七至八月廿五", "conflict": "大潮以前要把人撤下来。", "turning_points": ["八月十七，崔守拙说出看见的事。"]},
]
VOLUMES = [
    {**BEFORE[0], "turning_points": [THREAT, FOUND], "must_keep": ["缺页抄录记有涨潮时刻、收尸点数一栏（数目没有对出）、宇十七闸牌交接签收。"]},
    {**BEFORE[1], "turning_points": [SAID]},
]
PROJECT = {
    "settings": {}, "production_spec": "", "world_entries": [], "chapters": [], "planning": {"fixed_dates": []},
    "characters": [{"name": name} for name in ("宋九", "韩敬斋", "钟四娘", "崔守拙")],
}


def _read(*rounds: list[dict], fresh: list[str] | None = None) -> tuple[dict[str, str], list[str], list[str]]:
    """``(lines by code, notes, what was asked)`` after readings that bring ``rounds``."""
    asked: list[str] = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return {"conflicts": rounds[len(asked) - 1] if len(asked) <= len(rounds) else []}, []

    bible = {"mystery_answers": [PAGES, PUSHED], "main_plot": SPINE}
    volumes, notes = asyncio.run(agree_volumes(PROJECT, bible, VOLUMES, completion, new_lines(BEFORE, VOLUMES) if fresh is None else fresh))
    return {code: text for code, _label, text in volume_rows(volumes)}, notes, asked


def _change(code: str, quote: str, rewrite: str, fact: str) -> dict:
    return {"code": code, "quote": quote, "rewrite": rewrite, "fact": fact}


OTHER = "收尸数目没有对出"
DEBT = _change("1.turning_points.1", "宇字塘段长钟四娘全家连坐", THREAT.replace("宇字塘段长钟四娘全家连坐", "赌坊四十贯到期"), OTHER)


def test_the_lines_that_were_not_there_before_are_the_settled_ones():
    assert new_lines(BEFORE, VOLUMES) == [THREAT, FOUND, VOLUMES[0]["must_keep"][0], SAID] and new_lines(VOLUMES, VOLUMES) == []


def test_a_settled_line_keeps_what_it_says_and_the_same_correction_stands_nowhere():
    plain = _change("1.conflict.1", "钟四娘全家连坐", "韩敬斋拿私潮杖八十和赌坊四十贯逼他停测。", OTHER)
    lines, notes, asked = _read([DEBT, plain])
    assert lines["1.turning_points.1"] == THREAT and lines["1.conflict.1"] == VOLUMES[0]["conflict"], "one threat in one line and another in the next would be worse"
    assert any("没有采用" in note and "刚定下来的" in note for note in notes) and not any("已改正" in note for note in notes)
    assert "【刚刚定下来的几行" in asked[0] and "1.turning_points.1、1.turning_points.2、1.must_keep.1、2.turning_points.1" in asked[0]
    assert len(asked) == 1, "nothing was taken, and there is nothing to read again"
    lines, _notes, asked = _read([DEBT, plain], fresh=[])
    assert "赌坊四十贯" in lines["1.turning_points.1"] and "赌坊四十贯" in lines["1.conflict.1"] and "【刚刚定下来的几行" not in asked[0]


def test_days_and_figures_of_a_settled_line_may_still_be_put_right():
    lines, notes, asked = _read(
        [_change("2.turning_points.1", "八月十七", SAID.replace("八月十七", "八月十六"), "八月十六崔守拙说出看见韩敬斋推宋九下望潮台"), DEBT],
        [_change("1.turning_points.1", "杖八十", THREAT.replace("杖八十", "杖六十"), "韩敬斋拿私潮杖八十")],
    )
    assert lines["2.turning_points.1"].startswith("八月十六，崔守拙") and "杖六十" in lines["1.turning_points.1"]
    assert "【前面几遍提过、没有采用的，不要再提】" in asked[1] and "赌坊四十贯" in asked[1].partition("没有采用的")[2] and len(notes) == 2
    assert "1.turning_points.1" in asked[2].partition("【刚刚定下来的几行")[2], "with another figure in it, it is still the same line"


def test_a_list_of_what_holds_may_lose_the_one_thing_that_no_longer_does():
    kept = VOLUMES[0]["must_keep"][0]
    lines, _notes, _asked = _read([_change("1.must_keep.1", "宇十七闸牌交接签收", kept.replace("宇十七闸牌交接签收", "宇十七牌号"), OTHER)])
    assert lines["1.must_keep.1"].endswith("宇十七牌号。") and dropped_clauses(kept, lines["1.must_keep.1"]) == ["宇十七闸牌交接签收"]


def test_an_answer_due_in_this_volume_stays_in_its_turning_point():
    gutted = "七月初八，宋九从旧潮簿装订线的纸茬看出缺页有异，只记下纸茬，还没有对出写过什么。"
    change = _change("1.turning_points.2", "对出缺页写过涨潮时刻", gutted, "七月二十从装订线的纸茬对出旧潮簿缺的三页")
    lines, notes, asked = _read([change], fresh=[])
    assert lines["1.turning_points.2"] == FOUND and "就在这一卷揭开" in notes[0]
    assert "[1.turning_points.2] 写的是七月初八" in asked[0] and "只把日子改成七月二十" in asked[0], "the program names the day it should have"
    moved = {**change, "rewrite": FOUND.replace("七月初八", "七月二十")}
    lines, _notes, asked = _read([moved], fresh=[])
    assert lines["1.turning_points.2"].startswith("七月二十，宋九从旧潮簿") and "只把日子改成七月二十" not in asked[1]


def test_a_line_that_tells_the_day_among_others_is_not_doubted():
    both = [{**VOLUMES[0], "turning_points": [f"七月初八，他借到旧簿；七月二十，{FOUND.partition('，')[2]}"]}, VOLUMES[1]]
    asked: list[str] = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return {"conflicts": []}, []

    asyncio.run(agree_volumes(PROJECT, {"mystery_answers": [PAGES], "main_plot": SPINE}, both, completion))
    assert "只把日子改成七月二十" not in asked[0] and rewrite_volumes(both, []) == both


def test_the_reading_knows_that_an_early_answer_wants_another_day_and_not_a_smaller_line():
    assert "只把日子改过来，揭开的内容一样也不拿掉" in DIRECTOR_VOLUMES_CHECK_PROMPT
