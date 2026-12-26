"""What the reader should be reminded of: premise, danger, deadline.

A long book drifts into its current errand, and ten chapters can pass without
a word about who the hero really is or what is coming.  The story bible names
a few anchors with the words that mark them on the page.  An anchor that has
been quiet for a while is handed to the planner and the writer as something to
bring back in a line or two; it never blocks a chapter.

What the lead carries with him from before the first page is more than that.
The man who once reported twenty minutes too late was, in five drafts of ten
and more chapters, thought of in a single one, and after it he was anybody.
So his own past becomes a task of the chapter once it has been away too long.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.cast import cast_names, names_of
from app.story.core_facts import told_in
from app.story.fact_slips import SURNAMES
from app.story.lead_names import lead_of, narrated_name, told_by_him

STALE_AFTER = 3
MAX_REMINDERS = 2
# An anchor offered in one of the chapters just before makes room for the next.
OFFERED_LATELY = 3
# So many chapters may pass without the lead's own past, and by this one the reader has met it.
PAST_AFTER = 4
PAST_BY = 2
PAST_CHARS = 100
# Pairs of characters two sentences in a row must share with it when none of its own words is there.
PAST_SHARED = 5
_LONG_AGO = re.compile(r"[一二两三四五六七八九十几百0-9]+多?(?:年|个月)(?:以?前|之前)|当年|那年|早年|小时候|少年时|曾经|从前|上辈子|前世")
_OWN_WORDS = re.compile(
    r"[零一二两三四五六七八九十百千半几0-9]+多?(?:年前|个月前|分钟|小时|秒)" + rf"|[老小阿][{''.join(sorted(SURNAMES))}]"
)
_SENTENCES = re.compile(r"[^。！？!?\n]+")


def quiet_anchors(project: dict[str, Any], index: int) -> list[dict[str, Any]]:
    """Anchors off the page for ``STALE_AFTER`` chapters before chapter ``index``.

    ``last_chapter`` is 0 for one the prose has never mentioned; those come
    first, then the ones quiet for longest.  What the last chapters were
    offered and did not take stands behind the others.
    """
    if index <= 0:
        return []
    names = cast_names(project)
    chapters = project.get("chapters", [])[:index]
    offered = [
        text for chapter in chapters[-OFFERED_LATELY:] if isinstance(chapter.get("plan"), dict)
        for text in chapter["plan"].get("reminders") or []
    ]
    quiet = []
    for anchor in project.get("planning", {}).get("master", {}).get("reader_anchors", []):
        # A name on stage in every chapter says nothing about the anchor.
        words = [word for word in anchor["words"] if word not in names]
        if not words:
            continue
        last = max(
            (number for number, chapter in enumerate(chapters, start=1)
             if any(word in str(chapter.get("content", "")) for word in words)),
            default=0,
        )
        if last == 0 or index - last >= STALE_AFTER:
            quiet.append({"text": anchor["text"], "last_chapter": last})
    return sorted(quiet, key=lambda item: (offered.count(item["text"]), item["last_chapter"]))


def reminders(project: dict[str, Any], index: int) -> list[str]:
    return [item["text"] for item in quiet_anchors(project, index)[:MAX_REMINDERS]]


def render_quiet_anchors(project: dict[str, Any], index: int) -> str:
    return "\n".join(
        f"- {item['text']}（" + (f"第{item['last_chapter']}章以后没再提" if item["last_chapter"] else "正文还没写到过") + "）"
        for item in quiet_anchors(project, index)[:MAX_REMINDERS]
    )


def _pairs(text: str) -> set[str]:
    return {run[place:place + 2] for run in re.findall(r"[\u3400-\u9fff]+", text) for place in range(len(run) - 1)}


def lead_past(project: dict[str, Any]) -> dict[str, Any] | None:
    """What weighs on the lead from before the story: his card's words for it, and those only this matter has."""
    lead = lead_of(project)
    told = next((
        (sentence, field) for field in ("secrets", "origin", "description", "fears")
        for sentence in _SENTENCES.findall(str(lead.get(field, "") or "")) if _LONG_AGO.search(sentence)
    ), None)
    if told is None:
        return None
    text = told[0].strip(" ，；")[:PAST_CHARS]
    others = "\n".join(
        str(item.get(key, "") or "") for item in [*project.get("characters", []), *project.get("lore", [])]
        if isinstance(item, dict) and item is not lead for key in ("description", "secrets", "content", "state")
    )
    words = [word for word in dict.fromkeys(_OWN_WORDS.findall(text)) if word not in others]
    return {"text": text, "words": words}


def _touches(content: str, past: dict[str, Any], names: set[str]) -> bool:
    """Whether a chapter comes back to it, by one of its own words or in much the same words."""
    if any(word in content for word in past["words"]):
        return True
    known = {pair for pair in _pairs(past["text"]) if not any(pair in name for name in names)}
    sentences = [_pairs(sentence) for sentence in _SENTENCES.findall(content)]
    return any(
        len(set().union(*sentences[place:place + 2]) & known) >= PAST_SHARED for place in range(len(sentences))
    )


def past_due(project: dict[str, Any], index: int) -> dict[str, Any] | None:
    """``{"text", "chapters"}`` when the lead's own past has been away too long before chapter ``index + 1``.

    What the plot keeps from the reader until a later chapter is never due.
    """
    past = lead_past(project)
    if past is None or told_in(project, {"line": past["text"]}) > index + 1:
        return None
    names = cast_names(project)
    last = max((
        number for number, chapter in enumerate(project.get("chapters", [])[:index], start=1)
        if _touches(str(chapter.get("content", "") or ""), past, names)
    ), default=0)
    away = index - last if last else 0
    waited = away >= PAST_AFTER if last else index >= PAST_BY
    return {"text": past["text"], "chapters": away} if waited else None


def past_note(project: dict[str, Any], index: int) -> str:
    """For the planner of a chapter: what to let the lead run into."""
    due = past_due(project, index)
    if due is None:
        return ""
    away = f"已经 {due['chapters']} 章没有碰到" if due["chapters"] else "正文还没有写到过"
    return (
        f"{away}：{due['text']}。\n本章挑一场，让眼前的处境和那一次有相像的地方，他因此多犹豫一下，或者反而快了一步；"
        "把这一下写进那一场的 choice。路线没有安排他说出来，就只在他自己心里。"
    )


def past_task(project: dict[str, Any], index: int, plan: dict[str, Any]) -> str:
    """The same as a task of the chapter's contract, when the chapter is told by him."""
    due = past_due(project, index)
    lead = lead_of(project)
    if due is None or not told_by_him(project, {"plan": plan}, names_of(lead)):
        return ""
    name = narrated_name(project, index) or names_of(lead)[0]
    return (
        f"眼前的事让{name}想起自己的旧事（{due['text']}），他因此多犹豫一下，或者反而快一步；"
        "一两句念头或一个动作就够；本章没有安排他说出来，就不对人说"
    )
