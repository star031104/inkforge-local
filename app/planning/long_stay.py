"""One visit that a plan lays out over a whole day.

She slips in past the guard at 辰时末, puts her question in the first scene,
gets her answer in the second, at 午后, and leaves in the third, at 入夜.  Each
scene is sound by itself and the three are one talk of a quarter of an hour;
whoever writes them one by one has a woman nobody may see sitting in the room
from morning to night.  The planner spreads scenes over the day by habit.
"""
from __future__ import annotations

import re
from typing import Any

from app.planning.hours import stretch_of
from app.planning.scenes import staged_text
from app.planning.validation import _chinese_bigrams
from app.story.calendar import leading_date, parse_story_dates
from app.story.cast import named_in, names_of
from app.story.lead_names import lead_of

# So many minutes at the least between the scene somebody comes in and one that still has him there.
LONG = 240
NEXT = "紧接着上一场"
LONGEST_WHEN = 24
_COMES = r"[绕钻摸翻溜走闯挤迈跨踏爬]进|进(?:来|门|屋|院|了门)|推门|掀帘|[上登]门|[找寻赶]来|赶到|来到|到来|露面"
_GOES = r"走了|离开|告辞|[回出]去|退出|[钻翻绕溜走]出|动身|回[到家村府衙]|送走|打发|赶走"
_AGAIN = r"又来|再来|[折转返]回|回来|重新|再次|又[进到]"
_HOUR = re.compile(r"当[夜晚]|入夜|夜里|半夜|天[黑亮]|掌灯|清早|清晨|早上|晌午|午[前后]|下午|傍晚|黄昏")
# Moved to the afternoon, she still went home 当夜; asked to put that right as well, the model left it, three times of three.
_THAT_NIGHT = re.compile(r"当[夜晚](?=[^，。；]{0,8}?(?:回|走|离开|动身|出[门去塘城村]|送|赶))")
_DARK = 19 * 60


def _does(person: dict[str, Any], others: list[str], scene: dict[str, str], deeds: str) -> bool:
    """Whether the scene has this person do it: nobody else is named between the name and the verb."""
    return any(
        not any(other in match["between"] for other in others)
        for name in names_of(person)
        for match in re.finditer(f"{re.escape(name)}(?P<between>[^。；]{{0,18}}?)(?:{deeds})", staged_text(scene))
    )


def _hours(scenes: list[dict[str, str]]) -> list[tuple[int, int] | None]:
    """From when to when each scene lasts; one that follows at once lasts where the one before it did."""
    hours: list[tuple[int, int] | None] = []
    for scene in scenes:
        hours.append(stretch_of(scene["when"]) or (hours[-1] if hours and NEXT[:2] in scene["when"] else None))
    return hours


def goes_on(before: dict[str, str], scene: dict[str, str]) -> bool:
    """Whether a scene goes on where the one before it was, without a break: whoever was there is there still."""
    at_once = NEXT[:2] in scene["when"] or scene["when"] in ("", before["when"])
    return at_once and bool(_chinese_bigrams(before["place"]) & _chinese_bigrams(scene["place"]))


def long_stay(project: dict[str, Any], scenes: list[dict[str, str]]) -> tuple[str, int, int] | None:
    """``(who, the scene he comes in, the last that still has him there)``, numbered from 1, when that is most of a day."""
    lead, cast = lead_of(project), [person for person in project.get("characters", []) or [] if names_of(person)]
    hours, places = _hours(scenes), [_chinese_bigrams(scene["place"]) for scene in scenes]
    for person in cast:
        if person is lead:
            continue
        others, came = [name for other in cast if other is not person for name in names_of(other)], None
        for number, scene in enumerate(scenes):
            if not named_in(person, staged_text(scene)):
                came = None
            elif _does(person, others, scene, _COMES):
                came = number
            elif came is not None and (
                not places[came] & places[number] or _does(person, others, scene, _AGAIN) or _does(person, others, scenes[number - 1], _GOES)
            ):
                came = None
            elif came is not None and hours[came] and hours[number] and hours[number][0] - hours[came][1] >= LONG:
                last = next((later for later in range(number + 1, len(scenes)) if not (
                    named_in(person, staged_text(scenes[later])) and places[came] & places[later]
                )), len(scenes))
                return names_of(person)[0], came + 1, last
    return None


def stay_message(scenes: list[dict[str, str]], who: str, first: int, last: int) -> str:
    follow = "、".join(f"第 {number} 场" for number in range(first + 1, last + 1))
    said = "、".join(
        f"{number}.{key} 的“{found[0]}”" for number in range(first, last + 1) for key in ("want", "obstacle", "choice", "outcome", "tells", "by")
        if (found := _HOUR.search(scenes[number - 1].get(key, "")))
    )
    return (
        f"{who}在第 {first} 场（{scenes[first - 1]['when']}）才进来，到第 {last} 场（{scenes[last - 1]['when']}）还在原处，"
        f"中间隔了大半天，却是一回说话。定下{who}究竟是什么时候来的，写进 {first}.when：日子照旧，只写一个时候，"
        f"天色、换班、潮水这些后面几场说到的都要对得上；{follow}会自动接着它往下写，不用改。开场写着别的时候的，opening_beat 一并改"
        + (f"；{said}，和新定的时候对不上的也一并改" if said else "")
    )


def one_visit(scenes: list[dict[str, str]], first: int, last: int, when: str) -> list[dict[str, str]] | None:
    """The scenes with the visit at this hour, one right after the other; ``None`` when the hour cannot be used."""
    before, when = scenes[first - 1]["when"], when.strip("。；， ")
    day = leading_date(before)
    if day and not parse_story_dates(when):
        when = f"{day}{when}"
    if parse_story_dates(when)[:1] != parse_story_dates(before)[:1] or len(when) > LONGEST_WHEN:
        return None
    moved = [
        {**scene, "when": when} if number == first else {**scene, "when": f"{when}，{NEXT}"} if first < number <= last else scene
        for number, scene in enumerate(scenes, start=1)
    ]
    hours = _hours(moved)
    if hours[first - 1] is None:
        return None
    if hours[first - 1][1] <= _DARK:
        moved = [
            {key: text if key == "when" else _THAT_NIGHT.sub("当天", text) for key, text in scene.items()} if first <= number <= last else scene
            for number, scene in enumerate(moved, start=1)
        ]
    # The scenes of a day come one after the other.
    told = [stretch for stretch, scene in zip(hours, moved, strict=True) if stretch and parse_story_dates(scene["when"])[:1] == parse_story_dates(when)[:1]]
    return moved if all(earlier[0] <= later[1] for earlier, later in zip(told, told[1:], strict=False)) else None


def when_and_where(scenes: list[dict[str, str]], before: str) -> str:
    """The chapter's time and places as its scenes have them; the year stays as it was written."""
    year = re.match(r"[^，。；]{0,8}?年", before)
    times = list(dict.fromkeys(scene["when"].removesuffix(f"，{NEXT}") for scene in scenes if scene["when"]))
    places = list(dict.fromkeys(scene["place"] for scene in scenes if scene["place"]))
    said = "，".join(part for part in ("、".join(times), "、".join(places)) if part)
    return f"{year.group()}{said}" if year and not said.startswith(year.group()) else said
