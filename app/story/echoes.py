"""A scene that is played twice in one chapter.

“你敢照实抄？”“我照实抄。” stood in the first scene and again in the second,
with the same two numbers found wrong both times: the plan had given both
scenes the same outcome, and each was written well.  Single lines come back in
every good dialogue; several of them, a while later, are the same talk again.
"""
from __future__ import annotations

import re
from bisect import bisect_left

SHORT = 4
# Paragraphs between a line and its echo: closer than this one is asking the other to say it again.
APART = 6
ALIKE = 0.6
# So many different lines that come back make it the same scene.
TWICE = 3
PLAYED_TWICE = "同一段对话演了两遍"
_SPOKEN = re.compile(r"[“「『]([^”」』]+)[”」』]")
_WORDS = re.compile(r"[^\u3400-\u9fff0-9]")


def _pairs(text: str) -> set[str]:
    return {text[place:place + 2] for place in range(len(text) - 1)}


def _lines(text: str) -> list[tuple[int, str, str, int]]:
    """``(paragraph, bare words, line, place)`` of everything said aloud."""
    found = []
    # Empty lines between two paragraphs are no paragraphs.
    breaks = [match.start() for match in re.finditer(r"\n+", text)]
    for speech in _SPOKEN.finditer(text):
        paragraph = bisect_left(breaks, speech.start())
        for line in re.finditer(r"[^。！？!?]+[。！？!?]*", speech[1]):
            if len(words := _WORDS.sub("", line[0])) >= SHORT:
                lead = len(line[0]) - len(line[0].lstrip())
                found.append((paragraph, words, line[0].strip(), speech.start(1) + line.start() + lead))
    return found


def _alike(left: str, right: str) -> bool:
    if left == right:
        return True
    first, second = _pairs(left), _pairs(right)
    return len(first & second) >= ALIKE * len(first | second)


def echoed_lines(text: str) -> list[tuple[str, str, int]]:
    """``(line, the later one that says it over again, its place)``, one entry for each different line of dialogue."""
    lines = _lines(text)
    found: list[tuple[str, str, int]] = []
    known: list[str] = []
    for place, (paragraph, words, line, _start) in enumerate(lines):
        if any(_alike(words, other) for other in known):
            continue
        again = next((
            (said, start) for later, other, said, start in lines[place + 1:]
            if later - paragraph >= APART and _alike(words, other)
        ), None)
        if again:
            known.append(words)
            found.append((line, *again))
    return found


def played_twice(text: str) -> list[tuple[str, str, int]]:
    """The echoed lines when there are enough of them for a scene, else nothing."""
    found = echoed_lines(text)
    return found if len(found) >= TWICE else []


def echoes_of(written: str, scene: str) -> list[str]:
    """What ``scene`` lets people say although they said it in the pages before it."""
    start = len(written)
    return [line for line, _again, place in echoed_lines(f"{written}\n\n{scene}") if place >= start]


def echo_note(lines: list[str]) -> str:
    """For the writer of a scene that has just been played over again."""
    said = "".join(f"“{line[:30]}”" for line in lines[:6])
    return (
        f"注意：上一稿把前面已经演过的那段对话又演了一遍（{said}）。那些话已经说过，结果也已经有了，这一稿不能再说。"
        "从那个结果往下走：人物拿着已经知道的去做下一件事，碰上新的阻力，说新的话。"
    )
