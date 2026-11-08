"""HTTP binding for chapter audit and quality; logic lives in ``app.review.audit_service``."""
from __future__ import annotations

from app.api.routers.binding import bind_routes
from app.api.routers.editorial_support import EditorialContext
from app.core.routing import RouteTable
from app.review.audit_service import install_audit_routes as _install_audit_handlers


def install_audit_routes(ctx: EditorialContext) -> None:
    table = RouteTable()
    ctx.routes = table
    _install_audit_handlers(ctx)
    bind_routes(table, ctx.router)
