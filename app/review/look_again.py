"""Every chapter that is written, looked at once more with what the program knows by now, for nothing.

A chapter is read by its critics on the day it is written and never again.  The check for a quotation mark that opens twice
came three days after the chapter with 下月照旧。“五册，核两册。” in it; an editor had struck out two sentences and left the
third standing alone; and that the fourth line of a paper is half a 陈 in one chapter and 吴二狗 seven chapters later nobody
can see who has one chapter in front of him.  A stranger who read the book from the first page to the last named all three.

So whoever opens the health report of his book gets the whole of it looked through by the program: no model is asked, nothing
is changed, and no point is taken off.  What he ticks goes on the list the refinement works through (``repair_list``).
"""
from __future__ import annotations

from typing import Any

from app.review.editorial_workflow import FOUND, enqueue_repair, issue_key
from app.review.local_quality import page_faults
from app.review.said_again import OLD_MATTER_AGAIN, out_of_season
from app.story.anchors import out_of_place
from app.story.cast import cast_names
from app.story.long_quiet import asked_aloud
from app.story.on_paper import written_otherwise
from app.story.read_before import Before, read_before_in
from app.writing.measure import HUMAN, MODELS, last_pages, measure

READ_BEFORE, OTHERWISE = "前面的章写过", "同一行字前后不一样"
# So many sentences of one chapter are shown and asked to be mended at once.
MOST, SHOWN = 6, 70
# Reminded of it once is what the second time is for.
HAD_ENOUGH = 2
LATELY = 3


def _short(text: str) -> str:
    return text if len(text) <= SHOWN else f"{text[:SHOWN]}……"


def _read_before(rows: list[Before]) -> dict[str, Any]:
    rows = sorted(sorted(rows, key=lambda row: -row.share)[:MOST], key=lambda row: row.place)
    told = "；".join(f"“{_short(row.now)}”（第{row.chapter}章）" for row in rows)
    return {
        "severity": "medium", "category": READ_BEFORE,
        "message": f"这 {len(rows)} 句读者在前面的章差不多原样读过：{told}" if len(rows) > 1 else f"这一句读者在前面的章差不多原样读过：{told}",
        "suggestion": "删掉，前后接上；或者只留这一回才有的那半句。后面有人照着做、接着说的，换成一个没有写过的样子，别再用原来那几个字。",
        "evidence": [{"quote": row.now} for row in rows],
        "beside": [{"chapter": row.chapter, "quote": _short(row.said)} for row in rows],
    }


def _old_matter(project: dict[str, Any], index: int, chapter: dict[str, Any], text: str) -> list[dict[str, Any]]:
    matter = out_of_place(project, index, chapter.get("plan"))
    if matter is None or len(matter.chapters) < HAD_ENOUGH:
        return []
    return [
        {
            "severity": "medium", "category": OLD_MATTER_AGAIN, "message": again.line,
            "suggestion": "删掉，前后接上；他正是因为它才改了主意的那一处，只留一个提头。",
            "evidence": [{"quote": said} for _unit, said in again.places],
            "beside": [{"chapter": matter.chapters[-1], "quote": _short(matter.said[-1])}],
        } for again in out_of_season(text, matter)
    ]


def _otherwise(texts: list[str]) -> dict[int, list[dict[str, Any]]]:
    found: dict[int, list[dict[str, Any]]] = {}
    for place, (first, was, before), (number, now, sentence) in written_otherwise(texts):
        found.setdefault(number, []).append({
            "severity": "medium", "category": OTHERWISE,
            "message": f"{place}，这一章写的是“{now}”，第{first}章写的是“{was}”",
            "suggestion": f"是同一张纸的话，照第{first}章改成一样；跟着它念、跟着它对的几行一起改。不是同一张纸，就不用动。",
            "evidence": [{"quote": sentence}], "beside": [{"chapter": first, "quote": _short(before)}],
        })
    return found


def _numbers(text: str) -> dict[str, float]:
    page = measure(text)
    return {"hands": round(page.hands, 1), "mind": round(page.mind, 1), "sentence": round(page.sentence, 1), "long": round(100 * page.long)}


def look_again(project: dict[str, Any]) -> dict[str, Any]:
    """What the program finds in the written chapters, chapter by chapter, and what the whole of them is made of."""
    chapters = [item for item in project.get("chapters", []) or [] if isinstance(item, dict)]
    texts = [str(chapter.get("content", "") or "") for chapter in chapters]
    before, lines, rows = read_before_in(texts, cast_names(project)), _otherwise(texts), []
    for index, (chapter, text) in enumerate(zip(chapters, texts, strict=True)):
        if not text.strip():
            continue
        found = [
            *page_faults(text), *lines.get(index + 1, []), *([_read_before(before[index + 1])] if index + 1 in before else []),
            *_old_matter(project, index, chapter, text),
        ]
        chapter_id = str(chapter.get("id", ""))
        if found:
            rows.append({
                "number": index + 1, "chapter_id": chapter_id, "title": str(chapter.get("title", "")),
                "findings": [{**item, "key": issue_key(chapter_id, item["category"], item["message"])} for item in found],
            })
    written = max((number for number, text in enumerate(texts, start=1) if text.strip()), default=0)
    return {
        "chapters": rows, "count": sum(len(row["findings"]) for row in rows),
        "asked": [{"question": question, "chapters": places} for question, places in asked_aloud(project, written)],
        "prose": {
            "book": _numbers("\n".join(texts)), "lately": _numbers(last_pages(project, written, LATELY)), "human": HUMAN, "models": MODELS,
        } if written else {},
    }


def put_on_the_list(project: dict[str, Any], keys: set[str]) -> int:
    """The findings the author has ticked, on the list of what a refinement mends; how many of them were not on it yet."""
    chapters, added = {str(item.get("id", "")): item for item in project.get("chapters", []) or [] if isinstance(item, dict)}, 0
    for row in look_again(project)["chapters"]:
        for finding in row["findings"]:
            if finding["key"] not in keys:
                continue
            item, existing = enqueue_repair(project, chapters[row["chapter_id"]], finding, source=FOUND)
            if existing and item.get("status") == "resolved":
                # Ticked off once, and there it stands.
                item.update(status="queued", tried=0)
                existing = False
            added += not existing
    return added
