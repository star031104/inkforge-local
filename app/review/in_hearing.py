"""What somebody does not know yet is not said in front of him.

The plan had a line of its own for it: the guard on the threshold does not know
that the sheets are the list of names.  He had just been told that they were
scrap paper.  Then a neighbour asked over the guard's head 全页呢, and was told
誊清了，压在砚台下头.  Four critics had the line before them, and all four read
over it.  A fifth was asked for the words in the chapter that come nearest to
the thing, and gave 草纸: the one word that covers it up.

So nobody is asked to find them.  Every line spoken in the chapter that shares a
word with what he does not know, under any name the plan has for the thing, is
laid before the reader, and about each he says who it is spoken to, what the
man beside them had been told before, and what he makes of the two together.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.story.cast import card_names, person_meant
from app.story.evidence import split_draft_units
from app.story.lead_names import seen_by

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Prepare = Callable[[list[dict[str, str]]], list[dict[str, str]]] | None

MOST_LINES = 6
# So many spoken lines are laid before the reader, for one thing and for all of them.
MOST_SAID, MOST_IN_ALL = 5, 16
# A word that so many lines of the chapter have in them tells nothing apart.
COMMON = 7
NOT_TOLD = "当着他说漏了"
BESIDE, TO_HIM, HIS_OWN, AWAY = "他在旁边", "对他说的", "他自己说的", "不在跟前"
HE_KNOWS, CANNOT_TELL = "会明白", "听不出"
_UNKNOWN = r"(?:并|还|尚|仍|也|都|此刻|至此|眼下|这时|现在|依旧|一直)*不(?:知道?|晓得|清楚)(?:道)?"
_WHO = re.compile(rf"^(?P<who>[^，。；：]{{1,20}}?){_UNKNOWN}[：:]?(?P<what>.+)$")
_AND_NOT = re.compile(rf"，?{_UNKNOWN}")
# 只知残字够认十一户, 以为全页在宋九手里: what he does know.
_KNOWS = re.compile(r"，(?:只|以为|当是|还当|而是)")
_SEVERAL = re.compile(r"[、和与及]")
# Words that stand in quotation marks without a stop in them are written on something or only named.
_SPOKEN = re.compile(r"“[^“”]*[。？！…—，、～?!][^“”]*”|「[^「」]*[。？！…—，、～?!][^「」]*」")
_NUMBER = "[〇零一二三四五六七八九十百千万]"
_RUN = re.compile(rf"(?P<number>{_NUMBER}{{2,}})|(?P<words>(?:(?!{_NUMBER}{{2}})[\u4e00-\u9fff])+)")
_LITTLE = re.compile(r"[的了着过是在有不没也还就都又再这那他她它我你己么吗呢什谁怎把被给和与个]")
_ALSO = re.compile(r"计划里说的|就是它|也是它|[（）“”]")
_LINE = re.compile(r"^(K\d+) (.+?)不知道：(.+)$", re.MULTILINE)
_SAID = re.compile(r"^(K\d+)-(\d+) ((?:P\d+-S\d+、?)+) (.+)$", re.MULTILINE)
_TEXT = {"type": "string"}
HEARD_SCHEMA = object_schema({"heard": {"type": "array", "items": object_schema({
    "id": _TEXT, "to": {"type": "string", "enum": [BESIDE, TO_HIM, HIS_OWN, AWAY]}, "told": _TEXT, "gets": _TEXT,
    "verdict": {"type": "string", "enum": [HE_KNOWS, CANNOT_TELL]},
}, ["id", "to", "verdict"])}}, ["heard"])

HEARD_TASK = """【本轮只核对一件事：不该知道的人，有没有在旁边听了去】
下面每个 K 写着：谁，这一章里还不知道什么。底下列的是正文里和这件事沾边的话，每一句都回到正文里看，每一句都要答：
1. to：这句话说出口的时候，这个人在哪里。
- “他在旁边”：话是对别人说的，他就在跟前，听得见。越过他说的，没有避着他说的，都算；
- “对他说的”：话就是说给他听的；
- “他自己说的”：说这句话的就是他；
- “不在跟前”：他不在场，走开了，隔着屋子，或者说话的人压低声音避开了他。
2. told：在这句话以前，关于这件事，别人当面跟他说过什么，抄一句原话；没有说过就留空。
3. gets：他听完这句话，再想想 told 那一句，会明白什么，写一句。
4. verdict：gets 写的就是 K 那件事，或者他由此听出 told 是哄他的，写“会明白”；听了也想不到那上头去，写“听不出”。
这时不用 issues，只输出 JSON：{"heard":[{"id":"K1-1","to":"他在旁边/对他说的/他自己说的/不在跟前","told":"正文原话或者留空","gets":"他会明白什么","verdict":"会明白/听不出"}]}

【谁还不知道什么，正文里有哪些话沾着它】
"""


def kept_from(project: dict[str, Any], chapter: dict[str, Any], draft: str) -> list[dict[str, Any]]:
    """What somebody other than the lead does not know, with the lines of ``draft`` that come near it.

    ``{"id", "who", "what", "said"}``; ``said`` holds ``(numbers of its sentences, the line, the one after it)``.
    """
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    names = card_names(project)
    lead = seen_by(project, plan, names)

    def there(person: str) -> bool:
        return any(alias in draft.casefold() for alias, name in names.items() if name == person) if person in names.values() else person in draft

    found: list[dict[str, Any]] = []

    def keep(who: str, what: str) -> None:
        people = [person for part in _SEVERAL.split(who) if (person := person_meant(names, part.strip()))]
        what = _KNOWS.split(what)[0].strip("，。：: ")
        if len(what) > 3 and not any(name == lead and alias in who.casefold() for alias, name in names.items()) and any(map(there, people)):
            if all((who, what) != (row["who"], row["what"]) for row in found):
                found.append({"who": who, "what": what, "people": {*people, lead}})

    limits = plan.get("knowledge_limits") if isinstance(plan.get("knowledge_limits"), list) else []
    for line in (part.strip() for limit in limits for part in re.split(r"[；。\n]", str(limit or ""))):
        if match := _WHO.match(line):
            for what in _AND_NOT.split(match["what"]):
                keep(match["who"], what)
    for row in plan.get("rounds") if isinstance(plan.get("rounds"), list) else []:
        for item in (row.get("unsaid") or []) if isinstance(row, dict) else []:
            if isinstance(item, dict) and item.get("before") and item.get("what"):
                keep(str(item["before"]), str(item["what"]))
    things = [str(line) for line in plan.get("things") or []] if isinstance(plan.get("things"), list) else []
    said, left = _spoken(draft), MOST_IN_ALL
    rows = []
    for row in found[:MOST_LINES]:
        near = _near(row["what"], said, names, row["people"], things)[:min(MOST_SAID, left)]
        if near:
            left -= len(near)
            rows.append({"id": f"K{len(rows) + 1}", "who": row["who"], "what": row["what"], "said": near})
    return rows


def _spoken(draft: str) -> list[tuple[list[str], str, str]]:
    """Every line somebody says: the numbers of its sentences, its words, and what is said next."""
    units = split_draft_units(draft)
    lines = [
        ([code for code, start, sentence in units if start < match.end() and start + len(sentence) > match.start()], match[0])
        for match in _SPOKEN.finditer(draft)
    ]
    return [(codes, text, lines[place + 1][1] if place + 1 < len(lines) else "") for place, (codes, text) in enumerate(lines)]


def _terms(text: str, names: dict[str, str]) -> set[str]:
    """The words of ``text`` that tell one thing from another; a number counts as a whole, a name under all of its forms."""
    low = text.casefold()
    people = {name for alias, name in names.items() if len(alias) > 1 and alias in low}
    for alias in sorted((alias for alias in names if len(alias) > 1), key=len, reverse=True):
        low = low.replace(alias, "，")
    terms = {alias for alias, name in names.items() if name in people and len(alias) > 1}
    for run in _RUN.finditer(low):
        if run["number"]:
            terms.add(run["number"])
        else:
            terms.update(pair for place in range(len(run["words"]) - 1) if not _LITTLE.search(pair := run["words"][place:place + 2]))
    return terms


def _near(
    what: str, said: list[tuple[list[str], str, str]], names: dict[str, str], known: set[str], things: list[str],
) -> list[tuple[list[str], str, str]]:
    """The lines that have a word in common with ``what``, the nearest ones, in the order of the chapter."""
    own = {alias for alias, name in names.items() if name in known}
    wanted = _terms(what, names) - own
    also: set[str] = set()
    for thing in things:
        called = _terms(_ALSO.sub("，", thing), names) - own
        if len(called & wanted) > 1:
            also |= called - wanted
    spoken = [_terms(text, names) for _codes, text, _next in said]
    often = Counter(term for terms in spoken for term in terms)
    weighed = [
        (2 * len({term for term in terms & wanted if often[term] < COMMON}) + len({term for term in terms & also if often[term] < COMMON}), place)
        for place, terms in enumerate(spoken)
    ]
    # The most telling ones first; of two that tell as much, the earlier.
    best = sorted((place for weight, place in weighed if weight), key=lambda place: (-weighed[place][0], place))[:MOST_SAID]
    return [said[place] for place in sorted(best)]


def render_kept(rows: list[dict[str, Any]]) -> str:
    """The numbered lines as they go to whoever answers them; ``_kept`` reads them back."""
    return "\n".join(line for row in rows for line in (
        f"{row['id']} {row['who']}不知道：{row['what']}",
        *(
            f"{row['id']}-{number} {'、'.join(codes[:3])} {text}" + (f"；接着有人说：{after}" if after else "")
            for number, (codes, text, after) in enumerate(row["said"], 1)
        ),
    ))


def _kept(block: str) -> dict[str, dict[str, Any]]:
    """``{"K1-1": {"who", "what", "units", "text"}}`` of a rendered block."""
    about = {code: (who, what) for code, who, what in _LINE.findall(block)}
    return {
        f"{code}-{number}": {"who": about[code][0], "what": about[code][1], "units": units.split("、"), "text": text.split("；接着有人说：")[0]}
        for code, number, units, text in _SAID.findall(block) if code in about
    }


def _answered(block: str) -> Callable[[dict[str, Any]], None]:
    rows = _kept(block)

    def check(answer: dict[str, Any]) -> None:
        heard = {str(item.get("id", "")).strip().upper() for item in answer.get("heard") or [] if isinstance(item, dict)}
        if missing := [code for code in rows if code not in heard]:
            raise ValueError(f"{'、'.join(missing[:6])} 没有回答，列出来的每一句都要答")

    return check


def said_before_him(answer: dict[str, Any], block: str) -> list[dict[str, Any]]:
    """The lines that gave it away to somebody who stood by, as findings of the audit; one of them for each thing."""
    rows, found = _kept(block), []
    for item in answer.get("heard") or []:
        row = rows.get(str(item.get("id", "")).strip().upper()) if isinstance(item, dict) else None
        if not row or item.get("to") != BESIDE or item.get("verdict") != HE_KNOWS:
            continue
        if any(earlier["evidence_ids"] == row["units"] or earlier["authority_evidence"].endswith(row["what"]) for earlier in found):
            continue
        told, gets = str(item.get("told") or "").strip(" “”\"「」"), str(item.get("gets") or "").strip(" 。")
        found.append({
            "checker": "character", "category": f"人物记忆与能力/{NOT_TOLD}", "severity": "medium",
            "message": f"{row['text'][:42]}是当着{row['who']}说的，他在旁边听得见" + (f"，先前跟他说的是“{told[:24]}”" if told else "")
            + (f"，这一来他就明白了：{gets[:50]}" if gets else "") + f"。可这一章里他还不知道{row['what'][:40]}",
            "suggestion": f"{row['who']}在跟前时，这句话换成他听不出来的半句，或者用眼神、手势带过；要紧的话等他不在跟前再说"[:160],
            "evidence_ids": row["units"], "evidence": [], "authority_evidence": f"{row['who']}不知道：{row['what']}", "transition": "无",
            "reason": "逐句核对谁在旁边听见了什么时发现",
        })
    return found


async def listen(
    settings: dict[str, Any], block: str, numbered_draft: str, *, system: str, completion: Completion, prepare: Prepare,
) -> dict[str, Any]:
    """One reader who answers every line; when he fails, that is told and costs nothing else."""
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": f"【候选草稿（每句前为证据编号）】\n{numbered_draft}"},
        {"role": "user", "content": HEARD_TASK + block},
    ]
    try:
        answer, noted = await completion(
            {**settings, "_critic_budget": "hearing"}, prepare(messages) if prepare is not None else messages,
            temperature=0.1, max_tokens=400 + 130 * len(_kept(block)), timeout_seconds=120,
            validate=_answered(block), schema=HEARD_SCHEMA, workload="critic",
        )
    except Exception as exc:  # noqa: BLE001 - the audit is whole without this reading
        from app.llm.errors import recoverable_model_error

        if not recoverable_model_error(exc):
            raise
        return {"issues": [], "warnings": [f"谁当场听见了什么，没有核对成：{exc}"], "ran": 1, "report": [{"checker": "hearing", "status": "failed", "issues": 0}]}
    issues = said_before_him(answer, block)
    return {"issues": issues, "warnings": list(noted), "ran": 1, "report": [{"checker": "hearing", "status": "completed", "issues": len(issues)}]}
