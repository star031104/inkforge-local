"""Cut what a finished chapter tells twice, or explains when it has just been seen.

Nothing in the audit asks for less: a memory told again in the last scene, a
page read out a second time, the sentence of the narrator that says what the
man at the desk has just shown by closing the book.  All of it is true, so all
of it passed, and the reader turns the page a little faster.

The first way that was tried let the author write the weakest places anew.
Of eleven passages a blind reader had preferred, four put something in that
was not so: the lead scratched the sum he must hide into the mud before the
whole village.  What was better was nearly always what was gone.  So here an
editor may only strike out.  The program holds him to the words that are
there, a second reader sees both wordings with what stands around them, in
turned order, and a cut stays only when he prefers it both times.

Of the first thirty-three cuts four were wrong.  三千民夫和满城百姓都上塘 had
been said before, thirty paragraphs up, and it was the danger; 孟川往上走 was a
step like any other, and without it the boy who sat on the stairs stood at the
top.  The second reader had found nothing against any of them.  Now he first
names what the longer wording says that the shorter one does not, and reads
across the seam, before he may choose.

Three of the four stayed after that.  三千民夫和满城百姓都上塘 went once more,
three times out of three: it had been said, and that is all a reader of one
chapter can know.  What the whole book has to keep in mind is known to the
program, so a cut that takes it off the page is none.

What comes back in other words, or as three figures told side by side for the
fourth time, the editor passed over: each place is short, and true.  The
program counts, lays those places before him (``said_again``), and he says
which of them stays.

He took his pencil to five of the first six, and the second reader sent three
of the cuts back, each for a good reason: one had taken a sentence too many,
one had been put to the wrong one of the two places.  That was the end of it,
and the chapter kept what everybody had agreed was said too often.  So what is
still told again after the first pass goes back to him once more, one line for
each thing, with what was said against the cuts he had tried.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import partial
from typing import Any

from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.llm.together import all_answers
from app.review.chapter_edits import _splice, apply_edits
from app.review.said_again import Again, said_again
from app.review.stumps import stump_note, stumps
from app.story.anchors import _pairs
from app.writing.measure import FEWEST_CHARS, HANDS_MOST, HUMAN, busiest, measure
from app.story.evidence import number_draft, split_draft_units

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

MOST = 6
# So much of the chapter may go in one pass, and so much of one that is short already: a line or two.
SHARE, SHARE_OF_SHORT = 0.12, 0.03
# A seam may need a few words that were not there: this many, or this part of what is left.
SEAM, SEAM_SHARE = 5, 0.06
# So many sentences on either side of a place are shown with it.
BESIDE = 2
# Less than this is a matter of taste.
WORTH = 6
# So much of a cut that was sent back is shown again.
SHOWN = 120
# Pairs of characters that show a cut speaks of a matter the whole book has to remember.
SHARED = 5
_SIGNS = re.compile(r"\W+")
# He says where the same thing stands.
_ELSEWHERE = re.compile(r"P\d")
# The word that a seam reads on, before or after its reason; 不通 and 韩通判 are none.
_READS_ON = re.compile(r"(?:^|\W)[^\W不没未难断]{0,4}通顺?(?=\W|$)")

_TEXT = {"type": "string"}
CUTS_SCHEMA = object_schema({
    "cuts": {"type": "array", "items": object_schema(
        {"from": _TEXT, "to": _TEXT, "why": _TEXT, "text": _TEXT}, ["from", "to", "why", "text"],
    )},
}, ["cuts"])
NAMED_SCHEMA = object_schema({
    "cuts": {"type": "array", "items": object_schema(
        {"n": {"type": "integer"}, "from": _TEXT, "to": _TEXT, "why": _TEXT, "text": _TEXT}, ["n", "from", "to", "why", "text"],
    )},
}, ["cuts"])
CHOICE_SCHEMA = object_schema({
    "places": {"type": "array", "items": object_schema(
        {"n": {"type": "integer"}, "lost": _TEXT, "seam": _TEXT, "better": {"type": "string", "enum": ["A", "B", "一样"]}},
        ["n", "lost", "seam", "better"],
    )},
}, ["places"])

_STAYS = """不能删的：
- 头一回出现的时辰、日子、数目、名字、规矩、去处，东西在谁手里，谁知道了什么；
- 有多险、人物押上了什么、办不成会怎样。隔得远了，到要紧处再提一遍，不算重复；
- 有人动身、上去、下来、走开、走到跟前，把东西递出去、收起来：删了，人和东西就到不了下一句写的地方；
- 答话。问的可以是人，也可以是人物心里刚起的疑问；
- 他自己掂量轻重的心里话：这件事对他意味着什么、往后会怎样、怕的是哪一样，他怎么想到这一步、为什么这样选。旁白替他把刚做完的动作再解释一遍，才算说破；
- 后文有人回答、有人照着做、又提起来的话和东西。动手以前往后读到底，看有没有哪一句接着它说；
- 看着没有用、往后的章可能用到的东西；
- 查到了、对上了、认出来了的那一下，要紧的一刻前后的停顿，各人说话的口气，一个人对另一个人的心意，全章最有劲的话。
删完把前一句和后一句连起来读：后一句的“他、她、这、那、可、也”靠删掉的那句才知道指谁、转的是什么，就用原来的字把它留住；后一句离了它就没有来处的，连后一句一起圈进来删。剩下的话里提到的“这句、那几行、那个数”，也要还找得到指的是哪一句。接不上就不删。
"""
_EACH = """- from、to：动到的头一句和末一句的编号，圈得越小越好，各处不重叠；
- why：为什么可以删，讲过两遍的写明头一回在哪一句，30字以内；
- text：删完以后这几句剩下的文字。只许用原来的字，次序不变，接不上的地方至多添改三五个字；整处都删就写空字符串。剩下的话要自己说得通：谁说的、说的是什么，读者一看就知道。
"""
CUT_SYSTEM = f"""你是长篇小说的责任编辑，手里只有一支删字的笔。这一章的事实已经有人核过，你不查错，不改写，不添东西，只把删掉以后更有劲的地方删掉。
给了【程序数出来的】，先把那几条一条一条定下来，再从头读到尾找别的：
- 同一个意思说了两回：留跟眼前这件事贴得最紧的那一处，另一处删掉，或者只留它自己才有的那半句；
- 同一组数报了几回：全章至多留两处。头一回量出来、数出来、讲定的那一处写全；后来真有人拿它办事、跟它争的那一处，留用得着的数。中间只是再报一遍、再写一遍、心里再过一遍的，删到只剩动作，或者整句删；
- 每一处都多说了一件新事的，才不动。
- 前面的章写过、这里差不多原样又来一遍的：读者读过了，会跳过去。整句删掉，或者只留它这一回才有的那半句；有意让人想起那一回、拿两回对照的，才不动；
- 他的旧事，这一章没有安排他想起它的：删掉，前后接上就好；他正是因为它才改了主意的那一处，只留一个提头；
- 手上的小动作写得太密的：局面没有因为它变样的，整句删掉；几个动作连在一起的，只留变了样的那一个。东西到了谁手里、放到了哪里，后文用得上的留着。
从头读到尾，找这几种：
1. 讲了两遍的。同一段旧事、同一个道理、同一道算式、同一样东西的样子，这一章前面已经讲过，后面又讲一遍。头一回留着，后一回删到只剩一个提头，或者整句删掉；头一回只是顺口一提，后一回才接着眼前的事、更有劲，就删头一回。
2. 替读者说破的。动作和对话已经让人看明白了，旁白又解释一句这是什么意思、他图的是什么。
3. 挨着的几句是一个意思，或者几个动作是一类（看一眼、停一停、摸一摸），留最准的那一个。
4. 两个人把彼此都知道的事说给对方听，只是为了让读者听见。
5. 一场戏开头和收尾的空镜头：天色、风、站着、看着，没有事，也没有引出事。
{_STAYS}每一处写清楚：
{_EACH}最多 {MOST} 处，合起来不超过全章的一成。没有可删的就返回空数组，不为删而删。
只返回 JSON：{{"cuts":[{{"from":"P3-S2","to":"P3-S4","why":"","text":""}}]}}"""

AGAIN_SYSTEM = f"""你是长篇小说的责任编辑，手里只有一支删字的笔。事实已经有人核过，你不查错，不改写，不添东西。
程序在这一章里数出了几样不止说了一回的东西，列在【程序数出来的】里。读者头一回记住了，到第二回就跳过去。一样一样定：留哪一处，另外的怎么收。
- 同一个意思说了两回：留跟眼前这件事贴得最紧的那一处；另一处整句删掉，或者只留它自己才有的那半句，旧事只留一个提头。
- 同一组数报了几回：头一回量出来、数出来、讲定的那一处写全；后来真有人拿它办事、跟它争的那一处，留用得着的那个数；中间又记一遍、又念一遍、心里又过一遍的，删到只剩那个动作。
- 前面的章写过、这里差不多原样又来一遍的：整句删掉，或者只留它这一回才有的那半句。
- 他的旧事，这一章没有安排他想起它的：整句删掉；他正是因为它才改了主意的那一处，只留一个提头。
- 只圈说重了的那一句，前后的话一个字也不动。
- 给了【没有采用的删法】，就看清楚为什么没有采用：圈得再小一点，多留半句，或者改动另一处。
- 每一处都多说了一件别处没有的事，才都不动。
{_STAYS}【程序数出来的】每一样至少写一行，要动两处就写两行：
- n：是第几样；
{_EACH}- 真的一处也动不得：from、to、text 写空字符串，why 写明每一处各多说了哪一件事。
只返回 JSON：{{"cuts":[{{"n":1,"from":"P3-S2","to":"P3-S2","why":"","text":""}}]}}"""

CHOOSE_SYSTEM = """你是严格的小说主编。一章小说里有几处，每一处有两种写法，多半一长一短，都带着前后各一两句，看得见接缝。谁排在前面是随手定的，和好坏没有关系。先把全章读一遍，再一处一处比。每一处先写两条，再定：
- lost：长的比短的多说了哪一件事。谁动了身、到了哪里，东西到了谁手里，头一回出现的去处和东西，有多险、办不成会怎样，答的是哪一句问话或哪一个疑问，谁对谁的心意，他自己掂量往后会怎样，都算。同一件事就在近处写过的不算，写出是哪一句；括号里注明前面的章写过的，读者读过了，也不算。真的什么都没有多说，写“没有”。
- seam：把短的那一种照字面从前一句读到后一句。“他、她、这、那、可、也”指的是谁、转的是什么？人是怎么到那里的？话是谁说的？说“念完了、数到了、收起来”的，念的、数的、收的是哪一样，前面还在不在？都清楚写“通”，不清楚写明断在哪里。
- better：长的多说了一件事，或者短的断了，就是长的好。多出来的只是把说过的再说一遍、把看明白了的再解释一遍、没有事的空镜头，就是短的好。分不出高下写“一样”。
只输出 JSON，每一处一条：{"places":[{"n":1,"lost":"40字以内","seam":"20字以内","better":"A 或 B 或 一样"}]}"""


@dataclass
class Tighter:
    """The chapter with the cuts put in that were preferred, and what became of the others."""

    draft: str
    kept: list[dict[str, Any]] = field(default_factory=list)
    refused: list[dict[str, Any]] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.kept)


def _size(text: str) -> int:
    return len("".join(text.split()))


def _short(text: str) -> str:
    words = "".join(text.split())
    return words if len(words) <= SHOWN else f"{words[:SHOWN]}……"


def _sent_back(cut: dict[str, Any]) -> str:
    """A cut that was not taken, in one line, with what the second reader had against it."""
    left = f"剩“{_short(cut['new'])}”" if cut["new"].strip() else "一句不留"
    return f"- “{_short(cut['old'])}”删到{left}：{cut['against'] or '两种写法分不出高下'}"


def _added(old: str, new: str) -> int:
    """How many characters of ``new`` do not stand in ``old`` in the same order."""
    before, now = _SIGNS.sub("", old), _SIGNS.sub("", new)
    return len(now) - sum(block.size for block in SequenceMatcher(None, before, now, autojunk=False).get_matching_blocks())


def _wrong(old: str, new: str) -> str:
    """Why a cut is none, or an empty string."""
    if _added(old, new) > max(SEAM, int(SEAM_SHARE * _size(new))):
        return "添了原来没有的话，只许删，不许改写"
    if _size(old) - _size(new) < WORTH:
        return "几乎没有删掉什么，不用写"
    return ""


def _forgotten(old: str, new: str, mind: Sequence[dict[str, Any]]) -> str:
    """The matter of the whole book a cut would take off the page, or an empty string.

    Told twice it may shrink to a word that calls it to mind.  A matter without
    such words is lost with any part of it that is long enough to be known by.
    """
    lost = _pairs(old) - _pairs(new)
    return next((
        str(item["text"]) for item in mind
        if (any(word in old for word in item["words"]) and not any(word in new for word in item["words"]))
        or (not item["words"] and len(lost & _pairs(str(item["text"]))) >= SHARED)
    ), "")


def _brief(title: str, contract: str, mind: Sequence[dict[str, Any]] = ()) -> str:
    parts = [f"【章节】{title}"]
    if contract.strip():
        parts.append(f"【这一章要做到的事，不能删没】\n{contract.strip()[:2400]}")
    if mind:
        parts.append(
            "【全书要读者一直记着的事：正文说到它的地方，前面讲过也不删；同一段旧事整段又讲一遍的，至少留一个提头】\n"
            + "\n".join(f"- {item['text']}" for item in mind)
        )
    return "\n\n".join(parts)


async def marked_cuts(
    title: str, draft: str, *, settings: dict[str, Any], completion: Completion, contract: str = "", least: int = 0,
    mind: Sequence[dict[str, Any]] = (), again: Sequence[Again] = (), sent_back: Sequence[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """What the editor strikes out, as spans of the draft with what is left of them, in the order of the text.

    With ``sent_back``, the cuts nobody wanted, he answers for the things in ``again`` only, for each of them.
    """
    outcome: list[list[dict[str, Any]]] = []
    named = sent_back is not None
    order = {unit: position for position, (unit, _start, _text) in enumerate(split_draft_units(draft))}
    # Where a telling begins the program knows, and it may run on for a sentence or two.
    in_question = {order[unit] + step for item in again for unit, _text in item.places for step in (-1, 0, 1, 2)}

    def asked_for(row: dict[str, Any]) -> bool:
        return not in_question.isdisjoint(range(row["first"], row["last"] + 1))

    def validate(result: dict[str, Any]) -> None:
        cuts = [item for item in result.get("cuts") or [] if isinstance(item, dict)] if isinstance(result.get("cuts"), list) else None
        if cuts is None:
            raise ValueError("字段 cuts 必须是数组")
        passed_over = [str(n) for n in range(1, len(again) + 1) if named and all(item.get("n") != n for item in cuts)]
        cuts = [item for item in cuts if not named or str(item.get("from") or "").strip()]
        _text, rows, problems = apply_edits(draft, [{**item, "n": number} for number, item in enumerate(cuts, start=1)])
        for row in rows:
            row["why"] = " ".join(str(cuts[row["n"][0] - 1].get("why", "")).split())[:60]
        sound, room = [], min(int(SHARE * _size(draft)), max(_size(draft) - least, int(SHARE_OF_SHORT * _size(draft))))
        # Where there is not room for all of them, what is told twice goes before what is only told too plainly.
        for row in sorted(rows, key=lambda row: 0 if asked_for(row) else 1 if _ELSEWHERE.search(row["why"]) else 2):
            old = draft[row["start"]:row["end"]]
            if named and not asked_for(row):
                problems.append(f"{row['name']}：这里没有程序点名的话，不要动")
                continue
            if wrong := _wrong(old, row["text"]):
                problems.append(f"{row['name']}：{wrong}")
                continue
            if left := stumps(draft, f"{draft[:row['start']]}{row['text']}{draft[row['end']:]}"):
                problems.append(f"{row['name']}：{stump_note(left[0])}")
                continue
            if _forgotten(old, row["text"], mind):
                if named:
                    problems.append(f"{row['name']}：这是全书要读者一直记着的事，至少留一个提头")
                continue
            gone = _size(old) - _size(row["text"])
            if gone <= room:
                room -= gone
                sound.append({**row, "old": old})
        outcome.append(sorted(sound[:MOST], key=lambda row: row["start"]))
        if passed_over:
            problems.insert(0, f"【程序数出来的】第 {'、'.join(passed_over)} 样还没有定")
        if problems and len(outcome) == 1:
            raise ValueError("；".join(problems[:4]))

    told = [f"{_brief(title, contract, mind)}\n\n【正文（方括号里是编号，不属于正文）】\n{number_draft(draft)}"]
    if again:
        told.append("【程序数出来的】\n" + "\n".join(f"{number}. {item.line}" for number, item in enumerate(again, start=1)))
    if sent_back:
        told.append("【没有采用的删法】\n" + "\n".join(map(_sent_back, sent_back)))
    try:
        await completion(
            settings,
            [{"role": "system", "content": AGAIN_SYSTEM if named else CUT_SYSTEM}, {"role": "user", "content": "\n\n".join(told)}],
            temperature=0.3, max_tokens=2400, timeout_seconds=240, workload="critic", schema=NAMED_SCHEMA if named else CUTS_SCHEMA,
            validate=validate, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - the chapter is good enough without it
        if not recoverable_model_error(exc):
            raise
    return max(reversed(outcome), key=len, default=[])


def _busy_hands(draft: str) -> list[Again]:
    """The sentences that tell of little but hands, on a page that is full of them.

    To ask for fewer in the next chapter has never taken one off this page.
    """
    if (page := measure(draft)).chars < FEWEST_CHARS or page.hands < HANDS_MOST:
        return []
    places = busiest((unit, text) for unit, _start, text in split_draft_units(draft))
    return [Again(
        f"手上的小动作写得太密，每千字 {page.hands:.0f} 处，人写的小说只有 {HUMAN['hands'][0]} 到 {HUMAN['hands'][1]} 处，最满的是这几句："
        + "；".join(f"{unit}“{_short(text)}”" for unit, text in places), places, alike=False,
    )] if places else []


def _with_gaps(draft: str, rows: list[dict[str, Any]]) -> str:
    text, position = "", 0
    for number, row in enumerate(rows, start=1):
        text += draft[position:row["start"]] + f"\n【第 {number} 处】\n"
        position = row["end"]
    return text + draft[position:]


def _both_ways(draft: str, rows: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """The old and the new wording of every place, with the sentences next to it."""
    units = split_draft_units(draft)

    def around(first: int, last: int) -> tuple[int, int]:
        _id, start, _sentence = units[max(0, first - BESIDE)]
        _id, end, sentence = units[min(len(units) - 1, last + BESIDE)]
        return start, end + len(sentence)

    ways = []
    for row in rows:
        start, end = around(row["first"], row["last"])
        before, after = draft[start:row["start"]], draft[row["end"]:end]
        shorter = before + row["text"] + after if row["text"].strip() or not before.endswith("\n") else before + after.lstrip("\n")
        ways.append((draft[start:end].strip(), shorter.strip()))
    return ways


def _elsewhere(draft: str, row: dict[str, Any], again: Sequence[Again]) -> str:
    """The other sentences that say what is cut here, as the program found them, in this chapter and in those before it."""
    span = {unit for unit, _start, _text in split_draft_units(draft)[row["first"]:row["last"] + 1]}
    meant = [item for item in again if item.alike and any(unit in span for unit, _text in item.places)]
    here = "".join(f"“{_short(text)}”" for text in dict.fromkeys(text for item in meant for unit, text in item.places if unit not in span))
    before = "；".join(dict.fromkeys(item.told for item in meant if item.told))
    return "；".join([*([f"这一章别处还写着：{here}"] if here else []), *([f"前面的章写过，读者读过了：{before}"] if before else [])])


async def preferred(
    title: str, draft: str, rows: list[dict[str, Any]], *, settings: dict[str, Any], completion: Completion, again: Sequence[Again] = (),
) -> tuple[set[int], list[str]]:
    """``(places whose new wording was preferred both times, what was said against the others)``, counted from 0."""
    head = f"【章节】{title}\n\n【全章，要比的几处空着】\n{_with_gaps(draft, rows)}"
    both = _both_ways(draft, rows)
    also = [f"\n\n（{said}）" if (said := _elsewhere(draft, row, again)) else "" for row in rows]

    async def ask(turn: int) -> tuple[dict[str, Any], list[str]]:
        pairs = []
        for number, ways in enumerate(both):
            first, second = ways if (number + turn) % 2 == 0 else reversed(ways)
            pairs.append(f"【第 {number + 1} 处】\nA：\n{first}\n\nB：\n{second}{also[number]}")
        return await completion(
            settings,
            [{"role": "system", "content": CHOOSE_SYSTEM}, {"role": "user", "content": head + "\n\n" + "\n\n".join(pairs)}],
            temperature=0.1, max_tokens=1600, timeout_seconds=240, workload="critic", schema=CHOICE_SCHEMA, think=CHECK,
        )

    wins, said = [0] * len(rows), [""] * len(rows)
    for turn, (result, _warnings) in enumerate(await all_answers(settings, [partial(ask, turn) for turn in (0, 1)])):
        for item in result.get("places", []) if isinstance(result.get("places"), list) else []:
            number = item.get("n") if isinstance(item, dict) else None
            if not isinstance(number, int) or not 0 < number <= len(rows):
                continue
            holds = bool(_READS_ON.search(str(item.get("seam", "") or "通")))
            if holds and str(item.get("better", "")).strip().upper() == ("B" if (number - 1 + turn) % 2 == 0 else "A"):
                wins[number - 1] += 1
            else:
                said[number - 1] = said[number - 1] or " ".join(str(item.get("lost" if holds else "seam", "")).split())[:80]
    return {number for number, count in enumerate(wins) if count == 2}, said


async def _pass(
    title: str, draft: str, again: Sequence[Again], sent_back: Sequence[dict[str, Any]] | None = None, *,
    settings: dict[str, Any], completion: Completion, contract: str, least: int, mind: Sequence[dict[str, Any]],
) -> Tighter:
    """One reading with the pencil, and the second reader's word on every cut."""
    rows = await marked_cuts(
        title, draft, settings=settings, completion=completion, contract=contract, least=least, mind=mind, again=again, sent_back=sent_back,
    )
    if not rows:
        return Tighter(draft)
    wins, said = await preferred(title, draft, rows, settings=settings, completion=completion, again=again)
    told = [{"why": row["why"], "old": row["old"], "new": row["text"], "against": note} for row, note in zip(rows, said, strict=True)]
    refused = [row for number, row in enumerate(told) if number not in wins]
    if not wins:
        return Tighter(draft, refused=refused)
    text, _placed = _splice(draft, [row for number, row in enumerate(rows) if number in wins])
    gap = "\n\n" if re.search(r"\n[ \t　]*\n", draft) else "\n"
    text = re.sub(rf"[ \t　]*\n(?:[ \t　]*\n){{{len(gap)},}}", gap, text).strip()
    return Tighter(text, [row for number, row in enumerate(told) if number in wins], refused)


async def tighten(
    title: str, draft: str, *, settings: dict[str, Any], completion: Completion, contract: str = "", least: int = 0,
    mind: Sequence[dict[str, Any]] = (), names: Iterable[str] = (), known: Callable[[str], list[Again]] | None = None,
) -> Tighter:
    """The chapter without what it says twice, as far as a blind reader prefers it so; never shorter than ``least`` characters.

    ``mind`` holds what the whole book has to remember, every item with its ``text`` and the ``words`` that show it;
    ``names`` are those of its people, which may look like figures; ``known`` finds what the reader has had in an earlier
    chapter.  What the program still finds told again after the first pass is asked for once more, by itself.
    """
    people = list(names)

    def found(text: str) -> list[Again]:
        return [*said_again(text, people), *(known(text) if known else [])]

    read = partial(_pass, title, settings=settings, completion=completion, contract=contract, least=least, mind=mind)
    first = await read(draft, [*found(draft), *_busy_hands(draft)])
    if not (left := found(first.draft)):
        return first
    second = await read(first.draft, left, first.refused)
    return Tighter(second.draft, [*first.kept, *second.kept], [*first.refused, *second.refused])
