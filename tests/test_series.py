"""Sequels inherit the previous book's end state as prior knowledge."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers.series import create_series_router
from app.storage.project_store import ProjectStore
from app.story.temporal_context import chapter_context
from app.writing.context_builder import build_prompt


def _book_one(store: ProjectStore) -> dict:
    project = store.create("渡口灯")
    project["settings"]["api_key"] = "secret-key"
    project["characters"] = [{"name": "沈鸢", "personality": "冷静", "location": "京城", "last_state_chapter_number": 2,
                              "knowledge_ledger": [{"chapter_number": 2, "fact": "师父未死"}]}]
    project["world_entries"] = [{"id": "w1", "title": "青霜剑", "content": "寒铁所铸", "keys": ["青霜"]}]
    project["chapters"] = [
        {"id": "a", "title": "一", "content": "沈鸢离开渡口。" * 20, "summary": "离开渡口"},
        {"id": "b", "title": "二", "content": "沈鸢入京，得知师父未死。" * 20, "summary": "入京得知师父未死"},
    ]
    project["memory"]["facts"] = [{"id": "f1", "text": "青霜剑在沈鸢手中", "source_chapter_id": "b", "chapter_number": 2}]
    project["memory"]["plot_threads"] = [{"id": "t1", "title": "师父为何诈死", "status": "open", "chapter_id": "b"}]
    return store.save(project["id"], project)


def test_sequel_carries_state_as_prior_knowledge(tmp_path):
    store = ProjectStore(tmp_path / "p.db", tmp_path / "s.db")
    one = _book_one(store)
    app = FastAPI()
    app.include_router(create_series_router(lambda: store))
    with TestClient(app) as client:
        response = client.post("/api/series/sequel", json={"project_id": one["id"], "title": "渡口灯·二"})
        assert response.status_code == 200
        two = response.json()
        listing = client.get(f"/api/series/{two['id']}").json()
    assert [book["order"] for book in listing["books"]] == [1, 2]
    assert two["series"]["previous_project_id"] == one["id"] and "入京得知师父未死" in two["series"]["recap"]
    assert store.get(two["id"])["settings"]["api_key"] == "secret-key"
    view = chapter_context(two, 0)
    assert any("青霜剑在沈鸢手中" in str(fact) for fact in view["memory"]["facts"])
    assert any(thread.get("title") == "师父为何诈死" for thread in view["memory"]["plot_threads"])
    character = two["characters"][0]
    assert character["last_state_chapter_number"] == 0 and character["location"] == "京城"
    build = build_prompt(two, {"project": two, "chapter_id": two["chapters"][0]["id"], "mode": "continue"})
    assert "系列前作回顾" in "\n".join(str(m.get("content", "")) for m in build.messages)


def test_sync_pulls_unedited_traits_and_keeps_local_edits(tmp_path):
    store = ProjectStore(tmp_path / "p.db", tmp_path / "s.db")
    one = _book_one(store)
    app = FastAPI()
    app.include_router(create_series_router(lambda: store))
    with TestClient(app) as client:
        two = client.post("/api/series/sequel", json={"project_id": one["id"]}).json()
        one = store.get(one["id"])
        one["characters"][0]["personality"] = "冷静而多疑"
        one["characters"].append({"name": "老周", "personality": "憨厚"})
        one["world_entries"][0]["content"] = "寒铁所铸，剑身有裂"
        one["world_entries"].append({"id": "w2", "title": "渡口", "content": "南岸"})
        store.save(one["id"], one)
        result = client.post("/api/series/sync", json={"project_id": two["id"]}).json()
        report = result["report"]
        assert report["characters_updated"] == ["沈鸢"] and report["characters_added"] == ["老周"]
        assert report["entries_updated"] == ["青霜剑"] and report["entries_added"] == ["渡口"]
        two = store.get(two["id"])
        two["world_entries"][0]["content"] = "本书改写的设定"
        store.save(two["id"], two)
        one = store.get(one["id"])
        one["world_entries"][0]["content"] = "又改了"
        store.save(one["id"], one)
        report = client.post("/api/series/sync", json={"project_id": two["id"]}).json()["report"]
        assert "青霜剑" in report["kept_local"]
