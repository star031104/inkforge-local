"""Chapter contract, plan review, story digests, thread limits and literary notes."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.api import container
from app.director.arc_upkeep import run_arc_upkeep
from app.director.draft_choice import keep_first_draft
from app.director.prose import PROSE_THINKING_TOKENS, _by_scene, scene_instruction
import app.director.service as director_runtime
from app.planning.plan_review import improve_plan, review_plan, scene_beat
from app.review.literary_review import literary_advice, review_chapter
from app.review.memory_settlement import _apply_director_memory
from app.storage.project_store import ProjectStore
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_contract import build_contract, contract_report, render_contract, unfinished_items
from app.story.chapter_moves import overused_means, render_recent_moves
from app.story.evidence import resolve_status_quotes
from app.story.focus import active_guidance, chinese_number, opening_focus
from app.story.memory import render_thread_agenda, select_thread_agenda
from app.story.memory_integrity import derive_story_so_far
from app.story.scales import SOURCE, TITLE
from app.story.story_digest import arc_ranges, pending_digests, store_digest, valid_digest
from app.story.temporal_context import chapter_context
from app.story.thread_ledger import merge_duplicate_threads, new_thread_allowance, same_thread
from app.writing.context_builder import build_prompt
from app.writing.requests import ChapterActionRequest
from tests.test_round3_runtime_director import BODY, _install_fakes, _start, _three_chapter_project

SCENES = [
    {"place": "仓廪", "want": "看到底册", "obstacle": "仓吏拦门", "choice": "当众报出亏空数目", "outcome": "仓吏被迫开门"},
    {"place": "后堂", "want": "保住证人", "obstacle": "县令要交人", "choice": "用自己的前程作保", "outcome": "证人留下，他被停职"},
]


def _project(count: int = 3, **extra) -> dict:
    chapters = [
        {
            "id": f"c{number}", "title": f"章{number}", "content": f"第{number}章正文。" * 30,
            "summary": f"第{number}章里陈默做了第{number}件事，并付出了代价。" * 3,
        }
        for number in range(1, count + 1)
    ]
    return ensure_project_defaults({"id": "p", "title": "书", "chapters": chapters, **extra})


def _thread(title: str, **extra) -> dict:
    return {"id": title, "title": title, "status": "open", "stakeholders": ["陈默"],
            "created_chapter_number": 1, "last_advanced_chapter": 1, **extra}


# -- contract ---------------------------------------------------------------

def test_writer_and_critic_read_the_same_contract(monkeypatch, tmp_path):
    project = _project(2)
    project["chapters"][1].update(
        content="", route={"goal": "旧目标", "must_avoid": ["不得杀人"]},
        plan={"goal": "拿到底册", "key_choice": "交出前程换证人", "turning_point": "县令翻脸",
              "ending_hook": "证人留下", "hard_facts": ["亏空一千石"], "may_defer": ["李斯的回信"]},
    )
    contract = render_contract(project["chapters"][1])
    assert "C1 目标：拿到底册" in contract and "C2 关键选择：交出前程换证人" in contract
    assert "亏空一千石" in contract and "不得杀人" in contract and "旧目标" not in contract

    prompt = build_prompt(project, {"chapter_id": "c2", "mode": "instruction"})
    assert contract in prompt.messages[-1]["content"]

    seen: list[str] = []

    async def completion(_settings, messages, **_kwargs):
        seen.append(messages[-1]["content"])
        return {"issues": [], "contract_status": [
            {"id": "C1", "status": "done", "evidence_ids": ["P1-S1"]}, {"id": "C2", "status": "done"},
        ]}, []

    monkeypatch.setattr(container, "store", ProjectStore(tmp_path / "audit.db"))
    monkeypatch.setattr(container, "run_structured_completion", completion)
    result = asyncio.run(container.chapter_audit(ChapterActionRequest(
        project=project, chapter_id="c2", draft="陈默推门拿起底册。" + BODY,
        config={"critic_budget": "full"},
    )))
    assert any(contract in text for text in seen)
    report = {item["id"]: item for item in result["contract_report"]}
    assert report["C1"]["status"] == "done" and report["C1"]["quote"].startswith("陈默推门")
    # "Done" without a sentence that shows it is only a claim.
    assert report["C2"]["status"] == "partial"


def test_stale_plan_yields_to_the_newer_route():
    chapter = {"plan": {"goal": "旧"}, "route": {"goal": "新"}, "plan_stale": {"reason": "rolling_replan"}}
    assert build_contract(chapter)["tasks"][0]["text"] == "新"
    chapter.pop("plan_stale")
    assert build_contract(chapter)["tasks"][0]["text"] == "旧"


def test_unfinished_contract_items_become_revision_instructions():
    chapter = {"plan": {"goal": "拿到底册", "ending_hook": "证人留下"}}
    statuses = resolve_status_quotes("他拿到了底册。", [
        {"id": "C1", "status": "done", "evidence_ids": ["P1-S1"]}, {"id": "C2", "status": "missing"}, {"id": "C9", "status": "done"},
    ])
    report = contract_report(chapter, statuses)
    assert [item["id"] for item in report] == ["C1", "C2"]
    assert len(unfinished_items(report)) == 1 and "证人留下" in unfinished_items(report)[0]


# -- plan review ------------------------------------------------------------

def test_plan_review_finds_repeats_overload_and_missing_choice():
    project = _project(4)
    for chapter in project["chapters"][:3]:
        chapter["plan"] = {"goal": "陈默核对账册找出亏空", "turning_point": "县令要求交出底册"}
        chapter["settlement"] = {"moves": {"means": "核对账册"}}
    plan = {
        "goal": "陈默核对账册找出亏空", "turning_point": "县令要求交出底册",
        "scenes": [dict(SCENES[0], choice="继续核对账册", outcome=f"结果{word}") for word in ("甲乙丙", "丁戊己", "庚辛壬", "子丑寅")],
        "thread_actions": ["a", "b", "c"],
    }
    kinds = {item["kind"] for item in review_plan(project, 3, plan, 1000)}
    assert kinds == {"过满", "缺少选择", "重复前文", "手段重复"}
    assert review_plan(project, 3, {"goal": "逃出城", "key_choice": "留下兄弟", "scenes": SCENES}, 1000) == []


def test_plan_is_restaged_once_without_touching_the_route():
    project = _project(1)
    plan = {"goal": "拿到底册", "ending_hook": "证人留下", "scenes": [], "scene_beats": ["一"], "thread_actions": ["t1：advance"]}
    calls = []

    async def completion(_settings, messages, **_kwargs):
        calls.append(messages)
        changes = [{"code": "goal", "rewrite": "改掉目标"}, {"code": "key_choice", "rewrite": "用前程换证人"}]
        return {"scenes": SCENES, "changes": changes, "thread_actions": ["新伏笔"]}, []

    improved = asyncio.run(improve_plan(project, 0, plan, 1200, completion))
    assert len(calls) == 1 and improved["review"]["revised"] is True
    assert improved["goal"] == "拿到底册" and improved["key_choice"] == "用前程换证人"
    assert len(improved["scene_beats"]) == 2 and improved["thread_actions"] == ["t1：advance"]

    async def failing(*_args, **_kwargs):
        raise RuntimeError("offline")

    kept = asyncio.run(improve_plan(project, 0, plan, 1200, failing))
    assert kept["scene_beats"] == ["一"] and kept["review"]["findings"]


def test_overused_means_need_three_of_the_last_five_chapters():
    project = _project(6)
    for number in (2, 4):
        project["chapters"][number]["summary"] = "陈默比对封泥，查出涂改。"
    assert overused_means(project, 5) == {}
    project["chapters"][1]["settlement"] = {"moves": {"means": "查账"}}
    assert overused_means(project, 5) == {"查阅文书账目": [2, 3, 5]}
    assert "优先换一种推进手段" in render_recent_moves(project, 5)


# -- expired guidance ---------------------------------------------------------

def test_guidance_for_earlier_chapters_expires():
    focus = "前三章只推进生存适应。保持冷峻笔调。第4-10章写县署。前十二章铺垫，之后转入咸阳。"
    assert active_guidance(focus, 2) == focus
    assert active_guidance(focus, 20) == "保持冷峻笔调。前十二章铺垫，之后转入咸阳。"
    assert [chinese_number(text) for text in ("12", "十", "二十三", "一百零三")] == [12, 10, 23, 103]


@pytest.mark.parametrize(("focus", "left"), [
    # One rule in four pieces: the list behind it and what is "not yet" to be told go with it.
    ("前三章只推进三件事：宋九醒来；廖三上门定下期限；他发现缺页。暂不揭示谁推了他，暂不让他开始量水。", ""),
    ("开篇三章只推进：醒来以后开始适应潮房；廖三上门。先不写海。保持短句。", "保持短句。"),
    # What names a later chapter, or says what comes afterwards, still applies.
    ("前三章只写潮房；第四章起写盐户。暂不写海。", "第四章起写盐户。暂不写海。"),
    ("前三章写适应，第四章起写县署。", "前三章写适应，第四章起写县署。"),
    ("前三章以后写县署。保持短句。暂不写海。", "前三章以后写县署。保持短句。暂不写海。"),
    # A heading covers its paragraph, not the next one.
    ("前三章：廖三上门。他量水。\n保持短句。", "保持短句。"),
])
def test_a_rule_for_the_opening_expires_as_a_whole(focus, left):
    assert active_guidance(focus, 3) == focus
    assert active_guidance(focus, 4) == left


def test_what_the_model_plans_for_the_opening_is_marked_as_such():
    assert opening_focus("廖三上门。\n暂不揭示谁推了他。") == "前三章：廖三上门。 暂不揭示谁推了他。"
    assert active_guidance(opening_focus("廖三上门。\n孟川量水。"), 4) == ""
    assert opening_focus("开篇三章只推进适应。") == "开篇三章只推进适应。" and opening_focus(None) == ""


def test_character_goal_follows_the_story_but_not_backwards():
    project = _project(14, characters=[{"name": "陈默", "importance": "main", "goal": "活着离开徭役营"}])
    chapter = project["chapters"][11]
    chapter["content"] = "陈默把符信拍在案上，决定留在咸阳查清驿传。" * 5
    _apply_director_memory(project, chapter, {"summary": "他留下了。", "character_updates": [{
        "name": "陈默", "state": "留在咸阳", "goal": "查清驿传", "evidence": "决定留在咸阳查清驿传",
    }]})

    def prompt(chapter_id):
        return build_prompt(project, {"chapter_id": chapter_id, "mode": "instruction"}).messages[-1]["content"]

    assert "当前目标（第12章起）：查清驿传" in prompt("c14")
    assert "查清驿传" not in prompt("c5") and "当前目标：活着离开徭役营" in prompt("c5")
    assert project["characters"][0]["goal"] == "活着离开徭役营"


# -- threads ------------------------------------------------------------------

def test_only_renamed_duplicates_are_merged():
    first = _thread("陈默的逃役待罪身份", last_advanced_chapter=15)
    second = _thread("陈默逃役之罪的处置", created_chapter_number=2, last_advanced_chapter=7)
    other = _thread("独眼周对陈默的信任", stakeholders=["陈默", "独眼周"])
    witness = _thread("独眼周作为证人", stakeholders=["陈默", "独眼周"])
    assert same_thread(first, second) and not same_thread(other, witness) and not same_thread(first, other)
    threads = [first, second, other, witness]
    assert merge_duplicate_threads(threads) == [("陈默逃役之罪的处置", "陈默的逃役待罪身份")]
    assert len(threads) == 4 and second["status"] == "closed" and second["merged_into"] == first["id"]
    assert first["last_advanced_chapter"] == 15


def test_agenda_marks_only_contract_threads_as_tasks():
    project = _project(20)
    project["memory"]["plot_threads"] = [
        _thread(f"{word}的下落", target_window="near", last_advanced_chapter=12)
        for word in ("玉佩", "密信", "铜符", "旧剑", "马匹", "药方", "残碑", "金簪", "木匣", "竹简")
    ]
    required = [project["memory"]["plot_threads"][9]]
    agenda = select_thread_agenda(project, "陈默", 19, 20, required=required)
    assert len(agenda) == 8 and agenda[0]["title"] == "竹简的下落"
    text = render_thread_agenda(agenda)
    assert text.count("本章任务") == 1 and text.count("本章不必处理") == 7
    assert render_thread_agenda(agenda, planning=True).count("优先考虑") == 2


def test_extra_new_threads_are_kept_as_minor():
    assert [new_thread_allowance(count) for count in (0, 8, 16)] == [2, 1, 0]
    project = _project(1)
    chapter = project["chapters"][0]
    chapter["content"] = "玉佩不见了，密信也被人拆过，铜符断成两截。" * 6
    _apply_director_memory(project, chapter, {"summary": "丢了东西。", "plot_threads": [
        {"title": f"{name}的下落", "tier": "main", "status": "open", "latest": "出事", "evidence": "玉佩不见了，密信也被人拆过"}
        for name in ("玉佩", "密信", "铜符")
    ]})
    assert [item["tier"] for item in project["memory"]["plot_threads"]] == ["main", "main", "minor"]


# -- digests --------------------------------------------------------------------

def test_long_recap_keeps_every_chapter_and_respects_volumes():
    project = _project(36)
    project["planning"]["volumes"] = [
        {"chapter_start": 1, "chapter_end": 15}, {"chapter_start": 16, "chapter_end": 36},
    ]
    assert arc_ranges(project) == [(1, 10), (11, 15), (16, 25), (26, 36)]
    for chapter in project["chapters"]:
        chapter["summary"] *= 4
    recap = derive_story_so_far(project)
    assert len(recap) <= 4000 and all(f"第{number}章" in recap for number in range(1, 37))
    store_digest(project, 1, 10, "陈默保住了证人。")
    assert "第1-10章概要：陈默保住了证人。" in derive_story_so_far(project)
    # Writing chapter 5 must not see what happened by chapter 10.
    assert "保住了证人" not in chapter_context(project, 4)["memory"]["story_so_far"]
    project["chapters"][3]["summary"] = "改写后的摘要。"
    assert valid_digest(project, 1, 10) == "" and pending_digests(project, 12) == [(1, 10)]


def test_the_digest_of_a_volume_is_written_from_its_arcs_and_read_only_when_they_no_longer_fit():
    project = _project(30)
    project["planning"]["volumes"] = [{"chapter_start": 1, "chapter_end": 15}, {"chapter_start": 16, "chapter_end": 30}]
    for chapter in project["chapters"]:
        chapter["summary"] *= 4
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        if "【概要】" in asked[-1]:
            return {"people": [], "wrong": []}, []
        return {"digest": f"第{len(asked)}段概要，写到这里为止的来龙去脉都在里头。" * 4}, []

    updated, _notes = asyncio.run(run_arc_upkeep(project, 14, completion))
    assert len(asked) == 4 and "第15章：" in asked[2], "each arc is written and checked, the volume put together from them"
    assert valid_digest(updated, 1, 15) == valid_digest(updated, 1, 10) + valid_digest(updated, 11, 15) != ""
    recap = derive_story_so_far(updated)
    assert "第1-10章概要" in recap and "第11-15章概要" in recap and "第1-15章概要" not in recap, "as long as there is room for it"
    short = derive_story_so_far(updated, 2000)
    assert "第1-15章概要" in short and "第1-10章概要" not in short and len(short) <= 2000


def test_arc_upkeep_writes_digest_and_survives_model_failure():
    project = _project(10)
    project["memory"]["plot_threads"] = [
        _thread("陈默的逃役待罪身份", expected_payoff="赦免", last_advanced_chapter=9),
        _thread("陈默逃役之罪的处置", expected_payoff="赦免", last_advanced_chapter=9),
    ]
    before = deepcopy(project)

    async def completion(_settings, _messages, **_kwargs):
        return {"digest": "陈默在县署保住证人并停职，亏空仍未查清。" * 3}, []

    updated, notes = asyncio.run(run_arc_upkeep(project, 9, completion))
    assert project == before
    assert valid_digest(updated, 1, 10) and any("合并重复伏笔" in message for _level, message in notes)

    async def failing(*_args, **_kwargs):
        raise RuntimeError("offline")

    updated, notes = asyncio.run(run_arc_upkeep(project, 9, failing))
    assert not updated["memory"].get("digests") and any(level == "warning" for level, _message in notes)


# -- literary note and blind trial -------------------------------------------------

def test_literary_review_drops_invented_quotes():
    project = _project(2)
    chapter = project["chapters"][0]
    chapter["content"] = "他把刀放回鞘里，转身走进雨里。" * 10

    async def completion(*_args, **_kwargs):
        return {"scores": {"character": 4, "tension": 9, "rhythm": 3, "freshness": 2}, "notes": [
            {"dimension": "tension", "quote": "转身走进雨里", "problem": "太顺", "next_time": "让阻力更难"},
            {"dimension": "rhythm", "quote": "文中根本没有的一句话", "problem": "慢", "next_time": "压缩"},
        ]}, []

    chapter["literary_review"] = asyncio.run(review_chapter(chapter, {}, completion))
    assert chapter["literary_review"]["scores"]["tension"] == 5 and len(chapter["literary_review"]["notes"]) == 1
    assert "让阻力更难" in literary_advice(project, 1)
    chapter["content"] += "改过。"
    assert literary_advice(project, 1) == ""


def test_first_draft_is_kept_across_later_revisions():
    chapter: dict = {}
    keep_first_draft(chapter, "初稿", 80, "初稿", 80)
    assert "blind_trial" not in chapter
    keep_first_draft(chapter, "初稿", 80, "二稿", 86)
    keep_first_draft(chapter, "二稿", 86, "三稿", 90)
    assert chapter["blind_trial"]["first"] == "初稿" and chapter["blind_trial"]["final_score"] == 90


# -- director ------------------------------------------------------------------------

@pytest.fixture()
def store(monkeypatch, tmp_path):
    store = ProjectStore(tmp_path / "p1.db")
    monkeypatch.setattr(container, "store", store)
    monkeypatch.setattr(container, "_launch_director", lambda _task_id: None)
    return store


@pytest.mark.parametrize(("switch", "address", "thinks"), [
    (True, "https://api.deepseek.com/v1", True), (False, "https://api.deepseek.com/v1", False), (True, "http://127.0.0.1:8080/v1", False),
])
def test_the_writer_reasons_first_only_when_switched_on_and_possible(monkeypatch, store, switch, address, thinks):
    project = _three_chapter_project(store)
    project["settings"].update(
        think_prose=switch, base_url=address, model="deepseek-flash", context_budget=24000, rolling_replan=False, dialogue_rehearsal="off", lookback_tools="off",
    )
    project = store.save(project["id"], project, reason="settings")
    asked: list[dict] = []

    async def structured(_settings, _messages, **_kwargs):
        return {"rewrites": []}, []

    async def stream(settings, _messages, *_args, **kwargs):
        asked.append(settings)
        yield f"第{'一二三四五六'[len(asked) - 1]}次落笔。" + BODY
        kwargs["outcome"].observe({"choices": [{"finish_reason": "stop"}]})

    _install_fakes(monkeypatch, lambda: "", structured)
    monkeypatch.setattr(director_runtime, "chat_stream", stream)
    asyncio.run(container._run_auto_director(_start(store, project)))
    assert asked and all(bool(item.get("enable_thinking")) is thinks for item in asked)
    assert all((item["max_tokens"] > PROSE_THINKING_TOKENS) is thinks for item in asked)


def test_a_scene_goes_on_from_the_last_line_and_leaves_the_next_scene_alone():
    first, last = scene_instruction("写好这一章。", SCENES, 1), scene_instruction("写好这一章。", SCENES, len(SCENES))
    assert SCENES[1]["outcome"] in first.split("下一场才轮到的事")[1] and "最后一句接下去" not in first
    assert "最后一句接下去" in last and "下一场才轮到" not in last and "章末结果就停" in last
    assert "讲它意味着什么" in last and "讲它意味着什么" not in first, "a chapter stops on what happens, not on what it means"


def test_a_scene_on_another_day_says_that_time_has_passed():
    scenes = [
        {"when": "五月初五天没亮", "place": "值房门口", "want": "", "obstacle": "", "choice": "认下", "outcome": "账上添一行"},
        {"when": "五月初五天没亮", "place": "架子前", "want": "", "obstacle": "", "choice": "放回", "outcome": "铜漏归架"},
        {"when": "五月初六清早", "place": "正间", "want": "交差", "obstacle": "", "choice": "接下差事", "outcome": "动身"},
    ]
    assert scene_beat(scenes[2]).startswith("五月初六清早，正间——想要交差")
    same, later = scene_instruction("写。", scenes, 2), scene_instruction("写。", scenes, 3)
    assert "这一场的时候是" not in same
    assert "这一场的时候是“五月初六清早”，前面是“五月初五天没亮”" in later and "中间过了几天、做了什么" in later
    assert "前面是“上一章结尾”" in scene_instruction("写。", scenes, 1)
    # A plan from before scenes had a time says nothing about it.
    assert "这一场的时候是" not in scene_instruction("写。", [{**scene, "when": ""} for scene in scenes], 3)


@pytest.mark.parametrize(("setting", "address", "by_scene"), [
    (None, "https://api.example.com/v1", True), (None, "http://127.0.0.1:8080/v1", False),
    ("off", "https://api.example.com/v1", False), ("always", "http://127.0.0.1:8080/v1", True),
    (False, "https://api.example.com/v1", True), (True, "http://127.0.0.1:8080/v1", True),  # stored by the old switch
])
def test_scenes_are_written_one_by_one_where_the_model_is_remote(setting, address, by_scene):
    settings = {"base_url": address} if setting is None else {"base_url": address, "scene_writing": setting}
    assert _by_scene({"settings": settings}, {}) is by_scene


def test_director_writes_scene_by_scene_and_stores_the_literary_note(monkeypatch, store):
    project = _three_chapter_project(store)
    project["genre"] = "都市悬疑"
    project["settings"].update(scene_writing=True, rolling_replan=False, dialogue_rehearsal="off", lookback_tools="off")
    project["world_entries"] = [{"title": TITLE, "source": SOURCE, "content": "县令交人：十月初一在午时初刻，每天往后推一刻"}]
    project = store.save(project["id"], project, reason="settings")
    prompts: list[str] = []

    async def structured(_settings, messages, **_kwargs):
        if "资深小说编辑" in messages[0]["content"]:
            return {"scores": {"character": 3, "tension": 3, "rhythm": 3, "freshness": 3}, "notes": []}, []
        return {"rewrites": []}, []

    _install_fakes(monkeypatch, lambda: "", structured)

    async def plan(_body):
        return {"goal": "拿到底册", "ending_hook": "证人留下", "scenes": [SCENES[0], {**SCENES[1], "when": "十月初三"}]}

    asked: list[dict] = []

    async def stream(settings, messages, *_args, **kwargs):
        prompts.append(messages[-1]["content"])
        asked.append(settings)
        yield f"第{'一二三四五六'[len(prompts) - 1]}次落笔。" + BODY
        kwargs["outcome"].observe({"choices": [{"finish_reason": "stop"}]})

    monkeypatch.setattr(container, "chapter_plan", plan)
    monkeypatch.setattr(director_runtime, "chat_stream", stream)
    task_id = _start(store, project)
    asyncio.run(container._run_auto_director(task_id))

    task = store.get_director_task(task_id)
    assert task["status"] == "completed", task.get("message")
    assert len(prompts) == 6 and not any(item.get("enable_thinking") for item in asked)
    assert "现在只写第 1/2 场" in prompts[0] and "现在只写第 2/2 场" in prompts[1]
    assert "第一次落笔" in prompts[1]
    assert "“县令交人”在午时两刻（中午）" in prompts[1] and "县令交人" not in prompts[0]
    chapters = store.get(project["id"])["chapters"]
    assert "第一次落笔" in chapters[0]["content"] and "第二次落笔" in chapters[0]["content"]
    assert all(item["literary_review"]["scores"]["character"] == 3 for item in chapters)
