"""A sentence that has lost the ones it led up to.

他在海边测潮测了十四年，一天的数要一格一格排满才肯落笔。簿子也一样，少一行不算翻过。  An editor struck out what was told twice, and of
the paragraph the first eleven characters were left, between two men who talk about the sixty-eighth sheet.  What had gone
was looked at, what had stayed was not: every reader of the finished chapter stumbled over it, and no check had a name for it.

So whoever cuts is told at once when all that is left of a paragraph has nothing to do with what stands around it, and a
page that is read later is searched for a word about somebody's past that comes out of nowhere and leads nowhere.
"""
from __future__ import annotations

import re

from app.story.clauses import pairs

LONGEST = 34
# So many paragraphs before and behind it may be what it belongs to.
AROUND = 3
# Of a paragraph that has lost less than this, the rest still says what it said.
GONE = 0.4
_LITTLE = re.compile(r"[不了的地得着过我你他她它这那从把被在是有也就再来去上下里外一]")
_ENDS = re.compile(r"[。！？!?]")
_SPOKEN = re.compile(r"[“”「」『』]")
# 第八回　辛苦四年经终成泡影 is a heading.
_WHOLE = re.compile(r"[。！？!?…]$")
# What he was for fourteen years, what used to be: it explains something, or it hangs in the air.
_LONG_AGO = re.compile(r"[一二三四五六七八九十百几两\d]+(?:年|个月|辈子)|从前|原本|当年|那年|早年|打小|自小|小时候|年轻时|本来是|向来|一向")

# 他是…的人, 他一直…, 她最怕…: the same, right after a cut.  隔壁有人在劈柴 stands alone very well.
_EXPLAINS = re.compile(rf"^[^，。]{{1,6}}?(?:是|姓|总是?|从来|一直|惯|最[怕恨爱信]|没有?[^，。]{{1,6}}过)|{_LONG_AGO.pattern}")


def _paragraphs(text: str) -> list[str]:
    return [line.strip() for line in str(text or "").splitlines() if line.strip()]


def _lone(rows: list[str], place: int) -> bool:
    """One short sentence of the narration that shares no telling word with the paragraphs around it."""
    line = rows[place]
    if len(line) > LONGEST or _SPOKEN.search(line) or len(_ENDS.findall(line)) > 1:
        return False
    own = {pair for pair in pairs(line) if not _LITTLE.search(pair)}
    around = pairs("\n".join([*rows[max(0, place - AROUND):place], *rows[place + 1:place + 1 + AROUND]]))
    return bool(own) and not own & around


def out_of_nowhere(text: str) -> list[str]:
    """The sentences of a page about somebody's past that nothing before them asks for and nothing behind them takes up."""
    rows = _paragraphs(text)
    return [
        rows[place] for place in range(1, len(rows) - 1)
        if _WHOLE.search(rows[place]) and _LONG_AGO.search(rows[place]) and _SPOKEN.search(rows[place - 1]) and _SPOKEN.search(rows[place + 1]) and _lone(rows, place)
    ]


def stumps(before: str, after: str) -> list[str]:
    """What a cut has left of a paragraph when it belongs to nothing any more."""
    old, rows = _paragraphs(before), _paragraphs(after)
    had = set(old)
    return [
        line for place, line in enumerate(rows)
        if line not in had and 0 < place < len(rows) - 1 and _EXPLAINS.search(line) and _lone(rows, place)
        and any(line.rstrip("。！？") in whole and len(line) <= (1 - GONE) * len(whole) for whole in old)
    ]


def stump_note(line: str) -> str:
    return f"删完以后，这一段只剩“{line}”一句，跟前后的话接不上：连它一起删掉，或者并进它本来接着的那句话里"
