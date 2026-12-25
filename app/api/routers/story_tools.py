"""Author tools: context report, thread board, plot paths, technique cards,
small-issue list, judge samples and the plain-draft trial.

Every tool receives the browser's project and returns a changed copy (or a
record); the browser saves it through the normal queue, so none of them can
race the editor.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.evaluation.flow_trial import write_direct_draft
from app.llm.errors import planning_exception_detail
from app.planning import plot_paths
from app.review import judge_samples, small_issues
from app.storage.schema.project import ensure_project_defaults
from app.story import thread_board
from app.writing import craft_study
from app.writing.context_report import compare_reports, context_report
from app.writing.requests import ChapterActionRequest

T = TypeVar("T")


class ToolRequest(BaseModel):
    project: dict[str, Any]


class ThreadActionRequest(ToolRequest):
    action: str
    thread_id: str
    target_id: str = ""
    value: str = Field(default="", max_length=300)


class PathRequest(ToolRequest):
    span: int = Field(default=plot_paths.DEFAULT_SPAN, ge=1, le=plot_paths.MAX_SPAN)
    wish: str = Field(default="", max_length=800)


class ChoiceRequest(ToolRequest):
    id: str


class StudyRequest(ToolRequest):
    source_ids: list[str] = Field(min_length=1, max_length=20)


class IssuesRequest(ToolRequest):
    ids: list[str] = Field(min_length=1, max_length=600)
    action: str


class ChapterRequest(ToolRequest):
    chapter_id: str


def _apply(change: Callable[[], T]) -> T:
    try:
        return change()
    except KeyError as exc:
        raise HTTPException(404, "要处理的内容不存在，请刷新后重试") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


async def _ask_model(call: Awaitable[T], label: str) -> T:
    try:
        return await call
    except (HTTPException, KeyError):
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - surface provider errors readably
        raise HTTPException(502, f"{label}失败：{planning_exception_detail(exc)}") from exc


def create_story_tools_router(
    *,
    store_provider: Callable[[], Any],
    find_chapter: Callable[[dict[str, Any], str], tuple[int, dict[str, Any]]],
    structured_completion_provider: Callable[[], Callable[..., Any]],
    chapter_audit_provider: Callable[[], Callable[..., Any]],
) -> APIRouter:
    router = APIRouter(tags=["story-tools"])

    def snapshot_report(snapshot_id: str) -> dict[str, Any]:
        snapshot = store_provider().get_context_snapshot(snapshot_id)
        if not snapshot:
            raise HTTPException(404, "上下文快照不存在")
        return context_report(snapshot)

    @router.get("/api/context-report/{snapshot_id}")
    async def report(snapshot_id: str, compare_to: str = "") -> dict[str, Any]:
        current = snapshot_report(snapshot_id)
        if compare_to:
            current["changes"] = compare_reports(snapshot_report(compare_to), current)
        return current

    @router.post("/api/threads/board")
    async def threads(body: ToolRequest) -> dict[str, Any]:
        return thread_board.thread_board(ensure_project_defaults(body.project))

    @router.post("/api/threads/action")
    async def thread_action(body: ThreadActionRequest) -> dict[str, Any]:
        project = ensure_project_defaults(body.project)
        updated = _apply(lambda: thread_board.apply_action(
            project, body.action, body.thread_id, target_id=body.target_id, value=body.value
        ))
        return {"project": updated, "board": thread_board.thread_board(updated)}

    @router.post("/api/plot-paths/propose")
    async def propose(body: PathRequest) -> dict[str, Any]:
        project = ensure_project_defaults(body.project)
        session = await _ask_model(
            plot_paths.propose_paths(project, structured_completion_provider(), span=body.span, wish=body.wish), "剧情推演"
        )
        return {"session": session}

    @router.post("/api/plot-paths/choose")
    async def choose(body: ChoiceRequest) -> dict[str, Any]:
        project = ensure_project_defaults(body.project)
        updated, changed = _apply(lambda: plot_paths.choose_path(project, body.id))
        return {"project": updated, "chapters": changed}

    @router.post("/api/craft-study")
    async def study(body: StudyRequest) -> dict[str, Any]:
        project = ensure_project_defaults(body.project)
        if len(project["craft_studies"]) >= craft_study.MAX_CARDS:
            raise HTTPException(422, f"最多保留 {craft_study.MAX_CARDS} 张写法卡，请先删除不用的")
        return {"card": await _ask_model(
            craft_study.study_source(project, body.source_ids, structured_completion_provider()), "拆书"
        )}

    @router.post("/api/small-issues/board")
    async def issues(body: ToolRequest) -> dict[str, Any]:
        return small_issues.small_issue_board(ensure_project_defaults(body.project))

    @router.post("/api/small-issues/settle")
    async def settle(body: IssuesRequest) -> dict[str, Any]:
        project = ensure_project_defaults(body.project)
        updated, changed = _apply(lambda: small_issues.settle_small_issues(project, body.ids, body.action))
        return {"project": updated, "changed": changed, "board": small_issues.small_issue_board(updated)}

    @router.post("/api/judge-samples/report")
    async def judge_report(body: ToolRequest) -> dict[str, Any]:
        return judge_samples.judge_report(ensure_project_defaults(body.project))

    @router.post("/api/judge-samples/freeze")
    async def freeze(body: ChapterRequest) -> dict[str, Any]:
        project = ensure_project_defaults(body.project)
        _apply(lambda: judge_samples.freeze_sample(project, body.chapter_id))
        return {"samples": project["judge_samples"], "report": judge_samples.judge_report(project)}

    @router.post("/api/judge-samples/recheck")
    async def recheck(body: ChoiceRequest) -> dict[str, Any]:
        project = ensure_project_defaults(body.project)
        sample = next((item for item in judge_samples.judge_samples(project) if item.get("id") == body.id), None)
        if sample is None:
            raise HTTPException(404, "样章不存在")
        find_chapter(project, sample["chapter_id"])  # 404 when its chapter was deleted
        settings = project.get("settings", {})
        audit = await _ask_model(chapter_audit_provider()(ChapterActionRequest(
            project=project, chapter_id=sample["chapter_id"], draft=sample["draft"],
            instruction="样章重评", config={"force_full_audit": True, "critic_budget": "full"},
        )), "样章重评")
        model = str(settings.get("planning_model") or settings.get("model", ""))
        _apply(lambda: judge_samples.record_run(project, body.id, audit, model))
        return {"samples": project["judge_samples"], "report": judge_samples.judge_report(project)}

    @router.post("/api/flow-trial")
    async def flow_trial(body: ChapterRequest) -> dict[str, Any]:
        project = ensure_project_defaults(body.project)
        index, _chapter = find_chapter(project, body.chapter_id)
        return {"trial": await _ask_model(write_direct_draft(project, index), "对照稿生成")}

    return router
