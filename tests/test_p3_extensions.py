"""P3 extensions: manuscript import, story graph and manuscript export."""

from __future__ import annotations

import asyncio
import base64
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.api import container
from app.storage.project_store import ProjectStore
from app.story.memory_extraction import local_memory_result
from app.io.file_parsing import _docx_text, parse_reference_file
from app.storage.extension_store import ExtensionStore
from app.io import manuscript_import as importer
from app.io import export_formats
from app.story.story_graph import build_story_graph


def b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


PARAGRAPH = "林晚推开旧书店的门，铜铃轻轻一响。顾川站在柜台后面，把一封没有署名的信推到她面前。"


def manuscript(chapters: int = 3, toc: bool = True) -> str:
    lines = ["雾港旧事", "作者：测试", ""]
    if toc:
        lines += [f"第{i}章 雾港{i}" for i in range(1, chapters + 1)]
    lines.append("第一卷 雾起")
    for i in range(1, chapters + 1):
        lines.append(f"第{i}章 雾港{i}")
        lines += [f"　　{PARAGRAPH}第{i}章第{j}段。" for j in range(1, 5)]
    return "\n".join(lines)


# ---------------------------------------------------------------- splitting


def test_split_detects_headings_drops_toc_and_records_volume():
    result = importer.split_manuscript(manuscript(3))
    assert result["method"] == "headings"
    assert [c["title"] for c in result["chapters"]] == ["第1章 雾港1", "第2章 雾港2", "第3章 雾港3"]
    assert all(c["volume"] == "第一卷 雾起" for c in result["chapters"])
    assert any("目录" in w for w in result["warnings"])
    first = result["chapters"][0]["content"]
    assert first.startswith("林晚推开") and "\n\n" in first and "　" not in first


def test_split_falls_back_to_length_without_headings():
    text = "\n".join(PARAGRAPH * 3 for _ in range(40))
    result = importer.split_manuscript(text, target_chars=1000)
    assert result["method"] == "length"
    assert len(result["chapters"]) > 3
    assert result["chapters"][0]["title"] == "第1章"
    assert all(len(c["content"]) >= 300 for c in result["chapters"])


def test_heading_detection_ignores_prose_sentences():
    text = "第一章 开始\n" + PARAGRAPH + "\n第二章写得很好，他说。\n" + PARAGRAPH + "\n第二章 继续\n" + PARAGRAPH
    result = importer.split_manuscript(text)
    assert [c["title"] for c in result["chapters"]] == ["第一章 开始", "第二章 继续"]
    assert "第二章写得很好" in result["chapters"][0]["content"]


def test_epub_uses_spine_order():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>')
        archive.writestr(
            "OPS/book.opf",
            '<package><manifest><item id="a" href="c10.xhtml"/><item id="b" href="c2.xhtml"/></manifest>'
            '<spine><itemref idref="b"/><itemref idref="a"/></spine></package>',
        )
        archive.writestr("OPS/c2.xhtml", "<html><body><h1>第一章 开端</h1><p>" + PARAGRAPH + "</p></body></html>")
        archive.writestr("OPS/c10.xhtml", "<html><body><h1>第二章 后续</h1><p>" + PARAGRAPH + "</p></body></html>")
    parsed = parse_reference_file("book.epub", base64.b64encode(buffer.getvalue()).decode())
    assert parsed["text"].index("第一章") < parsed["text"].index("第二章")
    titles = [c["title"] for c in importer.split_manuscript(parsed["text"])["chapters"]]
    assert titles == ["第一章 开端", "第二章 后续"]


# ------------------------------------------------------------ import flow


@pytest.fixture
def client(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path / "test.db")
    monkeypatch.setattr(container, "store", store)
    with TestClient(main.app) as test_client:
        yield test_client, store, monkeypatch


def fake_completion_factory(calls: list[str]):
    async def fake(settings, messages, **kwargs):
        system = messages[0]["content"]
        calls.append(system[:20])
        if "反推设定" in system:
            return {
                "summary": "林晚收到匿名信，与顾川开始调查。",
                "characters": [
                    {"name": "林晚", "aliases": ["晚晚"], "importance": "main", "role": "书店常客",
                     "personality": "冷静", "evidence": "林晚推开旧书店的门"},
                    {"name": "顾川", "importance": "supporting", "role": "书店老板", "evidence": "顾川站在柜台后面"},
                    {"name": "不存在的人", "importance": "minor", "evidence": "完全虚构的句子"},
                ],
                "world": [{"title": "雾港", "keys": ["雾港"], "content": "常年起雾的港口城市", "evidence": "铜铃轻轻一响"}],
                "foreshadow": [{"title": "匿名信", "setup": "没有署名的信", "expected_payoff": "揭示寄信人",
                                "evidence": "把一封没有署名的信推到她面前"}],
            }, []
        if "反推这部作品的整体设定" in system:
            return {
                "genre": "悬疑", "premise": "旧书店里的匿名信牵出雾港往事", "outline": "调查匿名信",
                "author_intent": "推测：克制的悬疑", "book_rules": "", "story_so_far": "两人开始调查",
                "narrative": {"pov": "third_limited", "tense": "past", "tone": "冷峻"},
            }, []
        raise AssertionError(system[:40])

    return fake


def test_import_end_to_end_with_review_and_settlement(client):
    test_client, store, monkeypatch = client
    calls: list[str] = []
    monkeypatch.setattr(container, "structured_completion", fake_completion_factory(calls))
    settled: list[str] = []

    async def fake_memory(request):
        project = request.project
        chapter = next(c for c in project["chapters"] if c["id"] == request.chapter_id)
        settled.append(chapter["title"])
        return local_memory_result(project, chapter, request.draft, "测试")

    monkeypatch.setattr(container, "chapter_memory", fake_memory)
    preview = test_client.post("/api/import/preview", json={"name": "雾港.txt", "content_base64": b64(manuscript(3))}).json()
    assert preview["chapter_count"] == 3 and preview["title_guess"] == "雾港旧事"

    created = test_client.post(
        "/api/import/create?wait=true",
        json={"name": "雾港.txt", "content_base64": b64(manuscript(3)), "genre": "悬疑"},
    )
    assert created.status_code == 200, created.text
    project = created.json()["project"]
    job = created.json()["job"]
    assert project["title"] == "雾港旧事" and len(project["chapters"]) == 3
    assert all(c["authority_state"] == "locked" for c in project["chapters"])
    assert job["status"] == "awaiting_review"
    review = job["review"]
    names = {c["name"]: c for c in review["characters"]}
    assert names["林晚"]["evidence_verified"] and "晚晚" in names["林晚"]["aliases"]
    assert names["不存在的人"]["verified_in_text"] is False and not names["不存在的人"]["suggested"]
    assert review["fields"]["premise"].startswith("旧书店")
    # Nothing reaches the project before the author confirms.
    assert store.get(project["id"])["characters"] == []

    confirm = test_client.post(
        f"/api/projects/{project['id']}/import-job/confirm?wait=true",
        json={
            "fields": ["premise", "narrative", "story_so_far"],
            "characters": [names["林晚"]["id"], names["顾川"]["id"]],
            "world_entries": [review["world_entries"][0]["id"]],
            "foreshadow": [review["foreshadow"][0]["id"]],
        },
    )
    assert confirm.status_code == 200, confirm.text
    final = store.get(project["id"])
    assert {c["name"] for c in final["characters"]} == {"林晚", "顾川"}
    assert final["premise"].startswith("旧书店")
    assert final["narrative"]["pov"] == "third_limited"
    assert final["world_entries"][0]["title"] == "雾港"
    assert final["memory"]["plot_threads"][0]["title"] == "匿名信"
    assert settled == ["第1章 雾港1", "第2章 雾港2", "第3章 雾港3"]
    assert all(c["memory_status"] == "committed" for c in final["chapters"])
    status = test_client.get(f"/api/projects/{project['id']}/import-job").json()
    assert status["status"] == "completed" and status["progress"]["settlement"] == 1.0


def test_settlement_pauses_and_resumes_from_checkpoint(tmp_path):
    store = ProjectStore(tmp_path / "pause.db")
    extensions = ExtensionStore.for_store(store)
    split = importer.split_manuscript(manuscript(3, toc=False))
    project = importer.create_imported_project(store, split, title="暂停测试")
    job = importer.new_job("x.txt", 3, split["total_chars"])
    extensions.put(project["id"], importer.JOB_KEY, job)
    seen: list[str] = []

    async def memory(request):
        seen.append(request.chapter_id)
        if len(seen) == 1:  # author presses pause while chapter 1 is settling
            current = extensions.get(project["id"], importer.JOB_KEY)
            current["pause_requested"] = True
            extensions.put(project["id"], importer.JOB_KEY, current)
        chapter = next(c for c in request.project["chapters"] if c["id"] == request.chapter_id)
        return local_memory_result(request.project, chapter, request.draft, "测试")

    from app.writing.requests import ChapterActionRequest
    from app.review.memory_settlement import _apply_director_memory

    kwargs = dict(store=store, extensions=extensions, project_id=project["id"], chapter_memory=memory,
                  apply_memory=_apply_director_memory, request_factory=ChapterActionRequest)
    paused = asyncio.run(importer.run_import_settlement(**kwargs))
    assert paused["status"] == "paused" and paused["settle_index"] == 1
    done = asyncio.run(importer.run_import_settlement(**kwargs))
    assert done["status"] == "completed"
    assert len(seen) == 3 and len(set(seen)) == 3


def test_settlement_failure_pauses_with_error(tmp_path):
    store = ProjectStore(tmp_path / "fail.db")
    extensions = ExtensionStore.for_store(store)
    split = importer.split_manuscript(manuscript(2, toc=False))
    project = importer.create_imported_project(store, split, title="失败测试")
    extensions.put(project["id"], importer.JOB_KEY, importer.new_job("x", 2, 1))

    async def broken(_request):
        raise RuntimeError("模型连接失败")

    from app.writing.requests import ChapterActionRequest
    from app.review.memory_settlement import _apply_director_memory

    job = asyncio.run(importer.run_import_settlement(
        store=store, extensions=extensions, project_id=project["id"], chapter_memory=broken,
        apply_memory=_apply_director_memory, request_factory=ChapterActionRequest,
    ))
    assert job["status"] == "paused" and "模型连接失败" in job["error"]
    assert job["settle_index"] == 0 and job["failed_chapters"][0]["index"] == 1


def test_import_refuses_target_project_with_prose(client):
    test_client, store, _ = client
    existing = store.create("已有正文")
    existing["chapters"][0]["content"] = PARAGRAPH
    store.save(existing["id"], existing)
    response = test_client.post(
        "/api/import/create",
        json={"name": "a.txt", "content_base64": b64(manuscript(2)), "target_project_id": existing["id"],
              "start_analysis": False},
    )
    assert response.status_code == 422


def test_plan_batches_samples_long_manuscripts():
    chapters = [{"content": "字" * 6000} for _ in range(60)]
    batches = importer.plan_batches(chapters, max_batches=5)
    selected = [b for b in batches if b["status"] == "pending"]
    assert len(selected) == 5
    assert selected[0]["index"] == 0 and selected[-1]["index"] == len(batches) - 1


# ------------------------------------------------------------------ graph


def graph_project():
    chapters = [{"id": f"c{i}", "title": f"第{i}章", "content": "林晚和顾川在雾港。" * 3} for i in range(1, 6)]
    return {
        "chapters": chapters,
        "characters": [
            {"id": "a", "name": "林晚", "aliases": ["晚晚"], "importance": "main"},
            {"id": "b", "name": "顾川", "aliases": [], "importance": "supporting"},
        ],
        "knowledge": {"entities": [], "relations": []},
        "memory": {
            "relationships": [
                {"left": "林晚", "right": "顾川", "state": "互相信任的盟友", "source_chapter_id": "c2",
                 "last_chapter_number": 2, "evidence_verified": True},
                {"left": "顾川", "right": "白先生", "state": "敌对", "source_chapter_id": "c4", "last_chapter_number": 4},
            ],
            "timeline": [
                {"id": "t1", "event": "收到匿名信", "chapter_id": "c1", "chapter_number": 1, "participants": ["林晚", "顾川"]},
                {"id": "t2", "event": "码头对峙", "chapter_id": "c4", "chapter_number": 4, "participants": ["顾川", "白先生"]},
            ],
            "plot_threads": [
                {"id": "p1", "title": "匿名信", "status": "closed", "created_chapter_number": 1, "closed_chapter_number": 4},
                {"id": "p2", "title": "白先生身份", "status": "open", "created_chapter_number": 3},
                {"id": "p3", "title": "未来伏笔", "status": "open", "created_chapter_number": 5},
            ],
            "facts": [], "continuity_notes": [], "description_ledger": [],
        },
    }


def test_story_graph_respects_temporal_boundary():
    early = build_story_graph(graph_project(), 3)
    assert {n["name"] for n in early["nodes"]} == {"林晚", "顾川"}
    assert len(early["edges"]) == 1
    edge = early["edges"][0]
    assert edge["polarity"] == 1 and edge["chapter"] == 2 and edge["weight"] >= 2  # + co-appearance
    assert [e["event"] for e in early["timeline"]] == ["收到匿名信"]
    threads = {t["title"]: t for t in early["threads"]}
    assert threads["匿名信"]["open"] and threads["匿名信"]["status"] == "open"
    assert "未来伏笔" not in threads

    late = build_story_graph(graph_project(), 5)
    names = {n["name"]: n for n in late["nodes"]}
    assert "白先生" in names and names["白先生"]["registered"] is False
    assert any(e["polarity"] == -1 for e in late["edges"])
    threads = {t["title"]: t for t in late["threads"]}
    assert threads["匿名信"]["payoff"] == 4 and not threads["匿名信"]["open"]
    assert late["stats"]["open_threads"] == 2


def test_story_graph_api(client):
    test_client, store, _ = client
    project = store.create("图谱")
    data = graph_project()
    project["chapters"] = data["chapters"]
    project["characters"] = data["characters"]
    project["memory"].update(data["memory"])
    store.save(project["id"], project)
    response = test_client.get(f"/api/projects/{project['id']}/story-graph?as_of=2")
    assert response.status_code == 200
    body = response.json()
    assert body["as_of"] == 2 and body["chapter_count"] == 5


# ------------------------------------------------------------------ export


def publish_project():
    return {
        "id": "p1",
        "title": "雾港",
        "premise": "旧书店里的匿名信",
        "narrative": {"target_chapters": 10},
        "chapters": [
            {"id": "c1", "title": "第1章 雾起", "content": "# 标题\n**林晚**推开门。\n\n> 顾川抬头。", "authority_state": "locked"},
            {"id": "c2", "title": "旧信", "content": "她拆开信。", "authority_state": "locked"},
            {"id": "c3", "title": "空章", "content": ""},
        ],
    }


def test_chinese_numbers():
    assert [export_formats.chinese_number(n) for n in (1, 10, 12, 20, 105, 1010, 2024)] == [
        "一", "十", "十二", "二十", "一百零五", "一千零一十", "二千零二十四"
    ]


def test_txt_export_strips_markdown_and_numbers_chapters():
    result = export_formats.export_txt(publish_project(), {"indent": True, "blank_line": True})
    text = result["content"]
    assert "第一章 雾起" in text and "第二章 旧信" in text and "空章" not in text
    assert "　　林晚推开门。" in text and "**" not in text and "#" not in text and ">" not in text
    assert result["chapters"][0]["words"] == count_cjk("标题林晚推开门顾川抬头")


def count_cjk(text):
    return export_formats.count_words(text)


def test_epub_and_docx_exports_are_valid_archives():
    epub = export_formats.export_epub(publish_project(), {"author": "测试"})
    archive = zipfile.ZipFile(io.BytesIO(epub["content"]))
    first = archive.infolist()[0]
    assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
    assert archive.read("mimetype") == b"application/epub+zip"
    opf = archive.read("OEBPS/content.opf").decode()
    assert "chapter-0002.xhtml" in opf and "<dc:title>雾港</dc:title>" in opf
    assert "第二章 旧信" in archive.read("OEBPS/nav.xhtml").decode()
    docx = export_formats.export_docx(publish_project())
    assert "第一章 雾起" in _docx_text(docx["content"])


def test_manuscript_export_api(client):
    test_client, store, _ = client
    project = store.create("导出")
    project["chapters"] = publish_project()["chapters"]
    project = store.save(project["id"], project)
    pid = project["id"]
    exported = test_client.post(f"/api/projects/{pid}/export/manuscript", json={"format": "epub"}).json()
    assert exported["filename"].endswith(".epub")
    assert zipfile.ZipFile(io.BytesIO(base64.b64decode(exported["content_base64"]))).testzip() is None
    assert test_client.post(f"/api/projects/{pid}/export/manuscript", json={"format": "rtf"}).status_code == 422


def test_txt_from_the_api_opens_in_notepad(client):
    test_client, store, _ = client
    project = store.create("记事本")
    project["chapters"] = publish_project()["chapters"]
    project = store.save(project["id"], project)
    url = f"/api/projects/{project['id']}/export/manuscript"
    raw = base64.b64decode(test_client.post(url, json={"format": "txt"}).json()["content_base64"])
    assert raw.startswith(b"\xef\xbb\xbf") and b"\n" not in raw.replace(b"\r\n", b"")
    assert "　　林晚推开门。" in raw.decode("utf-8-sig")
    pdf = test_client.post(url, json={"format": "pdf", "options": {"page_size": "a5"}}).json()
    assert base64.b64decode(pdf["content_base64"]).startswith(b"%PDF-")
    empty = store.create("空")["id"]
    assert test_client.post(f"/api/projects/{empty}/export/manuscript", json={"format": "pdf"}).status_code == 422


def test_removed_publishing_and_reader_endpoints_are_gone(client):
    test_client, store, _ = client
    pid = store.create("旧功能")["id"]
    assert test_client.post(f"/api/projects/{pid}/export/webnovel", json={"format": "txt"}).status_code in {404, 405}
    assert test_client.get(f"/api/projects/{pid}/publishing").status_code == 404
    assert test_client.post(f"/api/projects/{pid}/reader-simulation", json={}).status_code == 404
    assert test_client.get(f"/api/projects/{pid}/reader-reports").status_code == 404


def test_projects_with_records_from_removed_features_still_load(client):
    """Data written by v0.36 reader simulation / publishing is kept untouched."""
    test_client, store, _ = client
    project = store.create("旧数据")
    pid = project["id"]
    project["reader_reports"] = [{"id": "r1", "chapter_id": "c1"}]
    project["settings"]["publishing_legacy"] = {"chapters_per_day": 2}
    store.save(pid, project)
    extensions = ExtensionStore.for_store(store)
    extensions.put(pid, "publishing", {"chapters_per_day": 2, "chapter_status": {}})
    extensions.put(pid, "reader_job", {"id": "j1", "status": "running"})
    loaded = test_client.get(f"/api/projects/{pid}")
    assert loaded.status_code == 200, loaded.text
    body = loaded.json()
    assert body["reader_reports"] == [{"id": "r1", "chapter_id": "c1"}]
    assert body["settings"]["publishing_legacy"] == {"chapters_per_day": 2}
    assert extensions.get(pid, "publishing")["chapters_per_day"] == 2
    assert extensions.get(pid, "reader_job")["id"] == "j1"


def test_import_merge_keeps_characters_sharing_a_generic_alias_apart():
    from app.io.manuscript_import import merge_batch_results

    chapters = [{"content": "沈少爷推门而入。顾少爷没有抬头。阿默就是沈默。"}]
    batches = [
        {"status": "done", "chapter_indexes": [0], "result": {"characters": [
            {"name": "沈默", "aliases": ["少爷"]},
            {"name": "顾川", "aliases": ["少爷"]},
        ]}},
        {"status": "done", "chapter_indexes": [0], "result": {"characters": [
            {"name": "阿默", "aliases": ["沈默"]},
        ]}},
    ]
    merged = merge_batch_results(batches, chapters)
    names = sorted(item["name"] for item in merged["characters"])
    assert names == ["沈默", "顾川"]
    shen = next(item for item in merged["characters"] if item["name"] == "沈默")
    assert "阿默" in shen["aliases"]
