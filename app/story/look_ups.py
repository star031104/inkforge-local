"""What was looked up about the real world, and how whoever plans, writes and checks a chapter is told.

A look-up is one question with the few facts that answer it, each in our own
words and with the pages it stands on::

    {"id", "question", "query", "chapter_id", "by": "auto"|"author", "enabled", "answered",
     "facts": [{"text", "sure", "differs", "sources": [{"title", "url", "site", "date"}]}],
     "clashes": [{"text", "with"}], "created_at"}

They stand in ``project["research"]["notes"]``, so the author can read them,
switch one off or throw it out.  What contradicts the book goes to ``clashes``:
the author sees it, no writer does.  A question without an answer is kept with
no facts, or it would be asked and paid for again.
"""
from __future__ import annotations

from typing import Any

from app.story.memory import nearness

TITLE = "查到的现实资料"
KEPT_NOTES = 160
# So many facts, and so much text, reach a prompt.
SHOWN_FACTS, SHOWN_CHARS = 14, 2000
# Of what was looked up for other chapters, the few questions this one is about as well.
OTHERS = 3
SURE, SINGLE = "几处资料说法一致", "只有一处这样说，别写死"

RULES = """动笔前查来的，只为让细节不出错：
- 本书的设定、人物卡、规则和前文另有说法的，一律照本书，不拿现实去改它；书里是架空的朝代、地方，照本书自己的官名和叫法写。
- 用得上才用，一场至多一两处，化进人物手上的动作、眼前的东西、说的行话里；不让旁白讲解，不一条条列出来，不提资料和出处。
- 换成这本书的话写，不照抄下面的措辞。视角人物当时不会知道的，不让他说破。
- 下面没有写到的年份、数目、官名、药名，拿不准就写得含糊些，不要装作确有其事。"""

AUDIT_RULES = (
    "正文写到同一件事而写得和下面相反的（步骤颠倒、东西那时候还没有、做的人不对），报 medium，authority_evidence 抄下面那一条；"
    "标着“别写死”“说法不一”的不拿来报错；没有用上不是问题；本书的设定和规则另有说法的，以本书为准，不算错。"
)


def notes_of(project: dict[str, Any]) -> list[dict[str, Any]]:
    research = project.get("research") if isinstance(project.get("research"), dict) else {}
    notes = research.get("notes")
    return [note for note in notes if isinstance(note, dict)] if isinstance(notes, list) else []


def _facts(note: dict[str, Any]) -> list[dict[str, Any]]:
    facts = note.get("facts")
    return [fact for fact in facts if isinstance(fact, dict) and str(fact.get("text", "")).strip()] if isinstance(facts, list) else []


def _words(note: dict[str, Any]) -> str:
    return " ".join([str(note.get("question", "")), *(str(fact["text"]) for fact in _facts(note))])


def notes_for(project: dict[str, Any], index: int, text: str) -> list[dict[str, Any]]:
    """The look-ups of chapter ``index + 1``, then the ones of other chapters that ``text`` is about too."""
    usable = [note for note in notes_of(project) if note.get("enabled", True) is not False and _facts(note)]
    chapters = project.get("chapters", [])
    here = str(chapters[index].get("id", "")) if 0 <= index < len(chapters) else ""
    own = [note for note in usable if here and str(note.get("chapter_id", "")) == here]
    others = [note for note in usable if note not in own]
    # Whoever asks about 验尸 wants the look-up on 验尸 whichever chapter it was made for; one shared word is chance.
    about = [_shared(note, text) for note in others]
    near = nearness(text, [_words(note) for note in others]) if others else []
    ranked = sorted((place for place in range(len(others)) if about[place]), key=lambda place: -near[place])
    return own + [others[place] for place in ranked[:OTHERS]]


def _shared(note: dict[str, Any], text: str) -> bool:
    """Whether ``text`` speaks of what was asked: two different words of the search stand in it."""
    words = {word for word in str(note.get("query", "") or note.get("question", "")).split() if len(word) > 1}
    return sum(word in text for word in words) >= min(2, len(words) or 1)


def _line(fact: dict[str, Any]) -> str:
    differs = str(fact.get("differs", "") or "").strip()
    how = f"说法不一：{differs}" if differs else SURE if fact.get("sure") else SINGLE
    return f"- {str(fact['text']).strip()}（{how}）"


def render_facts(project: dict[str, Any], index: int, text: str, limit: int = SHOWN_CHARS) -> str:
    """The questions and what was found, without any rule; empty where nothing fits."""
    lines: list[str] = []
    size = count = 0
    for note in notes_for(project, index, text):
        block = []
        for fact in _facts(note):
            line = _line(fact)
            if count >= SHOWN_FACTS or size + len(line) > limit:
                break
            block.append(line)
            size, count = size + len(line), count + 1
        if block:
            # An old note does not say; only one that says no is marked.
            open_still = "（问的这件事没有查到，下面只是相关的；没查到的那一点写得含糊些）" if note.get("answered") is False else ""
            lines += [f"〔{str(note.get('question', '')).strip()}〕{open_still}", *block]
    return "\n".join(lines)


def render_look_ups(project: dict[str, Any], index: int, text: str, limit: int = SHOWN_CHARS) -> str:
    """For whoever plans or writes the chapter."""
    facts = render_facts(project, index, text, limit)
    return f"{RULES}\n{facts}" if facts else ""


def render_for_audit(project: dict[str, Any], index: int, text: str, limit: int = SHOWN_CHARS) -> str:
    """For whoever checks it."""
    facts = render_facts(project, index, text, limit)
    return f"{AUDIT_RULES}\n{facts}" if facts else ""


def add_notes(research: dict[str, Any], notes: list[dict[str, Any]]) -> dict[str, Any]:
    """``research`` with ``notes`` added; when there are too many, the oldest nobody asked for go first."""
    kept = [*(note for note in research.get("notes") or [] if isinstance(note, dict)), *notes]
    while len(kept) > KEPT_NOTES:
        kept.pop(next((place for place, note in enumerate(kept) if note.get("by") != "author"), 0))
    return {**research, "notes": kept}
