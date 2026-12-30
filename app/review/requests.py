"""Request contracts for chapter acceptance, memory and editorial workflow."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ApplyMemoryRequest(BaseModel):
    project: dict[str, Any]
    chapter_id: str
    result: dict[str, Any]
    commit_id: str = ""


class AcceptChapterRequest(BaseModel):
    project: dict[str, Any]
    chapter_id: str
    lock: bool = True
    force: bool = False
    audit: dict[str, Any] = Field(default_factory=dict)
    contract_scan: dict[str, Any] = Field(default_factory=dict)


class WorkflowStageRequest(BaseModel):
    project: dict[str, Any]
    chapter_id: str
    stage: str


class ContractScanRequest(BaseModel):
    project: dict[str, Any]
    chapter_id: str
    draft: str = ""


class RepairStatusRequest(BaseModel):
    project: dict[str, Any]
    task_id: str
    status: str


class RepairAddRequest(BaseModel):
    project: dict[str, Any]
    chapter_id: str
    text: str = Field(min_length=4, max_length=600)


class RepairFoundRequest(BaseModel):
    project: dict[str, Any]
    keys: list[str] = Field(min_length=1, max_length=2000)


class MemoryCommitStatusRequest(BaseModel):
    project: dict[str, Any]
    chapter_id: str
    commit_id: str
    error: str = ""


class ManuscriptHealthRequest(BaseModel):
    project: dict[str, Any]


class ProjectRequest(BaseModel):
    project: dict[str, Any]
