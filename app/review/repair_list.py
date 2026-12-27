"""Do what stands on a chapter's repair list, and tick off only what was done.

The review of a volume wrote twelve tasks, the button said 让 AI 自动处理这 12 条
问题, and the refinement read the chapters from the start, mended what it came
upon itself and ticked off all twelve.  Nobody had been given one of them; of
the twelve ticked off before that, ten sentences stood in the book as they had.

Here an editor gets the list first, with the whole chapter in view.  Another
reader is shown for every entry what stood there and what stands there now,
and says whether that is what was asked for.  What is not done is tried once
more and stays on the list with the reason.  After that the chapter is judged
like any other, and when it no longer passes because of what was asked for, it
stays as it was.

What the author noted while reading goes before the plan of the chapter, so it
is written into the contract that everybody who works on the chapter reads.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.clock import utc_now
from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.review.chapter_edits import EDITS_FORMAT, ChapterEdit, apply_edits, edit_findings, places_of
from app.review.editorial_workflow import ON_PURPOSE, READER
from app.story.evidence import split_draft_units

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# So many entries in one go; the rest waits for the next refinement.
MOST = 6
# An entry nobody could do twice waits for the author.
TRIED = 2
OPEN = {"queued", "in_progress"}
# What the author asks of this one refinement, and what the review of a volume or a corrected neighbour asks for.
THIS_TIME = "这次精修的要求"
BY_THE_AUTHOR = {READER, THIS_TIME}
NOT_HERE = "本章不用动"
KEPT_NOTES = 8
SHOWN = 1200

DONE, HALF, NOT_DONE = "做到了", "做了一半", "没做到"
GONE = "已删"
UNCHECKED = "改过了，没有核对成"

ASKED_HEADING = "要求这一章改的"
ASKED_SYSTEM = """你是中文长篇小说的责任编辑。输入是编了号的一章正文，和读完这本书的人要求这一章改的几条。照要求改，别的文字一个字都不动。
做法：
1. 先通读全章，把每一条说的是哪几句找出来再动手。要求里引的原话和正文可能差几个字，照意思找。
2. 要求删、要求压短的，就真的删掉、压短，不换一种说法把同样的事再讲一遍。删掉一段以后，前后两段要接得上：人在哪里、什么时辰、手里拿着什么，都不能断。
3. 要求补一句、换一种写法的，写成动作、说话或者看得见的东西，要像这个人在那时候会说会做的。不写成交代；要求的原话是写给你看的，不搬进正文，更不塞进人物嘴里。
4. 要求里给了两种改法的，挑牵动最少的一种，把它做完整。要求把省下的篇幅用在哪里的，只在那几句上多写一两笔。
5. 一处改了，后面受它牵连的话一起改：换过的数目、东西、谁在场、谁说过什么、谁已经知道什么，后文不能再照原来的写。改完把每一处和它前后各三句连起来读一遍，接不上的一起改。
6. 这一章要做到的事不能改没；换到另一场，开头交代的时辰、地方也不能改没。人物说话的方式、叙述视角、原来的节奏都保持；不添新人物、新情节、新设定。
7. 类别写着“作者”的几条是写书的人自己提的，和这一章要做到的事对不上时，照作者的办。别的几条和它对不上，或者会改掉读者在前面各章已经读到的事的，不改，写进 left。
8. 要求说的是别的章，这一章没有要动的，也写进 left，why 只写“本章不用动”。
""" + EDITS_FORMAT

CHECK_SYSTEM = """你核对小说改稿。每一条给你看三样：要求改什么，原来怎么写，现在怎么写。只看现在的文字照要求做到了没有，一条一条核对。
verdict 三选一：
- 做到了：要求里说的每一件，现在都看得到；
- 做了一半：有一件没有做，或者该删的只删了一部分；
- 没做到：改的是别的，或者换了个说法又讲了一遍。
now 从“现在”里原样抄一句最能说明的；要求是删掉，现在真的没有了的，写“已删”。
why：不是“做到了”的，写还差什么，不超过30字；做到了的写空字符串。
只返回 JSON：{"checked":[{"n":1,"now":"原样抄一句","verdict":"做到了","why":""}]}"""

_TEXT = {"type": "string"}
CHECK_SCHEMA = object_schema({"checked": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "now": _TEXT, "verdict": {"type": "string", "enum": [DONE, HALF, NOT_DONE]}, "why": _TEXT},
    ["n", "now", "verdict", "why"],
)}}, ["checked"])
_QUOTED = re.compile(r"[“「]([^”」]{5,80})[”」]")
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
        "message": message, "suggestion": str(item.get("suggestion", "") or "").strip(), "authority": "",
        "ids": places_of(draft, split_draft_units(draft), {"evidence": [*evidence, *quotes]}), "short": str(item.get("why", "") or ""),
    }


def _pairs(edit: ChapterEdit, number: int) -> list[tuple[str, str]]:
    return [(str(row["was"]), str(row["text"])) for row in edit.rows if number in row["n"]]


def _shown(number: int, item: dict[str, Any], pairs: list[tuple[str, str]]) -> str:
    was, now = ("\n……\n".join(side.strip() for side in sides if side.strip())[:SHOWN] for sides in zip(*pairs))
    return f"【{number}】要求：{item['message']}\n原来：\n{was}\n现在：\n{now or '（整个删掉了）'}"


def _really(now: str, pairs: list[tuple[str, str]], draft: str) -> bool:
    """Whether what the reader points at is there: words of the new text, or a gap where there were some."""
    if now == GONE:
        return any(len(_packed(new)) < len(_packed(old)) for old, new in pairs)
    return len(_packed(now)) >= 4 and _packed(now).strip("“”「」") in _packed(draft)


async def _checked(
    items: list[dict[str, Any]], edit: ChapterEdit, settings: dict[str, Any], completion: Completion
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

    try:
        await completion(
            settings,
            [
                {"role": "system", "content": CHECK_SYSTEM},
                {"role": "user", "content": "\n\n".join(_shown(number, items[number - 1], pairs) for number, pairs in changed.items())},
            ],
            temperature=0.1, max_tokens=300 + 150 * len(changed), timeout_seconds=180, workload="audit", schema=CHECK_SCHEMA,
            validate=validate, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - what nobody has checked stays on the list
        if not recoverable_model_error(exc):
            raise
    return {number: found.get(number, (HALF, "", UNCHECKED)) for number in changed}


async def carry_out(
    title: str, draft: str, items: list[dict[str, Any]], *, settings: dict[str, Any], completion: Completion, contract: str = ""
) -> Carried:
    """The chapter changed as its list asks, and which entries were done; tried a second time for what was not."""
    carried, waiting = Carried(draft), [{**item, "why": ""} for item in items]
    for last in (False, True):
        if not waiting:
            break
        edit = await edit_findings(
            title, carried.draft, [_finding(carried.draft, item) for item in waiting], settings=settings, completion=completion,
            contract=contract, system=ASKED_SYSTEM, heading=ASKED_HEADING, may_leave=True,
        )
        verdicts = await _checked(waiting, edit, settings, completion)
        missed = {number for number, (verdict, _now, _why) in verdicts.items() if verdict == NOT_DONE}
        # What was changed for an entry and is not what it asked for is taken back.
        sound = [row for row in edit.rows if not {*row["n"]} <= missed]
        carried.draft = edit.draft if len(sound) == len(edit.rows) else apply_edits(carried.draft, sound)[0]
        again = []
        for number, item in enumerate(waiting, start=1):
            verdict, now, why = verdicts.get(number, ("", "", edit.reasons.get(number, "")))
            if verdict == DONE:
                carried.done.append({**item, "now": now, "was": [old for old, _new in _pairs(edit, number)]})
            elif not verdict and NOT_HERE in why:
                carried.done.append({**item, "now": "", "was": [], "why": NOT_HERE})
            elif last or why == UNCHECKED or (why and not verdict):
                carried.left.append({**item, "why": why or "没有改成"})
            else:
                again.append({**item, "why": why or "没有照要求改"})
        waiting = again
    return carried


def kept_until_the_end(carried: Carried, final: str) -> Carried:
    """The same, for the text the chapter ended up with: a later correction may have put the old words back."""
    text = _packed(final)

    def stands(item: dict[str, Any]) -> bool:
        if not item.get("now"):
            return True
        if item["now"] == GONE:
            return not all(_packed(old) in text for old in item["was"])
        return _packed(item["now"]).strip("“”「」") in text or not any(_packed(old) in text for old in item["was"])

    return Carried(
        final, [item for item in carried.done if stands(item)],
        [*carried.left, *({**item, "why": "后来的改动又改回去了"} for item in carried.done if not stands(item))],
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
