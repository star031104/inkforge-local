"""Work of many days stands on stage, and money that is due is not in the pocket for weeks."""
from __future__ import annotations

import asyncio

import pytest

from app.planning.answers import settle_answers
from app.planning.beat_review import owed_cut
from app.planning.beats import complete_beats, normalize_beats, review_beats, saved_beats, volume_duties
from app.planning.conflicts import accepted_conflicts
from app.planning.director_planning import create_director_planning_service
from app.planning.long_work import WORK_DUTY, early_money, long_works, thin_work
from app.planning.volume_checks import unanswered_notes, undated_notes
from app.storage.schema.project import ensure_project_defaults
from app.story.clock import clock_shifts, loses_shift
from app.story.core_facts import authors_words

SPEC = (
    "官颁潮历写着八月十八大潮未时三刻到，真正的大潮会早来一个多时辰。\n"
    "他没有仪器，必须连续实测至少十五天才敢说准，而且起初误差有半个时辰。\n"
    "宋九欠赌坊四十贯，六月三十到期。"
)
FIRST = {"goal": "宋九测满十五天，敢说大潮早到", "turning_points": ["六月十一，十五天实测做完"]}
SECOND = {"goal": "大潮当天撤下塘上的人", "synopsis": "他拿着十五天实测的残页去见通判"}


def _beat(number: int, event: str, date: str = "", covers: tuple[str, ...] = (), **extra) -> dict:
    return {
        "number": number, "date": date or f"定波七年五月初{'一二三四五六七八九'[number - 1]}", "scene": "塘上正在打桩", "event": event,
        "method": "动手做成", "covers": list(covers), "gain": "", "reader_learns": "他是谁，为什么着急", "climax": False, **extra,
    }


# -- work of many days --------------------------------------------------------

def test_the_authors_own_sentence_becomes_a_duty_of_the_volume_that_counts_its_days():
    [line] = long_works([FIRST, SECOND], 0, SPEC)
    assert line == "他没有仪器，必须连续实测至少十五天才敢说准，而且起初误差有半个时辰"
    assert long_works([FIRST, SECOND], 1, SPEC) == [], "the second volume only speaks of what is done"
    elsewhere = SECOND | {"synopsis": ""}
    assert long_works([elsewhere, FIRST], 0, SPEC) == [line], "there is no other way to what he wants: a short book begins with it"
    assert long_works([elsewhere, elsewhere, elsewhere, FIRST], 3, SPEC) == [line], "in a long one it belongs where the days are counted"
    assert long_works([elsewhere, FIRST], 1, SPEC.replace("必须", "").replace("才敢说准", "")), "and so does work that just happens"
    assert long_works([{"goal": "还债"}, {"goal": "救人"}], 0, SPEC) == [line], "nobody has taken it up: the first volume does"


@pytest.mark.parametrize(("text", "days"), [
    ("他连着守了七夜灯", 1), ("她接连三天没有睡", 0), ("连续三十多天站桩", 1), ("八月十五日他到了京城", 0), ("五天后他回来了", 0),
    ("他一连十天去码头扛包，手上磨出血泡", 1),
])
def test_only_what_is_done_day_after_day_counts(text, days):
    assert len(long_works([{"goal": text}], 0, "")) == days


def test_such_work_needs_two_chapters_that_show_it():
    project = ensure_project_defaults({
        "id": "p", "production_spec": SPEC, "settings": {}, "characters": [{"id": "1", "name": "宋九"}],
        "planning": {"volumes": [
            {"id": "v1", "number": 1, "chapter_start": 1, "chapter_end": 9, **FIRST}, {"id": "v2", "number": 2, "chapter_start": 10, "chapter_end": 18, **SECOND},
        ]},
    })
    volumes = project["planning"]["volumes"]
    [work] = [duty for duty in volume_duties(project, volumes[0]) if duty["kind"] == "W"]
    assert work["code"] == "W1" and "至少写进两章的 event" in work["text"] and "头一回错在哪里" in work["text"]
    assert not [duty for duty in volume_duties(project, volumes[1]) if duty["kind"] == "W"]
    raw = {"beats": [{"number": number, "event": f"第{number}天他去塘上打桩", "covers": ["W1"] if number == 8 else []} for number in range(1, 10)]}
    beats = normalize_beats(raw, list(range(1, 10)), {"W1"})
    assert beats[7]["covers"] == ["W1"], "the sheet may name it"
    assert "W1 只排进了第 8 章" in "；".join(review_beats(beats, [work], span=(1, 9), final=False))
    complete_beats(beats, [work], span=(1, 9), final=False)
    shown = [item["number"] for item in beats if "W1" in item["covers"]]
    assert len(shown) == 2 and shown[0] < 8 and thin_work(beats, [work]) == []
    duties = {item["number"]: item["duties"] for item in saved_beats(beats, [work])}
    assert duties[shown[0]][0].startswith(f"{WORK_DUTY}从这一章动手") and duties[8][0].startswith(f"{WORK_DUTY}做到了这一章")
    empty = complete_beats([_beat(number, "他去塘上打桩") for number in range(1, 10)], [work], span=(1, 9), final=False)
    assert len([item for item in empty if item["covers"]]) == 2, "left out altogether, it is placed twice"


def test_a_correction_may_not_take_the_work_out_of_its_chapter():
    work = {"code": "W1", "kind": "W", "part": "他必须连续实测至少十五天才敢说准，起初误差有半个时辰", "text": ""}
    laid = [_beat(1, "他头一夜在塘脚实测，误差有半个时辰", covers=("W1",))]
    assert owed_cut([{**laid[0], "event": "他去茶棚打听消息"}], laid, [work], 0) and not owed_cut(laid, laid, [work], 0)


# -- money that is due ---------------------------------------------------------

DUE = {"code": "D1", "kind": "D", "text": "定波七年六月三十：四十贯赌债到期"}


@pytest.mark.parametrize(("event", "date", "after", "early"), [
    ("裴让之点出四十贯预付，要他抄一套旧簿", "定波七年五月二十", "他回潮房抄簿", True),
    ("裴让之点出四十贯预付，要他抄一套旧簿", "定波七年五月二十", "差役翻出那包钱，全数扣下", False),
    ("裴让之点出四十贯预付，要他抄一套旧簿", "定波七年六月廿七", "他回潮房抄簿", False),
    ("廖三堵着门讨四十贯", "定波七年五月二十", "他回潮房抄簿", False),
    ("他抄簿挣到两贯", "定波七年五月二十", "他回潮房抄簿", False),
])
def test_money_in_hand_weeks_before_its_day_leaves_nothing_to_wait_for(event, date, after, early):
    """Forty strings of cash were paid in advance on the twentieth of May, and the thirtieth of June came and went."""
    beats = [_beat(1, event, date), _beat(2, after, "定波七年六月廿八"), _beat(3, "廖三带人上门", "定波七年六月三十", ("D1",))]
    found = early_money(beats, [DUE])
    assert bool(found) is early
    if early:
        assert found[0].startswith("第 1 章四十贯就到手了，离定波七年六月三十还有 40 天") and "他得重新想办法" in found[0]
        assert found[0] in review_beats(beats, [DUE], span=(1, 3), final=False)
    assert early_money(beats, [{**DUE, "text": "定波七年六月三十：祭潮大典"}]) == [], "nothing is owed on that day"


# -- the author's own figure ------------------------------------------------------

@pytest.mark.parametrize(("after", "lost"), [
    ("算出八月十八大潮比官历早一个时辰", True), ("算出八月十八大潮比官历早两个时辰", True), ("算出八月十八的大潮，午时三刻就到", True),
    ("算出八月十八大潮比官历早一个时辰零三刻", False), ("算出八月十八大潮比官历早一个多时辰，拿去给通判看", False),
    ("算出八月十八的大潮，午时初刻就到", False), ("他把八月十八那一页藏了起来", False),
])
def test_the_table_may_not_put_the_author_right(after, lost):
    """Eight lines of the plan lost his 一个多时辰, because the table that was made out of it said 八刻."""
    before = "算出八月十八大潮比官历早一个多时辰"
    assert loses_shift(before, after, clock_shifts(SPEC)) is lost
    change = {"code": "1.goal", "quote": before, "fact": "官颁潮历比实际晚：天天都是八刻", "rewrite": after}
    taken = accepted_conflicts({"conflicts": [change]}, [("1.goal", "目标", before)], change["fact"], author=authors_words({"production_spec": SPEC}))
    assert (taken == []) is lost
    assert accepted_conflicts({"conflicts": [change]}, [("1.goal", "目标", before)], change["fact"]), "nobody said whose figure it is"


# -- answers and turning points in their place --------------------------------------

def _answer(number: int, chapter: int, truth: str = "") -> dict:
    return {
        "question": f"第{number}件旧事是谁做的？", "truth": truth or f"第{number}件旧事是韩敬斋为了修塘的银子做下的，做完就后悔",
        "reveal": "守台人说出来", "reveal_chapter": chapter,
    }


def test_the_first_half_gets_an_answer_of_its_own():
    project = {"settings": {}, "production_spec": SPEC, "narrative": {"target_chapters": 30}, "characters": [{"name": "宋九"}, {"name": "韩敬斋"}]}
    answers = [_answer(number, chapter) for number, chapter in ((1, 21), (2, 24), (3, 26), (4, 27))]
    asked: list[str] = []

    def judged(first: int) -> dict:
        return {"answers": [
            {"number": number, "people": [{"name": "韩敬斋", "identity": "塘务通判", "harm": True, "why": "修塘的银子不能停，别的办法都试过", "fate": "韩敬斋去职"}],
             "truth": item["truth"], "reveal": item["reveal"], "chapter": first if number == 1 else item["reveal_chapter"]}
            for number, item in enumerate(answers, start=1)
        ]}

    async def judge(_settings, messages, *, validate, **_options):
        asked.append(messages[1]["content"])
        verdict = judged(21 if len(asked) == 1 else 12)
        validate(verdict)
        return verdict, []

    bible = {"mystery_answers": answers, "ending_state": "大潮早到。"}
    settled, _notes = asyncio.run(settle_answers(project, bible, judge, {"cleared": {"豆子": {"side": "同伴", "quote": ""}}}))
    assert "4 条谜团都排在后半本才揭开（第 21、24、26、27 章，全书 30 章）" in asked[0] and "放到第 10-15 章之间" in asked[0]
    assert len(asked) == 2 and "【上一次的结论里，揭开的时候排得不匀】" in asked[1]
    assert settled["mystery_answers"][0]["reveal_chapter"] == 12
    asked.clear()
    asyncio.run(settle_answers(project, {**bible, "mystery_answers": answers[:3]}, judge, {"cleared": {"豆子": {"side": "同伴", "quote": ""}}}))
    assert len(asked) == 1 and "前半本一个答案都没有" not in asked[0], "three mysteries may all wait"


SPAN = "定波七年七月初十至定波七年八月二十"


def test_a_turning_point_says_on_which_day_it_happens():
    points = ["八月初六，韩敬斋搜走残页", "宋九自认私潮，逼他先撤人"]
    assert "有 1 条没有写是哪一天：“宋九自认私潮" in undated_notes(points, SPAN)[0]
    assert undated_notes(points[:1], SPAN) == [] == undated_notes(points, "第二年冬天"), "no days, nothing to date"


def test_an_answer_that_is_due_stands_among_the_turning_points():
    due = [{**_answer(1, 26, "韩敬斋约宋九上望潮台，趁他不备把他推下，又踩断他右手两指")}, {**_answer(2, 27, "决口实死一百一十八人，绳结一结一人，韩敬斋签字压成三十一人")}]
    points = ["八月十七，钟四娘摊开绳结，一百一十八人一结一人，韩敬斋认下签字压成三十一人", "八月十八，大潮早到，塘上人已撤开"]
    names = {"韩敬", "敬斋", "宋九"}
    [note] = unanswered_notes(points, due, names, lambda chapter: f"八月{chapter - 12}")
    assert note.startswith("“第1件旧事是谁做的？”本卷要揭开（约第 26 章，大约八月14）") and "趁他不备把他推下" in note


# -- the table before the bible --------------------------------------------------------

def test_the_bible_is_written_beside_the_table_of_measures():
    asked: list[str] = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        raise RuntimeError("enough")

    table = {
        "title": "尺度（全书照此换算）", "source": "scales", "constant": True, "enabled": True,
        "content": "短工做工一天：五十文；一贯：一千文；官颁潮历比实际晚：五月初三是三刻，一天天变到八月十八的十一刻。",
    }
    project = ensure_project_defaults({
        "id": "p", "production_spec": SPEC, "settings": {}, "characters": [{"id": "1", "name": "宋九"}], "world_entries": [table],
        "planning": {"fixed_dates": [{"date": "定波七年五月初三", "event": "故事开始"}, {"date": "六月三十", "event": "四十贯到期"}]},
    })
    with pytest.raises(RuntimeError):
        asyncio.run(create_director_planning_service(completion).master_bible(project))
    assert "【全书的尺度（钱数、天数、路程、时刻都照它算）】" in asked[0] and "要做 800 天工" in asked[0]
    assert '"title": "尺度' not in asked[0], "not a second time among the settings, cut in the middle"
