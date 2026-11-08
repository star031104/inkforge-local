"""Request contracts for book, volume and chapter planning."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class PlanningRequest(BaseModel):
    project: dict[str, Any]
    instruction: str = ""
    volume_id: str = ""


class ApplyVolumeRequest(BaseModel):
    project: dict[str, Any]
    volume_id: str
