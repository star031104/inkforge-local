"""Why the man in the way does it, from his own mouth, once.

韩敬斋 had a reason that stands: with the true number reported the court stops the money for the dyke, and with the dyke
unmended more people drown.  It stood in the plan of the book, on his card and beside three of the answers.  He was in
the way in nine chapters, and in twenty-seven nobody heard the word 银子 from him: he had rules and dates to say, and
whoever read the book took him for a rule with a face.  The author had asked for the opposite in so many words.

So the program reads the pages.  As long as the reader has heard nothing of it, a chapter in which he stands in the way
himself is asked for one sentence of what he is afraid for, without what he hides; and the one in which he owns up, for
the reason.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.cast import names_of
from app.story.lead_names import lead_of
from app.story.told_since import content_pairs

HIS_REASON = "他自己的道理"
_WHY = re.compile(r"会|就|便|怕|免得|为了|因|一旦|否则|才能|不然|保住|下次|下回|来年|往后")
_OWNS_UP = r"[^。；！？\n]{0,24}?(?:认下|认了|认数|认罪|认账|承认|招认|供认|自认|坦白|供出|交底)"
# 韩敬斋带两名塘丁堵在台阶下 is he himself; 韩敬斋差役立在阶下, 照韩敬斋令 and 韩敬斋留话 are not.
_ACTS = r"(?:^|[，；。：\n])\s*{name}(?!的?(?:令|命令|吩咐|留[下话]|传话|差役|手下|手里|案匣))"
_NUMBER = re.compile(r"[零〇一二两三四五六七八九十百千万]")
_CLAUSE = re.compile(r"[，。；！？\n]")
_SENTENCE = re.compile(r"[。；！？\n]")
_QUOTE = re.compile(r"“[^“”]*”|「[^「」]*」")
# So many pairs of his reason close together are the reason, so many of them half of it.
SAID, HALF_SAID = 4, 2
WINDOW = 3
# He is known by then, and has stood there without a word of it long enough to be taken for a rule with a face.
MET, THERE = 4, 3
ASKED_AT_MOST, RESTS = 3, 2
_OWNED = "这一章他认下来"
STANCE_CHARS = 60


def _reason_of(project: dict[str, Any], who: str) -> str:
    rows = ((project.get("planning") or {}).get("master") or {}).get("reasons") or []
    return next((str(row).partition("：")[2].strip() for row in rows if str(row).partition("：")[0].strip() == who), "")


def why_pairs(reason: str, names: list[str]) -> set[str]:
    """The words of the clauses that say why, without numbers and names; of all of it where none does."""
    for name in names:
        reason = reason.replace(name, "，")
    clauses = [clause for clause in _CLAUSE.split(reason) if clause.strip()]
    told = [clause for clause in clauses if _WHY.search(clause)] or clauses
    return {pair for clause in told for pair in content_pairs(clause) if not _NUMBER.search(pair)}


def most_said(text: str, why: set[str]) -> int:
    """How much of ``why`` stands close together in ``text``."""
    pages = [line for line in str(text or "").split("\n") if line.strip()]
    return max((len(why & content_pairs("\n".join(pages[place:place + WINDOW]))) for place in range(len(pages))), default=0)


def reason_words(project: dict[str, Any], line: str) -> tuple[list[str], set[str], int]:
    """``(his names, the words of his reason, how many of them make it heard)`` for a line this module has written."""
    who = line.partition("，")[2].partition("：")[0]
    person = next((item for item in project.get("characters", []) or [] if isinstance(item, dict) and item.get("name") == who), {})
    names = names_of(person) or [who]
    return names, why_pairs(_reason_of(project, who), names), SAID if _OWNED in line else HALF_SAID


def only_reasons(owed: Any) -> list[str]:
    """Who gives his reason in this chapter and does not own up to what he has done, by the lines this module has written.

    朝廷的银子只认太平账, 韩敬斋 says in front of the prefect to stop the lead; that was taken for a secret coming out, the lead was to
    ask 那压着不报，死的人就少了, he to answer 账上少，银子才拨得下来, and the next chapter, in which he owns up, had nothing left to say.
    """
    lines = [str(line) for line in owed] if isinstance(owed, list) else []
    return [line.partition("，")[2].partition("：")[0] for line in lines if line.startswith(HIS_REASON) and _OWNED not in line]


def _stance(person: dict[str, Any], why: set[str]) -> str:
    """What he is afraid for, out of the clauses of his card that have nothing of the deed in them."""
    clauses = [
        clause.strip() for key in ("fears", "values") for clause in _CLAUSE.split(str(person.get(key, "") or ""))
        if len(content_pairs(clause) & why) >= HALF_SAID and not _NUMBER.search(clause)
    ]
    kept: list[str] = []
    for clause in dict.fromkeys(clauses):
        if sum(map(len, kept)) + len(clause) <= STANCE_CHARS:
            kept.append(clause)
    return "，".join(kept)


def his_reason(project: dict[str, Any], index: int, route: dict[str, Any] | None, obstacles: list[str] | None = None) -> str:
    """The line for a chapter in which the reader is to hear why somebody does it; ``""`` for most of them.

    That he owns up in it the route says.  Whether he is in the way in person only the scenes do, ``obstacles``: a clerk
    keeps a cupboard shut by his order as well.
    """
    route = route if isinstance(route, dict) else {}
    kept = "\n".join(map(str, route["must_keep"])) if isinstance(route.get("must_keep"), list) else ""
    whole = "\n".join(str(route.get(key) or "") for key in ("goal", "conflict", "turning_point", "ending_hook", "reader_learns"))
    chapters = [item for item in project.get("chapters", [])[:index] if isinstance(item, dict)]
    lead = set(names_of(lead_of(project)))
    for person in project.get("characters", []) or []:
        names = names_of(person) if isinstance(person, dict) else []
        if not names or names[0] in lead or not (reason := _reason_of(project, names[0])):
            continue
        owns_up = any(re.search(re.escape(name) + _OWNS_UP, whole) for name in names)
        in_the_way = any(re.search(_ACTS.format(name=re.escape(name)), line) for line in obstacles or [] for name in names)
        why, pages = why_pairs(reason, names), [str(item.get("content") or "") for item in chapters]
        # The plan of the volume has him say it here: what is planned and not written is what this module is about.
        planned = any(name in line and most_said(line, why) >= HALF_SAID for line in _SENTENCE.split(f"{route.get('conflict') or ''}\n{kept}") for name in names)
        if not (owns_up or in_the_way or planned):
            continue
        heard = max((most_said(text, why) for text in pages), default=0)
        asked = [
            place for place, item in enumerate(chapters)
            if any(str(line).startswith(f"{HIS_REASON}，{names[0]}") for line in ((item.get("plan") or {}).get("owed") or []))
        ]
        if len(why) < SAID or heard >= (SAID if owns_up else HALF_SAID):
            continue
        if owns_up:
            return (
                f"{HIS_REASON}，{names[0]}：读者还没有听他说过为什么（{reason.rstrip('。')}）。{_OWNED}，让他自己把这个缘故说出口，"
                "用他自己的话，几句就够，要站得住；旁白不替他解释"
            )
        met = sum(sum(_QUOTE.sub("", text).count(name) for name in names) >= THERE for text in pages)
        if met < MET and not planned or len(asked) >= ASKED_AT_MOST or asked and index - asked[-1] <= RESTS:
            continue
        stance = _stance(person, why)
        return (
            f"{HIS_REASON}，{names[0]}：他拦了这么久，说出口的都是规矩和数目，读者还没有听他说过自己顾着什么"
            + (f"（{stance}）" if stance else "（照他卡上的底线）")
            + "。这一章他又在拦，借眼前这件事让他用自己的话当面说出一句；旁白不替他解释，也不说破他还瞒着的"
        )
    return ""
