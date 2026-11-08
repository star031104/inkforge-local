"""Transport-neutral route tables and service errors.

Feature services (planning, review) describe their endpoints with a
:class:`RouteTable` and signal client-visible failures with
:class:`ServiceError`.  Only ``app.api`` binds a table to FastAPI and turns a
``ServiceError`` into an HTTP response, so the services stay free of the web
framework and can be called directly by the automatic director.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


class ServiceError(Exception):
    """A failure the caller should see, with an HTTP-style status code."""

    def __init__(self, status_code: int, detail: Any = ""):
        super().__init__(detail)
        self.status_code = int(status_code)
        self.detail = detail

    def __str__(self) -> str:
        return str(self.detail)


@dataclass(frozen=True)
class RouteEntry:
    method: str
    path: str
    handler: Callable[..., Any]
    options: dict[str, Any] = field(default_factory=dict)


class RouteTable:
    """Records ``(method, path, handler)`` in declaration order."""

    def __init__(self) -> None:
        self.entries: list[RouteEntry] = []

    def _add(self, method: str, path: str, **options: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(handler: Callable[..., Any]) -> Callable[..., Any]:
            self.entries.append(RouteEntry(method, path, handler, dict(options)))
            return handler

        return decorator

    def post(self, path: str, **options: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        return self._add("POST", path, **options)

    def get(self, path: str, **options: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        return self._add("GET", path, **options)
