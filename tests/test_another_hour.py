"""What the chapter is there for stays, and its scene moves to an hour at which the setting has it."""
from __future__ import annotations

import asyncio
import json
from copy import deepcopy

import pytest

from app.planning.another_hour import HOUR_SCHEMA, HOUR_SYSTEM, against_the_hour, elsewhen, out_of_hours, settled_hours, ways
from app.planning.plan_facts import PLAN_FACTS_SYSTEM, check_plan_facts, plan_facts_events

RULE = "白天渡口摇铃：开船三响，靠岸一响。入夜不摇铃，改点风灯：开船点绿灯，靠岸点黄灯。"


@pytest.mark.parametrize(("line", "when", "late"), [
    ("船头那盏黄灯还亮着", "同日近午", True),
    ("船头那盏黄灯还亮着", "九月初三亥时", False),
    ("船头那盏黄灯还亮着", "九月初三寅时，天还黑着", False),  # what begins at dusk lasts until morning
    ("船头那盏黄灯还亮着", "九月初三", False),  # nobody knows at what hour that is
    ("老周摇铃三响", "近午", False),
    ("老周摇铃三响", "亥时", False),  # both halves speak of the bell: that is for whoever reads the two
    ("老周把船靠了岸", "近午", False),
])
def test_a_rule_has_a_thing_at_its_own_time_of_the_day(line, when, late):
    assert out_of_hours(RULE, line, when) is late
    assert not out_of_hours("渡口的船夜里也能开。她有夜盲。", "她提着黄灯上船", when)


@pytest.mark.parametrize(("rule", "line", "when", "late"), [
    ("天黑以前要回城。", "他赶回城门", "上午", False),
    ("天亮以后鬼市就散。", "鬼市散了", "正午", False),
    ("子时鬼市才开。", "鬼市开了张", "正午", True),
    ("酉时起宵禁，街上不许走人。", "巡兵拿宵禁拦他", "上午", True),
    ("酉时起宵禁，街上不许走人。", "巡兵拿宵禁拦他", "后半夜", False),
])
def test_how_long_a_rule_holds(rule, line, when, late):
    assert out_of_hours(rule, line, when) is late


PLAN = {
    "goal": "小满送老周上船，看他把灯点起来", "conflict": "船家催着开船", "turning_point": "老周把风灯交给小满", "ending_hook": "船走远了，渡口那盏黄灯还亮着",
    "time_location": "九月初三清早至近午，渡口", "opening_beat": "天刚亮，小满就等在渡口",
    "scenes": [
        {"when": "九月初三清早", "place": "渡口", "want": "小满想再留老周一天", "obstacle": "船家催他", "choice": "小满把话咽了回去", "outcome": "老周上了船"},
        {"when": "同日近午", "place": "渡口", "want": "老周想把灯交给小满", "obstacle": "船家解了缆", "choice": "老周把风灯递过船舷", "outcome": "小满把黄灯挂上了木桩"},
    ],
    "must_keep": [], "hard_facts": [], "must_avoid": [], "knowledge_limits": [],
}
GONE = {"conflicts": [
    {"code": "ending_hook", "quote": "渡口那盏黄灯还亮着", "fact": RULE, "rewrite": "船走远了，渡口那盏黄灯挂着，没有点"},
    {"code": "scene2.outcome", "quote": "小满把黄灯挂上了木桩", "fact": RULE, "rewrite": "小满在木桩边摇了一响铃"},
], "figures": []}
MOVED = {"only": "", "scenes": [{"scene": 1, "when": "九月初三傍晚"}, {"scene": 2, "when": "同日入夜"}], "lines": [
    {"code": "time_location", "text": "九月初三傍晚至入夜，渡口"}, {"code": "opening_beat", "text": "天快黑了，小满就等在渡口"},
    {"code": "goal", "text": "小满没有来"}, {"code": "scene1.when", "text": "九月初四"}, {"code": "nothing", "text": "没有这一行"},
]}


def _book(title: str = "", rule: str = RULE) -> dict:
    return {
        "chapters": [{"id": str(number), "title": title if number == 3 else "", "content": page, "story_date": f"九月初{number}"} for number, page in enumerate(("雨下了一夜。", "雨停了，渡口积了半尺水。", ""), start=1)],
        "memory": {}, "characters": [], "settings": {}, "production_spec": "", "world_entries": [{"id": "w1", "title": "渡口", "content": rule, "constant": True, "enabled": True}],
    }


def _check(answers: list[dict], *, wish: str = "", plan: dict | None = None, project: dict | None = None) -> tuple[dict, list[str]]:
    asked, left = [], [deepcopy(answer) for answer in answers]

    async def completion(_settings, messages, validate=None, **_more):
        asked.append("\n".join(message["content"] for message in messages))
        answer = left.pop(0) if left else {"conflicts": [], "figures": []}
        if validate:
            try:
                validate(answer)
            except ValueError as fault:
                asked.append(str(fault))
                answer = left.pop(0)
                validate(answer)
        return answer, []

    return asyncio.run(check_plan_facts(project or _book(), 2, deepcopy(plan or PLAN), completion, wish=wish)), asked


def test_the_lamp_stays_and_the_scene_goes_into_the_night():
    plan, asked = _check([GONE, MOVED])
    assert [scene["when"] for scene in plan["scenes"]] == ["九月初三傍晚", "同日入夜"]
    assert plan["ending_hook"] == PLAN["ending_hook"] and plan["scenes"][1]["outcome"] == "小满把黄灯挂上了木桩" and plan["goal"] == PLAN["goal"]
    assert plan["time_location"] == "九月初三傍晚至入夜，渡口" and plan["opening_beat"] == "天快黑了，小满就等在渡口"
    assert len(asked) == 3 and asked[1].startswith(HOUR_SYSTEM) and RULE in asked[1] and "这一章的日子：九月初3" in asked[1]
    assert asked[2].startswith(PLAN_FACTS_SYSTEM) and "[scene2.when] 第2场时候：同日入夜" in asked[2], "what was right at noon need not be right at night"
    changed = [item["label"] for item in plan["review"]["facts"]]
    assert sorted(changed) == sorted(["第1场时候", "第2场时候", "时间地点", "开场"])
    assert any("改正" in said and "第1场时候" in said for said, _level in plan_facts_events(plan["review"], 3))


def test_it_is_asked_once_and_what_else_was_found_is_put_right_all_the_same():
    other = {"code": "scene1.want", "quote": "小满想再留老周一天", "fact": "雨停了，渡口积了半尺水", "rewrite": "雨停了，小满想再留老周一天"}
    plan, asked = _check([{**GONE, "conflicts": [*GONE["conflicts"], other]}, MOVED, GONE])
    assert len(asked) == 3 and plan["scenes"][0]["want"] == "雨停了，小满想再留老周一天"
    assert plan["ending_hook"] == "船走远了，渡口那盏黄灯挂着，没有点", "the second reading has the last word"
    assert plan["review"]["facts"][0]["label"] == "第1场想要"


@pytest.mark.parametrize(("answer", "fault"), [
    ({**MOVED, "scenes": MOVED["scenes"][:1]}, "少了第 2 场"),
    ({**MOVED, "scenes": [{"scene": 1, "when": "九月初三清早"}, {"scene": 2, "when": "同日近午"}]}, "没有一场的时候改了"),
    ({**MOVED, "scenes": [{"scene": 1, "when": "九月初三清早"}, {"scene": 2, "when": "次日入夜"}]}, "换了日子"),
    ({**MOVED, "scenes": [{"scene": 1, "when": "九月初四傍晚"}, {"scene": 2, "when": "同日入夜"}]}, "换了日子"),
    ({**MOVED, "scenes": [{"scene": 1, "when": "九月初三傍晚"}, {"scene": 2, "when": "同日下午"}]}, "那件事这时候还是没有"),
    ({**MOVED, "scenes": [{"scene": 1, "when": "九月初三傍晚"}, {"scene": 2, "when": "船家解缆的时候"}]}, "看不出是一天里的什么时候"),
])
def test_another_hour_has_to_be_one_at_which_it_is_there(answer, fault):
    plan, asked = _check([GONE, answer, MOVED])
    assert fault in asked[2] and [scene["when"] for scene in plan["scenes"]] == ["九月初三傍晚", "同日入夜"]


def test_who_says_it_cannot_be_moved_shows_the_line_that_forbids_it():
    forbids = _book(rule=f"{RULE}天黑以后渡口不开船。")
    stuck = {"only": "天黑以后渡口不开船", "scenes": [], "lines": []}
    plan, asked = _check([GONE, stuck], project=forbids)
    assert len(asked) == 2 and plan["ending_hook"] == "船走远了，渡口那盏黄灯挂着，没有点" and plan["scenes"][1]["when"] == "同日近午"
    for excuse in ("天黑以后渡口不开船", "", "老周眼睛不好，只能白天上船"):
        plan, asked = _check([GONE, {**stuck, "only": excuse}, MOVED])
        assert "设定里没有哪一句写着" in asked[2] and plan["ending_hook"] == PLAN["ending_hook"], "nothing in the setting says so"
    never, asked = _check([GONE, {**MOVED, "scenes": MOVED["scenes"][:1]}, {**MOVED, "scenes": MOVED["scenes"][:1]}])
    assert never["ending_hook"] == "船走远了，渡口那盏黄灯挂着，没有点" and len(asked) == 3, "without an answer it is put right as before"


def test_the_whole_chapter_goes_and_the_program_says_where():
    item = {"code": "ending_hook", "label": "章末结果", "before": PLAN["ending_hook"], "after": "灯灭了", "fact": RULE, "rule": RULE, "quote": ""}
    assert ways(PLAN, [item]) == "- 往前挪：第 2 场落在寅时六刻前后（天亮以前），前面几场跟着一起提前\n- 往后挪：第 2 场落在戌时两刻前后（天黑以后），前面几场跟着一起推后"
    fair = {**item, "rule": "正午集市才开，黄灯那时候卖。"}
    night = {"scenes": [{"when": "九月初三夜里"}]}
    assert ways(night, [fair]) == "- 往前挪：第 1 场落在午时六刻前后（中午）"
    _plan, asked = _check([GONE, {**MOVED, "scenes": [{"scene": 1, "when": "九月初三清早"}, {"scene": 2, "when": "同日入夜"}]}, MOVED])
    assert "【挪法】\n- 往前挪：第 2 场落在" in asked[1] and "中间空了大半天" in asked[2], "nobody waits at the ferry from morning till night"


def _agreed(text: str = "老周明日一早上船，小满去送") -> dict:
    book = _book()
    book["memory"] = {"facts": [{"id": "f1", "text": text, "valid_from_chapter": 2, "active": True}]}
    return book


def test_what_was_settled_for_this_day_keeps_its_hour():
    """He was to be sent off early the next morning, and the guards stood about with him until it was dark."""
    assert [clause for _stretch, clause in settled_hours(_agreed(), 2, PLAN)] == ["老周明日一早上船"]
    for other in ("老周一早上了船", "老周明日上船", "明日一早衙门开印"):  # today, at no hour, about something else
        assert settled_hours(_agreed(other), 2, PLAN) == []
    dawn = {**MOVED, "scenes": [{"scene": 1, "when": "九月初三寅时初，天还黑着"}, {"scene": 2, "when": "九月初三寅时末，天还没亮"}], "lines": []}
    plan, asked = _check([GONE, MOVED, dawn], project=_agreed())
    assert "往前挪：第 2 场落在寅时六刻" in asked[1] and "往后挪" not in asked[1] and "前面说定的：“老周明日一早上船”" in asked[1]
    assert "只能照【挪法】往前挪" in asked[2] and plan["scenes"][1]["when"] == "九月初三寅时末，天还没亮" and plan["ending_hook"] == PLAN["ending_hook"]


def test_half_of_a_rule_is_read_with_the_other_half():
    half = {"conflicts": [{**item, "fact": "白天渡口摇铃：开船三响，靠岸一响。"} for item in GONE["conflicts"]], "figures": []}
    plan, asked = _check([half, MOVED])
    assert "入夜不摇铃，改点风灯" in asked[1] and plan["ending_hook"] == PLAN["ending_hook"]


def test_a_scene_the_check_has_moved_by_itself_takes_the_others_along():
    alone = {"conflicts": [{"code": "scene2.when", "quote": "同日近午", "fact": RULE, "rewrite": "同日亥时"}], "figures": []}
    plan, asked = _check([alone, MOVED])
    assert len(asked) == 3 and [scene["when"] for scene in plan["scenes"]] == ["九月初三傍晚", "同日入夜"]
    both = {"conflicts": [*alone["conflicts"], {"code": "scene1.when", "quote": "九月初三清早", "fact": RULE, "rewrite": "九月初三酉时"}], "figures": []}
    plan, asked = _check([both])
    assert len(asked) == 1 and [scene["when"] for scene in plan["scenes"]] == ["九月初三酉时", "同日亥时"], "they still follow on each other"


def test_the_second_look_puts_no_scene_back():
    back = {"conflicts": [{"code": "scene1.when", "quote": "九月初三傍晚", "fact": RULE, "rewrite": "九月初三清早"}], "figures": []}
    plan, asked = _check([GONE, MOVED, back])
    assert len(asked) == 3 and [scene["when"] for scene in plan["scenes"]] == ["九月初三傍晚", "同日入夜"]


def test_no_earlier_than_the_chapter_before_leaves_off():
    """Two chapters on one day, and the first ends in the morning: there is only the evening left."""
    book = _book()
    book["chapters"][1].update(story_date="九月初三", plan={"scenes": [{"when": "九月初三清早"}, {"when": "同日巳时"}]})
    dawn = {**MOVED, "scenes": [{"scene": 1, "when": "九月初三丑时"}, {"scene": 2, "when": "九月初三寅时"}]}
    plan, asked = _check([GONE, dawn, MOVED], project=book)
    assert "往前挪" not in asked[1] and "往后挪：第 2 场落在戌时两刻" in asked[1]
    assert "比上一章停下来的巳时正刻还早" in asked[2] and plan["scenes"][1]["when"] == "同日入夜"


def test_the_program_sees_it_when_the_reader_of_the_plan_does_not():
    lore = f"【渡口】{RULE}"
    note, = elsewhen(PLAN, lore)
    assert note.startswith("第2场排在“同日近午”，写着“风灯、黄灯”；照设定，这个时候没有：“白天渡口摇铃") and "只是说起它、约定往后的，不用管" in note
    _plan, asked = _check([{"conflicts": [], "figures": []}])
    assert note in asked[0]
    night = {**PLAN, "scenes": [{**scene, "when": "九月初三亥时"} for scene in PLAN["scenes"]]}
    assert elsewhen(night, lore) == [] == elsewhen(PLAN, "【尺度（全书照此换算）】黄灯：子时点") == elsewhen(PLAN, "【老周】撑船的，提一盏黄灯。")


def test_what_only_the_planner_put_there_gives_way():
    plan, asked = _check([{**GONE, "conflicts": GONE["conflicts"][1:]}])
    assert len(asked) == 1 and plan["scenes"][1]["outcome"] == "小满在木桩边摇了一响铃" and plan["scenes"][1]["when"] == "同日近午"
    named, asked = _check([{**GONE, "conflicts": GONE["conflicts"][1:]}, MOVED], wish="小满要把那盏黄灯挂上木桩")
    assert len(asked) == 3 and named["scenes"][1]["outcome"] == "小满把黄灯挂上了木桩" and named["review"]["facts_wished"] == []


def test_an_hour_the_author_has_named_stays():
    plan, asked = _check([GONE], wish="近午开船，走以前把黄灯挂上木桩")
    assert len(asked) == 1 and plan["scenes"] == PLAN["scenes"] and plan["ending_hook"] == PLAN["ending_hook"]
    assert [item["label"] for item in plan["review"]["facts_wished"]] == ["章末结果", "第2场结果"]


def test_a_line_that_got_the_right_hour_by_itself_is_a_correction_like_any_other():
    conflicts = [{"code": "ending_hook", "label": "章末结果", "before": "酉时，黄灯亮了", "after": "亥时，黄灯亮了", "fact": RULE, "quote": "酉时"}]
    assert against_the_hour({"scenes": [{"when": "近午"}]}, conflicts, RULE) == []
    assert against_the_hour({"scenes": [{"when": "近午"}]}, [{**conflicts[0], "after": "酉时，铃响了"}], RULE)
    assert against_the_hour({"scenes": [{"when": "近午"}]}, [{**conflicts[0], "after": "酉时，铃响了"}], "第1章：黄灯亮了") == [], "what has happened is no rule"


def test_what_the_chapter_is_named_for_is_not_taken_out():
    project = _book("黄灯挂在第七根木桩", rule="渡口第七根木桩顶上有一只铁钩，灯都挂在铁钩上。")
    plan = {**deepcopy(PLAN), "ending_hook": "船走远了，黄灯挂在第七根木桩上"}
    fact = "渡口第七根木桩顶上有一只铁钩，灯都挂在铁钩上"
    answer = {"conflicts": [
        {"code": "ending_hook", "quote": "黄灯挂在第七根木桩上", "fact": fact, "rewrite": "船走远了，黄灯在顶上那只铁钩上"},
        {"code": "scene2.outcome", "quote": "小满把黄灯挂上了木桩", "fact": fact, "rewrite": "小满把黄灯挂上了铁钩"},
        {"code": "scene1.want", "quote": "小满想再留老周一天", "fact": "雨停了，渡口积了半尺水", "rewrite": "雨停了，小满想再留老周一天"},
    ], "figures": []}
    checked, _asked = _check([answer], plan=plan, project=project)
    assert checked["ending_hook"] == plan["ending_hook"] and checked["scenes"][1]["outcome"] == "小满把黄灯挂上了木桩", "the other line was changed for the same reason"
    assert [item["label"] for item in checked["review"]["facts_title"]] == ["章末结果", "第2场结果"] and checked["scenes"][0]["want"].startswith("雨停了")
    assert any("标题里写的东西改没" in said and level == "warning" for said, level in plan_facts_events(checked["review"], 3))
    answer["conflicts"][0]["rewrite"] = "船走远了，小满站住脚，黄灯还挂在第七根木桩的钩子上"
    answer["conflicts"][1]["rewrite"] = "小满把黄灯挂上了木桩顶上的钩子"
    checked, _asked = _check([answer], plan=plan, project=project)
    assert checked["ending_hook"].endswith("钩子上") and checked["review"]["facts_title"] == []


def test_the_question_names_nothing_of_the_books_it_was_found_in():
    assert not any(word in HOUR_SYSTEM + json.dumps(HOUR_SCHEMA, ensure_ascii=False) for word in "灯潮鼓塔台绳夜")
