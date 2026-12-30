"""Director master-plan and volume-route phases."""
from __future__ import annotations

from typing import Any

from app.storage.schema.project import ensure_project_defaults
from app.core.clock import utc_now
from app.planning.affair import silence_entry
from app.planning.card_answers import NOT_CHECKED
from app.planning.validation import (
    _director_volume_specs,
    validate_director_volume_expansion,
    validate_master_result,
)
from app.planning.route_validation import _audit_route_checkpoint_prefix
from app.planning.model import apply_volume_routes, normalize_master_plan, planned_volume_count
from app.planning.opening import with_opening_day
from app.planning.reveals import settle_reveals
from app.planning.scales import with_nights
from app.planning.voices import free_voices
from app.planning.volume_agree import new_lines
from app.llm.providers import is_local_endpoint
from app.director.context import DirectorContext
from app.story.scales import scales_entry
from app.story.unexplained import SILENCE


def install(ctx: DirectorContext) -> None:
    """Define the master closures on ``ctx``."""
    store = ctx.store
    _director_full_outline = ctx._director_full_outline
    director_affair = ctx.director_affair
    director_master_bible = ctx.director_master_bible
    director_master_contract = ctx.director_master_contract
    director_master_volume_core = ctx.director_master_volume_core
    director_master_volume_details = ctx.director_master_volume_details
    director_plan_chapter_route = ctx.director_plan_chapter_route
    director_read_routes = ctx.director_read_routes
    director_scales = ctx.director_scales
    director_card_answers = ctx.director_card_answers
    director_voices = ctx.director_voices
    director_agree_volumes = ctx.director_agree_volumes
    director_question_plan = ctx.director_question_plan
    director_volume_beats = ctx.director_volume_beats
    _director_event = ctx._director_event
    _save_director_task = ctx._save_director_task
    _record_planning_debt = ctx._record_planning_debt

    async def _run_master_phase(task: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
        """Story bible → per-volume contracts → expanded volume blueprints."""
        project = store.get(task["project_id"])
        target = int(project.get("narrative", {}).get("target_chapters", config.get("target_chapters", 30)))
        configured_volumes = config.get("preferred_volume_count")
        requested_volumes = planned_volume_count(
            project, target, str(config.get("preferences", "")),
            configured=configured_volumes,
            local=is_local_endpoint(project.get("settings", {})),
        )
        specs = _director_volume_specs(target, requested_volumes)

        # What a day's work brings and how many days there are decides what can happen at all: a bible
        # written without them paid a debt of eight hundred days' wages out of a job somebody handed over.
        project = await _director_settle_scales(task, project)

        bible = task.get("master_bible")
        if not isinstance(bible, dict):
            affair = task.get("affair")
            if not isinstance(affair, dict):
                # Who did what before the book began carries thirty chapters: it is thought out on its own.
                task["master_step"] = "affair"
                task = _save_director_task(task, "全书规划 1/3：先单独把旧事和谜底想清楚，再写故事圣经")
                affair, affair_notes = await director_affair(project)
                task["affair"] = affair
                for note in affair_notes:
                    _director_event(task, note)
                if (silence := silence_entry(affair)) and not any(item.get("title") == SILENCE for item in project.get("world_entries") or []):
                    project = store.save(project["id"], {**project, "world_entries": [*(project.get("world_entries") or []), silence]}, reason="director-affair")
                    _director_event(task, f"写进世界书：{SILENCE}。{silence['content'][:80]}", "success")
            task["master_step"] = "bible"
            task = _save_director_task(task, "全书规划 1/3：正在建立故事圣经")
            bible, bible_warnings = await director_master_bible(
                project, "自动导演模式：建立可直接分卷执行的故事圣经。", affair
            )
            task["master_bible"] = bible
            task["master_step"] = "contracts"
            for warning in bible_warnings:
                _director_event(task, warning, "warning")
            task = _save_director_task(task, "全书故事圣经已保存", "success")

        if not task.get("cards_agreed"):
            # The cards were written before anybody had decided who did it.
            _save_director_task(task, "全书规划 1/3：正在拿定下来的谜底核对人物卡和世界书")
            changed, card_notes = await director_card_answers(project, bible)
            if changed:
                project = store.save(project["id"], {**project, **changed}, reason="director-card-answers")
            task["cards_agreed"] = True
            for note in card_notes:
                _director_event(task, note, "success" if changed and not note.startswith(NOT_CHECKED) else "warning")
            task = _save_director_task(task)
        project = await _director_settle_voices(task, project)

        contracts = task.get("master_contracts")
        if not isinstance(contracts, list):
            contracts = []
        if len(contracts) > len(specs):
            contracts = contracts[: len(specs)]
        for index in range(len(contracts), len(specs)):
            task["master_step"] = "contracts"
            task["current_volume"] = index + 1
            task["total_volumes"] = len(specs)
            task = _save_director_task(
                task,
                f"全书规划 2/3：正在建立第 {index + 1}/{len(specs)} 卷因果契约",
            )
            contract, contract_warnings = await director_master_contract(
                project, bible, specs, index, contracts
            )
            contracts.append(contract)
            task["master_contracts"] = contracts
            # A volume that answers a mystery early moves the answer in the bible.
            task["master_bible"] = bible
            for warning in contract_warnings:
                _director_event(task, warning, "warning")
            task = _save_director_task(
                task,
                f"第 {index + 1} 卷因果契约已保存（{len(contracts)}/{len(specs)}）",
                "success",
            )
        task["master_step"] = "volumes"
        task = _save_director_task(task, "全部分卷契约已保存；开始逐卷扩写", "success")

        expanded = task.get("master_volumes")
        if not isinstance(expanded, list):
            expanded = []
        if len(expanded) > len(specs):
            expanded = expanded[: len(specs)]
        for index in range(len(expanded), len(specs)):
            task["master_step"] = "volumes"
            task["current_volume"] = index + 1
            task["total_volumes"] = len(specs)
            saved_core = task.get("master_volume_core")
            if not isinstance(saved_core, dict) or int(saved_core.get("index", -1)) != index:
                task.pop("master_volume_core", None)
                task = _save_director_task(
                    task,
                    f"全书规划 3/3：正在生成第 {index + 1}/{len(specs)} 卷剧情梗概《{contracts[index].get('title', '')}》",
                )
                core, core_warnings = await director_master_volume_core(
                    project, bible, contracts, specs, index, expanded
                )
                task["master_volume_core"] = {"index": index, "data": core}
                task["master_bible"] = bible
                for warning in core_warnings:
                    _director_event(task, warning, "warning")
                task = _save_director_task(
                    task,
                    f"第 {index + 1} 卷剧情梗概核心已保存；继续生成执行清单",
                    "success",
                )
            else:
                core = saved_core.get("data", {})
            task = _save_director_task(
                task,
                f"全书规划 3/3：正在生成第 {index + 1}/{len(specs)} 卷转折与人物弧",
            )
            details, detail_warnings = await director_master_volume_details(
                project, bible, contracts, specs, index, core, expanded
            )
            contract_fields = {
                key: contracts[index].get(key, "")
                for key in (
                    "theme_test", "primary_arena", "time_span",
                    "irreversible_change", "character_choice", "new_story_question",
                )
            }
            volume = {
                **core,
                **details,
                **contract_fields,
                "chapter_count": specs[index]["chapter_count"],
            }
            validate_director_volume_expansion({"volume": volume})
            expanded.append(volume)
            task["master_volumes"] = expanded
            task["master_bible"] = bible
            task.pop("master_volume_core", None)
            for warning in detail_warnings:
                _director_event(task, warning, "warning")
            task = _save_director_task(
                task,
                f"第 {index + 1} 卷详细蓝图已保存（{len(expanded)}/{len(specs)}）",
                "success",
            )

        if not task.get("volumes_agreed"):
            bible, expanded = await _director_hear_the_plan(task, project, bible, expanded)
            task["master_bible"], task["master_volumes"], task["volumes_agreed"] = bible, expanded, True
            task = _save_director_task(task)

        raw_planning = {
            **bible,
            "full_outline": _director_full_outline(expanded),
            "volumes": expanded,
        }
        outline_target = 700 if target <= 12 else 1200 if target <= 30 else 1800 if target <= 60 else 2600 if target <= 120 else 3200
        validate_master_result(
            raw_planning, requested_volumes, max(500, int(outline_target * 0.7)), target
        )
        planning = normalize_master_plan(raw_planning, target)
        planning["fallback"] = False
        planning["warnings"] = []
        planning["fixed_dates"] = project.get("planning", {}).get("fixed_dates", [])
        project["planning"] = planning
        project.update(bible.get("project_text") or {})
        if project.get("production_spec") and planning["master"].get("ending_state"):
            # The first step wrote an ending before anybody knew who had done it.
            project["narrative"] = {**project["narrative"], "ending_direction": planning["master"]["ending_state"]}
        if planning.get("master", {}).get("full_outline"):
            project["outline"] = planning["master"]["full_outline"]
        project = store.save(project["id"], project, reason="director-master-plan")
        task["phase"] = "volumes"
        task["volume_index"] = 0
        task["total_volumes"] = len(planning.get("volumes", []))
        task["master_step"] = "completed"
        task = _save_director_task(task, f"全书规划完成，共 {task['total_volumes']} 卷", "success")
        return task

    async def _director_hear_the_plan(
        task: dict[str, Any], project: dict[str, Any], bible: dict[str, Any], volumes: list[dict[str, Any]]
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """``(bible, volumes)`` with a listener's questions answered in their lines, then read for what clashes or tells too much."""
        _save_director_task(task, "全书规划 3/3：请一位没听过的人把大纲从头听一遍，看他会追问什么")
        told = volumes
        bible, volumes, notes = await director_question_plan(project, bible, volumes)
        for note in notes:
            _director_event(task, note, "success" if "写进大纲" in note else "warning")
        _save_director_task(task, "全书规划 3/3：正在把各卷连起来通读，找漏底和自相矛盾的地方")
        volumes, notes = await director_agree_volumes(project, bible, volumes, new_lines(told, volumes))
        for note in notes:
            _director_event(task, note, "success" if "已改正" in note else "warning")
        task["plan_heard"] = True
        return bible, volumes

    async def _director_hear_an_older_plan(task: dict[str, Any], project: dict[str, Any]) -> dict[str, Any]:
        """The same for a book whose volumes were settled before anybody listened, as long as no chapter hangs on them."""
        planning = project.get("planning", {})
        if task.get("plan_heard") or int(task.get("volume_index", 0)) or not planning.get("volumes") or not planning.get("master"):
            return project
        bible, volumes = await _director_hear_the_plan(task, project, planning["master"], planning["volumes"])
        checkpoints = task.get("route_checkpoints") if isinstance(task.get("route_checkpoints"), dict) else {}
        for index, (before, after) in enumerate(zip(planning["volumes"], volumes)):
            if before != after:
                # The beats and routes were laid out along the lines as they were.
                volumes[index] = {key: value for key, value in after.items() if key != "beats"} | {"chapters": []}
                checkpoints.pop(after.get("id"), None)
        task["route_checkpoints"] = checkpoints
        master = {**bible, "full_outline": _director_full_outline(volumes)}
        project = store.save(
            project["id"], {**project, "outline": master["full_outline"], "planning": {**planning, "master": master, "volumes": volumes}},
            reason="director-plan-heard",
        )
        _save_director_task(task)
        return project

    async def _director_settle_scales(task: dict[str, Any], project: dict[str, Any]) -> dict[str, Any]:
        """Write down once what the book's measures come to; asked for once per run, and never stops it."""
        if (named := with_opening_day(project)) is not project:
            project = store.save(project["id"], named, reason="director-opening-day")
            _director_event(task, f"作者写明故事从{named['planning']['fixed_dates'][0]['date']}开始，补进定死的日子")
        if (nightly := with_nights(project)) is not project:
            project = store.save(project["id"], nightly, reason="director-scales")
            _director_event(task, "作者写明白天来、夜里也来的，时刻表补成一昼夜两回")
        if scales_entry(project) or task.get("scales_asked"):
            return project
        _save_director_task(task, "正在定全书的尺度：计时、路程、工钱和反复要算的数，以后每一章照它算")
        entry, notes = await director_scales(project)
        task["scales_asked"] = True
        for note in notes:
            _director_event(task, note, "success" if entry else "warning")
        if entry:
            updated = {**project, "world_entries": [*(project.get("world_entries") or []), entry]}
            project = store.save(project["id"], updated, reason="director-scales")
        _save_director_task(task)
        return project

    async def _director_settle_voices(task: dict[str, Any], project: dict[str, Any]) -> dict[str, Any]:
        """Give the people whose cards the director wrote voices of their own; asked for once per run, and never stops it.

        Whom the reader has heard already keeps the voice he was heard with.
        """
        if task.get("voices_set") or any(str(chapter.get("content", "") or "").strip() for chapter in project.get("chapters", [])):
            return project
        task["voices_set"] = True
        if not (free := free_voices(project, task.get("seed_character_cards"))):
            return project
        _save_director_task(task, "人物卡上的说话方式大多一个样，正在把人物放在一起，给每个人定各自的")
        characters, notes = await director_voices(project, free)
        changed = characters != project.get("characters")
        for note in notes:
            _director_event(task, note, "success" if changed else "warning")
        if changed:
            project = store.save(project["id"], {**project, "characters": characters}, reason="director-voices")
        _save_director_task(task)
        return project

    async def _run_volumes_phase(task: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
        """Break every volume into checkpointed, re-audited chapter routes."""
        project = await _director_settle_scales(task, store.get(task["project_id"]))
        project = await _director_hear_an_older_plan(task, project)
        total = len(project.get("planning", {}).get("volumes", []))
        for index in range(int(task.get("volume_index", 0)), total):
            # Every save returns a new project, so the volume is looked up again.
            volume = project["planning"]["volumes"][index]
            task["current_volume"] = index + 1
            expected = int(volume["chapter_end"]) - int(volume["chapter_start"]) + 1
            checkpoints = task.get("route_checkpoints")
            if not isinstance(checkpoints, dict):
                checkpoints = {}
            existing = volume.get("chapters", [])
            if isinstance(existing, list) and len(existing) == expected:
                valid_count, checkpoint_issue = _audit_route_checkpoint_prefix(
                    project, volume, existing
                )
                if valid_count == expected:
                    project = ensure_project_defaults(
                        apply_volume_routes(project, volume["id"])
                    )
                    project = store.save(
                        project["id"],
                        project,
                        reason=f"director-volume-{index + 1}-reapplied",
                    )
                    task["volume_index"] = index + 1
                    task = _save_director_task(
                        task,
                        f"检测到第 {index + 1} 卷路线完整且通过复核，已重新同步章节后继续",
                        "warning",
                    )
                    continue
                checkpoints[volume["id"]] = existing[:valid_count]
                project["planning"]["volumes"][index]["chapters"] = []
                task["route_checkpoints"] = checkpoints
                task.setdefault("route_rejected_history", []).append(
                    {
                        "time": utc_now(), "volume_id": volume["id"],
                        "from_chapter": int(volume["chapter_start"]) + valid_count,
                        "count": expected - valid_count, "reason": checkpoint_issue,
                    }
                )
                task["route_rejected_history"] = task["route_rejected_history"][-30:]
                task = _save_director_task(
                    task,
                    f"第 {index + 1} 卷旧路线复核发现问题：{checkpoint_issue}；"
                    f"已保留前 {valid_count} 条并从下一条自动重建",
                    "warning",
                )
            routes = checkpoints.get(volume["id"])
            if not isinstance(routes, list):
                routes = []
            if len(routes) > expected:
                routes = routes[:expected]
            valid_count, checkpoint_issue = _audit_route_checkpoint_prefix(
                project, volume, routes
            )
            if valid_count < len(routes):
                rejected_count = len(routes) - valid_count
                task.setdefault("route_rejected_history", []).append(
                    {
                        "time": utc_now(), "volume_id": volume["id"],
                        "from_chapter": int(volume["chapter_start"]) + valid_count,
                        "count": rejected_count, "reason": checkpoint_issue,
                    }
                )
                task["route_rejected_history"] = task["route_rejected_history"][-30:]
                routes = routes[:valid_count]
                checkpoints[volume["id"]] = routes
                task["route_checkpoints"] = checkpoints
                task = _save_director_task(
                    task,
                    f"恢复前复核发现旧检查点问题：{checkpoint_issue}；已保留前 "
                    f"{valid_count} 条，从第 {valid_count + 1} 条自动重建",
                    "warning",
                )
            if not routes and not volume.get("beats"):
                task = _save_director_task(
                    task,
                    f"正在为第 {index + 1}/{total} 卷排章节节拍表：日期、转折、支线和谜团逐章落位",
                )
                beats, beat_warnings = await director_volume_beats(project, volume)
                volume["beats"] = beats
                settle_reveals(project["planning"].get("master", {}).get("mystery_answers"), beats)
                project = store.save(project["id"], project, reason=f"director-volume-{index + 1}-beats")
                volume = project["planning"]["volumes"][index]
                for warning in beat_warnings:
                    _director_event(task, warning, "warning")
                task = _save_director_task(
                    task, f"第 {index + 1} 卷节拍表已保存（{len(beats)} 章）", "success"
                )
            for chapter_number in range(
                int(volume["chapter_start"]) + len(routes),
                int(volume["chapter_end"]) + 1,
            ):
                task["route_volume_index"] = index + 1
                task["route_chapter_number"] = chapter_number
                task["route_completed"] = len(routes)
                task["route_total"] = expected
                task = _save_director_task(
                    task,
                    f"正在拆解第 {index + 1}/{total} 卷《{volume.get('title', '')}》：第 {len(routes) + 1}/{expected} 条章节路线",
                )
                route, route_warnings = await director_plan_chapter_route(
                    project, volume, chapter_number, routes
                )
                routes.append(route)
                checkpoints[volume["id"]] = routes
                task["route_checkpoints"] = checkpoints
                task["route_completed"] = len(routes)
                route_issues = [
                    str(item) for item in route.get("quality_warnings", [])
                    if str(item).strip()
                ]
                if route_issues:
                    _record_planning_debt(
                        task,
                        {
                            "phase": "route", "volume_id": volume["id"],
                            "volume": index + 1, "chapter": chapter_number,
                            "title": route.get("title", ""), "issues": route_issues,
                        },
                    )
                for warning in route_warnings:
                    _director_event(task, warning, "warning")
                task = _save_director_task(
                    task,
                    f"第 {chapter_number} 章路线《{route.get('title', '')}》已保存（{len(routes)}/{expected}）",
                    "success",
                )
            task = _save_director_task(task, f"第 {index + 1} 卷路线已排完，正在从头到尾通读一遍")
            routes, beats, notes = await director_read_routes(project, volume, routes)
            for note in notes:
                _director_event(task, note, "success" if note.startswith("通读") else "warning")
            project["planning"]["volumes"][index].update(chapters=routes, beats=beats)
            project = ensure_project_defaults(apply_volume_routes(project, volume["id"]))
            project = store.save(project["id"], project, reason=f"director-volume-{index + 1}")
            checkpoints.pop(volume["id"], None)
            task["route_checkpoints"] = checkpoints
            task["volume_index"] = index + 1
            task = _save_director_task(task, f"第 {index + 1} 卷已拆解并建立章节", "success")
        task["phase"] = "chapters"
        task["chapter_index"] = int(task.get("chapter_index", 0))
        task["total_chapters"] = len(project.get("chapters", []))
        task = _save_director_task(task, f"分卷与逐章路线完成，开始创作 {task['total_chapters']} 章正文", "success")
        return task

    ctx.register(
        _director_settle_scales,
        _run_master_phase,
        _run_volumes_phase,
    )
