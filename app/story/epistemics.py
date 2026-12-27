"""Author / reader / character knowledge boundaries rendered for one chapter."""
from __future__ import annotations

import re
from typing import Any

from app.story.cast import names_of
from app.story.memory import lexical_similarity, nearness

LIMITED_POV = {"first", "third_limited"}
_HIDING = re.compile(r"隐瞒|瞒着|瞒住|没有告诉|未告诉|没告诉|不知|未察觉|没有察觉|不敢告诉")
# The extraction books what somebody says of where he comes from as 谁对谁说：……
_SAID = re.compile(r"(?:当面|亲口|又|也)?[对向跟和同](?P<to>[^，。；：:“”]{1,16}?)(?:说过|说|讲|称|承认)[：:]")
# Who speaks and who listens stands at the very beginning.
CLAIM_HEAD = 32
CLAIMS = 5
CLAIMS_LABEL = "亲口说过的来历（真话谎话都算，再提起时要和那次说得一样）"


def pick_ledger(entries: list[Any], query: str, limit: int = 16) -> list[Any]:
    """The newest entries plus older ones about this chapter, in story order.

    Taking only the newest made people forget what they learned early in a long
    book as soon as enough had happened since.
    """
    if len(entries) <= limit:
        return entries
    recent = max(1, limit // 3)
    older = entries[:-recent]

    def text(item: Any) -> str:
        return str(item.get("text", "")) if isinstance(item, dict) else str(item)

    near = nearness(query, [text(item) for item in older])
    ranked = sorted(range(len(older)), key=lambda index: (near[index], index), reverse=True)
    chosen = sorted(ranked[: limit - recent])
    return [older[index] for index in chosen] + entries[-recent:]


def claim_heard_by(characters: list[Any] | None, text: str) -> list[str]:
    """Everybody of the cast who said or was told a memory of the shape 甲对乙说：……"""
    said = _SAID.search(text[:CLAIM_HEAD])
    if said is None:
        return []
    return [
        names[0] for character in characters or []
        if (names := names_of(character)) and any(name in text[: said.end()] for name in names)
    ]


def claims_of(
    memory: dict[str, Any], character: dict[str, Any], before_number: int | None, query: str = "", limit: int = CLAIMS
) -> list[str]:
    """What this person has said of his own or somebody else's past, true or not.

    A clerk who told the inspector he came in May must not find his own name in a
    register of three years ago, and a lie told once has to be told the same way after.
    """
    names, found = names_of(character), []
    for fact in memory.get("facts") or []:
        if not isinstance(fact, dict) or fact.get("active", True) is False:
            continue
        number, text = int(fact.get("valid_from_chapter") or 0), str(fact.get("text") or "").strip()
        said = _SAID.search(text[:CLAIM_HEAD])
        if said and any(name in text[: said.start()] for name in names) and (before_number is None or number < before_number):
            found.append(f"{text}（第{number}章）" if number else text)
    return pick_ledger(found, query, limit)


def knows_fact(
    character: dict[str, Any], fact: dict[str, Any], known: list[str], pov_by_chapter: dict[str, str]
) -> bool:
    """Whether ``character`` plainly knows ``fact`` although ``known_by`` forgot them.

    They act in it, were told it, lived through it as the viewpoint character,
    or already know the same thing in other words.
    """
    text = str(fact.get("text", "")).strip()
    names = names_of(character)
    if any(name in [str(value) for value in fact.get("known_by", [])] for name in names):
        return True
    if fact.get("author_only", False):
        return False
    if any(text.startswith(name) for name in names) and not _HIDING.search(text):
        return True
    if any(
        re.search(rf"(?:告诉|告知|转告|提醒|对|向|交给|递给|留给|写给){re.escape(name)}", text) for name in names
    ) and not _HIDING.search(text):
        return True
    source = str(fact.get("source_chapter_id") or fact.get("chapter_id") or "")
    if fact.get("reader_known", False) and pov_by_chapter.get(source, "") in names:
        return True
    return any(lexical_similarity(text, item) >= 0.5 for item in known)


def _active_character_names(project: dict[str, Any], query: str) -> set[str]:
    active: set[str] = set()
    folded = query.casefold()
    for character in project.get("characters", []):
        name = str(character.get("name", "")).strip()
        aliases = character.get("aliases", [])
        if isinstance(aliases, str):
            aliases = re.split(r"[,，\n]", aliases)
        names = [name] + [str(item).strip() for item in aliases if str(item).strip()]
        if name and any(candidate.casefold() in folded for candidate in names):
            active.add(name)
    return active


def render_epistemic_context(
    project: dict[str, Any],
    current_index: int,
    query: str = "",
    active_character_names: set[str] | None = None,
    shown: str = "",
) -> str:
    """Render explicit author/reader/character knowledge boundaries for one chapter.

    Facts that stand in ``shown``, another section of the prompt, are not listed again for the reader.
    """
    chapters = project.get("chapters", [])
    current_number = current_index + 1
    current = chapters[current_index] if 0 <= current_index < len(chapters) else {}
    planned_pov = str(current.get("plan", {}).get("pov_character", "")).strip()
    active_names = set(active_character_names or _active_character_names(project, query))
    if planned_pov and planned_pov.casefold() not in {"omniscient", "全知", "auto"}:
        active_names.add(planned_pov)
    if not active_names:
        main_names = [
            str(item.get("name", "")).strip()
            for item in project.get("characters", [])
            if item.get("active", True)
            and str(item.get("importance", "supporting")) == "main"
            and str(item.get("name", "")).strip()
        ]
        active_names.update(main_names[:2])

    chapter_numbers = {
        str(chapter.get("id", "")): index + 1
        for index, chapter in enumerate(chapters)
        if isinstance(chapter, dict)
    }

    def fact_available(fact: dict[str, Any]) -> bool:
        if not fact.get("active", True):
            return False
        source_number = chapter_numbers.get(
            str(fact.get("source_chapter_id") or fact.get("chapter_id") or ""), 0
        )
        if source_number and source_number >= current_number:
            return False
        valid_from = int(fact.get("valid_from_chapter", 0) or 0)
        valid_until = int(fact.get("valid_until_chapter", 0) or 0)
        return not (
            (valid_from and current_number < valid_from)
            or (valid_until and current_number > valid_until)
        )

    facts = [
        item
        for item in project.get("memory", {}).get("facts", [])
        if isinstance(item, dict) and fact_available(item)
    ]
    near = dict(zip(map(id, facts), nearness(query, [str(item.get("text", "")) for item in facts]), strict=True))
    ranked_reader = sorted(
        (
            item
            for item in facts
            if item.get("reader_known", False) and not item.get("author_only", False)
            and (not shown or str(item.get("text", "")).strip() not in shown)
        ),
        key=lambda item: (near[id(item)], int(item.get("importance", 3) or 3)),
        reverse=True,
    )[:8]
    reader_lines = [str(item.get("text", "")).strip() for item in ranked_reader]

    limited = str(project.get("narrative", {}).get("pov", "auto")) in LIMITED_POV
    pov_by_chapter = {
        str(chapter.get("id", "")): str((chapter.get("plan") or {}).get("pov_character", "")).strip()
        for chapter in chapters if limited and isinstance(chapter, dict)
    }
    character_blocks: list[str] = []
    for character in project.get("characters", []):
        name = str(character.get("name", "")).strip()
        if not name or name not in active_names or not character.get("active", True):
            continue
        confirmed: list[str] = []
        suspected: list[str] = []
        baseline = str(
            character.get("knowledge_baseline", character.get("knowledge", ""))
        ).strip()
        if baseline:
            confirmed.append(baseline)
        for item in character.get("knowledge_ledger", []):
            if not isinstance(item, dict) or not item.get("active", True):
                continue
            learned_number = int(item.get("chapter_number", 0) or 0)
            if learned_number and learned_number >= current_number:
                continue
            text = str(item.get("text", "")).strip()
            if not text:
                continue
            if str(item.get("certainty", "confirmed")) == "suspected":
                suspected.append(text)
            else:
                confirmed.append(text)
        for fact in facts:
            if name in [str(value) for value in fact.get("known_by", [])]:
                text = str(fact.get("text", "")).strip()
                if text and text not in confirmed:
                    confirmed.append(text)
        hidden = [
            (near[id(item)], int(item.get("importance", 3) or 3), str(item.get("text", "")).strip())
            for item in facts
            if (item.get("author_only", False) or str(item.get("visibility", "objective")) == "private")
            and not knows_fact(character, item, confirmed + suspected, pov_by_chapter)
        ]
        # What this chapter could let slip comes first, not what was hidden first.
        forbidden = [
            text for close, importance, text in sorted(hidden, key=lambda item: item[:2], reverse=True) if close > 0 or importance >= 5
        ][:6]
        lines = [f"【{name}】"]
        lines.append("可作为行动依据：" + ("；".join(pick_ledger(confirmed, query, 14)) or "暂无明确记录"))
        if suspected:
            lines.append("仅可当作猜测：" + "；".join(suspected[-8:]))
        if current_number <= 1 and (later := [str(text).strip() for text in character.get("learns_later") or [] if str(text).strip()]):
            # From the second chapter on the ledger says what has been learned, in words of its own.
            lines.append("这一章开始时还不知道（要用到，先写他怎么知道的）：" + "；".join(later[:10]))
        if forbidden:
            lines.append("明确不可知/不可据此行动：" + "；".join(forbidden))
        character_blocks.append("\n".join(lines))

    pov_label = planned_pov or str(project.get("narrative", {}).get("pov", "auto"))
    return (
        f"本章视角标记：{pov_label}\n"
        "分层规则：权威事实属于作者/系统层，不自动等于人物知情；"
        "读者已经看到的信息可以形成戏剧反讽，但人物仍不得无来源使用；"
        "人物只有开篇人工知识、早于本章且有证据的知情账本、或 known_by 明示内容可作为行动依据；"
        "suspected 只能写成猜测。其他人物的 secrets 字段默认不可知。\n"
        + (
            "读者截至本章前已知的相关事实：\n- " + "\n- ".join(reader_lines) + "\n"
            if reader_lines
            else "读者截至本章前已知的相关事实：暂无结构化记录。\n"
        )
        + ("\n\n".join(character_blocks) if character_blocks else "当前未锁定具体视角人物，仍须逐人物遵守知情来源。")
    )
