"""What nobody notices while a volume is laid out: ink that freezes in the sixth month, one appointment kept twice, a chapter with four errands."""
from __future__ import annotations

import asyncio

from app.planning import prompts
from app.planning.beats import beats_context
from app.planning.card_answers import _with_changes
from app.planning.doubts import beat_rows, program_doubts
from app.planning.incidents import imagine_incidents
from app.planning.milestones import unplaced_goals
from app.planning.stalemates import split_events
from app.story.season import out_of_season, season_slips, seasons_of

SPAN = "定波七年五月初三至七月廿六"
FROZEN = "六月初三夜里墨冻硬了，宋九哈气化墨，线香又被潮气打灭"
VOLUME = {"id": "v1", "title": "左手潮簿", "time_span": SPAN, "chapter_start": 1, "chapter_end": 15}
PROJECT = {"settings": {}, "characters": [{"name": "宋九"}, {"name": "廖三"}], "planning": {"volumes": [VOLUME], "master": {}}, "narrative": {}}


def test_whoever_invents_what_happens_knows_the_months():
    assert seasons_of({}, SPAN) == "五月，仲夏，天热；六月，盛夏，最热的时候；七月，初秋，白天还热，夜里渐凉"
    assert seasons_of({}, "定波七年十一月初三至定波八年正月初五").startswith("冬月，隆冬") and seasons_of({}, "定波八年二月初一") == "二月，仲春，忽冷忽热"
    assert seasons_of({}, "") == "" == seasons_of({"premise": "雪山上终年积雪"}, SPAN)
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return {"incidents": [{"event": FROZEN, "forces": ""}, {"event": "廖三堵在巷口，掀了卖瓜的摊子，瓜滚了一地。", "forces": "逼宋九当街认账"}, {"event": "豆子踩着雪上台挂灯，一脚踏空，红灯滚下台阶。"}]}, []

    lines, _warnings = asyncio.run(imagine_incidents(PROJECT, VOLUME, [], completion))
    assert [line[:4] for line in lines] == ["廖三堵在"], "a man who breathes on his frozen ink in the sixth month is not handed on"
    assert "时令：五月，仲夏，天热；六月" in asked[0] and "时令：五月，仲夏" in beats_context(PROJECT, VOLUME, [], [1, 2], [], [])


def test_the_wrong_half_of_the_year_is_found_in_a_plan():
    assert [item["said"] for item in season_slips({}, FROZEN, "六月初三")] == ["冻硬"] and season_slips({}, FROZEN, "腊月初三") == []
    assert season_slips({}, "他呵手研墨。", "六月初三") and season_slips({}, "他愣在原地，像被冻硬了一样。", "六月初三") == []
    assert out_of_season({}, "豆子踩着雪上台", SPAN) and not out_of_season({}, "豆子踩着雪上台", "定波七年六月初三至十二月初一"), "it may snow before the volume is over"
    assert not out_of_season({}, "豆子踩着雪上台", "")
    beats = [{"number": 5, "date": "定波七年六月初三", "scene": "潮房夜，墨冻硬了", "event": "宋九改用左手记潮，把误差收到三刻。"}]
    [found] = program_doubts(beat_rows(beats, {}), {5: "定波七年六月初三"}, [], set())
    assert found.startswith("第5章：定波七年六月初三是六月，盛夏") and "“冻硬”" in found


def test_a_chapter_with_too_many_errands_is_pointed_out():
    def found(event):
        return [line for line in program_doubts(beat_rows([{"number": 11, "date": "", "event": event}], {}), {}, [], set()) if "好几处" in line]

    [line] = found("宋九把私簿合订交房；同日到赌坊领了账页，抄好第一笔交给廖三，又到旧闸帮抬伤脚的民夫，听两边争死数。")
    assert "同日到赌坊领了账页；又到旧闸帮抬伤脚的民夫" in line
    assert not found("宋九抄完潮历交房，又到旧闸帮抬伤脚的民夫，钟四娘没有赶他走。")


def test_what_the_author_fixed_for_a_day_and_the_turn_of_that_day_are_one_scene():
    duties = [
        {"code": "D1", "kind": "D", "text": "六月三十：廖三来收四十贯赌账"}, {"code": "D2", "kind": "D", "text": "八月十八：大潮"},
        {"code": "T1", "kind": "T", "text": "六月三十，廖三上门收四十贯，宋九当场重定债约：欠三十六贯。"}, {"code": "T2", "kind": "T", "text": "八月十八，大潮按他算的时刻到了。"},
        {"code": "T3", "kind": "T", "text": "七月初三，廖三上门收四十贯赌账的头一笔。"},
    ]

    def found(*places):
        return split_events([{"number": number, "covers": covers} for number, covers in places], duties, set())

    [line] = found((9, ["D1"]), (10, ["T1"]))
    assert "D1 和 T1 排进同一章" in line and "同一天的同一件事" in line
    assert found((9, ["D1", "T1"]), (10, ["T3"])) == [], "another day is another scene"
    assert found((24, ["D2"]), (25, ["T2"])) == [], "the great day may fill more than one chapter"


def test_what_he_holds_at_the_end_is_no_event_of_its_own():
    volume = {"goal": "宋九量满十五天，把误差收到两刻。", "ending_state": "手里有十五天的私簿、旧闸水痕和缺页登记。崔守拙不提望潮台的旧事。钟四娘把旧闸借给他量水。"}
    assert unplaced_goals(volume, [], set()) == ["宋九量满十五天，把误差收到两刻", "钟四娘把旧闸借给他量水"]
    assert unplaced_goals({"goal": "他变成手里有把柄的人。"}, [], set()) == ["他变成手里有把柄的人"], "that is something that happens to him"


def test_cards_keep_every_line_when_one_becomes_two():
    card = {"name": "崔守拙", "secrets": "他看见了。他不说。豆子不知道。"}
    changes = [{"code": "1.secrets.1", "after": "他看见了推人的人；天太黑，只认得出靴子。"}, {"code": "1.secrets.3", "after": "豆子不知道他看见了。"}]
    assert _with_changes([card], changes)[0]["secrets"] == "他看见了推人的人；天太黑，只认得出靴子。他不说。豆子不知道他看见了。"


def test_a_mark_to_know_him_by_is_not_seen_on_him_too_soon():
    assert "认人的记号" in prompts.DIRECTOR_READ_THROUGH_PROMPT and "认人的记号" in prompts.DIRECTOR_VOLUME_BEATS_PROMPT
    assert not [word for word in ("官靴", "潮", "塘", "宋九") if word in prompts.DIRECTOR_READ_THROUGH_PROMPT]
