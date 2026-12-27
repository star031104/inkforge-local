"""Let the reader see what a choice costs the one who makes it.

A plan names the choice of a chapter and what is lost by it.  The chapter then
shows him do it and goes on: he hands in the sheet with the false hour, gives
up his key, lays his half of a plate on the stone, and not a word says that he
would rather not.  Six chapters of seventeen did so, and they were the ones a
reader called flat.  So a chapter that has passed is asked one question that
wants a place to point at: where does he weigh it?  Where no such sentence
stands near the choice, a line or two go in before it and nothing else is
touched; the audit reads them like any correction.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from functools import partial
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.llm.together import all_answers
from app.review.chapter_edits import CONTRACT_CHARS
from app.story.evidence import number_draft, split_draft_units

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# How far from the choice the weighing may stand, in paragraphs: 差事丢了，值房住不成 forty paragraphs
# earlier is about another matter, and what he feels when the box is shut on it comes too late.
BEFORE, AFTER = 25, 6
# The line goes in right before the choice, or this many paragraphs earlier.
ROOM = 3
LINE_CHARS = (12, 80)
LOSES_CHARS = 10
# One reader misses the sentence now and then: 灯掉下去，这台口他这辈子别想再近 was there.
READERS = 2
# He does not think of the same loss in every chapter, nor in the same words: 不另抄，眼前省一张纸 and, four
# chapters on, 不递，眼前省这一问 is one mould.
LATELY = 4
SAME_TURN = 3
_ID = re.compile(r"P(\d+)\s*-\s*S(\d+)")
_MARK = "□"
_CLAUSES = re.compile(rf"[^\w{_MARK}]+")
_QUOTED = re.compile(r"“[^”]*”?")
_TOLD = re.compile(r"[他她](?:知道|明白|意识到|清楚|懂得)|心里明白|心中明白")
# 想起宋九收牌时总要压一压衣襟: whoever may remember invents what he remembers.
_RECALLS = re.compile(r"想起|记得|记起|想到从前|当年|那一年")
# The hand that stops above the paper tells nobody what it is loath to lose; 这一笔写上，这页纸就跟别的不一样了 does.
_COMPARES = re.compile(r"就|便|只剩|只要|照样|要是|若是|倘若|不然|省得|往后|从此|再也|由不得|还能|不用|可不|怕")
# 一口气, 一张脸: a single one of something is hardly ever a figure.
_NUMERAL = "零〇一二两三四五六七八九十百千万"
_FIGURE = re.compile(
    rf"(?!一[^\d{_NUMERAL}])[\d{_NUMERAL}]+(?:贯|两|文|元|块|册|张|页|石|斤|亩|户|人|口|刻|更|岁|年|月|日|天|夜|分钟|小时|里|丈|尺)"
)

ASK = """你是小说编辑，只看一件事：这一章里{lead}做出关键选择时，读者看不看得见他知道自己要丢掉什么。
输入是计划里写的关键选择，和编了号的正文。
- choice：正文里他做出这个选择的那一句的编号：开口、动手、写下、交出、转身去了；
- weighs：在这一句前后，写出他心里掂量这件事的那一句的编号：他想到会丢掉什么、舍不得什么、怕连累谁，或者想起一件让他犹豫的事。别人的警告、对话、只写动作和东西的句子、推算数目的句子都不算。没有这样的句子就写“没有”；
- about：weighs 那一句说的是他怕丢掉什么，不超过 15 字；没有就留空。
只输出 JSON：{{"choice":"P3-S2","weighs":"P2-S4","about":""}}"""

PUT_IN = """你是中文长篇小说的定稿编辑。这一章里{lead}做了一个要紧的选择，读者却看不出他知道自己要丢掉什么：事情办了，心里怎么过的没有写。你来补一两句，别的一个字不动。
先想清楚，写进 JSON：
- loses：他这样做，会丢掉哪一样东西、哪一件事，或者连累哪一个人。只挑一样，挑读者在正文里见过、又最疼的那一样，照正文里的叫法写一个词，2 到 8 个字。多写几张、多走几步这样的麻烦不算丢掉什么；
- from：正文里写到它的那一句的编号。
再写 line，补进去的一两句，一共 20 到 60 字，放在他开口、动手以前：
- 写这样做了，那一样会怎么样。只写丢掉的这一头，不写不这样做能省什么事。line 里要有 loses 写的那个词。只写他手停了停、看了一眼，读者看不出他舍不得什么，不算；
- 他这时候还不知道的不写：别人还没有开口要的、下一句才看见的、后来才有的结果；
- 口气、人称和正文的叙述一样，落在实在的东西上；不讲道理，不写“他知道”“他明白”；
- 只用正文已经写过的事；不写他想起从前怎样，不新添人物、数目、日子；和前后几句写的时候、地方、谁在场、他刚说过什么都要合得上；
- 不重复正文里已经写过的话、比方和动作；给了前几章这种时候写的句子，那些事、那些说法和句式都不再用。
before：这一两句插在哪一句前面，写那一句的编号，从“可以插的地方”里挑。插进去以后从上一句读到下一句要顺，不能把一问一答拆开；下一句里的“他”“那张纸”“这个”指的还得是原来那个。
只输出 JSON：{{"loses":"","from":"P1-S1","line":"","before":"P3-S2"}}"""

_TEXT = {"type": "string"}
ASK_SCHEMA = object_schema({"choice": _TEXT, "weighs": _TEXT, "about": _TEXT})
LINE_SCHEMA = object_schema({"loses": _TEXT, "from": _TEXT, "line": _TEXT, "before": _TEXT})


@dataclass(frozen=True)
class Weighed:
    """The chapter, and the words in which he weighs his choice: found in it, or put into it."""

    draft: str
    seen: str = ""
    added: str = ""


def _unit(value: Any) -> str:
    found = _ID.search(str(value or ""))
    return f"P{int(found[1])}-S{int(found[2])}" if found else ""


def _paragraph(unit_id: str) -> int:
    return int(unit_id[1:].split("-", 1)[0])


def _in_speech(draft: str, start: int) -> bool:
    return draft.rfind("“", 0, start) > draft.rfind("”", 0, start)


def lately_weighed(project: dict[str, Any], index: int) -> list[str]:
    """What he thought of when he had to choose in the last chapters."""
    plans = [chapter.get("plan") for chapter in project.get("chapters", [])[max(0, index - LATELY):index]]
    return [said for plan in plans if isinstance(plan, dict) and (said := str(plan.get("weighed", "") or "").strip())]


async def _asked(draft: str, choice: str, lead: str, settings: dict[str, Any], completion: Completion) -> tuple[str, str]:
    """``(where he makes the choice, the sentence in which he weighs it)``; the second is empty when nothing near shows it."""
    units = {unit_id: (start, sentence) for unit_id, start, sentence in split_draft_units(draft)}

    def validate(result: dict[str, Any]) -> None:
        if _unit(result.get("choice")) not in units:
            raise ValueError("choice 要写正文里有的编号，例如 P3-S2")

    answer, _notes = await completion(
        settings,
        [
            {"role": "system", "content": ASK.format(lead=lead)},
            {"role": "user", "content": f"【关键选择】{choice}\n\n【正文】\n{number_draft(draft)}"},
        ],
        temperature=0.1, max_tokens=300, timeout_seconds=240, workload="audit", schema=ASK_SCHEMA, validate=validate, think=CHECK,
    )
    place, weighs = _unit(answer.get("choice")), _unit(answer.get("weighs"))
    if weighs not in units or not -BEFORE <= _paragraph(weighs) - _paragraph(place) <= AFTER:
        return place, ""
    start, sentence = units[weighs]
    # What is said aloud is said to somebody.
    thought = _QUOTED.sub("", f"“{sentence}" if _in_speech(draft, start) else sentence).strip()
    return place, sentence if len(thought) >= 6 else ""


def _turns(text: str, apart: Iterable[str]) -> set[str]:
    """How the clauses of a line begin, those with a person or the thing at stake in front left out."""
    for word in sorted((word for word in apart if word), key=len, reverse=True):
        text = text.replace(word, _MARK)
    return {part[:SAME_TURN] for part in _CLAUSES.split(text) if len(part) >= SAME_TURN and _MARK not in part[:SAME_TURN]}


def _faults(line: str, loses: str, draft: str, known: str, names: Iterable[str], lately: Iterable[str]) -> str:
    """What keeps a new line out before anybody has read it."""
    if not LINE_CHARS[0] <= len(line) <= LINE_CHARS[1]:
        return "line 要 20 到 60 字"
    if "“" in line or "”" in line:
        return "line 写他心里的一比，不是说出口的话，不用引号"
    if not 1 < len(loses) <= LOSES_CHARS or loses not in draft:
        return "loses 要照正文里的叫法写一个词，2 到 8 个字"
    if loses not in line:
        return f"line 里没有写到“{loses}”，读者看不出他舍不得的是它"
    if told := _TOLD.search(line):
        return f"line 里不写“{told[0]}”，直接写他舍不得的那一样"
    if recalled := _RECALLS.search(line):
        return f"line 里不写“{recalled[0]}”，从前的事正文没有写过；写眼前这一样"
    if not _COMPARES.search(line):
        return "line 只写了动作和样子，要写出这样做了，那一样会怎么样"
    if new := next((figure for figure in _FIGURE.findall(line) if figure not in known), ""):
        return f"line 里的“{new}”前文没有，不新添数目和日子"
    if new := next((name for name in names if name in line and name not in known), ""):
        return f"{new}在前文里还没有出现过，换一样"
    if line.rstrip("。！？…") in draft:
        return "line 正文里已经有了，换一句"
    apart = (*names, loses)
    if again := _turns(line, apart) & {turn for said in lately for turn in _turns(said, apart)}:
        return f"“{min(again)}”前几章这种时候已经这样写过，换一种说法和句式"
    return ""


async def show_what_it_costs(
    draft: str,
    choice: str,
    lead: str,
    *,
    settings: dict[str, Any],
    completion: Completion,
    contract: str = "",
    known: str = "",
    names: Iterable[str] = (),
    lately: list[str] | None = None,
    refused: list[str] | None = None,
) -> Weighed:
    """The draft as it is where the reader sees him weigh the choice; else with a line or two before it.

    ``known`` is what the book has said so far, ``names`` are those of all its people, ``refused`` is what was
    wrong with the line that was tried before.
    """
    if len(choice.strip()) < 6:
        return Weighed(draft)
    answers = await all_answers(settings, [partial(_asked, draft, choice, lead, settings, completion)] * READERS)
    if seen := next((sentence for _place, sentence in answers if sentence), ""):
        return Weighed(draft, seen=seen)
    units = split_draft_units(draft)
    order = [unit_id for unit_id, _start, _sentence in units]
    # 我抄 is said long before he bends over the page.
    place = min((place for place, _sentence in answers), key=order.index)
    room = [
        unit_id for unit_id, start, _sentence in units[:order.index(place) + 1]
        if _paragraph(place) - _paragraph(unit_id) <= ROOM and not _in_speech(draft, start)
    ]
    if not room:
        return Weighed(draft)
    said_so_far = f"{known}\n{draft}\n{contract}"

    def validate(result: dict[str, Any]) -> None:
        if _unit(result.get("before")) not in room:
            raise ValueError("before 要从“可以插的地方”里挑一个编号")
        if _unit(result.get("from")) not in order:
            raise ValueError("from 要写正文里写到它的那一句的编号；正文没有写过的不能用")
        line, loses = (str(result.get(key, "") or "").strip() for key in ("line", "loses"))
        if fault := _faults(line, loses.strip("“”"), draft, said_so_far, names, lately or []):
            raise ValueError(fault)

    answer, _notes = await completion(
        settings,
        [
            {"role": "system", "content": PUT_IN.format(lead=lead)},
            {"role": "user", "content": "\n\n".join(part for part in (
                f"【关键选择】{choice}",
                f"【这一章要做到的事】\n{contract.strip()[:CONTRACT_CHARS]}" if contract.strip() else "",
                "【前几章他到了这种时候写的是这些，这一章换一样】\n- " + "\n- ".join(lately) if lately else "",
                "【上一次补的没有采用，因为】\n- " + "\n- ".join(refused) if refused else "",
                f"【可以插的地方】{'、'.join(room)}（他做出选择的是 {place}）",
                f"【正文】\n{number_draft(draft)}",
            ) if part)},
        ],
        temperature=0.5, max_tokens=500, timeout_seconds=240, workload="audit", schema=LINE_SCHEMA, validate=validate, think=CHECK,
    )
    line = str(answer["line"]).strip()
    line += "" if line[-1] in "。！？…" else "。"
    start = next(begin for unit_id, begin, _sentence in units if unit_id == _unit(answer["before"]))
    # Before a paragraph it stands alone, inside one it joins it.
    apart = ("\n\n" if "\n\n" in draft else "\n") if start == 0 or draft[start - 1] == "\n" else ""
    return Weighed(f"{draft[:start]}{line}{apart}{draft[start:]}", added=line)
