"""Optional semantic recall: temporal filters, caching and RRF fusion."""
from __future__ import annotations

import json

import httpx

from app.api import container
from app.llm import embeddings
from app.storage.project_store import ProjectStore
from app.storage.semantic_index import reciprocal_rank_fusion


def _vector(text: str) -> list[float]:
    # Tiny deterministic "embedding": sword vs. rain topics.
    return embeddings.normalize([text.count("剑") + text.count("青霜") + 0.01, text.count("雨") + 0.01, 0.01])


def _install_fake_embeddings(monkeypatch, calls):
    original = httpx.Client

    def handler(request):
        body = json.loads(request.content)
        calls.append(len(body["input"]))
        return httpx.Response(200, json={"data": [
            {"index": i, "embedding": _vector(text)} for i, text in enumerate(body["input"])
        ]})

    monkeypatch.setattr(embeddings.httpx, "Client", lambda **kw: original(**kw, transport=httpx.MockTransport(handler)))


def _project(store: ProjectStore) -> dict:
    project = store.create("语义检索")
    project["settings"].update({"base_url": "https://api.example.com/v1", "embedding_model": "toy-embed"})
    project["chapters"] = [
        {"id": "c1", "title": "一", "content": "她把那柄青霜压在船舷下，没人看见。" * 3, "summary": "藏剑"},
        {"id": "c2", "title": "二", "content": "雨下了一夜，渡口空无一人。" * 3, "summary": "夜雨"},
        {"id": "c3", "title": "三", "content": "第三章里剑被找到了。" * 3, "summary": "寻剑"},
    ]
    return store.save(project["id"], project)


def test_semantic_hits_respect_chapter_boundary_and_cache(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path / "p.db", tmp_path / "s.db")
    monkeypatch.setattr(container, "store", store)
    calls: list[int] = []
    _install_fake_embeddings(monkeypatch, calls)
    project = _project(store)
    hits = container._indexed_retrieval_hits(project, "她的兵器去了哪里 剑", 2, 6)
    assert hits and all(int(hit["chapter_number"] or 0) < 3 for hit in hits)
    assert any(hit["origin"] in {"semantic", "fts5+semantic"} for hit in hits)
    first_round = sum(calls)
    container._indexed_retrieval_hits(project, "剑", 2, 6)
    assert sum(calls) - first_round == 1  # only the query is embedded again


def test_disabled_or_failing_embeddings_fall_back_to_lexical(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path / "p.db", tmp_path / "s.db")
    monkeypatch.setattr(container, "store", store)
    project = _project(store)
    project["settings"]["embedding_model"] = ""
    plain = container._indexed_retrieval_hits(project, "渡口", 2, 6)
    assert all(hit["origin"] == "fts5" for hit in plain)
    project["settings"]["embedding_model"] = "toy-embed"

    def broken(settings, texts, **kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(container, "embed_texts", broken)
    assert container._indexed_retrieval_hits(project, "渡口", 2, 6) == plain


def test_rrf_marks_items_found_by_both():
    lexical = [{"source_id": "a", "kind": "passage", "rank": 1.0}, {"source_id": "b", "kind": "passage", "rank": 0.5}]
    semantic = [{"source_id": "b", "kind": "passage", "rank": 3.0}, {"source_id": "c", "kind": "fact", "rank": 2.0}]
    fused = reciprocal_rank_fusion(lexical, semantic, 3)
    assert fused[0]["source_id"] == "b" and fused[0]["origin"] == "fts5+semantic"
    assert {item["source_id"] for item in fused} == {"a", "b", "c"}
