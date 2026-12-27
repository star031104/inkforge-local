"""One table for what an incense stick, a mile and a day's work come to."""
from __future__ import annotations

import asyncio

import pytest

from app.planning.model import planning_constraints
from app.planning.hours import hour_note, missed_hours
from app.planning.opening import author_block
from app.planning.scales import _OPEN, _said, settle_scales, with_nights
from app.story.authority_text import render_lore
from app.story.clock import clock_shifts
from app.story.daily import against_author, beside, by_night_too, daily_line, hours_on, meet_author, on_the_day
from app.story.matters import render_reckoning
from app.story.scales import SOURCE, render_scales, scales_today
from app.story.sums import work_sums

SPEC = "计时靠铜漏和线香。官颁潮历写着八月十八大潮未时三刻到，真正的大潮会早来一个多时辰。宋九欠赌坊四十贯。"
TABLE = {"scales": [
    {"what": "一炷线香", "is": "烧两刻"},
    {"what": "从潮房到望潮台", "is": "走两刻"},
    {"what": "一贯", "is": "一千文"},
]}
FIXED = {"volumes": [], "fixed_dates": [{"date": "六月三十", "event": "四十贯到期"}, {"date": "定波七年八月十八", "event": "大潮，祭潮大典"}]}
TIDE = {"kind": "时刻", "what": "大潮潮头", "day": "八月十八", "value": "午时初刻", "step": "3", "times": "2"}
GAP = {"kind": "数目", "what": "官历比实际晚", "day": "五月初三", "value": "1刻", "day2": "八月十八", "value2": "11刻"}
ROUND = {"kind": "周期", "what": "大潮", "day": "五月初三", "step": "15天"}


def _project(**extra) -> dict:
    return {"settings": {}, "production_spec": SPEC, "world_entries": [], "planning": {"volumes": []}, "chapters": [], **extra}


def _settle(project: dict, *answers: dict):
    asked: list[str] = []

    async def completion(_settings, messages, *, validate, **_options):
        asked.append(messages[-1]["content"])
        # A model that has nothing better says the same thing again.
        for number, answer in enumerate((*answers, answers[-1])):
            try:
                validate(answer)
                return answer, []
            except ValueError:
                if number == len(answers):
                    raise
        raise AssertionError("no answer left")

    entry, notes = asyncio.run(settle_scales(project, completion))
    return entry, notes, asked


def test_the_table_is_one_hard_world_entry_that_every_step_reads():
    project = _project(planning={"volumes": [], "fixed_dates": [{"date": "定波七年八月十八", "event": "祭潮大典"}]})
    entry, notes, asked = _settle(project, TABLE)
    assert "官颁潮历写着八月十八" in asked[0] and "定波七年八月十八：祭潮大典" in asked[0]
    assert (entry["source"], entry["canon"], entry["constant"], entry["keys"]) == (SOURCE, "hard", True, [])
    assert entry["content"].startswith("一个时辰：八刻；一炷线香：烧两刻；从潮房到望潮台：走两刻")
    assert "不能张口就说出来" in entry["content"] and "写进世界书" in notes[0]
    settled = {**project, "world_entries": [entry]}
    for text in (author_block(settled, SPEC), planning_constraints(settled), render_lore(settled, "线香", 0, 2000)):
        assert "一炷线香：烧两刻" in text
    assert render_scales({"world_entries": [{**entry, "enabled": False}]}) == ""


def test_the_table_is_asked_for_only_once():
    entry, _notes, _asked = _settle(_project(), TABLE)
    again, notes, asked = _settle({**_project(), "world_entries": [entry]}, TABLE)
    assert again is None and notes == [] and asked == []


def test_an_open_figure_is_asked_for_once_more():
    open_one = {"scales": [{"what": "一炷线香", "is": "烧约两刻"}, *TABLE["scales"][1:]]}
    entry, _notes, _asked = _settle(_project(), open_one, TABLE)
    assert "烧两刻" in entry["content"]
    entry, _notes, _asked = _settle(_project(), open_one, open_one)
    assert "烧约两刻" in entry["content"], "one open line is no reason to have no table"
    stretch = {"scales": [*TABLE["scales"][:2], {"what": "练成一套拳", "is": "从五月初三到八月十八，一百零三天"}]}
    assert "一百零五天" in _settle(_project(), stretch)[0]["content"], "a stretch of days is no open figure, and the program counts it"


@pytest.mark.parametrize(("said", "vague"), [
    ("四十一级，上下各一刻", False), ("上下来回三刻", False), ("左右两边各站十人", False),
    ("走一刻上下", True), ("三里左右", True), ("约两刻", True), ("半个时辰上下", True),
])
def test_up_and_down_the_stairs_is_no_vague_word(said, vague):
    """A sound table was thrown away for 上下各一刻, and the second one had the tide wrong."""
    assert bool(_OPEN.search(said)) is vague


def test_what_moves_with_the_days_is_counted_by_the_program():
    entry, notes, _asked = _settle(_project(planning=FIXED), {**TABLE, "daily": [TIDE, GAP, ROUND]})
    assert "大潮潮头：八月十八在午时初刻，每天往后推三刻，一昼夜两回；官历比实际晚：五月初三是一刻，一天天变到八月十八的十一刻" in entry["content"]
    assert "大潮：每十五天一回，五月初三是其中一回" in entry["content"]
    assert notes[1].startswith("天天在变的数由程序按日期算，定波七年八月十八是：大潮潮头：午时初刻、子时初刻；官历比实际晚：十一刻，合一个时辰零三刻，官历写的是丑时三刻、未时三刻")
    project = {**_project(planning=FIXED), "world_entries": [entry], "chapters": [{"story_date": "定波七年五月初八"}]}
    today = "大潮潮头：辰时正刻、戌时正刻；官历比实际晚：一刻，官历写的是辰时五刻、戌时五刻；大潮：上一回五月初三，下一回五月十八"
    assert today in render_reckoning(project, 0)
    planner = author_block(project, SPEC)
    assert "大潮：五月初三、五月十八、六月初三" in planner and "五月十三　大潮潮头：午时三刻、子时三刻" in planner
    assert "不是谁量错了多少" in planner, "how far the calendar is out is not how badly he measures"


def test_a_moving_figure_is_held_against_the_author():
    # Three quarters a day among the fixed measures; one hour where the author names two; a distance he rules out; a round that misses his day.
    daily_among_fixed = {"scales": [*TABLE["scales"], {"what": "潮每天往后推", "is": "三刻"}]}
    late, small = {**TIDE, "value": "申时初刻"}, {**GAP, "value2": "4刻"}
    missed = {**ROUND, "day": "五月初五"}
    refused: list[str] = []

    async def completion(_settings, _messages, *, validate, **_options):
        for answer in (daily_among_fixed, {**TABLE, "daily": [late]}, {**TABLE, "daily": [small]}, {**TABLE, "daily": [{**TIDE, "day": "八月"}]}):
            again = asyncio.create_task(settle_scales(_project(planning=FIXED), _first(answer, refused)))
            await again
        validate({**TABLE, "daily": [missed, late]})
        return {**TABLE, "daily": [missed, late]}, []

    def _first(answer, seen):
        async def ask(_settings, _messages, *, validate, **_options):
            try:
                validate(answer)
            except ValueError as exc:
                seen.append(str(exc))
            raise RuntimeError("no more")
        return ask

    async def twice(_settings, messages, *, validate, **options):
        try:
            validate(daily_among_fixed)
        except ValueError:
            pass
        return await completion(_settings, messages, validate=validate, **options)

    entry, _notes = asyncio.run(settle_scales(_project(planning=FIXED), twice))
    assert "潮每天往后推 天天在变" in refused[0]
    assert "表里只有一套" in refused[1] and "官颁潮历比实际晚：六月三十是三刻，一天天变到八月十八的十一刻" in refused[1]
    assert "该在九刻到十二刻之间" in refused[2] and "写到几月几日" in refused[3]
    assert "大潮：每十五天一回，定波七年八月十八是其中一回" in entry["content"], "the author's day is one of its days"
    assert "申时初刻" not in entry["content"] and "大潮潮头：八月十八在午时初刻" in entry["content"], "the hour is worked out from the author's own"


def test_an_hour_begun_in_may_meets_the_authors_day_in_august():
    """辰时六刻 on the first day and three quarters a day: the tide the book is about came after the official hour instead of before it."""
    flood = {"kind": "时刻", "what": "涨潮时刻", "day": "五月初三", "value": "辰时六刻", "step": "3", "times": "2"}
    ebb = {**flood, "what": "落潮时刻", "value": "未时六刻"}
    entry, notes, _asked = _settle(_project(planning=FIXED), {**TABLE, "daily": [flood, ebb]})
    assert "涨潮时刻：五月初三在寅时五刻" in entry["content"] and "落潮时刻：五月初三在巳时五刻" in entry["content"], "one is moved with the other"
    assert "官颁潮历比实际晚：五月初三是三刻，一天天变到八月十八的十一刻" in entry["content"], "nobody has to make up the other table"
    assert any("从八月十八倒推，五月初三改成寅时五刻" in note for note in notes)
    assert "涨潮时刻：午时初刻、子时初刻；落潮时刻：卯时初刻、酉时初刻；官颁潮历比实际晚：十一刻" in notes[-1]


@pytest.mark.parametrize(("row", "begins"), [
    ({"what": "官历涨潮", "day": "五月初三", "value": "辰时六刻"}, "辰时初刻"),  # the table itself meets the hour written in it
    ({"what": "大潮潮头", "day": "八月十八", "value": "巳时七刻"}, "巳时七刻"),  # early enough as it is
    ({"what": "渡船开船", "day": "五月初三", "value": "辰时六刻"}, "辰时六刻"),  # not what the author's hour is about
])
def test_only_what_misses_the_authors_day_is_begun_anew(row, begins):
    given, real = (daily_line({"kind": "时刻", "step": "3", "times": "2", **item})[0] for item in (row, TIDE))
    assert meet_author([given, real], clock_shifts(SPEC))[0] == [given.replace(row["value"], begins), real]


def test_an_hour_and_a_bit_is_not_nearly_two():
    early = daily_line({**TIDE, "value": "巳时正刻"})[0]
    assert meet_author([early], clock_shifts(SPEC))[0] == [early.replace("巳时正刻", "午时初刻")]


def test_a_table_with_only_the_official_hour_is_turned_into_the_real_one():
    """官历所载第一次涨潮时刻 and nothing else: right on the author's day, and what he measures every night stood nowhere."""
    paper = {"kind": "时刻", "what": "官历所载第一次涨潮时刻", "day": "五月初三", "value": "辰时初刻", "step": "3", "times": "2"}
    entry, notes, asked = _settle(_project(planning=FIXED), {**TABLE, "daily": [paper]})
    assert "官历所载" not in entry["content"] and "涨潮时刻：五月初三在寅时五刻，每天往后推三刻，一昼夜两回" in entry["content"]
    assert "官颁潮历比实际晚：五月初三是三刻，一天天变到八月十八的十一刻" in entry["content"]
    assert notes[-1].endswith("涨潮时刻：午时初刻、子时初刻；官颁潮历比实际晚：十一刻，合一个时辰零三刻，官颁潮历写的是丑时三刻、未时三刻")
    assert len(asked) == 1, "the question is put once, inside the same call"


def test_two_clocks_the_other_way_round_say_the_same():
    lines = ["涨潮时刻：八月十八在午时初刻，每天往后推三刻，一昼夜两回", "落潮时刻：八月十八在酉时初刻，每天往后推三刻，一昼夜两回"]
    told, _changed = meet_author([*lines, "实际比官历早来：五月初三是两刻，一天天变到八月十八的十一刻"], clock_shifts(SPEC))
    assert told == [*lines, "官历比实际晚：五月初三是两刻，一天天变到八月十八的十一刻"]
    assert "官历写的是涨潮时刻丑时三刻、未时三刻，落潮时刻" in on_the_day("；".join(told), "八月十八"), "for each of the two"
    wrong_way = "官历比实际早：五月初三是两刻，一天天变到八月十八的十一刻"
    assert meet_author([wrong_way], clock_shifts(SPEC))[0] == [wrong_way.replace("早", "晚")], "the author says which of them is late"


def test_a_page_with_more_than_one_day_on_it_has_more_than_one_hour():
    """初四写寅时七刻涨，初六也是一样: whoever copied the calendar down knew what it says today, and nothing else."""
    tide = "涨潮时刻：八月十八在午时初刻，每天往后推三刻，一昼夜两回；官历比实际晚：五月初三是两刻，一天天变到八月十八的十一刻；换班：每七天一回，五月初三是其中一回"
    before, after = beside(tide, "定波七年八月十八").split("　")
    assert before.startswith("八月十七，涨潮时刻：") and "巳时五刻" in before and after.startswith("八月十九，涨潮时刻：") and "午时三刻" in after
    assert "官历写的是" in before and "换班" not in before, "only what has an hour of its own every day"
    assert beside("水位：五月初三是三尺，一天天变到八月十八的九尺", "五月初六") == "" == beside(tide, "")


def test_next_to_nothing_on_the_first_day_is_an_answer():
    """0.5刻 was sent back, the example beside the refusal was copied, and the water came nearly two hours early instead of one and a bit."""
    tide = {"kind": "时刻", "what": "平潮", "day": "五月初三", "value": "寅时一刻", "step": "3刻", "times": "2"}
    answer = {**TABLE, "daily": [{**GAP, "value": "0.5刻", "value2": "9刻"}, tide]}

    async def completion(_settings, _messages, *, validate, **_options):
        validate(answer)
        return answer, []

    entry, notes = asyncio.run(settle_scales(_project(planning=FIXED), completion))
    assert "官历比实际晚：五月初三是一刻，一天天变到八月十八的九刻" in entry["content"]
    assert "平潮：五月初三在寅时七刻" in entry["content"], "the sum over a hundred days gives way to the figure he was given"
    assert notes[-1].endswith("平潮：午时两刻、子时两刻；官历比实际晚：九刻，合一个时辰零一刻，官历写的是丑时三刻、未时三刻")


@pytest.mark.parametrize(("value", "counts"), [("半刻", "一刻"), ("八刻半", "八刻"), ("8.5刻", "八刻"), ("三个", "三个"), ("十二刻", "十二刻")])
def test_a_figure_with_a_half_in_it_is_a_whole_number(value, counts):
    unit = counts[-1]
    line, wrong = daily_line({**GAP, "value": value, "value2": f"20{unit}"})
    assert f"五月初三是{counts}，" in line and not wrong


@pytest.mark.parametrize("step", ["三刻半", "3.5", "每天三刻", "3"])
def test_a_step_with_a_half_in_it_keeps_its_row(step):
    """The whole tide was gone from the table because it moved on by three quarters and a half."""
    assert "每天往后推三刻，一昼夜两回" in daily_line({**TIDE, "step": step})[0]


def test_two_clocks_that_always_lie_the_same_apart_are_reckoned_too():
    steady = {"scales": [*TABLE["scales"], {"what": "官历比实际晚", "is": "一个时辰，即八刻"}], "daily": [{**TIDE, "value": "午时三刻"}]}
    always = SPEC.replace("真正的大潮会早来一个多时辰", "真正的大潮向来早来一个时辰")
    entry, _notes, asked = _settle(_project(production_spec=always, planning=FIXED), steady)
    assert "官历比实际晚：天天都是八刻" in entry["content"] and entry["content"].count("官历比实际晚") == 1 and len(asked) == 1
    assert "大潮潮头：辰时七刻、戌时七刻；官历比实际晚：八刻，官历写的是巳时七刻、亥时七刻" in on_the_day(entry["content"], "八月十四")
    too_little = {**steady, "scales": [*TABLE["scales"], {"what": "实际比官历早", "is": "两刻"}]}
    entry, _notes, _asked = _settle(_project(planning=FIXED), too_little)
    assert "天天都是" not in entry["content"] and "官颁潮历比实际晚：六月三十是" in entry["content"], "the author says more than that"


@pytest.mark.parametrize("given", [
    {"scales": TABLE["scales"], "daily": [TIDE, {**GAP, "value": "11刻", "value2": "11刻"}]},
    {"scales": TABLE["scales"], "daily": [TIDE, {**GAP, "value": "8刻", "value2": "11刻"}]},
    {"scales": [*TABLE["scales"], {"what": "官颁潮历比实际晚", "is": "一个时辰零三刻"}], "daily": [TIDE]},
])
def test_a_distance_that_was_all_there_on_the_first_day_grows(given):
    """The table said 十一刻 for every day of the year, and nobody who lived by the water had ever noticed."""
    start = {"volumes": [], "fixed_dates": [{"date": "定波七年五月初三", "event": "故事开始"}, *FIXED["fixed_dates"]]}
    entry, notes, asked = _settle(_project(planning=start), given)
    assert "五月初三是三刻，一天天变到八月十八的十一刻" in entry["content"] and "天天都是" not in entry["content"]
    assert len(asked) == 1 and any("天天靠它过日子的人早该看出来了" in note for note in notes)
    always = SPEC.replace("真正的大潮会", "真正的大潮年年都会")
    entry, _notes, _asked = _settle(_project(production_spec=always, planning=start), given)
    assert "五月初三是三刻" not in entry["content"], "here the author says himself that it is the same every time"


@pytest.mark.parametrize(("quarters", "wrong"), [("8刻", True), ("9刻", False), ("12刻", False), ("15刻", True)])
def test_an_hour_and_a_bit_is_more_than_an_hour(quarters, wrong):
    """一个多时辰 stood in the table as 八刻, and then the plan was put right by the table."""
    line = daily_line({**GAP, "value2": quarters})[0]
    assert bool(against_author([line], clock_shifts(SPEC))) is wrong


@pytest.mark.parametrize("what", ["账面上比实际晚", "写着的比实际晚", "甲比实际晚", "官颁潮历所载比实际晚", "官颁潮历上写的比实际晚"])
def test_the_table_is_called_what_the_author_calls_it(what):
    entry, _notes, _asked = _settle(_project(planning=FIXED), {**TABLE, "daily": [TIDE, {**GAP, "what": what}]})
    assert "官颁潮历比实际晚：五月初三是一刻" in entry["content"] and "账面" not in entry["content"]


def test_the_table_reaches_back_to_the_first_day_of_the_book():
    """The distance began on 六月三十, and the fifteen chapters before it, all about that distance, had no figure."""
    line = daily_line({**GAP, "day": "六月三十", "value": "三刻"})[0]
    entry = {"source": SOURCE, "content": f"{daily_line(TIDE)[0]}；{line}；{daily_line({'kind': '数目', 'what': '存粮', 'day': '六月三十', 'value': '九石', 'day2': '八月十八', 'value2': '一石'})[0]}"}
    project = _project(world_entries=[entry], planning=FIXED)
    assert "官历比实际晚：一刻" in scales_today(project, "五月初十") and "存粮" not in scales_today(project, "五月初十"), "how much was there before nobody knows"
    assert "五月初三　" not in render_scales(project, days=True)
    for planning in (
        {"volumes": [{"time_span": "定波七年五月初三至六月三十"}], "fixed_dates": FIXED["fixed_dates"]},
        {"volumes": [], "fixed_dates": [{"date": "定波四年八月十七", "event": "旧事"}, {"date": "五月初三", "event": "故事开始"}, *FIXED["fixed_dates"]]},
    ):
        assert "\n五月初三　" in render_scales({**project, "planning": planning}, days=True), "what happened years ago is no beginning"


@pytest.mark.parametrize(("value", "value2", "said"), [
    ("半刻", "一时辰三刻", "五月初三是一刻，一天天变到八月十八的十一刻"), ("半个时辰", "一个半时辰", "五月初三是四刻，一天天变到八月十八的十二刻"),
    ("三石", "十一刻", ""),
])
def test_an_hour_and_a_quarter_are_one_kind_of_number(value, value2, said):
    assert daily_line({**GAP, "value": value, "value2": value2})[0].endswith(said)


NIGHTS = "白天敲鼓：涨潮三通，落潮两通。夜里不敲鼓，改挂灯：涨潮挂红灯，落潮挂白灯。"


@pytest.mark.parametrize(("what", "author", "times"), [
    ("涨潮", NIGHTS, 2), ("涨潮时刻", NIGHTS, 2), ("涨潮", "白天敲鼓：涨潮三通。", 1), ("开城门", f"{NIGHTS}白天开城门，夜里落锁。", 1), ("潮头", NIGHTS, 1),
])
def test_what_comes_by_day_and_by_night_comes_twice(what, author, times):
    """The water came once a day, and every night at the lamp of the tower was without an hour."""
    told = by_night_too(daily_line({**TIDE, "what": what, "times": "1"})[0], author)
    assert len(hours_on(told, "八月十八")[0][1]) == times and by_night_too(told, author) == told


def test_a_table_written_without_the_nights_gets_them():
    entry, _notes, _asked = _settle(_project(planning=FIXED, production_spec=SPEC + NIGHTS), {**TABLE, "daily": [{**TIDE, "what": "涨潮", "times": ""}, GAP]})
    assert "每天往后推三刻，一昼夜两回" in entry["content"]
    older = _project(production_spec=SPEC + NIGHTS, world_entries=[{"title": "别的"}, {**entry, "content": entry["content"].replace("，一昼夜两回", "")}])
    assert with_nights(older)["world_entries"] == [{"title": "别的"}, entry] and with_nights(with_nights(older)) == with_nights(older)
    assert "一昼夜" not in older["world_entries"][1]["content"] and with_nights({"world_entries": []}) == {"world_entries": []}


def test_a_table_without_the_hour_says_that_it_is_missing():
    _entry, notes, _asked = _settle(_project(planning=FIXED), {**TABLE, "daily": [GAP]})
    assert any("没有写真正的时刻每天几时来" in note for note in notes)


def test_a_distance_without_an_hour_is_asked_about():
    entry, _notes, _asked = _settle(_project(planning=FIXED), {**TABLE, "daily": [GAP]}, {**TABLE, "daily": [GAP, TIDE]})
    assert "大潮潮头：八月十八在午时初刻" in entry["content"]


def test_an_empty_list_of_moving_figures_is_asked_for_once_more():
    """Two clocks that do not agree and not a word about either: every chapter made its own hour of the tide."""
    refused: list[str] = []
    empty = {**TABLE, "daily": []}

    async def completion(_settings, _messages, *, validate, **_options):
        for _try in range(2):
            try:
                validate(empty)
                return empty, []
            except ValueError as exc:
                refused.append(str(exc))
        raise AssertionError("asked for twice")

    entry, _notes = asyncio.run(settle_scales(_project(planning=FIXED), completion))
    assert len(refused) == 1 and "未时三刻，和比它早一个多时辰的那一个" in refused[0] and "到八月十八怎么变" in refused[0]
    assert "一炷线香：烧两刻" in entry["content"], "a book in which nothing moves may say so"
    asyncio.run(settle_scales(_project(production_spec="宋九欠赌坊四十贯。"), completion))
    assert len(refused) == 1, "no two clocks, no question"


def test_a_day_has_as_many_quarters_as_its_hours():
    entry, _notes, _asked = _settle(_project(), {"scales": [*TABLE["scales"], {"what": "一昼夜", "is": "一百刻"}]})
    assert "一昼夜：九十六刻" in entry["content"]


def test_a_debt_is_set_beside_what_a_days_work_brings():
    """Forty strings of cash in fifty-seven days, out of wages of eighty coins, and no plan had asked where it came from."""
    table = {"scales": [*TABLE["scales"][:2], {"what": "一贯", "is": "合一千文"}, {"what": "短工做工一天", "is": "八十文"}, {"what": "书手月钱", "is": "两贯"}]}
    fixed = {"volumes": [], "fixed_dates": [{"date": "定波七年五月初三", "event": "故事开始"}, *FIXED["fixed_dates"]]}
    entry, _notes, _asked = _settle(_project(planning=fixed), table)
    project = {**_project(planning=fixed), "world_entries": [entry]}
    line = "四十贯：照“短工做工一天：八十文”算，要做 500 天工；从定波七年五月初三到六月三十只有 57 天，光靠工钱凑不齐"
    [told] = work_sums(project, entry["content"])
    assert told.startswith(line) and "到期没有还清" in told and told in author_block(project, SPEC)
    assert "天工" not in render_lore(project, "线香", 0, 2000), "only whoever plans has to find the money"


@pytest.mark.parametrize(("table", "spec", "said"), [
    ("短工一天：六十文；一贯：一千文；一两银子：两贯", "他欠了钱庄三百两银子。", "要做 10000 天工"),
    ("店员月薪：四千五百元", "父亲留下三十万元的债。", "要做 2000 天工"),
    ("钱与工钱：一贯合一千文，民夫日工八十文，普通人家一月用两贯", "他欠赌坊四十贯。", "照“民夫日工八十文”算，要做 500 天工"),
    ("一贯：一千文；书手月俸：一贯二百文；普通人家一月用：两贯", "他欠赌坊四十贯。", "要做 1000 天工"),
    ("短工一天：八十文；一贯：一千文", "他欠店家一百文。", ""),
    ("短工一天：八十文", "他欠赌坊四十贯。", ""),
    ("一炷香：两刻", "他欠赌坊四十贯。", ""),
    ("短工一天：八十文；一贯：一千文", "他有四十贯家底。", ""),
])
def test_only_a_large_debt_whose_coins_are_known_is_counted(table, spec, said):
    lines = work_sums({"production_spec": spec}, table)
    assert said in lines[0] if said else lines == []


def test_a_scene_about_what_moves_with_the_days_is_told_its_hour():
    entry = {"source": SOURCE, "content": f"{daily_line(TIDE)[0]}；{daily_line(GAP)[0]}；{daily_line(ROUND)[0]}"}
    project = _project(world_entries=[entry], chapters=[{"id": "c1", "story_date": "定波七年八月十四"}])
    scene = {"when": "八月十四傍晚至夜", "place": "堤上", "want": "看大潮的潮头几时到", "obstacle": "守堤的赶人", "choice": "留下", "outcome": "记下时刻"}
    note = hour_note(project, 0, scene)
    assert "“大潮潮头”在辰时正刻（早上）、戌时正刻（天黑以后）" in note and "中间等了多久" in note
    assert "在午时初刻（中午）、子时初刻（半夜）" in hour_note(project, 0, {**scene, "when": "定波七年八月十八"}), "a scene on a day of its own"
    assert hour_note(project, 0, {**scene, "want": "找人借钱"}) == "" == hour_note(_project(), 0, scene)


@pytest.mark.parametrize("when, meets", [
    ("八月十四傍晚", True), ("八月十四天黑以后", True), ("八月十四戌时三刻", True), ("八月十四清早", True), ("八月十四", True), ("", True),
    ("八月十四正午", False), ("八月十四午后", False), ("八月十四未时三刻", False), ("八月十四半夜", False),
])
def test_a_scene_laid_out_around_what_does_not_come_at_that_hour_is_named(when, meets):
    """入夜后，守住这一回涨潮的线香: the tide had come in the afternoon, and the stick had to burn from then until the lamps were lit."""
    entry = {"source": SOURCE, "content": daily_line(TIDE)[0]}
    project = _project(world_entries=[entry], chapters=[{"id": "c1", "story_date": "定波七年八月十四"}])
    watch = {"when": when, "place": "堤上", "want": "等大潮的潮头", "obstacle": "守堤的赶人", "choice": "留下", "outcome": "记下时刻"}
    talk = {**watch, "when": "八月十四正午", "want": "找人借钱", "outcome": "借到了"}
    notes = missed_hours(project, 0, {"scenes": [talk, watch]})
    assert (notes == []) is meets
    if not meets:
        assert len(notes) == 1 and notes[0].startswith(f"第2场写在“{when}”") and "辰时正刻（早上）、戌时正刻（天黑以后）" in notes[0]
    assert missed_hours(_project(), 0, {"scenes": [watch]}) == [] == missed_hours(project, 0, {})


def test_two_lines_of_the_table_must_agree_with_each_other():
    lines = [daily_line(TIDE)[0], daily_line({**GAP, "value2": "9刻"})[0]]
    assert "差的是十一刻" in next(iter(against_author(lines, clock_shifts(SPEC)).values()))
    assert against_author([lines[0], daily_line(GAP)[0]], clock_shifts(SPEC)) == {}


@pytest.mark.parametrize("answer", [
    {"scales": TABLE["scales"][:2]}, {"scales": [{"what": f"第{n}样", "is": "看情况"} for n in range(5)]}, {"scales": "没有"},
])
def test_without_a_usable_table_the_book_goes_on(answer):
    entry, notes, _asked = _settle(_project(), answer)
    assert entry is None and "继续" in notes[0]


def test_a_book_that_needs_none_says_so():
    entry, notes, _asked = _settle(_project(production_spec="两个人在同一间办公室里相爱。"), {"scales": []})
    assert entry is None and "用不上" in notes[0]


def test_a_book_in_progress_keeps_what_it_has_said():
    route = {"number": 3, "goal": "每夜烧完一炷香记一道刻痕，三夜三道", "must_keep": ["四十贯"]}
    planned = _project(planning={"volumes": [{"beats": [{"number": 2, "event": "潮每日往后推三刻"}], "chapters": [route]}]})
    assert _said(planned).splitlines() == ["- 第2章：潮每日往后推三刻", "- 第3章：每夜烧完一炷香记一道刻痕，三夜三道"]
    written = {**planned, "chapters": [{"content": "他点上香。一炷香烧完，正好两刻。他欠四十贯。"}]}
    assert _said(written) == "- 第1章：一炷香烧完，正好两刻", "the text goes before the plan"
