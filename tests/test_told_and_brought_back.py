"""The danger is told early with its measure, what fades is asked for, and no volume stands still."""
from __future__ import annotations

import asyncio

import httpx
import pytest

from app.llm import client as llama_client
from app.planning.beat_review import complete_beats, review_beats
from app.planning.beats import volume_duties
from app.planning.danger import (
    _measure,
    danger_passage,
    danger_task,
    greatest_danger,
    keep_told,
    kept_in_mind,
    let_him_think,
    tell_danger,
    tells,
    with_danger,
)
from app.planning.reader_tasks import reader_tasks
from app.planning.schedule import Finale, finale_problems
from app.planning.service import build_planning_handlers
from app.planning.stalemates import split_events, stalemates
from app.review.tightening import _forgotten
from app.story.anchors import anchor_due, anchor_task, anchor_today, past_note, past_task, quiet_anchors, reminders, render_quiet_anchors
from app.story.chapter_contract import build_contract, render_contract
from app.writing.requests import ChapterActionRequest
from tests.test_plan_facts_and_second_look import _plan, _project
from tests.test_transport import transport  # noqa: F401

AUTHOR = """【核心事件】官颁潮历写着八月十八大潮未时三刻到。那天知府要在天字塘办祭潮大典，三千民夫和满城百姓都会站在塘上。宋九拿旧潮簿一推，真正的大潮会早来一个多时辰，正好赶在人最多的时候。他没有仪器，必须连续实测十五天才敢说准。
【主要人物】钟四娘不识字，记事靠绳结。"""
# The model's own words for it: another name for the same water.
FACT = {"line": "官颁潮历写未时三刻到，真潮比它早来一个多时辰。", "wrong": "真潮比官历晚", "secret": True}
CLAUSE, WAY = "真正的大潮会早来一个多时辰", "早"
PASSAGE = (
    "官颁潮历写着八月十八大潮未时三刻到。那天知府要在天字塘办祭潮大典，三千民夫和满城百姓都会站在塘上。"
    "宋九拿旧潮簿一推，真正的大潮会早来一个多时辰，正好赶在人最多的时候。"
)
TOLD = "官历写八月十八大潮未时三刻到，他推出来会早一个多时辰，那时三千人都在塘上"


def _tide(count: int = 6, *, routes: dict[int, str] | None = None, told: dict[int, str] | None = None) -> dict:
    project = _project(count)
    project["production_spec"] = AUTHOR
    project["planning"]["master"] |= {
        "core_facts": [dict(FACT)],
        "mystery_answers": [{"question": "谁推的宋九", "truth": "闸官冯七", "reveal": "", "reveal_chapter": 9}],
    }
    project["planning"] |= {
        "fixed_dates": [{"date": "五月初三", "event": "开头"}, {"date": "八月十八", "event": "大潮与祭潮大典"}],
        "volumes": [{
            "id": "v1", "number": 1, "title": "上", "chapter_start": 1, "chapter_end": 12, "turning_points": [], "beats": [],
            "chapters": [{"number": number, "reader_learns": text} for number, text in (routes or {}).items()],
        }],
    }
    for number, text in (told or {}).items():
        project["chapters"][number - 1]["content"] += text
    return project


def _beats(*lessons: str, covers: int = 0) -> list[dict]:
    return [
        {"number": number, "date": f"五月{'初'}{'三四五六七八'[number - 1]}", "scene": "塘上正在下雨", "event": f"他在塘上做第{number}件要紧的事情",
         "method": f"办法{number}", "covers": ["R1"] if number == covers else [], "gain": "", "reader_learns": lesson, "climax": False}
        for number, lesson in enumerate(lessons, start=1)
    ]


# -- the greatest danger ------------------------------------------------------

def test_the_danger_is_known_by_the_author_s_clause_and_told_in_his_words():
    project = _tide()
    assert greatest_danger(project) == (FACT["line"], CLAUSE, WAY)
    assert danger_passage(project) == PASSAGE, "when it is, who stands there, and how far off the books are"
    assert greatest_danger({**project, "production_spec": "宋九在潮房抄历。"}) == ("", "", ""), "the author has to have said so"
    # An anchor in other words that gives the same distance is enough.
    master = project["planning"]["master"]
    assert with_danger(project, {**master, "reader_anchors": [{"text": "官历写未时三刻，他推可能早一个多时辰", "words": ["一个多时辰"]}]})[0]["words"] == ["一个多时辰"]
    assert with_danger(project, {**master, "reader_anchors": []}) == [{"text": FACT["line"], "words": ["一个多时辰"]}]
    assert let_him_think(["不得提前写出大潮早到的推算"], project)[0].endswith("说破）")


def test_only_the_distance_tells_it():
    for right in (TOLD, "真正的大潮比官历早了一个时辰还多。", "大潮要提前一个多时辰。"):
        assert tells(right, CLAUSE, WAY), right
    for wrong in ("今年八月十八大潮也会早。", "他早上抄了一个多时辰的潮历。", "他一早等到一个多时辰以后", "弄清八月十八大潮是否早到", ""):
        assert not tells(wrong, CLAUSE, WAY), wrong
    day = {"大潮", "祭潮"}
    assert tells("八月十八那天的大潮。他又算了一遍，早一个多时辰。", CLAUSE, WAY, day) and not tells("他早到了一个多时辰。", CLAUSE, WAY, day)
    # What stands in brackets is said for whoever reckons with it: no page repeats it, and a page may give it instead.
    glossed = f"{CLAUSE}（十一刻）"
    assert _measure(glossed, WAY) == _measure(CLAUSE, WAY) and tells("真正的大潮比官历早了一个时辰还多。", glossed, WAY)
    page = "未时三刻，午时初刻，差十一刻。他又翻了一页。今夜只翻到这一处。日间书手说过，八月十八祭潮，三千民夫都上塘。"
    assert tells(page, glossed, WAY, day) and not tells(page, CLAUSE, WAY, day) and not tells("差十一刻。他合上簿子。", glossed, WAY, day)
    master = _tide()["planning"]["master"]
    assert with_danger(_tide(), {**master, "reader_anchors": [{"text": f"他推可能早一个多时辰{'（十一刻）'}", "words": ["八月十八"]}]})[0]["words"] == ["八月十八"]


def test_a_sheet_without_it_is_sent_back_and_mended_by_code():
    project = _tide()
    duties = volume_duties(project, project["planning"]["volumes"][0])
    duty = next(item for item in duties if item["kind"] == "R" and item.get("clause"))
    assert PASSAGE in duty["text"] and "差多少、那天谁会在那里" in duty["text"]
    checks = {"span": (1, 12), "final": False}
    vague = _beats("他是现代人宋九", "他疑心大潮会早到", "他欠着四十贯钱", covers=0)
    vague[1]["covers"] = [duty["code"]]
    problem = next(text for text in review_beats(vague, [duty], **checks) if "全书最大的危险" in text)
    assert duty["code"] in problem and "官颁潮历写着八月十八大潮未时三刻到" in problem
    clear = _beats("他是现代人宋九", TOLD, "他欠着四十贯钱")
    clear[1]["covers"] = [duty["code"]]
    assert not [text for text in review_beats(clear, [duty], **checks) if "全书最大的危险" in text]
    mended = complete_beats(vague, [duty], **checks)
    assert mended[1]["reader_learns"] == f"他疑心大潮会早到；{PASSAGE}" and mended[0]["reader_learns"] == "他是现代人宋九"
    # Nobody has taken it on: the second chapter; no room for the author's sentences: the short line.
    crowded = _beats("他是现代人宋九", "他" * 100, "他欠着四十贯钱")
    tell_danger(crowded, [duty])
    assert crowded[1]["reader_learns"] == "他" * 100 + "；" + FACT["line"]


def test_a_correction_may_not_take_it_out_again():
    project = _tide()
    before = [{"number": 1, "reader_learns": "他是谁"}, {"number": 2, "reader_learns": TOLD}]
    after = [{"number": 1, "reader_learns": "他从哪里来"}, {"number": 2, "reader_learns": "大潮也许会早到"}]
    assert keep_told(project, after, before) == [after[0], before[1]]
    moved = [{"number": 1, "reader_learns": TOLD}, {"number": 2, "reader_learns": "他欠着钱"}]
    assert keep_told(project, moved, before) == moved


def test_a_chapter_gets_it_as_a_task_as_long_as_no_page_has_told_it():
    assert danger_task(_tide(), 0) == ""
    task = danger_task(_tide(), 1)
    assert PASSAGE in task and "谁会在那里" in task
    assert danger_task(_tide(), 1, TOLD) == "", "the route tells it already"
    assert danger_task(_tide(routes={3: TOLD}), 1) == "" and danger_task(_tide(routes={3: TOLD}), 2) == task
    assert danger_task(_tide(told={2: "他算过，八月十八的大潮要早一个多时辰。"}), 3) == ""
    project = _tide()
    project["chapters"][1]["plan"] = {"danger": task}
    assert danger_task(project, 3) == "" and danger_task(project, 4) == task
    project["chapters"][4]["plan"] = {"danger": task}
    assert danger_task(project, 7) == "", "twice is enough"


# -- what the reader is about to forget ------------------------------------------

def _anchored(count: int, *anchors: tuple[str, str, tuple[int, ...]]) -> dict:
    project = _project(count)
    project["planning"]["master"]["reader_anchors"] = [{"text": text, "words": [word]} for text, word, _told in anchors]
    for _text, word, told in anchors:
        for number in told:
            project["chapters"][number - 1]["content"] += f"他想起{word}。"
    return project


def test_what_has_been_away_longest_is_asked_for_and_no_longer_offered():
    project = _anchored(8, ("衣里半块木牌", "宇十七", (2,)), ("四十贯的债", "四十贯", (1,)), ("左眼看不见的老人", "左眼", (8,)))
    due = anchor_due(project, 8)
    assert due["text"] == "四十贯的债" and reminders(project, 8, due) == ["衣里半块木牌"]
    assert render_quiet_anchors(project, 8, due).splitlines()[0] == "- 【本章必须碰到，排进其中一场】四十贯的债（第1章以后没再提）"
    # What the chapter does anyway comes back by itself.
    assert anchor_due(project, 8, "廖三来讨四十贯")["text"] == "衣里半块木牌"
    # Asked for lately and told in words nobody can look for: the next one.
    project["chapters"][6]["plan"] = {"recall": anchor_task(due)}
    assert anchor_due(project, 8)["text"] == "衣里半块木牌"
    assert anchor_due(_anchored(5, ("四十贯的债", "四十贯", (1,))), 5) is None, "four chapters are not long"
    contract = build_contract({"plan": {**_plan(), "recall": anchor_task(due)}, "route": {}})
    told, = [item["text"] for item in contract["tasks"] if item["kind"] == "读者快忘了"]
    assert told.startswith("四十贯的债（第1章以后没再提") and "已经了结的就写它留下了什么" in told
    assert anchor_task(None) == "" and anchor_due(project, 0) is None


def _owing(count: int, *told: int) -> dict:
    """A debt the author put at forty strings, and what has become of it since."""
    project = _anchored(count, ("四十贯的债月底到期", "四十贯", (1,)), ("衣里半块木牌", "宇十七", (2, count)))
    entry = {"code": "K1", "what": "还廖三的四十贯", "who": "宋九", "to": "廖三", "due": "", "set_chapter": 1, "set_date": ""}
    project["memory"]["matters"] = [
        {**entry, "status": "open", "progress": "", "chapter_number": 1},
        {**entry, "status": "done", "progress": "旧据划销，新据重定三十六贯；先交十册", "chapter_number": 3},
        {"code": "K2", "what": "新据按月抵四十贯余下的数", "status": "open", "progress": "两册没核过，这月不抵。", "chapter_number": 4},
        {"code": "K3", "what": "台口的灯", "status": "open", "progress": "灯坏了三十六盏", "chapter_number": 4},
    ]
    for number in told:
        project["chapters"][number - 1]["content"] += "廖三要那三十六贯。"
    return project


def test_a_matter_that_has_moved_on_is_asked_for_as_it_stands():
    """四十贯 had been settled as 三十六贯 in chapter nine; chapter seventeen was asked for the author's sentence, and the collector named the old sum."""
    project = _owing(8)
    due = anchor_due(project, 8)
    now = "第3章，旧据划销，新据重定三十六贯；先交十册；第4章，两册没核过，这月不抵"
    assert due["text"] == "四十贯的债月底到期" and due["now"] == now and "三十六贯" in due["words"] and "十册" not in due["words"]
    task = anchor_task(due)
    assert task.startswith("四十贯的债月底到期（第1章以后没再提") and f"和前面那句对不上的以这个为准：{now}）" in task
    assert now in render_quiet_anchors(project, 8, due).splitlines()[0]
    assert reminders(project, 8) == [f"四十贯的债月底到期（如今是这样，和前面那句对不上的以这个为准：{now}）"]
    # The page may call it by today's figure: that is the same debt.
    assert quiet_anchors(_owing(8, 7), 8) == [] and anchor_due(_owing(8, 7), 8) is None
    # Before chapter three it stood as the author had written it.
    assert anchor_today(project, 2, {"text": "四十贯", "words": ["四十贯"]}) == {"text": "四十贯", "words": ["四十贯"], "now": ""}
    # What was offered with its state counts as offered: next time it is the turn of the other.
    offered = reminders(project, 8)
    project["planning"]["master"]["reader_anchors"][1]["words"] = ["没人提的木牌"]
    project["chapters"][0]["content"] = project["chapters"][0]["content"].replace("四十贯", "那笔钱")
    assert [item["text"] for item in quiet_anchors(project, 8)] == ["四十贯的债月底到期", "衣里半块木牌"]
    project["chapters"][6]["plan"] = {"reminders": offered}
    assert [item["text"] for item in quiet_anchors(project, 8)] == ["衣里半块木牌", "四十贯的债月底到期"]


def test_the_writer_and_the_judges_get_the_state_of_today_with_it():
    project = _owing(8)
    plan = {**_plan(), "recall": anchor_task(anchor_due(project, 8))}
    task, = [task for task in reader_tasks(project, 8, {"plan": plan}) if task.text.startswith("四十贯的债")]
    assert "如今是这样：第3章，旧据划销，新据重定三十六贯" in task.text
    assert task.told("他欠着三十六贯") and not task.told("他欠着一笔债")
    assert "三十六贯" in render_contract({"plan": plan, "route": {}})


def test_an_anchor_is_found_without_its_gloss_and_counts_once():
    """一个多时辰（十一刻） stood on no page of the book, was offered in every chapter, and took the turn of the lead's own trade."""
    project = _anchored(7, ("大潮早来", "大潮", (6,)), ("他原是观测员", "观测员", (1,)))
    anchors = project["planning"]["master"]["reader_anchors"]
    anchors[0]["words"] += ["一个多时辰", "八月十八"]
    anchors.insert(0, {"text": "实际大潮早来一个多时辰（十一刻）", "words": ["一个多时辰（十一刻）"]})
    assert [item["text"] for item in quiet_anchors(project, 7)] == ["他原是观测员"]
    assert anchor_due(project, 7)["text"] == "他原是观测员"
    anchors[1]["words"] = ["大潮"]
    assert quiet_anchors(project, 7)[0] == {
        "text": "实际大潮早来一个多时辰（十一刻）", "last_chapter": 0, "words": ["一个多时辰"], "now": "",
    }


def test_what_no_cut_may_take_off_a_page_is_known_to_the_program():
    """三千民夫和满城百姓都上塘 was struck out: a reader of one chapter only knows that it had been said."""
    project = _tide()
    project["planning"]["master"]["reader_anchors"] = [{"text": "他原在潮位站干了十四年", "words": ["潮位站"]}]
    kept = kept_in_mind(project)
    assert [item["text"] for item in kept] == ["他原在潮位站干了十四年", PASSAGE]
    lost, left = "日间有人说过，八月十八天字塘祭潮，三千民夫和满城百姓都上塘。", "日间有人说过，八月十八天字塘祭潮。"
    assert _forgotten(lost, left, kept) == PASSAGE and not _forgotten("日间有人说过，八月十八天字塘祭潮。", "", [kept[0]])
    # What weighs on the lead is one matter, whoever wrote it down, and any of its words calls it to mind.
    project["characters"][0].update(name="孟川", role="主角", aliases=["宋九"], secrets="六年前他晚报了二十分钟，老梁没能撤下来")
    project["planning"]["master"]["reader_anchors"] = [{"text": "他晚报二十分钟，老梁没撤下来", "words": ["二十分钟", "风暴潮"]}]
    past = kept_in_mind(project)[0]
    assert past["text"] == "他晚报二十分钟，老梁没撤下来" and {"二十分钟", "风暴潮", "六年前", "老梁"} == set(past["words"])
    told = "六年前他也盯着一行数，等核完，晚了二十分钟，老梁没撤下来。"
    assert _forgotten(told, "", [past]) and not _forgotten(told, "六年前他也盯着一行数。", [past])
    assert kept_in_mind({"planning": {"master": {}}, "characters": [], "chapters": []}) == []


def test_what_the_lead_used_to_be_comes_back_sooner_than_the_rest():
    """Six chapters with a stick of incense, and not one thought of the gauge he had read for fourteen years."""
    def book(*told: int) -> dict:
        project = _anchored(8, ("四十贯的债", "四十贯", (1,)), ("他原在潮位站干了十四年", "潮位站", told))
        project["production_spec"] = "孟川，海边潮位站的观测员。他醒来时成了潮房的书手宋九，欠赌坊四十贯。"
        project["characters"][0].update(
            name="孟川", role="主角", aliases=["宋九"], description="孟川三十七岁，在海边潮位站干了十四年。他醒来时成了书手宋九，欠赌坊四十贯。",
        )
        return project

    project = book(1, 5)
    assert anchor_due(project, 8)["text"] == "他原在潮位站干了十四年", "away for three chapters, and before the debt that has been away for seven"
    assert anchor_due(project, 7)["text"] == "四十贯的债"
    project["chapters"][6]["plan"] = {"recall": anchor_task(anchor_due(project, 8))}
    assert anchor_due(project, 8)["text"] == "四十贯的债"
    # A lead who has always been himself is asked in his turn.
    assert anchor_due({**book(1, 5), "production_spec": "孟川在潮位站干了十四年，欠赌坊四十贯。"}, 8)["text"] == "四十贯的债"


def test_what_no_page_has_told_waits_for_the_chapter_that_will():
    project = _anchored(6, ("半块木牌", "宇十七", ()))
    assert anchor_due(project, 2) is None and anchor_due(project, 3)["last_chapter"] == 0
    project["planning"]["volumes"] = [{"chapters": [{"number": 6, "goal": "钟四娘认出宇十七"}], "beats": []}]
    assert anchor_due(project, 3) is None and anchor_due(project, 6) is not None
    # The lead's own past has a rule of its own.
    project["characters"][0] |= {"importance": "main", "secrets": "六年前他晚了二十分钟，老梁没能撤下来。"}
    project["planning"]["master"]["reader_anchors"] = [{"text": "老梁的事", "words": ["老梁"]}]
    assert anchor_due(project, 6) is None


def test_the_planner_hears_of_it_and_the_plan_carries_it():
    project = _tide(5)
    project["planning"]["volumes"][0]["chapters"] = []
    asked = []

    def planned(book: dict, fails: bool = False) -> dict:
        async def completion(_settings, messages, **_options):
            asked.append(str(messages[-1]["content"]))
            if fails:
                raise ValueError("模型没有回答")
            return _plan(chapter_type="setup"), []

        handlers = build_planning_handlers(
            find_chapter_callback=lambda _book, _id: (5, _book["chapters"][5]),
            indexed_retrieval_callback=lambda *_args: [], structured_completion_callback=completion,
        )
        return asyncio.run(handlers.chapter_plan(ChapterActionRequest(project=book, chapter_id="next", instruction="", config={
            "plan_review": False, "plan_facts": False, "tell_apart": False,
        })))

    plan = planned(project)
    assert plan["danger"].startswith("全书最大的危险") and plan["recall"] == "" and f"【本章还要让读者弄明白】\n    {plan['danger']}" in asked[-1]
    assert planned(project, fails=True)["danger"] == plan["danger"]
    project["chapters"][3]["content"] += TOLD + "。"
    project["planning"]["master"]["reader_anchors"] = [{"text": "半块木牌", "words": ["宇十七"]}]
    plan = planned(project)
    assert plan["danger"] == "" and plan["recall"].startswith("半块木牌") and "【本章必须碰到，排进其中一场】半块木牌" in asked[-1]
    assert "半块木牌" not in plan["reminders"]
    text = render_contract({"plan": plan, "route": {"reader_learns": TOLD}})
    assert f"读者要知道：{TOLD}" in text and "视角人物自己心里可以清楚" in text
    # What was only meant for the opening no longer holds the sixth chapter back.
    assert "没有另外写，照本章路线走" in asked[-1]
    project["current_focus"] = "前三章只推进：廖三上门；宋九醒来。暂不让他开始量水。人物少说话。"
    planned(project)
    assert "【近期焦点】\n    人物少说话。\n" in asked[-1] and "暂不让他开始量水" not in asked[-1] and "廖三上门" not in asked[-1]


# -- a volume that stands still ---------------------------------------------------

def _sheet(*events: str) -> list[dict]:
    return [{"number": number, "event": text, "reader_learns": "", "covers": []} for number, text in enumerate(events, start=1)]


def test_one_demand_may_not_fill_a_volume():
    still = _sheet(
        "钟四娘要他先给手印一个说法才肯合作", "宋九在滩上量水", "钟四娘仍以手印为条件", "钟四娘还是要手印的说法，不肯交出木牌", "他摸黑上台",
        "钟四娘不松口，手印的事没有说法就不谈",
    )
    problem, = stalemates(still, ["钟四娘", "韩敬斋"])
    assert problem.startswith("第 1、3、4、6 章都停在钟四娘为“手印”不肯让步") and "最多留 3 章" in problem
    assert stalemates(still[:5], ["钟四娘"]) == [] and stalemates(still, []) == []
    moving = _sheet("钟四娘要他先给手印一个说法", "钟四娘当众按下新的手印", "韩敬斋不肯停工", "钟四娘拒收银子", "廖三仍来讨债")
    assert stalemates(moving, ["钟四娘", "韩敬斋", "廖三"]) == []


def test_an_answer_and_the_turn_it_brings_are_one_scene():
    duties = [
        {"code": "M1", "kind": "M", "question": "另外半块木牌在谁手里", "revealed": "yes", "text": "",
         "truth": "钟四娘从死去兄弟的衣里拆出木牌，约他上望潮台问旧事，两半对上断口"},
        {"code": "T1", "kind": "T", "text": "夜里钟四娘约他上望潮台，他拿出半块木牌，和她手里的对上断口"},
        {"code": "T2", "kind": "T", "text": "塘脚渗水，他带人堵住"},
    ]
    beats = _sheet("甲", "乙", "丙", "丁", "戊")
    beats[1]["covers"], beats[2]["covers"], beats[3]["covers"] = ["M1"], ["T1"], ["T2"]
    problem, = split_events(beats, duties, set())
    assert problem.startswith("第 2 章揭开的谜团") and "M1 和 T1 排进同一章" in problem
    beats[2]["covers"], beats[1]["covers"] = [], ["M1", "T1"]
    assert split_events(beats, duties, set()) == [], "one chapter is where they belong"
    beats[1]["covers"], beats[4]["covers"] = ["M1"], ["T1"]
    assert split_events(beats, duties, set()) == [], "far apart it is a consequence"


# -- a proxy that waited in vain ---------------------------------------------------

@pytest.mark.parametrize("status", [524, 529])
def test_a_gateway_timeout_is_tried_again(transport, monkeypatch, status):  # noqa: F811
    requests = []

    async def at_once(_seconds):
        return None
    monkeypatch.setattr(llama_client.asyncio, "sleep", at_once)

    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(status)
        return httpx.Response(200, json={"choices": [{"message": {"content": "雨停了。"}, "finish_reason": "stop"}]})
    transport(handler)
    settings = {"model": "test", "base_url": "http://model.test/v1"}
    assert asyncio.run(llama_client.chat_once(settings, [{"role": "user", "content": "写一句"}])) == "雨停了。" and len(requests) == 2


# -- the first page and the last days before the end ---------------------------------

def test_waking_up_as_somebody_else_fills_the_first_scene():
    project = _project(1)
    project["production_spec"] = "现代人孟川醒来时成了潮房的书手宋九，人人当他是混日子的。"
    project["characters"][0] |= {"name": "孟川", "aliases": ["宋九"], "importance": "main"}
    project["planning"]["volumes"] = [{"beats": [], "chapters": [{"number": 1, "goal": "宋九在潮房醒来，用左手记下第一组潮时"}]}]
    note, task = past_note(project, 0), past_task(project, 0, {"pov_character": "宋九"})
    assert note.startswith("他第一次明白自己成了宋九") and "写够一整场" in note and "第一个怕的是什么" in task
    assert "从什么样的地方来" in note and "从什么样的地方来" in task, "one draft only hinted at it, and the reader could not know"
    assert all(part in task for part in ("最后记得的是什么", "还回不回得去", "拿定主意先照宋九活下去")), "half a clause of fright, and then he sat down to work"
    assert past_task(project, 0, {"pov_character": "廖三"}) == "" and past_note(project, 1) == ""
    project["planning"]["volumes"][0]["chapters"][0]["goal"] = "宋九来潮房已经三个月，今天换了新上司"
    assert past_note(project, 0) == past_task(project, 0, {}) == "", "it happened before the book begins"


def test_the_last_days_before_the_end_have_a_chapter():
    finale = Finale(date="定波七年八月十八", event="大潮", climax=5, after=(6, 7))
    dates = ["七月初一", "七月十九", "七月廿九", "八月初五", "八月十八", "八月二十", "八月廿三"]
    beats = [{"number": number, "date": f"定波七年{day}", "event": "", "covers": []} for number, day in enumerate(dates, start=1)]
    problem, = finale_problems(beats, finale)
    assert "第 4 章（定波七年八月初五）到定波七年八月十八隔了 13 天" in problem
    beats[3]["date"] = "定波七年八月十五"
    assert finale_problems(beats, finale) == []
