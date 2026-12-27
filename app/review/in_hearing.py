"""A lie told to somebody's face is not given away over his head a minute later.

The plan had a line of its own for it: the guard on the threshold does not know
that the sheets are the list of names.  He had just been told that they were
scrap paper.  Then a neighbour asked over the guard's head 全页呢, and was told
誊清了，压在砚台下头.  Four critics had the line before them, and all four read
over it.  A fifth was asked for the words in the chapter that come nearest to
the thing, and gave 草纸: the one word that covers it up.  Shown both lines, and
asked whether he now knows that these are sixty-two households, he answered no,
four times out of four: he had only heard that there is a full list.

So nobody is asked what he knows by now.  The program finds every spoken line
that shares a word with what he does not know, under any name the plan has for
the thing.  The reader says of each who hears it.  Where one was said beside him
and he had heard another before, the two are put side by side, and the question
is only whether the later one shows him that he was lied to.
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
# So many of the earlier lines he heard stand beside the one that was said over his head.
EARLIER = 3
NOT_TOLD = "当着他说漏了"
BESIDE, TO_HIM, HIS_OWN, AWAY = "他在旁边", "对他说的", "他自己说的", "不在跟前"
LIED_TO, HOLDS, UNRELATED = "对不上", "对得上", "不相干"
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
_ASKED, _AFTER = "；这是回答：", "；接着有人说："
_TEXT = {"type": "string"}
HEARD_SCHEMA = object_schema({"heard": {"type": "array", "items": object_schema({
    "id": _TEXT, "to": {"type": "string", "enum": [BESIDE, TO_HIM, HIS_OWN, AWAY]},
}, ["id", "to"])}}, ["heard"])
CAUGHT_SCHEMA = object_schema({"caught": {"type": "array", "items": object_schema({
    "id": _TEXT, "before": _TEXT, "after": _TEXT, "fits": {"type": "string", "enum": [LIED_TO, HOLDS, UNRELATED]}, "acts": _TEXT,
}, ["id", "before", "after", "fits", "acts"])}}, ["caught"])

HEARD_TASK = """【本轮只核对一件事：这些话说出口的时候，这个人在哪里】
下面每个 K 写着一个人的名字，底下列的是正文里的几句话。每一句都回到正文里看，每一句都要答 to：
- “他在旁边”：话是对别人说的，他就在跟前，听得见。越过他说的，没有避着他说的，都算；
- “对他说的”：话就是说给他听的，或者是回答他的；
- “他自己说的”：说这句话的就是他；
- “不在跟前”：他不在场，走开了，隔着屋子，或者说话的人压低声音避开了他。
这时不用 issues，只输出 JSON：{"heard":[{"id":"K1-1","to":"他在旁边/对他说的/他自己说的/不在跟前"}]}

【谁，哪些话】
"""
CAUGHT_TASK = """【本轮只核对一件事：先前跟他说的，和后来当着他的面说的，对不对得上】
下面每个 H 里，“先前”的话他当面听见了，“后来”的话是别人越过他说的，他也听见了。只站在他的位置上想，不管读者知道什么：
1. before：听完“先前”，他以为那是怎么回事，写一句。
2. after：听完“后来”，他又会以为是怎么回事，写一句。
3. fits：两句说的是同一样东西、同一件事，后一句一说，前一句就成了假话，写“对不上”；说的是同一件事，两句都真，写“对得上”；说的不是一回事，写“不相干”。
4. acts：他听完“后来”，正文里有没有写他听出先前那句是假的（起疑、追问、动手去看），抄原话；写的是别的事就留空。
这时不用 issues，只输出 JSON：{"caught":[{"id":"H1","before":"他先前以为","after":"他现在以为","fits":"对不上/对得上/不相干","acts":"正文原话或者留空"}]}

【先前和后来】
"""


def kept_from(project: dict[str, Any], chapter: dict[str, Any], draft: str) -> list[dict[str, Any]]:
    """What somebody other than the lead does not know, with the lines of ``draft`` that come near it.

    ``{"id", "who", "what", "said"}``; ``said`` holds ``(numbers of its sentences, the line, the question it answers, what is said next)``.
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
        # Of one line alone nobody can say that it does not go with what he was told.
        if len(near) > 1:
            left -= len(near)
            rows.append({"id": f"K{len(rows) + 1}", "who": row["who"], "what": row["what"], "said": near})
    return rows


def _spoken(draft: str) -> list[tuple[list[str], str, str, str]]:
    """Every line somebody says: the numbers of its sentences, its words, the question before it and what is said next."""
    units = split_draft_units(draft)
    lines = [
        ([code for code, start, sentence in units if start < match.end() and start + len(sentence) > match.start()], match[0])
        for match in _SPOKEN.finditer(draft)
    ]
    texts = [text for _codes, text in lines]
    return [
        (codes, text, texts[place - 1] if place and _question(texts[place - 1]) else "", texts[place + 1] if place + 1 < len(texts) else "")
        for place, (codes, text) in enumerate(lines)
    ]


def _question(text: str) -> bool:
    return text.rstrip("”」").endswith(("？", "?"))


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
    what: str, said: list[tuple[list[str], str, str, str]], names: dict[str, str], known: set[str], things: list[str],
) -> list[tuple[list[str], str, str, str]]:
    """The lines that have a word in common with ``what``, the nearest ones, in the order of the chapter."""
    own = {alias for alias, name in names.items() if name in known}
    wanted = _terms(what, names) - own
    also: set[str] = set()
    for thing in things:
        called = _terms(_ALSO.sub("，", thing), names) - own
        if len(called & wanted) > 1:
            also |= called - wanted
    spoken = [_terms(text, names) for _codes, text, _asked, _next in said]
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
            f"{row['id']}-{number} {'、'.join(codes[:3])} {text}"
            + (f"{_AFTER}{after}" if after and _question(text) else f"{_ASKED}{asked}" if asked and not _question(text) else "")
            for number, (codes, text, asked, after) in enumerate(row["said"], 1)
        ),
    ))


def _kept(block: str) -> dict[str, dict[str, Any]]:
    """``{"K1-1": {"who", "what", "units", "text"}}`` of a rendered block, in the order of the chapter.

    ``text`` is the line with the answer it got, or with the question it answers.
    """
    about = {code: (who, what) for code, who, what in _LINE.findall(block)}
    rows = {}
    for code, number, units, line in _SAID.findall(block):
        if code in about:
            text, _, after = line.partition(_AFTER)
            text, _, asked = text.partition(_ASKED)
            rows[f"{code}-{number}"] = {
                "who": about[code][0], "what": about[code][1], "units": units.split("、"), "text": "——".join(part for part in (asked, text, after) if part),
            }
    return rows


def _all_answered(rows: dict[str, Any], field: str) -> Callable[[dict[str, Any]], None]:
    def check(answer: dict[str, Any]) -> None:
        given = {str(item.get("id", "")).strip().upper() for item in answer.get(field) or [] if isinstance(item, dict)}
        if missing := [code for code in rows if code not in given]:
            raise ValueError(f"{'、'.join(missing[:6])} 没有回答，列出来的每一条都要答")

    return check


def said_over_his_head(answer: dict[str, Any], block: str) -> dict[str, dict[str, Any]]:
    """``{"H1": {"who", "what", "units", "before", "after"}}``: a line said beside him, and what he had heard of the thing before."""
    rows, heard, pairs = _kept(block), {}, {}
    for item in answer.get("heard") or []:
        if isinstance(item, dict) and (code := str(item.get("id", "")).strip().upper()) in rows:
            heard[code] = str(item.get("to", ""))
    for code, row in rows.items():
        thing = code.split("-")[0]
        before = [earlier for earlier in rows if earlier.split("-")[0] == thing and int(earlier.split("-")[1]) < int(code.split("-")[1])]
        # A question and its answer are one exchange, and stand under both of their numbers.
        told = list(dict.fromkeys(text for earlier in before if heard.get(earlier, AWAY) != AWAY and (text := rows[earlier]["text"]) != row["text"]))
        if heard.get(code) == BESIDE and told:
            pairs[f"H{len(pairs) + 1}"] = {**row, "before": told[-EARLIER:], "after": row["text"]}
    return pairs


def render_pairs(pairs: dict[str, dict[str, Any]]) -> str:
    return "\n".join(line for code, row in pairs.items() for line in (
        f"{code} {row['who']}", *(f"  先前：{text}" for text in row["before"]), f"  后来（{'、'.join(row['units'][:2])}）：{row['after']}",
    ))


def given_away(answer: dict[str, Any], pairs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """The lines that showed somebody he had been lied to, and nobody noticed, as findings of the audit; one for each line."""
    found: list[dict[str, Any]] = []
    for item in answer.get("caught") or []:
        row = pairs.get(str(item.get("id", "")).strip().upper()) if isinstance(item, dict) else None
        if not row or item.get("fits") != LIED_TO or str(item.get("acts") or "").strip(" 无。"):
            continue
        if any(earlier["evidence_ids"] == row["units"] for earlier in found):
            continue
        thought, now = (str(item.get(key) or "").strip(" 。")[:50] for key in ("before", "after"))
        found.append({
            "checker": "character", "category": f"人物记忆与能力/{NOT_TOLD}", "severity": "medium",
            "message": f"先前当着{row['who']}的面说的是{row['before'][-1][:60]}，后来又当着他说{row['after'][:60]}，两句对不上：他先前以为{thought}，"
                       f"这一来就明白{now}。正文里他却没有反应",
            "suggestion": f"{row['who']}在跟前时，后来这句换成他听不出来的半句，或者用眼神、手势带过，等他不在跟前再说；要不就写他听出来了，有所动作"[:160],
            "evidence_ids": row["units"], "evidence": [], "authority_evidence": f"{row['who']}不知道：{row['what']}", "transition": "无",
            "reason": "把先前跟他说的和后来当着他说的放在一起核对时发现",
        })
    return found


async def listen(
    settings: dict[str, Any], block: str, numbered_draft: str, *, system: str, completion: Completion, prepare: Prepare,
) -> dict[str, Any]:
    """One reader who says who hears each line, and what two of them make together; when he fails, that is told and costs nothing else."""
    async def ask(task: str, rows: dict[str, Any], field: str, schema: dict[str, Any], each: int) -> dict[str, Any]:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": f"【候选草稿（每句前为证据编号）】\n{numbered_draft}"},
            {"role": "user", "content": task},
        ]
        answer, warnings = await completion(
            {**settings, "_critic_budget": "hearing"}, prepare(messages) if prepare is not None else messages,
            temperature=0.1, max_tokens=300 + each * len(rows), timeout_seconds=120,
            validate=_all_answered(rows, field), schema=schema, workload="critic",
        )
        noted.extend(warnings)
        return answer

    noted: list[str] = []
    issues: list[dict[str, Any]] = []
    asked = 1
    try:
        pairs = said_over_his_head(await ask(HEARD_TASK + block, _kept(block), "heard", HEARD_SCHEMA, 40), block)
        if pairs:
            asked = 2
            issues = given_away(await ask(CAUGHT_TASK + render_pairs(pairs), pairs, "caught", CAUGHT_SCHEMA, 220), pairs)
    except Exception as exc:  # noqa: BLE001 - the audit is whole without this reading
        from app.llm.errors import recoverable_model_error

        if not recoverable_model_error(exc):
            raise
        return {"issues": [], "warnings": [f"谁当场听见了什么，没有核对成：{exc}"], "ran": asked, "report": [{"checker": "hearing", "status": "failed", "issues": 0}]}
    return {"issues": issues, "warnings": noted, "ran": asked, "report": [{"checker": "hearing", "status": "completed", "issues": len(issues)}]}
