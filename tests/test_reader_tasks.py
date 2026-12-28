"""What the reader has to understand has a scene of its own, and is asked for until it is told."""
from __future__ import annotations

import asyncio

from app.director.prose import scene_instruction
from app.planning.plan_facts import plan_rows
from app.planning.plan_review import improve_plan, review_plan
from app.planning.reader_tasks import FEWEST_CHARS, reader_note, reader_tasks, scene_lengths, unplaced
from app.planning.scenes import normalize_scenes, scene_beat
from app.story.cast import on_stage
from app.story.chapter_contract import plan_itself
from app.story.long_quiet import LONG_ASKED
from app.writing.chapter_session import stable_prefixes
from tests.test_plan_facts_and_second_look import _plan, _project
from tests.test_told_and_brought_back import TOLD, _tide

CRIME, DEBT = "私自推算潮时是杖八十的重罪", "赌债四十贯六月三十到期"
SCENES = [
    {"when": "五月初五夜", "place": "水尺边", "want": "量出涨潮的时刻", "obstacle": "更夫提灯过来", "choice": "蹲进水里不出声", "outcome": "量到了时刻"},
    {"when": "五月初六清早", "place": "值房", "want": "交差", "obstacle": "老吴翻他的手", "choice": "把竹片藏进袖子", "outcome": "老吴起了疑心"},
    {"when": "五月初六晚上", "place": "门口", "want": "躲开廖三", "obstacle": "廖三堵着门", "choice": "认下日子", "outcome": "廖三走了"},
]


def _chapter(lesson: str = f"{CRIME}；{DEBT}。", scenes: list | None = None, **plan) -> tuple[dict, dict]:
    project = _project(3)
    project["chapters"][3] |= {"route": {"reader_learns": lesson}, "plan": {"scenes": scenes or SCENES, **plan}}
    return project, project["chapters"][3]


def _with(number: int, text: str) -> list[dict]:
    return [{**scene, "tells": text if place == number else ""} for place, scene in enumerate(SCENES, start=1)]


def test_what_the_reader_learns_belongs_to_a_scene():
    scenes = normalize_scenes(_with(1, CRIME))
    assert scene_beat(scenes[0]).endswith(f"结果：量到了时刻；让读者弄明白：{CRIME}") and "让读者" not in scene_beat(scenes[1])
    assert ("scene1.tells", "第1场让读者弄明白", CRIME) in plan_rows({"scenes": scenes}), "it is checked against the facts like the rest"
    # Somebody the reader hears about is not in the room.
    project, chapter = _chapter(scenes=_with(1, "钟四娘三年前按过手印"))
    assert "钟四娘" not in on_stage(project, chapter)
    chapter["plan"]["scenes"][0]["want"] = "找钟四娘"
    assert "钟四娘" in on_stage(project, chapter)


def test_a_plan_that_leaves_it_out_is_asked_again():
    project, chapter = _chapter()
    plan = _plan(scenes=SCENES, key_choice="认下日子，搭上自己")
    assert unplaced(project, 3, plan) == [CRIME, DEBT]
    findings = [item["message"] for item in review_plan(project, 3, plan, 1500) if item["kind"] == "读者不明白"]
    assert len(findings) == 2 and findings[0].endswith(CRIME)
    asked = []

    async def completion(_settings, messages, **options):
        asked.append((messages[-1]["content"], options["think"]))
        return {"changes": [
            {"problem": 2, "code": "1.tells", "rewrite": "私自推算潮时要杖八十，是重罪"},
            {"problem": 3, "code": "[3.tells]", "rewrite": "让读者弄明白：四十贯赌债六月三十到期"},
        ]}, []

    better = asyncio.run(improve_plan(project, 3, plan, 1500, completion))
    assert better["review"]["revised"] and unplaced(project, 3, better) == [] and better["review"]["resolved"] == 2
    [(shown, think)] = asked
    assert f"3. 读者不明白：没有哪一场让读者弄明白这件事：{DEBT}" in shown and "[3.tells] 让读者弄明白：（空）" in shown and think
    assert "让读者弄明白：四十贯赌债六月三十到期" in better["scene_beats"][2]
    # A plan without scenes is written in one go, with the whole contract before it.
    assert not [item for item in review_plan(project, 3, {**plan, "scenes": []}, 1500) if item["kind"] == "读者不明白"]


def _improved(plan: dict, answer: dict, lesson: str = f"{CRIME}；{DEBT}。", words: int = 2000) -> dict:
    async def completion(_settings, _messages, **_options):
        return answer, []

    project, _chapter_ = _chapter(lesson)
    return asyncio.run(improve_plan(project, 3, plan, words, completion))


def test_what_the_plan_says_in_other_words_needs_no_change():
    """The plan said who had been told nothing in words of its own; three scenes in a row were then asked to tell it."""
    scenes = [dict(scene) for scene in SCENES]
    scenes[2] |= {"tells": "廖三要的那笔钱月底非还不可", "outcome": "廖三数给他听，连本带利四十贯，拖过月底就拿手抵"}
    plan, words = _plan(scenes=scenes, key_choice="认下日子，搭上自己"), "连本带利四十贯，拖过月底就拿手抵"
    lesson = "孟川背着旧日欠下的赌账，限期只剩几十天"
    project, chapter = _chapter(lesson, scenes)
    assert unplaced(project, 3, plan) == [lesson]
    settled = _improved(plan, {"answers": [{"problem": 1, "there": words}], "changes": []}, lesson)
    assert settled["told_by"] == {lesson: words} and settled["scenes"] == scenes
    assert settled["review"] == {"revised": False, "findings": [], "resolved": 1, "edits": []}
    assert unplaced(project, 3, settled) == [] and "told_by" not in plan_itself(settled)
    # It belongs to that scene, which is shown it whole; once the page has the words nobody asks again.
    chapter["plan"] = settled
    first, last = (reader_note(project, 3, chapter, scenes, number) for number in (1, 3))
    assert lesson not in first and lesson in last
    assert reader_note(project, 3, chapter, scenes, 3, "廖三伸出四根指头：连本带利，拖过月底，就拿手来抵。那笔钱非还不可。") == ""
    # Words that stand in no scene settle nothing.
    assert "told_by" not in _improved(plan, {"answers": [{"problem": 1, "there": "他欠着廖三一笔还不清的赌账"}], "changes": []}, lesson)


def test_a_line_that_is_to_tell_one_thing_more_keeps_what_it_told():
    plan = _plan(scenes=_with(1, CRIME), key_choice="认下日子，搭上自己")
    better = _improved(plan, {"changes": [{"problem": 1, "code": "1.tells", "rewrite": DEBT}]})
    assert better["scenes"][0]["tells"] == f"{CRIME}；{DEBT}" and better["review"]["findings"] == []
    # Nobody new comes in, a scene keeps its day, and what is no line of the staging is not touched.
    for change in (
        {"code": "3.tells", "rewrite": f"钟四娘告诉他，{DEBT}"}, {"code": "3.when", "rewrite": f"六月三十，{DEBT}"},
        {"code": "goal", "rewrite": DEBT}, {"code": "9.tells", "rewrite": DEBT}, {"code": "3.choice", "rewrite": ""}, "坏",
    ):
        same = _improved(plan, {"changes": [change]})
        assert same["scenes"] == plan["scenes"] and same["review"]["revised"] is False and len(same["review"]["findings"]) == 1


def test_a_line_rewritten_for_a_gap_fills_it_in_whatever_words():
    """“为什么耽搁、赶没赶上” was answered by a hand that wrote slowly, and thrown away: no word of the question stood in the answer."""
    lesson = "上回答应交齐的那半册到今天已经过了两天，写清为什么耽搁、赶没赶上"
    plan = _plan(scenes=SCENES, key_choice="认下日子，搭上自己")
    better = _improved(plan, {"changes": [{"problem": 1, "code": "2.tells", "rewrite": "左手写得慢，拖到夜里才完，老吴收下了"}]}, lesson)
    assert better["told_by"] == {lesson: "左手写得慢，拖到夜里才完，老吴收下了"} and better["review"]["findings"] == []
    longer = _improved(
        _plan(scenes=_with(2, "老吴认得他的字"), key_choice="认下日子"),
        {"changes": [{"problem": 1, "code": "2.tells", "rewrite": "老吴认得他的字；左手写得慢，拖到夜里才完"}]}, lesson,
    )
    assert longer["told_by"] == {lesson: "左手写得慢，拖到夜里才完"}, "what the line said before is not what was asked for"
    # Who begins a scene, and where it is, tells the reader nothing.
    assert _improved(plan, {"changes": [{"problem": 1, "code": "2.place", "rewrite": "值房里头"}]}, lesson)["review"]["findings"]


def test_one_change_that_spoils_something_does_not_take_the_others_with_it():
    plan = _plan(scenes=_with(1, CRIME), key_choice="认下日子，搭上自己")
    better = _improved(plan, {"changes": [
        {"problem": 1, "code": "key_choice", "rewrite": "认下日子"}, {"problem": 1, "code": "3.outcome", "rewrite": "量到了时刻"},
        {"problem": 1, "code": "3.tells", "rewrite": DEBT},
    ]})
    assert [edit["code"] for edit in better["review"]["edits"]] == ["3.tells"] and better["scenes"][2]["outcome"] == "廖三走了"


def test_the_scene_that_tells_it_again_lets_go_and_one_too_many_is_dropped():
    past = "六年前他晚报了二十分钟，同事没能从堤上撤下来，这件事他没有跟任何人说过"
    scenes = [dict(scene, tells=past if number != 1 else "") for number, scene in enumerate(SCENES)]
    better = _improved(_plan(scenes=scenes, key_choice="认下日子"), {"changes": [{"problem": 1, "code": "3.tells", "rewrite": "无"}]}, past)
    assert [scene["tells"] for scene in better["scenes"]] == [past, "", ""] and better["review"]["findings"] == []
    crowded = _plan(scenes=[*SCENES, dict(SCENES[1], outcome="他一个人回去")], key_choice="认下日子")
    fewer = _improved(crowded, {"changes": [], "drop": [4], "may_defer": ["老吴的疑心"]}, "", 1800)
    assert fewer["scenes"] == normalize_scenes(SCENES) and len(fewer["scene_beats"]) == 3 and fewer["may_defer"] == ["老吴的疑心"]


def test_the_same_past_is_told_whole_in_one_scene_only():
    """Two scenes of a first chapter both told how somebody had died years ago, whole and in nearly the same words."""
    past = "六年前他晚报了二十分钟，同事没能从堤上撤下来，这件事他没有跟任何人说过"
    scenes = [dict(scene) for scene in SCENES]
    scenes[0]["tells"] = past
    scenes[2]["tells"] = f"廖三催得急，他又想起{past}"
    project, _chapter_ = _chapter()
    plan = _plan(scenes=scenes, key_choice="认下日子，搭上自己")
    told = [item["message"] for item in review_plan(project, 3, plan, 1500) if item["kind"] == "讲了两遍"]
    assert len(told) == 1 and told[0].startswith("第 1 场和第 3 场要把同一件事讲给读者两遍（“廖三催得急")
    scenes[2]["tells"] = "廖三催得急，他只把手在衣襟上擦了擦"
    assert not [item for item in review_plan(project, 3, {**plan, "scenes": scenes}, 1500) if item["kind"] == "讲了两遍"]


def test_a_scene_is_told_what_is_its_own_and_what_was_left_out():
    project, chapter = _chapter(scenes=_with(2, CRIME))
    scenes = chapter["plan"]["scenes"]

    def note(number: int, written: str = "") -> str:
        return reader_note(project, 3, chapter, scenes, number, written)

    # The debt has no scene: whoever comes across it may tell it.
    assert CRIME not in note(1) and f"还没有弄明白：{DEBT}。这一场里正好碰得上" in note(1)
    assert f"这一场还要让读者弄明白：{CRIME}。" in note(2)
    told = "他知道私自推算潮时是重罪，抓住了要杖八十。"
    assert CRIME not in note(2, told) and DEBT in note(2, told)
    # Its scene has passed without a word of it.
    last = note(3, "他把竹片藏好了。")
    assert CRIME in last and DEBT in last and "这是最后一场，要在这里讲清楚" in last and "正好碰得上" not in last
    assert note(3, told + "四十贯的赌债，六月三十就到期。") == ""


def test_the_instruction_names_the_task_once():
    project, chapter = _chapter(CRIME, _with(1, CRIME))
    scenes = chapter["plan"]["scenes"]
    text = scene_instruction("写好这一章。", scenes, 1, "", reader_note(project, 3, chapter, scenes, 1))
    assert text.count(CRIME) == 1 and "不停下来讲解" in text
    # The scene before it hears that it is not its turn.
    before = scene_instruction("写好这一章。", _with(2, CRIME), 1)
    assert CRIME in before.split("下一场才轮到的事")[1]


def test_the_danger_the_past_and_what_fades_have_their_own_signs():
    project = _tide(5)
    chapter = project["chapters"][5]
    chapter["route"], chapter["plan"] = {"reader_learns": ""}, {
        "scenes": SCENES, "danger": "全书最大的危险", "past": "眼前的事让他想起自己的旧事", "recall": "半块木牌（第1章以后没再提）",
    }
    project["characters"][0] |= {"importance": "main", "secrets": "六年前他晚了二十分钟，老梁没能撤下来。"}
    project["planning"]["master"]["reader_anchors"] = [{"text": "半块木牌", "words": ["宇十七"]}]
    danger, past, faded = unplaced(project, 5, chapter["plan"])
    assert "真正的大潮会早来一个多时辰" in danger and "二十分钟" in past and faded.startswith("半块木牌")
    # A plan speaks of the danger by its measure alone; a page has to name the day.
    placed = {**chapter["plan"], "scenes": _with(1, "真潮比官历早一个多时辰，塘上有三千人")}
    assert len(unplaced(project, 5, placed)) == 2
    written = f"{TOLD}。老梁就是这么没的。他摸到宇十七那块牌。"
    assert reader_note(project, 5, {**chapter, "plan": placed}, SCENES, 3, written) == ""


def test_the_first_scene_wakes_up_as_somebody_else_and_has_the_room_for_it():
    project = _project(1)
    first = {"route": {"reader_learns": CRIME}, "plan": {"past": "他第一次明白自己成了宋九", "scenes": SCENES}}
    assert reader_note(project, 0, first, SCENES, 1).startswith("这一场要做到：他第一次明白自己成了宋九。\n读者到这里还没有弄明白：")
    assert "这一场要做到" not in reader_note(project, 0, first, SCENES, 2)
    assert scene_lengths(project, 0, first, SCENES, 3000) == [1286, 857, 857]
    project, chapter = _chapter(scenes=_with(3, f"{CRIME}；{DEBT}"))
    assert scene_lengths(project, 3, chapter, chapter["plan"]["scenes"], 2100) == [600, 600, 900]
    assert set(scene_lengths(project, 3, chapter, SCENES, 300)) == {FEWEST_CHARS}


def test_critics_and_memory_read_the_plan_and_not_the_notes_on_it():
    review = {"facts": [{"before": "宋九三天前就交了钥匙", "after": "宋九今天交钥匙"}], "findings": [{"kind": "过满", "message": "太多"}]}
    plan = _plan(review=review, warnings=["模型漏了一项"], fallback=False, reminders=["半块木牌"], danger="", grounds=["真潮早来"])
    project = _project(3)
    project["narrative"] |= {"current_arc": "开头几章先站稳脚跟", "central_question": "什么时候开口"}
    chapter = project["chapters"][3] | {"plan": plan}
    itself = plan_itself(plan)
    assert not {"review", "warnings", "fallback", "reminders", "danger", "scene_beats"} & set(itself) and itself["grounds"] == ["真潮早来"]
    assert plan_itself({"scene_beats": ["拍一"]}) == {"scene_beats": ["拍一"]} and plan_itself(None) == {}
    prefixes = stable_prefixes(project, chapter)
    assert "三天前就交了钥匙" not in prefixes["chapter_prefix"] and "宋九把钥匙放在桌上" in prefixes["chapter_prefix"]
    assert "quality_warnings" not in prefixes["chapter_prefix"]
    # The arc written for the opening gives way to the volumes.
    assert "开头几章先站稳脚跟" in prefixes["project_prefix"]
    project["planning"]["volumes"] = [{"number": 1}]
    assert "开头几章先站稳脚跟" not in stable_prefixes(project, chapter)["project_prefix"]
    assert project["narrative"]["current_arc"], "the author's own field is left alone"


KEY = "八月十三当众验旧钥匙定去留"
OVERDUE = f"{KEY}：八月十三已经过了，那天的结果还没有交代：办成了没有、因为什么，写明白"
QUIET_LINE = f"{LONG_ASKED}，“老吴收走的空册子后来怎样了？”：第1章问起，隔了9章没有再提。老吴这一章在场，借他要说的话带出答案"
SAID = "老吴拦在门口：“十三日验过一回，锁孔对不上，没验成。你先收着。”"


def test_an_errand_is_known_by_its_day_and_a_word_of_it():
    """The first scene said how it went, in other words; the second, where the key was only mentioned, was asked for it again."""
    told = [SCENES[0] | {"tells": "八月十三没验成，钥匙先由他收着"}, SCENES[1] | {"obstacle": "老吴当众说旧钥匙只证明有人收过"}, SCENES[2]]
    project, chapter = _chapter(lesson="", scenes=told, owed=[OVERDUE])
    (task,) = reader_tasks(project, 3, chapter)
    assert task.aside and task.near(scene_beat(normalize_scenes(told)[0])) == 1.0 > task.near(scene_beat(normalize_scenes(told)[1]))
    assert task.told(SAID) and not task.told("老吴拦在门口：“旧钥匙只证明有人收过。”") and not task.told("十三日那天下了一场雨。")
    assert KEY not in reader_note(project, 3, chapter, normalize_scenes(told), 2, SAID)


def test_an_old_question_is_not_answered_in_the_middle_of_a_quarrel():
    row = {"scene": 2, "course": "", "blocks": "老吴", "unsaid": [], "moves": [{"who": "老吴", "does": "翻他的手", "with": ""}], "yields": "天亮了"}
    project, chapter = _chapter(lesson="", owed=[QUIET_LINE], rounds=[row])
    scenes, aside = normalize_scenes(SCENES), "“老吴收走的空册子后来怎样了？”是旁枝：放在两边争起来以前，或者事情已经定下来以后"
    assert aside in reader_note(project, 3, chapter, scenes, 2) and aside not in reader_note(project, 3, chapter, scenes, 3)
    _project_, learns = _chapter(rounds=[row])
    assert "是旁枝" not in reader_note(project, 3, learns, scenes, 2), "what the chapter is there to tell is no aside"
