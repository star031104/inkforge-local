"""The last one who reads a sheet takes away: a chapter keeps what it can play out, one reason, and what came of it."""
from __future__ import annotations

import asyncio

from app.planning import beats as beats_module
from app.planning import prompts
from app.planning.beats import plan_volume_beats
from app.planning.cut_back import LIMITS, SLACK, cut_back, long_lines
from app.planning.doubts import beat_rows
from app.planning.read_through import Reading
from app.storage.schema.project import ensure_project_defaults

CLOUD = {"base_url": "https://api.example.test/v1", "api_key": "k", "model": "m"}
FULL = "；".join([
    "五十七日宋九抄完头批官历，值房又续派一批，值夜后到台根下测一个时辰，替人抄书只凑八百文",
    "值房铺保是书手们公凑的四贯保银，八百文照赌坊规矩作这五十七日的利钱、不抵本",
    "廖三收走左手欠据和这张铺保顶四贯，值房折了银子只骂他，差事仍靠抄历",
    "廖三缺抄账人，重定欠三十六贯，每月交十五册并核两册抵一贯",
    "豆子在门口看见廖三左耳缺一块，跑去告诉崔守拙，崔守拙没有说话",
])
SHORT = "廖三上门收四十贯，宋九只凑得八百文；廖三收走左手欠据和四贯铺保，缺人抄账，准他抄账抵债，还欠三十六贯"
PAID = "廖三收走宋九左手欠据和值房书手们公凑的四贯铺保银，八百文作这五十七日利钱、不抵本，铺保四贯顶本，重定欠三十六贯，每月交十五册并核两册抵一贯；先前塞给他试抄的四册不算在内；差事靠抄历不靠铺保"


def _beat(number: int, event: str, **extra) -> dict:
    return {
        "number": number, "date": "定波七年六月三十", "scene": "值房", "event": event, "method": "", "covers": [],
        "gain": "", "reader_learns": "", "climax": False, **extra,
    }


SHEET = [
    _beat(9, FULL, reader_learns=PAID),
    _beat(10, "钟四娘停工半日，事后把旧闸水痕抄给宋九", gain="交出私记，换得水痕"),
    _beat(11, "廖三来取抄账，豆子在旁边数册子"),
]


def _project(**extra) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "t", "settings": CLOUD, "production_spec": "【主角】孟川，醒来时成了书手宋九，欠赌坊四十贯。",
        "characters": [{"name": "孟川", "aliases": ["宋九"], "importance": "main"}, {"name": "廖三"}, {"name": "钟四娘"}, {"name": "豆子"}],
        **extra,
    })


def _cut(*turns, items=None, project=None, **reading):
    """``(items, notes, what was asked)`` after the given answers of the model, one for each call."""
    asked, waiting = [], list(turns)

    async def completion(_settings, messages, **_options):
        asked.append((messages[0]["content"], messages[-1]["content"]))
        answer = waiting.pop(0) if waiting else {"lines": []}
        if isinstance(answer, Exception):
            raise answer
        return answer, []

    plain = {"what": "第 1 卷的节拍表", "rows": lambda rows: beat_rows(rows, {}), "faults": lambda _rows: 0}
    found, notes = asyncio.run(cut_back(
        project or _project(), items or [dict(item) for item in SHEET], Reading(**{**plain, **reading}), completion,
    ))
    return found, notes, asked


def _lines(*lines: tuple[str, str]) -> dict:
    return {"lines": [{"code": code, "rewrite": rewrite} for code, rewrite in lines]}


def test_a_line_nine_readers_have_filled_is_cut_back_to_what_can_be_seen():
    learns = "债换成了抄账抵：四十贯顶掉四贯，还欠三十六贯"
    items, notes, asked = _cut(_lines(("[9.event]", f"第9章事件（定波七年六月三十）：{SHORT}"), ("9.reader_learns", learns)))
    assert (items[0]["event"], items[0]["reader_learns"]) == (SHORT, learns)
    assert notes == ["收拾第 1 卷的节拍表：2 行写长了的收短，0 行补回要紧的话，或者改得和同一章对上"]
    rules, told = asked[0]
    assert rules == prompts.DIRECTOR_CUT_BACK_PROMPT and f"[9.event] 现在 {len(FULL)} 字，收到 {LIMITS['event']} 字以内" in told
    assert "【这一卷的逐章安排】" in told and "[11.event]" in told.split("【写长了的行】")[0] and "[11.event]" not in told.split("【写长了的行】")[1]
    assert SHEET[0]["event"] == FULL, "the sheet handed in is left alone"


def test_what_a_person_did_comes_back_and_the_lines_of_a_chapter_agree():
    """The first time the reckoning stayed, and what he had made up his mind to was gone."""
    said = f"{SHORT}，豆子头一回没有躲"
    items, notes, asked = _cut(_lines(("9.event", SHORT)), _lines(("9.event", said), ("10.gain", "换得旧闸水痕，私记仍留在手里")))
    assert items[0]["event"] == said and items[1]["gain"] == "换得旧闸水痕，私记仍留在手里" and len(asked) == 2
    rules, told = asked[1]
    assert rules == prompts.DIRECTOR_CUT_CHECK_PROMPT and f"[9.event] 不超过 {int(LIMITS['event'] * SLACK)} 字\n原来：{FULL}\n现在：{SHORT}" in told
    assert notes == ["收拾第 1 卷的节拍表：1 行写长了的收短，2 行补回要紧的话，或者改得和同一章对上"]
    items, _notes, _asked = _cut(_lines(("9.event", SHORT)), _lines(("9.event", FULL), ("11.event", f"{SHEET[2]['event']}，{'数了又数' * 6}")))
    assert items[0]["event"] == SHORT and items[2] == SHEET[2], "what comes back is a clause and not the old line"


def test_whoever_cuts_is_told_what_somebody_had_missed():
    """Of nine reasons in a line the ones a listener has asked for are the ones he would ask for again."""
    answered = ["问：书手们凭什么替宋九凑四贯铺保？答：宋九替他们抄完了头批官历。"]
    _items, _notes, asked = _cut(_lines(("9.event", SHORT)), answered=answered)
    for _rules, told in asked:
        assert "【听众追问过的，和写进行里的答复】\n- 问：书手们凭什么替宋九凑四贯铺保？" in told
    assert "【听众追问过的" not in _cut(_lines(("9.event", SHORT)))[2][0][1]
    for prompt in (prompts.DIRECTOR_CUT_BACK_PROMPT, prompts.DIRECTOR_CUT_CHECK_PROMPT):
        assert "输入列出“听众追问过的”时" in prompt


def test_what_would_lose_or_add_something_is_refused_and_asked_for_again():
    def faults(rows):
        return 0 if "三十六贯" in rows[0]["event"] else 100

    learns = "还欠三十六贯，抄账来抵"
    for bad, why in (
        (FULL[:150], "写成了 150 字"), (SHORT.replace("三十六贯", "不少"), "丢了这一章必须写到的事：“还欠三十六贯”"),
        (f"{SHORT}，钟四娘看见了", "添了这一章原来没有的“钟四娘”"), (f"{SHORT}，限九十五天", "添了这一章原来没有的“九十五”"),
    ):
        items, _notes, asked = _cut(
            _lines(("9.event", bad), ("9.reader_learns", learns)), _lines(("9.event", SHORT)), faults=faults, lost=lambda _rows: {9: "还欠三十六贯"},
        )
        assert items[0]["event"] == SHORT and items[0]["reader_learns"] == learns and len(asked) == 3
        again = asked[1][1].split("【写长了的行】")[1]
        assert f"上一次没有用上：{why}" in again and "9.reader_learns" not in again, why
    items, notes, asked = _cut(_lines(("9.event", FULL[:150])), _lines(("9.event", FULL[:150])))
    assert items == SHEET and notes == [] and len(asked) == 3, "a long line is still a line"


def test_the_chapter_everything_runs_towards_may_say_more():
    event = "潮头到" * 60
    items = [_beat(27, event, climax=True), _beat(28, event)]
    assert set(long_lines(items, beat_rows(items, {}))) == {"28.event"}
    slightly = [_beat(9, "廖" * int(LIMITS["event"] * SLACK))]
    assert long_lines(slightly, beat_rows(slightly, {})) == {}


def test_a_sheet_without_long_lines_is_only_held_against_itself():
    items, notes, asked = _cut(items=SHEET[1:])
    assert (items, notes, len(asked)) == (SHEET[1:], [], 1) and asked[0][0] == prompts.DIRECTOR_CUT_CHECK_PROMPT and "【收短过的行】" not in asked[0][1]
    items, _notes, asked = _cut(kept=frozenset({9}))
    assert items == SHEET and len(asked) == 1 and "[9.event]" not in asked[0][1], "a chapter that is written stays as it is"
    assert _cut(kept=frozenset({9, 10, 11}))[2] == []
    items, notes, _asked = _cut(ValueError("超时"))
    assert items == SHEET and notes == ["第 1 卷的节拍表没有收拾完：超时"]
    items, notes, _asked = _cut(_lines(("9.event", SHORT)), ValueError("超时"))
    assert items[0]["event"] == SHORT and len(notes) == 2, "what has been cut stays cut"
    assert _cut("?")[0] == SHEET == _cut(_lines(("3.event", "没有这一章"), ("9.event", "")))[0]
    assert _cut(project=_project(settings={"base_url": "http://127.0.0.1:11434/v1", "model": "m"}))[2] == []


def test_a_sheet_is_cut_back_after_everybody_has_been_answered(monkeypatch):
    project, steps = _project(planning={"master": {}, "fixed_dates": [], "volumes": [
        {"id": "v1", "number": 1, "title": "上", "chapter_start": 9, "chapter_end": 11, "chapters": [], "time_span": "", "turning_points": []},
    ]}), []

    def step(name):
        async def run(_project, items, _reading, _completion, _first=()):
            steps.append(name)
            return items, [name]
        return run

    async def model(_settings, _messages, *, validate=None, **_options):
        return {"beats": SHEET}, []

    for name in ("read_through", "question_chapters", "cut_back"):
        monkeypatch.setattr(beats_module, name, step(name))
    _beats, notes = asyncio.run(plan_volume_beats(project, project["planning"]["volumes"][0], model))
    assert steps == ["read_through", "question_chapters", "cut_back"] == notes[-3:]


def test_the_two_prompts_name_no_book():
    text = prompts.DIRECTOR_CUT_BACK_PROMPT + prompts.DIRECTOR_CUT_CHECK_PROMPT
    assert "以“事件”为准" in text and "后面哪一章还要用到的人、东西和约定" in text and "他拿定的主意" in text
    assert not [word for word in ("潮", "塘", "书手", "盐户", "宋九", "鼓", "账", "绳结", "知府", "水缸", "调查", "证据", "证物") if word in text]
