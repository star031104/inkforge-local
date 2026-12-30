"""Why nobody has ever said a word about it, told to the reader and not only to the writer.

The calendar was eleven quarters late, the drum followed the water, and a whole town lived by the tide.  Why nobody minded
stood in the world book from the first day: the clerks copy and do not reckon, the salt people go by the marks on the
stone, and whoever wondered held his tongue for fear of the rod.  Every writer of thirty chapters had it before him, obeyed
it, and told nobody.  A reader who asked how they could all have missed it found no answer on any page.

So it is given to one chapter as something its reader is still to be told, by somebody who meets the thing every day.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.cast import cast_names
from app.story.clauses import clauses, pairs, told

# The world entry that tells why people who see an error every day have never spoken of it.
SILENCE = "为什么一向没有人说破"
UNEXPLAINED = "读者还不明白的"
# The first chapters have the error itself to tell.
OPENING = 3
# So many paragraphs belong together, and so many telling pairs of characters of two of the reasons in them have explained it.
# Of whoever was asked for it, and has said it in a voice of his own, less is wanted.
CLOSE, SAID, ASKED = 4, 4, 2
# A chapter that was asked and did not tell it leaves the next ones in peace, and nobody asks a third time.
GIVEN_LATELY, GIVEN_AT_MOST = 3, 2
# So many pairs of characters in common with what the chapter is about, and it is a good one; after so many chapters any will do.
ABOUT_IT, ANY_FROM = 3, 7
_LITTLE = re.compile(r"[不了的地得着过我你他她它这那从把被在是有也就再来去上下里外一]")
# 谁敢说, 没人提, 只当自己记错, 报上去也没用: why somebody holds his tongue.
_KEPT_STILL = re.compile(
    r"不(?:敢|肯|去|想|愿)[^，。；！？\n]{0,3}(?:说|提|报|问|讲|声张|吭)|没有?人[^，。；！？\n]{0,3}(?:说|提|问|报|讲|吭|信)"
    r"|谁(?:[还又]|也不|都不|敢|肯|会|去|要)[^，。；！？\n]{0,4}(?:说|提|问|报|讲|管|信)|只当|当(?:是|成)自己|[记看听算][错岔]|(?:说|报|讲)(?:了|上去|出去)(?:也|又|没|还)"
    r"|轮不到|管不着|多嘴|少说|惹祸|惹事|挨打|挨[^，。]{0,2}板|懒得"
)


def _entry(project: dict[str, Any]) -> str:
    return next((
        str(item.get("content", "") or "").strip() for item in project.get("world_entries", []) or []
        if isinstance(item, dict) and item.get("title") == SILENCE and item.get("enabled", True)
    ), "")


def _its_own(project: dict[str, Any]) -> list[set[str]]:
    """The clauses of the entry that no other entry tells: 地方只许照抄 is a rule of the book, and no reason to keep still."""
    others = [
        pairs(str(item.get("content", "") or "")) for item in project.get("world_entries", []) or []
        if isinstance(item, dict) and item.get("title") != SILENCE
    ]
    every = clauses(_entry(project))
    return [clause for clause in every if not told(clause, others)] or every


def tells_why(project: dict[str, Any], text: Any, enough: int = SAID) -> bool:
    """Whether somewhere on a page somebody tells what he does about it, and that it is no use to speak.

    盐户 and 水痕 stand on every other page of such a book; next to 只当自己记错 or 谁敢说 they are the explanation.
    """
    own = [{pair for pair in clause if not _LITTLE.search(pair)} for clause in _its_own(project)]
    lines = [line for line in str(text or "").splitlines() if line.strip()]
    for place in range(len(lines) if own else 0):
        page = "。".join(lines[place:place + CLOSE])
        if not _KEPT_STILL.search(page):
            continue
        there = pairs(page)
        found = [shared for clause in own if (shared := len(clause & there))]
        if sum(found) >= enough and (len(found) > 1 or enough < SAID or len(own) == 1):
            return True
    return False


def reason_untold(project: dict[str, Any], index: int) -> str:
    """The entry, as long as none of the first ``index`` chapters has told it."""
    entry = _entry(project)
    return "" if not entry or any(tells_why(project, chapter.get("content")) for chapter in project.get("chapters", [])[:index]) else entry


def why_nobody_spoke(project: dict[str, Any], index: int, *planned: Any) -> str:
    """The line for the planner of the chapter that is to explain it; ``""`` for all the others.

    ``planned`` is what the chapter sets out to do, in the words of its route and its beat.
    """
    if index < OPENING or not _entry(project):
        return ""
    given = [
        number for number, chapter in enumerate(project.get("chapters", [])[:index])
        if any(str(line).startswith(UNEXPLAINED) for line in ((chapter.get("plan") or {}).get("owed") or []))
    ]
    if len(given) >= GIVEN_AT_MOST or given and index - given[-1] <= GIVEN_LATELY:
        return ""
    names, about = cast_names(project), "。".join(str(text or "") for text in planned)
    for name in names:
        about = about.replace(name, "")
    if index + 1 < ANY_FROM and len(set().union(*_its_own(project)) & pairs(about)) < ABOUT_IT:
        return ""
    if not (entry := reason_untold(project, index)):
        return ""
    return (
        f"{UNEXPLAINED}，{SILENCE}：{entry.rstrip('。')}。这些写在设定里，书里一句也没有交代，读者会问：天天碰得到，怎么会没有人看出来？"
        "这一章挑一个天天碰得到它的人，照他自己的活计、用他自己的口气，把他平日怎么应付、为什么不往外说讲出来，前后连着三五句；"
        "上面的话只供参考，不照抄，差多少、错在哪里他说不清"
    )
