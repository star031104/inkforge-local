"""What somebody asks who has the whole plan told to him, and the lines that answer him.

Every other reading of a plan holds it against something: the author's text,
the answers, the calendar, itself.  None of them stands in front of a scene
and asks what any listener asks.  He has known for a month how many people
died and meets the woman who counted them, why does he not tell her?  He hands
the officer the proof of his own crime, why is he not arrested?  The first
reader of the book would ask it in chapter twenty, when nothing can be moved
any more.  So somebody who knows no rules hears the plan told from beginning
to end and says what he cannot get over, and a second call, in the author's
place, writes the answer into the lines the chapters are built from.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK, LONG_READ_TOKENS
from app.planning.answers import figures_told_early
from app.planning.conflicts import accepted_conflicts, bare_line, line_with
from app.planning.core_facts import bible_rows, rewrite_bible
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_PLAN_ANSWERS_PROMPT, DIRECTOR_PLAN_QUESTIONS_PROMPT
from app.planning.validation import _chinese_bigrams
from app.planning.volume_agree import people_lines, rewrite_volumes, volume_rows
from app.story.core_facts import authors_words
from app.story.evidence import verify_quote
from app.story.scales import SOURCE as SCALES

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

QUESTIONS, EDITS, ROUNDS = 6, 6, 2
# Questions of the program on top of his.
MORE = 2
# A reason is a clause or two more than the line had.
ROOM = 110
# A rewrite that begins like its line, or is nearly as long, is the line and not a piece of it.
SAME_START, WHOLE_LINE = 4, 0.6
# An edit that keeps its line and only adds what another line has been given already says one thing twice.
KEPT, SAID = 0.9, 0.5
# Where a reason stands best: what a chapter is built from comes first, the bible last.
BEST_PLACE = ("turning_points", "synopsis", "must_keep", "conflict", "goal", "ending_state")
# What a listener is told of the bible once the volumes are written: they tell the rest themselves.
TOLD = ("main_plot", "answer")
# The world book as he hears it: every entry, none at length.
WORLD_ENTRY, WORLD_CHARS = 200, 3600

_TEXT = {"type": "string"}
QUESTIONS_SCHEMA = object_schema({
    "questions": {
        "type": "array", "maxItems": QUESTIONS,
        "items": object_schema({"code": _TEXT, "quote": _TEXT, "ask": _TEXT, "why": _TEXT}),
    },
})
ANSWERS_SCHEMA = object_schema({
    "answers": {
        "type": "array", "maxItems": QUESTIONS + MORE,
        "items": object_schema({
            "number": {"type": "integer"}, "settled": _TEXT, "answer": _TEXT,
            "edits": {"type": "array", "maxItems": EDITS, "items": object_schema({"code": _TEXT, "quote": _TEXT, "rewrite": _TEXT})},
        }),
    },
})


def plan_rows(bible: dict[str, Any], volumes: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """The plan line by line as ``(code, label, text)``: the bible alone, or its spine and answers with all volumes."""
    labels = {"main_plot": "主线", "ending_state": "结局", "stakes_ladder": "代价", "subplots": "支线", "major_character_arcs": "人物变化"}
    rows = [
        (code, labels.get(label, label), text) for code, label, text in bible_rows(bible)
        if (code.startswith(TOLD) if volumes else code.split(".")[0] in labels or code.startswith("answer"))
    ]
    return rows + volume_rows(volumes)


def _told(bible: dict[str, Any], rows: list[tuple[str, str, str]]) -> str:
    """The plan as it is told: what happened before the book, what is behind it, and what happens."""
    answers = bible.get("mystery_answers") or []
    lines, asked = [], ""
    for code, label, text in rows:
        if code.startswith("answer") and (name := code.split(".")[0]) != asked:
            # The question stands on a line of its own: next to the answer it was copied into the answer.
            asked, item = name, answers[int(name.removeprefix("answer")) - 1]
            lines.append(f"（下面这条谜底到第 {item.get('reveal_chapter', '')} 章才揭开。问的是：{item.get('question', '')}）")
        lines.append(f"[{code}] {label}：{text}")
    past = str(bible.get("past", "") or "").strip()
    return "\n".join(([f"从前的事：{past}"] if past else []) + lines)


def _world(project: dict[str, Any]) -> str:
    """What the world book has besides the author's own words: why nobody speaks of a visible error is written there."""
    entries = [item for item in project.get("world_entries") or [] if isinstance(item, dict) and item.get("source") not in ("author", SCALES)]
    entries.sort(key=lambda item: item.get("source") != "affair")
    return "\n".join(
        f"- {item.get('title', '')}：{text[:WORLD_ENTRY]}" for item in entries if (text := " ".join(str(item.get("content", "") or "").split()))
    )[:WORLD_CHARS]


def early_figures(bible: dict[str, Any], volumes: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Questions the program asks itself: a figure one answer holds and a later one is there to settle."""
    answers = [item if isinstance(item, dict) else {} for item in bible.get("mystery_answers") or []]
    chapters = {number: int(item.get("reveal_chapter") or 0) for number, item in enumerate(answers, start=1)}
    texts = {number: f"{item.get('truth', '')}{item.get('reveal', '')}" for number, item in enumerate(answers, start=1)}
    found = []
    for one, other, figure in figures_told_early([str(item.get("question", "")) for item in answers], texts, chapters):
        key = next(key for key in ("truth", "reveal") if figure in str(answers[one - 1].get(key, "")))
        text = str(answers[one - 1][key])
        at = text.index(figure)
        also = [code for code, _label, line in volume_rows(volumes) if figure in line][:8]
        found.append({
            "code": f"answer{one}.{key}", "quote": text[max(0, at - 10):at + len(figure) + 4],
            "ask": f"“{figure}”要到第 {chapters[other]} 章才坐实（{answers[other - 1]['question']}），怎么第 {chapters[one]} 章揭开的这一条里已经写明了？到第 {chapters[other]} 章还有什么新东西？",
            "why": f"同一个数还写在 {'、'.join(also)}。有人这么说过的可以留，这一条里看出来的、读出来的要拿掉。" if also else "先揭开的一条只该让人看出少了什么。",
        })
    return found[:MORE]


def usable_questions(raw: Any, rows: list[tuple[str, str, str]], most: int = QUESTIONS) -> list[dict[str, str]]:
    """Questions that point at a line of the plan, or at what its label says of it, and tell what is wrong there.

    钟四娘拿前两回小潮水痕验过他 stood in what the tenth chapter was bound to,
    and no chapter told of those two tides.  The listener asked for them twice,
    quoted the label, and was not heard.
    """
    by_code, asked = {code: (label, text) for code, label, text in rows}, []
    for item in raw.get("questions", []) if isinstance(raw, dict) and isinstance(raw.get("questions"), list) else []:
        if not isinstance(item, dict):
            continue
        ask, why, quote = (str(item.get(key, "") or "").strip() for key in ("ask", "why", "quote"))
        named = str(item.get("code", "") or "").strip().strip("[]")
        code = line_with(quote, named, by_code)
        if not code and named not in by_code:
            code = next((other for other, (_label, text) in by_code.items() if verify_quote(text, quote, 0.75)["verified"]), "")
        if len(ask) >= 8 and code:
            asked.append({"code": code, "quote": quote, "ask": ask, "why": why})
    return asked[:most]


def listed_questions(questions: list[dict[str, str]]) -> str:
    """The questions as the author gets them, numbered from one."""
    return "\n".join(
        f"{number}. {item['ask']}（引出它的是 [{item['code']}]“{item['quote']}”；{item['why']}）" for number, item in enumerate(questions, start=1)
    )


def numbered_answers(raw: Any, questions: list[dict[str, str]]) -> list[tuple[dict[str, str], dict[str, Any]]]:
    """Every answer next to the question it names."""
    answers = raw.get("answers") if isinstance(raw, dict) else None
    return [
        (questions[item["number"] - 1], item) for item in (answers if isinstance(answers, list) else [])
        if isinstance(item, dict) and isinstance(item.get("number"), int) and 1 <= item["number"] <= len(questions)
    ]


def _whole(edit: dict[str, Any], by_code: dict[str, tuple[str, str]], anew: str = "") -> dict[str, Any]:
    """The edit with the whole line for its quote when the whole line was written anew: an answer changes more of it than one phrase.

    The line ``anew`` is one that had to be shortened, so whatever comes back is all of it.
    """
    code = str(edit.get("code", "") or "").strip().strip("[]")
    label, text = by_code.get(code, ("", ""))
    rewrite, quote = bare_line(edit.get("rewrite"), label), str(edit.get("quote", "") or "").strip()
    if text and code == anew:
        return {**edit, "quote": text}
    if not text or not verify_quote(f"{label}：{text}", quote, 0.75)["verified"]:
        return edit
    # 换来缺页登记 with a reason behind it is the end of the line still, however long the reason is.
    piece = rewrite[:SAME_START] == quote[:SAME_START] != text[:SAME_START]
    return {**edit, "quote": text} if rewrite[:SAME_START] == text[:SAME_START] or not piece and len(rewrite) >= WHOLE_LINE * len(text) else edit


def _place(code: str) -> tuple[str, int]:
    """``(volume, how well a reason stands there)``; the bible is a place of its own."""
    volume, _, rest = code.partition(".") if code[:1].isdigit() else ("", "", code)
    key = rest.partition(".")[0]
    return volume, BEST_PLACE.index(key) if volume and key in BEST_PLACE else len(BEST_PLACE)


def added_words(edit: dict[str, str]) -> set[str]:
    return _chinese_bigrams(edit["after"]) - _chinese_bigrams(edit["before"])


def only_repeats(edit: dict[str, str], others: list[set[str]]) -> bool:
    """Whether an edit keeps its line and adds to it nothing but what one of the ``others`` has been given already."""
    before, added = _chinese_bigrams(edit["before"]), added_words(edit)
    keeps = len(before & _chinese_bigrams(edit["after"])) >= KEPT * len(before)
    return bool(added) and keeps and any(words and len(added & words) >= SAID * min(len(added), len(words)) for words in others)


def said_once(edits: list[dict[str, str]]) -> list[dict[str, str]]:
    """The edits without those that only write the same reason into one more line of a volume.

    Why the old man had kept silent for two months stood in ten lines of the
    plan, and every chapter built on one of them would have explained it again.
    """
    told: dict[str, list[set[str]]] = {}
    kept = []
    for edit in sorted(edits, key=lambda item: (not _place(item["code"])[0], _place(item["code"])[1])):
        volume = _place(edit["code"])[0]
        if only_repeats(edit, told.get(volume, []) if volume else [words for lines in told.values() for words in lines]):
            continue
        told.setdefault(volume, []).append(added_words(edit))
        kept.append(edit)
    return [edit for edit in edits if edit in kept]


def answering_edits(answer: Any, question: dict[str, str], rows: list[tuple[str, str, str]], settled: str, author: str) -> list[dict[str, str]]:
    """The rewritten lines of one answer, each with a line that exists and a quote from it."""
    edits, by_code = answer.get("edits") if isinstance(answer, dict) else None, {code: (label, text) for code, label, text in rows}
    # What made him ask is proof enough, and the line it stands in is never too short to be one.
    fact, anew = by_code.get(question["code"], ("", question["quote"]))[1], question.get("anew", "")
    raw = {"conflicts": [{**_whole(item, by_code, anew), "fact": fact} for item in edits or [] if isinstance(item, dict)]}
    return accepted_conflicts(raw, rows, settled, room=ROOM, author=author)


def usable_edits(answer: Any, question: dict[str, str], rows: list[tuple[str, str, str]], settled: str, author: str) -> list[dict[str, str]]:
    """The same with one reason written once."""
    return said_once(answering_edits(answer, question, rows, settled, author))


def _apply(
    bible: dict[str, Any], volumes: list[dict[str, Any]], changes: list[dict[str, str]]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    own = [change for change in changes if not change["code"][:1].isdigit()]
    return rewrite_bible(bible, own) if own else bible, rewrite_volumes(volumes, [change for change in changes if change not in own])


async def question_plan(
    project: dict[str, Any], bible: dict[str, Any], volumes: list[dict[str, Any]], completion: Completion
) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    """``(bible, volumes, notes)`` with the answers to a listener's questions in their lines.  Never stops planning.

    What has been settled this way stays under ``explained`` in the bible, a
    line for each question: the reading that follows holds the volumes against it.
    """
    people, world = people_lines(project), _world(project)
    settled = "\n\n".join(part for part in (
        author_block(project, project.get("production_spec", "") or project.get("premise", ""), 9000, 2600),
        f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
        f"【人物卡】\n{people}" if people else "",
        f"【世界书】\n{world}" if world else "",
    ) if part)
    settings, author, notes, before = project.get("settings", {}), authors_words(project), [], []
    for _round in range(ROUNDS):
        rows = plan_rows(bible, volumes)
        told = f"【大纲】\n{_told(bible, rows)}"
        heard = "\n\n【上一遍问过的，和写进大纲的答复】\n" + "\n".join(f"- {line}" for line in before) if before else ""
        try:
            raw, _warnings = await completion(
                settings,
                [{"role": "system", "content": DIRECTOR_PLAN_QUESTIONS_PROMPT}, {"role": "user", "content": f"{settled}\n\n{told}{heard}"}],
                temperature=0.4, max_tokens=1800, timeout_seconds=240, workload="planning", schema=QUESTIONS_SCHEMA,
                think=CHECK, think_tokens=LONG_READ_TOKENS,
            )
            questions = [*early_figures(bible, volumes), *usable_questions(raw, rows)]
            if not questions:
                break
            raw, _warnings = await completion(
                settings,
                [{"role": "system", "content": DIRECTOR_PLAN_ANSWERS_PROMPT}, {"role": "user", "content": f"{settled}\n\n{told}\n\n【听众的追问】\n{listed_questions(questions)}"}],
                temperature=0.4, max_tokens=5000, timeout_seconds=300, workload="planning", schema=ANSWERS_SCHEMA,
                think=CHECK, think_tokens=LONG_READ_TOKENS,
            )
        except Exception as exc:  # noqa: BLE001 - a plan nobody has asked about is still a plan
            notes.append(f"没有人把大纲从头听一遍：{str(exc)[:120]}")
            break
        changes: dict[str, dict[str, str]] = {}
        for question, answer in numbered_answers(raw, questions):
            reply = str(answer.get("answer", "") or "").strip()
            edits = [item for item in usable_edits(answer, question, rows, f"{settled}\n{told}", author) if item["code"] not in changes]
            before.append(f"问：{question['ask']}" + (f"答：{reply}" if reply else ""))
            if edits:
                changes |= {item["code"]: item for item in edits}
                notes.append(f"听众追问“{question['ask'][:60]}”，写进大纲 {len(edits)} 处：{reply[:90]}")
        if not changes:
            break
        # All of them at once: every code counts the sentences as the listener heard them.
        bible, volumes = _apply(bible, volumes, list(changes.values()))
    return {**bible, "explained": before} if before else bible, volumes, notes
