"""Model workflows that build a story from seed through chapter routes."""
from __future__ import annotations

import json
import re
from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Callable

from app.planning.validation import (
    _director_chapter_core_forbidden_terms,
    _director_chapter_forbidden_terms,
    _director_chapter_seed,
    _director_stage_event_terms,
    _director_stage_forbidden_terms,
    _director_stage_location_terms,
    _director_volume_synopsis_minimum,
    _validate_director_stage_boundary,
    character_name_bigrams,
    validate_asset_authority,
    validate_director_chapter_forbidden_terms,
    validate_director_chapter_seed,
    validate_director_master_bible,
    validate_director_volume_contract,
    validate_director_volume_core,
    validate_director_volume_details,
    validate_director_volume_domain,
    validate_incubator_assets,
    validate_incubator_core_result,
    validate_route_batch,
)
from app.planning.route_validation import (
    beat_share,
    breaks_author_limit,
    _director_assigned_turn,
    _director_chapter_job,
    _director_historicalize_context,
    _director_job_prohibition,
    _director_routes_before_volume,
    _director_state_dimension,
    _route_safe_volume_synopsis,
    _route_similarity_score,
    guarded_outcomes,
    own_beat_text,
    validate_author_limits,
    validate_director_assigned_turn,
    validate_director_future_turns,
    validate_director_penultimate_bridge,
    validate_director_route_language,
    validate_director_route_role,
    validate_director_route_structure,
    volume_beat,
)
from app.llm.client import chat_once
from app.planning.narrative_policy import (
    genre_guidance,
    profile as narrative_profile,
    route_guidance,
)
from app.planning.model import planning_constraints
from app.planning.beats import (
    beat_repeats_earlier,
    earlier_volumes,
    numbered_volumes,
    plan_volume_beats,
    render_beats,
    told_before,
    volume_ledger,
)
from app.planning.affair import affair_text, design_affair, with_affair
from app.planning.card_answers import settle_card_answers
from app.planning.core_facts import settle_bible
from app.planning.danger import let_him_think
from app.planning.endings import LAST_CHAPTER, check_last_chapter, ending_wish, ends_on_words
from app.planning.first_knowledge import settle_first_knowledge
from app.planning.first_volume import owed_notes, owed_text
from app.planning.learned import look_up
from app.planning.old_days import stock_old_days
from app.planning.opening import author_anchors, author_block, create_opening_steps
from app.planning.own_questions import others
from app.planning.plan_questions import question_plan
from app.planning.planned_days import day_doubts
from app.planning.read_through import read_routes
from app.planning.real_world import LookedUp, look_up_facts
from app.planning.retelling import trim_retelling, without_retelling
from app.planning.reveals import move_reveals, schedule_text, split_answers
from app.planning.scales import settle_scales
from app.planning.schedule import chapter_days, consequences, day_of_chapter, span_days, told_too_early
from app.planning.sides import names_of
from app.planning.voices import set_voices
from app.planning.written import standing, volume_text
from app.story.lead_names import lead_of
from app.story.scales import SOURCE as SCALES, render_scales
from app.planning.volume_agree import agree_volumes
from app.planning.volume_checks import (
    CONTRACT_TEXTS,
    DETAIL_LISTS,
    hold_notes,
    record_notes,
    revise_step,
    silent_notes,
    unanswered_notes,
    undated_notes,
    volume_scope,
    without_leaks,
)
from app.planning.prompts import (
    DIRECTOR_CHAPTER_ROUTE_PROMPT,
    DIRECTOR_MASTER_BIBLE_PROMPT,
    DIRECTOR_VOLUME_CONTRACT_PROMPT,
    DIRECTOR_VOLUME_CORE_PROMPT,
    DIRECTOR_VOLUME_DETAILS_PROMPT,
    INCUBATOR_ASSETS_PROMPT,
    INCUBATOR_PROMPT,
)
from app.llm.providers import is_local_endpoint, settings_for_workload
from app.llm.errors import bounded_excerpt, planning_exception_detail
from app.llm.structured_output import PLAN, parse_json_response, reasons_first

# Rounds a chapter route gets when its dated beat already fixes the event.
BEAT_ROUTE_ROUNDS = 3
# 旧案缺页线 of the second volume has three words in five from that of the first, and the end of it besides.
SAME_THREAD = 0.85


@dataclass(frozen=True)
class DirectorPlanningService:
    seed_brief: Callable[..., Any]
    author_facts: Callable[..., Any]
    seed_cast: Callable[..., Any]
    character_card: Callable[..., Any]
    first_knowledge: Callable[..., Any]
    seed_world: Callable[..., Any]
    affair: Callable[..., Any]
    master_bible: Callable[..., Any]
    master_contract: Callable[..., Any]
    master_volume_core: Callable[..., Any]
    master_volume_details: Callable[..., Any]
    volume_beats: Callable[..., Any]
    plan_chapter_route: Callable[..., Any]
    read_routes: Callable[..., Any]
    scales: Callable[..., Any]
    card_answers: Callable[..., Any]
    voices: Callable[..., Any]
    old_days: Callable[..., Any]
    learned: Callable[..., Any]
    real_facts: Callable[..., Any]
    agree_volumes: Callable[..., Any]
    question_plan: Callable[..., Any]
    full_outline: Callable[..., str]
    generate_incubator_core: Callable[..., Any]
    complete_incubator_option: Callable[..., Any]


def create_director_planning_service(
    structured_completion_callback: Callable[..., Any],
) -> DirectorPlanningService:
    """Bind structured generation once and expose cohesive planning operations."""
    structured_completion = structured_completion_callback
    opening = create_opening_steps(structured_completion)

    async def director_first_knowledge(
        project: dict[str, Any], config: dict[str, Any], cards: list[dict[str, Any]], facts: dict[str, Any]
    ) -> tuple[list[dict[str, Any]], list[str]]:
        return await settle_first_knowledge(project, config, cards, facts, structured_completion)

    async def director_scales(project: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        return await settle_scales(project, structured_completion)

    async def director_card_answers(project: dict[str, Any], bible: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
        return await settle_card_answers(project, bible, structured_completion)

    async def director_voices(project: dict[str, Any], free: list[str]) -> tuple[list[dict[str, Any]], list[str]]:
        return await set_voices(project, free, structured_completion)

    async def director_old_days(project: dict[str, Any], index: int) -> tuple[list[dict[str, Any]], list[str]]:
        return await stock_old_days(project, index, structured_completion)

    async def director_learned(project: dict[str, Any], index: int) -> tuple[list[dict[str, Any]], list[str]]:
        return await look_up(project, index, structured_completion)

    async def director_real_facts(project: dict[str, Any], index: int, instruction: str = "") -> LookedUp:
        return await look_up_facts(project, index, structured_completion, instruction)

    async def director_agree_volumes(
        project: dict[str, Any], bible: dict[str, Any], volumes: list[dict[str, Any]], fresh: Iterable[str] = ()
    ) -> tuple[list[dict[str, Any]], list[str]]:
        return await agree_volumes(project, bible, volumes, structured_completion, fresh)

    async def director_question_plan(
        project: dict[str, Any], bible: dict[str, Any], volumes: list[dict[str, Any]]
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
        return await question_plan(project, bible, volumes, structured_completion)

    def _director_master_context(project: dict[str, Any], instruction: str = "") -> str:
        narrative = project.get("narrative", {})
        local = is_local_endpoint(project.get("settings", {}))
        people, size = (8, 220) if local else (16, 420)
        characters = [
            {
                key: str(item.get(key, ""))[:size]
                for key in ("name", "role", "description", "secrets", "values", "goal")
                if str(item.get(key, "")).strip()
            }
            for item in project.get("characters", [])[:people]
        ]
        world = [
            {"title": str(item.get("title", ""))[:80], "content": str(item.get("content", ""))[:size]}
            for item in project.get("world_entries", [])[:people] if item.get("source") != SCALES
        ]
        scales = render_scales(project, days=True)
        planning = project.get("planning", {})
        dates = "；".join(f"{item['date']}：{item['event']}" for item in planning.get("fixed_dates", []))
        days = chapter_days(planning.get("fixed_dates"), int(narrative.get("target_chapters", 0) or 0))
        days = f"\n    【章数和日子大约这样对应】\n    {days}" if days else ""
        mysteries = "\n".join(
            f"- {item.get('title', '')}" for item in project.get("memory", {}).get("plot_threads", [])
            if isinstance(item, dict) and item.get("source") == "author"
        )
        return f"""【作品】
    书名：{project.get('title', '')}
    题材：{project.get('genre', '')}
    计划章节数：{narrative.get('target_chapters', 30)}
    核心构想：{project.get('premise', '')}
    早先写的故事主脊（写它的时候谜底还没有定；和作者原文、谜底不合的地方不照它）：{bounded_excerpt(project.get('outline', ''), 4200)}
    【作者控制】
    长期意图：{project.get('author_intent', '')}
    硬规则：{project.get('book_rules', '')}
    作者原文（人物身份、数字、日期和制度以这里为准；若含编号分卷，顺序、卷名和阶段事件均高于模型自行发挥）：
    {bounded_excerpt(project.get('production_spec', ''), 12000)}
    核心问题：{narrative.get('central_question', '')}
    早先写的结局方向（同上）：{narrative.get('ending_direction', '')}
    总体气质：{narrative.get('tone', '')}
    【主要人物】
    {json.dumps(characters, ensure_ascii=False)}
    【必要世界设定】
    {json.dumps(world, ensure_ascii=False)}
    【作者留下的谜团】
    {mysteries or '没有单独列出。'}
    【作者定下的日期】
    {dates or '没有单独列出。'}{days}
    【全书的尺度（钱数、天数、路程、时刻都照它算）】
    {scales or '没有单独定下，照常理。'}
    【时间线与人物登场硬约束】
    {planning_constraints(project) or '无'}
    【本次补充】
    {instruction or '保持已有构想，建立可供后续分卷和拆章执行的因果结构。'}"""


    async def director_affair(project: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        return await design_affair(project, structured_completion)


    async def director_master_bible(
        project: dict[str, Any], instruction: str = "", affair: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any], list[str]]:
        local = is_local_endpoint(project.get("settings", {}))
        context = "\n\n".join(part for part in (_director_master_context(project, instruction), affair_text(affair)) if part)
        bible, warnings = await structured_completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIRECTOR_MASTER_BIBLE_PROMPT},
                {"role": "user", "content": context},
            ],
            temperature=0.38,
            max_tokens=3200 if local else 4800,
            timeout_seconds=300,
            validate=validate_director_master_bible,
            token_ceiling=4600 if local else 8000,
            think=PLAN,
        )
        bible["reader_anchors"] = author_anchors(bible.get("reader_anchors"), project)
        bible, notes = await settle_bible(project, with_affair(bible, affair), structured_completion, affair)
        return bible, warnings + notes


    def told_author(project: dict[str, Any], bible: dict[str, Any], seed: str, cloud: int, local: int) -> str:
        """The author's text with the core facts of a bible that is not in the project yet, and when its secrets come out."""
        planning = project.get("planning", {})
        master = {**planning.get("master", {}), **{key: bible.get(key, []) for key in ("core_facts", "mystery_answers")}}
        return author_block({**project, "planning": {**planning, "master": master}}, seed, cloud, local)


    def all_names(project: dict[str, Any]) -> list[str]:
        return [name for item in project.get("characters", []) if isinstance(item, dict) for name in names_of(item)]


    def after_climax(project: dict[str, Any], bible: dict[str, Any], final: bool) -> str:
        """For the last volume: what only the climax brings about, so that nothing of it is told before."""
        lines = consequences(bible.get("ending_state"), all_names(project)) if final else []
        return "\n【高潮以后才发生的事（在那之前一件也不能先发生、先办完，只能铺垫）】\n" + "\n".join(
            f"- {line}" for line in lines
        ) if lines else ""


    def volume_days(contract: dict[str, Any]) -> str:
        """How many days the volume has, counted by the program."""
        span = span_days(contract.get("time_span"))
        return f"\n【本卷的日子（天天做的事、要攒的钱、要走的路都照这个天数算）】\n{span}" if span else ""


    def follow_early_answers(
        bible: dict[str, Any], found: list[tuple[dict[str, Any], str]], spec: dict[str, int]
    ) -> list[str]:
        moved = move_reveals(bible.get("mystery_answers") or [], found, int(spec["chapter_end"]))
        return [f"谜团“{question}”改在第 {spec['number']} 卷揭开，后面各卷不再重复揭开" for question in moved]


    async def director_master_contract(
        project: dict[str, Any],
        bible: dict[str, Any],
        specs: list[dict[str, int]],
        index: int,
        completed: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[str]]:
        spec = specs[index]
        production_spec = str(project.get("production_spec", ""))
        mandates = {
            int(number): {"title": title.strip(), "text": text.strip()}
            for number, title, text in re.findall(
                r"(?m)^\s*(\d{1,2})\.\s*《([^》]+)》([^\r\n]*)$",
                production_spec,
            )
        }
        mandate = mandates.get(index + 1, {})
        total = int(specs[-1]["chapter_end"])
        answers = bible.get("mystery_answers")
        story = {key: value for key, value in bible.items() if key not in {"mystery_answers", "core_facts", "project_text", "past", "signs", "reasons"}}
        context = f"""{told_author(project, bible, production_spec, 6000, 1800)}
    【全书故事圣经】
    {json.dumps(story, ensure_ascii=False)}
    【谜团在哪一章揭开】
    {schedule_text(answers, spec["chapter_start"], spec["chapter_end"], total, bible.get("reasons"), project.get("production_spec"))}{owed_text(project, bible, index, len(specs))}
    【已有故事主脊】
    {bounded_excerpt(project.get('outline', ''), 2600)}
    【全书固定分卷范围】
    {json.dumps(specs, ensure_ascii=False)}
    【本次只建立此卷契约】
    {json.dumps(spec, ensure_ascii=False)}
    【已经保存的前卷契约】
    {json.dumps(completed, ensure_ascii=False)}
    【作者硬规则】
    {project.get('book_rules', '')}
    【作者指定的本卷强制蓝图】
    {json.dumps(mandate, ensure_ascii=False) if mandate else '未单独指定；服从故事圣经与前卷因果'}
    【结构位置】
    这是第 {index + 1}/{len(specs)} 卷；承接前卷但不得重复，非末卷不得提前完成终局。
    若强制蓝图非空，title 必须与其中 title 完全一致，阶段事件、不可逆变化和新问题不得挪到其他卷。"""
        messages = [
            {"role": "system", "content": DIRECTOR_VOLUME_CONTRACT_PROMPT},
            {"role": "user", "content": context},
        ]
        def validator(value: dict[str, Any]) -> None:
            validate_director_volume_contract(
                value,
                spec,
                completed,
                str(bible.get("ending_state", "")),
                index == len(specs) - 1,
            )
        def validate_with_mandate(value: dict[str, Any]) -> None:
            validator(value)
            if mandate and str(value.get("contract", {}).get("title", "")).strip() != mandate["title"]:
                raise ValueError(
                    f"第 {index + 1} 卷必须使用作者指定卷名《{mandate['title']}》"
                )
        try:
            result, warnings = await structured_completion(
                project.get("settings", {}),
                messages,
                temperature=0.44,
                max_tokens=1600,
                timeout_seconds=240,
                validate=validate_with_mandate,
                token_ceiling=2200,
                think=PLAN,
            )
        except ValueError as first_error:
            # Local 8-12B models often understand the story but repeat the same
            # ending_state after a generic JSON repair. Give the contract two more
            # targeted attempts before treating this as a true structural blocker.
            repair_messages = [dict(message) for message in messages]
            repair_messages.append(
                {
                    "role": "user",
                    "content": (
                        f"前两次契约仍未通过：{planning_exception_detail(first_error)}。"
                        "这次必须先在心中对照所有前卷，另选一个此前没有使用过的主要场域、"
                        "不可逆变化和人物两难；非终卷不得出现全书终局。完整返回全部字段，"
                        "不要沿用被拒答案的句式。"
                    ),
                }
            )
            result, warnings = await structured_completion(
                project.get("settings", {}),
                repair_messages,
                temperature=0.62,
                max_tokens=1700,
                timeout_seconds=240,
                validate=validate_with_mandate,
                token_ceiling=2300,
            )
            warnings.insert(0, f"分卷契约已进入深度差异化修复：{planning_exception_detail(first_error)}")
        scope = volume_scope(project, answers, spec, total, completed)

        def contract_texts(contract: dict[str, Any]) -> list[Any]:
            return [contract.get(key, "") for key in CONTRACT_TEXTS]

        result, notes = await revise_step(
            structured_completion, project.get("settings", {}), messages, result, "contract",
            lambda contract: scope.notes(contract_texts(contract)) + hold_notes(contract_texts(contract)) + owed_notes(
                project, bible, index, len(specs), [contract.get(key, "") for key in ("goal", "conflict", "ending_state")], where="goal、conflict、ending_state",
            ),
            validate=validate_with_mandate, max_tokens=1700, token_ceiling=2300,
        )
        warnings += notes + follow_early_answers(bible, scope.leaks(contract_texts(result["contract"])), spec)
        return result["contract"], warnings


    def _compact_volume_contracts(
        contracts: list[dict[str, Any]], current_index: int
    ) -> list[dict[str, Any]]:
        compact = []
        for index, item in enumerate(contracts):
            current = index == current_index
            compact.append(
                {
                    "number": item.get("number", index + 1),
                    "title": item.get("title", ""),
                    "goal": bounded_excerpt(str(item.get("goal", "")), 240 if current else 100),
                    "conflict": bounded_excerpt(str(item.get("conflict", "")), 260 if current else 0) if current else "",
                    "ending_state": bounded_excerpt(str(item.get("ending_state", "")), 200 if current else 80),
                    "bridge_to_next": bounded_excerpt(str(item.get("bridge_to_next", "")), 140 if current else 60),
                    "theme_test": bounded_excerpt(str(item.get("theme_test", "")), 140 if current else 0) if current else "",
                    "primary_arena": bounded_excerpt(str(item.get("primary_arena", "")), 120 if current else 60),
                    "time_span": bounded_excerpt(str(item.get("time_span", "")), 80),
                    "irreversible_change": bounded_excerpt(str(item.get("irreversible_change", "")), 160 if current else 70),
                    "character_choice": bounded_excerpt(str(item.get("character_choice", "")), 150 if current else 0) if current else "",
                    "new_story_question": bounded_excerpt(str(item.get("new_story_question", "")), 130 if current else 50),
                }
            )
        return compact


    async def director_master_volume_core(
        project: dict[str, Any],
        bible: dict[str, Any],
        contracts: list[dict[str, Any]],
        specs: list[dict[str, int]],
        index: int,
        completed: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[str]]:
        contract = contracts[index]
        spec = specs[index]
        previous = volume_ledger(numbered_volumes(completed, contracts), chapters=False)
        final = index == len(contracts) - 1
        bible_core = {
            key: bible.get(key, "")
            for key in (
                "theme", "central_conflict", "story_engine", "pacing_plan",
                *(("ending_state",) if final else ()),
            )
        }
        total = int(specs[-1]["chapter_end"])
        next_boundary = (
            {
                "number": contracts[index + 1].get("number", index + 2),
                "title": contracts[index + 1].get("title", ""),
            }
            if index + 1 < len(contracts)
            else {"number": "终卷", "title": "无下一卷"}
        )
        context = f"""{told_author(project, bible, project.get('production_spec', ''), 5000, 1200)}
    【精简故事圣经】
    {json.dumps(bible_core, ensure_ascii=False)}
    【谜团在哪一章揭开】
    {schedule_text(bible.get("mystery_answers"), spec["chapter_start"], spec["chapter_end"], total, bible.get("reasons"), project.get("production_spec"))}{owed_text(project, bible, index, len(specs))}
    【本次固定范围】
    {json.dumps(spec, ensure_ascii=False)}
    【本次必须扩写的契约】
    {json.dumps(_compact_volume_contracts([contract], 0)[0], ensure_ascii=False)}{volume_days(contract)}
    【前面各卷已经发生（只能承接后果，不得再写一遍）】
    {previous or '这是第一卷，前面没有内容。'}
    【下一卷边界；只能由 bridge_to_next 触发，不得在本卷实际展开】
    {json.dumps(next_boundary, ensure_ascii=False)}{after_climax(project, bible, final)}
    【作者硬规则】
    {bounded_excerpt(project.get('book_rules', ''), 1800)}
    【阶段禁入】
    本卷正文事件不得出现：{json.dumps(_director_stage_forbidden_terms(project, index + 1), ensure_ascii=False)}
    这里只写本卷 {spec.get('chapter_count', '')} 章的完整因果链，绝不能摘要全书或提前讲述后续卷。"""
        messages = [
            {"role": "system", "content": DIRECTOR_VOLUME_CORE_PROMPT},
            {"role": "user", "content": context},
        ]
        def validator(payload: dict[str, Any]) -> None:
            validate_director_volume_core(payload, spec["chapter_count"])
        def validate_core_with_stage_boundary(payload: dict[str, Any]) -> None:
            validator(payload)
            core = payload.get("volume_core", {})
            _validate_director_stage_boundary(
                project,
                index + 1,
                " ".join(str(core.get(field, "")) for field in ("synopsis", "conflict")),
            )
        try:
            result, warnings = await structured_completion(
                project.get("settings", {}),
                messages,
                temperature=0.42,
                max_tokens=1300,
                timeout_seconds=210,
                validate=validate_core_with_stage_boundary,
                token_ceiling=1900,
                think=PLAN,
            )
        except ValueError as first_error:
            repair_messages = [dict(message) for message in messages]
            repair_messages.append(
                {
                    "role": "user",
                    "content": (
                        f"上次分卷核心未通过：{planning_exception_detail(first_error)}。"
                        "保持作者指定卷名、阶段事件、不可逆变化和前后衔接不变；"
                        "把 synopsis 写成 220—300 字的完整因果链，明确起因、连续升级、"
                        "人物选择、可见代价、卷末结果。不得用同义反复凑字。"
                        "完整返回全部 volume_core 字段，只输出闭合 JSON。"
                    ),
                }
            )
            result, warnings = await structured_completion(
                project.get("settings", {}),
                repair_messages,
                temperature=0.52,
                max_tokens=1400,
                timeout_seconds=240,
                validate=validate_core_with_stage_boundary,
                token_ceiling=2000,
                think=PLAN,
            )
            warnings.insert(
                0,
                "分卷剧情核心已在长度或结构门禁后执行定向修复："
                + planning_exception_detail(first_error),
            )
        scope = volume_scope(
            project, bible.get("mystery_answers"), spec, total, numbered_volumes(completed, contracts)
        )

        fixed = project.get("planning", {}).get("fixed_dates", [])
        later = consequences(bible.get("ending_state"), all_names(project)) if final and fixed else []

        def synopsis_notes(core: dict[str, Any]) -> list[str]:
            sentences = re.split(r"[。；！？\n]", str(core.get("synopsis", "")))
            early = told_too_early(core.get("synopsis", ""), fixed[-1].get("date"), later, scope.names) if later else []
            owed = owed_notes(project, bible, index, len(specs), [core.get("synopsis", "")], where="synopsis ")
            return scope.notes([core.get("synopsis", "")]) + record_notes(sentences, "synopsis ") + hold_notes([core.get("synopsis", "")]) + owed + ([
                f"这些是{fixed[-1].get('date', '高潮')}以后才发生的事，写到了那一天前面：{'；'.join(f'“{text[:50]}”' for text in early)}。"
                "前面只写到还没有结果的那一步"
            ] if early else [])

        result, notes = await revise_step(
            structured_completion, project.get("settings", {}), messages, result, "volume_core", synopsis_notes,
            validate=validate_core_with_stage_boundary, max_tokens=1400, token_ceiling=2000,
        )
        core = result["volume_core"]
        warnings += notes + follow_early_answers(bible, scope.leaks([core.get("synopsis", "")]), spec)
        core["synopsis"] = trim_retelling(
            core.get("synopsis", ""), scope.told, scope.names, _director_volume_synopsis_minimum(spec["chapter_count"])
        )
        for field in ("title", "goal", "conflict", "ending_state", "bridge_to_next"):
            core[field] = str(contract.get(field, core.get(field, ""))).strip()
        core["chapter_count"] = spec["chapter_count"]
        return core, warnings


    async def director_master_volume_details(
        project: dict[str, Any],
        bible: dict[str, Any],
        contracts: list[dict[str, Any]],
        specs: list[dict[str, int]],
        index: int,
        core: dict[str, Any],
        completed: list[dict[str, Any]] | None = None,
    ) -> tuple[dict[str, Any], list[str]]:
        earlier = volume_ledger(numbered_volumes(completed or [], contracts), chapters=False)
        total = int(specs[-1]["chapter_end"])
        used_subplots = "；".join(
            str(text) for item in completed or [] for text in item.get("subplots", []) if str(text).strip()
        )
        context = f"""{told_author(project, bible, project.get('production_spec', ''), 5000, 1200)}
    【全书主题；只用于检验本卷选择，不得摘要后续人物弧】
    {bounded_excerpt(str(bible.get('theme', '')), 500)}
    【全书支线】
    {json.dumps(bible.get('subplots', []), ensure_ascii=False)}
    【前面各卷已经写过的支线进展】
    {bounded_excerpt(used_subplots, 900) or '还没有。'}
    【前面各卷已经发生（只能承接后果，不得再写一遍）】
    {earlier or '这是第一卷，前面没有内容。'}
    【谜团在哪一章揭开】
    {schedule_text(bible.get("mystery_answers"), specs[index]["chapter_start"], specs[index]["chapter_end"], total, bible.get("reasons"), project.get("production_spec"))}{owed_text(project, bible, index, len(specs))}
    【本卷范围与契约{'（最后一卷，全部支线都要收）' if index == len(contracts) - 1 else ''}】
    {json.dumps(specs[index], ensure_ascii=False)}
    {json.dumps(_compact_volume_contracts([contracts[index]], 0)[0], ensure_ascii=False)}{volume_days(contracts[index])}
    【已经确定的本卷剧情核心，不得复述或改变】
    {json.dumps(core, ensure_ascii=False)}{after_climax(project, bible, index == len(contracts) - 1)}
    【作者硬规则】
    {bounded_excerpt(project.get('book_rules', ''), 1600)}
    【阶段禁入】
    本卷转折、人物弧、支线和 must_keep 不得出现：{json.dumps(_director_stage_forbidden_terms(project, index + 1), ensure_ascii=False)}
    只补本卷 {specs[index].get('chapter_count', '')} 章内发生的事项，不得借人物弧提前讲述后续卷。"""
        def validate_details_with_stage_boundary(payload: dict[str, Any]) -> None:
            validate_director_volume_details(payload)
            details = payload.get("volume_details", {})
            governed = []
            for field in ("turning_points", "character_arcs", "subplots", "must_keep"):
                governed.extend(details.get(field, []) if isinstance(details.get(field), list) else [])
            _validate_director_stage_boundary(
                project, index + 1, " ".join(str(item) for item in governed)
            )

        messages = [
            {"role": "system", "content": DIRECTOR_VOLUME_DETAILS_PROMPT},
            {"role": "user", "content": context},
        ]
        try:
            result, warnings = await structured_completion(
                project.get("settings", {}),
                messages,
                temperature=0.38,
                max_tokens=1400,
                timeout_seconds=210,
                validate=validate_details_with_stage_boundary,
                token_ceiling=2100,
                think=PLAN,
            )
        except ValueError as first_error:
            repair_messages = [dict(message) for message in messages]
            repair_messages.append(
                {
                    "role": "user",
                    "content": (
                        f"上次执行清单未通过：{planning_exception_detail(first_error)}。"
                        "废弃被拒清单，只围绕当前卷 synopsis 重新设计 3—5 个具体转折、"
                        "2—5 条本卷人物变化和本卷支线；不得使用阶段禁入词，也不得提前"
                        "讲后续卷。完整返回 volume_details，只输出闭合 JSON。"
                    ),
                }
            )
            result, warnings = await structured_completion(
                project.get("settings", {}),
                repair_messages,
                temperature=0.52,
                max_tokens=1500,
                timeout_seconds=240,
                validate=validate_details_with_stage_boundary,
                token_ceiling=2200,
            )
            warnings.insert(
                0,
                "分卷执行清单已在阶段门禁后执行定向重构："
                + planning_exception_detail(first_error),
            )
        scope = volume_scope(
            project, bible.get("mystery_answers"), specs[index], total, numbered_volumes(completed or [], contracts)
        )

        due, _kept, _told = split_answers(
            bible.get("mystery_answers"), int(specs[index]["chapter_start"]), int(specs[index]["chapter_end"]), total
        )
        fixed = project.get("planning", {}).get("fixed_dates")

        def detail_texts(details: dict[str, Any]) -> list[Any]:
            return [item for key in DETAIL_LISTS for item in details.get(key, [])]

        def detail_notes(details: dict[str, Any]) -> list[str]:
            points = details.get("turning_points", [])
            return [
                *scope.notes(detail_texts(details)), *record_notes(points, "turning_points "),
                *hold_notes([*detail_texts(details), *(details.get("character_arcs") or [])]),
                *undated_notes(points, contracts[index].get("time_span")), *silent_notes(points),
                *(f"{doubt}。是同一件事，就照主线的日子写" for doubt in day_doubts((
                    (f"{key} 第{place}条", str(text)) for key in ("turning_points", "must_keep") for place, text in enumerate(details.get(key) or [], start=1)
                ), bible.get("main_plot"))),
                *unanswered_notes(points, due, scope.names, lambda chapter: day_of_chapter(fixed, total, chapter)),
                *owed_notes(
                    project, bible, index, len(specs), [item for key in ("turning_points", "character_arcs", "subplots") for item in details.get(key, [])],
                    forbidden=details.get("must_avoid", []), where="turning_points、character_arcs、subplots ", everybody=True,
                ),
            ]

        result, notes = await revise_step(
            structured_completion, project.get("settings", {}), messages, result, "volume_details", detail_notes,
            validate=validate_details_with_stage_boundary, max_tokens=1500, token_ceiling=2200,
        )
        details, given_away = without_leaks(result["volume_details"], scope)
        warnings += [*notes, *given_away, *follow_early_answers(bible, scope.leaks(detail_texts(details)), specs[index])]
        for key, keep, share in (("turning_points", 3, 0.0), ("subplots", 0, SAME_THREAD)):
            details[key], dropped = without_retelling(
                [str(item) for item in details.get(key, [])], scope.told, scope.names, keep, share=share
            )
            warnings += [f"第 {index + 1} 卷去掉一条前面已经写过的内容：{text[:60]}" for text in dropped]
        details["must_avoid"] = let_him_think(
            [str(item) for item in details.get("must_avoid", [])],
            {**project, "planning": {**project.get("planning", {}), "master": bible}},
        )
        return details, warnings


    async def director_volume_beats(
        project: dict[str, Any], volume: dict[str, Any]
    ) -> tuple[list[dict[str, Any]], list[str]]:
        return await plan_volume_beats(project, volume, structured_completion)


    async def director_read_routes(
        project: dict[str, Any], volume: dict[str, Any], routes: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
        return await read_routes(project, volume, routes, structured_completion)


    async def director_plan_chapter_route(
        project: dict[str, Any],
        volume: dict[str, Any],
        chapter_number: int,
        previous_routes: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], list[str]]:
        start, end = int(volume["chapter_start"]), int(volume["chapter_end"])
        position = chapter_number - start
        count = end - start + 1
        final = chapter_number == end
        assigned_turn = _director_assigned_turn(volume, position, count)
        beat = volume_beat(volume, chapter_number)
        chapter_seed = _director_chapter_seed(
            project, int(volume.get("number", 0) or 0), chapter_number
        )
        chapter_forbidden_terms = _director_chapter_forbidden_terms(
            project, int(volume.get("number", 0) or 0), chapter_number
        )
        chapter_core_forbidden_terms = _director_chapter_core_forbidden_terms(
            project, int(volume.get("number", 0) or 0), chapter_number
        )
        effective_job = (
            "作者章种子执行：完成种子指定的场景、行动、局部结果与代价"
            if chapter_seed else _director_chapter_job(position, count)
        )
        effective_dimension = (
            "作者章种子明确规定的局部状态"
            if chapter_seed else _director_state_dimension(position, count)
        )
        effective_prohibition = (
            "不得用通用节拍覆盖章种子，不得停在种子要求之前，也不得越过种子提前完成卷末"
            if chapter_seed else _director_job_prohibition(position, count)
        )
        if not chapter_seed and narrative_profile(project) != "legacy":
            effective_job, effective_dimension, effective_prohibition = route_guidance(project, final)
        genre_note = genre_guidance(project)
        master = project.get("planning", {}).get("master", {})
        earlier_routes = _director_routes_before_volume(project, volume)
        comparison_routes = earlier_routes + previous_routes
        volume_event_palette = {
            "primary_arena": volume.get("primary_arena", ""),
            "assigned_turn_for_this_chapter": assigned_turn or "本章没有卷级转折配额",
            "required_event_terms": _director_stage_event_terms(
                project, int(volume.get("number", 0) or 0)
            ),
            "single_scene_locations": _director_stage_location_terms(
                project, int(volume.get("number", 0) or 0)
            ),
        }
        future_turns = [
            (start + later, turn)
            for later in range(position + 1, count)
            if (turn := _director_assigned_turn(volume, later, count))
        ]
        safe_synopsis = _route_safe_volume_synopsis(
            str(volume.get("synopsis", "")), future_turns
        )
        current_volume_chain = [
            {
                "number": item.get("number"),
                "title": item.get("title", ""),
                "goal": bounded_excerpt(str(item.get("goal", "")), 90),
                "ending_hook": bounded_excerpt(str(item.get("ending_hook", "")), 80),
            }
            for item in previous_routes
        ]
        previous_volumes = earlier_volumes(project, volume)
        last_volume = len(previous_volumes) + 1 >= len(project.get("planning", {}).get("volumes", []))
        climax = next((int(item["number"]) for item in volume.get("beats", []) if item.get("climax")), 0)
        if final:
            ending_note = (
                LAST_CHAPTER if last_volume
                else "这是卷末章：必须完成卷目标并形成下一卷触发"
            )
        elif climax and chapter_number == climax:
            ending_note = "这是全书高潮：核心对抗在本章见分晓，结局和余波留给后面的章"
        elif climax and chapter_number > climax:
            ending_note = "高潮已经过去：写结果怎样落到具体的人身上，不再重打一遍核心对抗"
        else:
            ending_note = (
                "这不是卷末章：严禁提前兑现卷目标、卷末状态或下一卷桥梁；本章节拍里写明要在这一章做成的那一件除外，那一件就在这一章做成"
            )
        characters = [
            {
                "name": item.get("name", ""), "role": item.get("role", ""),
                "facts": bounded_excerpt(str(item.get("description", "")), 160),
            }
            for item in project.get("characters", [])[:16]
        ]
        varied = "" if final and last_volume else ending_wish(comparison_routes)
        context = f"""{author_block(project, project.get('production_spec', ''), 4000, 900)}
    【全书方向】
    核心主题：{bounded_excerpt(master.get('theme', ''), 260)}
    全书核心冲突：{bounded_excerpt(master.get('central_conflict', ''), 360)}
    【本卷】
    卷名：{volume.get('title', '')}（第 {start}-{end} 章）
    当前章可见的本卷因果背景：{bounded_excerpt(safe_synopsis, 1300)}
    卷目标：{bounded_excerpt(volume.get('goal', ''), 400)}
    主导冲突：{bounded_excerpt(volume.get('conflict', ''), 500)}
    本卷唯一主场域：{bounded_excerpt(volume.get('primary_arena', ''), 220)}
    明确时间跨度：{bounded_excerpt(volume.get('time_span', ''), 160)}
    本卷不可逆变化：{bounded_excerpt(volume.get('irreversible_change', ''), 260)}
    核心人物不可兼得选择：{bounded_excerpt(volume.get('character_choice', ''), 260)}
    卷末状态：{bounded_excerpt(volume.get('ending_state', ''), 400)}
    下一卷触发：{bounded_excerpt(volume.get('bridge_to_next', ''), 300)}
    【时间线与人物登场硬约束】
    {bounded_excerpt(planning_constraints(project), 2400) or '无'}
    【本卷事件材料白名单】
    {json.dumps(volume_event_palette, ensure_ascii=False)}
    本章主要地点、人物、器物和对抗方式必须来自上述本卷材料；前卷专属的地点、物件和事件只能作为一句因果背景，不得再次成为本章主要事件。
    {render_beats(volume, chapter_number)}
    【题材结构】
    {genre_note if genre_note not in effective_job else '已并入下方本章岗位说明'}
    【本卷已经保存的因果链】
    {json.dumps(current_volume_chain, ensure_ascii=False) if current_volume_chain else '本章是本卷开篇，尚无前章路线'}
    必须直接承接最后一条 ending_hook；不得把本卷已经发生的事件重新开场。must_keep 与 must_avoid 各只选本章直接相关的 1-3 条，不得复制整卷清单。
    {varied}
    【本次唯一任务】
    只规划第 {chapter_number} 章，这是本卷第 {position + 1}/{count} 章。
    作者指定章种子：{chapter_seed or '未指定；只按本章岗位设计局部事件'}
    若章种子非空，它高于模型自行选择的事件；必须保留其中的主场景、关键物件与局部结果，不得换成同卷其他转折。
    本章作者禁入词：{json.dumps(chapter_forbidden_terms, ensure_ascii=False) if chapter_forbidden_terms else '无额外章级禁入'}
    本章核心禁入词（可作为 ending_hook，但不得进入标题、目标、冲突或转折）：{json.dumps(chapter_core_forbidden_terms, ensure_ascii=False) if chapter_core_forbidden_terms else '无'}
    本章岗位：{effective_job}
    本章关注的变化：{effective_dimension}。goal 应由具体人物和事件承载，避免空泛重复。
    本章岗位禁令：{effective_prohibition}
    岗位与状态维度只是内部导演指令，title、goal、conflict、turning_point、ending_hook 中不得复述“形成两难、可选方案集合、主动放弃退路、外部社会后果、关系裂痕、信誉受损”等节拍术语；必须写成点名人物围绕本书题材中的具体对象采取了什么行动，章末实际改变了什么。
    本章承载转折：{assigned_turn or '本章不兑现卷级关键转折，只完成岗位规定的局部状态变化'}
    如果“本章承载转折”给出了具体事件，title、goal、conflict 或 turning_point 中必须直接保留该事件至少两个具体对象或动作（如地名、人物、器物或行动），不得换回前卷已经用过的事件。
    {ending_note}
    【前面各卷已经发生（只能承接后果；不得再发现、再揭穿或再争一次，也不得把当时的地点和物件搬回来当主要事件）】
    {told_before(project, volume, 2600) or '这是第一卷，前面没有内容。'}
    {standing(project, end + 1, volume_text(volume))}
    【可用人物】
    {json.dumps(characters, ensure_ascii=False)}
    以上是当前可用人物，facts 里的身份、伤残、识字与否和数字不得改写。临时配角应符合本书题材和时代；未列出的原作或历史实名人物不得擅自加入或改写身份。
    【全书硬规则】
    {bounded_excerpt(project.get('book_rules', ''), 1600)}"""
        context = _director_historicalize_context(project, context)
        name_terms = character_name_bigrams(project)

        forbidden = guarded_outcomes(volume, chapter_number, name_terms)
        base_messages = [
            {"role": "system", "content": DIRECTOR_CHAPTER_ROUTE_PROMPT},
            {"role": "user", "content": context},
        ]
        last_error: Exception | None = None
        previous_candidate: dict[str, Any] | None = None
        best_candidate: dict[str, Any] | None = None
        best_issue = ""
        best_score = float("inf")

        # The beat sheet already settled what happens in this chapter, so a route
        # that follows it is worth keeping even when a wording check still objects.
        own_beat = own_beat_text(volume, chapter_number)
        has_beat = bool(str(beat.get("event", "")).strip())
        # Written in one breath, a route put a second half of the token into the officer's hand
        # and a scar on the wrong man: whoever lays out a chapter plays it through first.
        thinks = has_beat and reasons_first(project.get("settings", {}), PLAN)

        # A malformed response is a structural failure.  A complete route rejected
        # by a quality gate is recoverable: ask the model to alter the event/state,
        # retain the most distinct candidate, and never discard earlier checkpoints.
        for attempt in range(6):
            messages = [dict(message) for message in base_messages]
            if last_error is not None:
                issue_detail = planning_exception_detail(last_error)
                future_turn_leak = "提前占用第" in issue_detail
                structural_duplicate_issue = any(
                    marker in issue_detail
                    for marker in (
                        "标题重复", "标题高度相似", "标题高度近似", "核心意象",
                        "目标高度相似", "目标高度重复", "目标重复",
                        "核心冲突高度重复", "关键转折高度重复", "章末变化高度重复",
                    )
                )
                model_issue_detail = (
                    "上一候选提前使用了只允许在后续章节出现的保留转折。"
                    "必须废弃该候选的关键物件、发现、行动手段和结论"
                    if future_turn_leak
                    else issue_detail
                )
                repair = (
                    f"第 {attempt} 次候选未通过检查：{model_issue_detail}。"
                    "请重新设计本章的具体事件和状态变化，不要只替换同义词。"
                    f"必须服从本章岗位“{effective_job}”与唯一状态维度"
                    f"“{effective_dimension}”，并避开已经保存路线的目标、"
                    "转折和结果。只返回完整闭合 JSON。"
                ) if not has_beat else (
                    f"第 {attempt} 次候选未通过检查：{issue_detail}。"
                    f"本章的事件不变，仍是：{beat['event']}"
                    "只改出问题的地方：写清本章自己走到哪一步，属于其他章的结果不要写进来，"
                    "也不要重复前面路线的目标和转折。只返回完整闭合 JSON。"
                )
                if "时代语言质量问题" in issue_detail:
                    repair += (
                        "\n上轮含有不合时代的词。请直接改用本书时代的称谓、器物、文书、"
                        "度量和实物后果的说法；不要复述被拒候选，也不要解释你避开了哪些词。"
                    )
                if "核心意象" in issue_detail:
                    repair += (
                        "\n上轮标题沿用了本卷已经高频出现的核心名词。只改标题："
                        "改用本章新出现的具体人物动作、实物后果或地点作为意象；"
                        "标题不得再包含检查信息中点名的高频词。正文事件仍须承接前章。"
                    )
                if future_turn_leak and not has_beat:
                    repair += (
                        "\n不要猜测、复述或改写被保留的后续发现。本章只能从当前权限、"
                        "眼前阻力或尚未解决的危机中选一个较早的局部变化；turning_point "
                        "必须更换人物行动、对象和结果三者。"
                    )
                duplicate_match = re.search(
                    r"第\s*(\d+)\s*与第\s*(\d+)\s*条章节(?:目标|核心冲突|关键转折|章末变化)高度重复",
                    issue_detail,
                )
                if duplicate_match and not has_beat:
                    earlier_index = int(duplicate_match.group(1)) - 1
                    if 0 <= earlier_index < len(comparison_routes):
                        conflicting_route = comparison_routes[earlier_index]
                        repair += (
                            "\n与本候选冲突的既有路线如下。新候选必须更换事件对象、行动方式与"
                            "章末状态，不能沿用同一类行动：\n"
                            + json.dumps(
                                {
                                    "number": conflicting_route.get("number"),
                                    "title": conflicting_route.get("title", ""),
                                    "goal": conflicting_route.get("goal", ""),
                                    "conflict": conflicting_route.get("conflict", ""),
                                    "turning_point": conflicting_route.get("turning_point", ""),
                                },
                                ensure_ascii=False,
                            )
                        )
                if (
                    previous_candidate
                    and "时代语言质量问题" not in issue_detail
                    and not future_turn_leak
                    and not structural_duplicate_issue
                ):
                    repair += (
                        "\n被拒候选如下，只用于识别问题，不得复述：\n"
                        + json.dumps(previous_candidate, ensure_ascii=False)
                    )
                messages.append({"role": "user", "content": repair})
            wanted = {
                "temperature": min(0.86, 0.46 + attempt * 0.08), "max_tokens": max(2400, 850 + attempt * 40), "timeout_seconds": 210,
            }
            try:
                if thinks:
                    result, _notes = await structured_completion(
                        project.get("settings", {}), messages, workload="reasoning", think=PLAN, **wanted
                    )
                else:
                    result = parse_json_response(await chat_once(
                        settings_for_workload(project.get("settings", {}), "reasoning"), messages, json_mode=True, **wanted
                    ))
                candidate = validate_director_route_structure(result, chapter_number)
                candidate["story_date"] = str(beat.get("date", "") or candidate.get("story_date", ""))
                if beat.get("reader_learns"):
                    candidate["reader_learns"] = str(beat["reader_learns"])
                previous_candidate = candidate
            except Exception as exc:
                last_error = exc
                previous_candidate = None
                continue

            try:
                validate_author_limits(project, volume, candidate, name_terms)
                validate_route_batch(
                    {"chapters": [candidate]},
                    [chapter_number],
                    comparison_routes,
                    forbidden,
                    ignore_terms=name_terms,
                )
                if not chapter_seed:
                    if narrative_profile(project) == "legacy":
                        validate_director_route_role(candidate, position, count)
                    validate_director_penultimate_bridge(
                        candidate, volume, position, count
                    )
                validate_director_route_language(project, candidate, volume)
                if final and last_volume and has_beat:
                    check_last_chapter(candidate, names_of(lead_of(project)), str(beat.get("event", "")), others(project))
                if varied and has_beat and not attempt and ends_on_words(candidate):
                    raise ValueError("前两章都收在一句话上，这一章又收在一句话上：只改 ending_hook，换成主角做的一件事或者眼前一样东西的变化")
                if not chapter_seed:
                    validate_director_assigned_turn(candidate, assigned_turn, name_terms)
                    validate_director_future_turns(candidate, future_turns, name_terms, own_beat)
                if not chapter_seed:
                    validate_director_volume_domain(
                        project,
                        int(volume.get("number", 0) or 0),
                        candidate,
                    )
                if not chapter_seed and (told := beat_repeats_earlier(
                    f"{candidate['goal']}{candidate['turning_point']}", previous_volumes
                )):
                    raise ValueError(
                        "重复前卷事件：前面已经发生过“" + bounded_excerpt(told, 90) + "”，本章只能写它带来的新后果"
                    )
                warnings = []
                if attempt:
                    warnings.append(
                        f"章节路线第 {attempt + 1} 轮定向修复后通过质量门"
                    )
                return candidate, warnings
            except Exception as exc:
                last_error = exc
                issue = planning_exception_detail(exc)
                penalty = 0.0
                if "时代语言" in issue:
                    penalty += 0.75
                if "提前兑现" in issue:
                    penalty += 0.65
                if "岗位高度重复" in issue:
                    penalty += 0.55
                if breaks_author_limit(issue):
                    penalty += 5
                penalty -= 0.5 * beat_share(candidate, beat)
                score = _route_similarity_score(candidate, comparison_routes) + penalty
                if score < best_score:
                    best_candidate = deepcopy(candidate)
                    best_issue = issue
                    best_score = score
                if has_beat and attempt + 1 >= BEAT_ROUTE_ROUNDS and not breaks_author_limit(best_issue):
                    break

        if best_candidate is not None:
            if breaks_author_limit(best_issue) or not has_beat and any(
                marker in best_issue
                for marker in (
                    "标题重复", "标题高度相似", "目标高度相似", "目标高度重复", "目标重复",
                    "标题高度近似", "核心冲突高度重复", "关键转折高度重复", "章末变化高度重复",
                    "提前兑现", "岗位高度重复",
                    "导演节拍术语", "核心意象", "未承载指定卷级转折",
                    "提前占用第", "时代语言质量问题",
                    "时代身份质量问题", "制度可信度问题", "章节岗位提前升级",
                    "章末变化是预告", "卷末部署过度", "卷末桥梁冲突",
                    "偏离本卷事件材料", "单章主场域过多",
                )
            ):
                candidate_summary = (
                    f"；差异度最高的被拒候选：标题《{bounded_excerpt(str(best_candidate.get('title', '')), 60)}》；"
                    f"目标：{bounded_excerpt(str(best_candidate.get('goal', '')), 180)}；"
                    f"冲突：{bounded_excerpt(str(best_candidate.get('conflict', '')), 180)}；"
                    f"转折：{bounded_excerpt(str(best_candidate.get('turning_point', '')), 160)}"
                )
                raise ValueError(
                    "章节路线连续六轮仍存在不可接受的结构重复："
                    + best_issue
                    + candidate_summary
                )
            warning = (
                f"第 {chapter_number} 章路线按节拍表保留，仍有一处提醒：{bounded_excerpt(best_issue, 160)}"
                if has_beat else
                "章节路线经过 6 轮定向修复仍有软质量风险，系统已选择差异度最高的"
                f"完整候选并记录规划质量债务：{best_issue}"
            )
            best_candidate["quality_warnings"] = [best_issue]
            return best_candidate, [warning]
        if last_error is not None:
            raise last_error
        raise ValueError("章节路线生成未返回任何可检查结果")


    def _director_full_outline(volumes: list[dict[str, Any]]) -> str:
        sections = []
        for index, volume in enumerate(volumes, start=1):
            turns = "；".join(str(item) for item in volume.get("turning_points", []) if str(item).strip())
            sections.append(
                f"第{index}卷《{volume.get('title', '')}》\n"
                f"阶段目标：{volume.get('goal', '')}\n"
                f"主导冲突：{volume.get('conflict', '')}\n"
                f"剧情展开：{volume.get('synopsis', '')}\n"
                f"关键转折：{turns}\n"
                f"卷末状态：{volume.get('ending_state', '')}\n"
                f"后续触发：{volume.get('bridge_to_next', '')}"
            )
        return "\n\n".join(sections)


    def _incubator_context(
        project: dict[str, Any], seed: str, preferences: str,
        story_mode: str, target: int,
    ) -> str:
        return f"""【作者的原始灵感】
    {bounded_excerpt(seed, 8000)}
    【作者补充偏好与禁区】
    {bounded_excerpt(preferences, 6000) or '没有额外要求，由总导演提供两种不同但可持续的方向。'}
    【作品形态与计划长度】
    {'短篇/中短篇' if story_mode == 'short' else '长篇/连载'}；约 {target} 章
    【当前作品里可以继承的内容】
    题材：{project.get('genre', '')}
    长期作者意图：{bounded_excerpt(project.get('author_intent', ''), 2500)}
    硬规则：{bounded_excerpt(project.get('book_rules', ''), 3500)}
    已有文风方向：{bounded_excerpt(project.get('style', {}).get('profile', ''), 1500)}

    作者只要求把灵感发展成可选择、可编辑、可继续做全书规划的开书方案。
    不要把当前作品的旧剧情和人物强行带入，除非作者在灵感或偏好中明确要求继承。"""


    async def _generate_incubator_core(
        project: dict[str, Any], seed: str, preferences: str,
        story_mode: str, target: int,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        context = _incubator_context(project, seed, preferences, story_mode, target)
        result, warnings = await structured_completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": INCUBATOR_PROMPT},
                {"role": "user", "content": context},
            ],
            temperature=0.64,
            max_tokens=3600,
            timeout_seconds=420,
            validate=lambda payload: validate_incubator_core_result(
                payload,
                target_chapters=target,
                story_mode=story_mode,
            ),
            token_ceiling=max(
                3900,
                min(
                    4800,
                    int(project.get("settings", {}).get("context_budget", 24000)) - 1800,
                ),
            ),
        )
        return [deepcopy(item) for item in result["options"]], list(warnings)


    async def _complete_incubator_option(
        project: dict[str, Any], raw_option: dict[str, Any], *, index: int,
        seed: str, preferences: str, target: int,
    ) -> tuple[dict[str, Any], list[str]]:
        option = deepcopy(raw_option)
        option["target_chapters"] = target
        asset_context = f"""【已经确定的候选方向；不得改写】
    {json.dumps(option, ensure_ascii=False)}
    {author_block(project, seed, 6000, 2600)}
    【作者偏好与禁区】
    {bounded_excerpt(preferences, 3500) or '没有额外补充。'}

    这是第 {index}/2 套候选方向。只补充这套方向的人物和世界资产。"""

        def validate_assets(payload: dict[str, Any]) -> None:
            validate_incubator_assets(payload)
            validate_asset_authority(payload, project)

        assets, warnings = await structured_completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": INCUBATOR_ASSETS_PROMPT},
                {"role": "user", "content": asset_context},
            ],
            temperature=0.52,
            max_tokens=3000,
            timeout_seconds=360,
            validate=validate_assets,
            token_ceiling=3600,
        )
        option["characters"] = assets["characters"]
        option["world_entries"] = assets["world_entries"]
        return option, [f"第 {index} 套资产：{warning}" for warning in warnings]

    return DirectorPlanningService(
        seed_brief=opening.seed_brief,
        author_facts=opening.author_facts,
        seed_cast=opening.seed_cast,
        character_card=opening.character_card,
        first_knowledge=director_first_knowledge,
        seed_world=opening.seed_world,
        affair=director_affair,
        master_bible=director_master_bible,
        master_contract=director_master_contract,
        master_volume_core=director_master_volume_core,
        master_volume_details=director_master_volume_details,
        volume_beats=director_volume_beats,
        plan_chapter_route=director_plan_chapter_route,
        read_routes=director_read_routes,
        scales=director_scales,
        card_answers=director_card_answers,
        voices=director_voices,
        old_days=director_old_days,
        learned=director_learned,
        real_facts=director_real_facts,
        agree_volumes=director_agree_volumes,
        question_plan=director_question_plan,
        full_outline=_director_full_outline,
        generate_incubator_core=_generate_incubator_core,
        complete_incubator_option=_complete_incubator_option,
    )
