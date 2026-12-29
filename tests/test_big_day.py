"""The day a whole book counts down to, when its year is not written and its calendar has a hole."""
from __future__ import annotations

import asyncio

import pytest

from app.planning.answers import crowded_day, settle_answers
from app.planning.beat_review import review_beats
from app.planning.beats import dates_in_volume, volume_duties, volume_finale
from app.planning.schedule import long_silence, silence_problems, span_days
from app.planning.stalemates import same_table
from app.planning.volume_checks import silent_notes, undated_notes
from app.storage.schema.project import ensure_project_defaults
from app.story.calendar import span_dates

DAY = {"date": "来年正月十五", "event": "孝期满，皇帝太庙念祭文"}
FIRST = "永宁六年腊月初一至永宁六年腊月十二（共十二日）"


def _project(first: str = FIRST, second: str = "永宁六年腊月十三至永宁七年正月十五") -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "替声", "characters": [{"id": "a", "name": "林听", "role": "传话女官", "description": ""}],
        "narrative": {"target_chapters": 16},
        "planning": {
            "master": {"ending_state": "皇帝当众自己比完祭文。顾延之认下。林听留在帘外教拾儿。"},
            "fixed_dates": [{"date": "永宁六年腊月初一", "event": "故事开始"}, dict(DAY)],
            "volumes": [
                {"id": "v1", "number": 1, "title": "上", "chapter_start": 1, "chapter_end": 8, "chapters": [], "time_span": first},
                {"id": "v2", "number": 2, "title": "下", "chapter_start": 9, "chapter_end": 16, "chapters": [], "time_span": second},
            ],
        },
    })


def _beat(number: int, date: str, event: str = "", **extra) -> dict:
    return {
        "number": number, "date": date, "scene": f"第{number}处宫院", "event": event or f"林听在第{number}处办成一件不同的事",
        "method": "动手做成", "covers": [], "gain": "", "reader_learns": "", "climax": False, **extra,
    }


# -- a day whose year is not written -------------------------------------------

@pytest.mark.parametrize("second", [
    "永宁六年腊月十三至永宁七年正月十五", "永宁六年腊月十三至永宁七年正月十五（紧接前卷腊月十二，共三十二天）", "腊月十三至正月二十",
])
def test_the_fifteenth_of_next_year_is_not_in_the_volume_that_ends_this_year(second):
    """正月十五 comes after 腊月初一 and before 腊月十二, and three plans of one book lost their great day that way."""
    project = _project(second=second)
    opening, closing = project["planning"]["volumes"]
    assert dates_in_volume(project, closing) == [DAY] and DAY not in dates_in_volume(project, opening)
    finale = volume_finale(project, closing)
    assert finale and (finale.date, finale.climax, finale.after) == ("来年正月十五", 14, (15, 16)) and volume_finale(project, opening) is None
    assert [item["text"][:6] for item in volume_duties(project, closing) if item["kind"] == "D"] == ["来年正月十五"]


def test_a_day_within_the_volume_is_still_within_it():
    project = _project(first="永宁六年腊月初一至永宁七年正月二十", second="永宁七年正月廿一至二月初十")
    opening, closing = project["planning"]["volumes"]
    assert DAY in dates_in_volume(project, opening) and dates_in_volume(project, closing) == [], "it was lived through in the first half"


def test_what_a_span_says_in_brackets_is_not_its_last_day():
    span = "永宁六年腊月二十至永宁七年正月十五（紧接前卷腊月十九，共二十六天）"
    first, last = span_dates(span)
    assert (first.month, first.day, last.month, last.day) == (12, 20, 1, 15) and "前后 " in span_days(span)
    assert span_dates("腊月初一") is None is span_dates("") and span_dates("腊月初一（前卷十一月三十）") is None
    assert undated_notes(["贺川把她拦在宫道上"], span), "a volume with two days in it wants dates on its turning points"


# -- a hole in the calendar ------------------------------------------------------

def test_more_than_half_of_the_countdown_may_not_run_out_unseen():
    beats = [_beat(9, "腊月十三"), _beat(10, "腊月十五"), _beat(11, "腊月十八"), _beat(12, "腊月二十一"), _beat(13, "正月十四"), _beat(14, "正月十五")]
    [problem] = silence_problems(beats)
    assert "第 12 章（腊月二十一）到第 13 章（正月十四）空着" in problem and "挪一两章进这段日子" in problem and "节令" in problem
    assert problem in review_beats(beats, [], span=(9, 14), final=False)
    filled = [*beats[:3], _beat(12, "腊月二十八"), _beat(13, "正月初六"), _beat(14, "正月十五")]
    assert silence_problems(filled) == [] == silence_problems(beats[:3]) and silence_problems([_beat(1, ""), _beat(2, "")]) == []


def test_a_short_gap_and_an_even_march_are_no_hole():
    assert long_silence(["五月初三", "五月初九", "五月十二"]) is None, "six days of nine are more than half, and nobody misses them"
    assert long_silence(["六月初一", "六月廿一", "七月十一", "八月初一"]) is None, "twenty days each time: that is how this book goes"
    assert long_silence([]) is None is long_silence(["五月初三"])


def test_the_turning_points_show_the_hole_before_the_chapters_do():
    points = ["腊月十三朝会，太后逼她改口", "腊月十五，顾延之摆出旧档", "腊月二十，穆珩看出她不认旧手势", "正月十四夜，她对着空椅比了又收手", "正月十五太庙，皇帝自己比完祭文"]
    [note] = silent_notes(points)
    assert note.startswith("turning_points 从腊月二十到正月十四空着") and "至少要有一条" in note and "挤在腊月二十以前的一条" in note
    assert silent_notes([*points, ""][:3]) == [] and silent_notes(["她学会了手势", "皇帝开口"]) == []
    assert silent_notes([*points[:3], "正月初三，拾儿替她站了一回帘边", *points[3:]]) == []


# -- the same papers on the same table --------------------------------------------

PEOPLE, NAMES = ["顾延之", "林听", "穆珩", "贺川"], {"顾延", "延之", "林听", "穆珩", "贺川"}
TABLE = [
    (8, "顾延之调来初一的传话记录，要林听当面背出皇帝的原话，逐句比对"),
    (9, "顾延之拿旧档和传话记录追问，林听照着原话再背一遍，比对不出错处"),
    (10, "顾延之在旧档房摊开传话记录，和阿蘅的旧档比对，林听只答原话"),
]


def test_one_man_does_not_lay_out_the_same_papers_three_chapters_running():
    beats = [_beat(number, "", event) for number, event in TABLE]
    [problem] = same_table(beats, [], PEOPLE, NAMES)
    assert problem.startswith("第 8、9、10 章接连三章都是顾延之在“") and "传话记录" in problem and "只留最重的一回，另外两章换别的人" in problem
    [across] = same_table(beats[1:], [TABLE[0], (3, "贺川在宫道上试她")], PEOPLE, NAMES)
    assert "第 9、10 章换别的人、别的事来推" in across, "the chapter of the volume before is written down already"
    assert across in review_beats(beats[1:], [], span=(9, 10), final=False, scenes=[TABLE[0]], people=PEOPLE)


def test_the_same_man_at_other_work_is_no_repetition():
    beats = [_beat(8, "", TABLE[0][1]), _beat(9, "", "贺川送来一碗姜汤，林听挑开姜，迈错了脚"), _beat(10, "", TABLE[2][1])]
    assert same_table(beats, [], PEOPLE, NAMES) == [], "another scene lies between them"
    beats[1] = _beat(9, "", "顾延之在宫门外拦下送炭的车，问太后昨夜召了谁")
    assert same_table(beats, [], PEOPLE, NAMES) == [] == same_table(beats[:2], [], PEOPLE, NAMES)


# -- the great day answers one question ----------------------------------------------

QUESTIONS = ["林听能否重新学会皇帝的手势？", "正月十五太庙念祭文那一关怎么过？", "拾儿会不会被发现听不见？"]


def _row(truth: str, reveal: str) -> dict:
    return {"truth": truth, "reveal": reveal}


ROWS = {
    1: _row("穆珩把手势重教了一遍，林听学到能读懂祭文，因为正月十五要他自己说", "对练时他把最简的一句比了三遍"),
    2: _row("皇帝不开口，自己抬手逐句比出祭文", "林听收声展帛，百官看着他比完"),
    3: _row("拾儿一直装笨，太庙上她跟着比，被当众叫名不应", "顾延之叫她三声，她没有回头"),
}


def test_the_day_of_the_book_belongs_to_one_answer():
    assert crowded_day(ROWS, QUESTIONS, {1: 12, 2: 14, 3: 14}, 16, DAY) == (2, [3])
    assert crowded_day(ROWS, QUESTIONS, {1: 12, 2: 14, 3: 15}, 16, DAY) == (2, [3]), "a chapter later, and it still happens in the temple"
    assert crowded_day(ROWS, QUESTIONS, {1: 12, 2: 14, 3: 9}, 16, DAY) == (0, []) == crowded_day(ROWS, QUESTIONS, {1: 12, 2: 14, 3: 14}, 16, {"date": "", "event": ""})
    later = {**ROWS, 3: _row("拾儿听不见，一直装笨", "出宫那天车夫喊她让路，她没有让")}
    assert crowded_day(later, QUESTIONS, {1: 12, 2: 14, 3: 15}, 16, DAY) == (0, []), "what comes of that day may come after it"


def test_when_no_question_asks_for_that_day_its_chapter_is_the_climax():
    questions = ["是谁把她推下水的？", "半块牌在谁手里？", "缺的三页写了什么？"]
    rows = {1: _row("韩敬斋推的", "第七级台阶上"), 2: _row("崔守拙收着", "他取出油布包"), 3: _row("真实死数", "晒出字印")}
    tide = {"date": "八月十八", "event": "大潮"}
    own, others = crowded_day(rows, questions, {1: 27, 2: 27, 3: 12}, 30, tide)
    assert {own, *others} == {1, 2} and crowded_day(rows, questions, {1: 26, 2: 25, 3: 12}, 30, tide) == (0, [])


def test_the_judge_is_told_whose_day_it_is():
    project = _project()
    project["characters"] = [{"id": str(place), "name": name} for place, name in enumerate(("林听", "穆珩", "拾儿", "顾延之"))]
    bible = {
        "ending_state": "皇帝自己比完祭文。", "mystery_answers": [
            {"question": question, "truth": ROWS[number]["truth"], "reveal": ROWS[number]["reveal"], "reveal_chapter": chapter}
            for number, (question, chapter) in enumerate(zip(QUESTIONS, (7, 14, 14)), start=1)
        ],
    }
    asked: list[str] = []

    async def judge(_settings, messages, *, validate, **_options):
        asked.append(messages[1]["content"])
        moved = len(asked) > 1
        verdict = {"answers": [{
            "number": number, "people": [], "truth": "拾儿听不见，一直装笨，林听早看出来了" if moved and number == 3 else ROWS[number]["truth"],
            "reveal": "腊月廿三灶房里滚水泼下来，旁人喊躲，她没有动" if moved and number == 3 else ROWS[number]["reveal"],
            "chapter": 10 if moved and number == 3 else (7, 14, 14)[number - 1],
        } for number in ROWS]}
        validate(verdict)
        return verdict, []

    settled, _notes = asyncio.run(settle_answers(project, bible, judge, {"cleared": {}}))
    assert len(asked) == 2 and "【上一次的结论里，别的谜底也挤在来年正月十五那一天揭开】\n- 那一天是第 2 条的（正月十五太庙念祭文那一关怎么过？）" in asked[1]
    assert "- 第 3 条（拾儿会不会被发现听不见？）也写在那一天、那个地方" in asked[1]
    assert [item["reveal_chapter"] for item in settled["mystery_answers"]] == [7, 14, 10]
