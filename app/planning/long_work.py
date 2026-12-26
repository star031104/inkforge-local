"""Work that takes many days, and money that has to be missing until its day.

必须连续实测至少十五天 is what the whole book stands on, and the sheet of its
first volume gave it half a line of the last chapter: 把十五天自测并成推算.  No
chapter had him stand at the water, be wrong by half an hour and find out why.
So the author's own sentence becomes a duty that two chapters at least have to
carry.  The other way round, the forty strings of cash due on the last day of
June lay in his pocket on the twentieth of May, and nobody had to read on to
learn how that would end.

Where such work is the only way to what he wants (必须……才敢说准), a short book
begins it in its first volume.  A contract had put all of it off to the second
one and forbidden the first to touch it (不得开始连续十五日实测): the reader
would have waited fifteen chapters for what he had opened the book for.
"""
from __future__ import annotations

import re
from typing import Any

from app.planning.amounts import amounts
from app.story.calendar import days_between
from app.story.day_count import read_number

WORK_DUTY = "要连着做好些天的事"
# From so many days on it is work the reader has to see; two chapters show it, and a volume has so many of them at most.
FEWEST_DAYS, CHAPTERS, MOST_WORKS = 5, 2, 2
LINE_CHARS = 100
# In a book of so many volumes the first one is a third of it at least: what the book is about cannot wait for the second.
SHORT_BOOK = 3
# Money that is there so many days and chapters before it is due keeps nobody waiting.
DAYS_AHEAD, CHAPTERS_AHEAD = 7, 2
_N = r"[\d零〇一二两三四五六七八九十百]+"
_RUN = re.compile(
    rf"(?:连续|接连|连着|接着|一连|连(?=[守测量抄练下走打跪等]))(?P<what>[^，。；！？\n\d零〇一二两三四五六七八九十百]{{0,8}})(?P<count>{_N})[多来几]?(?:天|日|夜|晚)(?![后前初])"
)
# 必须连续实测至少十五天才敢说准: there is no other way to what he wants.
_NEEDED = re.compile(r"必须|得先|先[要得]|才[敢能会肯算]")
_FILLING = re.compile(r"至少|起码|不少于|整整|足足|[满够了上过着地要得]")
_AFTER = re.compile(r"[\u4e00-\u9fff]{1,10}?(?=[，。；！？才再就]|$)")
# 十五天 in a plan, but not the day in 八月十五日.
_DAYS = re.compile(rf"(?<![月\d零〇一二两三四五六七八九十百])(?P<count>{_N})[多来几]?(?:天|日|夜|晚)(?![后前初])")
_SENTENCE = re.compile(r"[^。！？；\n]+")
_CLAUSE = re.compile(r"[^，。；！？\n]+")
_FIELDS = ("goal", "synopsis", "ending_state", "turning_points", "character_arcs")
_OWED = re.compile(r"欠|债|账|赎|罚|赔|到期")
_GOT = re.compile(r"预付|预支|垫付|付[给了]|给[了他她]|交给[他她]|到手|拿到|领到|换[来得回]|借[到给来]|凑[齐够足]|攒[齐够足]|挣[够足到]|赢[来了到]|送来|得了|赏")
_GONE = re.compile(r"[被让]?抢|扣[下走留]|搜走|偷|丢了|挪|垫[了上]|赔|没收|烧|救急|花[掉光]|沉[了进]|骗")
_MONEY = re.compile(r"钱|贯|银")


def _text(volume: dict[str, Any]) -> str:
    return "\n".join(
        "\n".join(str(part) for part in value) if isinstance(value, list) else str(value or "") for value in map(volume.get, _FIELDS)
    )


def _runs(text: str) -> list[tuple[int, str]]:
    """``(how many days, the sentence)`` for everything the text says is done day after day."""
    return [
        (count, sentence.strip()[:LINE_CHARS]) for sentence in _SENTENCE.findall(text)
        for match in _RUN.finditer(sentence) if (count := read_number(match["count"])) >= FEWEST_DAYS
    ]


def needed_work(author: str) -> list[tuple[str, str]]:
    """``(what is done, the author's sentence)`` for work of many days that is the only way to what the lead wants."""
    found: dict[int, tuple[str, str]] = {}
    for sentence in _SENTENCE.findall(author):
        for match in _RUN.finditer(sentence):
            count, after = read_number(match["count"]), _AFTER.match(sentence, match.end())
            done = _FILLING.sub("", match["what"]) or _FILLING.sub("", after.group() if after else "")
            if count >= FEWEST_DAYS and done and _NEEDED.search(sentence):
                found.setdefault(count, (done, sentence.strip()[:LINE_CHARS]))
    return list(found.values())[:MOST_WORKS]


def long_works(volumes: list[dict[str, Any]], index: int, author: str) -> list[str]:
    """The sentences about such work that belong to this volume: the first one that counts the same days, or the first of all."""
    texts = [_text(volume) for volume in volumes]
    counted = [{read_number(match["count"]) for match in _DAYS.finditer(text)} for text in texts]
    at_once = {sentence for _done, sentence in needed_work(author)} if len(volumes) <= SHORT_BOOK else set()
    found: dict[int, str] = {}
    for count, sentence in _runs(author):
        if (0 if sentence in at_once else next((place for place, days in enumerate(counted) if count in days), 0)) == index:
            found.setdefault(count, sentence)
    known = {count for count, _sentence in _runs(author)}.union(*counted[:index])
    for count, sentence in _runs(texts[index]) if index < len(texts) else ():
        if count not in known:
            found.setdefault(count, sentence)
    return list(found.values())[:MOST_WORKS]


def work_duties(volumes: list[dict[str, Any]], index: int, author: str) -> list[dict[str, str]]:
    return [
        {
            "code": f"W{number}", "kind": "W", "part": line, "short": f"{WORK_DUTY}（{line[:50]}），正面写他怎么做",
            "text": (
                f"{WORK_DUTY}：{line}。至少写进{'两' if CHAPTERS == 2 else CHAPTERS}章的 event，正面写他在现场怎么做：前一章写怎么动手、头一回错在哪里、错多少；"
                "后一章写换了什么办法、哪一天差点断了、这时候差多少。只说一句“连着做满了”不算"
            ),
        }
        for number, line in enumerate(long_works(volumes, index, author), start=1)
    ]


def work_step(duty: dict[str, str], first: bool) -> str:
    """What one of these chapters does for it."""
    return (
        f"{WORK_DUTY}从这一章动手（{duty['part']}）：正面写他在现场怎么做，头一回错在哪里、错多少" if first else
        f"{WORK_DUTY}做到了这一章（{duty['part']}）：正面写这一回和前几回哪里不一样，换了什么办法、哪一天差点断了、这时候差多少"
    )


def thin_work(beats: list[dict[str, Any]], duties: list[dict[str, str]]) -> list[str]:
    """Such work with a single chapter to show it in."""
    problems = []
    for duty in duties:
        placed = [item["number"] for item in beats if duty["code"] in item["covers"]] if duty["kind"] == "W" else []
        if placed and len(placed) < min(CHAPTERS, len(beats)):
            problems.append(
                f"{duty['code']} 只排进了第 {placed[0]} 章：{duty['part'][:60]}。这是读者要亲眼看着他做的事，前面再挑一章正面写他动手做、出错、"
                "找到原因，两章的 covers 都写上它"
            )
    return problems


def early_money(beats: list[dict[str, Any]], duties: list[dict[str, str]]) -> list[str]:
    """A sum the author has fallen due on a day, and that the lead has had in his pocket for weeks."""
    problems = []
    for duty in duties:
        day, _, event = duty["text"].partition("：")
        due = next((item["number"] for item in beats if duty["code"] in item["covers"]), 0) if duty["kind"] == "D" else 0
        if not due or not _OWED.search(event):
            continue
        for count, unit, said in amounts(event):
            for item in beats:
                clauses = [clause for key in ("event", "gain") for clause in _CLAUSE.findall(str(item.get(key, "") or ""))]
                has = any(_GOT.search(clause) and (count, unit) in {row[:2] for row in amounts(clause)} for clause in clauses)
                ahead = days_between(item["date"], day)
                if not has or due - item["number"] < CHAPTERS_AHEAD or ahead is None or ahead <= DAYS_AHEAD:
                    continue
                between = [str(other["event"]) for other in beats if item["number"] <= other["number"] <= due]
                if any(_GONE.search(line) and _MONEY.search(line) for text in between for line in _SENTENCE.findall(text)):
                    continue
                problems.append(
                    f"第 {item['number']} 章{said}就到手了，离{day}还有 {ahead} 天，后面没有一章写这笔钱出过事：到期那天没有悬着的事。"
                    "凑齐挪到到期前几天，前面几章一笔一笔地挣、还差着；或者补一章写它又没了（被抢、被扣、拿去救急），他得重新想办法"
                )
                break
    return problems

