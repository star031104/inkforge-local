"""Series of books: list, create a sequel, sync settings from the previous book."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.storage.project_store import ProjectStore
from app.storage.schema.project import ensure_project_defaults
from app.story.series import build_sequel, mark_series_start, series_info, sync_from_previous


class SequelRequest(BaseModel):
    project_id: str
    title: str = Field(default="", max_length=120)


class SeriesSyncRequest(BaseModel):
    project_id: str


def create_series_router(store_provider: Callable[[], ProjectStore]) -> APIRouter:
    router = APIRouter(tags=["series"])

    def load(project_id: str) -> dict[str, Any]:
        project = store_provider().get(project_id)
        if not project:
            raise HTTPException(404, "项目不存在")
        return ensure_project_defaults(project)

    @router.get("/api/series/{project_id}")
    async def series_books(project_id: str) -> dict[str, Any]:
        project = load(project_id)
        info = series_info(project)
        books = []
        if info.get("id"):
            store = store_provider()
            for item in store.list():
                other = store.get(item["id"]) or {}
                other_info = series_info(other)
                if other_info.get("id") == info["id"]:
                    books.append({
                        "id": item["id"], "title": item["title"], "order": int(other_info.get("order", 1) or 1),
                        "chapter_count": item["chapter_count"], "updated_at": item["updated_at"],
                    })
            books.sort(key=lambda book: book["order"])
        return {"series": {key: value for key, value in info.items() if key != "recap"}, "has_recap": bool(info.get("recap")), "books": books}

    @router.post("/api/series/sequel")
    async def series_sequel(body: SequelRequest) -> dict[str, Any]:
        store = store_provider()
        source = load(body.project_id)
        if not any(str(chapter.get("content", "")).strip() for chapter in source.get("chapters", [])):
            raise HTTPException(400, "前作还没有正文，无法生成续作")
        created = store.create(body.title.strip() or f"{source.get('title', '未命名故事')}·续")
        sequel = build_sequel(source, body.title.strip(), created)
        sequel["id"] = created["id"]
        saved = store.save(created["id"], sequel, reason="series-sequel")
        if not series_info(source).get("id"):
            store.save(body.project_id, mark_series_start(source, sequel["series"]["id"]), reason="series-start")
        return saved

    @router.post("/api/series/sync")
    async def series_sync(body: SeriesSyncRequest) -> dict[str, Any]:
        store = store_provider()
        target = load(body.project_id)
        previous_id = str(series_info(target).get("previous_project_id", ""))
        if not previous_id:
            raise HTTPException(400, "该作品没有前作")
        source = load(previous_id)
        report = sync_from_previous(target, source)
        if any(report[key] for key in ("characters_updated", "characters_added", "entries_added", "entries_updated")):
            target = store.save(body.project_id, target, reason="series-sync")
        return {"project": target, "report": report}

    return router
