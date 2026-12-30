"""Chapter, master and volume planning handlers (transport-neutral service)."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from functools import partial
from typing import Any, Callable

from app.core.routing import RouteTable, ServiceError

from app.storage.schema.project import ensure_project_defaults
from app.story.anchors import anchor_due, anchor_task, past_due, past_note, past_task, reminders, render_quiet_anchors
from app.story.authority_text import (
    render_injuries,
    render_lore,
    render_open_notes,
    render_people,
    render_relationships,
)
from app.story.calendar import countdown_lines
from app.story.cast import cast_names, fixed_marks, names_of
from app.story.clock import clock_notes, clock_shifts, clock_times
from app.story.chapter_boundary import (
    PREVIOUS_ENDING_TITLE,
    closing_note,
    counted_again,
    left_hanging,
    opening_note,
    previous_ending_text,
    without_count,
)
from app.story.chapter_contract import CORE_KEYS, plan_itself, still_to_learn
from app.story.chapter_moves import move_kind, render_recent_moves
from app.story.continuity_state import crowded_items_note, render_items
from app.story.core_facts import chapter_core_facts, render_core_facts
from app.story.focus import active_guidance
from app.story.heard_before import heard_before
from app.story.his_reason import his_reason
from app.story.hook_ledger import evaluate_hook_admission
from app.story.last_meeting import last_meeting
from app.story.lead_names import lead_of
from app.story.long_quiet import turn_to_answer
from app.story.unexplained import why_nobody_spoke
from app.story.matters import left_behind, render_reckoning, unsaid
from app.story.minor_people import render_roster
from app.story.names_apart import render_later_people
from app.story.near_text import NEAR_TITLE, near_chapters, render_near
from app.story.on_paper import as_it_was_written
from app.story.own_plan import MARK, his_words
from app.story.retrieval import render_memories, retrieve_memories
from app.story.story_digest import render_story_digest
from app.story.thread_ledger import open_threads
from app.story.told_since import rules_by_now
from app.review.literary_review import literary_advice
from app.review.volume_review import volume_advice
from app.writing.craft_study import render_structure_hints
from app.writing.craft_settings import craft_setting
from app.planning.beats import (
    chapter_beat_text,
    later_events,
    plan_volume_beats,
    render_batch_beats,
    reserved_notes,
    told_before,
)
from app.planning.core_facts import settle_bible
from app.planning.counted import told_once
from app.planning.danger import danger_task
from app.planning.answer_scene import with_answer_first
from app.planning.arrival import settle_arrival
from app.planning.opening import author_block
from app.planning.learned import look_up
from app.planning.plan_facts import check_plan_facts, held_back, names_in_full, not_brought_out
from app.planning.plan_review import improve_plan, picture_last
from app.planning.read_through import read_routes
from app.planning.penalty import settle_penalty, struck_apart
from app.planning.price import render_owed
from app.planning.reader_tasks import first_seen, first_told, known_before, recall_told_by, still_told
from app.planning.route_validation import volume_beat
from app.planning.same_matter import kept_for_later, shown_early, spent_early
from app.planning.scenes import normalize_scenes, room_note, scene_beat
from app.planning.confided import settle_confidences
from app.planning.found_out import settle_findings
from app.planning.standoff import contested, settle_rounds
from app.planning.things import keep_apart
from app.planning.underway import settle_underway
from app.planning.unspoken import meeting_note, unspoken_lines
from app.planning.written import standing, volume_text
from app.planning.genre_profiles import (
    batch_slot_roles,
    custom_structure,
    genre_profile,
    phase_description,
    planning_guidance,
    volume_batch_size,
    volume_batches,
)
from app.story.memory import render_thread_agenda, select_thread_agenda
from app.planning.prompts import MASTER_CORE_PROMPT, MASTER_VOLUMES_PROMPT, VOLUME_PLAN_PROMPT
from app.planning.model import (
    apply_volume_routes,
    fallback_chapter_plan,
    fallback_master_plan,
    find_planning_for_chapter,
    find_volume,
    normalize_master_plan,
    planned_volume_count,
    planning_constraints,
    render_planning_context,
)
from app.storage.schema.planning import normalize_route
from app.llm.providers import is_local_endpoint, settings_for_workload
from app.planning.outline_expansion import expand_full_outline
from app.planning.prompts import CHAPTER_PLAN_PROMPT
from app.llm.budget import estimate_tokens
from app.story.epistemics import render_epistemic_context
from app.story.debate import plan_debate_entry
from app.llm.errors import bounded_excerpt, planning_exception_detail, recoverable_model_error
from app.llm.structured_output import PLAN, require_schema
from app.llm.json_schemas import CHAPTER_PLAN_SCHEMA
from app.story.temporal_context import chapter_context
from app.planning.validation import (
    validate_master_core,
    validate_master_result,
    character_name_bigrams,
    validate_route_batch,
    validate_route_shape,
    validate_volume_blueprints,
)
from app.planning.requests import ApplyVolumeRequest, PlanningRequest
from app.writing.requests import ChapterActionRequest


@dataclass(frozen=True)
class PlanningRoutes:
    routes: RouteTable
    chapter_plan: Callable[..., Any]


def routed_planning_settings(settings: dict[str, Any]) -> dict[str, Any]:
    return settings_for_workload(settings, "planning")


def _joined_items(value: Any, limit: int) -> list[str]:
    """Strings from a model list whose items may themselves be lists."""
    if not isinstance(value, list):
        return []
    items = [
        "→".join(str(part) for part in item if str(part).strip()) if isinstance(item, list) else str(item)
        for item in value
    ]
    return [item.strip() for item in items if item.strip()][:limit]


def _known_thread_actions(project: dict[str, Any], actions: list[str]) -> list[str]:
    """Actions that name an open thread, by its title; new plot promises belong to the route.

    The planner often answers with the id it was shown.  The writer reads the
    action too, and e9d9e093-… tells it nothing.
    """
    threads = open_threads(project.get("memory", {}).get("plot_threads", []))
    named = []
    for action in actions:
        for item in threads:
            thread_id, title = (str(item.get(key, "") or "").strip() for key in ("id", "title"))
            if not (title and title in action) and not (thread_id and thread_id in action):
                continue
            if thread_id and title and thread_id in action:
                action = action.replace(thread_id, "" if title in action else title)
                action = re.sub(r"[（(]\s*[）)]", "", action).strip(" ：:，,；;|/")
            named.append(action)
            break
    return named


def build_planning_handlers(
    *,
    find_chapter_callback: Callable[..., Any],
    indexed_retrieval_callback: Callable[..., Any],
    structured_completion_callback: Callable[..., Any],
) -> PlanningRoutes:
    """Create planning routes with explicit retrieval and model dependencies."""
    router = RouteTable()
    find_chapter = find_chapter_callback
    _indexed_retrieval_hits = indexed_retrieval_callback
    structured_completion = structured_completion_callback

    @router.post("/api/chapter/plan")
    async def chapter_plan(body: ChapterActionRequest) -> dict[str, Any]:
        project = ensure_project_defaults(body.project)
        index, chapter = find_chapter(project, body.chapter_id)
        project = chapter_context(project, index)
        if craft_setting(project, "plan_facts", body.config):
            # The director has looked it up already, and kept it; whoever plans a chapter by hand has not.
            project["characters"], _notes = await look_up(project, index, structured_completion)
        chapter = project["chapters"][index]
        volume, route = find_planning_for_chapter(project, index)
        beat = volume_beat(volume or {}, index + 1)
        local = is_local_endpoint(project.get("settings", {}))
        target_words = int(body.config.get("target_words") or project.get("settings", {}).get("target_words", 1200) or 1200)
        focus = active_guidance(project.get("current_focus", ""), index + 1)
        # Whoever the route, the beat or the author names is on stage here, and
        # what they are about decides which memories, threads and facts matter.
        scene_text = "\n".join([
            json.dumps(route or chapter.get("route") or {}, ensure_ascii=False),
            json.dumps(beat, ensure_ascii=False), chapter.get("title", ""),
            body.instruction, focus, chapter.get("scene_goal", ""), chapter.get("content", "")[-3000:],
        ])
        # What the reader has to be told, or told again, belongs to a scene of the plan, one thing at a time.
        lesson = str((route or chapter.get("route") or {}).get("reader_learns") or beat.get("reader_learns") or "")
        danger = danger_task(project, index, lesson)
        known = known_before(project, index, lesson)
        asked = None if danger or past_due(project, index) else anchor_due(project, index, scene_text)
        lead = set(names_of(lead_of(project)))
        hanging = left_hanging(project, index) or left_behind(
            project, index, lead, json.dumps(route or chapter.get("route") or {}, ensure_ascii=False)
        )
        turn = turn_to_answer(project, index, route or chapter.get("route"))
        why = his_reason(project, index, route or chapter.get("route"))
        once_more = last_meeting(project, index)
        set_out = route or chapter.get("route") or {}
        sets_out = (beat.get("event"), *(set_out.get(key) for key in ("goal", "conflict", "turning_point")))
        heard, silent = heard_before(project, index, *sets_out), why_nobody_spoke(project, index, *sets_out)
        owed = [line for line in (once_more, heard, hanging, turn, why, silent, *unsaid(project, index, lead)) if line]
        earlier = project.get("chapters", [])[: max(0, index - 4)]
        previous = project.get("chapters", [])[len(earlier) : index]
        recap = render_story_digest({**project, "chapters": earlier}, 1500 if local else 4000)
        near = render_near(project, index) if craft_setting(project, "near_text", body.config) else ""
        open_pages = near_chapters(project, index) if near else []
        summaries = {
            number: f"- {item.get('title', '')}：{item.get('summary', '')}" for number, item in enumerate(previous, len(earlier) + 1)
        }
        recent = "\n".join(text for number, text in summaries.items() if number not in open_pages)
        epistemic = bounded_excerpt(render_epistemic_context(project, index, scene_text), 7000)
        limit = int(project.get("settings", {}).get("memory_items", 12))
        memories = retrieve_memories(
            project, scene_text, index, limit,
            indexed_hits=_indexed_retrieval_hits(project, scene_text, index, limit),
            shown="\n".join([recap, *summaries.values(), epistemic]), pages=near,
        )
        thread_agenda = render_thread_agenda(
            select_thread_agenda(project, scene_text, index, limit=8), planning=True
        )
        dates = countdown_lines(
            chapter.get("story_date") or beat.get("date"), project.get("planning", {}).get("fixed_dates", [])
        )
        items = "\n".join(part for part in (
            render_items(project, index, scene_text), render_injuries(project, index),
            crowded_items_note(project, index),
        ) if part)
        on_paper = as_it_was_written(project, index, [*sets_out, *(set_out.get("must_keep") or [])], open_pages)
        author = author_block(project, project.get("production_spec", "") or project.get("premise", ""), 4000, 700, number=index + 1)
        context = f"""{author}
    【长期作者意图】
    {bounded_excerpt(project.get('author_intent', ''), 2500)}
    【近期焦点】
    {bounded_excerpt(focus, 2500) or '没有另外写，照本章路线走。'}
    【不可违背规则】
    {rules_by_now(project, index + 1, bounded_excerpt(project.get('book_rules', ''), 5000))}
    【本章人物（设定与现状；身份、伤残、识字与否、年龄和数字不得改写）】
    {render_people(project, scene_text, index + 1, 5000 if local else 9000, secrets=True)}
    【已经用过的配角名字（同一个人照旧用；新的人另起名字，不能重名，也不能同姓又同一个字）】
    {render_roster(project, index) or '暂无记录。'}{render_later_people(project, index)}
    【东西现在在哪、伤好了没有】
    {items or '暂无记录。'}{f"{chr(10)}    【要再拿出来的纸，前面写着什么（哪一行是什么字、缺哪一处，都照它，不重新编）】{chr(10)}    {on_paper}" if on_paper else ''}
    【相关设定】
    {render_lore(project, scene_text, index, 1800 if local else 3600) or '没有触发的设定。'}
    【人物与读者知情边界】
    {epistemic}
    【分层规划】
    {bounded_excerpt(render_planning_context(project, index), 8000)}
    {chapter_beat_text(project, volume or {}, index + 1)}{f"{chr(10)}    【本章还要让读者弄明白】{chr(10)}    {danger}" if danger else ''}
    【读者前面已经知道的（路线里还列着也不再排、不当新发现、不从头再讲；用得上就直接拿它往前走一步）】
    {'；'.join(f"{part}（第{number}章讲过）" for part, number in known) or '没有。'}
    【故事日历】
    本章日期：{chapter.get('story_date') or beat.get('date') or '承接上一章'}{"；" + "；".join(dates) if dates else ''}
    【日子、期限和没办完的事（天数由程序按日期算好；写到还剩几天、第几夜、抄到哪里时照它，不要自己另算）】
    {render_reckoning(project, index, scene_text) or '没有。'}
    【读者快忘了的事】
    {render_quiet_anchors(project, index, asked) or '没有。'}
    【主角心里那件旧事】
    {past_note(project, index) or '这几章碰到过，本章不必特意写。'}
    【更早的章节（已经发生，不要重演，也不要写得和它相反）】
    {recap or '没有。'}
    【最近章节】
    {recent}{f"{chr(10)}    【{NEAR_TITLE}】{chr(10)}    演过的场面、用过的办法不再来一遍；各人这时候的心情、彼此的态度、没说完的话，从这里接着安排。{chr(10)}{chr(10)}{near}" if near else ''}
    【{PREVIOUS_ENDING_TITLE}】
    {previous_ending_text(project, index) or '（本章之前没有正文）'}
    【近章推进方式】
    {render_recent_moves(project, index) or '（暂无记录）'}
    【怎么开头（opening_beat 照这个写）】
    {opening_note(project, index) or '从正在发生的事开始。'}{f"{chr(10)}    {hanging}。" if hanging else ''}
    【怎么收尾】
    {closing_note(project, index) or '停在这一章新发生的事上。'}
    【读者读完上一章的意见（说的毛病本章不要再犯；出的主意只作参考，和路线、事实冲突就不用）】
    {literary_advice(project, index) or '（暂无）'}
    {f"【上一卷写完以后通读全卷的意见（反复用过的场面和写法，这一卷换一种；人物照他的卡写）】{chr(10)}{told}" if (told := volume_advice(project, index)) else ''}
    【前面几章付出的代价、落下的把柄（该有人来讨、来用；已经有了下文的不再提）】
    {render_owed(project, index) or '（暂无）'}
    {meeting_note(project, index, scene_text)}
    【参考写法（只用于安排场面）】
    {(render_structure_hints(project) if craft_setting(project, 'craft_study', body.config) else '') or '（未启用）'}
    【相关记忆】
    {bounded_excerpt(render_memories(memories), 5000)}
    【伏笔与暗线治理议程】
    {bounded_excerpt(thread_agenda, 6000) or '当前没有必须处理的开放线索。'}{''.join(f"{chr(10)}    {line}。" for line in (once_more, heard, turn, why) if line)}
    【动态关系状态】
    {render_relationships(project, scene_text, 2400) or '暂无记录。'}
    【待确认连续性备注】
    {render_open_notes(project, scene_text) or '没有。'}
    【当前章节】
    标题：{chapter.get('title','')}
    场景目标：{chapter.get('scene_goal','')}
    已有正文结尾：{chapter.get('content','')[-3000:]}
    【路线层级说明】
    当前章路线卡已经人工核对。goal、conflict、must_keep、must_avoid、turning_point、ending_hook
    只能原样服从，不得缩小、改写或用你生成的 exit_state 覆盖；你只补充视角、开篇动作和场景表现。
    【篇幅】
    {room_note(target_words)}
    【作者本次要求】
    {body.instruction or '依据本章路线和近期焦点规划这一章，不抢写后续剧情。'}"""
        try:
            result, warnings = await structured_completion(
                project.get("settings", {}),
                [
                    {"role": "system", "content": CHAPTER_PLAN_PROMPT},
                    {"role": "user", "content": context},
                ],
                temperature=0.25,
                max_tokens=3000,
                timeout_seconds=180,
                validate=require_schema(
                    "goal",
                    "conflict",
                    "must_keep",
                    "must_avoid",
                    "turning_point",
                    "ending_hook",
                    list_fields=("must_keep", "must_avoid"),
                ),
                workload="planning",
                schema=CHAPTER_PLAN_SCHEMA,
                think=PLAN,
            )
            route = chapter.get("route", {}) if isinstance(chapter.get("route"), dict) else {}

            def route_value(key: str, fallback: Any) -> Any:
                value = route.get(key)
                return value if value not in (None, "", []) else fallback

            scenes = normalize_scenes(result.get("scenes"))
            model_beats = _joined_items(result.get("scene_beats"), 8)
            if len(scenes) >= 2:
                scene_beats = [scene_beat(item) for item in scenes]
            elif len(set(model_beats)) >= 3 or not route:
                scene_beats = model_beats
            else:
                scene_beats = [
                    f"进入：{route_value('goal', chapter.get('scene_goal', ''))}",
                    f"阻力：{route_value('conflict', result.get('conflict', ''))}",
                    f"转折：{route_value('turning_point', result.get('turning_point', ''))}",
                    f"退出：{route_value('ending_hook', result.get('ending_hook', ''))}",
                ]
            thread_actions = _known_thread_actions(project, _joined_items(result.get("thread_actions"), 5))
            again = counted_again(project, index)
            plan = {
                "goal": str(route_value("goal", result.get("goal", ""))),
                "conflict": str(route_value("conflict", result.get("conflict", ""))),
                "must_keep": [str(item) for item in route_value("must_keep", result.get("must_keep", []))][:8],
                "must_avoid": [str(item) for item in route_value("must_avoid", result.get("must_avoid", []))][:8],
                "turning_point": str(route_value("turning_point", result.get("turning_point", ""))),
                "ending_hook": without_count(str(route_value("ending_hook", result.get("ending_hook", ""))), again),
                "chapter_type": str(result.get("chapter_type", "")),
                "pov_character": str(result.get("pov_character", "")),
                "time_location": str(result.get("time_location", "")),
                "opening_beat": str(result.get("opening_beat", "")),
                "key_choice": str(result.get("key_choice", "") or "").strip()[:200],
                "stake": str(result.get("stake", "") or "").strip()[:160],
                "means_kind": move_kind(result.get("means_kind")),
                "scenes": scenes if len(scenes) >= 2 else [],
                "scene_beats": scene_beats,
                "hard_facts": _joined_items(result.get("hard_facts"), 6),
                "knowledge_limits": _joined_items(result.get("knowledge_limits"), 4),
                "may_defer": _joined_items(result.get("may_defer"), 3),
                "reminders": reminders(project, index, asked),
                "emotional_turn": str(result.get("emotional_turn", "")),
                "thread_actions": thread_actions,
                "exit_state": without_count(str(route_value("ending_hook", result.get("exit_state", ""))), again),
                "ending_type": str(result.get("ending_type", "")),
                "danger": danger,
                "recall": anchor_task(asked),
                "owed": owed,
                "known_before": [part for part, _number in known],
                **plan_debate_entry(route, chapter.get("plan"), result),
                "fallback": False,
                "warnings": warnings + evaluate_hook_admission(
                    project, index + 1, str(route_value("ending_hook", result.get("ending_hook", "")))
                )["reasons"],
            }
            if said := his_words(body.instruction):
                plan[MARK] = {"wish": said}  # everybody who works on the plan from here on goes by it too
            if not why and (why := his_reason(project, index, route, [scene["obstacle"] for scene in normalize_scenes(plan["scenes"])])):
                plan["owed"] = [*owed, why]
            plan["told_by"] = recall_told_by(project, index, plan, result.get("recall_words"))
            plan["past"] = past_task(project, index, plan)
            plan["explain"] = first_told(
                project, index, json.dumps({key: plan[key] for key in (*CORE_KEYS, "opening_beat", "scenes")}, ensure_ascii=False),
                "；".join(still_to_learn(route, plan)),
            )
            if craft_setting(project, "plan_review", body.config):
                plan = await improve_plan(project, index, plan, target_words, structured_completion)
            if craft_setting(project, "standoffs", body.config):
                plan = await settle_arrival(project, index, plan, structured_completion)
            plan = with_answer_first(project, index, plan)
            if craft_setting(project, "tell_apart", body.config):
                plan = await keep_apart(project, index, plan, structured_completion)
            kept = kept_for_later(project, volume or {}, index + 1)
            plan = held_back(names_in_full(project, plan), kept)
            if craft_setting(project, "plan_facts", body.config):
                checked = await check_plan_facts(
                    project, index, plan, structured_completion, later_events(volume or {}, index + 1),
                    [*spent_early(project, volume or {}, index + 1, plan["scenes"]), *shown_early(kept, plan["scenes"])],
                    his_words(body.instruction),
                )
                plan = names_in_full(project, not_brought_out(plan, checked, kept))
                plan["told_by"] = still_told(plan)
            plan = told_once(project, index, picture_last(plan, cast_names(project)))
            planned = json.dumps(plan_itself(plan), ensure_ascii=False)
            stage_text = render_people(project, scene_text, index + 1, 9000, secrets=True) + planned
            fixed = json.dumps(project.get("planning", {}).get("fixed_dates", []), ensure_ascii=False)
            # The writer gets the distance between two clock times ready worked out, and what an hour less comes to.
            sums = clock_notes(planned, fixed, limit=2) if clock_times(planned) else []
            author = project.get("production_spec", "") or project.get("premise", "")
            sums += [
                shift.entries for shift in clock_shifts(author)
                if shift.time.text in planned or any(word in planned for word in shift.matter)
            ]
            plan = {
                **plan, "hard_facts": list(dict.fromkeys([*sums, *plan["hard_facts"]])),
                "grounds": chapter_core_facts(project, scene_text + planned, index + 1),
                "marks": fixed_marks(project, {"plan": plan}), "introduce": first_seen(project, index, plan),
                "unspoken": unspoken_lines(project, index, plan, result.get("unspoken")),
                "reserved": reserved_notes(project, volume or {}, index + 1, stage_text),
            }
            if craft_setting(project, "standoffs", body.config):
                for number in contested(plan)[:1]:
                    plan = struck_apart(project, index, plan, number)
                plan = await settle_confidences(project, index, plan, structured_completion)
                plan = await settle_findings(project, index, plan, structured_completion, lesson)
                plan = await settle_rounds(project, index, plan, structured_completion)
                plan = await settle_underway(project, index, plan, structured_completion)
                plan = held_back(await settle_penalty(project, index, plan, structured_completion), kept)
            return plan
        except Exception as exc:
            if recoverable_model_error(exc):
                return {
                    **fallback_chapter_plan(project, index, chapter, planning_exception_detail(exc)),
                    "danger": danger, "recall": anchor_task(asked), "owed": owed, "known_before": [part for part, _number in known],
                }
            raise ServiceError(
                502, f"章节规划失败：{planning_exception_detail(exc)}"
            ) from exc


    @router.post("/api/planning/master")
    async def planning_master(body: PlanningRequest) -> dict[str, Any]:
        project = ensure_project_defaults(body.project)
        narrative = project.get("narrative", {})
        target = int(narrative.get("target_chapters", 30))
        local_model = is_local_endpoint(project.get("settings", {}))
        requested_volumes = planned_volume_count(
            project, target, body.instruction, local=local_model
        )
        outline_target = (
            700
            if target <= 12
            else 1200
            if target <= 30
            else 1800
            if target <= 60
            else 2600
            if target <= 120
            else 3200
        )
        minimum_outline = max(500, int(outline_target * 0.7))
        characters = [
            {
                key: str(item.get(key, ""))[:240]
                for key in ("name", "role", "description", "goal")
            }
            for item in project.get("characters", [])[:12]
        ]
        world = [
            {
                "title": str(item.get("title", ""))[:80],
                "content": str(item.get("content", ""))[:300],
            }
            for item in project.get("world_entries", [])[:12]
        ]
        outline = str(project.get("outline", ""))
        if len(outline) > 4800:
            outline = outline[:3200] + "\n[…保留总纲结尾…]\n" + outline[-1600:]
        context = f"""{author_block(project, project.get('production_spec', ''), 6000, 1800)}
    【作品信息】
    书名：{project.get('title', '')}
    题材：{project.get('genre', '')}
    形态：{project.get('story_mode', 'long')}
    计划总章数：{target}
    必须生成分卷数：{requested_volumes}
    AI详细全书大纲目标：{outline_target}-{int(outline_target * 1.35)}字
    核心构想：{project.get('premise', '')}
    现有总纲：{outline}
    【作者控制】
    长期意图：{project.get('author_intent', '')}
    不可违背规则：{project.get('book_rules', '')}
    核心问题：{narrative.get('central_question', '')}
    结局方向：{narrative.get('ending_direction', '')}
    总体气质：{narrative.get('tone', '')}
    【人物】
    {json.dumps(characters, ensure_ascii=False)}
    【世界设定】
    {json.dumps(world, ensure_ascii=False)}
    【时间线与人物登场硬约束】
    {planning_constraints(project) or '无'}
    【已发生事实】
    {project.get('memory', {}).get('story_so_far', '')}
    【作者对本次规划的补充】
    {body.instruction or '在不改变已有构想的前提下，补全可持续的全书结构。'}"""
        try:
            core_messages = [
                {"role": "system", "content": MASTER_CORE_PROMPT},
                {"role": "user", "content": context},
            ]
            configured_context = int(project.get("settings", {}).get("context_budget", 24000))
            # Small local models need the 23k guard; cloud APIs (DeepSeek: 1M
            # context, 384K output) must not be squeezed into it, or a 10-volume
            # blueprint is truncated and silently replaced by the fallback.
            safe_context = (
                min(23000, configured_context)
                if local_model
                else max(32000, configured_context)
            )
            core_prompt_estimate = estimate_tokens(
                "\n".join(message["content"] for message in core_messages)
            )
            core_available = max(2200, safe_context - core_prompt_estimate - 900)
            core_desired = (
                min(5200, 1100 + int(outline_target * 1.25))
                if local_model
                else min(12000, 2000 + int(outline_target * 2))
            )
            core, core_warnings = await structured_completion(
                project.get("settings", {}),
                core_messages,
                temperature=0.38,
                max_tokens=min(core_desired, core_available),
                timeout_seconds=420,
                # Structure is validated here; the outline's length is handled
                # by a dedicated plain-text expansion below, because a second
                # JSON attempt rarely makes a terse outline longer.
                validate=lambda result: validate_master_core(result, 0),
                token_ceiling=core_available,
                workload="planning",
            )
            outline_text, outline_warnings = await expand_full_outline(
                routed_planning_settings(project.get("settings", {})),
                context,
                core,
                target_chars=outline_target,
                minimum_chars=minimum_outline,
            )
            core["full_outline"] = outline_text
            core, core_notes = await settle_bible(
                project, core, partial(structured_completion, workload="planning")
            )
            core_warnings = [*core_warnings, *outline_warnings, *core_notes]

            core_for_volumes = {
                key: core.get(key)
                for key in (
                    "theme",
                    "reader_promise",
                    "central_conflict",
                    "story_engine",
                    "ending_state",
                    "full_outline",
                    "main_plot",
                    "theme_progression",
                    "pacing_plan",
                    "stakes_ladder",
                    "major_character_arcs",
                    "subplots",
                    "historical_nodes",
                )
            }
            grounds = render_core_facts({**project, "planning": {"master": core}})
            volume_context = f"""【作品】
    书名：{project.get('title', '')}
    题材：{project.get('genre', '')}
    计划总章数：{target}
    必须生成分卷数：{requested_volumes}
    【全书故事圣经】
    {json.dumps(core_for_volumes, ensure_ascii=False)}
    【不能写反的底】
    {grounds or '无'}
    【作者硬规则】
    {project.get('book_rules', '')}
    【时间线与人物登场硬约束】
    {planning_constraints(project) or '无'}
    【本次补充】
    {body.instruction or '按照总纲建立连续、互不重复的分卷因果链。'}"""
            volume_messages = [
                {"role": "system", "content": MASTER_VOLUMES_PROMPT},
                {"role": "user", "content": volume_context},
            ]
            volume_prompt_estimate = estimate_tokens(
                "\n".join(message["content"] for message in volume_messages)
            )
            volume_available = max(
                2400, safe_context - volume_prompt_estimate - 900
            )
            volume_desired = (
                min(6200, 900 + requested_volumes * 620)
                if local_model
                else min(24000, 2000 + requested_volumes * 2500)
            )
            volume_result, volume_warnings = await structured_completion(
                project.get("settings", {}),
                volume_messages,
                temperature=0.34,
                max_tokens=min(volume_desired, volume_available),
                timeout_seconds=420,
                validate=lambda result: validate_volume_blueprints(
                    result, requested_volumes, target
                ),
                token_ceiling=volume_available,
                workload="planning",
            )
            result = {**core, "volumes": volume_result["volumes"]}
            validate_master_result(result, requested_volumes, 0, target)
            normalized = normalize_master_plan(result, target)
            normalized["fallback"] = False
            normalized["warnings"] = core_warnings + volume_warnings
            return normalized
        except Exception as exc:
            if recoverable_model_error(exc):
                return fallback_master_plan(
                    project, target, planning_exception_detail(exc)
                )
            raise ServiceError(
                502, f"全书规划失败：{planning_exception_detail(exc)}"
            ) from exc


    @router.post("/api/planning/volume")
    async def planning_volume(body: PlanningRequest) -> dict[str, Any]:
        project = ensure_project_defaults(body.project)
        try:
            _, volume = find_volume(project, body.volume_id)
        except KeyError:
            raise ServiceError(404, "分卷不存在") from None
        start, end = int(volume["chapter_start"]), int(volume["chapter_end"])
        written = [
            {
                "number": index + 1,
                "title": chapter.get("title", ""),
                "summary": chapter.get("summary", ""),
                "has_content": bool(chapter.get("content", "").strip()),
            }
            for index, chapter in enumerate(project.get("chapters", []))
            if start <= index + 1 <= end
            and (chapter.get("summary") or chapter.get("content"))
        ]
        master = project.get("planning", {}).get("master", {})
        beats, retry_warnings = await plan_volume_beats(
            project, volume, partial(structured_completion, workload="planning")
        )
        volume["beats"] = beats
        base_context = f"""{author_block(project, project.get('production_spec', ''), 4000, 900)}
    【全书详细总纲】
    {str(master.get('full_outline') or project.get('outline', ''))[:7000]}
    【全书主线、人物弧与主题递进】
    主线：{master.get('main_plot', '')}
    主题递进：{master.get('theme_progression', '')}
    人物弧：{json.dumps(master.get('major_character_arcs', []), ensure_ascii=False)}
    支线：{json.dumps(master.get('subplots', []), ensure_ascii=False)}
    【本卷蓝图】
    卷名：{volume.get('title', '')}（第{start}-{end}章）
    详细梗概：{volume.get('synopsis', '')}
    阶段目标：{volume.get('goal', '')}
    主导冲突：{volume.get('conflict', '')}
    关键转折：{json.dumps(volume.get('turning_points', []), ensure_ascii=False)}
    人物弧：{json.dumps(volume.get('character_arcs', []), ensure_ascii=False)}
    支线：{json.dumps(volume.get('subplots', []), ensure_ascii=False)}
    卷末状态：{volume.get('ending_state', '')}
    承接下一卷：{volume.get('bridge_to_next', '')}
    本卷必须保持：{json.dumps(volume.get('must_keep', []), ensure_ascii=False)}
    本卷必须避免：{json.dumps(volume.get('must_avoid', []), ensure_ascii=False)}
    【时间线与人物登场硬约束（逐章路线不得违反）】
    {planning_constraints(project) or '无'}
    【前面各卷已经发生（只能承接后果，不得再写一遍）】
    {told_before(project, volume, 2600) or '这是第一卷，前面没有内容。'}
    {standing(project, end + 1, volume_text(volume))}
    【已有正文状态】
    {json.dumps(written, ensure_ascii=False)}
    【全书滚动进展与未结线索】
    {project.get('memory', {}).get('story_so_far', '')}
    {bounded_excerpt(json.dumps(project.get('memory', {}).get('plot_threads', []), ensure_ascii=False), 5000)}
    【题材与结构】
    {planning_guidance(project)}
    【作者补充】
    {body.instruction or '让每章承担不同的具体事件功能，连续造成可验证的新状态。'}"""
        routes: list[dict[str, Any]] = []
        profile = genre_profile(project)
        author_structure = custom_structure(project)
        # Three chapters per call is a better reliability/latency balance for
        # 8–12B local models; cloud APIs keep six chapters coherent in one call
        # and halve the number of requests.  The final batch still lands the
        # promised volume ending only once.
        batch_size = volume_batch_size(project.get("settings", {}))
        total_batches = math.ceil((end - start + 1) / batch_size)
        for batch_number, (batch_start, batch_end) in enumerate(
            volume_batches(start, end, batch_size), start=1
        ):
            is_final_batch = batch_number == total_batches
            phase = phase_description(profile, batch_number, total_batches)
            expected_numbers = list(range(batch_start, batch_end + 1))
            planned_by_beats = render_batch_beats(volume, expected_numbers)
            turning_points = list(volume.get("turning_points", []))
            assigned_turns = [
                turn for item in beats if item["number"] in expected_numbers for turn in item.get("turns", [])
            ] if planned_by_beats else [
                item
                for turn_index, item in enumerate(turning_points)
                if min(
                    total_batches - 1,
                    turn_index * total_batches // max(1, len(turning_points)),
                )
                == batch_number - 1
            ]
            slot_roles = batch_slot_roles(
                profile, batch_number, total_batches, len(expected_numbers)
            )
            slot_contract = "\n".join(
                f"- 第 {number} 章：{slot_roles[index]}"
                for index, number in enumerate(expected_numbers)
            )
            previous = routes[-3:]
            used_routes = [
                {
                    "number": item.get("number"),
                    "title": item.get("title"),
                    "goal": str(item.get("goal", ""))[:100],
                }
                for item in routes
            ]
            batch_context = f"""{base_context}
    【本批次任务】
    只生成第 {batch_start}-{batch_end} 章，共 {len(expected_numbers)} 章。
    紧邻本批次、需要直接承接的路线：
    {json.dumps(previous, ensure_ascii=False)}
    本卷此前全部已用章名与章末变化（新结果不得重复或近似复述）：
    {json.dumps(used_routes, ensure_ascii=False)}
    【本批次在整卷中的职责】
    第 {batch_number}/{total_batches} 批，阶段：{phase}
    本批应承载的转折：{json.dumps(assigned_turns, ensure_ascii=False)}
    {planned_by_beats}
    本批每章不可互换的剧情岗位{'（作者自定义结构优先，岗位仅作参考）' if author_structure else ''}：
    {slot_contract}
    {"这是最终批次，必须到最后一章才兑现卷目标和卷末状态。" if is_final_batch else f"这不是最终批次。严禁提前兑现卷目标“{volume.get('goal', '')}”、卷末状态“{volume.get('ending_state', '')}”或下一卷桥梁；本批结尾只能形成通向下一阶段的{profile.batch_pressure}。"}
    第{batch_start}章必须直接承接上述最后状态；第{batch_end}章要为下一批或卷末留下具体推动力。
    每章必须写不同的人物行动、具体阻力、关键选择和章末结果。"""
            batch_result: dict[str, Any] | None = None
            last_batch_error: Exception | None = None
            complete_drafts: list[dict[str, Any]] = []

            def check_batch(
                value: dict[str, Any], numbers: list[int] = expected_numbers,
                prior: list[dict[str, Any]] = [*routes], drafts: list[dict[str, Any]] = complete_drafts,
                forbidden: tuple[str, ...] = () if is_final_batch else tuple(
                    str(volume.get(key, "")) for key in ("goal", "ending_state", "bridge_to_next")
                ),
            ) -> None:
                validate_route_shape(value, numbers)
                drafts.append(value)
                validate_route_batch(
                    value, numbers, prior, list(forbidden), ignore_terms=character_name_bigrams(project)
                )

            for batch_attempt in range(2):
                repair_instruction = ""
                if batch_attempt and last_batch_error is not None:
                    repair_instruction = f"""
    【上一轮仍未通过质量门】
    问题：{planning_exception_detail(last_batch_error)}
    这是一次全新重写，不是改几个词。本批 {len(expected_numbers)} 章必须使用互不相似、且未在本卷出现过的具体事件标题；
    每章的行动、阻力、选择和章末变化也必须彼此不同。不要复用上一轮的标题或句式。"""
                try:
                    result, batch_warnings = await structured_completion(
                        project.get("settings", {}),
                        [
                            {"role": "system", "content": VOLUME_PLAN_PROMPT},
                            {
                                "role": "user",
                                "content": batch_context + repair_instruction,
                            },
                        ],
                        temperature=0.42 if batch_attempt == 0 else 0.52,
                        max_tokens=max(2100, 300 + 620 * len(expected_numbers)),
                        timeout_seconds=max(240, 80 * len(expected_numbers)),
                        validate=check_batch,
                        workload="planning",
                        think=PLAN,
                    )
                    retry_warnings.extend(batch_warnings)
                    if batch_attempt:
                        retry_warnings.append(
                            f"第 {batch_start}-{batch_end} 章首次重写仍未通过质量门，"
                            "系统已按错误原因再次生成并恢复。"
                        )
                    batch_result = result
                    break
                except Exception as exc:
                    last_batch_error = exc
                    if not recoverable_model_error(exc):
                        raise ServiceError(
                            502, f"分卷拆解失败：{planning_exception_detail(exc)}"
                        ) from exc
            if batch_result is None:
                detail = planning_exception_detail(
                    last_batch_error or ValueError("未知质量检查错误")
                )
                own_events = {item["number"] for item in beats if item.get("event")}
                if complete_drafts and own_events.issuperset(expected_numbers):
                    # The beat sheet already keeps the events apart; a wording
                    # check alone must not throw the whole volume away.
                    batch_result = complete_drafts[-1]
                    retry_warnings.append(f"第 {batch_start}-{batch_end} 章按节拍表保留，仍有一处提醒：{detail}")
            if batch_result is None:
                return {
                    "volume_id": volume["id"],
                    "chapters": routes,
                    "warnings": [
                        f"第 {batch_start}-{batch_end} 章经过自动重写后仍未通过完整性或重复度检查："
                        f"{detail}。旧路线未被替换，请重试本卷。"
                    ],
                    "complete": False,
                    "fallback": True,
                }
            for offset, item in enumerate(batch_result["chapters"]):
                routes.append(normalize_route(item, batch_start + offset))
        routes, beats, notes = await read_routes(
            project, volume, routes, partial(structured_completion, workload="planning")
        )
        retry_warnings.extend(notes)
        return {
            "volume_id": volume["id"],
            "chapters": routes,
            "beats": beats,
            "warnings": retry_warnings,
            "complete": len(routes) == end - start + 1,
            "fallback": False,
        }


    @router.post("/api/planning/apply-volume")
    async def planning_apply_volume(body: ApplyVolumeRequest) -> dict[str, Any]:
        project = ensure_project_defaults(body.project)
        try:
            return ensure_project_defaults(apply_volume_routes(project, body.volume_id))
        except KeyError:
            raise ServiceError(404, "分卷不存在") from None
        except ValueError as exc:
            raise ServiceError(400, str(exc)) from exc

    return PlanningRoutes(routes=router, chapter_plan=chapter_plan)
