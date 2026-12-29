"""Rolling re-planning of the next few chapter routes.

Routes for a volume are decided before any prose exists.  DOME's dynamic
detailed outline and WriteHERE's interleaved planning both show that letting
later plans react to what was actually written keeps long stories coherent.
After each settled chapter the director re-plans the next ``window`` unwritten
chapters (default 3, as in novel-studio's sealed 3-chapter window):

* the routes were read through as a whole and corrected before the first
  chapter was written, so a line is changed only where the written text no
  longer lets it stand.  Asked to "adjust" them, the model reworded fifty of
  fifty-two windows, and struck out the notes a chapter in between was going
  to make because nobody had written them yet.  Now it names the words that
  fail and the written sentence that shows it, and the rest of the line stays;
* the volume contract is never touched; a change starts in one of the route
  fields ``goal / conflict / turning_point / ending_hook``;
* routes edited or locked by the author (``source=author`` and
  ``author_fingerprint`` written by the planning editor, ``locked``,
  ``author_locked``), chapters whose plan he has changed by hand and chapters
  that already have prose are skipped;
* the chapter's execution plan is kept and marked ``plan_stale``;
* the adjusted volume routes go through the same deterministic validator as
  before, one change at a time: a change that brings a new fault into any
  route is dropped, the others stay;
* what is left is settled by a second reader who has the written chapters
  themselves before him (``whole_route``): a note may have dropped the half
  sentence that lets the old route stand, and where the route does give way
  all of its lines go along, those the chapter must keep included;
* before all this, what the chapter just written has played already is taken
  out of the routes behind it (``played_out``): the page never forbids playing
  it again, so nobody who looks for what no longer stands would find it;
* every change is returned as a field-level diff for the task event log.
"""
from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Iterable
from copy import deepcopy
from typing import Any

from app.llm.structured_output import PLAN
from app.planning.conflicts import CONFLICT_SCHEMA, accepted_conflicts
from app.planning.played_out import routes_without_what_was_played
from app.planning.route_validation import breaks_author_limit, route_issues, volume_beat
from app.planning.validation import _chinese_bigrams
from app.planning.whole_route import EVENT, FIELD_NAMES, line_at, put_line, settle_whole_routes
from app.story.authority_text import render_events
from app.story.calendar import countdown_lines
from app.story.cast import cast_names
from app.story.chapter_moves import render_recent_moves
from app.story.continuity_state import crowded_items_note, render_items
from app.story.near_text import near_chapters
from app.story.own_plan import changed_by_hand

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

ADJUSTABLE_FIELDS = tuple(FIELD_NAMES)

REPLAN_SYSTEM = """你是长篇小说的分卷编辑。正文已经写到某一章。后面几章的路线在动笔以前就连着读过、改过好几遍，前后是扣着的。
你只做一件事：把写出来的正文和这几章的路线对一遍，找出照不下去的那几处，只改那几处。

只有这几种要改：
1. 路线要用的东西已经毁了、没了、落到拿不回来的人手里，要找的人走了、伤了、闹翻了：换成别的办法。东西只是放在别处、先去取一趟就有的，不用改，排那一章的时候会安排。
2. 路线安排的交接、发现、揭穿、约定，正文里已经办完、说破、看见过了。写成承接它的下一步，不再安排一次。
3. 路线里的数目、日子、说法和正文写出来的不一样，照正文改。后面某一章要还清、凑齐、核完的数目，照现在的进度到不了的，改成到得了的。

下面这些一律不改：
- 只是和“节拍”、卷契约的说法不同；节拍写得更早，路线是照着它改细了的。
- 只是没有提起上一章，或者你觉得可以写得更顺、更满。
- 正文里说定的一件事快到期了，路线没有提：排那一章的时候会交代，不替它写下办成了没有。原来的字一个都没有错、只想在前后添一句的，都不用改。
- 路线里的东西，正文里还没有写到。没有写到不等于没有，多半是中间那几章要做出来的，后面还要用。

每改一处写四样：
- code：方括号里的编号，照抄；
- quote：路线里照不下去的那几个字，逐字照抄，不要抄整行；
- fact：正文那边让它照不下去的原话，从“实际已经发生”“已经发生过的具体事情”“东西现在在哪”或者刚写完那一章的原文里逐字照抄 8 到 60 字；提要和原文说得不一样，照原文；找不出这样一句，就是不用改；
- rewrite：这一行改好以后的全文。quote 以外的字原样留着；只删不补不算改，原来那件事办不成了，写明现在改成怎么办。
不能换掉节拍里的日期和事件，不能挪到别的章，不能提前完成卷目标，也不能添出卷契约以外的大事。章末写最后看得见的一件事：谁做了什么、说了什么、什么来了；不写它意味着什么，不盘点手里还剩什么、还差多少。
多数时候一处也不用改，conflicts 就返回空数组。
只返回严格 JSON：{"conflicts":[{"code":"3.goal","quote":"路线里的原话","fact":"正文里的原话","rewrite":"这一行改好以后的全文"}]}"""

# Of the words around the ones that fail so many stay as they were.
KEEPS_ROUTE = 0.8
# A line that only got shorter by so much, with fewer new words than this, lost something nobody put anything in place of.
CUT, NEW_WORDS = 6, 4
_WORDS = re.compile(r"\w")
SHOWN_FACT = 60


def route_fingerprint(route: dict[str, Any]) -> str:
    """Stable fingerprint of the adjustable route fields (mirrors planning.js)."""
    return "|".join(str(route.get(key, "") or "").strip() for key in ("title", *ADJUSTABLE_FIELDS))


def _locked(route: dict[str, Any], chapter: dict[str, Any]) -> bool:
    return bool(
        route.get("locked")
        or route.get("author_locked")
        or str(route.get("source", "")) in {"author", "manual"}
        or route.get("author_fingerprint")
        or route.get("author_edited_at")
        or str(chapter.get("content", "")).strip()
        or str(chapter.get("authority_state", "")) in {"locked", "accepted", "reviewed"}
        or str(route.get("status", "")) == "written"
    )


def _volume_route(project: dict[str, Any], chapter: dict[str, Any]) -> dict[str, Any] | None:
    route_id = str(chapter.get("route_id", "") or (chapter.get("route") or {}).get("id", ""))
    if not route_id:
        return None
    for volume in project.get("planning", {}).get("volumes", []) or []:
        for route in volume.get("chapters", []) or []:
            if isinstance(route, dict) and str(route.get("id", "")) == route_id:
                return route
    return None


def route_is_locked(project: dict[str, Any], chapter: dict[str, Any]) -> bool:
    """Locked on the chapter copy, or edited/locked in the volume route editor."""
    route = chapter.get("route")
    if not isinstance(route, dict) or _locked(route, chapter):
        return True
    planned = _volume_route(project, chapter)
    if planned is None:
        return False
    if _locked(planned, {}):
        return True
    # The planning editor saves into the volume list; until it is applied to
    # the chapter the two differ, and the volume copy is the author's newer one.
    return route_fingerprint(planned) != route_fingerprint(route)


def replan_targets(project: dict[str, Any], index: int, window: int) -> list[int]:
    chapters = project.get("chapters", [])
    volume_id = str(chapters[index].get("volume_id", "")) if 0 <= index < len(chapters) else ""
    targets = []
    for number in range(index + 1, min(len(chapters), index + 1 + window)):
        chapter = chapters[number]
        route = chapter.get("route")
        if not isinstance(route, dict) or not route:
            continue
        if volume_id and str(chapter.get("volume_id", "")) != volume_id:
            break  # never re-plan across a volume boundary
        if route_is_locked(project, chapter) or changed_by_hand(chapter):
            continue
        targets.append(number)
    return targets


def _volume_for(project: dict[str, Any], chapter: dict[str, Any]) -> dict[str, Any] | None:
    for volume in project.get("planning", {}).get("volumes", []):
        if str(volume.get("id", "")) == str(chapter.get("volume_id", "")):
            return volume
    return None


def _happened(project: dict[str, Any], index: int) -> str:
    chapters = project.get("chapters", [])
    lines = []
    for number in range(max(0, index - 2), index + 1):
        chapter = chapters[number]
        settlement = chapter.get("settlement", {}) if isinstance(chapter.get("settlement"), dict) else {}
        lines.append(
            f"第{number + 1}章《{chapter.get('title', '')}》：{chapter.get('summary', '')}"
            + (f"｜章末状态：{settlement.get('closing_state')}" if settlement.get("closing_state") else "")
            + (f"｜不可逆变化：{'；'.join(settlement.get('irreversible_changes', [])[:4])}" if settlement.get("irreversible_changes") else "")
            + (f"｜悬而未决：{'；'.join(settlement.get('open_questions', [])[:4])}" if settlement.get("open_questions") else "")
        )
    return "\n".join(lines)


def _volume_brief(volume: dict[str, Any] | None) -> str:
    if not volume:
        return "（无卷契约）"
    keys = ("title", "goal", "primary_arena", "ending_state", "irreversible_change", "bridge_to_next")
    return json.dumps({key: volume.get(key, "") for key in keys if volume.get(key)}, ensure_ascii=False)


def _beats_brief(project: dict[str, Any], volume: dict[str, Any] | None, numbers: list[int]) -> str:
    """Dated events the target chapters have to deliver, whatever the route says."""
    fixed = project.get("planning", {}).get("fixed_dates", [])
    lines = []
    for number in numbers:
        beat = volume_beat(volume or {}, number)
        if not beat:
            continue
        due = countdown_lines(beat.get("date"), fixed, 2)
        duties = "；".join(str(item) for item in beat.get("duties", []))
        lines.append(
            f"第{number}章｜{beat.get('date') or '日期未定'}：{beat.get('event', '')}"
            + (f"｜必须写到：{duties}" if duties else "")
            + (f"｜{'；'.join(due)}" if due else "")
        )
    return "\n".join(lines)


def _only_adds(before: str, after: str) -> bool:
    """Whether every word of the old line still stands, in order: then none of them was wrong.

    He is to deliver a copy; a model that took it for another paper, locked
    away in the chapter before, sent him for the key first.  An order still
    open was entered as carried out.  What falls due is laid before the
    planner of its own chapter anyway.
    """
    left = iter(_WORDS.findall(after))
    return all(sign in left for sign in _WORDS.findall(before))


def proven_changes(
    result: Any, rows: list[tuple[str, str, str]], written: str, names: Iterable[str] = ()
) -> list[dict[str, str]]:
    """The proposed changes a sentence of the written part calls for: it speaks of what they are about, and nothing is only struck out or put in."""
    known = set().union(*(_chinese_bigrams(name) for name in names))
    taken = []
    for item in accepted_conflicts(result, rows, written, keep=KEEPS_ROUTE):
        before, after = _chinese_bigrams(item["before"]), _chinese_bigrams(item["after"])
        only_cut = len(after - before) < NEW_WORDS and len(item["after"]) + CUT <= len(item["before"])
        about = (_chinese_bigrams(item["quote"]) | (after - before)) - known
        if not only_cut and not _only_adds(item["before"], item["after"]) and _chinese_bigrams(item["fact"]) & about:
            taken.append(item)
    return taken


async def rolling_replan(
    project: dict[str, Any],
    index: int,
    settings: dict[str, Any],
    completion: Completion,
    *,
    window: int = 3,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ``(project, report)``; ``project`` is a modified copy when routes changed."""
    report: dict[str, Any] = {"targets": [], "changes": [], "kept": [], "reverted": False, "warnings": []}
    targets = replan_targets(project, index, window)
    report["targets"] = [number + 1 for number in targets]
    if not targets:
        return project, report
    volume = _volume_for(project, project["chapters"][targets[0]])
    if volume is not None:
        played, report["kept"], failed = await routes_without_what_was_played(
            project, index, targets, volume, settings=settings, completion=completion,
        )
        report["warnings"] += [failed] if failed else []
        project = _apply_checked(project, index, played, report)
        volume = _volume_for(project, project["chapters"][targets[0]])
    chapters = project["chapters"]
    rows = [
        (f"{number + 1}.{key}", f"第{number + 1}章{FIELD_NAMES[key]}", text)
        for number in targets for key in ADJUSTABLE_FIELDS if (text := str(chapters[number]["route"].get(key, "") or "").strip())
    ]
    routes_text = "\n".join(
        "\n".join([
            f"第{number + 1}章《{chapters[number]['route'].get('title', '')}》",
            *(f"[{code}] {label}：{text}" for code, label, text in rows if code.startswith(f"{number + 1}.")),
        ]) for number in targets
    )
    from app.planning.plot_paths import chosen_path_brief  # local: plot_paths builds on this module

    moves = render_recent_moves(project, index + 1)
    chosen = chosen_path_brief(project, index)
    items = "\n".join(
        part for part in (render_items(project, index + 1, routes_text, 16), crowded_items_note(project, index + 1)) if part
    )
    events = render_events(project, routes_text, index + 1, 2400)
    beats = _beats_brief(project, volume, [number + 1 for number in targets])
    written = "\n\n".join(part for part in (
        f"【实际已经发生】\n{_happened(project, index)}",
        f"【已经发生过的具体事情（不得再安排一次）】\n{events}" if events else "",
        f"【东西现在在哪】\n{items}" if items else "",
        f"【近章推进方式（避免后续路线重复）】\n{moves}" if moves else "",
        f"【第{index + 1}章原文】\n{str(chapters[index].get('content', '')).strip()}" if near_chapters(project, index + 1) else "",
    ) if part)
    user = "\n\n".join(part for part in (
        f"【卷契约（不可修改）】\n{_volume_brief(volume)}",
        f"【节拍（日期和事件不可改）】\n{beats}" if beats else "",
        written,
        f"【作者选定的走向（必须沿用）】\n{chosen}" if chosen else "",
        f"【后面几章的路线】\n{routes_text}",
    ) if part)
    try:
        result, warnings = await completion(
            settings,
            [{"role": "system", "content": REPLAN_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.3,
            max_tokens=1500,
            timeout_seconds=150,
            workload="planning",
            schema=CONFLICT_SCHEMA,
            think=PLAN,
        )
        report["warnings"].extend(warnings)
    except Exception as exc:  # noqa: BLE001 - re-planning is best effort
        report["warnings"].append(f"滚动重规划失败，沿用原路线：{exc}")
        return project, report
    proposals: list[dict[str, Any]] = []
    for item in proven_changes(result, rows, written, cast_names(project)):
        number, key = item["code"].split(".")
        proposal = next((entry for entry in proposals if entry["chapter"] == int(number)), None)
        if proposal is None:
            proposal = {"chapter": int(number), "title": chapters[int(number) - 1]["route"].get("title", ""), "reason": "", "fields": {}}
            proposals.append(proposal)
        proposal["reason"] = proposal["reason"] or f"正文：{item['fact'][:SHOWN_FACT]}"
        proposal["fields"][key] = {"before": item["before"], "after": item["after"], "fact": item["fact"]}
    proposals, kept, failed = await settle_whole_routes(
        project, index, proposals, beats, settings=settings, completion=completion,
    )
    report["kept"] += kept
    if failed:
        report["warnings"].append(failed)
    return _apply_checked(project, index, proposals, report), report


def _apply_checked(project: dict[str, Any], index: int, proposals: list[dict[str, Any]], report: dict[str, Any]) -> dict[str, Any]:
    """The project with every proposal that brings no new fault into a route; what was done is entered in ``report``."""
    if not proposals:
        return project
    chapter = project["chapters"][int(proposals[0]["chapter"]) - 1]
    updated, faults = project, _route_faults(project, _volume_for(project, chapter))
    for proposal in proposals:
        tried, taken = apply_replan_changes(updated, [proposal], index)
        if not taken:
            continue
        tried_faults = _route_faults(tried, _volume_for(tried, chapter))
        if fault := _new_fault(faults, tried_faults):
            report["reverted"] = True
            report["warnings"].append(f"第{proposal['chapter']}章的路线调整没有通过校验，已保留原路线：{fault}")
            continue
        updated, faults = tried, tried_faults
        report["changes"] += taken
    return updated


def _route_faults(project: dict[str, Any], volume: dict[str, Any] | None) -> list[str] | None:
    """What is wrong with each route of the volume, ``None`` for a volume that cannot be checked."""
    if volume is None:
        return []
    try:
        return route_issues(project, volume, volume.get("chapters", []))
    except Exception:  # noqa: BLE001 - such a volume accepts no changes
        return None


def _new_fault(before: list[str] | None, after: list[str] | None) -> str:
    """The first fault a change brings into the volume; one that was there before does not count."""
    if before is None or after is None:
        return "这一卷的路线无法校验"
    return next((
        issue for old, issue in zip(before, after)
        if issue and (not old or (breaks_author_limit(issue) and not breaks_author_limit(old)))
    ), "")


def apply_replan_changes(
    project: dict[str, Any], changes: list[dict[str, Any]], index: int
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Apply field diffs to a copy of ``project``; return ``(copy, applied)``.

    A field is changed only while it still holds the ``before`` value and the
    chapter is still unwritten and not author-owned, so this is also safe to
    replay onto a newer project version after a save conflict.  The execution
    plan is kept and marked stale instead of being wiped (it may be the
    author's own).
    """
    updated = deepcopy(project)
    applied: list[dict[str, Any]] = []
    for change in changes:
        number = int(change.get("chapter", 0) or 0)
        if not 1 <= number <= len(updated.get("chapters", [])):
            continue
        chapter = updated["chapters"][number - 1]
        route = chapter.get("route")
        if not isinstance(route, dict) or route_is_locked(updated, chapter) or changed_by_hand(chapter):
            continue
        diff = {}
        for key, values in (change.get("fields") or {}).items():
            if key == EVENT:
                beat = volume_beat(_volume_for(updated, chapter) or {}, number)
                if beat and str(beat.get(EVENT, "") or "").strip() == str(values.get("before", "") or "").strip():
                    beat[EVENT] = values["after"]
                    diff[key] = values
                continue
            now = line_at(route, key)
            if now is None or now != str(values.get("before", "") or "").strip():
                continue  # no such line, or changed by someone else meanwhile
            put_line(route, key, values["after"])
            diff[key] = values
        if not diff:
            continue
        route["replanned_after_chapter"] = index + 1
        if diff.get("goal"):
            chapter["scene_goal"] = route["goal"]
        if isinstance(chapter.get("plan"), dict) and chapter["plan"]:
            chapter["plan_stale"] = {
                "reason": "rolling_replan", "after_chapter": index + 1, "fields": sorted(diff),
            }
        applied.append({**change, "fields": diff})
    if applied:
        by_id = {
            str(chapter.get("route_id", "")): chapter["route"]
            for chapter in updated["chapters"] if chapter.get("route_id") and isinstance(chapter.get("route"), dict)
        }
        for volume in updated.get("planning", {}).get("volumes", []):
            volume["chapters"] = [
                deepcopy(by_id.get(str(route.get("id", "")), route)) if isinstance(route, dict) else route
                for route in volume.get("chapters", [])
            ]
    return updated, applied
