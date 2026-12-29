"""What the chapter is there for stays, and the hour moves to where the setting has it.

A book was to close on a white lamp burning at the top of a tower.  The scene had been laid before noon, and in that book
lamps hang there only at night.  The check of the plan saw it every time, and every time it was the lamp that was put out:
"where only the hour is wrong, change the hour" stood in its prompt and was read past, eight times out of eight.  So the
program looks up at what time of the day the rule has the thing, takes none of those corrections, and asks for nothing but
other hours.  Then the plan is checked anew: what was right at noon need not be right at night.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.conflicts import bare_line
from app.planning.hours import stretch_of
from app.planning.validation import _chinese_bigrams
from app.story.calendar import parse_story_dates
from app.story.clock import clock_times
from app.story.daily import DAY, clock_label, hours_on
from app.story.matters import chapter_day
from app.story.own_plan import naming_pairs
from app.story.scales import render_scales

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

_TEXT = {"type": "string"}
HOUR_SCHEMA = object_schema({
    "why": _TEXT,
    "scenes": {"type": "array", "maxItems": MOST_SCENES, "items": object_schema({"scene": {"type": "integer"}, "when": _TEXT})},
    "lines": {"type": "array", "maxItems": MOST_SCENES, "items": object_schema({"code": _TEXT, "text": _TEXT})},
})
HOUR_SYSTEM = """你给一章还没有动笔的小说排时候。这一章有一件定下来要写的事，照设定，在它现在排的那个时候没有、做不成。事情、地点、人物、场次的先后都不动，只挪时候。
先看那件事照规矩要到什么时候才有，再看这一天里哪个时候合得上：钟点、天色、当天算好的几个时刻都要对，也不能早过上一章停下来的那一刻。把写那件事的一场挪过去；前后几场跟着排顺，一场接一场，路上要走的、手里要办的都赶得上；碰不着的不动。还是同一天。
这一天里没有合得上的时候，或者那一场里另有一件要紧的事只能在现在这个时候办，就不挪：scenes 给空数组，why 用一句话写卡在哪里。
- scenes：每一场一条，没有挪的也照抄。scene 写第几场；when 写时候，照现在那一格的写法，不超过20字，要让人看得出是一天里的什么时候。
- lines：别的行里还写着原来那个钟点、天色、早晚的，每行一条：code 照抄行前的编号，text 写改好的整行，只改说时候的几个字，别的一字不动。没有就给空数组。
只输出 JSON：{"why":"","scenes":[{"scene":1,"when":""}],"lines":[{"code":"","text":""}]}"""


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


def out_of_hours(rule: str, line: str, when: str) -> bool:
    """Whether ``line`` has something which the rule keeps for a time of the day that is not ``when``."""
    now, named = stretch_of(when), naming_pairs(line)
    parts = [(_overlap(now, stretch), named & said) for stretch, said in _parts(rule)] if now else []
    return any(said - set().union(*(here for fits, here in parts if fits)) for fits, said in parts if not fits)


def _clocks(line: str) -> list[int]:
    return [time.start for time, _start, _end in clock_times(line)]


def _whens(plan: dict[str, Any]) -> list[str]:
    return [str(scene.get("when", "") or "") if isinstance(scene, dict) else "" for scene in plan.get("scenes") or []]


def _place(item: dict[str, str], plan: dict[str, Any]) -> int:
    """The scene a row belongs to; what the chapter ends on, and what it is all about, to the last one."""
    found = _SCENE.match(item["code"])
    return int(found[1]) if found else len(plan.get("scenes") or [])


def against_the_hour(plan: dict[str, Any], conflicts: list[dict[str, str]], setting: str) -> list[dict[str, str]]:
    """Corrections that take a thing out because the setting has it at another time of the day than its scene is laid."""
    whens = _whens(plan)
    return [
        item for item in conflicts
        if item["fact"] in setting and not item["code"].endswith(".when") and 0 < (place := _place(item, plan)) <= len(whens)
        and out_of_hours(item["fact"], item["before"], whens[place - 1])
        # A line whose own hour was wrong got the right one.
        and _clocks(item["before"]) in ([], _clocks(item["after"]))
    ]


def _faults(plan: dict[str, Any], whens: dict[int, str], late: list[dict[str, str]]) -> list[str]:
    before, faults = _whens(plan), []
    if missing := [number for number in range(1, len(before) + 1) if not whens.get(number)]:
        return [f"scenes 里少了第 {'、'.join(map(str, missing))} 场：每一场都要有一条，没有挪的照抄"]
    if all(whens[number] == old for number, old in enumerate(before, start=1)):
        return ["没有一场的时候改了。挪不动就让 scenes 空着，把卡在哪里写进 why"]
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
        if out_of_hours(item["fact"], item["before"], whens[number]):
            faults.append(f"第 {number} 场排在“{whens[number]}”，照“{item['fact'][:40]}”，那件事这时候还是没有")
            break
    for number in range(2, len(before) + 1):
        one, two = stretch_of(whens[number - 1]), stretch_of(whens[number])
        if one and two and whens[number - 1] != before[number - 2] and two[1] <= one[0]:
            faults.append(f"第 {number} 场“{whens[number]}”排到第 {number - 1} 场“{whens[number - 1]}”前面去了")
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
    completion: Completion, wish: str = "",
) -> dict[str, str]:
    """``{code of a row: the row with another hour}``, or nothing when the scene cannot be moved.

    An hour the author has named himself is not touched.
    """
    before, found = _whens(plan), {}
    if any(word in wish for item in late for word in _TIME.findall(before[_place(item, plan) - 1])):
        return {}
    texts = {code: (label, text) for code, label, text in rows}
    rules, day = "\n".join(dict.fromkeys(f"- {item['fact']}" for item in late)), _hours_of(project, index)
    user = "\n\n".join(part for part in (
        f"【设定里的规矩】\n{rules}",
        "【照这条规矩，在现在排的时候写不成的几行】\n" + "\n".join(f"[{item['code']}] {item['label']}：{item['before']}" for item in late),
        f"【这一天】\n{day}" if day else "",
        f"【第{index + 1}章的计划】\n" + "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows),
    ) if part)

    def validate(result: dict[str, Any]) -> None:
        found.clear()
        given = [item for item in result.get("scenes") or [] if isinstance(item, dict)] if isinstance(result.get("scenes"), list) else []
        if not given:
            return
        whens = {
            int(number): bare_line(item.get("when"), "时候") for item in given
            if (number := str(item.get("scene", "")).strip()).isdigit() and 0 < int(number) <= len(before)
        }
        if faults := _faults(plan, whens, late):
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
