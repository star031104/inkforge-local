"""HTTP binding for acceptance and memory routes; logic lives in ``app.review.memory_service``."""
from __future__ import annotations

from app.api.routers.binding import bind_routes
from app.api.routers.editorial_support import EditorialContext
from app.core.routing import RouteTable
from app.review.memory_service import (
    install_memory_routes as _install_memory_handlers,
    install_memory_state_routes as _install_memory_state_handlers,
)


def install_memory_routes(ctx: EditorialContext) -> None:
    table = RouteTable()
    ctx.routes = table
    _install_memory_handlers(ctx)
    bind_routes(table, ctx.router)


def install_memory_state_routes(ctx: EditorialContext) -> None:
    table = RouteTable()
    ctx.routes = table
    _install_memory_state_handlers(ctx)
    bind_routes(table, ctx.router)
