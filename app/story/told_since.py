"""What nobody has been told, by the author's own text, once somebody has.

这件事他没跟任何人说过 is true on the first morning.  The brief says so, his card says so and the rules of the book say
so, and they go on saying it to every chapter after the one he tells it in: 六年前老梁的事，主角未对任何人说过 stood under
不可违背规则 four chapters after he had told the woman he works with.  Whoever obeys it has the two of them forget it.
Neither text is wrong and neither is touched.  Beside such a sentence it is said in which chapter that ended, and before
whom.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any, NamedTuple

from app.story.epistemics import claims_made

# 没跟任何人说过, 未对人说, 从不对人讲, 一直没说, 没人知道, 外人不知.
_NOBODY = re.compile(
    r"(?:没(?:有)?|未|不)曾?(?:跟|对|向|和|同|与)(?:任何|旁|别|外)?人(?:说|提|讲|透露|交代)[起过]*"
    r"|(?:一直|始终|从来|从|至今)(?:都)?(?:没(?:有)?|不|未)(?:说|讲|提)(?:出来|[起过]*)"
    r"|(?:没(?:有)?|无)人(?:知道|知晓|晓得)|谁(?:也|都)不(?:知道|晓得)|(?:外|旁|别)人不(?:知道?|晓得)"
)
_SENTENCE = re.compile(r"[^。；！？\n]+[。；！？]?")
_RUN = re.compile(r"[\u3400-\u9fff]+")
# Pairs of characters with one of these in them say nothing of what a sentence is about.
_EMPTY = set("的了是他她它这那不没有在就也都人事说过着把被和与跟对给还又再么吗呢")
# So many pairs, and such a part of its own, a sentence shares with the answer that has come out, to be about the same.
SHARED, PART = 3, 0.35
# A sentence with fewer of its own only points back: 这件事他没跟任何人说过.
OWN = 3
SHOWN = 6
# A longer one is named by its beginning and its end.
SHORT, HEAD = 36, 12


class Told(NamedTuple):
    """One sentence that has ceased to be true: the sentence, since which chapter, who said it and to whom, if anybody did."""

    text: str
    chapter: int
    by: str = ""
    to: str = ""

    @property
    def since(self) -> str:
        return f"第{self.chapter}章" + (f"{self.by}已经对{self.to}说过" if self.to else "已经说出来了")


def content_pairs(text: str) -> set[str]:
    """The pairs of characters of ``text`` that say what it is about."""
    return {
        pair for run in _RUN.findall(text) for place in range(len(run) - 1)
        if not _EMPTY.intersection(pair := run[place:place + 2])
    }


def _about(left: set[str], right: set[str]) -> bool:
    shared = len(left & right)
    return shared >= SHARED and shared >= PART * len(left)


def _come_out(project: dict[str, Any], number: int) -> list[tuple[int, set[str]]]:
    """``(chapter, its words)`` of every question of the book that was answered before chapter ``number``."""
    answers = ((project.get("planning") or {}).get("master") or {}).get("mystery_answers") or []
    closed = {
        str(item.get("title", "")).strip(): int(item.get("closed_chapter_number") or 0)
        for item in (project.get("memory") or {}).get("plot_threads") or [] if isinstance(item, dict) and item.get("status") == "closed"
    }
    return [
        (chapter, content_pairs(f"{item['question']}\n{item.get('truth', '')}")) for item in answers
        if isinstance(item, dict) and item.get("question") and 0 < (chapter := closed.get(str(item["question"]).strip(), 0)) < number
    ]


def told_since(project: dict[str, Any], number: int, text: str) -> list[Told]:
    """The sentences of ``text`` that say nobody has been told, and are no longer so when chapter ``number`` begins."""
    if not number or not _NOBODY.search(text or ""):
        return []
    out = _come_out(project, number)
    claims = [
        (chapter, str(person.get("name", "")).strip(), whom, content_pairs(said))
        for person in project.get("characters") or [] if isinstance(person, dict)
        for chapter, _memory, whom, said in claims_made(project.get("memory") or {}, person, number)
    ]
    found = []
    for line in str(text).split("\n"):
        before = ""
        for sentence in _SENTENCE.findall(line):
            if _NOBODY.search(sentence):
                own = content_pairs(_NOBODY.sub("，", sentence))
                whole = sentence.strip() if len(own) >= OWN else f"{before}{sentence}".strip()
                shown = whole if len(whole) <= SHORT else f"{whole[:HEAD]}……{sentence.strip()}"
                about = own if len(own) >= OWN else content_pairs(_NOBODY.sub("，", whole))
                chapter = min((when for when, words in out if _about(about, words)), default=0)
                heard = [
                    row for row in claims
                    if (row[0] == chapter and len(about & row[3]) >= SHARED if chapter else _about(about, row[3]))
                ]
                if chapter or heard:
                    first = min(heard, key=lambda row: (row[0], -len(about & row[3])), default=(chapter, "", "", set()))
                    found.append(Told(shown, chapter or first[0], first[1], first[2]))
            before = sentence
    return list(dict.fromkeys(found))


def told_note(project: dict[str, Any], number: int, text: str, where: str) -> str:
    """What to say beside ``text``, which is called ``where``; ``""`` as long as it holds."""
    rows = told_since(project, number, text)[:SHOWN]
    if not rows:
        return ""
    return (
        f"（{where}里有几句写的是开篇时的情形，后来已经变了："
        + "；".join(f"“{row.text.rstrip('。；')}”，{row.since}" for row in rows)
        + "。往后照说过以后写，听见过的人记得，没有听见的人仍旧不知道）"
    )


def rules_by_now(project: dict[str, Any], number: int, rules: str | None = None) -> str:
    """The rules of the book, as they read when chapter ``number`` begins."""
    text = str(project.get("book_rules") or "") if rules is None else rules
    note = told_note(project, number, text, "规则")
    return f"{text}\n{note}" if note else text


def secrets_by_now(project: dict[str, Any], number: int, secrets: Iterable[Any] | str) -> str:
    """What to say beside the line of a card that has his secrets; ``""`` as long as he has kept them."""
    text = secrets if isinstance(secrets, str) else "\n".join(str(item) for item in secrets)
    return told_note(project, number, text, "上面这一行")
