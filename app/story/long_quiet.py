"""What was asked about somebody long ago comes up on the day he opens his mouth.

崔守拙为何准宋九明晚自己上台挂灯？ the second chapter asked.  Every planner after
it was shown how long the question had rested, and for sixteen chapters each of
them had something more urgent.  In the twenty-sixth the keeper says at last
what he saw that night: half a sentence more, and whoever has kept the question
since May has his answer.  So it is not the length of time that brings it up
again, but the one it is about: the chapter in which he speaks up is the one for
it, and in the last three of the book any in which he appears.

Some questions are about nobody.  旧簿差十一刻是孤例，还是年年如此？ the third
chapter asked, and the seventh asked it again.  The lead went through the old
books in four more chapters, the day came, and whoever had kept the question
wondered to the last page why nothing had happened the year before.  What the
book has asked more than once, or asks its reader aloud, is answered in a
chapter that is about the same thing.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.cast import card_names, cast_names, names_of
from app.story.clauses import pairs
from app.story.lead_names import lead_of
from app.story.memory import thread_lifecycle
from app.story.thread_ledger import thread_tier

LONG_ASKED = "早先问过的"
# So many chapters without a word about it, and nobody but the reader remembers.
QUIET = 8
LAST_CHAPTERS = 3
AT_ONCE = 2
# Asked for twice and not written, it is left to the check at the end of the book.
ASKED_AT_MOST = 2
# Two chapters ask the same when so many pairs of characters, and so much of the shorter one, are in both.
SHARED, SHARE = 5, 0.45
# So many of its telling pairs in what a chapter sets out to do, and the chapter is about the same thing.
ABOUT_IT = 3
SHORTEST = 12
# So much of a question's own telling pairs on the pages of a chapter that was asked for the answer, and it has been given there.
ANSWERED = 0.7
_LITTLE = re.compile(r"[不了的地得着过我你他她它这那从把被在是有也就再来去上下里外一]|自己|仍|未")
_SPOKEN = re.compile(r"“[^“”]*”|「[^「」]*」")
_QUESTION = re.compile(r"[^。！？?\n]+[？?]")
# 是孤例还是年年如此, 为什么一直没有人管: something that is so or not so.  会如何处置, 何时能到 is what the next chapters are there for.
_IS_IT_SO = re.compile(r"是[^。；！？\n]{1,24}还是|是不是|为何|为什么|怎么会|究竟|到底")
# 难道她就这样疯上一辈子吗, 我为什么恋恋于她, 是承认呢还是否认呢: somebody turns his own affairs over, and nobody is to tell him.
_TO_HIMSELF = re.compile(r"难道|岂|何必|何苦|何妨|何尝|[我你您咱]|自己|呢[，、]?还是")
_TO_COME = re.compile(r"会不会|会如何|会怎|如何处置|怎么处置|何时|什么时候|能否|能不能|来不来|办不办")
_ASKS = re.compile(r"为何|为什么|为啥|怎么会|凭什么|图什么|想(?:干|做)什么|是何|什么(?:打算|用意|缘故)|[？?]$")
_OPENS_UP = r"[^。；！？\n]{0,16}?(?:说出|说破|说明|讲出|道出|开口|坦白|承认|认下|交底|吐露|告诉|供出|招认|松口|作证|亲口)"


def _route_text(route: dict[str, Any]) -> str:
    kept = route.get("must_keep") if isinstance(route.get("must_keep"), list) else []
    return "\n".join(str(line) for line in (*(route.get(key) or "" for key in ("goal", "conflict", "turning_point", "ending_hook", "reader_learns")), *kept))


def _telling(text: str) -> set[str]:
    return {pair for pair in pairs(text) if not _LITTLE.search(pair)}


def _rests(project: dict[str, Any], index: int, line: str) -> bool:
    """Whether nobody is to be asked for an answer to it again: chapters were asked often enough, or one of them has given it."""
    asked = [
        str(chapter.get("content", "") or "") for chapter in project.get("chapters", [])[:index]
        if any(isinstance(item, str) and line in item for item in (chapter.get("plan") or {}).get("owed") or [])
    ]
    return len(asked) >= ASKED_AT_MOST or any(len(_telling(line) & _telling(text)) >= ANSWERED * len(_telling(line)) for text in asked)


def asked_aloud(project: dict[str, Any], index: int) -> list[tuple[str, list[int]]]:
    """``(question, chapters)`` for what the book has asked about a thing and not about somebody.

    Asked by the narration itself, or noted as open by two chapters and more.
    What a chapter of its own is to answer is left to that one.
    """
    names, groups = cast_names(project), []

    def bare(text: str) -> set[str]:
        for name in names:
            text = text.replace(name, "")
        return pairs(text)

    planned = [
        bare(str(item.get("question", "") or "")) for item in ((project.get("planning") or {}).get("master") or {}).get("mystery_answers") or [] if isinstance(item, dict)
    ]
    for number, chapter in enumerate(project.get("chapters", [])[:index], start=1):
        noted = [(str(line).strip(), False) for line in (chapter.get("settlement") or {}).get("open_questions") or []]
        aloud = [
            (line.strip(), True) for line in _QUESTION.findall(_SPOKEN.sub("", str(chapter.get("content", "") or ""))) if not _TO_HIMSELF.search(line)
        ]
        for line, by_the_book in [*noted, *aloud]:
            words = bare(line)
            if len(line) < SHORTEST or not _IS_IT_SO.search(line) or _TO_COME.search(line):
                continue
            group = next((
                item for item in groups
                if any(len(words & other) >= SHARED and len(words & other) >= SHARE * min(len(words), len(other)) for other in item["words"])
            ), None)
            if group is None:
                groups.append(group := {"line": line, "words": [], "chapters": [], "aloud": False})
            group["words"].append(words)
            group["chapters"].append(number)
            group["aloud"] = group["aloud"] or by_the_book
    return [
        (group["line"].rstrip("。"), sorted(set(group["chapters"]))) for group in groups
        if (group["aloud"] or len(set(group["chapters"])) > 1)
        and not any(len(words & answer) >= SHARED for words in group["words"] for answer in planned)
    ]


def turn_to_answer(project: dict[str, Any], index: int, route: dict[str, Any] | None) -> str:
    """The line for the planner of a chapter in which an old question can be answered in passing; ``""`` for most of them."""
    return _of_somebody(project, index, route) or _of_a_thing(project, index, route)


def _of_a_thing(project: dict[str, Any], index: int, route: dict[str, Any] | None) -> str:
    about = _telling(_route_text(route or {}))
    for line, chapters in asked_aloud(project, index):
        gap = index + 1 - chapters[-1]
        if gap >= QUIET and len(_telling(line) & about) >= ABOUT_IT and not _rests(project, index, line):
            return (
                f"{LONG_ASKED}，“{line}”：第{'、'.join(map(str, chapters))}章问起，隔了{gap}章没有再提。这一章写的正是这件事，给出答案，前后连着两三句："
                "是怎样，谁、凭什么知道；从前也有过的，那几回是怎么过来的，为什么没有出事；和前面写过的事对得上"
            )
    target = int(project.get("narrative", {}).get("target_chapters", 0) or 0)
    for thread in project.get("memory", {}).get("plot_threads", []) or [] if target and index + 1 > target - LAST_CHAPTERS else []:
        title = str(thread.get("title", "") or "").strip() if isinstance(thread, dict) else ""
        if not title or thread_tier(thread) != "main" or not _IS_IT_SO.search(title) or _TO_COME.search(title) or _rests(project, index, title):
            continue
        life = thread_lifecycle(project, thread, index)
        if life["status"] in {"closed", "deferred"} or life["due_chapter"] or index + 1 - life["created_chapter"] < QUIET:
            continue
        return (
            f"{LONG_ASKED}，“{title}”：第{life['created_chapter']}章问起，书快写完了，还没有一句话回答。这一章借一个知道的人的嘴，或者一样看得见的东西，"
            "说出为什么，前后连着两三句；从前面写过的事、写死的规矩里来，不另开一场"
        )
    return ""


def _of_somebody(project: dict[str, Any], index: int, route: dict[str, Any] | None) -> str:
    text, names = _route_text(route or {}), card_names(project)
    folded = text.casefold()
    target = int(project.get("narrative", {}).get("target_chapters", 0) or 0)
    last = target > 0 and index + 1 > target - LAST_CHAPTERS
    lead = next(iter(names_of(lead_of(project))), "")
    rested: dict[str, list[tuple[int, int, str]]] = {}
    for thread in project.get("memory", {}).get("plot_threads", []) or []:
        title = str(thread.get("title", "") or "").strip() if isinstance(thread, dict) else ""
        if not _ASKS.search(title) or _rests(project, index, title):
            continue
        life = thread_lifecycle(project, thread, index)
        if life["status"] in {"closed", "deferred"} or life["due_chapter"] or life["dormancy"] < QUIET:
            continue
        about = min((alias for alias in names if alias in title.casefold()), key=title.casefold().index, default="")
        who = names.get(about, "")
        if not who or who == lead:
            continue
        called = [alias for alias, name in names.items() if name == who and alias in folded]
        if any(re.search(re.escape(alias) + _OPENS_UP, folded) for alias in called) or last and called:
            rested.setdefault(who, []).append((life["created_chapter"], life["dormancy"], title))
    if not rested:
        return ""
    who = max(rested, key=lambda name: max(gap for _number, gap, _title in rested[name]))
    asked = sorted(rested[who])[:AT_ONCE]
    return (
        f"{LONG_ASKED}，" + "".join(f"“{title}”" for _number, _gap, title in asked)
        + f"：第{'、'.join(map(str, dict.fromkeys(number for number, _gap, _title in asked)))}章问起，隔了{min(gap for _number, gap, _title in asked)}章没有再提。"
        f"{who}这一章在场，借他要说的话、要做的事带出答案（当时为什么、后来怎样），一两句就够；答案从前面写过的事里来，不另开一场，不添新的旧事"
    )
