import asyncio

from app.review.manuscript_quality import manuscript_health_report
from app.review.thread_repair import repair_plot_threads, thread_repair_targets
from app.storage.schema.project import ensure_project_defaults


def _project(target=30):
    chapters = []
    for number in range(1, 21):
        body = f"第{number}章里，众人赶路议事。" * 20
        if number == 15:
            body += "\n韩青终于打开那只青铜匣，匣中正是失踪多年的兵符，旧案的真相由此水落石出。"
        if number == 18:
            body += "\n赵衍在灯下重读密信，确认写信人就在宫中，却还不知是谁。"
        chapters.append({"id": f"c{number}", "title": f"第{number}章", "content": body, "summary": f"梗概{number}"})
    project = ensure_project_defaults({
        "id": "p1",
        "title": "测试书",
        "chapters": chapters,
        "narrative": {"target_chapters": target},
        "memory": {"plot_threads": [
            {"id": "t-box", "title": "青铜匣里的兵符", "status": "open", "target_window": "near",
             "expected_payoff": "揭示青铜匣中藏着兵符与旧案真相", "stakeholders": ["韩青"], "last_advanced_chapter": 2},
            {"id": "t-letter", "title": "密信的写信人", "status": "open", "target_window": "near",
             "expected_payoff": "查明宫中密信的写信人", "stakeholders": ["赵衍"], "last_advanced_chapter": 2},
            {"id": "t-ghost", "title": "北山鬼火", "status": "open", "target_window": "near",
             "expected_payoff": "", "last_advanced_chapter": 2},
            {"id": "t-done", "title": "已了结", "status": "closed", "payoff": "第3章兑现"},
        ]},
    })
    return project


def _fake(answers, calls):
    async def completion(settings, messages, **kwargs):
        calls.append({"messages": messages, **kwargs})
        kwargs["validate"]({"threads": answers})
        return {"threads": answers}, []
    return completion


def test_targets_come_from_integrity_issues():
    project = _project()
    issues = manuscript_health_report(project)["memory_integrity_issues"]
    ids = [item["id"] for item in thread_repair_targets(project, issues)]
    assert set(ids) == {"t-box", "t-letter", "t-ghost"}


def test_only_verbatim_evidence_is_applied():
    project = _project()
    issues = manuscript_health_report(project)["memory_integrity_issues"]
    calls = []
    answers = [
        {"id": "t-box", "verdict": "resolved", "chapter": 15, "quote": "匣中正是失踪多年的兵符", "payoff": "第15章开匣得兵符"},
        {"id": "t-letter", "verdict": "advanced", "chapter": 18, "quote": "确认写信人就在宫中", "latest": "确认写信人在宫中"},
        {"id": "t-ghost", "verdict": "resolved", "chapter": 19, "quote": "鬼火原来是磷光闪烁", "expected_payoff": "解释北山鬼火"},
    ]
    repaired, report = asyncio.run(repair_plot_threads(project, issues, _fake(answers, calls)))
    threads = {t["id"]: t for t in repaired["memory"]["plot_threads"]}
    assert threads["t-box"]["status"] == "closed" and threads["t-box"]["payoff_chapter"] == 15
    assert threads["t-letter"]["status"] == "progressing" and threads["t-letter"]["last_advanced_chapter"] == 18
    # fabricated quote is rejected and the thread stays open, but the missing contract is filled
    assert threads["t-ghost"]["status"] == "open"
    assert threads["t-ghost"]["expected_payoff"] == "解释北山鬼火"
    assert [x["id"] for x in report["open"]] == ["t-ghost"]
    assert "北山鬼火" in report["closing_brief"]
    # original project untouched
    assert project["memory"]["plot_threads"][0]["status"] == "open"
    # evidence paragraphs were shown to the model
    assert "匣中正是失踪多年的兵符" in calls[0]["messages"][1]["content"]
    after = manuscript_health_report(repaired)
    debts = [x for x in after["memory_integrity_issues"] if x["category"] == "线索债务"]
    assert {x["source_id"] for x in debts} == {"t-ghost"}


def test_deferral_is_refused_when_the_book_is_finished():
    finished = _project(target=20)
    issues = manuscript_health_report(finished)["memory_integrity_issues"]
    answers = [{"id": "t-ghost", "verdict": "deferred", "reason": "留到下一卷"}]
    repaired, report = asyncio.run(repair_plot_threads(finished, issues, _fake(answers, [])))
    ghost = next(t for t in repaired["memory"]["plot_threads"] if t["id"] == "t-ghost")
    assert ghost["status"] == "open"
    assert any(x.get("downgraded") for x in report["open"])

    ongoing = _project(target=60)
    issues = manuscript_health_report(ongoing)["memory_integrity_issues"]
    repaired, report = asyncio.run(repair_plot_threads(ongoing, issues, _fake(answers, [])))
    ghost = next(t for t in repaired["memory"]["plot_threads"] if t["id"] == "t-ghost")
    assert ghost["status"] == "deferred" and ghost["deferred_reason"] == "留到下一卷"


def test_failed_batch_keeps_threads_open():
    project = _project()
    issues = manuscript_health_report(project)["memory_integrity_issues"]

    async def broken(*args, **kwargs):
        raise RuntimeError("timeout")

    repaired, report = asyncio.run(repair_plot_threads(project, issues, broken))
    assert len(report["open"]) == 3 and report["warnings"]
    assert all(t["status"] in {"open", "closed"} for t in repaired["memory"]["plot_threads"])


def test_thread_repair_endpoint_persists_verified_changes(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as main
    from app.api import container
    from app.storage.project_store import ProjectStore

    store = ProjectStore(tmp_path / "repair.db")
    monkeypatch.setattr(container, "store", store)
    created = store.create("测试书")
    project = _project()
    project["id"] = created["id"]
    store.save(created["id"], project, reason="seed")
    answers = [{"id": "t-box", "verdict": "resolved", "chapter": 15, "quote": "匣中正是失踪多年的兵符"}]

    async def fake(settings, messages, **kwargs):
        return {"threads": answers}, []

    monkeypatch.setattr(container, "run_structured_completion", fake)
    with TestClient(main.app) as client:
        response = client.post("/api/project/threads/repair", json={"project": store.get(created["id"])})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["persisted"] is True
    assert len(body["report"]["resolved"]) == 1
    saved = {t["id"]: t for t in store.get(created["id"])["memory"]["plot_threads"]}
    assert saved["t-box"]["status"] == "closed"
    assert body["health_after"] >= body["health_before"]


def test_refinement_repairs_threads_before_release_gate(tmp_path):
    from app.director import refinement
    from app.director.context import DirectorContext
    from app.storage.project_store import ProjectStore

    store = ProjectStore(tmp_path / "refine.db")
    created = store.create("测试书")
    project = _project()
    project["id"] = created["id"]
    project = store.save(created["id"], project, reason="seed")
    events = []

    async def fake(settings, messages, **kwargs):
        return {"threads": [{"id": "t-box", "verdict": "resolved", "chapter": 15, "quote": "匣中正是失踪多年的兵符"}]}, []

    names = ["chapter_audit", "chapter_memory", "find_chapter", "_director_candidate_gate_failures",
             "_quality_debt_index", "_remove_quality_debt", "_director_repair_memory", "_director_after_audit",
             "_director_settle_hooks", "_director_generate_prose", "_director_mend_chapter", "_director_tighten", "_director_weigh"]
    ctx = DirectorContext(
        store=store,
        run_structured_completion=fake,
        _save_director_task=lambda task, message=None, kind="info": events.append((message, kind)) or task,
        **{name: None for name in names},
    )
    refinement.install(ctx)
    health = manuscript_health_report(project)
    task = {"id": "task", "project_id": created["id"], "config": {}}
    repaired, after = asyncio.run(ctx._repair_threads_before_release(task, project, health))
    assert next(t for t in repaired["memory"]["plot_threads"] if t["id"] == "t-box")["status"] == "closed"
    assert len(task["thread_repair"]["resolved"]) == 1
    assert any("线索维修" in str(message) for message, _ in events)
    assert after["score"] >= health["score"]


def test_old_evidence_is_not_new_progress():
    from app.review.thread_repair import _apply_verdict, _rows

    project = _project()
    thread = {"id": "t-letter", "title": "密信", "status": "open", "last_advanced_chapter": 18}
    verdict = {"id": "t-letter", "verdict": "advanced", "chapter": 18, "quote": "确认写信人就在宫中"}
    kind, record = _apply_verdict(thread, verdict, _rows(project), book_finished=False)
    assert kind == "open" and thread["status"] == "open"
    assert "不算新进展" in record["downgraded"]


HANDED_OVER = [
    "邬书手站在门槛外头，说把昨日那张交上来。", *["众人在前院各忙各的，谁也没有说话，日头慢慢偏过去了。"] * 14,
    "钟四娘把绳子系回腰上，等他开口。", "孟川起身回屋，抽出折好的那一叠，出来递过去：“全在这里，六十二户，一百一十八个名字。”",
    "钟四娘接过去，塞进贴身的衣襟里，又按了按。",
]


def _register(latest, stakeholders):
    project = ensure_project_defaults({
        "id": "p2", "title": "测试书", "narrative": {"target_chapters": 30},
        "characters": [{"name": "孟川", "aliases": ["宋九"]}, {"name": "钟四娘", "aliases": ["四娘"]}, {"name": "邬书手"}, {"name": "韩敬斋"}],
        "chapters": [
            *({"id": f"c{n}", "title": f"第{n}章", "content": f"第{n}章里，众人赶路议事。" * 20, "summary": "赶路"} for n in range(1, 15)),
            {"id": "c15", "title": "第15章", "content": "\n\n".join(HANDED_OVER), "summary": "交出名单"},
        ],
        "memory": {"plot_threads": [{
            "id": "t-dead", "title": "那一年到底死了多少人", "status": "open", "target_window": "near", "type": "mystery",
            "expected_payoff": "查明一百一十八个名字是谁", "stakeholders": stakeholders, "last_advanced_chapter": 2,
        }]},
    })
    calls = []
    answers = [{
        "id": "t-dead", "verdict": "advanced", "chapter": 15, "latest": latest,
        "quote": "出来递过去：“全在这里，六十二户，一百一十八个名字。”",
    }]
    issues = [{"category": "线索债务", "source_id": "t-dead"}]
    repaired, _report = asyncio.run(repair_plot_threads(project, issues, _fake(answers, calls)))
    return repaired["memory"]["plot_threads"][0]["latest"], calls[0]["messages"][1]["content"]


def test_a_paragraph_comes_with_its_neighbours():
    """出来递过去 does not say to whom; the next line does."""
    _latest, shown = _register("名单交到了钟四娘手里", ["韩敬斋"])
    assert "钟四娘接过去" in shown and "钟四娘把绳子系回腰上" in shown


def test_somebody_who_is_not_in_the_scene_is_not_written_into_the_ledger():
    """The clerk of the morning had been noted as the one who was given the list of the dead."""
    assert _register("孟川把名单交给邬书手", ["韩敬斋"])[0].startswith("出来递过去")
    assert _register("孟川把名单交给四娘", ["韩敬斋"])[0] == "孟川把名单交给四娘"
    # A party to the thread may be named wherever he is.
    assert _register("名单在钟四娘手里，韩敬斋还没有认账", ["韩敬斋"])[0] == "名单在钟四娘手里，韩敬斋还没有认账"


def _answered(updates, *, target=20, content="韩青放下笔，抬头说：“那一年死的一共四十七个人，我认。”"):
    """The question was answered in chapter 8, the ledger says "moved on", and two more chapters touched it."""
    project = _project(target)
    thread = project["memory"]["plot_threads"][0]
    thread.update(id="t-dead", title="那一年到底死了多少人", expected_payoff="查明死了多少人", status="progressing", stakeholders=[], last_advanced_chapter=19)
    project["memory"]["plot_threads"].append({"id": "t-same", "title": "死了几个人", "status": "closed", "payoff": "重复，已并入", "merged_into": "t-dead"})
    project["chapters"][7]["content"] += f"\n\n{content}"
    for number, settlement in updates.items():
        project["chapters"][number - 1]["settlement"] = settlement
    calls = []
    answers = [{"id": "t-dead", "verdict": "resolved", "chapter": 8, "quote": "那一年死的一共四十七个人，我认。", "payoff": "第8章韩青当众认下四十七人"}]
    repaired, report = asyncio.run(repair_plot_threads(project, [{"category": "线索回收缺口", "source_id": "t-dead"}], _fake(answers, calls)))
    return repaired["memory"]["plot_threads"][0], report, calls[0]["messages"][1]["content"]


SAID_ALOUD = {"thread_updates": [{"id": "t-dead", "status": "progressing", "latest": "韩青当众认下四十七人", "evidence": "那一年死的一共四十七个人，我认。"}]}


def test_a_question_that_was_answered_ten_chapters_ago_is_not_a_debt():
    later = {"thread_updates": [{"id": "t-same", "status": "progressing", "latest": "赵衍又提起那些人", "evidence": "这一句正文里没有"}]}
    thread, report, shown = _answered({8: SAID_ALOUD, 19: later})
    assert "各章写到它：\n  第8章：韩青当众认下四十七人原文：那一年死的一共四十七个人，我认。" in shown
    assert "第19章：赵衍又提起那些人\n" in shown and "这一句正文里没有" not in shown, "what is no longer on the page is not quoted"
    assert thread["status"] == "closed" and thread["payoff_chapter"] == 8 and not report["open"]


def test_an_older_book_has_only_kept_which_chapters_they_were():
    _thread, _report, shown = _answered({8: {"thread_ids": ["t-dead"]}, 12: {"thread_ids": ["t-letter"]}})
    assert "第8章：原文：" in shown and "那一年死的一共四十七个人" in shown and "第12章：" not in shown.split("相关正文摘录")[0].split("待核对线索")[1]
    _thread, _report, shown = _answered({})
    assert "各章写到它" not in shown, "a book that kept nothing is asked about as before"
