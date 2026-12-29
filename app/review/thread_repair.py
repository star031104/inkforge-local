"""LLM-assisted repair of plot-thread debts with verbatim evidence.

The manuscript health gate fails when threads stay silent for many chapters or
are closed without a recorded payoff.  Often the prose *did* advance or pay the
thread off and only the memory ledger missed it.  This module shows the model
the thread contract plus the most relevant later paragraphs, asks for a
verdict, and applies only what a verbatim quote from the cited chapter
supports.  Threads the text never settled are kept open and summarised into a
closing brief the author (or a later writing pass) can act on.

The paragraphs were shown one by one, cut out of their page.  他出来递过去：“全页。”
does not say to whom; the clerk of the morning was named as the one who has the
list of the dead, and every plan after that was told so.  So a paragraph comes
with its neighbours, and a sentence that names somebody who is neither near the
quotation nor a party to the thread gives way to the quotation itself.

Only what came after the last chapter that moved the thread was shown.  How many
died was answered aloud in the twenty-eighth chapter, 实死一百一十八人，我认; the
chapter wrote "moved on" beside it, two more did, and at the end of the book the
question was called a debt over five paragraphs of the thirtieth.  So what every
chapter put down about the thread itself goes along, with its sentence.
"""
from __future__ import annotations

import re
from copy import deepcopy
from typing import Any, Awaitable, Callable

from app.core.clock import utc_now
from app.review.manuscript_quality import memory_integrity_issues
from app.story.cast import card_names
from app.story.memory import normalize_thread_status, thread_lifecycle

REPAIR_CATEGORIES = {"线索债务", "线索回收缺口", "线索契约不完整"}
VERDICTS = {"resolved", "advanced", "deferred", "drop", "open"}
_STRIP_RE = re.compile(r"[\s　，。！？；：、“”‘’（）《》〈〉【】…—\-,.!?;:'\"()\[\]<>·~～]+")
_MIN_QUOTE = 8
_EXCERPT = 220
# So much of the paragraph before and after it comes along, and so many paragraphs around a quotation are its scene.
_BESIDE, _AROUND = 80, 10
# Of the chapters that moved a thread so many are laid out, each with what it wrote and its sentence; the oldest go first.
_MOVES, _MOVED, _SAID, _LOOKED_UP = 14, 110, 80, 3

THREAD_REPAIR_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "threads": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "verdict": {"type": "string", "enum": sorted(VERDICTS)},
                    "chapter": {"type": "integer"},
                    "quote": {"type": "string"},
                    "payoff": {"type": "string"},
                    "latest": {"type": "string"},
                    "expected_payoff": {"type": "string"},
                    "reason": {"type": "string"},
                    "suggestion": {"type": "string"},
                },
                "required": ["id", "verdict"],
            },
        }
    },
    "required": ["threads"],
}

THREAD_REPAIR_PROMPT = """你是长篇小说的连续性编辑，负责核对“伏笔/线索账本”与正文是否一致。
对每条线索，阅读给出的正文摘录与章节梗概，给出一个判定：
- resolved：正文已经实际回答或兑现了这条线索。必须给出 chapter（章号）和 quote（从该章摘录里逐字复制的一句原文，至少 10 个字），payoff 写一句“在第几章如何兑现”。
- advanced：正文推进了线索但尚未兑现。必须给出 chapter 和逐字 quote，latest 写一句最新进展。
- deferred：正文没有推进，但按故事结构它本就属于后续卷/终局，可以有意延后。reason 写清延后理由。
- drop：这是规划阶段的次要设想，正文从未真正向读者承诺过，读者不会期待回收。reason 写理由。
- open：读者会期待回收，但正文既没推进也没兑现，属于真实的线索债务。suggestion 写一句应在后文如何回收。
规则：
1. quote 必须逐字来自给出的摘录或“各章写到它”里的原文，不得改写、拼接或编造；找不到原文就不要判 resolved/advanced。
2. 不确定时选 open，不要为了消除债务而勉强判定。
   账本写着“推进中”，不等于没有回答：先看“各章写到它”，前面哪一章已经把标题问的事说出来了，就判 resolved，写那一章的章号，引那一章的原文；后面几章再提到它，不改变这一点。
3. 如线索缺少“预期回收”，在 expected_payoff 中补一句它最终要回答或兑现什么。
只输出 JSON：{"threads":[{"id":"...","verdict":"...","chapter":0,"quote":"","payoff":"","latest":"","expected_payoff":"","reason":"","suggestion":""}]}"""

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]


def _norm(text: Any) -> str:
    return _STRIP_RE.sub("", str(text or ""))


def _bigrams(text: str) -> set[str]:
    clean = _norm(text)
    return {clean[i : i + 2] for i in range(len(clean) - 1)}


def _rows(project: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for index, chapter in enumerate(project.get("chapters", []), start=1):
        if isinstance(chapter, dict):
            rows.append(
                {
                    "number": index,
                    "title": str(chapter.get("title", f"第{index}章")),
                    "content": str(chapter.get("content", "")),
                    "summary": str(chapter.get("summary", "") or chapter.get("scene_goal", "")),
                }
            )
    return rows


def _written_count(rows: list[dict[str, Any]]) -> int:
    return sum(1 for row in rows if row["content"].strip())


def thread_repair_targets(project: dict[str, Any], issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Threads referenced by repairable integrity issues, debts first."""
    wanted: dict[str, int] = {}
    rank = {"线索回收缺口": 0, "线索债务": 1, "线索契约不完整": 2}
    for issue in issues:
        category = str(issue.get("category", ""))
        source = str(issue.get("source_id", ""))
        if category in REPAIR_CATEGORIES and source:
            wanted[source] = min(wanted.get(source, 9), rank[category])
    threads = [
        thread
        for thread in project.get("memory", {}).get("plot_threads", [])
        if isinstance(thread, dict) and str(thread.get("id", "")) in wanted
    ]
    return sorted(threads, key=lambda item: wanted[str(item.get("id", ""))])


def _paragraphs(content: str) -> list[str]:
    return [text for part in re.split(r"\n+", content) if (text := part.strip())]


def _thread_words(thread: dict[str, Any]) -> list[str]:
    return [str(thread.get(key, "")) for key in ("title", "expected_payoff", "payoff_condition", "latest", "setup")]


def _thread_terms(thread: dict[str, Any]) -> tuple[set[str], set[str]]:
    core = " ".join(_thread_words(thread))
    people = " ".join(str(item) for item in thread.get("stakeholders", []) or [])
    return _bigrams(core), _bigrams(people)


def _moves(project: dict[str, Any], thread: dict[str, Any], rows: list[dict[str, Any]], start: int) -> list[dict[str, Any]]:
    """What each chapter up to ``start`` put down about the thread, or about one that was found to be the same, with its sentence.

    An older book has kept only which chapters they were: of those the passage that speaks most of it is looked up.
    """
    own = {str(thread.get("id", ""))} | {
        str(other.get("id", "")) for other in project.get("memory", {}).get("plot_threads", [])
        if isinstance(other, dict) and other.get("merged_into") == thread.get("id")
    }
    moves, bare = [], []
    for row, chapter in zip(rows, project.get("chapters", []), strict=False):
        settlement = chapter.get("settlement") if isinstance(chapter.get("settlement"), dict) else {}
        updates = [item for item in settlement.get("thread_updates") or [] if isinstance(item, dict) and str(item.get("id", "")) in own]
        page = _norm(row["content"]) if updates else ""
        for update in updates:
            latest, said = str(update.get("latest", "")).strip(), str(update.get("evidence", "")).strip()
            quoted = said[:_SAID] if len(_norm(said[:_SAID])) >= _MIN_QUOTE and _norm(said[:_SAID]) in page else ""
            if row["number"] <= start and (latest or quoted):
                moves.append({"chapter": row["number"], "text": latest[:_MOVED], "quote": quoted})
        if not updates and row["number"] < start and own & {str(item) for item in settlement.get("thread_ids") or []}:
            bare.append(row)
    for row in bare[-_LOOKED_UP:]:
        moves.extend({"chapter": item["chapter"], "text": "", "quote": item["text"]} for item in _evidence(thread, [row], 1, 1))
    return sorted(moves, key=lambda item: item["chapter"])[-_MOVES:]


def _evidence(thread: dict[str, Any], rows: list[dict[str, Any]], start: int, limit: int = 5) -> list[dict[str, Any]]:
    core, people = _thread_terms(thread)
    if not core:
        return []
    scored = []
    for row in rows:
        if row["number"] < start or not row["content"].strip():
            continue
        paragraphs = _paragraphs(row["content"])
        for place, text in enumerate(paragraphs):
            if len(_norm(text)) < 16:
                continue
            grams = _bigrams(text)
            score = 3 * len(core & grams) + len(people & grams)
            if score >= 6:
                before = "".join(paragraphs[max(0, place - 1):place])[-_BESIDE:]
                after = "\n".join(paragraphs[place + 1:place + 3])[:_BESIDE]
                scored.append((score, row["number"], "\n".join(part for part in (before, text[:_EXCERPT], after) if part)))
    scored.sort(key=lambda item: (-item[0], -item[1]))
    picked = sorted(scored[:limit], key=lambda item: item[1])
    return [{"chapter": number, "text": text} for _, number, text in picked]


def _start_chapter(project: dict[str, Any], thread: dict[str, Any], written: int) -> int:
    if normalize_thread_status(thread.get("status")) == "closed":
        return 1
    lifecycle = thread_lifecycle(project, thread, max(0, written - 1))
    last = written - int(lifecycle.get("dormancy", 0) or 0)
    return max(1, last)


def _thread_brief(thread: dict[str, Any], evidence: list[dict[str, Any]], start: int, moves: list[dict[str, Any]] | None = None) -> str:
    lines = [
        f"【线索 {thread.get('id', '')}】{thread.get('title', '')}",
        f"状态：{thread.get('status', 'open')}；类型：{thread.get('type', '')}；回收窗口：{thread.get('target_window', '')}；最近推进：第 {start} 章",
        f"相关人物：{'、'.join(str(x) for x in thread.get('stakeholders', []) or []) or '未填'}",
        f"最近进展：{thread.get('latest') or thread.get('setup') or '未填'}",
        f"预期回收：{thread.get('expected_payoff') or '未填'}",
        f"回收条件：{thread.get('payoff_condition') or '未填'}",
    ]
    if thread.get("payoff"):
        lines.append(f"已记录回收：{thread.get('payoff')}")
    if moves:
        lines.append("各章写到它：")
        lines.extend(
            f"  第{item['chapter']}章：{item['text']}{'原文：' if item['quote'] else ''}{item['quote']}".replace("\n", "\n    ") for item in moves
        )
    if evidence:
        lines.append("相关正文摘录：")
        lines.extend(f"  第{item['chapter']}章：{item['text']}".replace("\n", "\n    ") for item in evidence)
    else:
        lines.append("相关正文摘录：（后续章节中没有找到明显相关段落）")
    return "\n".join(lines)


def _outline(rows: list[dict[str, Any]], start: int) -> str:
    items = [
        f"第{row['number']}章《{row['title']}》：{row['summary'][:70]}"
        for row in rows
        if row["number"] >= start and row["content"].strip()
    ]
    return "\n".join(items[-40:])


def _verify_quote(rows: list[dict[str, Any]], chapter: int, quote: str) -> int:
    """Return the chapter that contains ``quote`` verbatim (cited one first), else 0."""
    needle = _norm(quote)
    if len(needle) < _MIN_QUOTE:
        return 0
    by_number = {row["number"]: row for row in rows}
    cited = by_number.get(int(chapter or 0))
    if cited and needle in _norm(cited["content"]):
        return cited["number"]
    for row in reversed(rows):
        if needle in _norm(row["content"]):
            return row["number"]
    return 0


def _backed(said: str, thread: dict[str, Any], names: dict[str, str], content: str, quote: str) -> str:
    """``said`` where everybody it names stands near the quotation or belongs to the thread; the quotation itself otherwise."""
    paragraphs, needle = _paragraphs(content), _norm(quote)
    place = next((at for at, text in enumerate(paragraphs) if needle in _norm(text) or len(_norm(text)) >= _MIN_QUOTE and _norm(text) in needle), None)
    beside = paragraphs if place is None else paragraphs[max(0, place - _AROUND):place + _AROUND + 1]
    known = "\n".join((*beside, *_thread_words(thread), *(str(item) for item in thread.get("stakeholders") or [])))
    there = {card for alias, card in names.items() if alias in known.casefold()}
    return said if all(card in there for alias, card in names.items() if alias in said.casefold()) else quote


def _validate(result: Any) -> None:
    if not isinstance(result, dict) or not isinstance(result.get("threads"), list):
        raise ValueError("线索维修结果缺少 threads 数组")


def _apply_verdict(
    thread: dict[str, Any],
    verdict: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    book_finished: bool,
    names: dict[str, str] | None = None,
) -> tuple[str, dict[str, Any]]:
    kind = str(verdict.get("verdict", "open")).strip().casefold()
    if kind not in VERDICTS:
        kind = "open"
    record: dict[str, Any] = {
        "id": str(thread.get("id", "")),
        "title": str(thread.get("title", "")),
        "verdict": kind,
        "reason": str(verdict.get("reason", "")).strip()[:200],
    }
    expected = str(verdict.get("expected_payoff", "")).strip()
    if expected and not str(thread.get("expected_payoff", "")).strip():
        thread["expected_payoff"] = expected[:200]
        record["filled_expected_payoff"] = True
    stamp = utc_now()
    if kind in {"resolved", "advanced"}:
        chapter = _verify_quote(rows, int(verdict.get("chapter", 0) or 0), str(verdict.get("quote", "")))
        if not chapter:
            record["verdict"] = "open"
            record["downgraded"] = "引文无法在正文中逐字找到，未自动应用"
            record["suggestion"] = str(verdict.get("suggestion", "")).strip()[:200]
            return "open", record
        quote = str(verdict.get("quote", "")).strip()[:160]
        previous = int(thread.get("last_advanced_chapter", 0) or 0)
        if kind == "advanced" and chapter <= previous:
            record["verdict"] = "open"
            record["downgraded"] = f"引文出自第 {chapter} 章，不晚于账本里的最近推进（第 {previous} 章），不算新进展"
            record["suggestion"] = str(verdict.get("suggestion", "")).strip()[:200]
            return "open", record
        record.update({"chapter": chapter, "quote": quote})
        page = next((row["content"] for row in rows if row["number"] == chapter), "")
        thread["last_advanced_chapter"] = max(int(thread.get("last_advanced_chapter", 0) or 0), chapter)
        thread.setdefault("evidence_log", [])
        if isinstance(thread["evidence_log"], list):
            thread["evidence_log"] = (thread["evidence_log"] + [
                {"chapter": chapter, "quote": quote, "source": "ai-thread-repair", "at": stamp}
            ])[-8:]
        if kind == "resolved":
            told = f"第 {chapter} 章兑现：{quote}"
            payoff = _backed(str(verdict.get("payoff", "")).strip() or told, thread, names or {}, page, told)
            thread.update(status="closed", payoff=payoff[:240], payoff_chapter=chapter)
            record["payoff"] = thread["payoff"]
        else:
            latest = _backed(str(verdict.get("latest", "")).strip() or quote, thread, names or {}, page, quote)
            thread.update(status="progressing", latest=latest[:200])
            record["latest"] = thread["latest"]
        thread["repaired_by_ai"] = stamp
        return kind, record
    if kind == "deferred":
        if book_finished or normalize_thread_status(thread.get("status")) == "closed":
            record["verdict"] = "open"
            record["downgraded"] = "全书已写完，不能再延后，需要在正文中回收"
            record["suggestion"] = str(verdict.get("suggestion", "")).strip()[:200]
            return "open", record
        thread.update(status="deferred", deferred_reason=record["reason"] or "AI 判定属于后续卷线索")
        thread["repaired_by_ai"] = stamp
        return kind, record
    if kind == "drop":
        if str(thread.get("target_window", "")) == "endgame":
            record["verdict"] = "open"
            record["downgraded"] = "终局线索不自动撤销"
            record["suggestion"] = str(verdict.get("suggestion", "")).strip()[:200]
            return "open", record
        thread.update(
            status="deferred",
            deferred_reason=f"AI 判定为未向读者承诺的次要线索，已撤出账本：{record['reason']}"[:240],
            retired_by_ai=stamp,
        )
        return kind, record
    record["suggestion"] = str(verdict.get("suggestion", "")).strip()[:200]
    return "open", record


def closing_items(
    working: dict[str, Any], suggestions: dict[str, str]
) -> list[dict[str, Any]]:
    """Every thread that still fails the integrity check after repair."""
    stale = {
        str(item.get("source_id", ""))
        for item in memory_integrity_issues(working)
        if item.get("category") in {"线索债务", "线索回收缺口"}
    }
    items = []
    for thread in working.get("memory", {}).get("plot_threads", []):
        if not isinstance(thread, dict) or str(thread.get("id", "")) not in stale:
            continue
        items.append(
            {
                "id": str(thread.get("id", "")),
                "title": str(thread.get("title", "")),
                "expected_payoff": str(thread.get("expected_payoff", "") or "给出明确答案或结果"),
                "condition": str(thread.get("payoff_condition", "")),
                "stakeholders": [str(x) for x in thread.get("stakeholders", []) or []][:6],
                "suggestion": suggestions.get(str(thread.get("id", "")), ""),
            }
        )
    return items


def closing_brief(items: list[dict[str, Any]]) -> str:
    """Planning instruction that asks a later writing pass to pay these threads off."""
    if not items:
        return ""
    lines = ["请在后续章节（或新增收束章/收束卷）中逐条回收以下仍悬而未决的线索，每条给出可被读者感知的兑现场面："]
    for index, item in enumerate(items, start=1):
        hint = item.get("suggestion") or ""
        lines.append(
            f"{index}. {item['title']}——应兑现：{item['expected_payoff']}" + (f"；建议：{hint}" if hint else "")
        )
    return "\n".join(lines)


async def repair_plot_threads(
    project: dict[str, Any],
    issues: list[dict[str, Any]],
    completion: Completion,
    *,
    batch_size: int = 5,
    max_threads: int = 40,
    timeout_seconds: float = 150,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return a repaired project copy and a report; the input is not mutated."""
    working = deepcopy(project)
    rows = _rows(working)
    written = _written_count(rows)
    target_total = int(working.get("narrative", {}).get("target_chapters", 0) or 0)
    book_finished = bool(written) and written >= target_total > 0
    targets = thread_repair_targets(working, issues)[:max_threads]
    report: dict[str, Any] = {
        "checked": len(targets),
        "resolved": [],
        "advanced": [],
        "deferred": [],
        "dropped": [],
        "open": [],
        "warnings": [],
        "closing_brief": "",
        "at": utc_now(),
    }
    if not targets:
        return working, report
    settings, names = working.get("settings", {}), card_names(working)
    for offset in range(0, len(targets), batch_size):
        batch = targets[offset : offset + batch_size]
        starts = {str(t.get("id", "")): _start_chapter(working, t, written) for t in batch}
        briefs = [
            _thread_brief(t, _evidence(t, rows, start), start, _moves(working, t, rows, start))
            for t in batch for start in (starts[str(t.get("id", ""))],)
        ]
        messages = [
            {"role": "system", "content": THREAD_REPAIR_PROMPT},
            {
                "role": "user",
                "content": (
                    f"作品：《{working.get('title', '')}》；已写 {written} 章，目标 {target_total or '未定'} 章"
                    f"{'（全书已写完）' if book_finished else ''}。\n\n章节梗概：\n"
                    + _outline(rows, min(starts.values()))
                    + "\n\n待核对线索：\n\n"
                    + "\n\n".join(briefs)
                ),
            },
        ]
        try:
            result, warnings = await completion(
                settings,
                messages,
                max_tokens=2400,
                timeout_seconds=timeout_seconds,
                temperature=0.2,
                validate=_validate,
                workload="critic",
                schema=THREAD_REPAIR_SCHEMA,
            )
        except Exception as exc:  # noqa: BLE001 - one failed batch must not lose the others
            report["warnings"].append(f"第 {offset // batch_size + 1} 批线索核对失败：{str(exc)[:160]}")
            for thread in batch:
                report["open"].append({"id": str(thread.get("id", "")), "title": str(thread.get("title", "")), "verdict": "open", "suggestion": ""})
            continue
        report["warnings"].extend(warnings)
        answered = {
            str(item.get("id", "")): item
            for item in result.get("threads", [])
            if isinstance(item, dict)
        }
        for thread in batch:
            verdict = answered.get(str(thread.get("id", "")), {"verdict": "open"})
            kind, record = _apply_verdict(thread, verdict, rows, book_finished=book_finished, names=names)
            bucket = {"drop": "dropped"}.get(kind, kind)
            report[bucket].append(record)
    suggestions = {item["id"]: str(item.get("suggestion", "")) for item in report["open"]}
    report["closing_items"] = closing_items(working, suggestions)
    report["closing_brief"] = closing_brief(report["closing_items"])
    memory = working.setdefault("memory", {})
    memory["thread_repair_log"] = (list(memory.get("thread_repair_log", []) or []) + [
        {
            "at": report["at"],
            "checked": report["checked"],
            "resolved": len(report["resolved"]),
            "advanced": len(report["advanced"]),
            "deferred": len(report["deferred"]),
            "dropped": len(report["dropped"]),
            "open": len(report["open"]),
        }
    ])[-20:]
    return working, report


def summarize_thread_repair(report: dict[str, Any]) -> str:
    return (
        f"线索维修：核对 {report.get('checked', 0)} 条，回收 {len(report.get('resolved', []))}、"
        f"推进 {len(report.get('advanced', []))}、延后 {len(report.get('deferred', []))}、"
        f"撤出 {len(report.get('dropped', []))}，仍需正文回收 {len(report.get('open', []))}"
    )
