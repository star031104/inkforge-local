"""Opening steps of the director: brief, author facts, cast, cards, world.

The author's text goes into every step as the highest authority, and what the
author wrote about a person or a rule is copied into the card or the world
book instead of being described again by the model.
"""
from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from app.core.text import bounded_excerpt
from app.llm.json_schemas import object_schema
from app.llm.providers import is_local_endpoint
from app.llm.structured_output import PLAN
from app.planning.author_facts import (
    author_units,
    card_from_author,
    drop_conflicts,
    drop_dated_events,
    fact_lines,
    fallback_author_facts,
    lead_lines,
    merge_author_text,
    normalize_author_facts,
    numbered_units,
    opening_day,
    person_for,
    person_lines,
    required_people,
    rule_entries,
    seed_excerpt,
    validate_author_facts,
    worth_sorting,
)
from app.planning.limits import limit_rules
from app.planning.prompts import (
    DIRECTOR_AUTHOR_FACTS_PROMPT,
    DIRECTOR_CAST_PROMPT,
    DIRECTOR_CHARACTER_CARD_PROMPT,
    DIRECTOR_SEED_BRIEF_PROMPT,
    DIRECTOR_WORLD_PROMPT,
)
from app.planning.rule_breaks import known_to_few, told_to_all
from app.planning.validation import (
    validate_asset_authority,
    validate_director_cast,
    validate_director_character_card,
    validate_director_seed_brief,
    validate_director_world,
)
from app.storage.schema.planning import normalize_reader_anchors
from app.story.clock import shifted_notes
from app.story.core_facts import render_core_facts
from app.story.memory import lexical_similarity
from app.story.scales import TITLE as SCALES_TITLE, render_scales
from app.story.told_since import told_note

# People beyond this get a plain card made of the author's sentences.
DETAILED_CARDS = 10
MAX_CAST = 16
# Settings that are always shown to every step; the rest wait for a keyword.
CONSTANT_WORLD_CHARS = 1800
MODEL_REPLY_ERRORS = (ValueError, KeyError, TypeError)

_NUMBERS = {"type": "array", "items": {"type": "integer"}}
_WORDS = {"type": "array", "items": {"type": "string"}}
_TEXT = {"type": "string"}
AUTHOR_FACTS_SCHEMA = object_schema({
    "people": {"type": "array", "items": object_schema(
        {"name": _TEXT, "aliases": _WORDS, "on_stage": {"type": "boolean"}, "ids": _NUMBERS, "hidden_ids": _NUMBERS},
        ["name", "ids"],
    )},
    "rules": {"type": "array", "items": object_schema(
        {"title": _TEXT, "category": _TEXT, "keys": _WORDS, "ids": _NUMBERS}, ["title", "ids"],
    )},
    "limits": {"type": "array", "items": object_schema({"who": _TEXT, "cannot": _TEXT, "ids": _NUMBERS})},
    "mysteries": {"type": "array", "items": object_schema({"question": _TEXT, "ids": _NUMBERS})},
    "dates": {"type": "array", "items": object_schema({"date": _TEXT, "event": _TEXT, "ids": _NUMBERS})},
})


@dataclass(frozen=True)
class OpeningSteps:
    seed_brief: Callable[..., Any]
    author_facts: Callable[..., Any]
    seed_cast: Callable[..., Any]
    character_card: Callable[..., Any]
    seed_world: Callable[..., Any]


def seed_limit(project: dict[str, Any], cloud: int, local: int) -> int:
    """Characters of the author's text a step may carry; local models get less."""
    return local if is_local_endpoint(project.get("settings", {})) else cloud


def author_block(project: dict[str, Any], seed: Any, cloud: int = 8000, local: int = 2600, *, number: int = 0) -> str:
    """What the author wrote, and what follows from it; ``number`` is the chapter it is for, 0 where the whole book is planned."""
    text = seed_excerpt(seed, seed_limit(project, cloud, local))
    if not text:
        return ""
    # Models know the old hours by heart and still count them wrong.
    sums = shifted_notes(text)
    facts, scales = render_core_facts(project, number), render_scales(project, days=True)
    told = told_note(project, number, text, "原文") if number else ""
    return (
        "【作者原文（最高依据；与下面任何摘要不一致时，以这里为准）】\n" + text
        + (f"\n{told}" if told else "")
        + (f"\n（时刻换算，已经算好，直接照用：{'；'.join(sums)}）" if sums else "")
        + (f"\n【不能写反的底】\n{facts}" if facts else "")
        + (f"\n【{SCALES_TITLE}】\n{scales}" if scales else "")
    )


def align_cast(characters: list[dict[str, Any]], facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Use the author's names, one entry per person, the lead first."""
    aligned: list[dict[str, Any]] = []
    taken: set[str] = set()
    for item in characters:
        person = person_for(facts, str(item.get("name", "")))
        name = person["name"] if person else str(item.get("name", "")).strip()
        if name in taken:
            continue
        taken.add(name)
        aligned.append({**item, "name": name})
    people = facts.get("people", [])
    lead_text = "".join(lead_lines(facts))
    if people and lead_text and people[0]["name"] in lead_text:
        lead = next((item for item in aligned if item["name"] == people[0]["name"]), None)
        if lead is not None:
            aligned.remove(lead)
            aligned.insert(0, lead)
    return aligned


def missing_people(characters: list[dict[str, Any]], facts: dict[str, Any]) -> list[dict[str, Any]]:
    names = {str(item.get("name", "")) for item in characters}
    return [item for item in required_people(facts) if not names & {item["name"], *item["aliases"]}]


def author_member(facts: dict[str, Any], person: dict[str, Any]) -> dict[str, Any]:
    """Cast entry for a person the model left out, in the author's words."""
    public, _hidden = person_lines(facts, person)
    text = "".join(public)
    return {
        "name": person["name"], "role": re.split(r"[，。；]", text)[0][:30] or "作者设定的人物",
        "narrative_function": "作者设定中写明的人物", "relationship_seed": "见作者原文",
        "core_conflict": "见作者原文",
    }


def merge_world_entries(
    author: list[dict[str, Any]], model: list[Any], known: str = ""
) -> list[dict[str, Any]]:
    """The author's settings first, then model entries on other subjects.

    ``known`` is the author's whole text: a figure it contains is never a new one.
    """
    merged: list[dict[str, Any]] = []
    used = 0
    for entry in author:
        used += len(entry["content"])
        merged.append({**entry, "constant": used <= CONSTANT_WORLD_CHARS})
    text = "".join(entry["content"] for entry in author)
    for entry in model:
        if not isinstance(entry, dict) or not str(entry.get("content", "")).strip():
            continue
        title, content = str(entry.get("title", "")).strip(), str(entry["content"]).strip()
        if any(title == item["title"] or lexical_similarity(content, item["content"]) >= 0.35 for item in merged):
            continue
        if author:
            # A supplement may fill gaps; it may not bring in other figures.
            content = drop_conflicts(content, text, known)
        if content:
            merged.append({**entry, "title": title, "content": content})
    return merged


def merge_book_rules(preferences: Any, model_rules: Any, limit: int = 2400, *, for_good: Iterable[str] = ()) -> str:
    """The author's requirements word for word, then what he has fixed ``for_good``, then model rules that add one."""
    author = [
        re.sub(r"^\s*(?:[-*•·]|\d{1,3}[.、)）]|[（(]\d{1,3}[）)])\s*", "", line).strip()
        for line in str(preferences or "").splitlines()
    ] + list(for_good)
    rules: list[str] = []
    size = 0
    for line in author:
        if line and size + len(line) <= limit:
            rules.append(line)
            size += len(line)
    written = list(rules)
    for rule in model_rules if isinstance(model_rules, list) else []:
        text = str(rule).strip()
        if not text or size + len(text) > limit + 600:
            continue
        if any(lexical_similarity(text, line) >= 0.2 for line in written):
            continue
        rules.append(text)
        size += len(text)
    return "\n".join(rules)


def with_author_words(option: dict[str, Any], facts: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """One of the two opening proposals, with what the author wrote put in word for word."""
    known = str(config.get("seed", "")).strip()
    cards = []
    for item in align_cast([card for card in option.get("characters", []) if isinstance(card, dict)], facts):
        person = person_for(facts, item["name"])
        public, hidden = person_lines(facts, person)
        if person:
            item["aliases"] = list(dict.fromkeys([*person["aliases"], *(item.get("aliases") or [])]))[:6]
            item["description"] = merge_author_text(public, item.get("description"), 460, known)
            item["secrets"] = merge_author_text(hidden, item.get("secrets"), 360, known)
        cards.append(item)
    cards += [card_from_author(facts, person) for person in missing_people(cards, facts)]
    return {
        **option,
        "characters": cards[:MAX_CAST],
        "world_entries": merge_world_entries(rule_entries(facts), option.get("world_entries", []), known),
        "book_rules": merge_book_rules(config.get("preferences", ""), option.get("book_rules", []), for_good=limit_rules(facts)).splitlines(),
        "production_spec": known,
        "fixed_dates": fixed_dates(facts),
        "plot_threads": mystery_threads(facts, lambda: str(uuid.uuid4())),
    }


def _left_open(facts: dict[str, Any]) -> str:
    """The author's open questions, for a step that must not answer them."""
    questions = "\n".join(f"- {item['question']}" for item in facts.get("mysteries", []))
    return f"\n【作者留着没有说的（后面有一步专门想答案，这里不写答案）】\n{questions}" if questions else ""


def create_opening_steps(structured_completion: Callable[..., Any]) -> OpeningSteps:
    async def director_seed_brief(
        project: dict[str, Any], config: dict[str, Any], facts: dict[str, Any]
    ) -> tuple[dict[str, Any], list[str]]:
        """The first page of the book; whom the author does not name it leaves open.

        Written in one breath it named the culprit, the man behind him and a
        penalty nobody had heard of, and cards, bible and ending took them over.
        """
        target_chapters = max(3, int(config.get("target_chapters", 30) or 30))
        story_mode = "short" if config.get("story_mode") == "short" else "long"
        spine_hint = (
            "这是3-5章短篇：story_spine可压缩到约140-300字，但必须明确写出开篇、发展、"
            "关键转折/高潮和结局四个因果节点；多个节点可以落在同一章。"
            if story_mode == "short" and target_chapters <= 5
            else "story_spine必须覆盖开篇、发展、关键转折、高潮和结局，不能只写开篇阶段。"
        )
        context = f"""【作者核心灵感】
{seed_excerpt(config.get('seed', ''), 8000)}
【必须保留与禁区】
{bounded_excerpt(config.get('preferences', ''), 6000) or '没有额外补充。'}
【作品形态】
{'短篇/中短篇' if config.get('story_mode') == 'short' else '长篇/连载'}；计划约 {config.get('target_chapters', 30)} 章
【故事骨架长度提示】
{spine_hint}{_left_open(facts)}

这是自动导演的第一检查点。这里只建立一套因果清楚、可继续扩写的故事骨架；详细分卷、逐章路线、人物卡和世界书会由后续独立步骤完成。"""
        return await structured_completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIRECTOR_SEED_BRIEF_PROMPT},
                {"role": "user", "content": context},
            ],
            temperature=0.58,
            max_tokens=3000,
            timeout_seconds=300,
            validate=lambda payload: validate_director_seed_brief(
                payload, target_chapters=target_chapters, story_mode=story_mode,
            ),
            token_ceiling=4200,
            think=PLAN,
        )

    async def director_author_facts(
        project: dict[str, Any], config: dict[str, Any]
    ) -> tuple[dict[str, Any], list[str]]:
        """Sort the author's sentences; the headings decide when the model fails."""
        units = author_units(config.get("seed", ""))
        if not worth_sorting(units):
            return fallback_author_facts(units), []
        try:
            result, warnings = await structured_completion(
                project.get("settings", {}),
                [
                    {"role": "system", "content": DIRECTOR_AUTHOR_FACTS_PROMPT},
                    {"role": "user", "content": "【按句编号的作者设定】\n" + numbered_units(units)},
                ],
                temperature=0.1,
                max_tokens=2200,
                timeout_seconds=240,
                validate=validate_author_facts(units),
                token_ceiling=4400,
                schema=AUTHOR_FACTS_SCHEMA,
            )
        except MODEL_REPLY_ERRORS as exc:
            return fallback_author_facts(units), [f"作者设定归类失败，已按原文标题归类：{str(exc)[:120]}"]
        return normalize_author_facts(result, units), warnings

    def brief_context(
        project: dict[str, Any], brief: dict[str, Any], config: dict[str, Any]
    ) -> str:
        return f"""{author_block(project, config.get('seed', ''))}
【已确认故事骨架】
书名：{brief.get('title', '')}
题材：{brief.get('genre', '')}
核心构想：{brief.get('premise', '')}
贯穿冲突：{brief.get('central_conflict', '')}
故事发动机：{brief.get('story_engine', '')}
故事主脊：{brief.get('story_spine', '')}
开篇钩子：{brief.get('opening_hook', '')}
前期故事弧：{brief.get('first_arc', '')}
硬规则：{json.dumps(brief.get('book_rules', []), ensure_ascii=False)}
【作者禁区】
{bounded_excerpt(config.get('preferences', ''), 3000) or '没有额外补充。'}"""

    async def director_seed_cast(
        project: dict[str, Any], config: dict[str, Any], brief: dict[str, Any], facts: dict[str, Any]
    ) -> tuple[dict[str, Any], list[str]]:
        wanted = required_people(facts)[:MAX_CAST]
        context = brief_context(project, brief, config)
        if wanted:
            context += "\n【必须收入名单的人物】\n" + "\n".join(
                f"- {person['name']}：{''.join(person_lines(facts, person)[0])[:160]}" for person in wanted
            )
        maximum = min(MAX_CAST, max(5, len(wanted) + 2))
        budget = 700 + 190 * max(5, len(wanted))
        messages = [
            {"role": "system", "content": DIRECTOR_CAST_PROMPT},
            {"role": "user", "content": context},
        ]

        async def ask(call_messages: list[dict[str, str]]) -> tuple[list[dict[str, Any]], list[str]]:
            result, warnings = await structured_completion(
                project.get("settings", {}),
                call_messages,
                temperature=0.55,
                max_tokens=budget,
                timeout_seconds=240,
                validate=lambda payload: validate_director_cast(payload, maximum=maximum),
                token_ceiling=budget * 2,
            )
            return align_cast(result["characters"], facts), list(warnings)

        characters, warnings = await ask(messages)
        missing = missing_people(characters, facts)[: max(0, MAX_CAST - len(characters))]
        if missing:
            characters += [author_member(facts, person) for person in missing]
            warnings.append("人物名单漏了作者写明的人物，已按原文补上：" + "、".join(item["name"] for item in missing))
        return {"characters": characters[:MAX_CAST]}, warnings

    async def director_character_card(
        project: dict[str, Any],
        config: dict[str, Any],
        brief: dict[str, Any],
        cast: list[dict[str, Any]],
        target: dict[str, Any],
        facts: dict[str, Any],
    ) -> tuple[dict[str, Any], list[str]]:
        name = str(target.get("name", "")).strip()
        person = person_for(facts, name)
        position = next((index for index, item in enumerate(cast) if item.get("name") == name), 0)
        if person and position >= DETAILED_CARDS:
            return card_from_author(facts, person, str(target.get("role", ""))), []
        public, hidden = person_lines(facts, person)
        if position == 0 and not public:
            public = lead_lines(facts)
        compact_cast = [
            {
                key: item.get(key, "")
                for key in ("name", "role", "narrative_function", "relationship_seed", "core_conflict")
            }
            for item in cast
        ]
        written = ""
        if public or hidden:
            written = "\n【作者写定的此人（原话，不得改动）】\n" + "".join(public)
            if hidden:
                written += "\n【作者写定、开篇时旁人还不知道的】\n" + "".join(hidden)
        context = f"""{brief_context(project, brief, config)}
【全部主要人物名单】
{json.dumps(compact_cast, ensure_ascii=False)}
【本次只写此人】
{json.dumps(target, ensure_ascii=False)}{written}

姓名和身份必须服从指定项。本次只返回这一张人物卡。"""

        def validate_card(payload: dict[str, Any]) -> None:
            validate_director_character_card(payload)
            validate_asset_authority(payload, project)

        result, warnings = await structured_completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIRECTOR_CHARACTER_CARD_PROMPT},
                {"role": "user", "content": context},
            ],
            temperature=0.58,
            max_tokens=1700,
            timeout_seconds=240,
            validate=validate_card,
            token_ceiling=2400,
        )
        # 姓名与功能由已验证的名单锁定，避免模型在扩写卡片时悄悄改名。
        result["name"] = name or str(result.get("name", "")).strip()
        result["role"] = str(target.get("role", result.get("role", ""))).strip()
        result.setdefault("aliases", [])
        result.setdefault("dialogue_examples", [])
        for key in ("description", "state", "relationships"):
            result[key] = drop_dated_events(result.get(key), "".join(public + hidden)) or result.get(key, "")
        if person:
            result["aliases"] = list(dict.fromkeys([*person["aliases"], *result["aliases"]]))[:6]
        if public or hidden:
            known = str(config.get("seed", ""))
            result["description"] = merge_author_text(public, result.get("description"), 460, known)
            result["secrets"] = merge_author_text(hidden, result.get("secrets"), 360, known)
            for key in ("appearance", "personality", "state", "knowledge"):
                result[key] = drop_conflicts(result.get(key), "".join(public + hidden), known)
        return result, warnings

    async def director_seed_world(
        project: dict[str, Any],
        config: dict[str, Any],
        brief: dict[str, Any],
        cast: list[dict[str, Any]],
        facts: dict[str, Any],
    ) -> tuple[dict[str, Any], list[str]]:
        compact_cast = [
            {"name": item.get("name", ""), "role": item.get("role", "")}
            for item in cast
        ]
        written = rule_entries(facts)
        settled = (
            "\n【作者已经写定的设定（会原样存入世界书）】\n"
            + "\n".join(f"- {entry['title']}：{entry['content']}" for entry in written)
            + "\n请只补充1-4条开篇一定会用到、而上面没有写到的设定；确实没有缺的，可以只写1条。"
            if written else ""
        )
        secret = "".join(f"\n- {rule.text}" for rule in known_to_few(written))
        if secret:
            settled += f"\n【其中只有这几个人知道的】{secret}\n补的条目写外面的人看得见、说得出的样子；这几件事的实情，不写成人人看得见的规矩。"
        context = f"""{brief_context(project, brief, config)}
【主要人物】
{json.dumps(compact_cast, ensure_ascii=False)}{settled}

本次只返回开篇必须保持一致的世界书条目。"""
        minimum = 1 if written else 3
        messages = [{"role": "system", "content": DIRECTOR_WORLD_PROMPT}, {"role": "user", "content": context}]

        def validate_world(payload: dict[str, Any]) -> None:
            validate_director_world(payload, minimum=minimum)
            validate_asset_authority(payload, project)

        async def ask(given: list[dict[str, str]]) -> tuple[dict[str, Any], list[str]]:
            return await structured_completion(
                project.get("settings", {}), given, temperature=0.52, max_tokens=1800, timeout_seconds=240, validate=validate_world, token_ceiling=2600,
            )

        try:
            result, warnings = await ask(messages)
        except MODEL_REPLY_ERRORS as exc:
            if not written:
                raise
            result, warnings = {"world_entries": []}, [f"世界书补充失败，先只用作者写定的设定：{str(exc)[:120]}"]
        if told := await told_to_all(project, written, result["world_entries"], structured_completion):
            listed = "\n".join(f"- {line}" for line in told[:6])
            try:
                result, more = await ask([
                    *messages, {"role": "assistant", "content": json.dumps(result, ensure_ascii=False)},
                    {"role": "user", "content": f"补的条目把只有几个人知道的事写成了人人看得见的：\n{listed}\n"
                     "这几条重写：只写外面的人看得见、说得出的样子，那件事一个字也不提。别的条照旧，整份重新写出来，格式不变。"},
                ])
                warnings = [*warnings, *more, f"补的设定里有 {len(told)} 处把作者写明只有几个人知道的事摆到了明处，已经重写：{told[0][:90]}"]
            except MODEL_REPLY_ERRORS:
                warnings = [*warnings, f"请留意：补的设定把作者写明只有几个人知道的事摆到了明处：{told[0][:120]}"]
        return {"world_entries": merge_world_entries(written, result["world_entries"], str(config.get("seed", "")))}, list(warnings)

    return OpeningSteps(
        seed_brief=director_seed_brief,
        author_facts=director_author_facts,
        seed_cast=director_seed_cast,
        character_card=director_character_card,
        seed_world=director_seed_world,
    )


def author_anchors(value: Any, project: dict[str, Any]) -> list[dict[str, Any]]:
    """Reader anchors whose words the author used; other words may never reach the prose."""
    anchors = normalize_reader_anchors(value)
    text = str(project.get("production_spec", ""))
    if len(text) < 200:
        return anchors
    kept = [{**item, "words": [word for word in item["words"] if word in text]} for item in anchors]
    return [item for item in kept if item["words"]]


def fixed_dates(facts: dict[str, Any]) -> list[dict[str, str]]:
    return [{"date": item["date"], "event": item["event"]} for item in facts.get("dates", [])]


def with_opening_day(project: dict[str, Any]) -> dict[str, Any]:
    """The project with the day its author lets it begin among the days that are fixed; the same object when nothing is missing."""
    planning = project.get("planning", {})
    fixed = [item for item in planning.get("fixed_dates") or [] if isinstance(item, dict) and item.get("date")]
    if not fixed or not (found := opening_day(author_units(project.get("production_spec")), fixed)):
        return project
    return {**project, "planning": {**planning, "fixed_dates": [{"date": found["date"], "event": found["event"]}, *fixed]}}


def mystery_threads(facts: dict[str, Any], make_id: Callable[[], str]) -> list[dict[str, Any]]:
    """The author's open questions as plot threads that exist before chapter 1."""
    names = [item["name"] for item in facts.get("people", [])]
    threads = []
    for item in facts.get("mysteries", []):
        text = "".join(fact_lines(facts, item["ids"]))
        threads.append({
            "id": make_id(), "title": item["question"], "status": "open", "type": "mystery", "tier": "main",
            "setup": "作者在开书设定里留下的谜团", "latest": "", "expected_payoff": item["question"],
            "payoff_condition": "正文用具体场面给出答案", "payoff": "", "target_window": "slow",
            "stakeholders": [name for name in names if name in text][:6], "knowledge_holders": [],
            "created_chapter_number": 0, "last_advanced_chapter": 0, "source": "author",
        })
    return threads
