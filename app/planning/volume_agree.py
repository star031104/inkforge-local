"""Read all volumes once, next to the author's text and to the day each answer may come out.

Every field of a volume is written by a call that sees its own field best.
The witness "still keeps silent" in one line and has told everything two lines
above; the half of the tally nobody may ask about before chapter seventeen
lies in its owner's hands in the summary of chapter one to fifteen; an envoy
who came with drums and banners "reveals that he is an envoy".  Each chapter
is built on these lines, so they are read together before the first beat, and
a line is changed only when both sides of the contradiction can be quoted.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.structured_output import CHECK, LONG_READ_TOKENS
from app.planning.comparisons import SENTENCES
from app.planning.conflicts import CONFLICT_SCHEMA, accepted_conflicts
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_VOLUMES_CHECK_PROMPT
from app.planning.reveals import reveal_chapter
from app.planning.schedule import climax_chapter, day_in_volume, last_fixed_day, span_days
from app.story.calendar import StoryDate, days_between, find_dates, parse_story_dates
from app.story.cast import names_of
from app.story.core_facts import authors_words
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

TEXTS = {
    "goal": "目标", "conflict": "冲突", "synopsis": "梗概", "ending_state": "卷末", "bridge_to_next": "接下一卷",
    "irreversible_change": "回不去的变化", "character_choice": "选择", "new_story_question": "新问题",
}
LISTS = {"turning_points": "转折", "character_arcs": "人物变化", "subplots": "支线", "must_keep": "必须守住"}
# What a volume may not have a person do or know before it has happened.
PERSON = {"state": "开书时", "knowledge": "知道", "hard_limits": "不会做", "secrets": "瞒着"}
PERSON_CHARS, PEOPLE_CHARS = 110, 4000
# Volumes read in one call; more of them would no longer be read line by line.
AT_ONCE, ROUNDS = 4, 3
# A day that was reckoned from the number of a chapter is right by a week or so.
ABOUT_DAYS = 8
# 已在第24章被扣问: the list of answers counts in chapters, the story does not.
_CHAPTER = re.compile(r"[在到于]?第\s*[\d零一二三四五六七八九十百]+\s*章(?:里|中|以?前|以?后|时|才|便|就)?")
_BEGINS = re.compile(r"^[，,、；;：:。\s]+")


def volume_rows(volumes: list[dict[str, Any]], first: int = 1) -> list[tuple[str, str, str]]:
    """The volumes line by line as ``(code, label, text)``; what they forbid is no statement."""
    rows = []
    for number, volume in enumerate(volumes, start=first):
        for key, label in TEXTS.items():
            for place, part in enumerate(SENTENCES.findall(str(volume.get(key, "") or "")), start=1):
                if part.strip():
                    rows.append((f"{number}.{key}.{place}", f"第{number}卷{label}", part.strip()))
        for key, label in LISTS.items():
            for place, item in enumerate(volume.get(key) or [], start=1):
                if str(item).strip():
                    rows.append((f"{number}.{key}.{place}", f"第{number}卷{label}", str(item).strip()))
    return rows


def _rewritten(volumes: list[dict[str, Any]], changes: list[dict[str, str]]) -> list[dict[str, Any]]:
    fixed = [{**volume} for volume in volumes]
    for change in changes:
        number, key, place = change["code"].split(".")
        volume, at, after = fixed[int(number) - 1], int(place) - 1, change["after"]
        if not _CHAPTER.search(change["before"]):
            after = _BEGINS.sub("", _CHAPTER.sub("", after))
        if key in LISTS:
            volume[key] = [after if index == at else item for index, item in enumerate(volume[key])]
            continue
        pieces = SENTENCES.findall(str(volume[key]))
        end = pieces[at].strip()[-1:]
        pieces[at] = after if after[-1:] in "。！？；" else after + (end if end in "。！？；" else "")
        volume[key] = "".join(pieces)
    return fixed


def _by_day(volume: dict[str, Any]) -> dict[str, Any]:
    """The turning points in the order of their days; one without a day stays behind the one it follows.

    What the reading had moved from 八月十七 to 七月下旬 still stood behind
    八月十五, and the beats are laid out along this list.
    """
    points, begins = volume.get("turning_points"), next(iter(parse_story_dates(volume.get("time_span"))), None)
    if not isinstance(points, list):
        return volume
    day, placed = (0, 0), []
    for place, text in enumerate(points):
        date, start, _end = next(iter(find_dates(str(text))), (None, 0, 0))
        if date and start <= 2 and date.month and not (begins and date.year and begins.year and date.year != begins.year):
            day = (date.month + (12 if begins and begins.month and date.month < begins.month else 0), date.day or 15)
        placed.append((day, place))
    return {**volume, "turning_points": [points[place] for _day, place in sorted(placed)]}


def spans(volumes: list[dict[str, Any]]) -> list[tuple[int, int]]:
    """``(first, last)`` chapter of every volume; before the plan is saved a volume knows only how many it has."""
    found, end = [], 0
    for volume in volumes:
        start = int(volume.get("chapter_start", 0) or 0) or end + 1
        end = int(volume.get("chapter_end", 0) or 0) or start - 1 + int(volume.get("chapter_count", 0) or 0)
        found.append((start, end))
    return found


def _about(chapter: int, volumes: list[dict[str, Any]], places: list[tuple[int, int]], climax: tuple[int, str]) -> str:
    """七月廿六: where a chapter lies in the days of its volume; the volumes count in days."""
    for volume, (start, end) in zip(volumes, places):
        if start <= chapter <= end:
            return day_in_volume(volume.get("time_span"), start, end, chapter, climax)
    return ""


def _exact_days(text: str) -> list[tuple[StoryDate, str]]:
    return [(date, text[first:last]) for date, first, last in find_dates(text) if date.exact]


def _kept_day(change: dict[str, str], estimates: list[str]) -> dict[str, str]:
    """The change without a day that rests on nothing but where a chapter lies.

    大约八月十六 stood beside chapter twenty-eight, and the confession after the
    flood of 八月十八, planned for 八月二十, was moved in front of the flood.
    """
    guessed = {(date.month, date.day) for text in estimates for date, _written in _exact_days(text)}
    old, after = _exact_days(change["before"]), change["after"]
    for date, written in _exact_days(after):
        if (date.month, date.day) not in guessed or any((date.month, date.day) == (day.month, day.day) for day, _text in old):
            continue
        near = next((text for _day, text in old if abs(days_between(text, written) or 0) <= ABOUT_DAYS), "")
        if near:
            after = after.replace(written, near, 1)
        elif not old and after.startswith(written):
            after = after[len(written):].lstrip("，,、 ")
    return {**change, "after": after}


def _moved_days(volumes: list[dict[str, Any]], changes: list[dict[str, str]], names: list[str]) -> list[dict[str, Any]]:
    """What a volume forbids is not read with the rest: it goes on naming the day something was moved away from."""
    volumes = list(volumes)
    for change in changes:
        old, new = _exact_days(change["before"]), _exact_days(change["after"])
        who = [name for name in names if name in change["before"]]
        index = int(change["code"].split(".")[0]) - 1
        lines = volumes[index].get("must_avoid")
        if len(old) != 1 or len(new) != 1 or old[0][1] == new[0][1] or not isinstance(lines, list):
            continue
        volumes[index] = {**volumes[index], "must_avoid": [
            str(line).replace(old[0][1], new[0][1]) if any(name in str(line) for name in who) else line for line in lines
        ]}
    return volumes


def _schedule(answers: Any, total: int, volumes: list[dict[str, Any]], places: list[tuple[int, int]], big_day: str) -> tuple[str, list[str]]:
    """The answers with the chapter each comes out in, and the days those chapters are thought to fall on."""
    lines, days = [], []
    for item in answers or []:
        if not isinstance(item, dict) or not item.get("question") or not item.get("truth"):
            continue
        chapter = reveal_chapter(item, total)
        day = _about(chapter, volumes, places, (climax_chapter(total), big_day))
        days += [day] if day else []
        lines.append(
            f"- 第 {chapter} 章{f'（大约{day}）' if day else ''}才揭开：{item['question']}答案：{item['truth']}"
            + (f"怎样揭开：{item['reveal']}" if item.get("reveal") else "")
        )
    return "\n".join(lines), days


def _corrected(changed: list[dict[str, str]]) -> str:
    """What the rounds before have put right: one mistake stands in the goal, in the synopsis and in a turning point."""
    return "\n".join(f"- {item['label']}“{item['before'][:90]}”改成了“{item['after'][:90]}”，因为：{item['fact'][:60]}" for item in changed)


def _people(project: dict[str, Any]) -> str:
    """Everybody in one line: how he stands at the opening, what he knows, hides and never does."""
    lines = []
    for card in project.get("characters", []) or []:
        said = "｜".join(
            f"{label}：{str(card[key]).strip()[:PERSON_CHARS]}" for key, label in PERSON.items() if str(card.get(key, "") or "").strip()
        ) if isinstance(card, dict) else ""
        if said and names_of(card):
            lines.append(f"- {card['name']}｜{said}")
    return "\n".join(lines)[:PEOPLE_CHARS]


def _places(volumes: list[dict[str, Any]], places: list[tuple[int, int]], shown: range) -> str:
    """Which chapters every volume has, and how many days it takes."""
    return "；".join(
        f"第{index + 1}卷是第 {places[index][0]}-{places[index][1]} 章" + (f"，{days}" if (days := span_days(volumes[index].get("time_span"))) else "")
        for index in shown
    )


async def agree_volumes(
    project: dict[str, Any], bible: dict[str, Any], volumes: list[dict[str, Any]], completion: Completion
) -> tuple[list[dict[str, Any]], list[str]]:
    """``(volumes, notes)`` with the lines rewritten that give an answer away or contradict each other.  Never stops planning."""
    places = spans(volumes)
    total = max((end for _start, end in places), default=0)
    if not total:
        return volumes, ["分卷规划没有连起来核对：不知道每一卷有几章"] if volumes else []
    big_day = last_fixed_day(project.get("planning", {}).get("fixed_dates"))
    schedule, estimates = _schedule(bible.get("mystery_answers"), total, volumes, places, big_day)
    people, names = _people(project), [name for card in project.get("characters", []) or [] if isinstance(card, dict) for name in names_of(card)]
    reasons = "\n".join(f"- {line}" for line in bible.get("reasons") or [])
    settled = "\n\n".join(part for part in (
        author_block(project, project.get("production_spec", "") or project.get("premise", ""), 9000, 2600),
        f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
        f"【谜底，和各在第几章揭开】\n{schedule}" if schedule else "",
        f"【做这些事的人的缘故】\n{reasons}" if reasons else "",
        f"【人物卡】\n{people}" if people else "",
    ) if part)
    changed: list[dict[str, str]] = []
    notes: list[str] = []
    for start in range(0, len(volumes), AT_ONCE):
        before = len(changed)
        for _round in range(ROUNDS):
            # The volume before the first one read is there to join on to.
            shown = range(max(0, start - 1), min(len(volumes), start + AT_ONCE))
            rows = volume_rows([volumes[index] for index in shown], shown[0] + 1)
            listed = f"（{_places(volumes, places, shown)}）\n" + "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows)
            corrected = _corrected(changed[before:])
            try:
                result, _warnings = await completion(
                    project.get("settings", {}),
                    [
                        {"role": "system", "content": DIRECTOR_VOLUMES_CHECK_PROMPT},
                        {"role": "user", "content": f"{settled}\n\n【分卷规划】\n{listed}" + (
                            f"\n\n【前面几遍已经改过的。先看别的行里还有没有同样的错，有就照同一个意思改掉】\n{corrected}" if corrected else ""
                        )},
                    ],
                    temperature=0.1, max_tokens=2400, timeout_seconds=240, workload="planning", schema=CONFLICT_SCHEMA,
                    think=CHECK, think_tokens=LONG_READ_TOKENS,
                )
            except Exception as exc:  # noqa: BLE001 - the beats are read against the author once more
                notes.append(f"分卷规划没有连起来核对：{str(exc)[:120]}")
                break
            found = [
                kept for item in accepted_conflicts(result, rows, f"{settled}\n{listed}", author=authors_words(project))
                # A line is no proof against itself.
                if not verify_quote(item["before"], item["fact"], 0.9)["verified"]
                and (kept := _kept_day(item, estimates))["after"] != item["before"]
            ]
            if not found:
                break
            volumes = _moved_days(_rewritten(volumes, found), found, names)
            changed += found
    if changed:
        notes.insert(0, f"分卷规划有 {len(changed)} 处漏了底或自相矛盾，已改正：" + "；".join(
            f"{item['label']}“{item['before'][:36]}”改成“{item['after'][:36]}”" for item in changed[:4]
        ))
    return [_by_day(volume) for volume in volumes], notes
