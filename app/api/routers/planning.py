"""HTTP binding for planning routes; logic lives in ``app.planning.service``."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from fastapi import APIRouter

from app.api.routers.binding import bind_routes
from app.planning.service import build_planning_handlers, routed_planning_settings

__all__ = ["PlanningRoutes", "create_planning_routes", "routed_planning_settings"]


@dataclass(frozen=True)
class PlanningRoutes:
    router: APIRouter
    chapter_plan: Callable[..., Any]


def create_planning_routes(
    *,
    find_chapter_callback: Callable[..., Any],
    indexed_retrieval_callback: Callable[..., Any],
    structured_completion_callback: Callable[..., Any],
) -> PlanningRoutes:
    handlers = build_planning_handlers(
        find_chapter_callback=find_chapter_callback,
        indexed_retrieval_callback=indexed_retrieval_callback,
        structured_completion_callback=structured_completion_callback,
    )
    router = bind_routes(handlers.routes, APIRouter(tags=["planning"]))
    return PlanningRoutes(router=router, chapter_plan=handlers.chapter_plan)
