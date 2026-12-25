"""HTTP routes for 改编输出 (script, storyboard, interactive story)."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app.io import adaptation
from app.llm.errors import planning_exception_detail
from app.storage.extension_store import ExtensionStore
from app.storage.schema.project import ensure_project_defaults


def create_adaptation_router(
    store_provider: Callable[[], Any], structured_completion_provider: Callable[[], Callable[..., Any]]
) -> APIRouter:
    router = APIRouter(prefix="/api/projects/{project_id}/adaptations", tags=["adaptation"])

    def load(project_id: str) -> dict[str, Any]:
        project = store_provider().get(project_id)
        if project is None:
            raise HTTPException(404, "作品不存在")
        return ensure_project_defaults(project)

    def extensions() -> ExtensionStore:
        return ExtensionStore.for_store(store_provider())

    @router.get("")
    async def status(project_id: str) -> dict[str, Any]:
        stored = extensions().get(project_id, adaptation.STORE_KEY)
        return {"formats": adaptation.FORMATS, "chapters": adaptation.adaptation_status(load(project_id), stored)}

    @router.post("/{fmt}/{chapter_id}")
    async def adapt(project_id: str, fmt: str, chapter_id: str) -> dict[str, Any]:
        project = load(project_id)
        chapter = next((item for item in project["chapters"] if str(item.get("id", "")) == chapter_id), None)
        if chapter is None:
            raise HTTPException(404, "章节不存在")
        try:
            record = await adaptation.adapt_chapter(project, chapter, fmt, structured_completion_provider())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 - surface provider errors readably
            raise HTTPException(502, f"改编失败：{planning_exception_detail(exc)}") from exc
        stored = extensions().update(
            project_id, adaptation.STORE_KEY,
            lambda current: adaptation.save_adaptation(current, fmt, chapter_id, record), {},
        )
        return {"chapters": adaptation.adaptation_status(project, stored)}

    @router.get("/{fmt}/download")
    async def download(project_id: str, fmt: str, chapters: str = "") -> Response:
        stored = extensions().get(project_id, adaptation.STORE_KEY)
        try:
            name, media_type, content = adaptation.export_adaptation(
                load(project_id), stored, fmt, [item for item in chapters.split(",") if item]
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return Response(
            content.encode("utf-8"), media_type=media_type,
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
        )

    return router
