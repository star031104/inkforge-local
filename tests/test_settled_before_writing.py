"""Figures settled before writing, scenes played twice, days nobody wrote, and the lead's own past."""
from __future__ import annotations

import asyncio

import app.director.service as director_runtime
from app.api import container
from app.director.final_fixes import correct_in_place, correction_event, small_slips
from app.planning.plan_facts import check_plan_facts, plan_facts_events, settled_figures
from app.review.chapter_edits import ChapterEdit, findings_to_mend
from app.review.local_quality import TOLD_AGAIN, local_quality_check
from app.story.anchors import lead_past, past_due, past_note, past_task, quiet_anchors, reminders
from app.story.chapter_contract import build_contract, render_contract
from app.planning.service import _known_thread_actions
from app.story.clock import clock_shifts, shift_slips, shifted_notes
from app.story.echoes import PLAYED_TWICE, echo_note, echoes_of, played_twice
from app.story.evidence import bind_evidence
from app.story.fact_slips import check_fact_slips, slip_lines
from app.story.recalls import days_untold, recall_sentences, render_recalls
from app.writing.prose import bare_speech
from tests.test_plan_facts_and_second_look import _audit, _found, _plan, _project
from tests.test_round3_runtime_director import _install_fakes, _start, _three_chapter_project, store  # noqa: F401

AUTHOR = (
    "官颁潮历写着八月十八大潮未时三刻到。宋九拿旧潮簿一推，真正的大潮会早来一个多时辰，正好赶在人最多的时候。"
    "必须连续实测十五天才敢说准，起初误差有半个时辰。"
)


# -- two times of one matter ------------------------------------------------

def test_the_other_time_is_worked_out_from_the_one_the_author_names():
    shift, = clock_shifts(AUTHOR)
    assert (shift.time.text, shift.early, shift.day, shift.matter) == ("未时三刻", True, "八月十八", {"大潮"})
    assert shifted_notes(AUTHOR) == ["比未时三刻早一个时辰是午时三刻，早两个时辰是巳时三刻"]
    assert clock_shifts("大潮未时三刻到。") == [] and clock_shifts("真的早一个多时辰。") == []
    # The writer who copies an old table hears where every entry of that day belongs.
    assert shift.entries.endswith("；早一个多时辰就是在午时三刻到巳时三刻之间，八月十八前后真的时刻，往年记下的、这一回量到的，都写在这中间")
    spans = {said: clock_shifts(f"官历写大潮未时三刻到，真的大潮{said}。")[0].span for said in ("早了两个时辰", "晚了半个时辰", "晚了两个多时辰")}
    assert spans == {"早了两个时辰": "巳时三刻前后", "晚了半个时辰": "未时三刻到申时三刻之间", "晚了两个多时辰": "酉时三刻到戌时三刻之间"}


def test_an_old_entry_that_fits_neither_time_is_a_slip():
    shifts = clock_shifts(AUTHOR)
    wrong = "簿里八月十七一行写的是“大潮，辰时二刻”，下头分两行注。\n三年八月十七，辰时二刻；五年八月十七，辰时一刻。"
    assert [(item["said"], item["right"]) for item in shift_slips(wrong, shifts)] == [("辰时二刻", "午时三刻到巳时三刻之间")] * 2
    for right in (
        "历上写着八月十八大潮未时三刻。", "三年八月十七，午时二刻；五年八月十七，巳时三刻。",  # the two times of the matter
        "八月十八，辰时二刻，韩敬斋上了塘，等着大潮。",  # who comes at which hour is his own affair
        "八月十八，辰时二刻。塘上已经站满了人，都说大潮好看。",  # the time of the chapter itself
        "三年六月初三，辰时二刻。", "八月十八那夜的大潮，丑时二刻就到了。",  # another day, the other tide of the day
    ):
        assert shift_slips(right, shifts) == [], right


def test_the_entry_of_another_year_may_not_give_another_distance_either():
    shifts = clock_shifts(AUTHOR)
    for wrong, said in (
        ("定波三年、五年八月十八旧簿潮时均记“早官历半个时辰”（据第2章推）。", "早官历半个时辰"),
        ("三年八月十七，簿上比官历晚了一个多时辰。", "晚了一个多时辰"), ("五年八月十八那一行，官历晚了两刻。", "晚了两刻"),
    ):
        assert [(item["said"], item["distance"]) for item in shift_slips(wrong, shifts)] == [(said, "早一个多时辰")], wrong
    for right in (
        "三年八月十七，簿上比官历早了一个时辰。", "四年八月十七那一行，官历偏晚一个多时辰。",  # the same said from the other side
        "三年八月十七，午时二刻；五年八月十七，比三年早一刻。",  # one year against another
        "六年八月十八，报潮栏记的比官历早十一刻。", "六年八月十八，簿上比官历早了一个时辰零三刻。",  # to the quarter
        "三年八月十七，他早半个时辰就到了塘上。", "旧簿记着当日比官历早近半个时辰，疑心今年八月十八也会早。",  # a man; another day
    ):
        assert shift_slips(right, shifts) == [], right


def test_the_slip_reaches_the_plan_and_the_audit():
    project = _project(production_spec=AUTHOR)
    project["production_spec"] = AUTHOR
    found, = check_fact_slips(project, 4, "三年八月十七，辰时二刻。")
    assert found["category"] == "时刻算错" and "午时三刻到巳时三刻之间" in found["suggestion"]
    line, = slip_lines(project, 4, "[goal] 目标：他翻旧簿\n[fact1] 三年八月十七，辰时二刻。")
    assert line.startswith("比未时三刻早一个多时辰，就是午时三刻到巳时三刻之间，不是辰时二刻")
    assert line.endswith("（写错的是这一行：[fact1] 三年八月十七，辰时二刻。）"), "or another line is put right in its place"


# -- the plan is settled before the chapter is written ----------------------

def _checked(plan: dict, answer: dict, **extra) -> dict:
    project = {**_project(), **extra}

    async def completion(_settings, messages, **kwargs):
        assert "figures" in kwargs["schema"]["properties"] and "把数目定下来" in messages[0]["content"]
        return answer, []

    return asyncio.run(check_plan_facts(project, 4, plan, completion))


def test_numbers_the_chapter_needs_are_settled_with_their_sum():
    good = {"what": "定波三年八月十七大潮的时刻", "value": "午时初刻", "sum": "官历未时三刻，早一个多时辰"}
    answer = {"conflicts": [], "figures": [
        good,
        {**good, "value": "辰时二刻"},                                                       # the sum is wrong
        {"what": "赵五的月钱", "value": "一贯二百文", "sum": "照潮房旧例"},                      # nothing to agree with
        {"what": "来的人", "value": "不少", "sum": "照六十二户算"}, "不是对象", {"what": "", "value": "", "sum": ""},
    ]}
    plan = _checked(_plan(), answer, production_spec=AUTHOR)
    line, how = "定波三年八月十七大潮的时刻：午时初刻", "官历未时三刻，早一个多时辰"
    assert plan["figures"] == [line] and plan["review"]["figures"] == [f"{line}（{how}）"]
    assert any("先算好了" in text and how in text and level == "info" for text, level in plan_facts_events(plan["review"], 5))
    contract = render_contract({"plan": plan, "route": {}})
    # How it was found stays with the author: the sum was put into the mouth of somebody who could not have done it.
    assert f"F2 {line}" in contract and how not in contract and "写到时照这个写" in contract
    assert settled_figures({"figures": None}, "") == settled_figures(None, "") == []


def test_a_secret_is_told_in_the_chapter_that_lets_the_reader_learn_it():
    scenes = [
        {"place": "闸口", "want": "放人进塘", "obstacle": "闸官不放", "choice": "翻开闸簿", "outcome": "闸官重对放人"},
        {"place": "闸口", "want": "弄清绳结", "obstacle": "钟四娘不信官府", "choice": "蹲下数结", "outcome": "钟四娘亮出拇指，说手印是被逼的"},
    ]
    project = _project()
    project["characters"][1]["secrets"] = "手印是被逼按的，她一直藏着这份屈辱"
    asked = []

    async def completion(_settings, messages, **_kwargs):
        asked.append(messages[1]["content"])
        return {"conflicts": [{
            "code": "scene2.outcome", "quote": "钟四娘亮出拇指，说手印是被逼的", "fact": "手印是被逼按的，她一直藏着这份屈辱",
            "rewrite": "钟四娘把绳攥紧，一个字不说",
        }]}, []

    def outcome(lesson: str) -> str:
        project["chapters"][4]["route"] = {"reader_learns": lesson}
        return asyncio.run(check_plan_facts(project, 4, _plan(scenes=scenes), completion))["scenes"][1]["outcome"]

    assert outcome("三年前她被逼按手印，认下盐户偷工") == "钟四娘亮出拇指，说手印是被逼的"
    assert "【读者到这一章末要弄明白" in asked[0] and "三年前她被逼按手印" in asked[0]
    # A chapter that was not planned for it keeps her silent.
    assert outcome("") == "钟四娘把绳攥紧，一个字不说" and "【读者到这一章末要弄明白" not in asked[1]


def test_the_writer_reads_the_title_of_a_thread_not_its_id():
    threads = [{"id": "e9d9e093-38d8", "title": "四十贯怎么还", "status": "open"}, {"id": "t2", "title": "谁推了他", "status": "closed"}]
    project = _project()
    project["memory"]["plot_threads"] = threads
    assert _known_thread_actions(project, [
        "e9d9e093-38d8：advance + 钟四娘没提四十贯", "四十贯怎么还（e9d9e093-38d8）：plant + 廖三看了一眼", "t2：payoff + 说破", "新伏笔：plant",
    ]) == ["四十贯怎么还：advance + 钟四娘没提四十贯", "四十贯怎么还：plant + 廖三看了一眼"]


def test_a_scene_with_the_outcome_of_the_one_before_goes_a_step_further():
    scenes = [
        {"place": "闸口", "want": "核对出入簿", "obstacle": "吴闸官催他快抄", "choice": "照实抄下牌号", "outcome": "查出初八那枚牌号差一个字"},
        {"place": "闸房", "want": "弄清牌号", "obstacle": "吴闸官不认", "choice": "把簿子摊开", "outcome": "发现初八的牌号差了一个字"},
    ]
    answer = {"conflicts": [{
        "code": "scene2.outcome", "quote": "发现初八的牌号差了一个字", "fact": "查出初八那枚牌号差一个字",
        "rewrite": "吴闸官收起簿子，答应明早让他看领牌底册",
    }]}
    plan = _checked(_plan(scenes=scenes), answer)
    assert plan["scenes"][1]["outcome"] == "吴闸官收起簿子，答应明早让他看领牌底册"
    # What only the scene itself says, or a later one, proves nothing.
    answer["conflicts"][0] |= {"code": "scene1.outcome", "quote": "查出初八那枚牌号差一个字", "fact": "发现初八的牌号差了一个字"}
    assert _checked(_plan(scenes=scenes), answer)["scenes"] == scenes


# -- a scene played twice ---------------------------------------------------

TALK = "“初八，宇十二。”他念。\n“我的牌，宇二。”钟四娘说。\n“你敢照实抄？”吴闸官问。\n“我照实抄。”\n"
FILLER = (
    "挑盐的人一个接一个从闸口过去。\n老常把车停在坡下，自己蹲着抽烟。\n风从塘外头吹进来，带着泥腥气。\n闸板底下的水又落了两指。\n"
    "有个孩子跑来借火，借完又跑了。\n钟四娘把绳子绕在腕上，一圈一圈收紧。\n远处有人喊了一嗓子，听不清喊的什么。\n日头从屋脊上移过去，影子短了一截。\n"
)
ELSEWHERE = (
    "宋九没有回潮房。他沿着塘脚往南走，走到第三个窝棚，掀开草帘子弯腰进去。里头坐着的老汉抬起头，看了看他裹着布的右手，把矮凳往前推了推。"
    "宋九坐下，从怀里摸出小册，翻到空着的那一格。老汉不识字，只伸出指头在泥地上画了三道，又抹掉一道。宋九照着记下，把笔夹回耳朵上，问他明早能不能同去。"
)


def test_the_same_talk_a_page_later_is_found_and_mended_there():
    draft = f"{TALK}{FILLER}{TALK}"
    assert len(played_twice(draft)) == 4 and played_twice(f"{TALK}{FILLER}") == []
    # Somebody who asks to hear it again at once does not play the scene twice.
    assert played_twice(f"{TALK}{TALK}") == []
    assert echoes_of(f"{TALK}{FILLER}", TALK)[:1] == ["初八，宇十二。"] and echoes_of(TALK, FILLER) == []
    assert "“我照实抄。”" in echo_note(echoes_of(f"{TALK}{FILLER}", TALK))

    found, = [item for item in local_quality_check(draft)["issues"] if item["category"] == PLAYED_TWICE]
    second = len(TALK) + len(FILLER)
    bound = bind_evidence(draft, found, trusted=True)
    assert found["severity"] == "medium" and all(item["start"] >= second for item in bound["evidence"])
    mended = findings_to_mend(draft, {"local_checks": {"issues": [bound]}})
    assert mended[0]["ids"][0] == "P13-S1", "the editor is sent to the later place"


def _three_chapters(monkeypatch, store, page) -> tuple[dict, list[str], list[str]]:
    """``(task, prompts, texts)`` of three chapters of two scenes each; ``page(prompt)`` writes a scene."""
    project = _three_chapter_project(store)
    project["genre"] = "都市悬疑"
    project["settings"].update(rolling_replan=False, dialogue_rehearsal="off", lookback_tools="off", scene_writing="always")
    project = store.save(project["id"], project, reason="settings")
    prompts: list[str] = []

    async def structured(_settings, _messages, **_kwargs):
        return {"rewrites": []}, []

    _install_fakes(monkeypatch, lambda: "", structured)

    async def plan(_body):
        return {"goal": "拿到底册", "ending_hook": "证人留下", "scenes": [
            {"when": "清早", "place": "档案室", "want": "拿到底册", "obstacle": "柜子锁着", "choice": "撬锁", "outcome": "锁断了"},
            {"when": "午后", "place": "码头", "want": "找到证人", "obstacle": "船要开了", "choice": "跳上船", "outcome": "证人留下"},
        ]}

    async def stream(_settings, messages, *_args, **kwargs):
        prompts.append("\n".join(item["content"] for item in messages))
        yield page(prompts[-1])
        kwargs["outcome"].observe({"choices": [{"finish_reason": "stop"}]})

    monkeypatch.setattr(container, "chapter_plan", plan)
    monkeypatch.setattr(director_runtime, "chat_stream", stream)
    task_id = _start(store, project)
    asyncio.run(container._run_auto_director(task_id))
    task = store.get_director_task(task_id)
    assert task["status"] == "completed", task.get("message")
    return task, prompts, [chapter["content"] for chapter in store.get(project["id"])["chapters"]]


def test_a_scene_that_plays_the_last_one_again_is_written_anew(monkeypatch, store):  # noqa: F811
    def page(prompt: str) -> str:
        second = "现在只写第 2/2 场" in prompt
        return ELSEWHERE if "又演了一遍" in prompt else f"{ELSEWHERE}\n{TALK}" if second else f"{TALK}{FILLER}"

    task, prompts, texts = _three_chapters(monkeypatch, store, page)
    assert sum("又演了一遍" in prompt for prompt in prompts) == 3, "once in every chapter"
    assert all(text.count("你敢照实抄？") == 1 for text in texts)
    assert any("又说了一遍，已重写这一场" in item["message"] for item in task["events"])


BARE = (
    "宋九赶到塘脚时，坡已经塌下半人高。\n老六！应一声！\n泥里那只手动了一下。\n钟四娘抹了把脸，回头喊：都别站着，从两边扒！\n"
    "她看见宋九，脸沉下来：潮房的人，跑这来做什么？\n宋九没有退，把袖子卷起来，蹲到坡的另一边，左手插进泥里往外扒。\n再扒一阵，人就出来了。\n"
)
SAID = BARE.replace("老六！应一声！", "“老六！应一声！”").replace("都别站着，从两边扒！", "“都别站着，从两边扒！”").replace("潮房的人，跑这来做什么？", "“潮房的人，跑这来做什么？”")


def test_a_scene_whose_people_speak_without_marks_is_written_anew(monkeypatch, store):  # noqa: F811
    assert bare_speech(BARE) == 3 and bare_speech(SAID) == 0 == bare_speech(ELSEWHERE) == bare_speech("好大的水！\n" + FILLER)
    task, prompts, texts = _three_chapters(monkeypatch, store, lambda prompt: (
        f"{TALK}{FILLER}" if "现在只写第 2/2 场" in prompt else SAID if "都没有加引号" in prompt else BARE
    ))
    assert sum("都没有加引号" in prompt for prompt in prompts) == 3
    assert all("“老六！应一声！”" in text for text in texts)
    assert any("人物说的话没有加引号，已重写这一场" in item["message"] for item in task["events"])


def test_a_sentence_that_stands_there_twice_has_two_places():
    line = "三年八月十七那一行写的是午时二刻。"
    draft = f"{line}他合上簿子，往外走。\n{FILLER}{line}"
    found, = [item for item in local_quality_check(draft)["issues"] if item["category"] == TOLD_AGAIN]
    bound = bind_evidence(draft, found, trusted=True)
    assert [item["start"] for item in bound["evidence"]] == [0, draft.rindex(line)]
    # A place that does not hold the quotation is not believed.
    moved = bind_evidence(draft, {"evidence": [{"quote": line, "start": 7}]})
    assert moved["evidence"][0]["start"] == 0


# -- small slips go with the others -----------------------------------------

def _slip(number: int = 1, **extra) -> dict:
    return {**_found(number), "severity": "low", **extra}


def test_small_quoted_slips_of_a_chapter_that_passes_are_corrected_too():
    audit = _audit(_slip(1), _slip(2, needs_review=True), _slip(3, checker="reading"), {**_slip(4), "evidence_verified": False})
    assert [item["issue_id"] for item in small_slips(audit)] == ["I1"]
    best = {"draft": "旧稿", "audit": audit, "contract": {"passed": True}}

    async def mend(_text, _found):
        return ChapterEdit("新稿", 1)

    def run(after: dict) -> tuple:
        async def read(text):
            return {"draft": text, "audit": after, "contract": {"passed": True}}
        return asyncio.run(correct_in_place(best, 80, mend=mend, read=read))

    chosen, corrected, left = run(_audit())
    assert chosen["draft"] == "新稿" and [item["issue_id"] for item in corrected] == ["I1"] and left == []
    assert "又改好了 1 处" in correction_event(3, corrected, left)[0]
    # A small slip never pays for a real one, and one for another is no gain.
    assert run(_audit(_found(9)))[0]["draft"] == "旧稿"
    assert run(_audit(_slip(9))) == (best, [], [])


def test_a_leftover_repetition_is_a_point_to_correct():
    row = {"severity": "medium", "category": TOLD_AGAIN, "message": "写了两遍：甲", "evidence": []}
    best = {"draft": "旧稿", "contract": {"passed": True}, "audit": {**_audit(), "local_checks": {"issues": [row, {**row, "message": "写了两遍：乙"}]}}}

    async def mend(_text, _found):
        return ChapterEdit("新稿", 2)

    async def read(text):
        return {"draft": text, "audit": _audit(), "contract": {"passed": True}}

    chosen, corrected, left = asyncio.run(correct_in_place(best, 80, mend=mend, read=read))
    assert chosen["draft"] == "新稿" and len(corrected) == 2 and left == []


# -- the days nobody wrote --------------------------------------------------

def test_what_is_told_of_the_days_in_between_is_held_against_the_book():
    project = _project(2)
    project["chapters"][0] |= {"story_date": "定波七年五月初七", "content": "豆子的哨声隔着街辨不出长短，他只好上台。风很大。"}
    project["chapters"][1] |= {"story_date": "定波七年五月十九", "content": "他坐在案前。"}
    project["chapters"][2] |= {"story_date": "定波七年五月廿三"}
    untold = days_untold(project, 2)
    assert all(untold.search(text) for text in ("二十、廿一两夜", "廿二夜落雨", "二十一那天"))
    assert not any(untold.search(text) for text in ("五月二十，", "十九夜", "廿三夜", "二十个人", "第二十那"))
    assert days_untold(project, 1) and days_untold(project, 0) is None

    draft = "宋九推门进去，屋里没有人在等他。\n二十、廿一两夜豆子的哨声隔街还听得真，他照旧记了下来。\n这几夜他都没有睡好，右手的布也没有换过。"
    rows = [text[:4] for _unit, text in recall_sentences(draft, {"宋九"}, untold=untold)]
    assert rows == ["二十、廿", "这几夜他"]
    note = render_recalls(project, 2, draft)
    assert "R1 [P2-S1] 二十、廿一两夜" in note and "第1章原文：豆子的哨声隔着街辨不出长短" in note
    # A gap of months is told in summary; its days have no names.
    project["chapters"][2]["story_date"] = "定波七年八月初二"
    assert days_untold(project, 2) is None


# -- what the lead carries with him -----------------------------------------

PAST = "六年前一次风暴潮，他想再核一遍才上报，晚了二十分钟，同事老梁没能撤下来。这件事他没跟任何人说过。"


def _with_past(count: int, told: tuple[int, ...] = ()) -> dict:
    project = _project(count)
    project["characters"][0] |= {"importance": "main", "secrets": PAST}
    for number in told:
        project["chapters"][number - 1]["content"] += "他想起老梁。"
    return project


def test_the_lead_s_own_past_comes_back_after_some_chapters():
    past = lead_past(_with_past(5))
    assert past["words"] == ["六年前", "二十分钟", "老梁"] and past["text"].startswith("六年前") and past["text"].endswith("没能撤下来")
    assert past_due(_with_past(5, (1,)), 4) is None
    due = past_due(_with_past(5, (1,)), 5)
    assert due["chapters"] == 4 and "已经 4 章没有碰到：六年前" in past_note(_with_past(5, (1,)), 5)
    assert past_due(_with_past(5, (1, 4)), 5) is None and past_note(_with_past(5, (1, 4)), 5) == ""
    # Not due yet, but a day may be so like that one that only the planner can see it.
    offered = past_note(_with_past(5, (3,)), 5)
    assert past_note(_with_past(5, (1, 3)), 5) == "", "whoever has read of it twice is left alone for longer"
    assert past_due(_with_past(5, (3,)), 5) is None and offered.startswith("上一次碰到是第 3 章：六年前") and "没有这样的一场就不写" in offered
    # Never told at all: the reader has to meet it once.
    assert past_due(_with_past(5), 1) is None and "还没有写到过" in past_note(_with_past(5), 2)
    # It is told in other words as well.
    other = _with_past(5)
    other["chapters"][3]["content"] = "那一次风暴潮来的时候，他也是想再核一遍才上报。人没能撤下来。"
    assert past_due(other, 5) is None


def test_the_past_is_a_task_only_of_his_own_chapters_and_no_secret_of_the_plot():
    project = _with_past(5, (1,))
    task = past_task(project, 5, {"pov_character": "宋九"})
    assert "让宋九想起自己的旧事（六年前" in task and past_task(project, 5, {"pov_character": "钟四娘"}) == ""
    contract = build_contract({"plan": {**_plan(), "past": task}, "route": {}})
    assert [item["kind"] for item in contract["tasks"] if item["text"] == task] == ["人物心里"]
    project["planning"]["master"]["mystery_answers"] = [
        {"question": "宋九六年前做错了什么？", "truth": PAST, "reveal": "他当众说出来", "reveal_chapter": 9},
    ]
    assert past_task(project, 5, {}) == "" and past_due(project, 9) is not None
    assert lead_past(_project(3)) is None


def test_the_past_is_not_asked_for_again_right_after_it_was():
    project = _with_past(9, (1,))
    project["chapters"][5]["plan"] = {"past": past_task(project, 5, {"pov_character": "宋九"})}
    # He told it in words nobody can look for, or the draft left it out: the next chapters have their own work.
    assert past_due(project, 5) and past_due(project, 6) is None and past_due(project, 7) is None
    assert past_due(project, 8)["chapters"] == 7


def test_a_reminder_nobody_took_makes_room_for_the_next():
    project = _project(4)
    project["planning"]["master"]["reader_anchors"] = [
        {"text": f"第{number}件事", "words": [word]} for number, word in ((1, "早一个多时辰"), (2, "三十一人"), (3, "宇十七"))
    ]
    assert reminders(project, 4) == ["第1件事", "第2件事"]
    project["chapters"][3]["plan"] = {"reminders": ["第1件事", "第2件事"]}
    assert reminders(project, 4) == ["第3件事", "第1件事"] and len(quiet_anchors(project, 4)) == 3
