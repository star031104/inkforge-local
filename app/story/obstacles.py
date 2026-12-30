"""What a chapter is hard for, by the kind of trouble it is.

A reader of thirty chapters said of the middle ones that they were all the same:
he is stopped, he squeezes past, somebody writes him down.  No two of them had
used the same means, which was all that had been compared.  In twenty-six of the
thirty it was a person who stood in the way or pressed him, and the plan had been
asked for nothing else: 具体人物采取什么行动阻止、迫使谁 was what a route had to
write under 阻力.  So the chapter in which the wind spoils a measurement got a guard
on the doorstep as well, and the one in which a child falls on the stairs got two.

A chapter may be hard because somebody is in the way.  It may as well be the
weather, the work, too little time, two people who cannot both be helped, a friend
who has misunderstood, or that he cannot make up his mind.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

GUARDED, PRESSED = "有人守着、拦着", "有人逼着、追着问"
_KINDS = {
    GUARDED: re.compile(
        r"拦|堵(?:[住在着门口]|了门)|挡(?:[住在着路]|了[他她道路])|不放[^，。；]{0,10}[进出过走]|(?<!留)守[着住在口门]|把守|落[闩锁]|上锁|锁[着住死]|封[门锁死路住存]|盯[着死住梢人]|看[住守]|围[住着]"
        r"|关[着在]|扣[住下留着]|卡[死住]|不得[^，。；]{0,6}[进出过近靠走上下]|[不只]许|[不只]准(?![确时])|不让|横[身在腿]|尾随|跟踪|监视|步步?紧?跟|一步一跟|跟一步"
    ),
    PRESSED: re.compile(
        r"逼|勒令|限他|限期|交出|搜[查身出]|搜(?=他|她|屋|房|铺)|查抄|没收|要[他她][^，。；]{0,4}[交停撤签认]|质问|盘问|追问|盘查|审问|审[他她]|命(?=[^，。；]{0,8}(?:交|停|撤|翻|带))"
        r"|伸手(?:要|就|来)[^，。；]{0,10}(?:带|拿|收|合|抽|夺)|(?:当众|当场)[^，。；]{0,2}[限夺]|要[^，。；]{0,3}(?:当众|当场|立刻|马上)|喝[问令止]|抢[走夺下]|强[行逼迫令]|追[捕杀]|捉拿|缉拿|要拿(?=[^，。；]{1,4}(?:$|[，。；]))|拿人"
        r"|(?:带|领|派)[^，。；]{1,8}[来去][收拿抓搜查要抢]|来[抓搜抢]|找上门"
    ),
}
# 大雪封门, 山石堵住了路: that is shut as well, and nobody has shut it.
_BY_ITSELF = re.compile(r"(?:雪|冰|雾|烟|火|风|雨|浪|水|泥|沙|山石|落石|塌方|树)[^，。；、]{0,3}$")
# What else there is, told to whoever lays a chapter out.
OTHERWISE = (
    "天气、活计、意外、伤病把事情弄坏了；钱、人手、工夫不够；两件事只能顾一头；自己人不同意，或者误会了他；帮他的人要跟着倒霉；他自己拿不定主意"
)
# So many of the chapters just before this one, and it has become the way every chapter goes.
LATELY, OFTEN = 4, 3
SHOWN = 12


def kinds_of(text: Any) -> list[str]:
    """Which of the two ways to be stopped by somebody a line tells of."""
    line = str(text or "")
    return [
        name for name, pattern in _KINDS.items()
        if any(not _BY_ITSELF.search(line[: found.start()]) for found in pattern.finditer(line))
    ]


def by_somebody(text: Any) -> bool:
    """Whether it is a person who stands in the way there, or presses him."""
    return bool(kinds_of(text))


def always_somebody(conflicts: Iterable[tuple[int, Any]]) -> list[int]:
    """The chapters that were hard for that reason alone, once they are most of the last ones; empty in measure.

    ``conflicts`` are ``(chapter, what stood in the way)`` in their order.
    """
    lately = [(number, line) for number, line in conflicts if str(line or "").strip()][-LATELY:]
    held = [number for number, line in lately if by_somebody(line)]
    return held if len(held) >= OFTEN else []


def another_trouble(conflicts: Iterable[tuple[int, Any]], *, settled: bool = False) -> str:
    """A word to whoever plans the next chapter, when the ones before it were all stopped by somebody.

    ``settled``: what makes the chapter hard is fixed already, and only its scenes are still to be laid out.
    """
    held = always_somebody(conflicts)
    if not held:
        return ""
    if settled:
        return (
            f"第{'、'.join(map(str, held))}章都难在有人守着、拦着、逼着他。这一章除了路线写明的那一处，别的场次不再有人拦他、逼他、记他一笔，"
            f"换成这件事自己带着的难处：{OTHERWISE}"
        )
    return (
        f"第{'、'.join(map(str, held))}章都难在有人守着、拦着、逼着他，这一章换一种难处：{OTHERWISE}。挑这一章的事自己带着的那一种，写透它，不另外安排人来拦他、逼他、记他一笔；"
        "只有这一章的事本来就是和谁当面争，才照样写"
    )


def runs_of_it(conflicts: Iterable[tuple[int, Any]]) -> list[list[int]]:
    """Chapters one after the other, or with one between them, in which it is always somebody in the way."""
    runs: list[list[int]] = []
    for number, line in conflicts:
        if not by_somebody(line):
            continue
        if runs and number - runs[-1][-1] <= 1:
            runs[-1].append(number)
        else:
            runs.append([number])
    return [run[:SHOWN] for run in runs if len(run) >= OFTEN]
