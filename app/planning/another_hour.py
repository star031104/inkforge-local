"""What the chapter is there for stays, and the hour moves to where the setting has it.

A book was to close on a white lamp burning at the top of a tower.  The scene had been laid before noon, and in that book
lamps hang there only at night.  The check of the plan saw it every time, and every time it was the lamp that was put out:
"where only the hour is wrong, change the hour" stood in its prompt and was read past, eight times out of eight.  So the
program looks up at what time of the day the rule has the thing, takes none of those corrections, and asks for nothing but
other hours.  Then the plan is checked anew: what was right at noon need not be right at night.

Asked where the scene could go, a model found three times out of four that it could go nowhere: the boy who cannot see at
night has to carry the lamp by day, and the men who come for the lead come in the morning.  Neither stands in the setting.
The fourth time the last scene went into the evening by itself, and two men stood beside a prisoner from morning till then.
So the program works out the two ways there are, the whole chapter goes, and whoever says it cannot has to show the line
that forbids it.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.conflicts import bare_line
from app.planning.hours import light_at, stretch_of
from app.planning.validation import _chinese_bigrams
from app.story.calendar import parse_story_dates
from app.story.clock import clock_times
from app.story.daily import DAY, clock_label, hours_on
from app.story.matters import chapter_day
from app.story.own_plan import naming_pairs
from app.story.scales import TITLE, render_scales

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# Where one time of the day ends in a rule and another begins: 白天敲鼓……。夜里不敲鼓，改挂灯……
_TIME = re.compile(
    r"(?:白天|白日|日间|大?清早|清晨|早晨|早上|天[没不]?亮|凌晨|拂晓|黎明|上午|近午|正午|中午|晌午|午前|午后|下午|傍晚|黄昏|日[出落]|掌灯|上灯|入夜|天[一刚]?黑"
    r"|后?半夜|深夜|子夜|夜[里间晚]|晚上|晚间|[初一二三四五]更|[子丑寅卯辰巳午未申酉戌亥](?:时|初|正))(?:[以之]?[前后]|起)?"
)
_ONWARD, _UNTIL = re.compile(r"[以之]后$|亮后$|黑后$|落后$|出后$|起$|^(?:入夜|掌灯|上灯|天[一刚]?黑)$"), re.compile(r"[以之]前$|亮前$|黑前$|落前$|出前$")
_SCENE = re.compile(r"scene(\d+)\.")
# Another day, said without its date.
_OTHER_DAY = re.compile(r"[次翌隔昨明][天日早晚夜]|第[二三]天|前[一]?[天日夜晚]")
LONGEST_WHEN, MOST_SCENES, KEEPS = 30, 8, 0.7
# Well inside the time a rule names; and what may lie empty between two scenes that followed each other before.
INSIDE, EMPTY = 90, 240
FEWEST_CHARS, MOST_HINTS = 6, 3

_TEXT = {"type": "string"}
HOUR_SCHEMA = object_schema({
    "only": _TEXT,
    "scenes": {"type": "array", "maxItems": MOST_SCENES, "items": object_schema({"scene": {"type": "integer"}, "when": _TEXT})},
    "lines": {"type": "array", "maxItems": MOST_SCENES, "items": object_schema({"code": _TEXT, "text": _TEXT})},
})
HOUR_SYSTEM = """你给一章还没有动笔的小说排时候。这一章有一件定下来要写的事，照设定，在它现在排的那个时候没有。事情、地点、人物、场次的先后都不动，只挪时候。
程序照那条规矩算出了能挪到哪里，列在【挪法】里。挑一种：看上一章停在什么时候，看这几场的事放在哪一头更顺。
- 几场本来一场紧接一场的，一起挪：那一场提前了多少，前面几场也跟着提前多少；推后也一样。不能把一场单独甩出去，中间空着大半天。
- 还是同一天。钟点、天色要和当天算好的那几个时刻合得上，不能早过上一章停下来的那一刻。
- 计划里别的行写着的早晚，是照原来那个时候写的，不算拦着：该改的写进 lines。人物的毛病、习惯也不算。
- 只有设定里明明白白写着，那一场里的另一件事只能在现在这个时候办，才不挪：把设定里的那一句逐字抄进 only，scenes 给空数组。不是这样，only 写空字符串。
每条写：
- scenes：每一场一条，没有挪的也照抄。scene 写第几场；when 写时候，照现在那一格的写法，不超过20字，要让人看得出是一天里的什么时候。
- lines：别的行里还写着原来那个钟点、天色、早晚的，每行一条：code 照抄行前的编号，text 写改好的整行，只改说时候的几个字，别的一字不动。没有就给空数组。
只输出 JSON：{"only":"","scenes":[{"scene":1,"when":""}],"lines":[{"code":"","text":""}]}"""


def _overlap(one: tuple[int, int], other: tuple[int, int]) -> bool:
    return any(one[0] + turn < other[1] and other[0] < one[1] + turn for turn in (-DAY, 0, DAY))


def _lasts(time: str) -> tuple[int, int] | None:
    """When a rule that names this time holds: from 入夜 on until morning, from 天亮 on until evening, 天黑以前 all day."""
    found = stretch_of(time)
    if found and _ONWARD.search(time):
        return found[0], (30 if found[0] >= 15 * 60 else 20) * 60
    if found and _UNTIL.search(time):
        return (-6 * 60 if found[1] <= 10 * 60 else 5 * 60), found[1]
    return found


def _parts(rule: str) -> list[tuple[tuple[int, int], set[str]]]:
    """What a rule has at which time of the day: each time it names, with what is named up to the next one."""
    marks = list(_TIME.finditer(rule))
    ends = [*(mark.start() for mark in marks[1:]), len(rule)]
    parts = [(_lasts(mark[0]), naming_pairs(rule[mark.end():end])) for mark, end in zip(marks, ends, strict=False)]
    return [(stretch, said) for stretch, said in parts if stretch]


def _late_words(rule: str, line: str, when: str, place: str = "") -> set[str]:
    now, named = stretch_of(when), naming_pairs(line) - naming_pairs(place)
    parts = [(_overlap(now, stretch), named & said) for stretch, said in _parts(rule)] if now else []
    here = {word for fits, said in parts if fits for word in said}
    return {word for fits, said in parts if not fits for word in said} - here


def out_of_hours(rule: str, line: str, when: str, place: str = "") -> bool:
    """Whether ``line`` has something which the rule keeps for a time of the day that is not ``when``; the ``place`` is there at all times."""
    return bool(_late_words(rule, line, when, place))


def _clocks(line: str) -> list[int]:
    return [time.start for time, _start, _end in clock_times(line)]


def elsewhen(plan: dict[str, Any], lore: str) -> list[str]:
    """What a scene shows although the setting has it at another time of the day: for whoever checks the plan to look at.

    He saw it himself in four checks out of eight.
    """
    whens, places, notes = _whens(plan), _places(plan), []
    rules = [line for line in lore.splitlines() if _TIME.search(line) and TITLE not in line]
    for number, (scene, when) in enumerate(zip(plan.get("scenes") or [], whens, strict=True), start=1):
        shown = [str(scene.get(key, "") or "") for key in ("choice", "outcome")] if isinstance(scene, dict) else []
        line = "。".join([*shown, str(plan.get("ending_hook", "") or "") if number == len(whens) else ""])
        for rule in rules:
            if late := _late_words(rule, line, when, places[number - 1]):
                words = "、".join(sorted(late, key=line.find)[:3])
                notes.append(
                    f"第{number}场排在“{when}”，写着“{words}”；照设定，这个时候没有：“{rule.partition('】')[2] or rule}”。当场真的有它、真的做它，"
                    "就是排错了早晚，照设定报；只是说起它、约定往后的，不用管"
                )
                break
    return notes[:MOST_HINTS]


def _whens(plan: dict[str, Any]) -> list[str]:
    return [str(scene.get("when", "") or "") if isinstance(scene, dict) else "" for scene in plan.get("scenes") or []]


def _places(plan: dict[str, Any]) -> list[str]:
    return [str(scene.get("place", "") or "") if isinstance(scene, dict) else "" for scene in plan.get("scenes") or []]


def _place(item: dict[str, str], plan: dict[str, Any]) -> int:
    """The scene a row belongs to; what the chapter ends on, and what it is all about, to the last one."""
    found = _SCENE.match(item["code"])
    return int(found[1]) if found else len(plan.get("scenes") or [])


def against_the_hour(plan: dict[str, Any], conflicts: list[dict[str, str]], setting: str) -> list[dict[str, str]]:
    """Corrections that take a thing out because the setting has it at another time of the day than its scene is laid."""
    whens, places = _whens(plan), _places(plan)
    return [
        item for item in conflicts
        if item["fact"] in setting and not item["code"].endswith(".when") and 0 < (number := _place(item, plan)) <= len(whens)
        and out_of_hours(item["fact"], item["before"], whens[number - 1], places[number - 1])
        # A line whose own hour was wrong got the right one.
        and _clocks(item["before"]) in ([], _clocks(item["after"]))
    ]


def _middle(when: str) -> float | None:
    stretch = stretch_of(when)
    return sum(stretch) / 2 if stretch else None


def _apart(one: str, two: str) -> float:
    """How long after ``one`` scene the next begins, roughly; a night runs into the next morning."""
    before, after = _middle(one), _middle(two)
    if before is None or after is None:
        return 0
    return after - before + (DAY if after - before < -DAY / 2 else 0)


def _stopped(project: dict[str, Any], index: int) -> int:
    """The minute of the day at which the chapter before leaves off, where it is the same day; 0 otherwise."""
    days = [[(date.month, date.day) for date in parse_story_dates(chapter_day(project, at))][:1] for at in (index - 1, index)] if index else [[], []]
    if not days[1] or days[0] != days[1]:
        return 0
    plan = project["chapters"][index - 1].get("plan")
    whens = _whens(plan) if isinstance(plan, dict) else []
    return int(_middle(whens[-1]) or 0) if whens else 0


def ways(plan: dict[str, Any], late: list[dict[str, str]], stopped: int = 0) -> str:
    """Where the chapter could go, so that its scene falls into the time the rule names: earlier that day, or later.

    Not earlier than ``stopped``, the minute at which the chapter before leaves off.
    """
    whens = _whens(plan)
    item = max(late, key=lambda item: _place(item, plan))
    number = _place(item, plan)
    now, named = stretch_of(whens[number - 1]) or (0, 0), _late_words(item["fact"], item["before"], whens[number - 1], _places(plan)[number - 1])
    spans = [stretch for stretch, said in _parts(item["fact"]) if said & named and not _overlap(now, stretch)]
    ends = [end + turn - INSIDE for _start, end in spans for turn in (-DAY, 0) if stopped < end + turn - INSIDE < now[1]]
    starts = [start + INSIDE for start, _end in spans if now[0] < start + INSIDE < DAY]
    front = "，前面几场跟着一起" if number > 1 else ""
    found = [
        *([f"往前挪：第 {number} 场落在{clock_label(max(ends))}前后（{light_at(max(ends))}）{front}{'提前' if front else ''}"] if ends else []),
        *([f"往后挪：第 {number} 场落在{clock_label(min(starts))}前后（{light_at(min(starts))}）{front}{'推后' if front else ''}"] if starts else []),
    ]
    return "\n".join(f"- {way}" for way in found)


def _faults(plan: dict[str, Any], whens: dict[int, str], late: list[dict[str, str]], stopped: int = 0) -> list[str]:
    before, faults = _whens(plan), []
    if missing := [number for number in range(1, len(before) + 1) if not whens.get(number)]:
        return [f"scenes 里少了第 {'、'.join(map(str, missing))} 场：每一场都要有一条，没有挪的照抄"]
    if all(whens[number] == old for number, old in enumerate(before, start=1)):
        return ["没有一场的时候改了。从【挪法】里挑一种，几场一起挪"]
    for number, old in enumerate(before, start=1):
        new = whens[number]
        days = [[(date.month, date.day) for date in parse_story_dates(text) if date.exact] for text in (old, new)]
        if new != old and (days[1] and days[0] and days[0] != days[1] or _OTHER_DAY.search(new) and not _OTHER_DAY.search(old)):
            faults.append(f"第 {number} 场“{new}”换了日子：还是同一天，只挪时候")
        if new != old and stretch_of(new) is None:
            faults.append(f"第 {number} 场“{new}”看不出是一天里的什么时候")
        if len(new) > LONGEST_WHEN:
            faults.append(f"第 {number} 场的时候写长了，不超过20字")
    for item in late:
        number = _place(item, plan)
        if out_of_hours(item["fact"], item["before"], whens[number], _places(plan)[number - 1]):
            faults.append(f"第 {number} 场排在“{whens[number]}”，照“{item['fact'][:40]}”，那件事这时候还是没有")
            break
    if stopped and whens[1] != before[0] and (first := stretch_of(whens[1])) and first[1] <= stopped:
        faults.append(f"第 1 场“{whens[1]}”比上一章停下来的{clock_label(stopped)}还早")
    for number in range(2, len(before) + 1):
        one, two = whens[number - 1], whens[number]
        gap, was = _apart(one, two), _apart(before[number - 2], before[number - 1])
        if gap > max(was, 0) + EMPTY:
            faults.append(f"第 {number - 1} 场“{one}”和第 {number} 场“{two}”中间空了大半天：原来是紧接着的，几场要一起挪")
        elif gap < min(was, 0) and stretch_of(two)[1] <= stretch_of(one)[0]:
            faults.append(f"第 {number} 场“{two}”排到第 {number - 1} 场“{one}”前面去了")
    return faults


def _hours_of(project: dict[str, Any], index: int) -> str:
    """The day of the chapter, what comes at a set hour on it, and where the last chapter stopped."""
    today = chapter_day(project, index)
    comes = [f"{what}：{'、'.join(clock_label(minute) for minute in minutes)}" for what, minutes in hours_on(render_scales(project), today)]
    last = project["chapters"][index - 1] if index else {}
    plan, settled = (last.get(key) if isinstance(last.get(key), dict) else {} for key in ("plan", "settlement"))
    return "\n".join(part for part in (
        f"这一章的日子：{today}" if today else "",
        f"这一天程序算好的时刻：{'；'.join(comes)}" if comes else "",
        f"上一章的时间地点：{plan['time_location']}" if plan.get("time_location") else "",
        f"上一章停在：{settled['closing_state']}" if settled.get("closing_state") else "",
    ) if part)


async def at_another_hour(
    project: dict[str, Any], index: int, plan: dict[str, Any], rows: list[tuple[str, str, str]], late: list[dict[str, str]],
    completion: Completion, known: str, wish: str = "",
) -> dict[str, str]:
    """``{code of a row: the row with another hour}``, or nothing when the scene cannot be moved.

    An hour the author has named himself is not touched.  ``known`` is what a line that forbids it has to stand in.
    """
    before, found, stopped = _whens(plan), {}, _stopped(project, index)
    where = ways(plan, late, stopped)
    if not where or any(word in wish for item in late for word in _TIME.findall(before[_place(item, plan) - 1])):
        return {}
    texts = {code: (label, text) for code, label, text in rows}
    rules, day = "\n".join(dict.fromkeys(f"- {item['fact']}" for item in late)), _hours_of(project, index)
    user = "\n\n".join(part for part in (
        f"【设定里的规矩】\n{rules}",
        f"【挪法】\n{where}",
        "【照这条规矩，在现在排的时候写不成的几行】\n" + "\n".join(f"[{item['code']}] {item['label']}：{item['before']}" for item in late),
        f"【这一天】\n{day}" if day else "",
        f"【第{index + 1}章的计划】\n" + "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows),
    ) if part)

    def validate(result: dict[str, Any]) -> None:
        found.clear()
        given = [item for item in result.get("scenes") or [] if isinstance(item, dict)] if isinstance(result.get("scenes"), list) else []
        if not given:
            line = bare_line(result.get("only")).strip("“”。")
            if len(line) < FEWEST_CHARS or not _TIME.search(line) or line not in known:
                raise ValueError("设定里没有哪一句写着，另一件事只能在现在这个时候办。从【挪法】里挑一种，几场一起挪")
            return
        whens = {
            int(number): bare_line(item.get("when"), "时候") for item in given
            if (number := str(item.get("scene", "")).strip()).isdigit() and 0 < int(number) <= len(before)
        }
        if faults := _faults(plan, whens, late, stopped):
            raise ValueError("；".join(faults[:4]))
        found.update({f"scene{number}.when": when for number, when in whens.items() if when != before[number - 1]})
        for item in result.get("lines") or [] if isinstance(result.get("lines"), list) else []:
            code = str(item.get("code", "")).strip().strip("[]") if isinstance(item, dict) else ""
            label, text = texts.get(code, ("", ""))
            line, words = bare_line(item.get("text"), label) if text else "", _chinese_bigrams(_TIME.sub("", text))
            kept = len(words & _chinese_bigrams(_TIME.sub("", line)))
            if line and line != text and not code.endswith(".when") and len(line) <= len(text) + LONGEST_WHEN and kept >= KEEPS * len(words):
                found[code] = line

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": HOUR_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.2, max_tokens=900, timeout_seconds=120, workload="planning", schema=HOUR_SCHEMA, validate=validate, think=CHECK,
        )
    except Exception:  # noqa: BLE001 - the corrections there were before are still at hand
        return {}
    return found
