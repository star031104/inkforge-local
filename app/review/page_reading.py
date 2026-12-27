"""A reader who goes through a chapter sentence by sentence and takes every word at its face value.

The critics hold a draft against the facts of the book.  None of them noticed a
broken edge that is rough in one sentence and smooth in the next, or a slip of
paper that goes into a sleeve and two lines on lies in the box.  This reader has
nothing but the page, and answers for one stretch of it only, which is why he
finds such things.  What he marks is mended like a proof and never decides
whether a chapter passes: a good chapter has five such places as well.

After a correction he reads the places where the corrected sentences meet the
ones nobody touched: “崔老？” had become an old man telling his name, and the
next line still had him neither nod nor deny it.  That weighs, for it speaks
against the correction.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from difflib import SequenceMatcher
from typing import Any, NamedTuple

from app.review.moved import go_together
from app.story.evidence import SEEN_LATE, split_draft_units

PROOF = "校读"
MISREAD, SPOILED, SAID_AGAIN = "读不通", "改坏了", "又说一遍"
BY_THE_EDIT, WAS_THERE = f"{PROOF}/改动带出来的", SEEN_LATE
# A stretch one reader answers for, and how many readers a very long chapter gets.
PAGE_CHARS = 1000
MOST_PAGES = 6
PAGE_FINDINGS, SEAM_FINDINGS = 5, 3
CHANGE_CHARS, CHANGES_CHARS = 320, 4000
# So much a sentence keeps of the one it took the place of.
SAME_SENTENCE = 0.4

_KINDS = """- 东西：在谁手里、放在哪里、有几件、是什么样子，和前面写的不一样，中间又没有写怎么变的；交出去的又从自己身上拿出来，没有拿起过的忽然在手里；
- 人：站着还是坐着、在哪一头、谁在场、谁已经走了、哪只手拿着什么，前后接不上；做过的动作又做一遍（折过的又折，坐下了又坐下）；
- 身子：伤着的手脚、看不清的眼睛做了它做不到的事；一只手去按它自己、两只手都占着又递出东西，这一类照字面做不出来的动作；
- 话：答的不是问的那一句；刚听过、刚说过的事，又像头一回知道；说自己没有说过、没有做过，前面明明写了；人说了他不会说的话：话少的人忽然自己报姓名、报来历，瞒着的事自己说破；
- 大小轻重：写得那么窄、那么小的东西，上面写着、里面装着它放不下的那么多；要两个人抬的，单手就提走了；
- 看和听：天黑没有灯、隔着墙、背对着、离得远，却看清了细小的东西，听清了低声的话；
- 天色和方向：日头、月亮、影子、风和水从哪一边来，和写明的时辰、方位对不上（早晨的日头在东，傍晚在西）；只走了一刻钟，天色却过了大半天；
- 谁的心里：这一章一直跟着一个人写，忽然写出了别人心里怎么想，或者只有别人自己才知道、当场没有说出口也看不出来的事；
- 数：日子、时辰、数目、第几回，和本章别处写的对不上，照写的算一遍算不出来；写着等了一阵，钟点却没有往前走，烧短的、流走的又多了回来；
- 意思：分不清“他”是谁、话是谁说的；照字面读，会读成相反的意思。"""
_NOT_THESE = """叙述里的名字和旁人嘴里的叫法可以不同，那是书里安排好的；含蓄、省略、留白、有意不说破，往下两三句自己就说清楚了的，都不算毛病。换一种写法会更好，也不算。"""

PAGE_TASK = """【本轮只负责：一句一句校读】
你是头一次读到这一章的读者。这一回只校读 {first} 到 {last} 这一段，别的段落有别人在读；它前面的文字你刚读完，拿来对照。
从 {first} 起一句一句往下读，每读到一样东西、一个动作、一句话、一个数，就和前面写过的对一对，只报这几种毛病：
{kinds}
message 以“{misread}”开头，写明会读成什么。
挨着的两三句把同一件事、同一句话又说一遍的，message 以“{again}”开头。
severity 都写 low。{not_these}
evidence_ids 先写这一段里的那一句，再写和它对不上的那一句；authority_evidence 抄和它对不上的那一句；suggestion 写怎么改动最小。最多{most}个，没有就返回空数组。"""

SEAM_TASK = """【本轮只负责：改动的地方前后读不读得顺】
这份草稿刚做过局部修改，其余的字都没有动。改过的地方：
{changes}

你是头一次读到这一章的读者。从每一处改动的前五句读到后五句，一句一句对，只报这几种毛病：
- 接缝：没有动的那几句接不住改过的话。问话改成了答话，后一句还在等他回答；后文还要用的话删掉了，读者不知道他在回答谁、说的是什么；
{kinds}
每找到一个，先想一想：换回原来的那几句，它还在不在？
- 换回去就没有了，是改动带出来的：报 medium，message 以“{spoiled}”开头，写明会读成什么。
- 换回去也还在，是原来就有的：报 low，message 以“{misread}”开头。
- 改过的句子把旁边已经写着的又说一遍：报 low，message 以“{again}”开头。
{not_these}
evidence_ids 先写改过的那一句（删去的写它后面那一句），再写和它对不上的那一句；authority_evidence 抄和它对不上的那一句；suggestion 写怎么改动最小。最多{most}个，没有就返回空数组。"""


_NAMED = re.compile(r"P(\d+)-S(\d+)")


class Change(NamedTuple):
    """Sentences that took the place of others; ``ids`` are where they, or the one after a gap, stand now."""

    ids: tuple[str, ...]
    now: str
    before: str


def page_ranges(draft: str) -> list[tuple[str, str]]:
    """``(first, last)`` evidence ids of stretches of about ``PAGE_CHARS`` characters that end with a paragraph."""
    units = split_draft_units(draft)
    total = sum(len(sentence) for _id, _start, sentence in units)
    pages = max(1, min(MOST_PAGES, round(total / PAGE_CHARS)))
    found: list[tuple[str, str]] = []
    first, read = 0, 0
    for place, (unit_id, _start, sentence) in enumerate(units):
        read += len(sentence)
        ends = place + 1 == len(units)
        if ends or (units[place + 1][0].endswith("-S1") and len(found) < pages - 1 and read >= total * (len(found) + 1) / pages):
            found.append((units[first][0], unit_id))
            first = place + 1
    return found


def _made(before: list[tuple[str, int, str]], now: list[tuple[str, int, str]]) -> list[tuple[int, int, int, int]]:
    """``(from, to)`` of the sentences that went and ``(from, to)`` of those in their place, correction by correction."""
    matcher = SequenceMatcher(None, *(["".join(sentence.split()) for *_place, sentence in units] for units in (before, now)), autojunk=False)
    return [tuple(row[1:]) for row in matcher.get_opcodes() if row[0] != "equal"]


def changes(old: str, new: str) -> list[Change]:
    """What a revision did, place by place."""
    before, now = split_draft_units(old), split_draft_units(new)
    if not now:
        return []

    def read(units: list[tuple[str, int, str]]) -> str:
        return "".join(sentence for *_place, sentence in units).strip()

    return [
        Change(tuple(unit_id for unit_id, *_rest in now[start:end]) or (now[min(start, len(now) - 1)][0],), read(now[start:end]), read(before[was:gone]))
        for was, gone, start, end in _made(before, now)
    ]


def stood_here(old: str, new: str, ids: Iterable[str]) -> str:
    """What stood in ``old`` where a revision put the sentences ``ids``; empty for sentences it left alone."""
    wanted = set(ids)
    return "……".join(change.before[:CHANGE_CHARS] for change in changes(old, new) if change.before and wanted & set(change.ids))


def _one_by_one(
    before: list[tuple[str, int, str]], now: list[tuple[str, int, str]], made: list[tuple[int, int, int, int]],
) -> list[tuple[int, int, int, int]]:
    """Neighbouring sentences that were each put in other words are so many corrections, not one."""
    found = []
    for was, gone, start, end in made:
        pairs = [(place, place + 1, start + place - was, start + place - was + 1) for place in range(was, gone)]
        alike = gone - was == end - start and all(
            SequenceMatcher(None, before[place][2], now[later][2], autojunk=False).ratio() >= SAME_SENTENCE for place, _next, later, _end in pairs
        )
        found += pairs if alike else [(was, gone, start, end)]
    return found


def taken_back(old: str, new: str, ids: set[str]) -> str:
    """``new`` with every correction undone that put in one of the sentences ``ids``, or took one out beside it.

    Of a sentence that was moved, both ends go back.
    """
    before, now = split_draft_units(old), split_draft_units(new)

    def cut(text: str, units: list[tuple[str, int, str]], first: int, last: int) -> tuple[int, int]:
        """Where these sentences stand, with the space behind them."""
        left, right = (units[place][1] if place < len(units) else len(text) for place in (first, last))
        return left, right

    places = [
        (cut(new, now, start, end), cut(old, before, was, gone), {unit_id for unit_id, *_rest in now[start:end] or now[max(0, start - 1):start + 1]})
        for was, gone, start, end in _one_by_one(before, now, _made(before, now))
    ]
    broken = {number for number, (_now, _before, beside) in enumerate(places) if beside & ids}
    broken = go_together([(old[first:last], new[left:right]) for (left, right), (first, last), _beside in places], broken)
    draft = new
    for number, ((left, right), (first, last), _beside) in reversed(list(enumerate(places))):
        if number in broken:
            draft = draft[:left] + old[first:last] + draft[right:]
    return draft.strip()


def as_it_was(old: str, new: str, ids: Iterable[str], issue: dict[str, Any]) -> list[str]:
    """Where the sentences ``ids`` an issue quotes stand in ``old``, when neither they nor those beside them were touched.

    So with every other sentence it names.  Empty as soon as one of them is
    new, or what they are said to clash with came in with a correction.
    """
    before, now = split_draft_units(old), split_draft_units(new)
    clash = str(issue.get("authority_evidence", "") or "").strip()
    if clash and clash in new and clash not in old:
        return []
    known = {unit_id for unit_id, *_rest in now}
    named = {f"P{paragraph}-S{sentence}" for paragraph, sentence in _NAMED.findall(f"{issue.get('message')}{clash}")} & known
    matcher = SequenceMatcher(None, *(["".join(sentence.split()) for *_place, sentence in units] for units in (before, now)), autojunk=False)
    # The place in ``old`` of every sentence that has kept both its neighbours.
    kept = {
        now[block.b + step][0]: before[block.a + step][0]
        for block in matcher.get_matching_blocks() for step in range(block.size)
        if (step or not block.a and not block.b)
        and (step + 1 < block.size or block.a + block.size == len(before) and block.b + block.size == len(now))
    }
    ids = list(ids)
    return [kept[unit_id] for unit_id in ids] if ids and named | set(ids) <= kept.keys() else []


def _shown(change: Change) -> str:
    place = change.ids[0] if len(change.ids) == 1 else f"{change.ids[0]}~{change.ids[-1]}"
    now, before = change.now[:CHANGE_CHARS], change.before[:CHANGE_CHARS]
    if not now:
        return f"[{place}] 的前面删去了：{before}"
    return f"[{place}] 现在写的是：{now}\n  原来写的是：{before}" if before else f"[{place}] 新加的：{now}"


def _task_messages(system: str, numbered_draft: str, task: str) -> list[dict[str, str]]:
    """System and draft repeat the critics' own prefix, so an endpoint can reuse its cache."""
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"【候选草稿（每句前为证据编号）】\n{numbered_draft}"},
        {"role": "user", "content": task},
    ]


def page_messages(system: str, numbered_draft: str, first: str, last: str) -> list[dict[str, str]]:
    return _task_messages(system, numbered_draft, PAGE_TASK.format(
        first=first, last=last, kinds=_KINDS, not_these=_NOT_THESE, misread=MISREAD, again=SAID_AGAIN, most=PAGE_FINDINGS,
    ))


def seam_messages(system: str, numbered_draft: str, made: list[Change]) -> list[dict[str, str]]:
    return _task_messages(system, numbered_draft, SEAM_TASK.format(
        changes="\n".join(_shown(change) for change in made)[:CHANGES_CHARS],
        kinds=_KINDS, not_these=_NOT_THESE, misread=MISREAD, spoiled=SPOILED, again=SAID_AGAIN, most=SEAM_FINDINGS,
    ))


def proof_findings(result: dict[str, Any], *, checker: str, seam: bool = False) -> list[dict[str, Any]]:
    """His remarks in the shape of findings.  Only what a correction broke weighs more than a slip."""
    found = []
    for issue in result.get("issues", [])[:SEAM_FINDINGS if seam else PAGE_FINDINGS]:
        if not isinstance(issue, dict):
            continue
        message = str(issue.get("message", "")).strip()
        there = seam and message.startswith(MISREAD)
        broken = seam and not there and not message.startswith(SAID_AGAIN)
        found.append({
            **issue, "checker": checker, "category": WAS_THERE if there else BY_THE_EDIT if seam else PROOF,
            "severity": "medium" if broken else "low",
        })
    return found


def was_there(issue: dict[str, Any]) -> bool:
    """A slip that only came to light because somebody read around a correction."""
    return issue.get("category") == WAS_THERE


def by_the_edit(audit: dict[str, Any]) -> list[dict[str, Any]]:
    """What a correction broke, or said again, beside it.

    Another reader may report the same place, and then only one of the two
    reports stays.  Whoever's it is, the break came in with the correction.
    """
    return [
        item for item in audit.get("issues") or []
        if isinstance(item, dict) and BY_THE_EDIT in (item.get("category"), *(item.get("also_found_by") or []))
    ]
