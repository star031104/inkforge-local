"""Director chapter phase: the per-chapter write → audit → revise → settle loop."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.writing.requests import ChapterActionRequest
from app.core.clock import utc_now
from app.core.effort import chapter_effort
from app.writing.prose import _prose_looks_truncated, _trim_incomplete_prose_tail
from app.review.editorial_workflow import enqueue_repair, lock_chapter, stable_hash
from app.story.memory_extraction import local_memory_result
from app.story.memory_integrity import get_memory_commit, mark_memory_commit, memory_outdated
from app.review.manuscript_quality import manuscript_health_report
from app.llm.errors import planning_exception_detail
from app.llm.telemetry import usage_scope
from app.review.chapter_edits import ChapterEdit, edit_event, needs_new_text
from app.review.contracts import scan_contracts
from app.review.editorial_policy import (
    _audit_issues,
    accepted_contradictions,
    audit_failure_reasons,
    failure_summary,
    merge_contract_violations,
    _director_manuscript_gate_failures,
    _quality_directives,
    _refinement_candidate_passes,
    _refinement_candidate_rank,
    _systemic_quality_issues,
)
from app.writing.candidate_selection import read_plainly
from app.writing.craft_settings import craft_setting
from app.review.memory_settlement import _apply_director_memory
from app.review.volume_review import run_volume_review, volume_ending_at
from app.review.audit_votes import voted_audit
from app.review.small_issues import record_small_issues, refresh_small_issues, small_issues
from app.story.story_digest import arc_ranges
from app.review.literary_review import DIMENSIONS, review_chapter
from app.storage.project_service import ProjectConflictError
from app.story.chapter_contract import unfinished_items
from app.story.own_plan import SAID_BY_HIM, said_of, stands, wish_of, with_his_wish
from app.story.standing_errors import note_standing_errors
from app.story.temporal_context import finish_memory_rebuild
from app.director.arc_upkeep import run_arc_upkeep
from app.director.common import TaskStoppedError, _craft_overrides
from app.director.context import DirectorContext
from app.director.final_fixes import (
    CUTTING, MENDING, READING, WEIGHING, correct_in_place, correction_event, step_event, tightened_draft, tightened_event, weighed_draft,
    weighed_event, with_word,
)
from app.planning.model import apply_volume_routes
from app.planning.old_days import run_out
from app.planning.plan_facts import plan_facts_events, route_changes
from app.planning.rolling_replan import apply_replan_changes
from app.director.draft_choice import (
    chapter_plan_brief,
    confirm_revision_audit,
    keep_first_draft,
    retry_note,
    revision_is_better,
    what_went_wrong,
    with_what_both_have,
)

# The card says it in one sentence, and a chapter can be written with that.
OLD_DAYS_TRIED = 2
# Where the network does not answer, each try costs a chapter its waiting time.
LOOK_UPS_TRIED, LOOK_UPS_REST = 2, 5


def _near_miss(audit: dict, threshold: int) -> bool:
    """A failed chapter scoring within 10 points of the bar with no high issue."""
    issues = [
        *(audit.get("issues") or []),
        *((audit.get("local_checks") or {}).get("issues") or []),
    ]
    has_high = any(
        isinstance(item, dict) and str(item.get("severity", "")).lower() == "high"
        for item in issues
    )
    return not has_high and int(audit.get("score", 0) or 0) >= threshold - 10


def _begun(task: dict, chapter: dict) -> bool:
    """Whether a part of this chapter is written, from the plan that stands in it.

    Planned anew after a pause, the text was held to scenes nobody had written,
    and the scenes that were kept no longer fitted what was asked for.
    """
    return bool((chapter.get("plan") or {}).get("goal")) and not chapter.get("plan_stale") and any(
        isinstance(kept, dict) and kept.get("chapter_id") == chapter.get("id") and str(kept.get("draft", "")).strip()
        for kept in (task.get("chapter_draft_checkpoint"), task.get("prose_stream_checkpoint"))
    )


def _missing_memory(chapter: dict) -> str:
    """``"provisional"``, ``"accepted"`` or ``""``: written text no memory covers."""
    content = str(chapter.get("content", "")).strip()
    state, status = str(chapter.get("authority_state", "")), str(chapter.get("memory_status", ""))
    if len(content) < 100:
        return ""
    settlement = chapter.get("settlement") or {}
    if chapter.get("memory_stale") or memory_outdated(chapter):
        if not settlement and not chapter.get("accepted_content_hash") and state not in {"locked", "reviewed"}:
            return ""  # the author's own draft, not accepted yet
        return "provisional" if settlement.get("provisional") else "accepted"
    if state == "reviewed" and status in {"quarantined", "provisional_pending"}:
        return "provisional"
    if (
        state == "locked"
        and status in {"settlement_pending", "state_degraded"}
        and not chapter.get("settlement")
        and chapter.get("locked_content_hash") == stable_hash(content)
    ):
        return "accepted"  # approved, but its extraction was interrupted
    return ""


def _gap_note(chapter: dict, number: int) -> str:
    if chapter.get("memory_stale"):
        return f"前面的章节增删或调过次序，正在按顺序重新提取第 {number} 章的记忆"
    if memory_outdated(chapter):
        return f"第 {number} 章的正文改过，正在按改后的正文重新提取这一章的记忆"
    return f"第 {number} 章已在书稿中但缺少记忆，正在补写"


def install(ctx: DirectorContext) -> None:
    """Define the chapters closures on ``ctx``."""
    store = ctx.store
    chapter_audit = ctx.chapter_audit
    chapter_plan = ctx.chapter_plan
    _director_candidate_gate_failures = ctx._director_candidate_gate_failures
    _director_event = ctx._director_event
    _save_director_task = ctx._save_director_task
    _record_planning_debt = ctx._record_planning_debt
    _quality_debt_index = ctx._quality_debt_index
    _remove_quality_debt = ctx._remove_quality_debt
    _director_repair_memory = ctx._director_repair_memory
    _director_after_audit = ctx._director_after_audit
    _director_settle_hooks = ctx._director_settle_hooks
    _director_rolling_replan = ctx._director_rolling_replan
    _director_settle_scales = ctx._director_settle_scales
    director_read_routes = ctx.director_read_routes
    director_old_days = ctx.director_old_days
    director_learned = ctx.director_learned
    director_real_facts = ctx.director_real_facts
    _director_chapter_memory = ctx._director_chapter_memory
    _director_generate_prose = ctx._director_generate_prose
    _director_initial_draft = ctx._director_initial_draft
    _director_mend_chapter = ctx._director_mend_chapter
    _director_tighten = ctx._director_tighten
    _director_weigh = ctx._director_weigh

    def _ranked(candidate: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
        return {**candidate, "rank": _refinement_candidate_rank(
            candidate["draft"], candidate["audit"], candidate["contract"],
            int(config["quality_threshold"]), int(config["target_words"]),
        )}

    async def _read_candidate(
        task: dict[str, Any], project: dict[str, Any], chapter: dict[str, Any], index: int,
        draft: str, attempt: int, *, votes: int = 1, confirm: bool = True,
    ) -> dict[str, Any]:
        """Audit and rank one draft.  ``confirm`` re-reads in full what passed a revision check."""
        config = task["config"]
        threshold = int(config["quality_threshold"])
        request = ChapterActionRequest(
            project=project, chapter_id=chapter["id"], draft=draft, instruction="自动导演整章审计",
            config=_craft_overrides(task),
        )
        audit = await voted_audit(chapter_audit, request, votes)
        if confirm:
            audit = await confirm_revision_audit(chapter_audit, request, audit, threshold)
        contract_result = scan_contracts(project, chapter, draft, index + 1)
        merge_contract_violations(audit, contract_result, "按契约要求修订本章后重新扫描。")
        return _ranked({"draft": draft, "audit": audit, "contract": contract_result, "attempt": attempt}, config)

    async def _director_volume_review(
        task: dict[str, Any], project: dict[str, Any], index: int
    ) -> dict[str, Any]:
        """Whole-volume review after a volume's last chapter; never stops the run."""
        volume = volume_ending_at(project, index + 1)
        if volume is None:
            return project
        title = str(volume.get("title", "")) or f"第{volume.get('number', '')}卷"
        try:
            _save_director_task(task, f"《{title}》已写完，正在整卷回顾")
            entry = await run_volume_review(
                project, str(volume.get("id", "")), completion=ctx.run_structured_completion
            )
            project = store.save(project["id"], project, reason=f"director-volume-review-{index + 1}")
            queued = sum(1 for item in entry["report"]["repair_tasks"] if item.get("status") == "queued")
            _director_event(task, f"《{title}》整卷回顾完成，新增精修任务 {queued} 项", "success")
        except TaskStoppedError:
            raise
        except Exception as exc:  # noqa: BLE001 - a review failure must not stop the director
            _director_event(task, f"《{title}》整卷回顾未完成（不影响继续写作）：{str(exc)[:200]}", "warning")
        return project

    async def _after_chapter(
        task: dict[str, Any], project: dict[str, Any], index: int
    ) -> dict[str, Any]:
        """Literary note and end-of-arc upkeep; neither can stop the run."""
        config = task.get("config", {})
        completion = ctx.run_structured_completion
        updated = project
        if craft_setting(project, "literary_review", config):
            try:
                review = await review_chapter(
                    project["chapters"][index], project.get("settings", {}), completion
                )
                updated = deepcopy(updated)
                updated["chapters"][index]["literary_review"] = review
                _director_event(
                    task,
                    f"第 {index + 1} 章文学评审（只作参考）："
                    + "、".join(f"{label}{review['scores'][key]}" for key, label in DIMENSIONS.items()),
                    "info",
                )
            except TaskStoppedError:
                raise
            except Exception as exc:  # noqa: BLE001 - an opinion is optional
                _director_event(task, f"第 {index + 1} 章文学评审跳过：{str(exc)[:160]}", "info")
        if craft_setting(project, "small_issues", config):
            if updated is project:
                updated = deepcopy(updated)
            refresh_small_issues(updated)
            record_small_issues(updated, index)
            if index + 1 in {end for _start, end in arc_ranges(updated)}:
                waiting = sum(1 for item in small_issues(updated) if item.get("status") == "open")
                if waiting:
                    _director_event(
                        task, f"这段故事弧写完了，质量债清单里有 {waiting} 条小问题，可以集中处理", "info"
                    )
        if craft_setting(project, "story_upkeep", config):
            try:
                updated, notes = await run_arc_upkeep(updated, index, completion)
                for level, message in notes:
                    _director_event(task, message, level)
            except TaskStoppedError:
                raise
            except Exception as exc:  # noqa: BLE001 - upkeep is retried after the next chapter
                _director_event(task, f"故事弧整理未完成（不影响继续写作）：{str(exc)[:160]}", "warning")
        if updated == project:
            return project
        try:
            saved = store.save(
                project["id"], updated, reason=f"director-after-chapter-{index + 1}",
                expected_updated_at=str(project.get("updated_at", "")) or None,
            )
        except ProjectConflictError:
            # The author saved meanwhile.  These notes are optional; theirs are not.
            _director_event(task, f"第 {index + 1} 章收尾整理期间作品已被修改，本次整理已放弃", "warning")
            return store.get(project["id"]) or project
        _save_director_task(task, f"第 {index + 1} 章收尾整理完成")
        return saved

    async def _settle_written(
        task: dict[str, Any], project: dict[str, Any], index: int, audit: dict[str, Any],
        *, provisional: bool = True, settle_ledger: bool = True,
    ) -> list[str]:
        """Remember a chapter whose text is already in the book; never stops the run.

        Same evidence-checked extraction as a freshly accepted chapter.  With
        ``provisional`` the settlement is marked, so an approved revision
        replaces it.
        """
        chapter = project["chapters"][index]
        draft = str(chapter.get("content", ""))
        unsettled = "quarantined" if provisional else str(chapter.get("memory_status", ""))

        def failed(reason: str) -> list[str]:
            chapter["memory_status"] = unsettled
            detail = f"第 {index + 1} 章记忆没有写入：{reason}"
            _director_event(task, detail, "warning")
            return [detail]

        boundary = int(project.get("memory", {}).get("stale_from_chapter", 0) or 0)
        if boundary and boundary < index + 1:
            # Settling out of order is refused; do not pay for the extraction.
            return failed(f"请先从第 {boundary} 章起重新结算记忆")
        if provisional:
            chapter["memory_status"] = "provisional_pending"
        try:
            memory = await _director_chapter_memory(task, project, chapter, draft)
            _apply_director_memory(project, chapter, memory)
            await _director_repair_memory(task, project, chapter)
            if settle_ledger:
                _director_settle_hooks(task, project, chapter, index, draft, audit)
            warnings = [str(item) for item in memory.get("warnings", [])]
            if not provisional:
                commit_id = str(chapter.get("memory_commit_id", ""))
                if get_memory_commit(project, commit_id):
                    mark_memory_commit(project, chapter, commit_id, "committed", warnings=warnings)
                chapter["memory_status"] = "committed"
                return warnings
        except TaskStoppedError:
            raise
        except Exception as exc:  # noqa: BLE001 - writing goes on, the next run retries
            return failed(planning_exception_detail(exc))
        chapter["settlement"]["provisional"] = True
        chapter["memory_status"] = "provisional"
        return ["本章未过审，内容以暂定记忆保存，精修通过后会重新提取", *warnings]

    async def _open_volume(task: dict[str, Any], project: dict[str, Any], index: int) -> dict[str, Any]:
        """Read a volume once more before its first chapter, now next to the text in front of it.

        It was planned before that text existed.  Never stops the run.
        """
        volume = next(
            (
                item for item in project.get("planning", {}).get("volumes", [])
                if int(item.get("chapter_start", 0) or 0) == index + 1 and item.get("chapters")
            ),
            None,
        )
        opened = task.setdefault("opened_volumes", [])
        if not index or volume is None or volume["id"] in opened or not craft_setting(project, "rolling_replan", task.get("config")):
            return project
        title = str(volume.get("title", "")) or f"第{volume.get('number', '')}卷"
        _save_director_task(task, f"《{title}》动笔之前，对着已经写好的正文再读一遍这一卷的规划")
        opened.append(volume["id"])
        try:
            routes, beats, notes = await director_read_routes(project, volume, volume["chapters"])
        except TaskStoppedError:
            raise
        except Exception as exc:  # noqa: BLE001 - the plan stays as it is
            _director_event(task, f"《{title}》的规划没有重新核对，照原计划继续：{planning_exception_detail(exc)}", "warning")
            return project
        for note in notes or [f"《{title}》的规划和已经写好的正文对得上"]:
            _director_event(task, note, "success" if notes == [] or note.startswith("通读") else "warning")
        if routes == volume["chapters"] and beats == (volume.get("beats") or []):
            return project
        updated = deepcopy(project)
        planned = next(item for item in updated["planning"]["volumes"] if item["id"] == volume["id"])
        planned.update(chapters=routes, beats=beats)
        try:
            return store.save(
                project["id"], apply_volume_routes(updated, volume["id"]), reason=f"director-volume-opened-{index + 1}",
                expected_updated_at=str(project.get("updated_at", "")) or None,
            )
        except ProjectConflictError:
            _director_event(task, f"核对《{title}》的规划期间作品已被修改，这次核对已放弃", "warning")
            return store.get(project["id"]) or project

    async def _fill_memory_gaps(task: dict[str, Any], project: dict[str, Any]) -> dict[str, Any]:
        """Settle written chapters the memory missed, or that were changed since, before writing after them."""
        count = len(project.get("chapters", []))
        for index in range(count):
            chapter = project["chapters"][index]
            kind = _missing_memory(chapter)
            if not kind:
                if chapter.get("memory_stale"):
                    finish_memory_rebuild(project, chapter)  # nothing to remember here: the ones behind it come next
                continue
            known = bool(chapter.get("settlement"))
            with usage_scope(task["project_id"], chapter.get("id", "")), chapter_effort(read_plainly(project, chapter, index)):
                _save_director_task(task, _gap_note(chapter, index + 1))
                if kind == "provisional":
                    chapter["authority_state"] = "reviewed"
                elif not (chapter.get("authority_state") == "locked" and chapter.get("locked_content_hash") == stable_hash(str(chapter["content"]).strip())):
                    # The author changed it and let the director write on: their words stand.
                    lock_chapter(chapter, actor="author-edit")
                is_latest = not any(
                    str(item.get("content", "")).strip() for item in project["chapters"][index + 1:]
                )
                warnings = await _settle_written(
                    task, project, index, {}, provisional=kind == "provisional",
                    # Accepted chapters met the hook ledger when they were accepted;
                    # an older chapter must not open hooks later ones already passed.
                    settle_ledger=kind == "provisional" and is_latest and not known,
                )
                chapter.setdefault("execution", {})["warnings"] = warnings
                project = store.save(
                    project["id"], project, reason=f"director-chapter-{index + 1}-memory-filled"
                )
                checkpoint = task.get("chapter_draft_checkpoint") or {}
                if checkpoint.get("chapter_id") == chapter.get("id"):
                    task.pop("chapter_draft_checkpoint", None)
                    task.pop("prose_stream_checkpoint", None)
                    task["completed_chapters"] = index + 1
                _save_director_task(task, f"第 {index + 1} 章记忆补写结束")
        return project

    async def _stock_old_days(task: dict[str, Any], project: dict[str, Any], config: dict[str, Any], index: int) -> dict[str, Any]:
        """The book with small things for the lead to remember, when the next chapter may need one and none is left."""
        if (
            not craft_setting(project, "old_days", config) or int(task.get("old_days_failed", 0) or 0) >= OLD_DAYS_TRIED
            or not run_out(project, index)
        ):
            return project
        _save_director_task(task, "人物卡上说主角从前的话只有一两句，正在给他备几件具体的小事，往后隔几章想起一件")
        characters, notes = await director_old_days(project, index)
        changed = characters != project.get("characters")
        for note in notes:
            _director_event(task, note, "success" if changed else "warning")
        if changed:
            project = store.save(project["id"], {**project, "characters": characters}, reason="director-old-days")
        else:
            task["old_days_failed"] = int(task.get("old_days_failed", 0) or 0) + 1
        _save_director_task(task)
        return project

    async def _look_up_learned(task: dict[str, Any], project: dict[str, Any], config: dict[str, Any], index: int) -> dict[str, Any]:
        """The book with what everybody has found out by now written on his card, so that nobody speaks of what he has not been told."""
        if not index or not craft_setting(project, "plan_facts", config):
            return project
        characters, notes = await director_learned(project, index)
        if characters == project.get("characters"):
            return project
        for note in notes:
            _director_event(task, note, "success")
        return store.save(project["id"], {**project, "characters": characters}, reason=f"director-chapter-{index + 1}-learned")

    async def _look_up_facts(task: dict[str, Any], project: dict[str, Any], config: dict[str, Any], index: int) -> dict[str, Any]:
        """The book with what this chapter touches of the real world looked up; after two failures in a row it is left alone for a few chapters."""
        if craft_setting(project, "web_lookup", config) == "off" or index < int(task.get("look_ups_rest_until", 0) or 0):
            return project
        found = await director_real_facts(project, index, wish_of(project["chapters"][index]))
        for line in found.said:
            _director_event(task, f"第 {index + 1} 章：{line}", "success" if any(note["facts"] for note in found.notes) else "info")
        failures = int(task.get("look_ups_failed", 0) or 0) + 1 if found.failed else 0
        if failures >= LOOK_UPS_TRIED:
            failures, task["look_ups_rest_until"] = 0, index + 1 + LOOK_UPS_REST
            _director_event(task, f"连着 {LOOK_UPS_TRIED} 章没有查成，接下来 {LOOK_UPS_REST} 章先不查，照常写", "warning")
        task["look_ups_failed"] = failures
        if found.failed or found.research == project.get("research"):
            return project
        return store.save(project["id"], {**project, "research": found.research}, reason=f"director-chapter-{index + 1}-looked-up")

    async def _plan_chapter(task: dict[str, Any], project: dict[str, Any], config: dict[str, Any], index: int) -> dict[str, Any]:
        """The book with the detailed plan of the chapter that is to be written next."""
        chapter = project["chapters"][index]
        plan = await chapter_plan(
            ChapterActionRequest(project=project, chapter_id=chapter["id"], instruction=(
                "自动导演模式：服从上层路线和已发生事实，只规划本章。" + (f"\n{SAID_BY_HIM}{wish}" if (wish := wish_of(chapter)) else "")
            ),
                                 config={"target_words": int(config["target_words"])})
        )
        if plan.get("fallback"):
            issues = [str(item) for item in plan.get("warnings", []) if str(item).strip()]
            _record_planning_debt(
                task,
                {
                    "phase": "chapter_plan", "chapter": index + 1,
                    "chapter_id": chapter.get("id", ""),
                    "title": chapter.get("title", ""),
                    "issues": issues or ["AI 单章细化失败，已使用上层章节路线继续"],
                },
            )
            _director_event(
                task,
                f"第 {index + 1} 章 AI 细化未完成，已使用上层路线继续并记录规划债务",
                "warning",
            )
        corrected_route = route_changes(plan)
        if corrected_route:
            # Later steps read the route too: keep it in line with the plan.
            project, _applied = apply_replan_changes(
                project, [{"chapter": index + 1, "fields": corrected_route}], index - 1
            )
            chapter = project["chapters"][index]
        chapter["plan"] = with_his_wish(plan, chapter)
        chapter.pop("plan_stale", None)
        plan_review = plan.get("review") if isinstance(plan.get("review"), dict) else {}
        for message, level in plan_facts_events(plan_review, index + 1):
            _director_event(task, message, level)
        if plan_review.get("revised") or plan_review.get("findings"):
            _director_event(
                task,
                f"第 {index + 1} 章写前检查："
                + (f"已调整场景安排，解决 {plan_review['resolved']} 处问题" if plan_review.get("revised") else "")
                + ("；" if plan_review.get("revised") and plan_review.get("findings") else "")
                + "；".join(item["message"] for item in plan_review.get("findings", [])[:3]),
                "warning" if plan_review.get("findings") else "success",
            )
        chapter["scene_goal"] = plan.get("goal", chapter.get("scene_goal", ""))
        return store.save(project["id"], project, reason=f"director-chapter-{index + 1}-plan")

    async def _run_chapters_phase(task: dict[str, Any], config: dict[str, Any]) -> None:
        """Per chapter: plan → draft → audit/revise → lock → memory settlement."""
        project = await _fill_memory_gaps(task, store.get(task["project_id"]))
        project = await _director_settle_scales(task, project)
        chapters = project.get("chapters", [])
        for index in range(int(task.get("chapter_index", 0)), len(chapters)):
            chapter = project["chapters"][index]
            with usage_scope(task["project_id"], chapter.get("id", "")), chapter_effort(read_plainly(project, chapter, index)):
                task["current_chapter"] = index + 1
                task = _save_director_task(task, f"第 {index + 1}/{len(chapters)} 章：正在细化《{chapter.get('title', '')}》")
                if chapter.get("content", "").strip():
                    if chapter.get("execution", {}).get("status") == "memory_pending":
                        draft = str(chapter["content"])
                        task = _save_director_task(
                            task, f"第 {index + 1} 章正文已保存，正在补全剧情记忆"
                        )
                        memory = await _director_chapter_memory(task, project, chapter, draft)
                        _apply_director_memory(project, chapter, memory)
                        await _director_repair_memory(task, project, chapter)
                        chapter["memory_status"] = "committed"
                        # The crash happened before the ledger saw this chapter.
                        _director_settle_hooks(task, project, chapter, index, draft, {})
                        chapter["execution"]["status"] = "accepted"
                        chapter["execution"]["warnings"] = list(memory.get("warnings", []))
                        project = store.save(
                            project["id"], project,
                            reason=f"director-chapter-{index + 1}-memory-recovered",
                        )
                        task.pop("chapter_draft_checkpoint", None)
                        task.pop("prose_stream_checkpoint", None)
                        task["completed_chapters"] = index + 1
                        task = _save_director_task(
                            task, f"第 {index + 1} 章剧情记忆已补全", "success"
                        )
                    if (
                        str(chapter.get("execution", {}).get("status", ""))
                        == "accepted"
                        and _remove_quality_debt(task, str(chapter.get("id", "")))
                    ):
                        task = _save_director_task(
                            task,
                            f"第 {index + 1} 章已通过复审，旧质量债务已清除",
                            "success",
                        )
                    task["chapter_index"] = index + 1
                    task = _save_director_task(task, "检测到已有正文，本章保持不变并跳过", "warning")
                    continue
                with chapter_effort(False):
                    project = await _open_volume(task, project, index)
                chapter = project["chapters"][index]
                if _begun(task, chapter):
                    _director_event(task, f"第 {index + 1} 章：正文是照存好的计划写的，计划不重排")
                else:
                    project = await _stock_old_days(task, project, config, index)
                    project = await _look_up_learned(task, project, config, index)
                    project = await _look_up_facts(task, project, config, index)
                    if stands(project, index):
                        _director_event(task, said_of(project, index))
                    else:
                        project = await _plan_chapter(task, project, config, index)
                chapter = project["chapters"][index]
                draft_checkpoint = task.get("chapter_draft_checkpoint", {})
                if (
                    isinstance(draft_checkpoint, dict)
                    and str(draft_checkpoint.get("chapter_id", ""))
                    == str(chapter.get("id", ""))
                    and len(str(draft_checkpoint.get("draft", "")).strip()) >= 100
                ):
                    draft = str(draft_checkpoint["draft"]).strip()
                    draft, checkpoint_repair_note = _trim_incomplete_prose_tail(draft)
                    if checkpoint_repair_note:
                        task["chapter_draft_checkpoint"] = {
                            **draft_checkpoint,
                            "draft": draft[:30000],
                            "repaired_at": utc_now(),
                            "repair_note": checkpoint_repair_note,
                        }
                        task["last_rejected_candidate"] = {}
                        task = _save_director_task(
                            task,
                            f"第 {index + 1} 章检查点已自动修复：{checkpoint_repair_note}；现在重新审计",
                            "success",
                        )
                    if _prose_looks_truncated(draft):
                        task.pop("chapter_draft_checkpoint", None)
                        task["last_rejected_candidate"] = {}
                        task = _save_director_task(
                            task,
                            f"第 {index + 1} 章旧检查点无法安全补齐，已自动作废并重新生成正文",
                            "warning",
                        )
                        draft = await _director_generate_prose(
                            task,
                            project,
                            chapter,
                            instruction=(
                                "旧候选稿曾在半句中截断，已经作废。请从零生成完整本章，"
                                "严格执行本章计划并以完整句子自然收束，只输出小说正文。"
                            ),
                        )
                        task["chapter_draft_checkpoint"] = {
                            "chapter": index + 1,
                            "chapter_id": chapter.get("id", ""),
                            "draft": draft[:30000],
                            "revision_attempt": 0,
                            "saved_at": utc_now(),
                            "regenerated_from_invalid_checkpoint": True,
                        }
                        task = _save_director_task(
                            task,
                            f"第 {index + 1} 章重新生成的正文已保存到检查点，开始审计",
                            "success",
                        )
                    else:
                        task = _save_director_task(
                            task,
                            f"第 {index + 1} 章：已从正文检查点恢复，直接继续审计",
                            "success",
                        )
                else:
                    task = _save_director_task(task, f"第 {index + 1} 章：正在生成正文")
                    draft = await _director_initial_draft(
                        task, project, chapter, index,
                        "严格执行本章计划，从具体场景起笔，完成本章目标、冲突、转折和结尾推动力。只输出小说正文。",
                    )
                    task["chapter_draft_checkpoint"] = {
                        "chapter": index + 1,
                        "chapter_id": chapter.get("id", ""),
                        "draft": draft[:30000],
                        "revision_attempt": 0,
                        "saved_at": utc_now(),
                    }
                    task = _save_director_task(
                        task,
                        f"第 {index + 1} 章正文已保存到检查点，开始审计",
                        "success",
                    )
                audit: dict[str, Any] = {}
                revision_attempt_limit = min(
                    int(config["max_revision_attempts"]),
                    max(
                        0,
                        int(
                            project.get("settings", {}).get(
                                "director_revision_attempt_limit",
                                config["max_revision_attempts"],
                            )
                        ),
                    ),
                )
                threshold = int(config["quality_threshold"])
                best: dict[str, Any] = {}
                spoiled: list[str] = []
                for attempt in range(revision_attempt_limit + 1):
                    task = _save_director_task(task, f"第 {index + 1} 章：正在进行连续性与质量审计（第 {attempt + 1} 次）")
                    candidate = await _read_candidate(
                        task, project, chapter, index, draft, attempt + 1,
                        votes=craft_setting(project, "audit_votes", config) if attempt == 0 else 1,
                    )
                    audit, contract_result = candidate["audit"], candidate["contract"]
                    checkpoint = task.get("chapter_draft_checkpoint") or {}
                    if attempt == 0 and not int(checkpoint.get("revision_attempt", 0) or 0):
                        # Kept in the task so a resumed run still knows it.
                        task["chapter_first_draft"] = {
                            "chapter_id": chapter.get("id", ""), "draft": draft[:30000],
                            "score": int(audit.get("score", 0) or 0),
                        }
                    if not best:
                        best = candidate
                    else:
                        # What stands in both speaks against neither, and is corrected whichever of them stays.
                        found = with_what_both_have(best, candidate, project.get("settings", {}).get("audit_weights"))
                        if found is not best["audit"]:
                            best = _ranked({**best, "audit": found}, config)
                        better, reason = await revision_is_better(
                            best, candidate, plan_brief=chapter_plan_brief(chapter),
                            settings=project.get("settings", {}),
                            completion=ctx.run_structured_completion,
                        )
                        if better:
                            best, spoiled = candidate, []
                        else:
                            spoiled = what_went_wrong(best["audit"], audit, reason)
                            _director_event(
                                task,
                                f"第 {index + 1} 章：第 {attempt + 1} 版没有比第 {best['attempt']} 版更好，继续以旧稿为准"
                                + (f"（{reason}）" if reason else ""),
                                "info",
                            )
                    risk_note = _director_after_audit(task, audit, project, str(chapter.get("id", "")))
                    audit_score = max(0, min(100, int(audit.get("score", 0) or 0)))
                    existing_debt = _quality_debt_index(task, str(chapter.get("id", "")))
                    if existing_debt >= 0:
                        task["quality_debts"][existing_debt] = {
                            "chapter": index + 1,
                            "chapter_id": chapter.get("id", ""),
                            "title": chapter.get("title", ""),
                            "score": audit_score,
                            "issues": _audit_issues(audit),
                        }
                    task["current_audit"] = {
                        "chapter": index + 1,
                        "chapter_id": chapter.get("id", ""),
                        "score": audit_score,
                        "verdict": str(audit.get("verdict", "review")),
                        "attempt": attempt + 1,
                        "risk": audit.get("risk"),
                        "updated_at": utc_now(),
                    }
                    task = _save_director_task(
                        task,
                        f"第 {index + 1} 章第 {attempt + 1} 次审计完成：{audit_score} 分{risk_note}",
                        "success" if audit.get("verdict") == "pass" else "warning",
                    )
                    if _refinement_candidate_passes(audit, contract_result, threshold):
                        _remove_quality_debt(task, str(chapter.get("id", "")))
                        break
                    if attempt >= revision_attempt_limit:
                        break
                    # Revise the best draft so far, not merely the latest one.
                    draft, audit, contract_result = best["draft"], best["audit"], best["contract"]
                    issues = _audit_issues(audit)
                    task["quality_directives"] = _quality_directives(audit)
                    requirements = "\n".join(
                        f"{number}. [{item.get('category', '问题')}] {item.get('message', '')}；建议：{item.get('suggestion', '')}"
                        for number, item in enumerate(issues, start=1)
                    ) or str(audit.get("revision_brief", "修复审计发现的问题"))
                    unfinished = unfinished_items(audit.get("contract_report"))
                    if unfinished:
                        requirements += "\n章节合同里还没写到位的：\n- " + "\n- ".join(unfinished)
                    requirements += retry_note(attempt + 1, best["attempt"])
                    task = _save_director_task(
                        task,
                        f"第 {index + 1} 章未通过，正在自动修订。原因："
                        + failure_summary(audit_failure_reasons(audit, contract_result, threshold)),
                    )
                    systemic = _systemic_quality_issues(audit)
                    if systemic:
                        draft = await _director_generate_prose(
                            task,
                            project,
                            chapter,
                            mode="instruction",
                            instruction=(
                                "上一候选存在结构性重复或阶段偏离，必须废弃原候选，从本章路线重新设计不同的场景动作链。"
                                "保留上层规定的章末新状态，但不得沿用原候选的段落、句式、对话问答或意象。\n"
                                + requirements
                            ),
                        )
                    else:
                        # Every whole-chapter rewrite risks new plot holes.
                        mended = (
                            ChapterEdit(draft) if needs_new_text(audit)
                            else await _director_mend_chapter(project, chapter, draft, audit, spoiled)
                        )
                        if mended.changed:
                            draft = mended.draft
                            task = _save_director_task(task, f"第 {index + 1} 章：{edit_event(mended)}", "success")
                        else:
                            draft = await _director_generate_prose(
                                task, project, chapter, mode="rewrite", selection=draft,
                                instruction=f"完整修订候选正文并解决以下问题：\n{requirements}\n保留未被指出的问题、人物关系、事件顺序和结尾功能，只输出完整修订稿。",
                            )
                    task["chapter_draft_checkpoint"] = {
                        "chapter": index + 1,
                        "chapter_id": chapter.get("id", ""),
                        "draft": draft[:30000],
                        "revision_attempt": attempt + 1,
                        "saved_at": utc_now(),
                    }
                    task = _save_director_task(
                        task,
                        f"第 {index + 1} 章第 {attempt + 1} 版修订稿已保存到检查点",
                        "success",
                    )
                sound = _refinement_candidate_passes(best["audit"], best["contract"], threshold)

                def now(line: str) -> None:
                    # On the screen, and no event of its own: the list of events has room for the last few chapters.
                    task["message"] = f"第 {index + 1} 章：{line}"
                    _save_director_task(task)

                if sound or not needs_new_text(best["audit"]):
                    revised, refused = best, spoiled
                    in_place = {
                        # Whoever goes on from the draft of the last revision is told what that one broke.
                        "mend": with_word(now, MENDING, lambda text, found: _director_mend_chapter(
                            project, chapter, text, found, refused if text == revised["draft"] else None
                        )),
                        # A few sentences changed: where the chapter had passed, checking those is enough.
                        "read": with_word(now, READING, lambda text: _read_candidate(
                            task, project, chapter, index, text, best["attempt"], confirm=not sound
                        )),
                    }
                    best, corrected, left = await correct_in_place(best, threshold, **in_place)
                    if sound and (corrected or left):
                        task = _save_director_task(task, *correction_event(index + 1, corrected, left))
                    elif not sound and best is not revised:
                        sound = _refinement_candidate_passes(best["audit"], best["contract"], threshold)
                        task = _save_director_task(task, *step_event(index + 1, revised, best, sound))
                if sound:
                    best, cuts = await tightened_draft(
                        best, threshold, read=in_place["read"],
                        tighten=with_word(now, CUTTING, lambda text: _director_tighten(project, chapter, text, int(config["target_words"]), config)),
                    )
                    if cuts:
                        task = _save_director_task(task, *tightened_event(index + 1, cuts))
                    best, shown = await weighed_draft(
                        best, threshold, read=in_place["read"],
                        weigh=with_word(now, WEIGHING, lambda text, refused: _director_weigh(project, chapter, index, text, refused, config)),
                    )
                    chapter["plan"] = {**(chapter.get("plan") or {}), "weighed": shown.added or shown.seen}
                    if shown.added:
                        task = _save_director_task(task, *weighed_event(index + 1, shown))
                draft, audit, contract_result = best["draft"], best["audit"], best["contract"]
                failure_reasons = audit_failure_reasons(audit, contract_result, threshold)
                passed = not failure_reasons
                if not passed:
                    debt = {"chapter": index + 1, "chapter_id": chapter.get("id", ""), "title": chapter.get("title", ""), "score": int(audit.get("score", 0)), "issues": _audit_issues(audit)}
                    debts = task.setdefault("quality_debts", [])
                    debt_index = _quality_debt_index(task, str(chapter.get("id", "")))
                    same_chapter_retry = debt_index >= 0
                    if same_chapter_retry:
                        debts[debt_index] = debt
                    else:
                        debts.append(debt)
                    systemic = _systemic_quality_issues(audit)
                    if same_chapter_retry:
                        task["consecutive_quality_debts"] = 1
                        task["consecutive_systemic_debts"] = 1 if systemic else 0
                    elif _near_miss(audit, int(config["quality_threshold"])):
                        # Within 10 points of the bar and no high-severity
                        # finding: queue it for refinement, but it is not
                        # evidence of a broken plan or prompt.
                        task["consecutive_systemic_debts"] = (
                            int(task.get("consecutive_systemic_debts", 0)) + 1 if systemic else 0
                        )
                    else:
                        task["consecutive_quality_debts"] = int(task.get("consecutive_quality_debts", 0)) + 1
                        task["consecutive_systemic_debts"] = (
                            int(task.get("consecutive_systemic_debts", 0)) + 1 if systemic else 0
                        )
                    task["quality_directives"] = _quality_directives(audit)
                    task["last_rejected_candidate"] = {
                        "chapter": index + 1,
                        "chapter_id": chapter.get("id", ""),
                        "title": chapter.get("title", ""),
                        "draft": draft[:30000],
                        "audit": audit,
                        "rejected_at": utc_now(),
                    }
                    if int(task.get("consecutive_systemic_debts", 0)) >= 3 or int(task.get("consecutive_quality_debts", 0)) >= 5:
                        task["status"] = "paused"
                        task["checkpoint_message"] = (
                            f"已连续 {task.get('consecutive_quality_debts', 0)} 章未达标；"
                            "系统已触发质量熔断，当前低质量候选未写入正文。"
                        )
                        _save_director_task(
                            task,
                            "连续质量债表明规划或提示词存在系统性问题，已在写入本章前暂停；请先查看全稿体检后从检查点继续",
                            "warning",
                        )
                        return
                    if not config.get("continue_on_quality_debt", True):
                        task["status"] = "paused"
                        _save_director_task(task, f"第 {index + 1} 章连续修订后仍未达标，已暂停等待人工接管", "warning")
                        return
                else:
                    _remove_quality_debt(task, str(chapter.get("id", "")))
                    task["consecutive_quality_debts"] = 0
                    task["consecutive_systemic_debts"] = 0
                    task["quality_directives"] = []
                candidate_failures = _director_candidate_gate_failures(
                    draft, int(config["target_words"])
                )
                if candidate_failures:
                    task["status"] = "paused"
                    task["last_rejected_candidate"] = {
                        "chapter": index + 1,
                        "chapter_id": chapter.get("id", ""),
                        "title": chapter.get("title", ""),
                        "draft": draft[:30000],
                        "audit": audit,
                        "gate_failures": candidate_failures,
                        "rejected_at": utc_now(),
                    }
                    task["checkpoint_message"] = (
                        f"第 {index + 1} 章候选稿未写入正文："
                        + "；".join(candidate_failures)
                    )
                    _save_director_task(
                        task,
                        task["checkpoint_message"]
                        + "。这是正文安全门禁，需从本章检查点重新生成。",
                        "error",
                    )
                    return
                first_draft = task.pop("chapter_first_draft", None) or {}
                if first_draft.get("chapter_id") == chapter.get("id"):
                    keep_first_draft(
                        chapter, str(first_draft["draft"]), int(first_draft.get("score", 0)),
                        draft, int(audit.get("score", 0) or 0),
                    )
                chapter["content"] = draft
                note_standing_errors(chapter, accepted_contradictions(audit))
                chapter["authority_state"] = "reviewed" if not passed else "accepted"
                memory: dict[str, Any] = {}
                memory_warnings: list[str] = []
                if passed:
                    if str(audit.get("verdict", "")) != "pass":
                        audit = deepcopy(audit)
                        audit["model_gate_verdict"] = str(
                            audit.get("verdict", "revise")
                        )
                        audit["verdict"] = "pass"
                        audit.setdefault("score_components", {})["threshold"] = int(
                            config["quality_threshold"]
                        )
                    lock_chapter(
                        chapter,
                        actor="auto-director",
                        audit=audit,
                        contract_scan=contract_result,
                    )
                    chapter["summary"] = local_memory_result(
                        project, chapter, draft, "等待完整记忆提取"
                    )["summary"]
                    chapter["memory_status"] = "pending"
                    chapter["execution"] = {
                        "status": "memory_pending",
                        "audit_score": int(audit.get("score", 0)),
                        "audit_verdict": str(audit.get("verdict", "pass")),
                        "contract_scan": contract_result,
                    }
                    project = store.save(
                        project["id"], project,
                        reason=f"director-chapter-{index + 1}-text-saved",
                    )
                    chapter = project["chapters"][index]
                    task = _save_director_task(
                        task, f"第 {index + 1} 章正文已写入作品，正在提取剧情记忆", "success"
                    )
                    memory = await _director_chapter_memory(task, project, chapter, draft)
                    memory_warnings = list(memory.get("warnings", [])) if isinstance(memory, dict) else []
                    _apply_director_memory(project, chapter, memory)
                    await _director_repair_memory(task, project, chapter)
                    chapter["memory_status"] = "committed"
                    _director_settle_hooks(task, project, chapter, index, draft, audit)
                else:
                    # The prose stays in the book, so later chapters must know it.
                    chapter["memory_status"] = "provisional_pending"
                    chapter["execution"] = {
                        "status": "quality_debt",
                        "audit_score": int(audit.get("score", 0)),
                        "audit_verdict": str(audit.get("verdict", "revise")),
                        "contract_scan": contract_result,
                        "issues": _audit_issues(audit),
                        "failure_reasons": failure_reasons,
                    }
                    project = store.save(
                        project["id"], project,
                        reason=f"director-chapter-{index + 1}-text-saved",
                    )
                    chapter = project["chapters"][index]
                    task = _save_director_task(
                        task, f"第 {index + 1} 章未过审，正文已保留，正在写入暂定记忆", "warning"
                    )
                    memory_warnings = await _settle_written(task, project, index, audit)
                    for issue in _audit_issues(audit):
                        enqueue_repair(project, chapter, issue, source="director")
                if isinstance(memory, dict) and memory.get("fallback"):
                    _record_planning_debt(
                        task,
                        {
                            "phase": "memory", "chapter": index + 1,
                            "chapter_id": chapter.get("id", ""),
                            "title": chapter.get("title", ""),
                            "issues": [str(item) for item in memory.get("warnings", []) if str(item).strip()]
                            or ["AI 记忆提取失败，已使用本地记忆回灌"],
                        },
                    )
                    _director_event(
                        task,
                        f"第 {index + 1} 章使用本地记忆回灌，正文流水线继续运行",
                        "warning",
                    )
                run_record = {
                    "status": "accepted" if passed else "quality_debt",
                    "last_run_at": utc_now(),
                    "model": str(project.get("settings", {}).get("model", "")),
                    "target_words": int(config["target_words"]),
                    "audit_score": int(audit.get("score", 0)),
                    "audit_verdict": str(audit.get("verdict", "review")),
                    "revision_attempts": int(attempt),
                    "critic_risk": audit.get("risk"),
                    "issues": _audit_issues(audit),
                    "dismissed_issues": list(audit.get("dismissed_issues") or [])[:8],
                    "warnings": memory_warnings,
                    "authority_state": chapter.get("authority_state", "candidate"),
                    "contract_scan": contract_result,
                    "failure_reasons": failure_reasons,
                }
                chapter["execution"] = run_record
                chapter.setdefault("run_history", []).append(deepcopy(run_record))
                chapter["run_history"] = chapter["run_history"][-10:]
                project = store.save(project["id"], project, reason=f"director-chapter-{index + 1}-accepted")
                task.pop("chapter_draft_checkpoint", None)
                task.pop("prose_stream_checkpoint", None)
                task.pop("current_audit", None)
                task["chapter_index"] = index + 1
                task["completed_chapters"] = index + 1
                task = _save_director_task(
                    task,
                    (
                        f"第 {index + 1} 章已锁定并完成记忆回灌"
                        if passed
                        else (
                            f"第 {index + 1} 章已进入精修队列"
                            + (
                                "，内容已写入暂定记忆"
                                if chapter.get("memory_status") == "provisional"
                                else "，但记忆没有写入，下次运行会重试"
                            )
                            + "。未过审原因：" + failure_summary(failure_reasons)
                        )
                    ),
                    "success" if passed else "warning",
                )
                # What is done for the book is done with care, whichever chapter it comes after.
                with chapter_effort(False):
                    project = await _after_chapter(task, project, index)
                    if index + 1 < len(chapters):
                        project = await _director_rolling_replan(task, project, index)
                    if craft_setting(project, "volume_review", config):
                        project = await _director_volume_review(task, project, index)
                volume_ends = {
                    int(item.get("chapter_end", 0) or 0)
                    for item in project.get("planning", {}).get("volumes", [])
                    if isinstance(item, dict)
                }
                if len(chapters) >= 10 and (
                    index + 1 in volume_ends or (index + 1) % 10 == 0
                ):
                    health = manuscript_health_report(project)
                    task.setdefault("manuscript_health_history", []).append(
                        {
                            "chapter": index + 1,
                            "score": int(health.get("score", 0)),
                            "severity": str(health.get("severity", "high")),
                            "duplicate_passage_count": int(
                                health.get("duplicate_passage_count", 0)
                            ),
                            "similar_chapter_count": len(
                                health.get("similar_chapters", [])
                            ),
                            "volume_progression_issue_count": len(
                                health.get("volume_progression_issues", [])
                            ),
                            "memory_integrity_issue_count": len(
                                health.get("memory_integrity_issues", [])
                            ),
                        }
                    )
                    task["manuscript_health_history"] = task[
                        "manuscript_health_history"
                    ][-30:]
                    hard_failures = _director_manuscript_gate_failures(
                        health,
                        final=index + 1 == len(chapters),
                        genre=str(project.get("genre", "")),
                    )
                    if hard_failures:
                        task["latest_manuscript_health"] = health
                        manuscript_debts = task.setdefault(
                            "manuscript_quality_debts", []
                        )
                        manuscript_debts.append(
                            {
                                "chapter": index + 1,
                                "score": int(health.get("score", 0)),
                                "issues": list(hard_failures),
                                "recorded_at": utc_now(),
                            }
                        )
                        task["manuscript_quality_debts"] = manuscript_debts[-30:]
                        if not config.get("continue_on_quality_debt", True):
                            task["status"] = "paused"
                            task["checkpoint_message"] = (
                                f"第 {index + 1} 章全稿门禁未通过："
                                + "；".join(hard_failures)
                                + "。本章与记忆已保留，请修订后从检查点继续。"
                            )
                            _save_director_task(
                                task,
                                task["checkpoint_message"],
                                "warning",
                            )
                            return
                        task = _save_director_task(
                            task,
                            f"截至第 {index + 1} 章的全稿检查发现："
                            + "；".join(hard_failures)
                            + (
                                "。初稿生产已完成，已进入精修队列。"
                                if index + 1 == len(chapters)
                                else "。已记录全稿质量债务，并按无人值守设置继续下一章。"
                            ),
                            "warning",
                        )
                        continue
                    task["latest_manuscript_health"] = health
                    task = _save_director_task(
                        task,
                        f"截至第 {index + 1} 章的全稿门禁通过（健康分 {health.get('score', 0)}）",
                        "success",
                    )
        final_health = manuscript_health_report(project)
        release_failures = _director_manuscript_gate_failures(
            final_health, final=True, genre=str(project.get("genre", ""))
        )
        task["latest_manuscript_health"] = final_health
        task["release_score"] = int(final_health.get("score", 0))
        task["release_failures"] = release_failures
        task["release_ready"] = not release_failures and not task.get(
            "quality_debts"
        )
        task["release_status"] = (
            "ready" if task["release_ready"] else "needs_revision"
        )
        task["phase"] = "completed"
        task["status"] = "completed"
        if task["release_ready"]:
            message = (
                f"《{project.get('title', '')}》初稿与定稿门禁均已完成，"
                f"共 {len(chapters)} 章"
            )
            kind = "success"
        else:
            message = (
                f"《{project.get('title', '')}》初稿生产完成，共 {len(chapters)} 章；"
                f"当前规则检查分 {task['release_score']}，已进入精修队列"
            )
            kind = "warning"
        _save_director_task(task, message, kind)

    ctx.register(
        _run_chapters_phase,
    )
