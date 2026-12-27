"""Two drafts are weighed scene by scene, and the day the book runs towards has a scene with room for it."""
from __future__ import annotations

import asyncio

import pytest

from app.planning.awaited import awaited, awaited_note
from app.planning.reader_tasks import scene_lengths
from app.planning.scenes import normalize_scenes
from app.writing import scene_choice
from app.writing.candidate_selection import select_best_candidate
from app.writing.scene_choice import SCENE_PAIR_SYSTEM, compare_scenes, openings_of, split_scenes, what_matters

LIGHT = "塘外的水到了。水头不高，撞在石脚上闷响一声，香案翻倒。\n\n水打了个旋，往下退。"
HEAVY = "塘外水头到了。不是漫上来的，是压上来的，撞在塘墙上，白沫溅过祭台石脚。\n\n锣还在响。塘面上除了水，没人。"
QUIET = "监工拿木尺在塘脚敲了三下，第三下哑了半拍。\n\n“右手。”他把尺尖点过来。"


def book(first_word: int = 3, last: int = 12) -> dict:
    chapters = [
        {"id": f"c{number}", "title": "", "content": "官历上八月十八写着未时三刻。" if number == first_word else "天阴着。", "story_date": f"定波七年八月初{'一二三四五六七八九'[number % 9]}"}
        for number in range(1, last)
    ]
    chapters.append({"id": f"c{last}", "title": "", "content": "", "story_date": "定波七年八月十八"})
    return {
        "planning": {"fixed_dates": [{"date": "定波七年五月初三", "event": "故事开始"}, {"date": "八月十八", "event": "大潮与祭潮大典"}]},
        "chapters": chapters, "characters": [], "memory": {},
    }


def the_plan() -> dict:
    return {
        "scenes": [
            {"when": "定波七年八月十七天没亮", "place": "工地", "want": "夯土", "obstacle": "监工不放人", "choice": "认最重的一段", "outcome": "夯完三遍", "by": "接缝无夯窝", "size": "普通"},
            {"when": "定波七年八月十八午时前", "place": "祭台前", "want": "撤人", "obstacle": "知府信官历", "choice": "插香报时", "outcome": "知府命敲锣撤人", "by": "水痕漫过石脚", "size": "重头戏"},
            {"when": "午时初刻", "place": "祭台前", "want": "等潮", "obstacle": "祭器没撤完", "choice": "当场认下", "outcome": "大潮午时初刻到，只冲走祭器", "by": "潮头漫过祭台", "size": "普通"},
        ],
        "turning_point": "知府低头看见水痕，才合上官历。", "ending_hook": "他把左手按在湿沙上。",
        "thread_actions": ["大潮何时到？：payoff + 八月十八大潮午时初刻到，只冲走祭器。", "赌债：advance + 照挂"],
    }


def test_the_day_everybody_waits_for_is_found_in_its_scene():
    day = awaited(book(), 11, the_plan())
    assert day == {"scene": 3, "since": 3, "date": "八月十八", "event": "大潮与祭潮大典", "deed": "八月十八大潮午时初刻到，只冲走祭器。"}
    note = awaited_note(day, 3)
    assert "从第 3 章起" in note and "只冲走祭器。这一下要写足" in note
    assert not awaited_note(day, 2) and not awaited_note({}, 3)


@pytest.mark.parametrize(("project", "index", "plan"), [
    (book(first_word=9), 11, the_plan()),  # the reader has only just heard of it
    (book(first_word=0), 11, the_plan()),  # nobody has spoken of it
    (book(), 5, the_plan() | {"scenes": [dict(scene, when="定波七年八月初六") for scene in the_plan()["scenes"]]}),  # another day
    (book(), 11, {}),
])
def test_other_days_and_a_day_nobody_has_waited_for_are_left_alone(project, index, plan):
    assert awaited(project, index, plan) == {}


def test_a_later_date_with_the_same_beginning_is_another_day():
    project = book()
    project["planning"]["fixed_dates"] = [{"date": "八月十", "event": "大潮与祭潮大典"}]
    assert awaited(project, 11, the_plan()) == {}


def test_the_scene_of_that_day_gets_more_room_than_an_ordinary_one():
    project, plan = book(), the_plan()
    chapter = {**project["chapters"][11], "plan": plan}
    first, talk, tide = scene_lengths(project, 11, chapter, normalize_scenes(plan["scenes"]), 2600)
    assert first < tide < talk


def test_what_is_weighed_in_each_scene():
    rows = what_matters(book(), 11, the_plan())
    assert [row["weight"] for row in rows] == [1, 3, 3]
    assert rows[0]["moment"] == "夯完三遍" and rows[1]["moment"] == "知府低头看见水痕，才合上官历。"
    assert rows[2]["moment"] == "八月十八（大潮与祭潮大典）来的那一下：八月十八大潮午时初刻到，只冲走祭器；他把左手按在湿沙上。"
    plan = the_plan()
    plan["scenes"][0]["size"] = "过场"
    assert [row["weight"] for row in what_matters({**book(), "planning": {}}, 11, plan)] == [0.5, 3, 2]


def test_a_draft_is_cut_where_its_scenes_begin():
    scenes = [QUIET, "天亮前他到祭台前。\n\n“石脚谁夯的？”知府问。\n\n“潮房宋九。”", HEAVY]
    begun = [openings_of(scene) for scene in scenes]
    corrected = "\n\n".join(scenes).replace("天亮前他到祭台前。", "十八天亮前他到祭台前。").replace("白沫溅过祭台石脚", "白沫溅过石脚")
    parts = split_scenes(corrected, begun)
    assert len(parts) == 3 and parts[1].startswith("十八天亮前") and parts[2].startswith("塘外水头到了")
    assert "\n\n".join(parts) == corrected
    assert split_scenes(QUIET, begun) == [] and split_scenes(corrected, []) == []


def judge(choose, seen=None):
    async def completion(_settings, messages, *, validate, **_options):
        first, second = messages[1]["content"].split("【A】\n")[1].split("\n\n【B】\n")
        answer = choose(first, second)
        validate(answer)
        if seen is not None:
            seen.append(messages[1]["content"])
        return answer, []
    return completion


def heavier(first: str, second: str) -> dict:
    line = {text: text.split("。")[1][:20] for text in (first, second)}
    return {
        "best": {"A": line[first], "B": line[second]}, "weak": {"A": line[first], "B": line[second]}, "why": "A 看得见",
        "winner": "A" if "没人" in first else "B", "by": 3,
    }


MATTERS = [{"beat": "夯土", "moment": "夯完三遍", "weight": 1}, {"beat": "等潮", "moment": "大潮来的那一下", "weight": 3}]


def test_only_what_both_orders_agree_on_is_added_up_by_weight():
    seen: list[str] = []
    found = asyncio.run(compare_scenes([LIGHT, LIGHT], [LIGHT, HEAVY], MATTERS, {}, judge(heavier, seen), names=("第1份", "第2份")))
    assert found["winner"] == "right" and not found["errors"]
    # The first scene is the same in both: one vote for each is no vote for either.
    assert [vote["points"] for vote in found["votes"]] == [0, 0, -9, -9] and found["points"] == -18
    assert "【这一场最要紧的那一下】\n大潮来的那一下" in seen[2]
    assert found["votes"][2]["best"]["第2份"] in HEAVY


def test_a_judge_who_always_takes_the_one_on_top_settles_nothing():
    first = judge(lambda one, other: {**heavier(one, other), "winner": "A", "by": 2})
    assert asyncio.run(compare_scenes([LIGHT, LIGHT], [LIGHT, HEAVY], MATTERS, {}, first))["winner"] == "tie"


def test_two_votes_that_cancel_leave_no_remainder():
    """2 for one of them and 1 for the other settled whole chapters: whichever stood on top got a little more."""
    turns = iter((2, 1, 1, 2))
    first = judge(lambda one, other: {**heavier(one, other), "winner": "A", "by": next(turns)})
    found = asyncio.run(compare_scenes([LIGHT, LIGHT], [LIGHT, HEAVY], MATTERS, {}, first))
    assert found["winner"] == "tie" and found["points"] == 0 and len(found["votes"]) == 4


def test_a_scene_heard_from_one_side_only_does_not_count():
    calls = iter(range(4))

    def half(one: str, other: str) -> dict:
        answer = heavier(one, other)
        return {**answer, "weak": {"A": "这句话哪一份里都没有写过", "B": answer["weak"]["B"]}} if next(calls) == 2 else answer

    found = asyncio.run(compare_scenes([LIGHT, LIGHT], [LIGHT, HEAVY], MATTERS, {}, judge(half)))
    assert found["points"] == 0 and len(found["errors"]) == 1 and found["winner"] == "tie"


def test_the_weakest_sentence_may_be_a_very_short_one():
    drafts = [LIGHT + "他没答。", LIGHT + "“嗯。”"]
    short = judge(lambda one, other: {
        **heavier(one, other), "weak": {"A": "他没答。" if "他没答。" in one else "“嗯。”", "B": "“嗯。”" if "“嗯。”" in other else "他没答。"},
    })
    assert not asyncio.run(compare_scenes(drafts[:1], drafts[1:], MATTERS[:1], {}, short))["errors"]


def test_a_quotation_that_stands_nowhere_is_refused():
    made_up = judge(lambda one, other: {**heavier(one, other), "best": {"A": "潮水像千军万马一样涌来", "B": heavier(one, other)["best"]["B"]}})
    found = asyncio.run(compare_scenes([LIGHT, LIGHT], [LIGHT, HEAVY], MATTERS, {}, made_up))
    assert found["winner"] == "" and "找不到" in found["errors"][0]


def test_the_better_scenes_win_against_the_right_length():
    drafts = ["\n\n".join([QUIET, LIGHT]) + "他站着。" * 60, "\n\n".join([QUIET, HEAVY])]
    result = asyncio.run(select_best_candidate(
        drafts, project={}, target_chars=330, plan_brief="", settings={}, completion=judge(heavier),
        scenes=[[QUIET, LIGHT], [QUIET, HEAVY]], matters=MATTERS,
    ))
    match = result["report"]["matches"][0]
    assert result["index"] == 1 and match["winner"] == 1 and match["reasons"][0].startswith("第 2 场，")


def test_without_the_scenes_the_whole_drafts_are_compared(monkeypatch):
    async def never(*_args, **_options):
        raise AssertionError("no scenes to compare")

    async def whole(_settings, messages, **_options):
        first = messages[1]["content"].split("【候选A】")[1].split("【候选B】")[0]
        return {"winner": "A" if "没人" in first else "B", "scores": {}, "reasons": ["更重"]}, []

    monkeypatch.setattr(scene_choice, "_one_pair", never)
    result = asyncio.run(select_best_candidate(
        [LIGHT, HEAVY], project={}, target_chars=60, plan_brief="", settings={}, completion=whole, scenes=[[], [HEAVY, HEAVY]], matters=MATTERS,
    ))
    assert result["index"] == 1


def test_the_question_names_nothing_from_any_book():
    for word in ("潮", "塘", "书手", "锣", "香", "知府", "案"):
        assert word not in SCENE_PAIR_SYSTEM.replace("方案", "")
        assert word not in awaited_note({"scene": 1, "since": 2, "date": "", "event": "", "deed": ""}, 1)
