"""One person, several names: 本名, 化名 and 职称 lead to the same card.

In a book about crossing over, rebirth or a life under a false name the card
says 孟川 and everybody on the page says 宋九.  The extraction writes down
whichever it has just read; a state, a relation or a thing in hand that is
filed under the other name is lost to every later chapter.  Whatever names a
person is therefore led back to the name on the card before it is stored.
"""
from __future__ import annotations

import re
from typing import Any

_BRACKETS = re.compile(r"[（(\[【]([^（()）\[\]【】]+)[）)\]】]")
_SEPARATORS = re.compile(r"[/／|、,，]")
# The lines of a chapter plan that say what happens in it.
_STAGE = (
    "pov_character", "time_location", "goal", "conflict", "opening_beat", "key_choice", "turning_point",
    "emotional_turn", "exit_state", "ending_hook",
)
# A scar does not move to the other hand; clothes, bandages and tiredness do change.
_MARK = re.compile(r"疤|痣|胎记|刺字|烙印|茧|盲|瞎|独眼|缺|断|瘸|跛|驼|六指|哑|聋|左撇子")
# What a page writes behind a surname instead of the name: 裴大人, 崔伯, 周婶.
_ADDRESS = "大人|老爷|[大二三四五六七八九][爷娘哥嫂姐叔]|先生|姑娘|娘子|夫人|小姐|太太|公子|师[傅父]|掌柜|东家|大夫|[爷公伯叔婶嫂娘姑哥姐兄弟妹婆妈头老]"
# Surnames that are hardly anything else on a page; 钟, 石 and 高 are words, and 分钟 is no 钟四娘.
_SURNAMES = frozenset("韩崔裴廖邬宋冯沈薛卢魏贾尹彭潘邵蒋蔡姚邓袁谭邱郝龚樊柯卞缪嵇邢荀芮靳郗栾蔺翟逄濮晏瞿阎庾匡聂晁阚逯刘吴赵孟吕")
# 韩家, 韩氏, 韩国, 孟春: that is not he, or he has been named already.
_NOT_ALONE = re.compile(rf"(?:{_ADDRESS}|[氏家府门某姓字国朝军王宫兵春夏秋冬])")
# So much of what the page says about 崔爷爷 stands on the card of the one 崔 there is.
SAME_LOOK = 0.3
# Where an extraction names people: part of the result, fields with one name, fields with a list.
_PEOPLE = (
    ("character_updates", ("name",), ()),
    ("relationship_updates", ("left", "right", "from", "to"), ()),
    ("injury_updates", ("character",), ()),
    ("item_updates", ("holder",), ()),
    ("description_updates", ("character",), ()),
    ("matters", ("who", "to"), ()),
    ("timeline", (), ("participants",)),
    ("plot_threads", (), ("stakeholders", "knowledge_holders")),
)


def names_of(character: Any) -> list[str]:
    """The name on the card first, then every other name."""
    if not isinstance(character, dict):
        return []
    aliases = character.get("aliases") or []
    if isinstance(aliases, str):
        aliases = re.split(r"[,，、;；\n]", aliases)
    return [name for name in dict.fromkeys(
        str(value or "").strip() for value in (character.get("name"), *(aliases if isinstance(aliases, list) else []))
    ) if name]


def named_in(character: dict[str, Any], text: str) -> bool:
    """Whether a page names this person, by a name, by half of one, or by surname and title."""
    office = str(character.get("role", "") or "")
    for name in names_of(character):
        if name in text or any(len(part) > 1 and part in text for part in re.split(r"[\s·・•]+", name)):
            return True
        for cut in range(1, min(3, len(name))):
            surname, given = re.escape(name[:cut]), name[cut:]
            if (len(given) > 1 and given in text) or re.search(f"[老小阿]{surname}|{surname}(?:{_ADDRESS})", text):
                return True
            if any(match[1] in office for match in re.finditer(f"{surname}(..)", text)):
                return True
    return False


def on_stage(project: dict[str, Any], chapter: dict[str, Any]) -> set[str]:
    """Card names the scenes of this chapter's plan bring in; empty while it has no scenes.

    What the plan forbids, puts off, merely keeps in mind or lets the reader
    understand names people as well, and so does what a scene costs (a hold
    somebody far away now has on him); a name there is no reason to hand the
    writer that person's card.
    """
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    scenes = [scene for scene in plan.get("scenes") or [] if isinstance(scene, dict)]
    if not scenes:
        return set()
    text = "\n".join(str(value or "") for value in (
        *(plan.get(key) for key in _STAGE), *(value for scene in scenes for key, value in scene.items() if key not in {"tells", "cost"}),
        # Whoever makes a move in a worked-out exchange is there.
        *(move.get("who") for row in plan.get("rounds") or [] for move in row.get("moves") or []),
    ))
    return {names[0] for item in project.get("characters", []) or []
            if (names := names_of(item)) and any(name in text for name in names)}


def fixed_marks(project: dict[str, Any], chapter: dict[str, Any], limit: int = 5) -> list[str]:
    """What the people of this chapter carry on their body for good, one line each, from their cards."""
    lines, stage = [], on_stage(project, chapter)
    for item in project.get("characters", []) or []:
        if isinstance(item, dict) and item.get("name") in stage:
            clauses = re.split(r"[；;。，,\n]", str(item.get("appearance", "") or ""))
            if marks := [clause.strip() for clause in clauses if _MARK.search(clause)]:
                lines.append(f"{item['name']}：{'，'.join(marks)[:60]}")
    return lines[:limit]


def cast_names(project: dict[str, Any]) -> set[str]:
    return {name for item in project.get("characters", []) or [] for name in names_of(item)}


def card_names(project: dict[str, Any]) -> dict[str, str]:
    """Every name of the cast to the name on the card; one that two people share names neither."""
    cast = [names for item in project.get("characters", []) or [] if (names := names_of(item))]
    own = {names[0].casefold(): names[0] for names in cast}
    found: dict[str, str] = {}
    shared: set[str] = set()
    for name, *aliases in cast:
        for alias in aliases:
            key = alias.casefold()
            if found.setdefault(key, name) != name:
                shared.add(key)
    return {key: name for key, name in found.items() if key not in shared} | own


def card_name(names: dict[str, str], written: Any) -> str:
    """The name on the card for ``written``; ``""`` for somebody without a card.

    宋九（孟川） and 孟川/宋九 are read as well, as long as they mean one person.
    """
    text = str(written or "").strip()
    if found := names.get(text.casefold()):
        return found
    parts = [_BRACKETS.sub("", text), *_BRACKETS.findall(text)] if _BRACKETS.search(text) else _SEPARATORS.split(text)
    meant = {names.get(part.strip().casefold(), "") for part in parts if part.strip()}
    return meant.pop() if len(meant) == 1 else ""


def person_meant(names: dict[str, str], written: str) -> str:
    """The one name of whoever ``written`` speaks of, or ``written`` itself: the clerk has two, and each list used another."""
    return next((names[alias] for alias in sorted(names, key=len, reverse=True) if alias in written.casefold()), written)


def in_full(project: dict[str, Any], text: Any) -> str:
    """The line with everybody's name written out: 崔说韩拿半块木牌对牌 is 崔守拙说韩敬斋拿半块木牌对牌.

    A planner that is short of room leaves the surname, a hundred and forty times in thirty-five plans, and whatever the
    program looks up by name does not find him: 韩以崔左眼瞎为由不认 had nobody in it who stands in the way.
    """
    written = str(text or "")
    cast = [names for item in project.get("characters", []) or [] if (names := names_of(item))]
    known = [name for names in cast for name in names if len(name) > 1 and name[0] in _SURNAMES]
    for surname in dict.fromkeys(name[0] for name in known):
        whose = [names for names in cast if any(name[0] == surname and len(name) > 1 for name in names)]
        if len(whose) != 1 or surname not in written:
            continue
        own = [name for name in whose[0] if name[0] == surname and len(name) > 1]
        office = next(str(item.get("role", "") or "") for item in project["characters"] if names_of(item) == whose[0])

        def spelled(found: re.Match[str], own: list[str] = own, office: str = office) -> str:
            after = found.string[found.end():]
            named = any(after.startswith(name[1:]) for name in own) or _NOT_ALONE.match(after) or len(after) > 1 and after[:2] in office
            return found[0] if named else own[0]

        written = re.sub(rf"(?<![老小阿姓“‘]){surname}", spelled, written)
    return written


def _pairs(*texts: Any) -> set[str]:
    runs = re.findall(r"[\u3400-\u9fff]+", "，".join(str(text or "") for text in texts))
    return {run[place:place + 2] for run in runs for place in range(len(run) - 1)}


def _is_card(person: dict[str, Any], item: dict[str, Any]) -> bool:
    """Whether somebody noted as having no card is this person under a surname and a title.

    The boy calls the keeper 崔爷爷, no card says so, and the keeper was entered
    a second time.  钟伯 may be the father of 钟四娘: what the page says about
    him has to be what the card says.
    """
    name, written = (names_of(person) or [""])[0], str(item.get("name", "") or "").strip()
    if len(name) < 2 or not re.fullmatch(f"[老小阿]?{re.escape(name[0])}(?:{_ADDRESS}){{1,2}}", written):
        return False
    said = _pairs(item.get("who"), item.get("look"))
    return len(said & _pairs(person.get("role"), person.get("description"), person.get("appearance"))) >= SAME_LOOK * max(1, len(said))


def use_card_names(project: dict[str, Any], result: dict[str, Any]) -> None:
    """Lead every person an extraction names back to the card, in place."""
    names, cast = card_names(project), [item for item in project.get("characters", []) or [] if names_of(item)]
    met = result.get("minor_people") if isinstance(result.get("minor_people"), list) else []
    for item in [item for item in met if isinstance(item, dict)]:
        if len(known := [person for person in cast if _is_card(person, item)]) == 1:
            names.setdefault(str(item["name"]).strip().casefold(), names_of(known[0])[0])
    if met:
        result["minor_people"] = [item for item in met if not isinstance(item, dict) or not card_name(names, item.get("name"))]
    for part, single, several in _PEOPLE:
        for item in result.get(part) if isinstance(result.get(part), list) else []:
            if not isinstance(item, dict):
                continue
            for field in single:
                if found := card_name(names, item.get(field)):
                    item[field] = found
            for field in several:
                if isinstance(item.get(field), list):
                    item[field] = list(dict.fromkeys(card_name(names, value) or value for value in item[field] if value))


def who_is_who(project: dict[str, Any], limit: int = 40) -> str:
    """``孟川（也叫 宋九、潮房书手）、钟四娘`` for the prompts that write names down."""
    cast = [names for item in project.get("characters", []) or [] if (names := names_of(item))]
    return "、".join(
        names[0] + (f"（也叫 {'、'.join(names[1:4])}）" if names[1:] else "") for names in cast[:limit]
    )
