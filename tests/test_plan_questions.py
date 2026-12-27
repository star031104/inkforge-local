"""Somebody hears the plan told from beginning to end and asks what he cannot get over; the answer has to stand in the plan."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from app.director import master
from app.planning import prompts
from app.planning.answers import figures_told_early
from app.planning.core_facts import rewrite_bible
from app.planning.plan_questions import ROUNDS, plan_rows, question_plan, said_once, usable_questions
from app.planning.volume_agree import agree_volumes, rewrite_volumes, volume_rows

BIBLE = {
    "main_plot": "五月初三，宋九醒来。七月初八，宋九对出缺的三页。八月初五，钟四娘点出一百一十八人。",
    "past": "定波四年塘垮，韩敬斋把死数压成三十一人。", "ending_state": "塘守住了。",
    "mystery_answers": [
        {"question": "缺的三页写了什么？", "truth": "写着那天的潮时和收尸的点数。", "reveal": "宋九从剩下的纸茬对出三页内容。", "reveal_chapter": 12},
        {"question": "死了多少人？", "truth": "一百一十八人。", "reveal": "钟四娘当面点结。", "reveal_chapter": 20},
    ],
}
VOLUMES = [
    {
        "id": "v1", "chapter_start": 1, "chapter_end": 15, "goal": "量满十五天。", "synopsis": "宋九对出三页。他把抄本交给裴让之。", "beats": [{"number": 1}],
        "turning_points": ["七月初八，宋九从纸茬对出缺页所记的潮时和点数一百一十八，当场写出。", "七月廿六，宋九把私记的抄本交给裴让之，换来缺页登记。"],
    },
    {"id": "v2", "chapter_start": 16, "chapter_end": 30, "goal": "报潮。", "synopsis": "钟四娘点结。", "beats": [{"number": 16}], "turning_points": ["八月初五，钟四娘点出一百一十八人。"]},
]
PROJECT = {"settings": {}, "production_spec": "私自推算潮时，查实杖八十。", "characters": [{"name": "宋九"}, {"name": "裴让之", "secrets": "他是来查错的"}], "planning": {}}
SPARED = {
    "code": "1.turning_points.2", "quote": "宋九把私记的抄本交给裴让之",
    "ask": "私记就是罪证，巡使拿到手，为什么当天不拿他？", "why": "查实杖八十，后面大半个月却没有人来拿他。",
}
STUB = {
    "code": "1.turning_points.1", "quote": "宋九从纸茬对出缺页所记的潮时和点数一百一十八",
    "ask": "只剩一点纸茬，他怎么看得出三页里全部的数？", "why": "撕掉的纸上写着什么，他没有见过。",
}


def _hear(*turns, volumes=None, bible=None, project=None):
    """``(bible, volumes, notes, what was asked)`` after the given answers of the model, one for each call."""
    asked, waiting = [], list(turns)

    async def completion(_settings, messages, **options):
        asked.append((messages[0]["content"], messages[-1]["content"], options))
        answer = waiting.pop(0) if waiting else {"questions": []}
        if isinstance(answer, Exception):
            raise answer
        return answer, []

    bible, told, notes = asyncio.run(question_plan(project or PROJECT, bible or BIBLE, VOLUMES if volumes is None else volumes, completion))
    return bible, told, notes, asked


def test_the_answers_to_his_questions_stand_in_the_plan():
    bible, volumes, notes, asked = _hear(
        {"questions": [STUB, SPARED]},
        {"answers": [
            {"number": 1, "settled": "", "answer": "他只对得出三页各记哪一样。", "edits": [
                {"code": "1.turning_points.1", "quote": "从纸茬对出缺页所记的潮时和点数一百一十八", "rewrite": "七月初八，宋九照前后两年的旧簿对出缺的三页各该记哪一样，写着多少，一个字也没有留下。"},
                {"code": "answer1.reveal", "quote": "宋九从剩下的纸茬对出三页内容", "rewrite": "宋九照前后两年的旧簿对出三页各该记哪一样，写着多少要等钟四娘点结。"},
                {"code": "9.synopsis.9", "quote": "没有这一行", "rewrite": "没有这一行，也就改不了它。"},
            ]},
            {"number": 2, "settled": "", "answer": "巡使留着他有用。", "edits": [
                {"code": "1.turning_points.2", "quote": "换来缺页登记", "rewrite": "换来缺页登记；裴让之把抄本压在自己案上，叫他接着量到八月十八，量不准再拿他。"},
                {"code": "1.turning_points.1", "quote": "一个字也没有留下", "rewrite": "七月初八，同一行又改一次，后一次不算数，免得把前一次改好的冲掉。"},
            ]},
        ]},
    )
    assert volumes[0]["turning_points"] == [
        "七月初八，宋九照前后两年的旧簿对出缺的三页各该记哪一样，写着多少，一个字也没有留下。",
        "七月廿六，宋九把私记的抄本交给裴让之，换来缺页登记；裴让之把抄本压在自己案上，叫他接着量到八月十八，量不准再拿他。",
    ]
    assert bible["mystery_answers"][0]["reveal"].startswith("宋九照前后两年") and BIBLE["mystery_answers"][0]["reveal"].startswith("宋九从剩下")
    assert volumes[1] == VOLUMES[1] and VOLUMES[0]["turning_points"][0].endswith("当场写出。"), "the plan handed in is left alone"
    assert len(notes) == 2 and all("写进大纲" in note for note in notes) and "写进大纲 2 处" in notes[0]
    first, answer, again = (text for _system, text, _options in asked)
    assert "从前的事：定波四年塘垮" in first and "到第 12 章才揭开。问的是：缺的三页写了什么？）\n[answer1.truth] 谜底：写着" in first and "他是来查错的" in first
    assert "1. 只剩一点纸茬" in answer and "[1.turning_points.2]“宋九把私记的抄本交给裴让之”" in answer
    assert "写进大纲的答复】\n- 问：只剩一点纸茬" in again and "答：巡使留着他有用。" in again and "一个字也没有留下" in again, "he hears the plan as it has become"
    assert [line.partition("答：")[2] for line in bible["explained"]] == ["他只对得出三页各记哪一样。", "巡使留着他有用。"]


def test_no_line_is_lost_when_a_rewrite_has_more_sentences_than_the_line_had():
    """三月初一 was cut in two by its semicolon, and the reason meant for 三月初四 overwrote 三月初三."""
    days = "三月初一他进城。三月初二他病倒。三月初三老人死了。三月初四他说出实情。"
    changes = [
        {"code": "main_plot.1", "before": "三月初一他进城。", "after": "三月初一他进城；城门口没有人认得他。他很高兴"},
        {"code": "main_plot.4", "before": "三月初四他说出实情。", "after": "三月初四他说出实情，因为老人死了，再没有人会受牵连"},
        {"code": "main_plot.2", "before": "三月初二他病倒。", "after": "三月初二他病倒；谁也不肯开门"},
    ]
    told = "三月初一他进城；城门口没有人认得他。他很高兴。三月初二他病倒；谁也不肯开门。三月初三老人死了。三月初四他说出实情，因为老人死了，再没有人会受牵连。"
    assert rewrite_bible({"main_plot": days}, changes)["main_plot"] == told
    lines = [{**change, "code": f"1.{change['code'].replace('main_plot', 'synopsis')}"} for change in changes]
    assert rewrite_volumes([{"synopsis": days}], lines) == [{"synopsis": told}]
    bible, _volumes, _notes, _asked = _hear(
        {"questions": [{**SPARED, "code": "main_plot.1", "quote": "宋九醒来"}, {**STUB, "code": "main_plot.3", "quote": "钟四娘点出一百一十八人"}]},
        {"answers": [
            {"number": 1, "answer": "", "edits": [{"code": "main_plot.1", "quote": "宋九醒来", "rewrite": "五月初三，宋九醒来；谁也没有去叫大夫。"}]},
            {"number": 2, "answer": "", "edits": [{"code": "main_plot.3", "quote": "钟四娘点出一百一十八人", "rewrite": "八月初五，钟四娘点出一百一十八人，因为塘要停修了。"}]},
        ]},
    )
    assert bible["main_plot"] == "五月初三，宋九醒来；谁也没有去叫大夫。七月初八，宋九对出缺的三页。八月初五，钟四娘点出一百一十八人，因为塘要停修了。"


def test_one_reason_is_written_once_in_a_volume():
    why = "；他怕豆子断了灯油口粮，又没有实证，一直不敢开口"

    def told(code, line, after=None):
        return {"code": code, "before": line, "after": after or line + why}

    edits = [
        told("main_plot.3", "八月十六崔守拙说出是谁推的"), told("1.ending_state.2", "崔守拙不提旧事"),
        told("2.synopsis.4", "崔守拙说出是谁推了宋九"), told("2.turning_points.4", "八月十六，崔守拙当场说出是谁推了宋九"),
        told("2.must_keep.1", "钟四娘到场点结", "钟四娘到不了场，改由她的弟弟点结"),
    ]
    assert [item["code"] for item in said_once(edits)] == ["1.ending_state.2", "2.turning_points.4", "2.must_keep.1"]


def test_a_figure_that_is_out_before_its_answer_is_asked_about():
    assert figures_told_early(["缺页写了什么？", "死了多少人？"], {1: "收尸点数一百一十八，八月十八交接。", 2: "死了一百一十八人，官报三十一人。"}, {1: 12, 2: 20}) == [(1, 2, "一百一十八")]
    assert figures_told_early(["死了多少人？", "谁推的？"], {1: "一百一十八人。", 2: "一百一十八人的账。"}, {1: 12, 2: 20}) == []
    early = {**BIBLE, "mystery_answers": [{**BIBLE["mystery_answers"][0], "truth": "写着那天的潮时和收尸点数一百一十八。"}, BIBLE["mystery_answers"][1]]}
    small = {"code": "answer1.truth", "quote": "收尸点数一百一十八", "rewrite": "写着那天的潮时，还有一页收尸的点数，数目撕走了。"}
    bible, _volumes, notes, asked = _hear({"questions": []}, {"answers": [{"number": 1, "answer": "他只看得出少了一页点数。", "edits": [small]}]}, bible=early)
    assert "1. “一百一十八”要到第 20 章才坐实" in asked[1][1] and "1.turning_points.1" in asked[1][1]
    assert bible["mystery_answers"][0]["truth"] == small["rewrite"] and "写进大纲 1 处" in notes[0]


def test_the_world_book_is_told_with_the_plan_and_what_is_settled_binds_the_next_reading():
    world = [
        {"title": "尺度", "content": "一时辰八刻", "source": "scales"}, {"title": "铜牌", "content": "只有三块"}, {"title": "作者写明", "content": "原文", "source": "author"},
        {"title": "为什么一向没有人说破", "content": "说了就是私潮，杖八十。", "source": "affair"},
    ]
    _bible, _volumes, _notes, asked = _hear({"questions": []}, project={**PROJECT, "world_entries": world})
    assert "【世界书】\n- 为什么一向没有人说破：说了就是私潮，杖八十。\n- 铜牌：只有三块\n" in asked[0][1]
    shown = []

    async def completion(_settings, messages, **_options):
        shown.append(messages[-1]["content"])
        return {"conflicts": []}, []

    asyncio.run(agree_volumes(PROJECT, {**BIBLE, "explained": ["问：为什么不拿他？答：留着他量到八月十八。"]}, VOLUMES, completion))
    assert "【有人问过、已经定下来的】\n- 问：为什么不拿他？答：留着他量到八月十八。" in shown[0]
    assert len(volume_rows(VOLUMES)) > 5


def test_a_question_the_plan_has_answered_changes_nothing():
    _bible, volumes, notes, asked = _hear(
        {"questions": [SPARED]}, {"answers": [{"number": 1, "settled": "他是来查错的", "answer": "他要的是对得上的数。", "edits": []}, {"number": 7, "edits": []}]},
    )
    assert volumes == VOLUMES and notes == [] and len(asked) == 2, "nobody asks again when nothing has changed"


def test_he_has_to_point_at_the_line_that_made_him_ask():
    rows = plan_rows(BIBLE, VOLUMES)
    assert [item["ask"] for item in usable_questions({"questions": [SPARED, {**STUB, "quote": "大纲里没有的话"}, {**SPARED, "ask": "为什么？"}]}, rows)] == [SPARED["ask"]]
    assert usable_questions({"questions": "没有"}, rows) == [] == usable_questions(None, rows)
    alone = plan_rows(BIBLE, [])
    assert any(code.startswith("ending_state") for code, _label, _text in alone) and not any(code.startswith("ending_state") for code, _label, _text in rows)


def test_what_the_bracket_says_of_a_chapter_can_be_asked_about():
    bound = "第10章事件（定波七年七月初十；这一章必须写成：钟四娘拿前两回小潮（六月里的两次）水痕验过他报得早）"
    rows = [("10.scene", "第10章现场", "旧闸口的石阶"), ("10.event", bound, "宋九劝钟四娘停工，她当场照做"), ("11.event", "第11章事件", "廖三来收账")]
    small = {"code": "10.event", "quote": "钟四娘拿前两回小潮（六月里的两次）水痕验过他", "ask": "前两回小潮是哪天的事，前面哪一章讲过？", "why": "没有讲过。"}
    steps = {"code": "[10.event]", "quote": "旧闸口的石阶", "ask": "石阶在水底下，他站在哪里记？", "why": "潮水没过它。"}
    asked = usable_questions({"questions": [small, steps, {**steps, "code": "11.event"}, {**steps, "code": "第三场"}]}, rows)
    assert [item["code"] for item in asked] == ["10.event", "10.scene", "10.scene"], "and a line next to the named one is found by its words"


def test_a_plan_nobody_could_listen_to_stays_as_it_was():
    bible, volumes, notes, asked = _hear(ValueError("断了"))
    assert bible == BIBLE and volumes == VOLUMES and len(asked) == 1 and "没有人把大纲从头听一遍" in notes[0]
    many = [{"questions": [SPARED]}, {"answers": [{"number": 1, "settled": "", "answer": "", "edits": [{"code": "1.goal.1", "quote": "量满十五天", "rewrite": "量满十五天，一天也不许断。"}]}]}]
    assert len(_hear(*many, many[0], {"answers": [{"number": 1, "answer": "", "edits": [{"code": "2.goal.1", "quote": "报潮", "rewrite": "把潮时当面报上去。"}]}]}, many[0])[3]) == 2 * ROUNDS


def test_a_plan_from_before_is_heard_once_before_its_first_chapter_is_laid_out(monkeypatch):
    saved = {"project": {"id": "p", "planning": {"master": {**BIBLE, "full_outline": "旧的"}, "volumes": VOLUMES}, "outline": "旧的"}}
    heard: list[str] = []

    def keep(_id, project, reason):
        saved["project"] = project
        return project

    async def questions(_project, bible, volumes):
        heard.append("questions")
        return bible, [{**volumes[0], "goal": "量满十五天，把误差收到一刻。"}, volumes[1]], ["听众追问“为什么”，写进大纲 1 处：……"]

    async def agree(_project, _bible, volumes, fresh):
        heard.append("volumes")
        assert list(fresh) == ["量满十五天，把误差收到一刻。"], "the reading is told which lines have just been settled"
        return volumes, []

    async def table(_project):
        return None, []

    found: dict = {}
    ctx = SimpleNamespace(
        store=SimpleNamespace(get=lambda _id: saved["project"], save=keep), director_question_plan=questions, director_agree_volumes=agree, director_scales=table,
        _save_director_task=lambda task, *_args: task, _director_event=lambda *_args: None, _director_full_outline=lambda volumes: volumes[0]["goal"],
        register=lambda *functions: found.update({function.__name__: function for function in functions}),
        **dict.fromkeys((
            "director_affair", "director_master_bible", "director_card_answers", "director_voices", "director_master_contract", "director_master_volume_core",
            "director_master_volume_details", "director_plan_chapter_route", "director_read_routes", "director_volume_beats", "_record_planning_debt",
        )),
    )
    monkeypatch.setattr(master, "_audit_route_checkpoint_prefix", lambda *_args: (_ for _ in ()).throw(InterruptedError))
    master.install(ctx)
    task = {"project_id": "p", "route_checkpoints": {"v1": [{"number": 1}], "v2": [{"number": 16}]}}
    for _turn in range(2):
        try:
            asyncio.run(found["_run_volumes_phase"](task, {}))
        except InterruptedError:
            pass
    first, second = saved["project"]["planning"]["volumes"]
    assert heard == ["questions", "volumes"] and task["plan_heard"], "a pause does not have it told again"
    assert "beats" not in first and second["beats"] and task["route_checkpoints"] == {"v2": [{"number": 16}]}, "what hangs on lines that changed is laid out anew"
    assert saved["project"]["outline"] == saved["project"]["planning"]["master"]["full_outline"] == "量满十五天，把误差收到一刻。"


def test_the_two_prompts_name_no_book():
    for text in (prompts.DIRECTOR_PLAN_QUESTIONS_PROMPT, prompts.DIRECTOR_PLAN_ANSWERS_PROMPT):
        assert not [word for word in ("潮", "塘", "书手", "盐户", "宋九", "鼓", "账") if word in text]
