"""Persisted shape of the planning section (master plan, volumes, chapter routes)."""
from __future__ import annotations

import re
import uuid
from typing import Any

from app.core.schema_validation import whole_number
from app.story.debate import has_debate, normalize_debate
from app.story.history import parse_year


def empty_planning() -> dict[str, Any]:
    return {
        "version": 1,
        "master": {
            "theme": "",
            "reader_promise": "",
            "central_conflict": "",
            "story_engine": "",
            "ending_state": "",
            "full_outline": "",
            "main_plot": "",
            "theme_progression": "",
            "pacing_plan": "",
            "stakes_ladder": [],
            "major_character_arcs": [],
            "subplots": [],
            "historical_nodes": [],
        },
        "volumes": [],
    }


def ensure_planning_defaults(value: Any) -> dict[str, Any]:
    planning = value if isinstance(value, dict) else {}
    planning.setdefault("version", 1)
    if not isinstance(planning.get("master"), dict):
        planning["master"] = {}
    master = planning["master"]
    for key in (
        "theme",
        "reader_promise",
        "central_conflict",
        "story_engine",
        "ending_state",
        "full_outline",
        "main_plot",
        "theme_progression",
        "pacing_plan",
    ):
        master.setdefault(key, "")
    for key in (
        "stakes_ladder",
        "major_character_arcs",
        "subplots",
        "historical_nodes",
    ):
        if not isinstance(master.get(key), list):
            master[key] = []
    master["mystery_answers"] = normalize_mystery_answers(master.get("mystery_answers"))
    master["reader_anchors"] = normalize_reader_anchors(master.get("reader_anchors"))
    master["core_facts"] = normalize_core_facts(master.get("core_facts"))
    # 韩敬斋：为的是修塘的银子……: why whoever stands behind an answer did it; planners read it, the writer never does.
    if "reasons" in master:
        master["reasons"] = _strings(master["reasons"])
    planning["fixed_dates"] = normalize_fixed_dates(planning.get("fixed_dates"))
    if not isinstance(planning.get("volumes"), list):
        planning["volumes"] = []
    # Last 开写前设定预检 result (app.planning.preflight); additive, {} = never run.
    if not isinstance(planning.get("preflight"), dict):
        planning["preflight"] = {}
    clean_volumes = []
    for index, raw in enumerate(planning["volumes"]):
        if not isinstance(raw, dict):
            continue
        volume = raw
        volume.setdefault("id", str(uuid.uuid4()))
        volume.setdefault("number", index + 1)
        volume.setdefault("title", f"第{index + 1}卷")
        volume.setdefault("chapter_start", 1)
        volume.setdefault("chapter_end", volume["chapter_start"])
        for key in (
            "goal",
            "conflict",
            "synopsis",
            "ending_state",
            "bridge_to_next",
            "theme_test",
            "primary_arena",
            "time_span",
            "irreversible_change",
            "character_choice",
            "new_story_question",
        ):
            volume.setdefault(key, "")
        for key in (
            "turning_points",
            "character_arcs",
            "subplots",
            "must_keep",
            "must_avoid",
            "chapters",
        ):
            if not isinstance(volume.get(key), list):
                volume[key] = []
        if "beats" in volume and not isinstance(volume["beats"], list):
            volume["beats"] = []
        volume["chapters"] = [
            normalize_route(item, int(volume["chapter_start"]) + route_index)
            for route_index, item in enumerate(volume["chapters"])
            if isinstance(item, dict)
        ]
        clean_volumes.append(volume)
    planning["volumes"] = clean_volumes
    return planning


def _chapter_number(value: Any) -> int:
    match = re.search(r"\d{1,4}", str(value or ""))
    return int(match.group()) if match else 0


def normalize_mystery_answers(value: Any) -> list[dict[str, Any]]:
    """What really happened behind each mystery; seen by planners, never by the writer.

    ``reveal_chapter`` is 0 when no chapter was named.
    """
    answers = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        question, truth = str(item.get("question", "")).strip(), str(item.get("truth", "")).strip()
        if question and truth:
            answers.append({
                "question": question[:120], "truth": truth[:400],
                "reveal": str(item.get("reveal", "") or "").strip()[:200],
                "reveal_chapter": _chapter_number(item.get("reveal_chapter")),
                # People only the answer names: they have to be met before they are unmasked.
                "newcomers": [
                    {"name": str(person["name"]).strip()[:12], "identity": str(person.get("identity", "") or "").strip()[:40]}
                    for person in item.get("newcomers") or [] if isinstance(person, dict) and str(person.get("name", "")).strip()
                ][:4],
            })
    return answers[:8]


def normalize_core_facts(value: Any) -> list[dict[str, Any]]:
    """What must not be written the wrong way round, with the wrong version next to it."""
    facts = []
    for item in value if isinstance(value, list) else []:
        line = str(item.get("line", "") or "").strip() if isinstance(item, dict) else ""
        if line:
            facts.append({
                "line": line[:80], "wrong": str(item.get("wrong", "") or "").strip()[:60], "secret": item.get("secret") is True,
                # The chapters between which it holds, for what the whole court comes to see (``planning/open_secret.py``).
                **{key: chapter for key in ("from", "until") if (chapter := whole_number(item.get(key)))},
                **({"rule": rule[:80]} if (rule := str(item.get("rule", "") or "").strip()) else {}),
                # The mystery whose chapter these are: it may be given another one.
                **({"answer": answer} if (answer := str(item.get("answer", "") or "").strip()) else {}),
            })
    return facts[:8]


def normalize_reader_anchors(value: Any) -> list[dict[str, Any]]:
    """What the reader must not forget, with the words that show it is on the page."""
    anchors = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "") or "").strip()
        words = item.get("words") if isinstance(item.get("words"), list) else []
        words = list(dict.fromkeys(str(word).strip() for word in words if 2 <= len(str(word).strip()) <= 12))
        if text and words:
            anchors.append({"text": text[:80], "words": words[:5]})
    return anchors[:5]


def normalize_fixed_dates(value: Any) -> list[dict[str, str]]:
    """Story days the author fixed in advance, such as the big tide or a due date."""
    dates = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, dict) and str(item.get("date", "")).strip():
            dates.append({
                "date": str(item["date"]).strip()[:40],
                "event": str(item.get("event", "") or "").strip()[:80],
            })
    return dates[:12]


def _strings(value: Any, limit: int = 8) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()][:limit]


def normalize_route(raw: dict[str, Any], number: int) -> dict[str, Any]:
    route = {
        "id": str(raw.get("id") or uuid.uuid4()),
        "number": number,
        "title": str(raw.get("title") or f"第{number}章").strip(),
        "goal": str(raw.get("goal", "")).strip(),
        "conflict": str(raw.get("conflict", "")).strip(),
        "turning_point": str(raw.get("turning_point", "")).strip(),
        "ending_hook": str(raw.get("ending_hook", "")).strip(),
        "must_keep": _strings(raw.get("must_keep"), 6),
        "must_avoid": _strings(raw.get("must_avoid"), 6),
        "quality_warnings": _strings(raw.get("quality_warnings"), 6),
        "status": str(raw.get("status", "planned")),
        # Historical fiction: free-text in-story date plus numeric year (BCE < 0).
        "story_date": str(raw.get("story_date", "") or "").strip()[:60],
        "story_year": parse_year(raw.get("story_year")),
    }
    # What the reader must understand by the end of the chapter (from the beat sheet).
    reader_learns = str(raw.get("reader_learns", "") or "").strip()[:160]
    if reader_learns:
        route["reader_learns"] = reader_learns
    # Optional debate structure; kept only when filled so ordinary routes stay small.
    debate = normalize_debate(raw.get("debate"))
    if has_debate(debate):
        route["debate"] = debate
    return route
