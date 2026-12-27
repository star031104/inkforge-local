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
the thing, and lays each beside those that came before it.  The question is who
heard them, and whether what he was told first still stands after the second.
It has his name in it: asked where *he* is when a line is spoken, the reader
wrote 他自己说的 behind all sixteen of them, and took the lead for him.  And it
has words to copy where it had numbers: 听见过哪几句 came back with the numbers
of the paragraphs, and seven right answers out of eight were thrown away.

What it finds is asked about once more, on its own: whether that person was
still there when the line was spoken, and what he did about it.  The second look
at every other finding holds it against the plan, and the plan says 塘丁不知怀里
那叠纸是全页: he had not put the two together, so nothing was wrong.  That is the
fault.  Asked to look up himself where the guard was, the reader copied the
plainest sentence of the chapter, 塘丁在门槛那头坐着，隔着值房，看不见后檐, which
belongs to the night after, six times out of eight.  So the program looks it up:
the last sentence before the line that names him is laid down with the question,
and only what stands between the two is asked for.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Awaitable, Callable
from difflib import SequenceMatcher
from typing import Any

from app.llm.json_schemas import object_schema
from app.review.second_look import CONFIRMED
from app.story.cast import card_names, person_meant
from app.story.evidence import split_draft_units, verify_quote
from app.story.lead_names import seen_by

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Prepare = Callable[[list[dict[str, str]]], list[dict[str, str]]] | None

MOST_LINES = 6
# So many spoken lines are laid before the reader, for one thing and for all of them.
MOST_SAID, MOST_IN_ALL = 5, 16
# A word that so many lines of the chapter have in them tells nothing apart.
COMMON = 7
# So many of the earlier lines stand beside the one that may have given the thing away, and so many of these are asked about.
EARLIER, MOST_ASKED = 3, 10
NOT_TOLD = "当着他说漏了"
BESIDE, TO_HIM, AWAY = "旁听", "对他说", "没听见"
LIED_TO, HOLDS, UNRELATED = "对不上", "对得上", "不相干"
NOTICED, UNNOTICED = "写了", "没写"
HEARS, HEARS_NOT = "听得见", "听不见"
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
_LINE = re.compile(r"^(K\d+) (.+?)(?:（又叫(.+?)）)?不知道：(.+)$", re.MULTILINE)
# What is said out loud, with its marks: a man is named there without being present.
_QUOTED = re.compile(r"“[^“”]*”|「[^「」]*」")
_SAID = re.compile(r"^(K\d+)-(\d+) ((?:P\d+-S\d+、?)+) (.+)$", re.MULTILINE)
_ASKED, _AFTER = "；这是回答：", "；接着有人说："
_TEXT = {"type": "string"}
HEARD_SCHEMA = object_schema({"heard": {"type": "array", "items": object_schema({
    "id": _TEXT, "first": _TEXT, "second": {"type": "string", "enum": [BESIDE, TO_HIM, AWAY]},
    "before": _TEXT, "now": _TEXT, "fits": {"type": "string", "enum": [LIED_TO, HOLDS, UNRELATED]},
    "acts": {"type": "string", "enum": [NOTICED, UNNOTICED]}, "quote": _TEXT,
}, ["id", "first", "second", "before", "now", "fits", "acts", "quote"])}}, ["heard"])

HEARD_TASK = """【本轮只核对一件事：先前瞒过谁的话，后来当着这个人的面露了馅没有】
下面每个 H 写着一个人的名字，“先前”和“后来”是正文里沾着同一件事的话。每个 H 都回到正文里看，照它点的名字答：
1. first：“先前”那几句里，这个人当面听见过的最后一句，照抄。说话时这个人不在场、走开了、隔着屋子，不算听见。一句都没有听见，写“没有”。
2. second：“后来”那一句说出口时，这个人在哪里。话是对别人说的，这个人就在跟前，听得见，写“旁听”；话是对这个人说的，或者就是这个人说的，写“对他说”；这个人不在场、走开了、隔着屋子，写“没听见”。
3. before：这个人听完“先前”，以为那是什么。写一句，开头写这个人的名字。
4. now：这个人又听见“后来”，那到底是什么。写一句，开头写这个人的名字。
5. fits：before 和 now 说的是同一样东西、同一件事，却合不到一起，先前那句成了假话，写“对不上”，用不着这个人把整件事都弄明白；合得到一起，写“对得上”；说的不是一回事，写“不相干”。
6. acts：听见“后来”以后，正文里写没写这个人当场觉出两句合不到一起（停下手、起疑、追问、动手去看）。写了，填“写了”，quote 抄那一句原话；没写，或者这个人只是照旧做手里的事，填“没写”，quote 留空。
这时不用 issues，只输出 JSON：{"heard":[{"id":"H1","first":"先前的原话或者没有","second":"旁听/对他说/没听见","before":"某某以为……","now":"某某……","fits":"对不上/对得上/不相干","acts":"写了/没写","quote":""}]}

【谁听见过哪些话】
"""


SURE_SCHEMA = object_schema({"sure": {"type": "array", "items": object_schema({
    "id": _TEXT, "left": _TEXT, "there": {"type": "string", "enum": [HEARS, HEARS_NOT]}, "acts": {"type": "string", "enum": [NOTICED, UNNOTICED]}, "quote": _TEXT,
}, ["id", "left", "there", "acts", "quote"])}}, ["sure"])

SURE_TASK = """【本轮只核对两件事：话说出口时这个人还在不在跟前，听了以后有没有觉出来】
下面每个 H 写着一个人的名字。“先前”和“后来”是正文里的两句话；“最近”是说“后来”以前，正文最后一回写到这个人的那一句。每个 H 都从“最近”那一句读到“后来”那一句，照它点的名字答：
1. left：这两句之间，正文写没写这个人走开、出去，或者说话的人避开这个人、压低了声音。写了，照抄那一句；没写，写“没有”。“后来”以后的事不算。
2. there：“最近”那一句里这个人就在旁边，中间又没有走开，写“听得见”；说“后来”时这个人不在这里、已经走开、隔着屋子，写“听不见”。
3. acts：“后来”说出口以后，正文里写没写这个人当场觉出两句合不到一起（停下手、起疑、追问、动手去看）。写了，填“写了”，quote 抄那一句原话；没写，或者这个人只是照旧做手里的事，填“没写”，quote 留空。
这时不用 issues，只输出 JSON：{"sure":[{"id":"H1","left":"正文原话或者没有","there":"听得见/听不见","acts":"写了/没写","quote":""}]}

【要核对的】
"""


def kept_from(project: dict[str, Any], chapter: dict[str, Any], draft: str) -> list[dict[str, Any]]:
    """What somebody other than the lead does not know, with the lines of ``draft`` that come near it.

    ``{"id", "who", "also", "what", "said"}``; ``also`` holds the other names the text may have for him, and ``said`` ``(numbers of its sentences, the line, the question it answers, what is said next)``.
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
                also = [alias for alias, name in names.items() if name in people and name != lead and len(alias) > 1 and alias not in who.casefold()]
                found.append({"who": who, "also": also, "what": what, "people": {*people, lead}})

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
            rows.append({"id": f"K{len(rows) + 1}", "who": row["who"], "also": row["also"], "what": row["what"], "said": near})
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
        f"{row['id']} {row['who']}" + (f"（又叫{'、'.join(row['also'])}）" if row["also"] else "") + f"不知道：{row['what']}",
        *(
            f"{row['id']}-{number} {'、'.join(codes[:3])} {text}"
            + (f"{_AFTER}{after}" if after and _question(text) else f"{_ASKED}{asked}" if asked and not _question(text) else "")
            for number, (codes, text, asked, after) in enumerate(row["said"], 1)
        ),
    ))


def _kept(block: str) -> dict[str, dict[str, Any]]:
    """``{"K1-1": {"who", "also", "what", "units", "text"}}`` of a rendered block, in the order of the chapter.

    ``text`` is the line with the answer it got, or with the question it answers.
    """
    about = {code: {"who": who, "also": also.split("、") if also else [], "what": what} for code, who, also, what in _LINE.findall(block)}
    rows = {}
    for code, number, units, line in _SAID.findall(block):
        if code in about:
            text, _, after = line.partition(_AFTER)
            text, _, asked = text.partition(_ASKED)
            rows[f"{code}-{number}"] = {**about[code], "units": units.split("、"), "text": "——".join(part for part in (asked, text, after) if part)}
    return rows


def pairs_of(block: str) -> dict[str, dict[str, Any]]:
    """``{"H1": {"who", "also", "what", "units", "before", "after"}}``: every line with those about the same thing that came before it."""
    rows, pairs = _kept(block), {}
    for code, row in rows.items():
        thing, _, number = code.partition("-")
        # A question and its answer are one exchange, and stand under both of their numbers.
        before = list(dict.fromkeys(
            other["text"] for name, other in rows.items()
            if name.partition("-")[0] == thing and int(name.partition("-")[2]) < int(number) and other["text"] != row["text"]
        ))
        if before and len(pairs) < MOST_ASKED:
            pairs[f"H{len(pairs) + 1}"] = {**row, "before": before[-EARLIER:], "after": row["text"]}
    return pairs


def render_pairs(pairs: dict[str, dict[str, Any]]) -> str:
    """The questions.  What he does not know is left out: with it before them, readers let him hear what was said two rooms away."""
    return "\n".join(line for code, row in pairs.items() for line in (
        f"{code} {row['who']}", *(f"  先前：{text}" for text in row["before"]),
        *([f"  最近（{row['seen'][0]}）：{row['seen'][1]}"] if row.get("seen") else []),
        f"  后来（{'、'.join(row['units'][:2])}）：{row['after']}",
    ))


def last_seen(row: dict[str, Any], draft: str) -> tuple[str, str]:
    """The last sentence that names him, no later than the line itself, with its number; empty where he has not come in yet."""
    narrated = _QUOTED.sub(lambda said: "　" * len(said[0]), draft)
    called, seen = [part.strip().casefold() for part in _SEVERAL.split(row["who"])] + row["also"], ("", "")
    for code, start, sentence in split_draft_units(draft):
        if any(name in narrated[start:start + len(sentence)].casefold() for name in called if name):
            seen = (code, sentence.strip())
        if code == row["units"][-1]:
            return seen
    return ("", "")


def _all_answered(pairs: dict[str, Any], key: str) -> Callable[[dict[str, Any]], None]:
    def check(answer: dict[str, Any]) -> None:
        given = {str(item.get("id", "")).strip().upper() for item in answer.get(key) or [] if isinstance(item, dict)}
        if missing := [code for code in pairs if code not in given]:
            raise ValueError(f"{'、'.join(missing[:6])} 没有回答，每一个 H 都要答")

    return check


def _overheard(written: Any, before: list[str]) -> str:
    """The one of the earlier lines that was copied as the last he heard; empty when he heard none."""
    copied = str(written or "").strip(" 。“”")
    if copied in {"", "没有", "无"}:
        return ""
    return max(reversed(before), key=lambda text: SequenceMatcher(None, copied, text, autojunk=False).ratio())


def _answers(answer: dict[str, Any], key: str) -> dict[str, dict[str, Any]]:
    return {str(item.get("id", "")).strip().upper(): item for item in answer.get(key) or [] if isinstance(item, dict)}


def _spoken_at(units: list[str], draft: str) -> tuple[int, int]:
    """Where the sentences with these numbers begin and end."""
    own = [(start, start + len(sentence)) for code, start, sentence in split_draft_units(draft) if code in units]
    return (min(start for start, _end in own), max(end for _start, end in own)) if own else (-1, -1)


def _sees_through(item: dict[str, Any], units: list[str], draft: str) -> bool:
    """Whether the page has him notice, in words that stand behind the line that gave it away."""
    return item.get("acts") == NOTICED and verify_quote(draft, item.get("quote"))["start"] > _spoken_at(units, draft)[0]


def given_away(answer: dict[str, Any], pairs: dict[str, dict[str, Any]], draft: str) -> dict[str, dict[str, Any]]:
    """``{"H5": finding}`` for the lines that showed somebody he had been lied to, and nobody noticed; one for each line."""
    given, found = _answers(answer, "heard"), {}
    for code, row in pairs.items():
        item = given.get(code, {})
        if item.get("second") != BESIDE or item.get("fits") != LIED_TO:
            continue
        # What he does about it is written down under the next line about the same thing as often as under this one.
        same = [given.get(other, {}) for other, beside in pairs.items() if (beside["who"], beside["what"]) == (row["who"], row["what"])]
        told = _overheard(item.get("first"), row["before"])
        if not told or any(_sees_through(other, row["units"], draft) for other in same) or any(row["units"] == issue["evidence_ids"] for issue in found.values()):
            continue
        thought, now = (str(item.get(key) or "").strip(" 。")[:50] for key in ("before", "now"))
        found[code] = {
            "checker": "character", "category": f"人物记忆与能力/{NOT_TOLD}", "severity": "medium",
            "message": f"先前当着{row['who']}的面说的是{told[:60]}，后来又当着{row['who']}对别人说{row['after'][:60]}，两句对不上：{thought}；"
                       f"{now}。正文里没有写{row['who']}觉出来",
            "suggestion": f"{row['who']}在跟前时，后来这句换成听不出来的半句，或者用眼神、手势带过，等{row['who']}不在跟前再说；要不就写{row['who']}听出来了，有所动作"[:160],
            "evidence_ids": row["units"], "evidence": [], "authority_evidence": told, "transition": "无",
            "reason": "把先前跟这个人说的和后来当着这个人说的放在一起核对时发现",
        }
    return found


def _went(item: dict[str, Any], row: dict[str, Any], draft: str) -> int:
    """1 when the words copied for his leaving do stand between the two sentences, -1 when they are from elsewhere, 0 for none.

    The sentence that has him last is no leaving by itself: whether he is there in it is the other question.
    """
    if str(item.get("left") or "").strip(" 。“”") in {"", "没有", "无", "没写"}:
        return 0
    start, (first, last) = verify_quote(draft, item.get("left"))["start"], _spoken_at([row["seen"][0]], draft)
    return 0 if first <= start < last else 1 if last <= start < _spoken_at(row["units"], draft)[1] else -1


def _between(pairs: dict[str, dict[str, Any]], draft: str) -> Callable[[dict[str, Any]], None]:
    every_one, told = _all_answered(pairs, "sure"), []

    def check(answer: dict[str, Any]) -> None:
        every_one(answer)
        given = _answers(answer, "sure")
        # Said once: words from elsewhere show nothing the second time either.
        if (astray := [code for code, row in pairs.items() if _went(given.get(code, {}), row, draft) < 0]) and not told:
            told.extend(astray)
            raise ValueError(f"{'、'.join(astray)} 的 left 不在“最近”和“后来”之间：只看这两句之间写了什么，没有写他走开就写“没有”，there 照着重新答")

    return check


def borne_out(answer: dict[str, Any], found: dict[str, dict[str, Any]], pairs: dict[str, dict[str, Any]], draft: str) -> list[dict[str, Any]]:
    """The findings that stand: he was there when it was said, and the page has him do nothing about it.

    ``pairs`` as they were asked about, with the sentence that has him last.
    """
    given, sure = _answers(answer, "sure"), []
    for code, row in pairs.items():
        item = given.get(code, {})
        if item.get("there") == HEARS and _went(item, row, draft) < 1 and not _sees_through(item, row["units"], draft):
            sure.append({**found[code], "second_look": CONFIRMED, "second_look_note": f"说这句话时这个人就在跟前：{row['seen'][1][:80]}"})
    return sure


async def listen(
    settings: dict[str, Any], block: str, numbered_draft: str, *, draft: str, system: str, completion: Completion, prepare: Prepare,
) -> dict[str, Any]:
    """One reader who answers for every pair of lines, and once more for what he found; when he fails, that is told and costs nothing else."""
    pairs = pairs_of(block)
    if not pairs:
        return {"issues": [], "warnings": [], "ran": 0, "report": []}
    warnings: list[str] = []

    async def asked(task: str, rows: dict[str, dict[str, Any]], schema: dict[str, Any], check: Callable[[dict[str, Any]], None], each: int) -> dict[str, Any]:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": f"【候选草稿（每句前为证据编号）】\n{numbered_draft}"},
            {"role": "user", "content": task + render_pairs(rows)},
        ]
        answer, noted = await completion(
            {**settings, "_critic_budget": "hearing"}, prepare(messages) if prepare is not None else messages,
            temperature=0.1, max_tokens=300 + each * len(rows), timeout_seconds=120,
            validate=check, schema=schema, workload="critic",
        )
        warnings.extend(noted)
        return answer

    ran = 0
    try:
        ran += 1
        found = given_away(await asked(HEARD_TASK, pairs, HEARD_SCHEMA, _all_answered(pairs, "heard"), 260), pairs, draft)
        # Who has not been named before the line has not come in yet, and there is nothing to ask about.
        there = {code: {**pairs[code], "seen": seen} for code in found if (seen := last_seen(pairs[code], draft))[0]}
        issues: list[dict[str, Any]] = []
        if there:
            ran += 1
            issues = borne_out(await asked(SURE_TASK, there, SURE_SCHEMA, _between(there, draft), 200), found, there, draft)
    except Exception as exc:  # noqa: BLE001 - the audit is whole without this reading
        from app.llm.errors import recoverable_model_error

        if not recoverable_model_error(exc):
            raise
        return {
            "issues": [], "warnings": [*warnings, f"谁当场听见了什么，没有核对成：{exc}"], "ran": ran,
            "report": [{"checker": "hearing", "status": "failed", "issues": 0}],
        }
    return {"issues": issues, "warnings": warnings, "ran": ran, "report": [{"checker": "hearing", "status": "completed", "issues": len(issues)}]}
