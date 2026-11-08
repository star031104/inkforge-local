"""Shared editorial-route pieces: proxies, result type and audit helpers."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from fastapi import APIRouter



class _StoreProxy:
    def __init__(self, provider: Callable[[], Any]):
        self._provider = provider

    def __getattr__(self, name: str) -> Any:
        return getattr(self._provider(), name)


class _LiveCallable:
    def __init__(self, provider: Callable[[], Callable[..., Any]]):
        self._provider = provider

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self._provider()(*args, **kwargs)


@dataclass(frozen=True)
class EditorialRoutes:
    router: APIRouter
    chapter_memory: Callable[..., Any]
    chapter_audit: Callable[..., Any]


class EditorialContext:
    """Attribute bag shared by the editorial route modules."""

    def __init__(self, **values: Any):
        self.__dict__.update(values)

    def register(self, *functions: Callable[..., Any]) -> None:
        for function in functions:
            setattr(self, function.__name__, function)


from app.review.editorial_signals import (  # noqa: E402,F401 - re-exported
    _GENERIC_ROLES,
    _NAMED_ENTITY_RES,
    _NAME_STOP,
    _PRONOUN_STARTS,
    _audit_attempts,
    _clean_entity,
    critic_risk_signals,
    new_named_entities,
)
