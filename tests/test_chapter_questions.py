"""A volume is told chapter by chapter to somebody who asks what became of it; it begins where he wakes up and ends on its heaviest day."""
from __future__ import annotations

import asyncio

import pytest

from app.planning import beats as beats_module
from app.planning import prompts
from app.planning.beat_review import complete_beats, review_beats
from app.planning.beats import normalize_beats, plan_volume_beats, saved_beats, sheet_reading, volume_duties
from app.planning.chapter_questions import question_chapters, told_once
from app.planning.doubts import beat_rows
from app.planning.first_page import both_ends, mend_both_ends, opening_duty
from app.planning.plan_questions import said_once
from app.planning.read_through import Reading
from app.storage.schema.project import ensure_project_defaults
from app.story.anchors import past_note, past_task
from app.story.crossing import crossing, long_since

CLOUD = {"base_url": "https://api.example.test/v1", "api_key": "k", "model": "m"}
WOKE = "【主角】观测员孟川。他醒来时成了潮房的书手宋九，欠赌坊四十贯。\n【时间】从五月初三开始。"


def _project(**extra) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "t", "settings": CLOUD, "production_spec": WOKE,
        "characters": [
            {"name": "孟川", "aliases": ["宋九"], "importance": "main", "secrets": "六年前他晚报了二十分钟，没跟任何人说过。"},
            {"name": "钟四娘"}, {"name": "裴让之"},
        ],
        "planning": {"master": {}, "fixed_dates": [], "volumes": [
            {"id": "v1", "number": 1, "title": "上", "chapter_start": 1, "chapter_end": 4, "chapters": [], "time_span": "定波七年五月初三至七月廿六",
             "goal": "守住差事。", "turning_points": ["七月初十，宋九劝钟四娘停工避小潮。", "七月廿六，裴让之封存缺页，宋九交出私记抄本。"]},
            {"id": "v2", "number": 2, "title": "下", "chapter_start": 5, "chapter_end": 8, "chapters": [], "time_span": "定波七年七月廿七至八月廿一", "turning_points": []},
        ]}, **extra,
    })


def _beat(number: int, date: str, event: str, *covers: str, **extra) -> dict:
    return {
        "number": number, "date": f"定波七年{date}", "scene": "值房里天热", "event": event, "method": "", "covers": list(covers),
        "gain": "", "reader_learns": "", "climax": False, **extra,
    }


SHEET = [
    _beat(1, "五月初三", "书手当众骂宋九字丑，宋九用左手重抄", reader_learns="孟川原是观测员"),
    _beat(2, "六月廿三", "宋九对着水缸里的潮痕记时", gain="误差收到两刻"),
    _beat(3, "七月初十", "宋九劝钟四娘让六十二户停工避小潮，她当场照做", "T1"),
    _beat(4, "七月廿六", "裴让之封存缺页，宋九交出私记抄本", "T2"),
]
WHAT_CAME = {"code": "3.event", "quote": "停工避小潮", "ask": "那天的小潮到底早来了没有，六十二户是避开了还是白停了一天？", "why": "后面哪一章都没有讲结果。"}
IN_A_JAR = {"code": "2.event", "quote": "水缸里的潮痕", "ask": "水缸里怎么会有潮痕，他对着它能记出什么时刻？", "why": "缸里的水不跟着海水涨落。"}


def _hear(*turns, items=None, project=None, **reading):
    """``(items, notes, what was asked)`` after the given answers of the model, one for each call."""
    asked, waiting = [], list(turns)

    async def completion(_settings, messages, **options):
        asked.append((messages[0]["content"], messages[-1]["content"], options))
        answer = waiting.pop(0) if waiting else {"questions": []}
        if isinstance(answer, Exception):
            raise answer
        return answer, []

    plain = {"what": "第 1 卷的节拍表", "rows": lambda rows: beat_rows(rows, {}), "faults": lambda _rows: 0}
    found, notes = asyncio.run(question_chapters(
        project or _project(), items or [dict(item) for item in SHEET], Reading(**{**plain, **reading}), completion,
    ))
    return found, notes, asked


def _answer(number: int, answer: str, *edits: tuple[str, str, str], settled: str = "") -> dict:
    return {
        "number": number, "settled": settled, "answer": answer,
        "edits": [{"code": code, "quote": quote, "rewrite": rewrite} for code, quote, rewrite in edits],
    }


# -- what somebody asks who plays every chapter through ------------------------------

def test_what_became_of_it_is_written_into_the_chapter_where_it_happens():
    came = "宋九劝钟四娘让六十二户停工避小潮，她当场照做；潮头早了两刻，冲走空塘上的盐筐，没有伤人"
    items, notes, asked = _hear(
        {"questions": [WHAT_CAME, IN_A_JAR]},
        {"answers": [
            _answer(1, "小潮早了两刻，冲走盐筐，没有伤人。", ("3.event", "她当场照做", came), ("3.reader_learns", "", "没有这一行，也就不改")),
            _answer(2, "他在闸口的石阶上记。", ("2.event", "对着水缸里的潮痕记时", "宋九在闸口的石阶上一刻一刻划记水痕"), ("2.gain", "误差收到两刻", "把误差收到半个时辰以内")),
        ]},
        aims="目标：守住差事。",
    )
    assert items[2]["event"] == came and items[1]["event"].startswith("宋九在闸口的石阶上") and items[1]["gain"] == "把误差收到半个时辰以内"
    assert [note[:6] for note in notes] == ["听众追问“那", "听众追问“水"] and "写进第 1 卷的节拍表 2 处" in notes[1]
    (rules, told, _o), (author, questions, _p), (_r, again, _q) = asked
    assert rules == prompts.DIRECTOR_CHAPTER_QUESTIONS_PROMPT and author == prompts.DIRECTOR_CHAPTER_ANSWERS_PROMPT
    assert "[2.gain] 第2章主角当场办成：误差收到两刻" in told and "【这一卷要达到的目标】\n目标：守住差事。" in told and "【作者规则】" not in told
    assert "1. 那天的小潮到底早来了没有" in questions and "【上一遍问过的" in again and "答：小潮早了两刻" in again and came in again
    assert SHEET[2]["event"].endswith("当场照做"), "the plan handed in is left alone"


def test_an_answer_that_does_harm_is_asked_for_once_more_with_the_reason():
    def complaints(rows):
        return ["第 3 章把谜底提前写出来了"] if "韩敬斋" in rows[2]["event"] else []

    bad = ("3.event", "她当场照做", "宋九劝钟四娘让六十二户停工避小潮，小潮早了两刻，她认出推人的是韩敬斋")
    good = ("3.event", "她当场照做", "宋九劝钟四娘让六十二户停工避小潮，小潮早了两刻，冲走盐筐")
    items, notes, asked = _hear(
        {"questions": [WHAT_CAME]}, {"answers": [_answer(1, "早了两刻。", bad)]},
        {"questions": []}, {"answers": [_answer(1, "早了两刻，冲走盐筐。", good)]},
        faults=lambda rows: len(complaints(rows)), complaints=complaints,
    )
    assert items[2]["event"] == good[2] and len(asked) == 4 and len(notes) == 1
    assert "答复还没有写进去，先不用再问" in asked[2][1] and "上一次的答复没有写进去" in asked[3][1] and "第 3 章把谜底提前写出来了" in asked[3][1]
    _items, notes, asked = _hear(
        {"questions": [WHAT_CAME]}, {"answers": [_answer(1, "早了两刻。", bad)]}, {"questions": []}, {"answers": [_answer(1, "早了两刻。", bad)]},
        faults=lambda rows: len(complaints(rows)), complaints=complaints,
    )
    assert notes == ["第 1 卷的节拍表还有 1 处问出来了、没有写进去：" + WHAT_CAME["ask"]]


def test_half_an_answer_is_asked_for_again_and_a_last_time_when_the_listener_has_gone():
    """The line he was sent to is not in this volume: the first chapter that needs it has to say so itself."""
    first = _answer(1, "早了两刻。", ("3.event", "她当场照做", "宋九劝钟四娘让六十二户停工避小潮，潮头早了两刻"), ("7.event", "", "钟四娘说起那天避开的小潮"))
    late = _answer(1, "早了两刻，头一回也准。", ("4.event", "封存缺页", "裴让之封存缺页，宋九交出私记抄本，说起那天避开的小潮"))
    items, notes, asked = _hear({"questions": [WHAT_CAME]}, {"answers": [first]}, {"questions": []}, {"answers": []}, {"answers": [late]})
    assert "上一次的答复只写进去一半：[7.event] 不在这一卷里，改不了" in asked[3][1] and items[2]["event"].endswith("早了两刻")
    assert len(asked) == 5 and asked[4][0] == prompts.DIRECTOR_CHAPTER_ANSWERS_PROMPT and items[3]["event"].endswith("避开的小潮") and len(notes) == 2
    long = _answer(1, "早了两刻。", ("3.event", "她当场照做", "宋九劝钟四娘停工" * 40))
    _items, _notes, asked = _hear({"questions": [WHAT_CAME]}, {"answers": [long]})
    assert "上一次的答复没有写进去：[3.event] 的改法没有用上" in asked[3][1]


def test_what_the_program_asks_is_answered_without_a_listener():
    own = {"key": "k", **WHAT_CAME, "within": "3.event"}
    told = _answer(1, "早了两刻。", ("3.event", "她当场照做", "宋九劝钟四娘让六十二户停工避小潮，潮头早了两刻"))
    items, notes, asked = _hear(ValueError("超时"), {"answers": [told]}, asks=lambda _rows: [own])
    assert items[2]["event"].endswith("早了两刻") and len(asked) == 2 and notes[0].startswith("没有人把") and len(notes) == 2
    items, notes, asked = _hear({"questions": [WHAT_CAME]}, ValueError("超时"))
    assert items == SHEET and len(asked) == 2 and notes == [
        "第 1 卷的节拍表的追问没有人答：超时", "第 1 卷的节拍表还有 1 处问出来了、没有写进去：" + WHAT_CAME["ask"],
    ]


def test_two_chapters_change_places_in_one_go():
    """One line at a time the first of them would stand in both."""
    def faults(rows):
        return sum(one["event"] == other["event"] for one in rows for other in rows if one is not other)

    first, second = SHEET[2]["event"], SHEET[3]["event"]
    late = {"code": "4.event", "quote": "封存缺页", "ask": "最大的事已经过去了，怎么停在这里？", "why": "前一章更重。"}
    items, _notes, _asked = _hear(
        {"questions": [late]}, {"answers": [_answer(1, "两章对换。", ("3.event", "停工避小潮", second), ("4.event", "封存缺页", first))]},
        faults=faults,
    )
    assert (items[2]["event"], items[3]["event"]) == (second, first)


def test_one_outcome_is_told_in_one_chapter_and_a_cut_is_no_repetition():
    came = "；潮头早了两刻，冲走空塘上的盐筐"
    edits = [
        {"code": f"{number}.{key}", "before": text, "after": f"{text}{came}"} for number, key, text in (
            (3, "event", "宋九劝钟四娘让六十二户停工避小潮，她当场照做，领他去看旧闸口的水痕"),
            (3, "reader_learns", "六十二户肯为他停半日工，钟四娘头一回照他的话做"),
            (4, "event", "裴让之封存缺页，登记抄目，宋九交出散页的私记抄本，换得一纸回执"),
        )
    ]
    assert [item["code"] for item in told_once(edits)] == ["3.event", "3.reader_learns"]
    line = "裴让之封存缺页，登记抄目，宋九交出散页的私记抄本，换得一纸回执，缺页里写着收尸点数一百一十八"
    cut = {"code": "1.turning_points.2", "before": line, "after": line.removesuffix("一百一十八")}
    more = {"code": "1.turning_points.1", "before": "宋九醒来", "after": "宋九醒来，先去看了潮房的水漏"}
    assert said_once([more, cut]) == [more, cut] and said_once([cut, more]) == [cut, more], "what only takes a figure out says nothing twice"


def test_nothing_is_changed_where_nothing_may_be_and_nobody_stops_the_plan():
    items, _notes, asked = _hear(kept=frozenset({3}))
    assert "[3.event]" not in asked[0][1] and items == SHEET, "a chapter that is written is no longer asked about"
    settled = _answer(1, "", ("3.event", "她当场照做", ""), settled="她当场照做")
    items, notes, _asked = _hear({"questions": [WHAT_CAME, {**WHAT_CAME, "quote": "计划里没有的话"}]}, {"answers": [settled, {"number": 7}, "?"]})
    assert items == SHEET and notes == []
    items, notes, asked = _hear(ValueError("超时"))
    assert items == SHEET and notes == ["没有人把第 1 卷的节拍表从头听一遍：超时"] and len(asked) == 1
    items, notes, asked = _hear(project=_project(settings={"base_url": "http://127.0.0.1:11434/v1", "model": "m"}))
    assert (items, notes, asked) == (SHEET, [], []), "a small context has no room for a whole volume"


def test_a_volume_is_heard_after_it_has_been_read(monkeypatch):
    project, steps = _project(), []

    async def read(_project, items, _reading, _completion):
        steps.append("read")
        return items, ["通读过了"]

    async def heard(_project, items, reading, _completion, first):
        steps.append(("heard", reading.what, reading.secrets, reading.faults(items)))
        assert first == [], "no rule of this book is broken"
        items[2]["event"] += "，小潮早了两刻"
        return items, ["听过了"]

    async def model(_settings, _messages, *, validate=None, **_options):
        answer = {"beats": SHEET}
        if validate:
            validate(answer)
        return answer, []

    monkeypatch.setattr(beats_module, "read_through", read)
    monkeypatch.setattr(beats_module, "question_chapters", heard)
    beats, notes = asyncio.run(plan_volume_beats(project, project["planning"]["volumes"][0], model))
    assert steps[0] == "read" and steps[1][:3] == ("heard", "第 1 卷的节拍表", ()) and notes[-2:] == ["通读过了", "听过了"]
    assert beats[2]["event"].endswith("，小潮早了两刻") and beats[0]["event"].startswith("孟川醒来，发觉自己成了宋九；书手当众骂宋九")


def test_the_two_prompts_name_no_book():
    text = prompts.DIRECTOR_CHAPTER_QUESTIONS_PROMPT + prompts.DIRECTOR_CHAPTER_ANSWERS_PROMPT
    assert "后来呢" in text and "照实物的道理做不成" in text and "同一个结果、同一个缘故只写一遍" in text
    assert not [word for word in ("潮", "塘", "书手", "盐户", "宋九", "鼓", "账", "绳结", "知府", "水缸") if word in text]


# -- the first page -------------------------------------------------------------------

@pytest.mark.parametrize("text, since", [
    ("宋九来潮房已经三个月，今天换了新上司", True), ("他三年前醒来时成了宋九", True), ("穿越后第二年，他还在潮房", True),
    ("六年前害死同事的孟川，醒来时成了宋九", False), ("他在海边干了十四年", False), ("醒来半个时辰后，他才看清屋子", False),
])
def test_whether_it_lies_behind_him(text, since):
    assert long_since(text) is since


def test_a_book_that_opens_with_waking_up_shows_it_in_its_first_chapter():
    project = _project()
    assert crossing(project) == {"lead": "孟川", "name": "宋九", "line": "他醒来时成了潮房的书手宋九，欠赌坊四十贯"}
    volume = project["planning"]["volumes"][0]
    duty = volume_duties(project, volume)[-1 - sum(item["kind"] != "R" for item in volume_duties(project, volume))]
    assert duty["kind"] == "R" and duty["text"].startswith("全书第1章从孟川醒来、发觉自己成了宋九写起") and "他醒来时成了潮房的书手宋九" in duty["text"]
    assert not [item for item in volume_duties(project, project["planning"]["volumes"][1]) if item.get("opening")]
    sheet = [dict(item) for item in SHEET]
    assert both_ends(sheet, [duty], last=4, final=False)[0].startswith("第 1 章没有写主角是怎么到这里来的")
    mend_both_ends(sheet, [duty], last=4, final=False)
    assert sheet[0]["event"].startswith("孟川醒来，发觉自己成了宋九；书手当众骂") and both_ends(sheet, [duty], last=4, final=False) == []
    assert opening_duty(_project(production_spec="宋九来潮房已经三个月。")) == {}
    assert opening_duty(_project(production_spec="书手宋九守着一座望潮台。")) == {}, "he has never been anybody else"


def test_no_correction_takes_the_first_page_away():
    project = _project()
    volume = project["planning"]["volumes"][0]
    duties = volume_duties(project, volume)
    codes = {item["code"] for item in duties}
    laid = complete_beats(normalize_beats({"beats": SHEET}, [1, 2, 3, 4], codes), duties, span=(1, 4), final=False)
    _sheet, reading = sheet_reading(project, volume, laid, duties)
    lost = [{**laid[0], "event": "书手当众骂宋九字丑，宋九用左手重抄，被夺了笔"}, *laid[1:]]
    assert reading.faults(lost) > reading.faults(laid) and any("怎么到这里来的" in text for text in reading.complaints(lost))


def test_the_first_scene_is_the_waking_even_when_the_plan_has_forgotten_it():
    project = _project()
    project["planning"]["volumes"][0]["chapters"] = [{"number": 1, "goal": "用左手重抄污页，保住差事"}]
    assert past_note(project, 0).startswith("他第一次明白自己成了宋九") and "占住开头一整场" in past_task(project, 0, {"pov_character": "宋九"})
    project["planning"]["volumes"][0]["chapters"][0]["goal"] = "宋九来潮房已经三个月，今天换了新上司"
    assert past_note(project, 0) == ""


# -- the last page of a volume ----------------------------------------------------------

def test_a_volume_ends_on_the_heavier_of_two_chapters_of_one_day():
    duties = [{"code": "T1", "kind": "T", "text": "封存缺页"}, {"code": "G1", "kind": "G", "text": "", "part": "抄完官历"}]
    sheet = [_beat(3, "七月二十", "钟四娘摊开麻绳"), _beat(4, "七月廿六", "裴让之封存缺页", "T1", gain="换得登记"), _beat(5, "七月廿六", "宋九抄完官历", "G1")]
    problem, = both_ends(sheet, duties, last=5, final=False)
    assert problem.startswith("第 4 章和第 5 章是同一天") and "把它放到第 5 章" in problem
    assert problem in review_beats(sheet, duties, span=(1, 5), final=False)
    assert both_ends(sheet, duties, last=5, final=True) == [] and both_ends(sheet, duties, last=9, final=False) == [], "more chapters are to come"
    mend_both_ends(sheet, duties, last=5, final=False)
    assert [(item["number"], item["event"], item["covers"], item["gain"]) for item in sheet[1:]] == [
        (4, "宋九抄完官历", ["G1"], ""), (5, "裴让之封存缺页", ["T1"], "换得登记"),
    ]
    assert both_ends(sheet, duties, last=5, final=False) == []
    sheet[1]["date"] = "定波七年七月廿五"
    before = [dict(item) for item in sheet]
    mend_both_ends(sheet, duties, last=5, final=False)
    assert sheet == before


def test_the_success_is_shown_to_the_readers_and_follows_its_event():
    rows = beat_rows([_beat(4, "五月廿三", "他照实写了张条子", gain="用左手写假条子")], {})
    assert ("4.gain", "第4章主角当场办成", "用左手写假条子") in rows
    kept, = saved_beats([_beat(4, "五月廿三", "他照实写了张条子", gain="照实写条子")], [])
    assert kept["gain"] == "照实写条子"
