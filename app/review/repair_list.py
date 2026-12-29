"""Do what stands on a chapter's repair list, and tick off only what was done.

The review of a volume wrote twelve tasks, the button said 让 AI 自动处理这 12 条
问题, and the refinement read the chapters from the start, mended what it came
upon itself and ticked off all twelve.  Nobody had been given one of them; of
the twelve ticked off before that, ten sentences stood in the book as they had.

Here an editor gets the list first, with the whole chapter in view.  Another
reader is shown for every entry what stood there and what stands there now,
and says whether that is what was asked for.  A third one reads the chapter
from the start and holds every place that was changed against the rest of it:
the old man who had been made to come down the stairs came down them again two
lines on, and somebody who remembered nothing asked who had stepped on his hand.
What is not done, or does not fit, is tried once more, and so is an entry the
editor would not do though the words it quotes stand in the chapter.  After that
an entry is done, or the text is what it was and the entry stays with the reason:
half of a scene moved somewhere else is worse than the scene where it stood.

Chapters behind this one are written, too, and may have said already what an
entry asks for: their lines go with it, and what was written is held against
them (``said_later``).

An entry that is done may have cost a sentence nobody had asked about, or
brought one (``side_by_side``).  That goes round with the second try, and when
it comes to nothing the text of the first one stands.

Then the chapter is judged like any other, and when it no longer passes because
of what was asked for, it stays as it was.

What the author noted while reading goes before the plan of the chapter, so it
is written into the contract that everybody who works on the chapter reads, and
so is what was taken out, whoever asked for it (``app.story.taken_out``).
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any

from app.core.clock import utc_now
from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.llm.together import all_answers
from app.review.chapter_edits import EDITS_FORMAT, ChapterEdit, apply_edits, edit_findings, places_of
from app.review.editorial_workflow import ON_PURPOSE, READER
from app.review.said_later import against_what_follows
from app.review.side_by_side import MOST as AFTERTHOUGHTS
from app.review.side_by_side import not_asked_for, said_twice
from app.story.evidence import split_draft_units, verify_quote
from app.story.taken_out import came_back, what_left

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# So many entries in one go; the rest waits for the next refinement.
MOST = 6
# An entry nobody could do twice waits for the author.
TRIED = 2
OPEN = {"queued", "in_progress"}
# What the author asks of this one refinement, and what the review of a volume or a corrected neighbour asks for.
THIS_TIME = "这次精修的要求"
BY_THE_AUTHOR = {READER, THIS_TIME}
# What the first try did that nobody had asked for: put right in the second, and of no concern to the list.
AFTERWARDS = "改稿带出来的"
NOT_HERE = "本章不用动"
# The one other reason for which an editor may leave an entry: a few changed sentences cannot do it.
WHOLE_SCENES = "要挪动整段"
KEPT_NOTES = 8
SHOWN = 1200

DONE, HALF, NOT_DONE = "做到了", "做了一半", "没做到"
GONE = "已删"
UNCHECKED = "改过了，没有核对成"
BACK_AGAIN = "后来的改动又改回去了"
SPOILED = "照要求改到了，可是改完"
# An editor who has nothing to do here says so in his own words.
_NOT_HERE = re.compile(r"本章不用[动改]|(?:本章|这一章)[^。；]{0,12}(?:保留|不用[动改]|不动|没有要[动改])")
# 仍蹲到石墩侧, 照着念: the words of a request, strewn over sentences nobody had asked about.
_STREWN = re.compile(r"照旧|仍旧|依旧|照样|照着|接着|仍|又")
# Words the rest of the chapter comes back to: so long at least, and so many of them are shown.
CALLED, CALLED_SHOWN = 3, 6
AROUND = 60

ASKED_HEADING = "要求这一章改的"
ASKED_SYSTEM = """你是中文长篇小说的责任编辑。输入是编了号的一章正文，和读完这本书的人要求这一章改的几条。照要求改，别的文字一个字都不动。
做法：
1. 先通读全章，把每一条说的是哪几句找出来再动手。要求里引的原话和正文可能差几个字，照意思找。
2. 要求删、要求压短的，就真的删掉、压短，不换一种说法把同样的事再讲一遍。说压到几个来回、几句，就留够几个，不多删。后面有人接着它说、拿它顶回来的那一句，留着。删掉一段以后，前后两段要接得上：人在哪里、什么时辰、手里拿着什么，都不能断。
3. 要求补一句、换一种写法的，写成动作、说话或者看得见的东西，要像这个人在那时候会说会做的。不写成交代；要求的原话是写给你看的，不搬进正文，更不塞进人物嘴里。
4. 要求里给了两种改法的，挑牵动最少的一种，把它做完整。要求把省下的篇幅用在哪里的，只在那几句上多写一两笔。
5. 一处改了，后面受它牵连的话一起改：换过的数目、东西、谁在场、谁说过什么、谁记得什么、谁已经知道什么，后文不能再照原来的写。日子和数目照正文抄全，是哪个月的就写哪个月。改完把每一处和它前后各三句连起来读一遍，接不上的一起改。没有要求动的句子，连一个“仍”“照旧”也不添。
6. 这一章要做到的事不能改没；换到另一场，开头交代的时辰、地方也不能改没。人物说话的方式、叙述视角、原来的节奏都保持；不添新人物、新情节、新设定。
7. 类别写着“作者”的几条是写书的人自己提的，和这一章要做到的事对不上时，照作者的办。别的几条和它对不上，或者会改掉读者在前面各章已经读到的事的，不改，写进 left。
8. 一条下面列着“后面的章已经写定”的，那几句读者接着就会读到，一个字也不会改。这一章补的、改的，原因、日子、数目、谁在场、谁做了什么，都要和它们说的是一回事；要求里举的例子和它们对不上的，不用那个例子，照它们说的写，不搬它们的原话。
9. 要求里说到别的章、说到规划和设定的，不归你管，只做这一章正文里能做的；这一章没有要动的，写进 left，why 只写“本章不用动”。
10. 要求把整段情节挪到别处、把几场的先后重排，改几句做不成的，一个字都不动，写进 left，why 写“要挪动整段，得由作者来改”。
""" + EDITS_FORMAT

CHECK_SYSTEM = """你核对小说改稿。每一条给你看几样：要求改什么，原来怎么写，现在怎么写；没有列出来的正文一个字都没有动。只看现在的文字照要求做到了没有，一条一条核对。
要求里说到别的章、说到规划和设定的，不归这一章管，不算没有做。要求里引的话现在还在不在正文里，程序已经查过，写在“引的话”那一行，以它为准。
verdict 三选一：
- 做到了：这一章正文里该改的每一件，现在都看得到；
- 做了一半：有一件没有做，或者该删的只删了一部分，或者说压到几个来回，结果全删光了；
- 没做到：改的是别的，或者换了个说法又讲了一遍。
now 从“现在”里原样抄一句最能说明的；要求是删掉，现在真的没有了的，写“已删”。
why：不是“做到了”的，写还差什么，不超过30字；做到了的写空字符串。
只返回 JSON：{"checked":[{"n":1,"now":"原样抄一句","verdict":"做到了","why":""}]}"""

FITS_SYSTEM = """一章小说刚照要求改过几处，别的字都没有动。你从头读一遍现在的全章，只管一件事：改过的地方和没有改的地方，还对不对得上。
改过的每一处都要答：
- around：照字面从它前面一句读到后面一句，读得通写“通”。人已经走开了又站在原处，刚做过的动作又做一遍，东西没有交代就换了手，后一句接的是已经删掉的话，写“不通”。
- again：这一处说到的事，全章别的地方还在哪一句说到：谁做过、谁说过，记得不记得，知道不知道，是哪一天，有几个。原样抄最要紧的一句；真没有就写“没有”。
- agree：这一处和 again 那一句，照字面能同时是真的写“合”，不能写“不合”。日子、数目先各算一遍再比。
- what：“不通”或者“不合”的，写清哪一句和哪一句打架，不超过 40 字；都没有就写空字符串。
删掉、压短的地方，先看“后面还提到”那一行的字眼：后面那一句要靠删掉的话才听得懂，就是“不合”，again 抄后面那一句。
只管改动带出来的；原来就有的毛病、写得好不好，都不报。
只返回 JSON：{"places":[{"n":1,"around":"通","again":"原样抄一句","agree":"合","what":""}]}"""

CLASH_SYSTEM = """一章小说改过几处，有人说改过的地方和正文别处对不上。你来定这话站不站得住。每一条给你看三样：现在的这一处连同前后各一句，他说和它打架的那一句连同前后，他的理由。
照字面读，把自己当成头一回读到这里的读者：
- 读者会停下来，觉得两处不能同时是真的，或者少了一步，人和东西对不上，写“打架”；
- 往下读一两句自己就明白了，或者他说的在给你看的文字里找不到，写“不打架”。
只返回 JSON：{"checked":[{"n":1,"verdict":"打架"}]}"""

_TEXT = {"type": "string"}
FITS_SCHEMA = object_schema({"places": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "around": {"type": "string", "enum": ["通", "不通"]}, "again": _TEXT,
     "agree": {"type": "string", "enum": ["合", "不合"]}, "what": _TEXT},
    ["n", "around", "again", "agree", "what"],
)}}, ["places"])
CLASH, NO_CLASH = "打架", "不打架"
CLASH_SCHEMA = object_schema({"checked": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "verdict": {"type": "string", "enum": [CLASH, NO_CLASH]}}, ["n", "verdict"],
)}}, ["checked"])
CHECK_SCHEMA = object_schema({"checked": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "now": _TEXT, "verdict": {"type": "string", "enum": [DONE, HALF, NOT_DONE]}, "why": _TEXT},
    ["n", "now", "verdict", "why"],
)}}, ["checked"])
_QUOTED = re.compile(r"[“「]([^”」]{5,80})[”」]")
_NAMED = re.compile(r"第\s*\d{1,3}\s*章")
_LEAVE_IT = r"第\s*{number}\s*章[^。；]{{0,16}}(?:保留|留着|不动|不用[动改])"
_MARKS = re.compile(r"\W+")
_SPACE = re.compile(r"\s+")


@dataclass
class Carried:
    """The chapter with its list done: ``done`` and ``left`` are entries, with ``now`` and ``was`` or with ``why``."""

    draft: str
    done: list[dict[str, Any]] = field(default_factory=list)
    left: list[dict[str, Any]] = field(default_factory=list)

    @property
    def asked(self) -> bool:
        """Whether there was anything on the list."""
        return bool(self.done or self.left)

    @property
    def notes(self) -> list[str]:
        """What the author asked for and got, in his words."""
        return [str(item["message"]) for item in self.done if item.get("source") in BY_THE_AUTHOR and item.get("now")]

    @property
    def taken_out(self) -> list[str]:
        """What the chapter tells nowhere any more, because somebody asked for it."""
        return [passage for item in self.done if item.get("now") == GONE and (passage := what_left(item["was"], self.draft))]


def _packed(text: Any) -> str:
    return _SPACE.sub("", str(text or ""))


def on_the_list(project: dict[str, Any], chapter_id: str) -> list[dict[str, Any]]:
    """The open entries of a chapter that somebody put there on purpose."""
    return [
        item for item in project.get("repair_queue", []) or []
        if isinstance(item, dict) and str(item.get("chapter_id", "")) == chapter_id
        and item.get("source") in ON_PURPOSE and str(item.get("status", "queued")) in OPEN
    ]


def worth_another_try(item: dict[str, Any]) -> bool:
    """Whether a refinement that looks for work itself should take up this entry."""
    return item.get("source") not in ON_PURPOSE or int(item.get("tried", 0) or 0) < TRIED


def asked_for(project: dict[str, Any], chapter_id: str, this_time: str = "") -> list[dict[str, Any]]:
    """What the editor of a chapter is given: the author's own wishes first, then the heaviest."""
    weight = {"high": 0, "medium": 1}
    listed = sorted(
        on_the_list(project, chapter_id),
        key=lambda item: (item.get("source") != READER, int(item.get("tried", 0) or 0) >= TRIED, weight.get(str(item.get("severity", "")), 2)),
    )
    now = [{"id": "", "source": THIS_TIME, "severity": "high", "category": THIS_TIME, "message": this_time.strip()}] if this_time.strip() else []
    return [*now, *listed][:MOST]


def _finding(draft: str, item: dict[str, Any]) -> dict[str, Any]:
    """An entry the way the editor reads it, with the sentences it quotes."""
    message = str(item.get("message", "")).strip()
    evidence = item.get("evidence") if isinstance(item.get("evidence"), list) else []
    quotes = [{"quote": quote} for quote in _QUOTED.findall(message)]
    return {
        "severity": "high" if item.get("severity") == "high" or item.get("source") in BY_THE_AUTHOR else "medium",
        "category": "作者" if item.get("source") in BY_THE_AUTHOR else str(item.get("category") or item.get("source")),
        "message": message, "suggestion": str(item.get("suggestion", "") or "").strip(),
        "authority": "", "later": item["later"] if isinstance(item.get("later"), list) else [],
        "ids": places_of(draft, split_draft_units(draft), {"evidence": [*evidence, *quotes]}), "short": str(item.get("why", "") or ""),
        "refused": str(item.get("refused", "") or ""), "standing": str(item.get("standing", "") or ""),
    }


def _pairs(edit: ChapterEdit, number: int) -> list[tuple[str, str]]:
    return [(str(row["was"]), str(row["text"])) for row in edit.rows if number in row["n"]]


def _quotes_now(item: dict[str, Any], old: str, new: str) -> str:
    """Whether the words a request quotes stand in the chapter: its reader is shown only what was changed.

    A line was to go from one of two places, and went; the other was right where
    it was, and nobody could tell.
    """
    said = []
    for quote in dict.fromkeys(_QUOTED.findall(str(item["message"]))):
        place = verify_quote(old, quote)
        now = _packed(place["quote"]).strip("。，…") in _packed(new)
        said.append(f"“{quote[:40]}”" + (
            ("还在" if now else "已经没有了") if place["verified"] else "现在写上了" if now else "这一章里本来就没有这一句"
        ))
    return f"\n引的话：{'；'.join(said[:MOST])}" if said else ""


def _shown(number: int, item: dict[str, Any], pairs: list[tuple[str, str]], old: str, new: str) -> str:
    was, now = ("\n……\n".join(side.strip() for side in sides if side.strip())[:SHOWN] for sides in zip(*pairs))
    return f"【{number}】要求：{item['message']}\n原来：\n{was}\n现在：\n{now or '（整个删掉了）'}{_quotes_now(item, old, new)}"


def _really(now: str, pairs: list[tuple[str, str]], draft: str) -> bool:
    """Whether what the reader points at is there: words of the new text, or a gap where there were some."""
    if now == GONE:
        return any(len(_packed(new)) < len(_packed(old)) for old, new in pairs)
    return len(_packed(now)) >= 4 and _packed(now).strip("“”「」") in _packed(draft)


async def _checked(
    items: list[dict[str, Any]], draft: str, edit: ChapterEdit, naming: str, settings: dict[str, Any], completion: Completion
) -> dict[int, tuple[str, str, str]]:
    """``{number: (verdict, what shows it, what is missing)}`` for the entries something was changed for."""
    changed = {number: pairs for number in range(1, len(items) + 1) if (pairs := _pairs(edit, number))}
    found: dict[int, tuple[str, str, str]] = {}
    if not changed:
        return found

    def validate(result: dict[str, Any]) -> None:
        rows = {row.get("n"): row for row in result.get("checked") or [] if isinstance(row, dict)}
        problems = []
        for number, pairs in changed.items():
            row = rows.get(number) or {}
            verdict, now = str(row.get("verdict", "")), str(row.get("now", "") or "").strip()
            if verdict not in (DONE, HALF, NOT_DONE):
                problems.append(f"第 {number} 条没有核对")
            elif verdict == DONE and not _really(now, pairs, edit.draft):
                problems.append(f"第 {number} 条的 now 不是现在正文里的原话；真的删掉了才写“{GONE}”")
            else:
                found[number] = (verdict, now, str(row.get("why", "") or "").strip()[:60])
        if problems:
            raise ValueError("；".join(problems[:4]))

    shown = [_shown(number, items[number - 1], pairs, draft, edit.draft) for number, pairs in changed.items()]
    try:
        await completion(
            settings,
            [{"role": "system", "content": CHECK_SYSTEM}, {"role": "user", "content": "\n\n".join(part for part in (naming, *shown) if part)}],
            temperature=0.1, max_tokens=300 + 150 * len(changed), timeout_seconds=180, workload="audit", schema=CHECK_SCHEMA,
            validate=validate, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - what nobody has checked stays on the list
        if not recoverable_model_error(exc):
            raise
    return {number: found.get(number, (HALF, "", UNCHECKED)) for number in changed}


def _neighbours(draft: str, rows: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """The sentence before every changed place and the one after it, as they read now."""
    units = split_draft_units(draft)
    changed = {place: row for row in rows for place in range(row["first"], row["last"] + 1)}

    def beside(place: int, step: int) -> str:
        while 0 <= place < len(units):
            row = changed.get(place)
            if row is None:
                return units[place][2].strip()
            if row["text"].strip():
                return split_draft_units(row["text"])[min(step, 0)][2].strip()
            place = (row["first"] if step < 0 else row["last"]) + step
        return ""

    return [(beside(row["first"] - 1, -1), beside(row["last"] + 1, 1)) for row in rows]


def _called_later(was: str, now: str, before: str, after: str) -> list[tuple[str, str]]:
    """``(words, sentence)``: what went out with ``was`` and is spoken of again in ``after``, the longest first.

    字歪，认得 answers 他的字 only as long as somebody has said whose hand it was.
    """
    later, known = _packed(after), _packed(before) + "\n" + _packed(now)
    found: list[str] = []
    for piece in _MARKS.split(_packed(was)):
        place = 0
        while place + CALLED <= len(piece):
            size = next((size for size in range(len(piece) - place, CALLED - 1, -1) if piece[place:place + size] in later), 0)
            if size and piece[place:place + size] not in known:
                found.append(piece[place:place + size])
            place += size or 1
    sentences = [sentence.strip() for _id, _start, sentence in split_draft_units(after)]
    return [
        (words, next(sentence for sentence in sentences if words in _packed(sentence))[:AROUND])
        for words in sorted(dict.fromkeys(found), key=len, reverse=True)[:CALLED_SHOWN]
        if any(words in _packed(sentence) for sentence in sentences)
    ]


def _place(number: int, row: dict[str, Any], beside: tuple[str, str], called: list[tuple[str, str]]) -> str:
    """One changed place the way whoever reads the whole chapter is shown it."""
    return "\n".join(part for part in (
        f"【{number}】前一句：{beside[0][-AROUND:] or '（这是开头）'}",
        f"现在：{row['text'].strip()[:SHOWN] or '（整个删掉了）'}",
        f"后一句：{beside[1][:AROUND] or '（这是结尾）'}",
        f"原来：{str(row['was']).strip()[:SHOWN]}",
        "后面还提到：" + "；".join(f"“{words}”，在“{sentence}”" for words, sentence in called) if called else "",
    ) if part)


async def _at_odds(
    draft: str, edit: ChapterEdit, naming: str, settings: dict[str, Any], completion: Completion
) -> dict[int, str]:
    """``{number: what is wrong}`` for entries whose changes do not fit the rest of the chapter.

    One reader has to find, for every place, the sentence elsewhere that
    speaks of the same thing, and hold the two against each other; what he
    takes for a clash a second one confirms who sees only the two places.
    """
    rows = edit.rows
    if not rows:
        return {}
    stands, places = [], []
    for number, (row, beside) in enumerate(zip(rows, _neighbours(draft, rows)), start=1):
        text = row["text"].strip()
        start = edit.draft.find(text) if text else edit.draft.find(beside[1]) if beside[1] else len(edit.draft)
        start = max(start, 0)
        stands.append((start, start + len(text)))
        places.append(_place(number, row, beside, _called_later(str(row["was"]), text, edit.draft[:start], edit.draft[start + len(text):])))
    doubts: dict[int, tuple[str, str]] = {}

    def validate(result: dict[str, Any]) -> None:
        answers = {answer.get("n"): answer for answer in result.get("places") or [] if isinstance(answer, dict)}
        problems = []
        doubts.clear()
        for number, (start, end) in enumerate(stands, start=1):
            answer = answers.get(number) or {}
            around, agree = str(answer.get("around", "")), str(answer.get("agree", ""))
            again, what = (str(answer.get(key, "") or "").strip() for key in ("again", "what"))
            if around not in ("通", "不通") or agree not in ("合", "不合"):
                problems.append(f"第 {number} 处没有答")
                continue
            place = verify_quote(edit.draft, again) if again and again != "没有" else {"verified": False, "quote": ""}
            if again and again != "没有" and not place["verified"]:
                problems.append(f"第 {number} 处的 again 不是正文里的原话")
            elif place["verified"] and start <= place["start"] < end:
                problems.append(f"第 {number} 处的 again 抄的就是改过的这一句，要抄别的地方的一句")
            if around == "不通" or (agree == "不合" and place["verified"]):
                if what:
                    doubts[number] = (what[:80], str(place["quote"]) if place["verified"] else "")
                else:
                    problems.append(f"第 {number} 处写了“不通”或者“不合”，what 没有写是哪一句和哪一句")
        if problems:
            raise ValueError("；".join(problems[:4]))

    try:
        await completion(
            settings,
            [{"role": "system", "content": FITS_SYSTEM}, {"role": "user", "content": "\n\n".join(part for part in (
                naming, f"【现在的全章】\n{edit.draft}", "【改过的地方】\n" + "\n\n".join(places),
            ) if part)}],
            temperature=0.1, max_tokens=400 + 200 * len(places), timeout_seconds=240, workload="audit", schema=FITS_SCHEMA,
            validate=validate, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - the audit reads the whole chapter after this
        if not recoverable_model_error(exc):
            raise
    clashes = await _confirmed(edit.draft, places, doubts, naming, settings, completion) if doubts else {}
    return {entry: what for number, what in clashes.items() for entry in rows[number - 1]["n"]}


async def _confirmed(
    draft: str, places: list[str], doubts: dict[int, tuple[str, str]], naming: str, settings: dict[str, Any], completion: Completion
) -> dict[int, str]:
    """The doubts that somebody who reads the two places for the first time shares."""
    units = [sentence.strip() for _id, _start, sentence in split_draft_units(draft)]

    def around(quote: str) -> str:
        place = next((number for number, sentence in enumerate(units) if quote and (quote in sentence or sentence in quote)), -1)
        return "".join(units[max(0, place - 1):place + 2]) if place >= 0 else quote

    shown = [
        "\n".join(part for part in (
            f"【{number}】改过的地方\n" + places[number - 1].partition("】")[2],
            f"他说和它打架的：{around(quote)}" if quote else "", f"他的理由：{what}",
        ) if part)
        for number, (what, quote) in doubts.items()
    ]
    verdicts: dict[int, str] = {}

    def validate(result: dict[str, Any]) -> None:
        verdicts.update({row.get("n"): str(row.get("verdict", "")) for row in result.get("checked") or [] if isinstance(row, dict)})
        missing = [str(number) for number in doubts if verdicts.get(number) not in (CLASH, NO_CLASH)]
        if missing:
            raise ValueError(f"第 {'、'.join(missing)} 条没有判")

    try:
        await completion(
            settings,
            [{"role": "system", "content": CLASH_SYSTEM}, {"role": "user", "content": "\n\n".join(part for part in (naming, *shown) if part)}],
            temperature=0.1, max_tokens=300 + 60 * len(doubts), timeout_seconds=180, workload="audit", schema=CLASH_SCHEMA,
            validate=validate, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - the audit reads the whole chapter after this
        if not recoverable_model_error(exc):
            raise
    return {number: what for number, (what, _quote) in doubts.items() if verdicts.get(number) == CLASH}


def _put_in(draft: str, edit: ChapterEdit, rows: list[dict[str, Any]]) -> ChapterEdit:
    """``edit`` with only these ``rows`` of it, or with other words in them."""
    if rows == edit.rows:
        return edit
    text, applied, _problems = apply_edits(draft, rows)
    kept = {row["first"] for row in applied}
    rows = [row for row in rows if row["first"] in kept]
    return replace(edit, draft=text, rows=rows, changed=len(rows))


def _nothing_strewn(draft: str, edit: ChapterEdit) -> ChapterEdit:
    """``edit`` without the sentences that got nothing but a 仍 or a 照旧."""
    def bare(sentence: str) -> str:
        return _STREWN.sub("", _packed(sentence))

    rows = []
    for row in edit.rows:
        old = {bare(sentence): sentence.strip() for _id, _start, sentence in split_draft_units(str(row["was"]))}
        text = row["text"]
        for _id, _start, sentence in split_draft_units(text):
            before = old.get(bare(sentence), "")
            if before and len(_packed(before)) < len(_packed(sentence)):
                text = text.replace(sentence.strip(), before, 1)
        rows.append({**row, "text": text})
    return _put_in(draft, edit, rows)


def _nothing_here(item: dict[str, Any], why: str) -> bool:
    """Whether an entry was left because it asks nothing of this chapter: its words speak of others too."""
    return NOT_HERE in why or bool(_NOT_HERE.search(why)) and bool(_NAMED.search(str(item["message"])))


def _still_there(item: dict[str, Any], draft: str, number: int) -> str:
    """The words an entry quotes that stand in the chapter, unless it says itself that this chapter keeps them.

    Told to put five pages right that are six, the editor of chapter 13 had
    nothing to do here, and the entry was ticked off.
    """
    message = str(item["message"])
    if number and re.search(_LEAVE_IT.format(number=number), message):
        return ""
    return next((quote for quote in _QUOTED.findall(message) if verify_quote(draft, quote)["verified"]), "")


def _afterthoughts(old: str, new: str, asked: str, unasked: list[str]) -> list[dict[str, Any]]:
    """What the first try is to be put right in, the way the editor gets an entry."""
    twice = [
        f"“{words}”现在说了两遍：一遍在“{fresh[:AROUND]}”，一遍在“{other[:AROUND]}”。改稿新写的那一句换个说法，或者去掉重复的半句，另一句不动。"
        for words, fresh, other in said_twice(old, new, asked)
    ]
    return [
        {"id": "", "source": AFTERWARDS, "severity": "medium", "category": AFTERWARDS, "message": message, "why": ""}
        for message in [*twice, *unasked][:AFTERTHOUGHTS]
    ]


async def carry_out(
    title: str, draft: str, items: list[dict[str, Any]], *, settings: dict[str, Any], completion: Completion, contract: str = "",
    naming: str = "", number: int = 0,
) -> Carried:
    """The chapter changed as its list asks, and which entries were done; tried a second time for what was not.

    ``naming`` says who of the people in it is one and the same, ``number`` which chapter it is.
    """
    carried, waiting = Carried(draft), [{**item, "why": ""} for item in items]
    for last in (False, True):
        if not waiting:
            break
        text = carried.draft
        edit = _nothing_strewn(text, await edit_findings(
            title, text, [_finding(text, item) for item in waiting], settings=settings, completion=completion,
            contract=contract, system=ASKED_SYSTEM, heading=ASKED_HEADING, may_leave=True,
        ))
        asked = [str(item["message"]) for item in waiting]
        later = {place: item["later"] for place, item in enumerate(waiting, start=1) if item.get("later")}
        written = [(place, "\n……\n".join(new.strip() for _old, new in _pairs(edit, place))[:SHOWN]) for place in later]
        verdicts, odds, behind, *unasked = await all_answers(settings, [
            partial(_checked, waiting, text, edit, naming, settings, completion), partial(_at_odds, text, edit, naming, settings, completion),
            partial(against_what_follows, written, later, naming, settings, completion),
            *([] if last else [partial(not_asked_for, asked, edit.rows, naming, settings, completion)]),
        ])
        for place, what in odds.items():
            if verdicts[place][2] != UNCHECKED:
                verdicts[place] = (HALF, "", "；".join(part for part in (verdicts[place][2], SPOILED + what) if part))
        for place, what in behind.items():
            why = verdicts.get(place, ("", "", ""))[2]
            verdicts[place] = (HALF, "", "；".join(part for part in (why if why != UNCHECKED else "", what) if part))
        # An entry is done, or not one of the words changed for it alone stays.
        undone = {place for place, (verdict, _now, why) in verdicts.items() if verdict != DONE and why != UNCHECKED}
        carried.draft = _put_in(text, edit, [row for row in edit.rows if not {*row["n"]} <= undone]).draft
        again = []
        for place, item in enumerate(waiting, start=1):
            if item["source"] == AFTERWARDS:
                continue
            verdict, now, why = verdicts.get(place, ("", "", edit.reasons.get(place, "")))
            refused = bool(why) and not verdict
            standing = _still_there(item, text, number) if refused else ""
            nothing_here = refused and _nothing_here(item, why)
            if verdict == DONE:
                carried.done.append({**item, "now": now, "was": [old for old, _new in _pairs(edit, place)]})
            elif nothing_here and not standing:
                carried.done.append({**item, "now": "", "was": [], "why": NOT_HERE})
            elif last or why == UNCHECKED or refused and (WHOLE_SCENES in why or not (nothing_here or item["source"] in BY_THE_AUTHOR)):
                carried.left.append({**item, "why": why or item.get("refused") or "没有改成"})
            elif refused:
                again.append({**item, "why": "", "refused": why, "standing": standing})
            else:
                again.append({**item, "why": why or "没有照要求改", "refused": ""})
        waiting = [*again, *(_afterthoughts(text, carried.draft, "\n".join(asked), [
            line for lines in unasked for line in lines
        ]) if carried.draft != text else [])]
    return carried


def kept_until_the_end(carried: Carried, final: str) -> Carried:
    """The same, for the text the chapter ended up with: a later correction may have put the old words back, or their matter."""
    text = _packed(final)

    def undone(item: dict[str, Any]) -> str:
        if not item.get("now"):
            return ""
        if item["now"] == GONE:
            if all(_packed(old) in text for old in item["was"]):
                return BACK_AGAIN
            elsewhere = came_back(item["was"], carried.draft, final)
            return f"原处删了，后来的改动又在别处写了一遍：“{elsewhere[:AROUND]}”" if elsewhere else ""
        stands = _packed(item["now"]).strip("“”「」") in text or not any(_packed(old) in text for old in item["was"])
        return "" if stands else BACK_AGAIN

    found = [(item, undone(item)) for item in carried.done]
    return Carried(
        final, [item for item, why in found if not why], [*carried.left, *({**item, "why": why} for item, why in found if why)],
    )


def tick_off(project: dict[str, Any], carried: Carried, *, nothing_kept: str = "") -> None:
    """Notes on the list what was done and why the rest was not; ``nothing_kept`` is why the chapter stays as it was."""
    done = {} if nothing_kept else {item["id"]: item for item in carried.done if item.get("id")}
    left = {item["id"]: item for item in (*carried.left, *(carried.done if nothing_kept else [])) if item.get("id")}
    for item in project.get("repair_queue", []) or []:
        if not isinstance(item, dict) or item.get("id") not in {*done, *left}:
            continue
        item["updated_at"] = utc_now()
        if item["id"] in done:
            shown = done[item["id"]]
            item.update(status="resolved", resolved_by="auto-refine", note=str(shown.get("now") or shown.get("why") or "")[:120])
        else:
            item.update(status="queued", tried=int(item.get("tried", 0) or 0) + 1, note=(nothing_kept or str(left[item["id"]]["why"]))[:120])


def list_event(number: int, carried: Carried) -> tuple[str, str]:
    """What was done of the list, for the run log."""
    def shown(items: list[dict[str, Any]]) -> str:
        return "；".join(str(item["message"])[:40] for item in items[:3])

    parts = [f"照清单改好 {len(carried.done)} 条（{shown(carried.done)}）"] if carried.done else []
    if carried.left:
        parts.append(f"{len(carried.left)} 条没有改成，还留在清单上（" + "；".join(
            f"{str(item['message'])[:30]}：{item['why']}" for item in carried.left[:3]
        ) + "）")
    return f"第 {number} 章" + "，".join(parts), "success" if not carried.left else "warning"
