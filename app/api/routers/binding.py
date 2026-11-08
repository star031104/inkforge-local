"""Bind transport-neutral service route tables to FastAPI routers."""
from __future__ import annotations

import functools
import inspect
import typing
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException

from app.core.routing import RouteTable, ServiceError


def http_endpoint(handler: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap a service handler so ``ServiceError`` becomes ``HTTPException``."""
    if inspect.iscoroutinefunction(handler):
        @functools.wraps(handler)
        async def endpoint(*args: Any, **kwargs: Any) -> Any:
            try:
                return await handler(*args, **kwargs)
            except ServiceError as exc:
                raise HTTPException(exc.status_code, exc.detail) from exc
    else:
        @functools.wraps(handler)
        def endpoint(*args: Any, **kwargs: Any) -> Any:
            try:
                return handler(*args, **kwargs)
            except ServiceError as exc:
                raise HTTPException(exc.status_code, exc.detail) from exc
    # FastAPI evaluates string annotations in the endpoint's own module; the
    # handlers live elsewhere, so hand it a signature with resolved types.
    hints = typing.get_type_hints(handler)
    signature = inspect.signature(handler)
    endpoint.__signature__ = signature.replace(
        parameters=[
            parameter.replace(annotation=hints.get(name, parameter.annotation))
            for name, parameter in signature.parameters.items()
        ],
        return_annotation=hints.get("return", signature.return_annotation),
    )
    return endpoint


def bind_routes(table: RouteTable, router: APIRouter) -> APIRouter:
    for entry in table.entries:
        router.add_api_route(
            entry.path, http_endpoint(entry.handler), methods=[entry.method], **entry.options
        )
    return router
