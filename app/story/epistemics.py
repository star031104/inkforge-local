"""Author / reader / character knowledge boundaries rendered for one chapter.

A card is written by somebody who knows the whole story: beside what its owner
is stands what he only learns later.  That list was shown in the first chapter
and never again, so in the twenty-fourth the lead told a woman that the man whose
name he bears had been pushed off the tower.  Nobody had told him.  What the book
keeps back until a chapter of its own is written on the card with that chapter
(``planning.learned``), and said in every chapter before it.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable
from functools import cache, lru_cache
from typing import Any

from app.story.cast import names_of
from app.story.memory import lexical_similarity, nearness, terms

LIMITED_POV = {"first", "third_limited"}
_HIDING = re.compile(r"隐瞒|瞒着|瞒住|没有告诉|未告诉|没告诉|不知|未察觉|没有察觉|不敢告诉")
# 没有交给周监院 is no sign that he has it.
_NOT_DONE = "".join(f"(?<!{word})" for word in ("没", "未", "不", "没有", "不曾", "未曾", "不肯", "不敢"))
# The extraction books what somebody says of where he comes from as 谁对谁说：……
_SAID = re.compile(r"(?:当面|亲口|又|也)?[对向跟和同](?P<to>[^，。；：:“”]{1,16}?)(?:说过|说|讲|称|承认)[：:]")
# Who speaks and who listens stands at the very beginning.
CLAIM_HEAD = 32
CLAIMS = 5
NOT_YET_SHOWN = 12
CLAIMS_LABEL = "亲口说过的来历（真话谎话都算，再提起时要和那次说得一样）"
# The chapter in which he said himself that it had not been so.
TAKEN_BACK = "taken_back_chapter"
NOT_YET_KNOWN = "书里还没有让他知道的事（可以起疑、去查，不能当成已经知道的来想、来说、来办；要用到，先写他怎么知道的）"
# So much of a thing he has not learned yet stands in what he says: he gives it away.
GIVES_AWAY = 0.4
# What the text of a memory says was kept back, or thought and not said.
_KEPT = re.compile(
    r"(?:未|没有?|不曾|不|别)(?:对.{1,6}说|告诉|说给|往外说|交给?(?![代差齐接换]))|[隐瞒匿掖藏]|私(?:下|自)|独自|贴身|[偷悄]{2}|背(?:着|地)"
    r"|暗(?:抄|记|中|自|地|里|暗)|秘密|谎|[假佯]装|装作|冒(?:名|充)|(?:没人|无人|没有人|谁也不|只有[他她]).{0,2}知"
    r"|一个字不(?:说|提)|不许(?:外传|声张)|忆起|想起|断定|认定|疑心|起疑|猜"
)
_OPENLY = re.compile(r"当众|不(?:替|帮|给|为).{0,3}瞒|当着(?:众|大家|所有)")
# A memory he may have under other words shares so much with one of his own lines, a word counting by how few memories
# have it.  Low, because to be told that he cannot know what he knows is the worse of the two mistakes.
SAME_THING = 0.22
# So often in what the narration of a chapter tells, and he was there.
THERE = 3
HIDDEN_LABEL = "明确不可知/不可据此行动"
UNHEARD_LABEL = "他当时不在跟前，书里也没有写过他听说（要让他说起，先写他从哪里知道的）"
# The same two for several people at once: a secret is mostly kept from all of them, and stands once.
KEPT_TABLE = {
    HIDDEN_LABEL: ("【还瞒着的事】后面写明了谁不知道：他不能说出来，不能照着办，也不能无故起疑；要让他知道，先写他从哪里知道的", "不知道的人"),
    UNHEARD_LABEL: ("【书里没有写过他们听说的事】后面写明了是谁，当时不在跟前：要让他说起，先写他从哪里知道的", "没有听说的人"),
}
HIDDEN_SHOWN = 6
_QUOTED = re.compile(r"“[^“”]*”|「[^「」]*」")
# What somebody has laid before others he hides from them no longer: 孟川当众摊开潮簿和推算窄纸.
_LAID_OUT = re.compile(r"(?:摊[开在出到]|摆[出开在到]|亮出|[掏拿]出|呈[上出]|交[出给上]|递[给上出])(?P<what>[^，。；]{2,24})")
_COUNT = re.compile(r"[零〇一二两三四五六七八九十百千半初正刻时日月年]+")
_ASKED = re.compile(r"谁|哪|什么|多少|几|为何|怎么|还是|是不是|有没有")
_UNSURE = re.compile(r"不知|不晓得|不清楚|不记得|不明白|没听|没人(?:告诉|说)|说不[上准清]|谁知")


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


def not_yet_known(character: dict[str, Any], chapter_number: int) -> list[str]:
    """What his card says he learns later, and the book has not told him when chapter ``chapter_number`` begins.

    After the first chapter only what the book keeps for a chapter of its own, and nothing where nobody has looked
    whether he was told before: a man who is told he does not know what he has long known forgets it on the page.
    """
    later = [text for item in character.get("learns_later") or [] if (text := str(item).strip())]
    if chapter_number <= 1:
        return later
    if int(character.get("learned_upto", 0) or 0) < chapter_number - 1:
        return []
    until = {str(row.get("text", "")): int(row.get("until", 0) or 0) for row in character.get("kept_from") or [] if isinstance(row, dict)}
    return [text for text in later if until.get(text, 0) >= chapter_number]


def kept_past(character: dict[str, Any], chapter_number: int) -> list[str]:
    """What is still kept from him when that chapter is over: of what it opens itself he may speak in it, once he has been told."""
    until = {str(row.get("text", "")): int(row.get("until", 0) or 0) for row in character.get("kept_from") or [] if isinstance(row, dict)}
    return [text for text in not_yet_known(character, chapter_number) if until.get(text, chapter_number + 1) > chapter_number]


def gives_away(said: str, unknown: list[str]) -> str:
    """The thing he cannot know yet that somebody says as if he did, judged by its words.

    A question (另外半块牌在谁手里) says nothing of its answer, and may be asked.
    """
    def pairs(text: str) -> set[str]:
        packed = re.sub(r"\W+", "", text)
        return {packed[at:at + 2] for at in range(len(packed) - 1)}

    spoken = pairs(said)
    for item in () if _UNSURE.search(said) else unknown:
        thing = re.split(r"[：:]", item)[0]
        words = pairs(thing)
        if not _ASKED.search(thing) and len(words) > 2 and len(words & spoken) >= GIVES_AWAY * len(words):
            return thing
    return ""


def lines_about(project: dict[str, Any], index: int, name: str) -> list[tuple[int, str]]:
    """What one of the cast knows, and what the book has of him before this chapter, each with its chapter, oldest first.

    What two others said to each other is not among it.
    """
    card = next((item for item in project.get("characters", []) or [] if name in names_of(item)[:1]), {})
    known = [(0, str(card.get("knowledge_baseline") or card.get("knowledge") or ""))]
    known += [
        (int(item.get("chapter_number", 0) or 0), str(item.get("text", "") or "")) for item in card.get("knowledge_ledger") or []
        if isinstance(item, dict) and item.get("active", True) and item.get("certainty", "confirmed") == "confirmed"
    ]
    known += [
        (int(fact.get("valid_from_chapter", 0) or 0), str(fact.get("text", "") or ""))
        for fact in project.get("memory", {}).get("facts", []) or [] if isinstance(fact, dict) and fact.get("active", True)
        and name in (claim_heard_by(project.get("characters"), str(fact.get("text", "") or "")) or [name])
        and any(alias in f"{fact.get('text', '')}、{'、'.join(map(str, [*(fact.get('tags') or []), *(fact.get('known_by') or [])]))}" for alias in names_of(card))
    ]
    return list(dict.fromkeys((number, text) for number, text in sorted(known, key=lambda item: item[0]) if text and number <= index))


def claim_heard_by(characters: list[Any] | None, text: str) -> list[str]:
    """Everybody of the cast who said or was told a memory of the shape 甲对乙说：……"""
    said = _SAID.search(text[:CLAIM_HEAD])
    if said is None:
        return []
    return [
        names[0] for character in characters or []
        if (names := names_of(character)) and any(name in text[: said.end()] for name in names)
    ]


@lru_cache(maxsize=8192)
def _speech(text: str) -> tuple[str, str, str] | None:
    """``(who speaks, to whom, what)`` when a memory is somebody's words to another's face; asked again for everybody in the book."""
    said = _SAID.search(text[:CLAIM_HEAD])
    return (text[: said.start()], said["to"].strip(), text[said.end():].strip()) if said else None


def claims_made(memory: dict[str, Any], character: dict[str, Any], before_number: int | None = None) -> list[tuple[int, str, str, str]]:
    """``(chapter, the memory, whom he told, what he said)`` for everything this person has told somebody to his face."""
    names, found = names_of(character), []
    for fact in memory.get("facts") or []:
        if not isinstance(fact, dict) or fact.get("active", True) is False:
            continue
        number, text = int(fact.get("valid_from_chapter") or 0), str(fact.get("text") or "").strip()
        speech = _speech(text)
        if speech and any(name in speech[0] for name in names) and (before_number is None or number < before_number):
            found.append((number, text, *speech[1:]))
    return found


def claims_of(
    memory: dict[str, Any], character: dict[str, Any], before_number: int | None, query: str = "", limit: int = CLAIMS
) -> list[str]:
    """What this person has said of his own or somebody else's past, true or not.

    A clerk who told the inspector he came in May must not find his own name in a
    register of three years ago, and a lie told once has to be told the same way
    after, until the chapter in which he owns up to it.
    """
    taken_back = {
        str(fact.get("text") or "").strip(): number for fact in memory.get("facts") or []
        if isinstance(fact, dict) and (number := int(fact.get(TAKEN_BACK) or 0)) and (before_number is None or number < before_number)
    }
    return pick_ledger([
        text + (f"（第{number}章" + (f"；第{taken_back[text]}章他已经认下，那回没有照实说" if text in taken_back else "") + "）" if number else "")
        for number, text, _to, _said in claims_made(memory, character, before_number)
    ], query, limit)


def take_back(memory: dict[str, Any], plan: Any, number: int) -> None:
    """Note on what somebody once said that chapter ``number`` has him own up to it (``once`` in planning/confided.py)."""
    rows = plan.get("confided") if isinstance(plan, dict) and isinstance(plan.get("confided"), list) else []
    owned = [once for row in rows if isinstance(row, dict) and isinstance(once := row.get("once"), dict) and once.get("words")]
    for fact in memory.get("facts") or []:
        if not isinstance(fact, dict):
            continue
        text, told = str(fact.get("text") or ""), int(fact.get("valid_from_chapter") or 0)
        if any(once.get("chapter") == told and str(once["words"]) in text for once in owned):
            fact[TAKEN_BACK] = number
        elif fact.get(TAKEN_BACK) == number:
            del fact[TAKEN_BACK]


def knows_fact(
    character: dict[str, Any], fact: dict[str, Any], known: list[str], pov_by_chapter: dict[str, str],
    words: Callable[[str], set[str]] = terms,
) -> bool:
    """Whether ``character`` plainly knows ``fact`` although ``known_by`` forgot them.

    They act in it, were told it, lived through it as the viewpoint character,
    or already know the same thing in other words.  ``words`` as in ``lexical_similarity``.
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
        re.search(rf"{_NOT_DONE}(?:告诉|告知|转告|提醒|对|向|交给|递给|留给|写给){re.escape(name)}", text) for name in names
    ) and not _HIDING.search(text):
        return True
    source = str(fact.get("source_chapter_id") or fact.get("chapter_id") or "")
    if fact.get("reader_known", False) and pov_by_chapter.get(source, "") in names:
        return True
    return any(lexical_similarity(text, item, words) >= 0.5 for item in known)


def _worth(lines: list[str], names: list[str]) -> tuple[Callable[[str], set[str]], Callable[[str], float]]:
    """``(the words of a line without anybody's name, what one of them is worth)``, by how few of ``lines`` have it.

    The same lines are asked about for everybody in the chapter, so each is taken apart once.
    """
    @cache
    def words(text: str) -> set[str]:
        low = text.casefold()
        for name in names:
            low = low.replace(name, "，")
        # “宇”“十七”“闸”“收” and 宇十七闸收 are the same words.
        return {term for term in terms(re.sub("[“”‘’「」]", "", low)) if len(term) > 1}

    having = Counter(word for line in lines for word in words(line))
    worth, rarest = {word: math.log(1 + len(lines) / count) for word, count in having.items()}, math.log(1 + len(lines))
    return words, lambda word: worth.get(word, rarest)


def _said_there(own: list[set[str]], worth: Callable[[str], float]) -> Callable[[set[str]], bool]:
    """Whether one of these lines has enough of what is asked to be saying the same thing.

    In a long book hundreds of memories are held against hundreds of lines for
    everybody in the chapter.  So no line is gone through: it is looked up
    which of them have a word, the rarest first, until one has enough.
    """
    having: dict[str, list[int]] = {}
    for place, line in enumerate(own):
        for word in line:
            having.setdefault(word, []).append(place)

    def said(asked: set[str]) -> bool:
        weights = sorted(((worth(word), word) for word in asked), reverse=True)
        enough, found = SAME_THING * sum(weight for weight, _word in weights), [0.0] * len(own)
        for weight, word in weights:
            for place in having.get(word, ()):
                found[place] += weight
                if found[place] >= enough:
                    return True
        return False

    return said


def kept_from_him(character: dict[str, Any], fact: dict[str, Any], pages: str) -> str:
    """The label under which ``fact`` is held against him, ``""`` for none; ``pages`` is the chapter it comes from.

    Nobody has written down that the inspector knows of the half tally is no
    sign that he does not: he had read the characters on it, and in the chapter
    that looks for its other half he was 明确不可知 with four more who had held it
    in their hands.  He cannot know what was kept back, by the text's own word,
    or only thought.  Of what was said or done where he was not, and without
    him in it, no more is claimed than is so: nobody has written that he heard
    of it.
    """
    text = str(fact.get("text", "") or "").strip()
    if fact.get("author_only", False):
        return HIDDEN_LABEL
    if _OPENLY.search(text):
        return ""
    if _KEPT.search(text):
        return HIDDEN_LABEL
    if any(name in text for name in names_of(character)):
        return ""
    return "" if _was_there(character, pages) else UNHEARD_LABEL


def _was_there(character: dict[str, Any], pages: str) -> bool:
    """Whether the narration of a chapter, ``pages``, has him in it, and not only talk of him."""
    told = _QUOTED.sub("", pages)
    return sum(told.count(name) for name in names_of(character)) >= THERE


def _laid_open(
    facts: list[dict[str, Any]], numbers: dict[str, int], words: Callable[[str], set[str]], people: list[list[str]],
) -> Callable[[dict[str, Any]], list[str]]:
    """``fact -> the chapters`` after it in which whoever keeps it laid the thing it is about before others.

    He put the sheet with his reckoning up his sleeve in one chapter and spread it out before the prefect twelve
    chapters on.  The first memory stayed, so the plan for the day after had everybody who had read the sheet
    forbidden to know of it.
    """
    def source(fact: dict[str, Any]) -> str:
        return str(fact.get("source_chapter_id") or fact.get("chapter_id") or "")

    shown = []
    for fact in facts:
        text = str(fact.get("text", "") or "").strip()
        if str(fact.get("visibility", "objective")) == "private" or fact.get("author_only", False):
            continue
        whose = next((names for names in people if any(text.startswith(name) for name in names)), None)
        things = {word for match in _LAID_OUT.finditer(text) for word in words(match["what"]) if not _COUNT.fullmatch(word)}
        if whose and things:
            shown.append((source(fact), whose, things))

    def opened(fact: dict[str, Any]) -> list[str]:
        text, first = str(fact.get("text", "") or "").strip(), numbers.get(source(fact), 0)
        about = words(text)
        return [
            chapter for chapter, whose, things in shown
            if numbers.get(chapter, 0) > first and any(text.startswith(name) for name in whose) and things & about
        ]

    return opened


def _kept_lines(hidden: dict[str, dict[str, tuple[tuple[float, int], list[str]]]], several: bool) -> list[str]:
    """What is kept from the people shown, for one of them as a line each kind, for several as a table with their names."""
    lines, room = [], HIDDEN_SHOWN
    for label, found in hidden.items():
        # What this chapter could let slip comes first, not what was hidden first.
        shown = sorted(found.items(), key=lambda row: row[1][0], reverse=True)[:room]
        room -= len(shown)
        if shown and several:
            head, whom = KEPT_TABLE[label]
            lines.append("\n".join([head, *(f"- {text}｜{whom}：{'、'.join(names)}" for text, (_rank, names) in shown)]))
        elif shown:
            lines.append(f"{label}：" + "；".join(text for text, _row in shown))
    return lines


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
    pages = {str(chapter.get("id", "")): str(chapter.get("content", "") or "") for chapter in chapters if isinstance(chapter, dict)}
    words, worth = _worth(
        [str(item.get("text", "")) for item in facts],
        sorted({name.casefold() for item in project.get("characters", []) for name in names_of(item)}, key=len, reverse=True),
    )
    whole = cache(terms)
    # What everybody lives by is no secret from anybody.
    rules = [words(line) for line in f"{project.get('book_rules') or ''}\n{project.get('premise') or ''}".split("\n") if line.strip()]
    opened = _laid_open(facts, chapter_numbers, words, [names_of(item) for item in project.get("characters", []) if isinstance(item, dict)])
    character_blocks: list[str] = []
    hidden: dict[str, dict[str, tuple[tuple[float, int], list[str]]]] = {HIDDEN_LABEL: {}, UNHEARD_LABEL: {}}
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
        # His own lines, and what the whole book has seen him do or be told.
        his = [words(line) for text in confirmed + suspected for line in (text, *re.split(r"[；。\n]", text)) if line.strip()]
        his += [
            words(str(item.get("text", ""))) for item in facts
            if str(item.get("visibility", "objective")) != "private" and any(alias in str(item.get("text", "")) for alias in names_of(character))
        ]

        has_it = _said_there([*his, *rules], worth)
        for item in facts:
            if not (item.get("author_only", False) or str(item.get("visibility", "objective")) == "private"):
                continue
            source, text = str(item.get("source_chapter_id") or item.get("chapter_id") or ""), str(item.get("text", "")).strip()
            label = kept_from_him(character, item, pages.get(source, ""))
            close, importance = near[id(item)], int(item.get("importance", 3) or 3)
            if not label or not (close > 0 or importance >= 5) or knows_fact(character, item, confirmed + suspected, pov_by_chapter, whole):
                continue
            if item.get("author_only", False) or not (
                has_it(words(str(item.get("text", "")))) or any(_was_there(character, pages.get(chapter, "")) for chapter in opened(item))
            ):
                hidden[label].setdefault(text, ((close, importance), []))[1].append(name)
        lines = [f"【{name}】"]
        lines.append("可作为行动依据：" + ("；".join(pick_ledger(confirmed, query, 14)) or "暂无明确记录"))
        if suspected:
            lines.append("仅可当作猜测：" + "；".join(suspected[-8:]))
        if later := not_yet_known(character, current_number):
            lines.append(f"{NOT_YET_KNOWN}：" + "；".join(later[:NOT_YET_SHOWN]))
        character_blocks.append("\n".join(lines))
    character_blocks.extend(_kept_lines(hidden, len(character_blocks) > 1))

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
