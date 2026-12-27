"""A lead with two names: what the narration calls him, and who knows him by the other one.

孟川 wakes up as 宋九.  His card says 孟川, everybody he meets says 宋九, and a
plan uses whichever it likes.  Two chapters told of 孟川, all the others of
宋九, as if somebody else had walked in; and the boy on the tower the man had
fallen from three days before asked him whether he had lost his way.  The
program settles both: the narration keeps the name it began with, and whoever
knew the former man knows this one.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from app.story.cast import names_of, person_meant
from app.story.fact_slips import surname_of

# Chapters back that show what the narration calls him by now.
RECENT = 3
# A name that stands in the narration this often is the one it uses.
USED = 3
_NICKNAME = re.compile(r"[阿小老大二三四五六七八九十][\u4e00-\u9fff]{1,2}|[\u4e00-\u9fff]{1,2}[儿子]")
_SPOKEN = re.compile(r"(“[^“”]*”|「[^「」]*」|『[^『』]*』)")
_SENTENCE = re.compile(r"[^。！？!?；;\n]+[。！？!?；;\n]*|[。！？!?；;\n]+")
# 醒来时成了书手宋九, 原来的宋九, 原身: he goes on with the life of somebody who was there before him.
_FORMER = r"(?:原来|原先|从前|以前|先前|原本)(?:的|那个|那位)?{name}|(?:成了|成为|变成|穿成|附在|附身)[^。；！？\n]{{0,24}}{name}"
_FORMER_BODY = re.compile(r"原身|原主|魂穿|附身|夺舍|借尸还魂")
# The author has settled the matter himself.
_SETTLED = re.compile(r"(?:叙述|旁白|行文)[^。；！？\n]{0,20}(?:叫|称|用)")
# 叫宋九, 原来的宋九, 书手宋九，年二十三: here the name itself is meant, or the man before him.
_NAMED = re.compile(
    r"(?:(?:原来|原先|从前|以前|先前|原本|真正|旧|那个|这个)的?|[叫唤]作?|[名称]为|自称|化名|(?<![于可但只要若倒总])是"
    r"|成了|成为|变成|[当认扮装]成|[当看]作|冒充|顶着|写着|刻着|记着|[：:《“‘「『][^，。；！？]{0,6})$"
)
_NAMED_AFTER = re.compile(r"^(?:这个?名|的名|的身份|的身[体子]|这个?人|这个?身份|[二两]个?字|，年|[”’」』》])")


def lead_of(project: dict[str, Any]) -> dict[str, Any]:
    cast = [item for item in project.get("characters", []) or [] if isinstance(item, dict) and item.get("active", True) and names_of(item)]
    return next((item for item in cast if str(item.get("importance", "")) == "main"), cast[0] if cast else {})


def seen_by(project: dict[str, Any], plan: dict[str, Any], names: dict[str, str]) -> str:
    """The one through whose eyes the chapter is told, by the name on the card."""
    pov = person_meant(names, str(plan.get("pov_character", "") or ""))
    return pov if pov in names.values() else next(iter(names_of(lead_of(project))), "")


def _author(project: dict[str, Any]) -> str:
    return "\n".join(str(value or "") for value in (
        project.get("production_spec"), project.get("premise"), project.get("book_rules"), lead_of(project).get("description"),
    ))


def other_names(project: dict[str, Any]) -> list[str]:
    """The names other than the one on his card: a surname or a nickname; 潮房书手 is an office, 四娘 half of 钟四娘."""
    name, *aliases = names_of(lead_of(project)) or [""]
    author = _author(project)
    return [
        alias for alias in aliases
        if 2 <= len(alias) <= 8 and not set(alias) & set(name)
        and (surname_of(alias) or (_NICKNAME.fullmatch(alias) and re.search(rf"(?:叫|名为|化名|成了|原来的){re.escape(alias)}", author)))
    ]


def former_name(project: dict[str, Any]) -> str:
    """The person whose body and whose acquaintances the lead has taken over; ``""`` when there is none."""
    author = _author(project)
    return next((
        name for name in other_names(project)
        if re.search(_FORMER.format(name=re.escape(name)), author) or _FORMER_BODY.search(author)
    ), "")


def taken_over(project: dict[str, Any]) -> str:
    """The one whose life he goes on with, whether his card carries that name or his own; ``""`` for anybody else."""
    author = _author(project)
    return former_name(project) or next((
        name for name in names_of(lead_of(project)) if len(name) > 1 and re.search(_FORMER.format(name=re.escape(name)), author)
    ), "")


def identity_fact(project: dict[str, Any]) -> dict[str, Any] | None:
    """Who knows whom in such a book, for the list of what must not be turned around."""
    name = taken_over(project)
    if not name:
        return None
    return {
        "line": f"以前就认得{name}的人见了他都认得，记得{name}的为人和最近出过的事；是他不认得他们，得装作认得",
        "wrong": f"和{name}天天见面的人把他当生人，问他是谁、向他报自己的姓名",
        "secret": False,
    }


def _narration(text: Any) -> str:
    return _SPOKEN.sub("", str(text or ""))


def told_by_him(project: dict[str, Any], chapter: dict[str, Any], names: list[str]) -> bool:
    """Whether he is not seen through the eyes of somebody else, to whom he is the other name."""
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    pov = str(plan.get("pov_character", "") or "").strip()
    return not pov or pov.casefold() in {"omniscient", "全知"} or any(name in pov for name in names)


def _settled(project: dict[str, Any], index: int) -> list[str]:
    """``[name on the card, other names]`` when the narration has a choice at all in chapter ``index + 1``."""
    others = other_names(project)
    first_person = str((project.get("narrative") or {}).get("pov", "")) == "first"
    if not others or first_person or _SETTLED.search(_author(project)):
        return []
    names = [names_of(lead_of(project))[0], *others]
    chapters = project.get("chapters", []) or []
    if index < len(chapters) and not told_by_him(project, chapters[index], names):
        return []
    return names


def narrated_name(project: dict[str, Any], index: int, own: str = "") -> str:
    """What the narration calls the lead: as in this chapter's text, as in the last chapters, as on his card."""
    names = _settled(project, index)
    if not names:
        return ""
    before = [
        chapter for chapter in (project.get("chapters", []) or [])[:index]
        if str(chapter.get("content", "") or "").strip() and told_by_him(project, chapter, names)
    ]
    for text in (own, "\n".join(str(chapter["content"]) for chapter in before[-RECENT:])):
        plain = _narration(text)
        name, times = Counter({name: plain.count(name) for name in names}).most_common(1)[0]
        if times >= USED:
            return name
    return names[0]


def naming_line(project: dict[str, Any], index: int, own: str = "") -> str:
    """A word to the writer; ``""`` for a lead with one name."""
    name = narrated_name(project, index, own)
    if not name:
        return ""
    others = "、".join(f"“{other}”" for other in _settled(project, index) if other != name)
    return (
        f"叙述里怎么叫主角：一直用“{name}”，每一场都一样。{others}是旁人嘴里的叫法，"
        "叙述里只有专门说到这个名字、这个身份，或者说的是原来那个人，才这样写。计划和资料里用哪个名字，不影响这一条。"
    )


def one_man_line(project: dict[str, Any], index: int, own: str = "") -> str:
    """For a reader who has one chapter and nothing else; ``""`` for a lead with one name.

    裴让之照宋九交的补页往下推 was called undone: 报数的是孟川，不是宋九.
    """
    name = narrated_name(project, index, own)
    others = "、".join(other for other in _settled(project, index) if other != name) if name else ""
    return f"{name}和{others}是同一个人：叙述里叫{name}，旁人叫他{others}。" if others else ""


def strangers_line(project: dict[str, Any]) -> str:
    """A word to the writer when the lead goes on with another's life: every face is new to him.

    孟川抬头看了一眼，是廖三: he had never seen the man, and nobody had said the name.
    """
    name = taken_over(project)
    if not name or str((project.get("narrative") or {}).get("pov", "")) == "omniscient":
        return ""
    return (
        f"{names_of(lead_of(project))[0]}头一次见到的人，叙述里先写看得见的样子（年纪、衣着、手上的东西），"
        "等有人叫出名字、被人问起报了名，或者他从字据、腰牌上看见了，后面才用名字。"
    )


def _in_place(line: str, wrong: str, name: str) -> tuple[str, int]:
    """One sentence with the name put right wherever nothing but he himself is meant."""
    if name in line:
        return line, 0
    pieces, changed = line.split(wrong), 0
    text = pieces[0]
    for piece in pieces[1:]:
        meant = _NAMED.search(text[-14:]) or _NAMED_AFTER.search(piece)
        changed += not meant
        text += (wrong if meant else name) + piece
    return text, changed


def keep_name(project: dict[str, Any], index: int, text: str) -> tuple[str, str, int]:
    """``(text, name it had taken, places put right)`` when a new page calls the lead by another name.

    Speech is left alone: there the other name is the right one.
    """
    name = narrated_name(project, index)
    plain = _narration(text)
    wrong = max((other for other in _settled(project, index) if other != name), key=plain.count, default="")
    if not name or not wrong or plain.count(wrong) < USED or plain.count(wrong) <= plain.count(name):
        return text, "", 0
    parts, total = _SPOKEN.split(text), 0
    for place in range(0, len(parts), 2):  # the odd ones are speech
        lines = [_in_place(line, wrong, name) for line in _SENTENCE.findall(parts[place])]
        parts[place] = "".join(line for line, _changed in lines)
        total += sum(changed for _line, changed in lines)
    return "".join(parts), wrong, total
