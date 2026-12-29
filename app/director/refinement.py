"""Whole-book AI refinement: repair list → audit → targeted patch/rewrite → lock or record debt."""
from __future__ import annotations

import asyncio
from copy import deepcopy
from typing import Any

from app.writing.requests import ChapterActionRequest
from app.core.clock import utc_now
from app.core.effort import chapter_effort
from app.writing.prose import (
    _dedupe_adjacent_sentence_blocks,
    _dedupe_exact_paragraphs,
    _prose_char_count,
)
from app.review.editorial_workflow import enqueue_repair, lock_chapter, stable_hash
from app.review.manuscript_quality import manuscript_health_report
from app.review.thread_repair import REPAIR_CATEGORIES, repair_plot_threads, summarize_thread_repair
from app.llm.telemetry import usage_scope
from app.story.memory_integrity import chapter_content_hash
from app.review.chapter_edits import ChapterEdit, edit_event, needs_new_text
from app.review.contracts import scan_contracts
from app.review.editorial_policy import (
    _audit_issues,
    accepted_contradictions,
    _director_manuscript_gate_failures,
    _refinement_candidate_passes,
    audit_failure_reasons,
    failure_summary,
    merge_contract_violations,
    _refinement_candidate_rank,
    _resolve_project_repairs,
    convergence_message,
    refinement_convergence,
)
from app.review.memory_settlement import _apply_director_memory
from app.review.literary_review import review_chapter
from app.review.next_chapter import CATEGORY as OLD_WAY, told_the_old_way
from app.review.repair_list import KEPT_NOTES, Carried, asked_for, carry_out, kept_until_the_end, list_event, tick_off
from app.review.said_later import said_later
from app.llm.errors import planning_exception_detail, recoverable_model_error
from app.director.arc_upkeep import one_row_each
from app.director.common import _craft_overrides, _known_audit_score
from app.director.context import DirectorContext
from app.director.final_fixes import (
    CUTTING, MENDING, READING, WEIGHING, correct_in_place, correction_event, step_event, tightened_draft, tightened_event, weighed_draft,
    weighed_event, with_word,
)
from app.review.audit_votes import voted_audit
from app.story.chapter_contract import render_contract, unfinished_items
from app.story.lead_names import one_man_line
from app.story.standing_errors import note_standing_errors
from app.story.taken_out import KEPT
from app.writing.craft_settings import craft_setting
from app.director.draft_choice import (
    average_audit_score,
    chapter_plan_brief,
    confirm_revision_audit,
    corrected_from,
    keep_first_draft,
    retry_note,
    revision_is_better,
    what_went_wrong,
    with_what_both_have,
)


def _is_locked_text(chapter: dict[str, Any]) -> bool:
    content = str(chapter.get("content", "")).strip()
    return (
        chapter.get("authority_state") == "locked"
        and chapter.get("locked_content_hash") == stable_hash(content)
    )


def _with_the_approval(chapter: dict[str, Any], draft: str, audit: dict[str, Any]) -> dict[str, Any]:
    """An approved text, and the same text with a few sentences corrected, keeps what the first reading said of it.

    One more reading is averaged in, it does not overrule the first.  Averaged
    for the old text alone, 82 points beat a draft with 77 that had three of
    its faults less, and both revisions of the chapter were thrown away.
    """
    if not _is_locked_text(chapter) or not corrected_from(str(chapter.get("content", "")).strip(), draft):
        return audit
    return average_audit_score(audit, _known_audit_score(chapter))


def _has_fresh_provisional_memory(chapter: dict[str, Any]) -> bool:
    settlement = chapter.get("settlement") or {}
    return (
        chapter.get("memory_status") == "provisional"
        and bool(settlement.get("provisional"))
        and settlement.get("content_hash") == chapter_content_hash(chapter.get("content", ""))
    )


def install(ctx: DirectorContext) -> None:
    """Define the refinement closures on ``ctx``."""
    store = ctx.store
    chapter_audit = ctx.chapter_audit
    chapter_memory = ctx.chapter_memory
    find_chapter = ctx.find_chapter
    _director_candidate_gate_failures = ctx._director_candidate_gate_failures
    _save_director_task = ctx._save_director_task
    _quality_debt_index = ctx._quality_debt_index
    _remove_quality_debt = ctx._remove_quality_debt
    _director_repair_memory = ctx._director_repair_memory
    _director_after_audit = ctx._director_after_audit
    _director_settle_hooks = ctx._director_settle_hooks
    _director_generate_prose = ctx._director_generate_prose
    _director_mend_chapter = ctx._director_mend_chapter
    _director_tighten = ctx._director_tighten
    _director_weigh = ctx._director_weigh
    run_structured_completion = ctx.run_structured_completion

    async def _read_again(
        task: dict[str, Any], project: dict[str, Any], chapter: dict[str, Any], index: int, draft: str, attempt: int, target_chars: int,
        *, confirm: bool = False,
    ) -> dict[str, Any]:
        """A chapter with a few sentences corrected, read for what those changed.

        ``confirm`` reads the whole of it once more when it passes now and had not before.
        """
        read_project = deepcopy(project)
        read_project.setdefault("settings", {})["target_words"] = target_chars
        request = ChapterActionRequest(
            project=read_project, chapter_id=chapter["id"], draft=draft,
            instruction="AI 全自动精修：核对改过的几处。", config=_craft_overrides(task),
        )
        audit = await voted_audit(chapter_audit, request, 1)
        if confirm:
            audit = await confirm_revision_audit(chapter_audit, request, audit, int(task["config"]["quality_threshold"]))
        audit = _with_the_approval(chapter, draft, audit)
        contract = scan_contracts(project, chapter, draft, index + 1)
        merge_contract_violations(audit, contract, "严格满足硬契约，同时保留原有情节事实。")
        return {"draft": draft, "audit": audit, "contract": contract, "attempt": attempt}

    async def _look_at_the_next(
        task: dict[str, Any], project: dict[str, Any], index: int, before: str, still_to_read: list[str]
    ) -> dict[str, Any]:
        """Puts on the list of the next chapter what it still says the way the corrected one used to.

        A chapter that is refined after this one anyway is read next to the new text then.
        """
        following = project["chapters"][index + 1] if index + 1 < len(project["chapters"]) else {}
        content = str(following.get("content", "") or "").strip()
        if len(content) < 100 or str(following.get("id", "")) in still_to_read:
            return task
        found = await told_the_old_way(
            project.get("settings", {}), before, str(project["chapters"][index]["content"]), content,
            number=index + 2, completion=run_structured_completion,
        )
        for issue in found:
            enqueue_repair(project, following, issue, source=OLD_WAY)
        return _save_director_task(
            task,
            f"第 {index + 2} 章有 {len(found)} 处还照着第 {index + 1} 章改以前的写法，已记进那一章的待修清单（"
            + "；".join(str(issue.get("message", ""))[:60] for issue in found[:3]) + "）",
            "warning",
        ) if found else task

    async def _do_what_was_asked(
        task: dict[str, Any], project: dict[str, Any], chapter: dict[str, Any], index: int, text: str
    ) -> tuple[dict[str, Any], Carried]:
        """The chapter with its repair list done, before anybody judges it.

        What the author asked for stands in the contract from here on, and what
        was taken out, or the next critic wants back what somebody had cut.
        """
        items = asked_for(project, str(chapter.get("id", "")), str(task["config"].get("instruction", "")))
        if not items:
            return task, Carried(text)
        items = [{**item, "later": said_later(project, index, item)} for item in items]
        carried = await carry_out(
            str(chapter.get("title", "")), text, items, settings=project.get("settings", {}), completion=run_structured_completion,
            contract=render_contract(chapter), naming=one_man_line(project, index, text), number=index + 1,
        )
        if carried.notes:
            chapter["asked_for"] = [*chapter.get("asked_for", []), *(note[:200] for note in carried.notes)][-KEPT_NOTES:]
        if carried.taken_out:
            chapter["taken_out"] = [*chapter.get("taken_out", []), *carried.taken_out][-KEPT:]
        return _save_director_task(task, *list_event(index + 1, carried)), carried

    async def _remember(
        task: dict[str, Any], project: dict[str, Any], chapter: dict[str, Any], index: int, audit: dict[str, Any], *, passed: bool
    ) -> list[str]:
        """The chapter's memory from its new text; provisional as long as it has not passed."""
        try:
            memory = await chapter_memory(ChapterActionRequest(
                project=project, chapter_id=chapter["id"], draft=chapter["content"], instruction="AI 精修后的状态与长期记忆回灌",
            ))
            warnings = list(memory.get("warnings", [])) if isinstance(memory, dict) else []
            _apply_director_memory(project, chapter, memory)
            await _director_repair_memory(task, project, chapter)
            # A chapter quarantined by the writing pass is now accepted
            # and settled; without this it kept the "quarantined" label.
            chapter["memory_status"] = "committed" if passed else "provisional"
            if not passed:
                chapter["settlement"]["provisional"] = True
            _director_settle_hooks(task, project, chapter, index, chapter["content"], audit)
            return warnings
        except Exception as exc:  # noqa: BLE001 - the text stays; the next run remembers it
            chapter["memory_status"] = "pending_rebuild" if passed else "provisional_pending"
            warnings = [f"精修后的正文已保存，但记忆回灌待重试：{planning_exception_detail(exc)}"]
            enqueue_repair(
                project, chapter, {"category": "记忆回灌", "severity": "medium", "message": warnings[0]}, source="auto-refine",
            )
            return warnings

    async def _review_again(project: dict[str, Any], chapter: dict[str, Any], config: dict[str, Any]) -> None:
        """The editor's note on the new text: the planner of the next chapter is not shown what was said of words that are gone."""
        if not craft_setting(project, "literary_review", config):
            return
        try:
            chapter["literary_review"] = await review_chapter(chapter, project.get("settings", {}), run_structured_completion)
        except Exception as exc:  # noqa: BLE001 - an opinion is optional
            if not recoverable_model_error(exc):
                raise

    async def _take_the_better_text(
        task: dict[str, Any], project: dict[str, Any], chapter: dict[str, Any], index: int, draft: str,
        audit: dict[str, Any], contract: dict[str, Any], reasons: list[str], attempts: int,
    ) -> list[str]:
        """The best draft of a chapter that still does not pass, in the state of a written one that did not.

        67 points went to 78 and the chapter was put back to 67: the incense
        burned for nine quarters again, and every chapter after it read that.
        """
        known = _known_audit_score(chapter) or 0
        keep_first_draft(chapter, str(chapter.get("content", "")), known, draft, int(audit.get("score", 0) or 0))
        chapter["content"] = draft
        note_standing_errors(chapter, accepted_contradictions(audit))
        chapter["authority_state"] = "reviewed"
        warnings = await _remember(task, project, chapter, index, audit, passed=False)
        record = {
            "status": "quality_debt", "last_run_at": utc_now(), "model": str(project.get("settings", {}).get("model", "")),
            "audit_score": int(audit.get("score", 0) or 0), "audit_verdict": str(audit.get("verdict", "revise")),
            "revision_attempts": attempts, "issues": _audit_issues(audit), "warnings": warnings,
            "authority_state": "reviewed", "contract_scan": contract, "failure_reasons": reasons, "refined_by_ai": True,
        }
        chapter["execution"] = record
        chapter["run_history"] = [*chapter.get("run_history", []), deepcopy(record)][-10:]
        return warnings

    async def _run_auto_refinement(
        task: dict[str, Any], project: dict[str, Any]
    ) -> None:
        """Audit and revise existing chapters; whatever got better is kept, passed or not.

        A chapter that passes is corrected all the same, line by line: the
        faults worth a few points are most of what its reader stumbles over.
        One that does not pass goes on from its best draft in the same way,
        and is put back only when nothing about it got better.
        """
        config = task["config"]
        targets = [str(item) for item in task.get("refinement_targets", []) if str(item)]
        task["total_chapters"] = len(targets)
        start = max(0, int(task.get("refine_index", 0) or 0))
        for position in range(start, len(targets)):
            latest = store.get_director_task(task["id"])
            if not latest or latest.get("status") != "running":
                raise asyncio.CancelledError()
            task.clear()
            task.update(latest)
            project = store.get(task["project_id"])
            if not project:
                raise ValueError("精修作品已被删除")
            chapter_id = targets[position]
            # The chapter itself says how closely it is read, as soon as it is found.
            with usage_scope(task["project_id"], chapter_id), chapter_effort(False):
                chapter_index, chapter = find_chapter(project, chapter_id)
                original = str(chapter.get("content", "")).strip()
                task["current_chapter"] = chapter_index + 1
                task["current_refine_position"] = position + 1
                task = _save_director_task(
                    task,
                    f"AI 精修 {position + 1}/{len(targets)}：正在审校《{chapter.get('title', '')}》",
                )
                if len(original) < 100:
                    issue = {
                        "severity": "high", "category": "正文缺失",
                        "message": "章节正文不足 100 字，无法在保留事实的前提下精修。",
                        "suggestion": "先让 AI 按章节计划生成完整正文。",
                    }
                    enqueue_repair(project, chapter, issue, source="auto-refine")
                    task.setdefault("quality_debts", []).append(
                        {"chapter": chapter_index + 1, "chapter_id": chapter_id,
                         "title": chapter.get("title", ""), "score": 0, "issues": [issue]}
                    )
                    project = store.save(project["id"], project, reason=f"refine-chapter-{chapter_index + 1}-skipped")
                    task["refine_index"] = position + 1
                    task["completed_chapters"] = position + 1
                    task = _save_director_task(task, f"第 {chapter_index + 1} 章正文不足，已保留并加入待办", "warning")
                    continue

                draft = original
                audit: dict[str, Any] = {}
                contract_result: dict[str, Any] = {}
                passed = False
                used_attempts = 0
                clean_original = _dedupe_exact_paragraphs(
                    _dedupe_adjacent_sentence_blocks(original)
                )
                original_chars = _prose_char_count(original)
                clean_chars = _prose_char_count(clean_original)
                if clean_chars < int(original_chars * 0.75):
                    # A loop-inflated chapter must not be asked to regenerate all of the
                    # duplicated length. Preserve the substantive first copy and allow a
                    # modest expansion for transitions and missing scene texture.
                    target_chars = max(300, min(5000, int(clean_chars * 1.25)))
                else:
                    target_chars = max(300, min(5000, original_chars))
                task["config"]["target_words"] = target_chars
                approved, noted = _is_locked_text(chapter), {key: list(chapter.get(key, [])) for key in ("asked_for", "taken_out")}
                task, carried = await _do_what_was_asked(task, project, chapter, chapter_index, original)
                draft = carried.draft
                best_draft = original
                best_audit: dict[str, Any] = {}
                best_contract: dict[str, Any] = {}
                best_rank = (-1, -10_000, -1)
                best_attempt = 1
                spoiled: list[str] = []
                original_score = 0
                for attempt in range(int(config["max_revision_attempts"]) + 1):
                    audit_project = deepcopy(project)
                    audit_project.setdefault("settings", {})["target_words"] = target_chars
                    audit_request = ChapterActionRequest(
                        project=audit_project, chapter_id=chapter_id, draft=draft,
                        instruction="AI 全自动精修：核对连续性、章节目标、人物状态、语言质量和跨章重复。",
                        config=_craft_overrides(task),
                    )
                    votes = craft_setting(project, "audit_votes", config) if attempt == 0 else 1
                    audit = await confirm_revision_audit(
                        chapter_audit, audit_request,
                        await voted_audit(chapter_audit, audit_request, votes),
                        int(config["quality_threshold"]),
                    )
                    audit = _with_the_approval(chapter, draft, audit)
                    _director_after_audit(task, audit, project, chapter_id)
                    contract_result = scan_contracts(project, chapter, draft, chapter_index + 1)
                    merge_contract_violations(
                        audit, contract_result, "严格满足硬契约，同时保留原有情节事实。"
                    )
                    score = int(audit.get("score", 0) or 0)
                    if attempt == 0:
                        original_score = score
                    candidate_rank = _refinement_candidate_rank(
                        draft, audit, contract_result,
                        int(config["quality_threshold"]), target_chars,
                    )
                    reason = ""
                    if not best_audit:
                        better = True
                    elif str(task.get("manuscript_focus", {}).get(chapter_id, "")).strip():
                        # Revised for a whole-book problem that a single-chapter
                        # comparison cannot see.
                        better = candidate_rank > best_rank
                    else:
                        best_audit = with_what_both_have(
                            {"draft": best_draft, "audit": best_audit}, {"draft": draft, "audit": audit},
                            project.get("settings", {}).get("audit_weights"),
                        )
                        best_rank = _refinement_candidate_rank(
                            best_draft, best_audit, best_contract, int(config["quality_threshold"]), target_chars,
                        )
                        better, reason = await revision_is_better(
                            {"draft": best_draft, "rank": best_rank, "audit": best_audit},
                            {"draft": draft, "rank": candidate_rank, "audit": audit},
                            plan_brief=chapter_plan_brief(chapter),
                            settings=project.get("settings", {}),
                            completion=run_structured_completion,
                        )
                        if not better and reason:
                            task = _save_director_task(
                                task, f"《{chapter.get('title', '')}》新稿没有比旧稿更好，保留旧稿（{reason}）"
                            )
                    if better:
                        best_rank = candidate_rank
                        best_attempt = attempt + 1
                        best_draft = draft
                        best_audit = deepcopy(audit)
                        best_contract = deepcopy(contract_result)
                        spoiled = []
                    else:
                        spoiled = what_went_wrong(best_audit, audit, reason)
                    task["current_audit"] = {
                        "chapter": chapter_index + 1, "chapter_id": chapter_id,
                        "score": score, "verdict": str(audit.get("verdict", "review")),
                        "attempt": attempt + 1, "updated_at": utc_now(),
                    }
                    task = _save_director_task(
                        task,
                        f"《{chapter.get('title', '')}》第 {attempt + 1} 次审校完成：{score} 分",
                        "success" if audit.get("verdict") == "pass" else "warning",
                    )
                    passed = _refinement_candidate_passes(
                        audit, contract_result, int(config["quality_threshold"])
                    )
                    if (
                        passed
                        and attempt == 0
                        and str(task.get("manuscript_focus", {}).get(chapter_id, "")).strip()
                    ):
                        # The chapter passes on its own but is a top contributor to a
                        # failing manuscript-level gate: give it one focused revision.
                        passed = False
                    if passed or attempt >= int(config["max_revision_attempts"]):
                        used_attempts = attempt
                        break
                    # Instructions must describe the draft that is revised next.
                    audit, contract_result = best_audit, best_contract
                    issues = _audit_issues(audit)
                    requirements = "\n".join(
                        f"{number}. [{item.get('category', '问题')}] {item.get('message', '')}；建议：{item.get('suggestion', '')}"
                        for number, item in enumerate(issues, start=1)
                    ) or str(audit.get("revision_brief", "提高本章连续性与语言质量"))
                    unfinished = unfinished_items((audit or {}).get("contract_report"))
                    if unfinished:
                        requirements += "\n章节合同里还没写到位的：\n- " + "\n- ".join(unfinished)
                    requirements += retry_note(attempt + 1, best_attempt)
                    extra = str(config.get("instruction", "")).strip()
                    focus = str(task.get("manuscript_focus", {}).get(chapter_id, "")).strip()
                    if focus:
                        requirements = (requirements + "\n" + focus).strip()
                    task = _save_director_task(
                        task,
                        f"《{chapter.get('title', '')}》正在自动修订。原因："
                        + failure_summary(
                            audit_failure_reasons(audit, contract_result, int(config["quality_threshold"]))
                            or ["本章拖累了全稿指标"]
                        ),
                    )
                    inherited = task.get("seed_candidates", {}).get(chapter_id, {})
                    inherited_draft = (
                        str(inherited.get("draft", "")).strip()
                        if isinstance(inherited, dict)
                        else ""
                    )
                    if attempt == 0 and len(inherited_draft) >= 100 and inherited_draft != original:
                        draft = inherited_draft
                        task["refinement_checkpoint"] = {
                            "chapter_id": chapter_id,
                            "position": position + 1,
                            "draft": draft[:30000],
                            "attempt": attempt + 1,
                            "saved_at": utc_now(),
                            "inherited": True,
                        }
                        used_attempts = attempt + 1
                        task = _save_director_task(
                            task,
                            f"《{chapter.get('title', '')}》已继承上次最佳候选（{inherited.get('score', 0)} 分），继续局部精修",
                            "success",
                        )
                        continue
                    revision_seed = _dedupe_exact_paragraphs(
                        _dedupe_adjacent_sentence_blocks(best_draft)
                    )
                    if revision_seed != best_draft:
                        task = _save_director_task(
                            task,
                            f"《{chapter.get('title', '')}》已先清理确定性重复，再交给 AI 补写精修",
                            "success",
                        )
                    mended = (
                        # What the whole book asks for concerns the chapter, not a few sentences.
                        ChapterEdit(revision_seed) if focus or needs_new_text(audit)
                        else await _director_mend_chapter(project, chapter, revision_seed, audit, spoiled)
                    )
                    if mended.changed:
                        draft = mended.draft
                        task = _save_director_task(
                            task, f"《{chapter.get('title', '')}》{edit_event(mended)}", "success"
                        )
                    else:
                        draft = await _director_generate_prose(
                            task, project, chapter, mode="rewrite", selection=revision_seed,
                            instruction=(
                                "对整章做精修，只修复列出的问题。保留原文全部既定事实、人物关系、"
                                "事件顺序、叙事视角、伏笔与章末功能；禁止新增背景设定，禁止解释修改过程。\n"
                                "如果输入中有重复段落或循环句，删除重复副本后用新的现场动作、感官细节和人物反应补足篇幅；"
                                "不得换词复述已经发生的同一动作。\n"
                                + (f"作者额外要求：{extra}\n" if extra else "")
                                + requirements
                                + "\n只输出完整修订稿。"
                            ),
                        )
                    draft = _dedupe_exact_paragraphs(
                        _dedupe_adjacent_sentence_blocks(draft)
                    )
                    task["refinement_checkpoint"] = {
                        "chapter_id": chapter_id, "position": position + 1,
                        "draft": draft[:30000], "attempt": attempt + 1,
                        "saved_at": utc_now(),
                    }
                    used_attempts = attempt + 1
                    task = _save_director_task(task, f"《{chapter.get('title', '')}》第 {attempt + 1} 版修订稿已保存", "success")

                draft = best_draft
                audit = best_audit or audit
                contract_result = best_contract or contract_result
                passed = _refinement_candidate_passes(
                    audit, contract_result, int(config["quality_threshold"])
                )

                def now(line: str) -> None:
                    # On the screen, and no event of its own: the list of events has room for the last few chapters.
                    task["message"] = f"第 {chapter_index + 1} 章：{line}"
                    _save_director_task(task)

                if passed or not needs_new_text(audit):
                    revised, refused, sound = {"draft": draft, "audit": audit, "contract": contract_result, "attempt": best_attempt}, spoiled, passed
                    in_place = {
                        # Whoever goes on from the draft of the last revision is told what that one broke.
                        "mend": with_word(now, MENDING, lambda text, found: _director_mend_chapter(
                            project, chapter, text, found, refused if text == revised["draft"] else None
                        )),
                        "read": with_word(now, READING, lambda text: _read_again(
                            task, project, chapter, chapter_index, text, best_attempt, target_chars, confirm=not passed
                        )),
                    }
                    best, corrected, left = await correct_in_place(revised, int(config["quality_threshold"]), **in_place)
                    if sound and (corrected or left):
                        task = _save_director_task(task, *correction_event(chapter_index + 1, corrected, left))
                    elif not sound and best is not revised:
                        passed = _refinement_candidate_passes(best["audit"], best["contract"], int(config["quality_threshold"]))
                        task = _save_director_task(task, *step_event(chapter_index + 1, revised, best, passed))
                    if passed:
                        best, cuts = await tightened_draft(
                            best, int(config["quality_threshold"]), read=in_place["read"],
                            tighten=with_word(now, CUTTING, lambda text: _director_tighten(project, chapter, text, target_chars, config)),
                        )
                        if cuts:
                            task = _save_director_task(task, *tightened_event(chapter_index + 1, cuts))
                        best, shown = await weighed_draft(
                            best, int(config["quality_threshold"]), read=in_place["read"],
                            weigh=with_word(now, WEIGHING, lambda text, refused: _director_weigh(project, chapter, chapter_index, text, refused, config)),
                        )
                        chapter["plan"] = {**(chapter.get("plan") or {}), "weighed": shown.added or shown.seen}
                        if shown.added:
                            task = _save_director_task(task, *weighed_event(chapter_index + 1, shown))
                    draft, audit, contract_result = best["draft"], best["audit"], best["contract"]
                gate_failures = _director_candidate_gate_failures(draft, target_chars)
                carried = kept_until_the_end(carried, draft.strip())
                if passed and not gate_failures:
                    if str(audit.get("verdict", "")) != "pass":
                        audit = deepcopy(audit)
                        audit["model_gate_verdict"] = str(audit.get("verdict", "revise"))
                        audit["verdict"] = "pass"
                        audit.setdefault("score_components", {})["threshold"] = int(
                            config["quality_threshold"]
                        )
                    changed = draft.strip() != original
                    keep_first_draft(
                        chapter, original, int((chapter.get("execution") or {}).get("audit_score", 0) or 0),
                        draft.strip(), int(audit.get("score", 0) or 0),
                    )
                    chapter["content"] = draft.strip()
                    note_standing_errors(chapter, accepted_contradictions(audit))
                    chapter["authority_state"] = "accepted"
                    lock_chapter(chapter, actor="auto-refine", audit=audit, contract_scan=contract_result)
                    tick_off(project, carried)
                    _resolve_project_repairs(project, chapter_id)
                    memory_warnings: list[str] = []
                    if not changed and _has_fresh_provisional_memory(chapter):
                        # Same words, now approved: the memory is already right.
                        chapter["settlement"].pop("provisional")
                        chapter["memory_status"] = "committed"
                    elif changed or str(chapter.get("memory_status", "")) != "committed":
                        memory_warnings = await _remember(task, project, chapter, chapter_index, audit, passed=True)
                    if changed:
                        await _review_again(project, chapter, config)
                        task = await _look_at_the_next(task, project, chapter_index, original, targets[position + 1:])
                    _remove_quality_debt(task, chapter_id)
                    run_record = {
                        "status": "accepted", "last_run_at": utc_now(),
                        "model": str(project.get("settings", {}).get("model", "")),
                        "target_words": target_chars, "audit_score": int(audit.get("score", 0)),
                        "audit_verdict": str(audit.get("verdict", "pass")),
                        "revision_attempts": used_attempts, "issues": _audit_issues(audit),
                        "warnings": memory_warnings, "authority_state": chapter.get("authority_state", "locked"),
                        "contract_scan": contract_result, "refined_by_ai": True,
                    }
                    chapter["execution"] = run_record
                    chapter.setdefault("run_history", []).append(deepcopy(run_record))
                    chapter["run_history"] = chapter["run_history"][-10:]
                    project = store.save(project["id"], project, reason=f"auto-refine-chapter-{chapter_index + 1}")
                    task = _save_director_task(
                        task,
                        f"《{chapter.get('title', '')}》精修通过并已锁定（{audit.get('score', 0)} 分）",
                        "success",
                    )
                elif approved and carried.asked and draft.strip() != original:
                    # It had passed as it stood, and with what was asked for it no longer does.
                    why = failure_summary([*audit_failure_reasons(audit, contract_result, int(config["quality_threshold"])), *gate_failures])
                    chapter.update(noted)
                    tick_off(project, carried, nothing_kept=f"照着改了以后审校没有过：{why}")
                    project = store.save(project["id"], project, reason=f"auto-refine-chapter-{chapter_index + 1}-stays")
                    task = _save_director_task(
                        task, f"《{chapter.get('title', '')}》照清单改过的稿子没有过审，这一章保持原样，要求还留在清单上。原因：{why}", "warning",
                    )
                else:
                    issues = _audit_issues(audit)
                    reasons = [
                        *audit_failure_reasons(audit, contract_result, int(config["quality_threshold"])),
                        *gate_failures,
                    ]
                    if gate_failures:
                        issues.extend(
                            {"severity": "high", "category": "正文安全门", "message": item,
                             "suggestion": "重新生成完整修订稿。"}
                            for item in gate_failures
                        )
                    debt = {
                        "chapter": chapter_index + 1, "chapter_id": chapter_id,
                        "title": chapter.get("title", ""), "score": int(audit.get("score", 0) or 0),
                        "issues": issues,
                    }
                    debt_index = _quality_debt_index(task, chapter_id)
                    if debt_index >= 0:
                        task["quality_debts"][debt_index] = debt
                    else:
                        task.setdefault("quality_debts", []).append(debt)
                    tick_off(project, carried, nothing_kept="改过的稿子没有留用" if gate_failures else "")
                    for issue in issues:
                        enqueue_repair(project, chapter, issue, source="auto-refine")
                    if draft.strip() != original and not gate_failures:
                        # Fewer faults than before, though not few enough: the book goes on from the better text.
                        warnings = await _take_the_better_text(
                            task, project, chapter, chapter_index, draft.strip(), audit, contract_result, reasons, used_attempts
                        )
                        await _review_again(project, chapter, config)
                        task = await _look_at_the_next(task, project, chapter_index, original, targets[position + 1:])
                        outcome = f"精修后还没有过线，改好的几处已经留在正文里（原稿在历史版本里）{'；' + warnings[0] if warnings else ''}。原因："
                    else:
                        task["last_rejected_candidate"] = {**debt, "draft": draft[:30000], "rejected_at": utc_now()}
                        task.setdefault("refinement_candidates", {})[chapter_id] = {**debt, "draft": draft[:30000], "saved_at": utc_now()}
                        outcome = "自动精修后仍未通过，原正文保持不变。原因："
                    project = store.save(project["id"], project, reason=f"auto-refine-chapter-{chapter_index + 1}-review")
                    task = _save_director_task(
                        task, f"《{chapter.get('title', '')}》{outcome}{failure_summary(reasons)}", "warning",
                    )
                task.setdefault("refinement_results", []).append(
                    {
                        "chapter": chapter_index + 1,
                        "chapter_id": chapter_id,
                        "title": chapter.get("title", ""),
                        "status": "accepted" if passed and not gate_failures else "review",
                        "original_score": original_score,
                        "best_score": int(audit.get("score", 0) or 0),
                        "revision_attempts": used_attempts,
                        "updated_at": utc_now(),
                    }
                )
                task["refinement_results"] = task["refinement_results"][-300:]
                task.pop("refinement_checkpoint", None)
                task.pop("current_audit", None)
                task["refine_index"] = position + 1
                task["completed_chapters"] = position + 1
                task = store.save_director_task(task["id"], task)

        project = store.get(task["project_id"])
        if craft_setting(project, "story_upkeep", config):
            # Chapters that were read again may have asked an old question under a new name.
            before, note = deepcopy(project), await one_row_each(project, run_structured_completion)
            if project != before:
                project = store.save(project["id"], project, reason="auto-refine-one-row-each")
            if note:
                _save_director_task(task, note[1], note[0])
        final_health = manuscript_health_report(project)
        # In the middle of a book, a thread nobody has taken up for a while is only waiting for its chapter.
        finished = all(len(str(item.get("content", "")).strip()) >= 100 for item in project.get("chapters", []))
        if finished and config.get("auto_thread_repair", True) and any(
            str(item.get("category", "")) in REPAIR_CATEGORIES
            for item in final_health.get("memory_integrity_issues", [])
        ):
            project, final_health = await _repair_threads_before_release(task, project, final_health)
        release_failures = _director_manuscript_gate_failures(
            final_health, final=True, genre=str(project.get("genre", ""))
        )
        task["latest_manuscript_health"] = final_health
        task["release_score"] = int(final_health.get("score", 0))
        task["release_failures"] = release_failures
        task["release_ready"] = not release_failures and not task.get("quality_debts")
        task["release_status"] = "ready" if task["release_ready"] else "needs_revision"
        task["phase"] = "completed"
        task["status"] = "completed"
        if config.get("chosen") or not finished:
            # The book was not refined as a whole, so its score says nothing about whether another round would help.
            task["part_of_the_book"] = True
            _save_director_task(task, _what_was_refined(task), "warning" if task.get("quality_debts") else "success")
            return
        convergence = _refinement_convergence_for(task)
        task["convergence"] = convergence
        if convergence.get("stalled"):
            task["release_status"] = "needs_author"
            _save_director_task(task, convergence_message(convergence), "warning")
            return
        _save_director_task(
            task,
            (
                f"AI 全书精修完成，{len(targets)} 章已通过复核，可以导出"
                if task["release_ready"]
                else f"AI 全书精修完成；仍有 {len(task.get('quality_debts', []))} 章需要复核"
            ),
            "success" if task["release_ready"] else "warning",
        )

    def _what_was_refined(task: dict[str, Any]) -> str:
        """The end of a refinement of some chapters: how each of them came out."""
        rows = []
        for row in task.get("refinement_results", []):
            if row.get("chapter_id") not in task.get("refinement_targets", []):
                continue
            before, now = int(row.get("original_score") or 0), int(row.get("best_score") or 0)
            rows.append(
                f"第 {row['chapter']} 章 " + (f"{before} 分改到 {now} 分" if before and before != now else f"{now} 分")
                + ("" if row.get("status") == "accepted" else "，还要复核")
            )
        return f"精修完成，共 {len(rows)} 章：" + "；".join(rows[:12]) + ("……" if len(rows) > 12 else "")

    async def _repair_threads_before_release(
        task: dict[str, Any], project: dict[str, Any], health: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Reconcile stale plot threads with the prose before the release gate."""
        _save_director_task(task, "正在用 AI 核对线索账本与正文，自动回收已兑现的伏笔", "info")
        try:
            repaired, report = await repair_plot_threads(
                project, health.get("memory_integrity_issues", []), run_structured_completion
            )
        except Exception as exc:  # noqa: BLE001 - repair is best-effort, the gate still runs
            _save_director_task(task, f"线索自动维修未完成：{planning_exception_detail(exc)}", "warning")
            return project, health
        project = store.save(project["id"], repaired, reason="auto-refine-thread-repair")
        task["thread_repair"] = {key: value for key, value in report.items() if key != "warnings"}
        _save_director_task(task, summarize_thread_repair(report), "success" if not report["open"] else "warning")
        return project, manuscript_health_report(project)

    def _refinement_history(project_id: str, exclude_id: str = "") -> list[dict[str, Any]]:
        """Earlier completed whole-book refinement rounds, oldest first."""
        lister = getattr(store, "recent_director_tasks", None)
        if not callable(lister):
            return []
        rounds = []
        for item in lister(project_id, task_type="refinement", limit=6):
            if item.get("id") == exclude_id or item.get("status") != "completed":
                continue
            if "release_score" not in item or item.get("part_of_the_book"):
                continue
            rounds.append({
                "score": int(item.get("release_score", 0) or 0),
                "failures": list(item.get("release_failures", []) or []),
                "release_status": item.get("release_status", ""),
                "updated_at": item.get("updated_at", ""),
                "id": item.get("id", ""),
            })
        return list(reversed(rounds))

    def _refinement_convergence_for(task: dict[str, Any]) -> dict[str, Any]:
        if task.get("release_ready"):
            return {"stalled": False}
        history = _refinement_history(str(task.get("project_id", "")), str(task.get("id", "")))
        return refinement_convergence(
            history,
            {"score": task.get("release_score", 0), "failures": task.get("release_failures", [])},
        )

    ctx.register(
        _run_auto_refinement,
        _repair_threads_before_release,
        _refinement_history,
        _refinement_convergence_for,
    )
