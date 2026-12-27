"""What a book has long been running towards comes in a scene of its own, and how it comes is settled before it is written.

For twenty-four chapters one book had counted the days to a flood.  In the plan of that day it stood last among the results of
the scene in which the prefect is brought to clear the dyke: 知府喝令敲锣；民夫退尽；潮午时初刻到，只冲走祭器.  Two writers in
turn spent the scene on the prefect.  The flood had a hundred and sixty characters, and the people it was meant to drown stood
round the altar while it wet the steps.  A draft that had it 高过塘面半人多，拍在石塘上 was thrown away, for drafts are weighed
scene by scene, and in this one the prefect had been better.

``awaited`` finds the scene.  The model sorts what happens in it into what is there before the thing comes, what comes with it and
what people go on to do when it has passed, line by line, and works out the coming: who stands where, what is heard first, what it
runs into, what it takes.  The program gives each of the three a scene of its own, and looks after what can be looked after:
everybody present has a place, nothing is done twice, no figure is made up, and the thing is not called small.

Only what comes by itself is worked out here.  A trial or a wedding is made by the people in it, move by move (``standoff``).
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.awaited import awaited, awaited_note, falls_on
from app.planning.opening import author_block
from app.planning.scenes import MAX_SCENES, ORDINARY, SCENE_KEYS, normalize_scenes, scene_beat
from app.planning.validation import _chinese_bigrams
from app.story.authority_text import render_people, render_settled
from app.story.calendar import gap_days, parse_story_dates
from app.story.cast import card_names, named_in, names_of, person_meant
from app.story.chapter_contract import render_contract
from app.story.clock import clock_times
from app.story.epistemics import gives_away, kept_past
from app.story.lead_names import seen_by

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

BY_ITSELF, BY_HANDS, NOT_HERE = "它自己到跟前", "靠人一步一步办成", "这一章里没有来"
BEFORE, WITH_IT, AFTER = KINDS = "它来以前", "它来了才有", "它过去以后"
SAFE, IN_REACH = "它够不着", "它够得着"
STEPS = ("far", "near", "here", "strikes", "takes", "left")
STEP_CHARS, PLACE_CHARS, DEED_CHARS = (6, 90), (2, 50), (4, 80)
# 潮头撞过祭台石脚往坡下泄开，水势一落，人又迈得动步；午时初刻潮到，随即过去 is no time of day.
MOMENT_CHARS = 24
CARD_CHARS = 1800
# So much of a step is in the one before it: the thing comes a second time.
SAME_AGAIN = 0.6
OUT_OF_REACH = "已经退到它够不着的地方"
# What a scene says of itself besides its results, and what the question calls it.
SAYS = {"choice": "他做的", "want": "他要的", "obstacle": "拦着的", "cost": "代价", "by": "凭什么办成", "tells": "读者弄明白的"}
_SENTENCE, _CLAUSE, _SEVERAL = re.compile(r"[；;。\n]"), re.compile(r"[，,]"), re.compile(r"[、，,；;和与及]")
# The measure of a plan's outcome, 只冲走祭器, taken for that of the thing.
_SMALL = re.compile(r"[只仅][^有见听看剩能]|不过(?!去|来)|没什么|并不|不[高大重急]|轻轻|微微")
_WORN = re.compile(
    r"排山倒海|惊涛骇浪|铺天盖地|雷霆万钧|万马奔腾|千军万马|天崩地裂|震耳欲聋|势不可[挡当]|摧枯拉朽|遮天蔽日|[巨猛怪][兽龙蟒]|咆哮|怒吼|吞噬|吞没"
)
# How high, how far, how long, how many of them: 三条腿 of a table or 两页 of a book are nobody's figure.
_MEASURED = re.compile(r"[一二三四五六七八九十百千两\d]+(?:丈|尺|里|刻|个?时辰|户|口人|条人?命)|[十百千万][一二三四五六七八九十百千]*余?人")
# 快得像有人伸手一把扯走案上铺布: a likeness in the plan stands in the prose word for word, and makes the flood a tablecloth.
_LIKENESS = re.compile(r"好?像|如同|仿佛|犹如|宛如|好比|好似|似的|一般[^人是都]")
_ADVERB = re.compile(r"^[^，,；;。]{1,12}似的地?")
_UNTIL = re.compile(r"(?:至|到|—+|–|-|~)\s*(?P<end>[^至到—–~-]+)$")
_TEXT = {"type": "string"}
ARRIVAL_SCHEMA = object_schema({"arrival": object_schema({
    "kind": {"type": "string", "enum": [BY_ITSELF, BY_HANDS, NOT_HERE]},
    "sorts": {"type": "array", "items": object_schema({"no": {"type": "integer"}, "kind": {"type": "string", "enum": list(KINDS)}}, ["no", "kind"])},
    "when": _TEXT, "over": _TEXT,
    "stands": {"type": "array", "items": object_schema({"who": _TEXT, "where": _TEXT, "reach": {"type": "string", "enum": [SAFE, IN_REACH]}}, ["who", "where", "reach"])},
    "does": _TEXT, **{key: _TEXT for key in STEPS},
}, ["kind"])}, ["arrival"])

ARRIVAL_SYSTEM = f"""你是长篇小说的场面设计。下面是一章的计划，正文还没有写。【等了很久的那一下】，读者从很早的一章起就在等，这一章里它来了。计划里它往往只占结果里的半句，写的人照着半句写，三两行就过去，读者白等一场。先把它怎样来的排出来，写的人再照着写。
先写 kind，它是怎样来的：
- {BY_ITSELF}：在场的人只能看着它来、躲开它，或者接住它；
- {BY_HANDS}：审、谈、比、行礼，要人一句一句、一手一手做出来；
- {NOT_HERE}：只有人提到它。
不是“{BY_ITSELF}”，别的都留空。是，接着写：
- sorts：把【这一场里的事】一条一条分到三段里，每条都写，no 是它的编号，kind 是哪一段：“{BEFORE}”，它到跟前以前就有的、已经办成的；“{WITH_IT}”，它到的那一下带来的；“{AFTER}”，它已经过去了，人接着做的、接着受的；
- when：它到跟前是什么时候，照计划里写的；over：它过去了，人又走得动了，是什么时候。各用十来个字；
- stands：它到的时候，【在场的人】一个一个在哪里。它到以前，人一个不留，都退到它够不着的地方，我们跟着看的那个人也一样，不逞强：where 写他退到了哪里，从那里看不看得见它，reach 写“{SAFE}”。只有【这一场里的事】写明它伤着了谁、困住了谁，那个人 reach 才写“{IN_REACH}”，where 写它来了他身上怎样；
- does：我们跟着看的那个人，这时候做的那一件，是他自己挑的：看哪里，守什么，护什么；他盯着、守着的那样东西这时候摆在哪里，也写明。他心里一直放不下的那件事，落在这个动作里，不说破；
- far：头一个动静。它还远，先听见或者先看见的是什么，谁先觉出来；
- near：它近了。场上哪一样先变了样，挑这一场里有的；
- here：它到跟前的那一下。有多大，来得多快：拿场上最高最大的那一样去比，拿人的身量和脚步去比，不写数目；
- strikes：它头一个碰上的是什么，那一下听见什么，人身上觉得什么；
- takes：它带走了、毁掉了、改了样子的是哪几样，怎样没的。先写最沉最大的那一样，平时几个人才动得了的；再写前文里有分量的那一样；
- left：过去以后，眼前剩下什么，原先摆在那里的要紧东西各自成了什么样；谁头一个动。【这一场里的事】有“{AFTER}”的，那些事另有一场写，这里不先做。
far 到 left 一项接一项往前走，每项 10 到 60 字，只写看得见、听得见、碰得到的事，不打比方；前一项写过的东西，后一项不再写。
守住：计划写好的结果不改，写了没有伤人就没有人受伤。可是不要把它写小：“只坏了什么”是事后点出来的，它来得越重，前面担的那些心才越值得。资料里没有的人、东西、数目不要添；后面的章才揭开的事，碰都不碰。
只输出严格 JSON：{{"arrival":{{"kind":"","sorts":[{{"no":1,"kind":""}}],"when":"","over":"","stands":[{{"who":"","where":"","reach":""}}],"does":"","far":"","near":"","here":"","strikes":"","takes":"","left":""}}}}"""


def _line(value: Any) -> str:
    return str(value or "").strip().strip("“”").rstrip("。；; ")


def results_of(outcome: str) -> list[str]:
    """What a scene comes to, thing by thing."""
    things = [part.strip(" ，,") for part in _SENTENCE.split(outcome) if part.strip(" ，,")]
    return things if len(things) != 1 else [part.strip() for part in _CLAUSE.split(things[0]) if part.strip()]


def _in_common(line: str, words: set[str]) -> float:
    own = _chinese_bigrams(line)
    return len(own & words) / len(own) if own else 0.0


def _matters(scene: dict[str, str], results: list[str]) -> list[tuple[str, str]]:
    """What happens in a scene, one matter to a line: its results, what the lead does, and whatever else is said of it."""
    more = [(key, part.strip()) for key in list(SAYS)[1:] for part in _SENTENCE.split(scene[key]) if part.strip()]
    return [*(("outcome", line) for line in results), ("choice", scene["choice"]), *more]


def _sorted(given: Any, count: int) -> dict[int, str]:
    """The kind of each line by its place; a line the answer passes over has none."""
    kinds = {}
    for item in given if isinstance(given, list) else []:
        number, kind = (str(item.get("no", "")).strip(), _line(item.get("kind"))) if isinstance(item, dict) else ("", "")
        if number.isdigit() and 1 <= int(number) <= count and kind in KINDS:
            kinds[int(number) - 1] = kind
    return kinds


def _moment(text: str, instead: str) -> str:
    """A time of day in a few words."""
    first = text if len(text) <= MOMENT_CHARS else re.split(r"[，,；;。]", text)[0].strip()
    return first if 0 < len(first) <= MOMENT_CHARS else instead


def _same_day(one: str, other: str) -> bool:
    left, right = parse_story_dates(one), parse_story_dates(other)
    return not left or not right or any(gap_days(first, second) == 0 for first in left for second in right)


def _and_more(scene: dict[str, str], more: dict[str, list[str]]) -> dict[str, str]:
    """The scene with some last lines to it."""
    joined = {key: "；".join(dict.fromkeys(part for part in [scene[key].strip("。；; "), *lines] if part)) for key, lines in more.items()}
    return {**scene, **joined}


def _apart(scenes: list[dict[str, str]], place: int, matters: list[tuple[str, str]], kinds: dict[int, str], row: dict[str, Any]) -> tuple[list[dict[str, str]], int]:
    """The scenes with the one at ``place`` as what is done before it comes, its coming, and what people do when it has passed;
    and the number of the coming.

    What follows the coming is a scene of its own only if the lead's deed is in it: 宋九认下私潮 is, 知府没作声 is the last line
    of the flood.  What goes before it without a deed of his, 民夫退尽, is the end of the scene before.
    Each line goes where it is sorted to, so that 差役站到他两边 is not paid once before the flood and once after it; and the hour
    it comes at goes with it: 浮箭指到午时初刻 was left in the scene before, and there the clock had struck already.
    """
    scene = scenes[place]
    count = sum(key == "outcome" for key, _text in matters)
    results = {kind: [text for at, (_key, text) in enumerate(matters[:count]) if kinds[at] == kind] for kind in KINDS}
    if kinds[count] != AFTER or not results[AFTER]:
        results[WITH_IT], results[AFTER] = [text for at, (_key, text) in enumerate(matters[:count]) if kinds[at] != BEFORE], []
    if not results[BEFORE] and not results[AFTER]:
        return scenes, place + 1
    deed, rest = kinds[count] if results[kinds[count]] else WITH_IT, BEFORE if results[BEFORE] else AFTER
    when = _moment(row["when"], scene["when"])
    hours = [time.text for time, _start, _end in clock_times(when) if time.exact]
    says: dict[str, dict[str, list[str]]] = {kind: {key: [] for key in list(SAYS)[1:]} for kind in KINDS}
    for at, (key, text) in enumerate(matters[count + 1:], start=count + 1):
        kind = WITH_IT if key == "by" and any(hour in text for hour in hours) else kinds.get(at, rest)
        says[kind if results[kind] else WITH_IT][key].append(text)
    parts = {
        kind: {**scene, "choice": scene["choice"] if kind == deed else "；".join(results[kind]), "outcome": "；".join(results[kind])} | {key: "；".join(lines) for key, lines in says[kind].items()}
        for kind in KINDS if results[kind]
    }
    parts[WITH_IT] |= {"when": when, "starts": row["who"], "size": ORDINARY} | ({} if deed == WITH_IT else {"choice": f"{row['who']}{row['does']}"})
    if AFTER in parts:
        parts[AFTER] |= {"when": _moment(row["over"], f"{when}以后"), "starts": "" if results[BEFORE] else scene["starts"]}
    if BEFORE in parts:
        ends = _UNTIL.search(scene["when"])
        until = scene["when"][:ends.start()] if ends and ends.start() and ends["end"].strip() in when else scene["when"]
        for hour in hours:
            until = re.sub(f"{hour}(?:前后|左右|以后)?", f"{hour}以前", until)
        parts[BEFORE]["when"] = until
        if deed != BEFORE and place and _same_day(scenes[place - 1]["when"], scene["when"]):
            ended = _and_more(scenes[place - 1], {"outcome": results[BEFORE], **{key: says[BEFORE][key] for key in ("by", "tells")}})
            del parts[BEFORE]
            return [*scenes[:place - 1], ended, *parts.values(), *scenes[place + 1:]], place + 1
    return [*scenes[:place], *parts.values(), *scenes[place + 1:]], place + 1 + list(parts).index(WITH_IT)


def _places(given: Any, names: dict[str, str], known: str) -> list[dict[str, str]]:
    """Who stands where when it comes, everybody once and by the name on his card; nobody the plan does not know."""
    places: dict[str, dict[str, str]] = {}
    for item in given if isinstance(given, list) else []:
        where = _line(item.get("where")) if isinstance(item, dict) else ""
        if not PLACE_CHARS[0] <= len(where) <= PLACE_CHARS[1]:
            continue
        for part in _SEVERAL.split(_line(item.get("who"))):
            if (who := person_meant(names, part.strip())) and (who in names.values() or who in known):
                places.setdefault(who, {"who": who, "where": where, "reach": _line(item.get("reach"))})
    return list(places.values())


def _out_of_reach(places: list[dict[str, str]], results: str) -> list[dict[str, str]]:
    """Whoever is still in its way goes where the others are, unless what comes of it is said to happen to him.

    Asked why six people stood at the altar with the flood 高过祭台, the model gave each of them a reason to stay, 为主持祭典, and
    wrote that it would come no further than their feet.  Allowed one of them, it left the lead there, with two broken fingers
    holding on to a step under twice his height of water, 要把午时初刻认在自己身上.
    """
    safe = next((item["where"] for item in places if item["reach"] == SAFE), OUT_OF_REACH)
    return [{**item, "where": safe, "reach": SAFE} if item["reach"] == IN_REACH and item["who"] not in results else item for item in places]


def _plain(text: str) -> str:
    """A step without its likenesses, as far as something is left of it."""
    clauses = [_ADVERB.sub("", clause.strip()) for clause in re.split(r"[，,]", text)]
    kept = "，".join(clause for clause in clauses if clause and not _LIKENESS.search(clause))
    return kept if len(kept) >= STEP_CHARS[0] else text


def _blemishes(row: dict[str, Any], results: str) -> list[str]:
    """What is asked for once more and then left as it is."""
    faults = []
    if small := next((found for key in ("here", "strikes", "takes") if (found := _SMALL.search(row[key]))), None):
        faults.append(f"“{small.string[max(0, small.start() - 6):small.end() + 6]}”是在说它来得轻：写它到跟前是什么阵势")
    coming = "，".join(row[key] for key in STEPS)
    if worn := _WORN.search(coming):
        faults.append(f"“{worn[0]}”写哪一回都行：换成这一场里看得见的")
    if likeness := _LIKENESS.search(coming):
        faults.append(f"“{coming[likeness.start():likeness.end() + 8]}”是个比方：这里只写事情本身，它多高、多快，拿场上的东西去量")
    if near := [item["who"] for item in row["stands"] if item["reach"] == IN_REACH and item["who"] not in results]:
        faults.append(f"{'、'.join(near)}还在它够得着的地方，计划里没有写它伤着他：先退到它够不着的地方；does 和 near 到 left 也照他在那里写")
    for one, other in zip(STEPS, STEPS[1:]):
        if _in_common(row[other], _chinese_bigrams(row[one])) > SAME_AGAIN:
            faults.append(f"{other} 把 {one} 又写了一遍：从那里接着往下走")
    return faults


async def settle_arrival(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> dict[str, Any]:
    """The plan with ``arrival``, ``{"scene", "since", "date", "event", "who", "does", "stands", "far" … "left"}``, and a scene for it.

    ``{}`` where no day comes that the reader has waited for, and where it is people who bring it about.
    """
    day, scenes = awaited(project, index, {**plan, "arrival": {}}, loosely=True), normalize_scenes(plan.get("scenes"))
    if not day:
        return {**plan, "arrival": {}}
    names, scene = card_names(project), scenes[day["scene"] - 1]
    results, pov = results_of(scene["outcome"]), seen_by(project, plan, names)
    # 韩敬斋 stands at the altar in the scene before and is in no line of this one: where has he gone?
    staged = "\n".join(scene_beat({**scenes[number - 1], "tells": ""}) for number in falls_on(project, index, scenes, day["date"]) if number <= day["scene"])
    present = [
        name for card in project.get("characters") or [] if isinstance(card, dict) and names_of(card)
        and (name := names_of(card)[0]) != pov and named_in(card, staged)
    ]
    matters = _matters(scene, results)
    words = _chinese_bigrams("，".join((day["date"], day["event"], day["deed"])))
    comes = max(range(len(results)), key=lambda place: (len(words & _chinese_bigrams(results[place])), place))
    listed = "\n".join(f"第 {number} 场：{scene_beat(item)}" for number, item in enumerate(scenes, start=1))
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    user = "\n\n".join(part for part in (
        author_block(project, author, 3000, 600, number=index + 1), render_settled(project, listed, index),
        f"【第{index + 1}章的合同】\n{render_contract({**project['chapters'][index], 'plan': plan})}", f"【这一章的场次】\n{listed}",
        f"【我们跟着谁看】{pov}\n{render_people(project, pov, index + 1, CARD_CHARS, secrets=True)}" if pov else "",
        f"【等了很久的那一下】{day['date']}，{day['event']}" + (f"：{day['deed']}" if day["deed"] else "")
        + f"\n读者从第 {day['since']} 章起就在等，它在第 {day['scene']} 场。",
        "【这一场里的事】\n" + "\n".join(f"{number}. {SAYS[key] + '：' if key in SAYS else ''}{line}" for number, (key, line) in enumerate(matters, start=1)),
        f"【在场的人】{'、'.join([pov, *present])}；场次里写到的别的人也算",
    ) if part)
    unknown = [
        line for card in project.get("characters") or [] if isinstance(card, dict) and pov in names_of(card)[:1] for line in kept_past(card, index + 1)
    ]
    held: dict[str, Any] = {}
    asked_again: list[int] = []

    def validate(result: dict[str, Any]) -> None:
        given = result.get("arrival") if isinstance(result.get("arrival"), dict) else {}
        if given.get("kind") != BY_ITSELF:
            held.clear()
            return
        kinds = _sorted(given.get("sorts"), len(matters))
        row = {key: _line(given.get(key)) for key in ("when", "over", "does", *STEPS)}
        row["does"] = row["does"].removeprefix(pov)
        row["stands"] = _places(given.get("stands"), names, user)
        faults = []
        if left_out := [str(place + 1) for place in range(len(results) + 1) if place not in kinds]:
            faults.append(f"sorts 里没有第 {'、'.join(left_out)} 条：写它是“{BEFORE}”“{WITH_IT}”还是“{AFTER}”")
        elif kinds[comes] != WITH_IT:
            faults.append(f"第 {comes + 1} 条“{results[comes][:24]}”写的就是它到了，是“{WITH_IT}”")
        if short := [key for key in STEPS if not STEP_CHARS[0] <= len(row[key]) <= STEP_CHARS[1]]:
            faults.append(f"{'、'.join(short)} 没有写，或者长短不合")
        if not DEED_CHARS[0] <= len(row["does"]) <= DEED_CHARS[1]:
            faults.append(f"does 没有写，或者长短不合：写{pov}这时候做的那一件")
        missing = [name for name in [*([pov] if pov else []), *present] if name not in {item["who"] for item in row["stands"]}]
        if missing and not asked_again:
            faults.append(f"stands 里没有{'、'.join(missing)}：写它到的时候人在哪里")
        said = "，".join([row["does"], *(row[key] for key in STEPS)])
        if figure := next((found for found in _MEASURED.findall(said) if found not in user), ""):
            faults.append(f"“{figure}”资料里没有，数目不要自己添：拿场上的东西和人去比")
        if early := gives_away(said, unknown):
            faults.append(f"{pov}还不知道“{early}”，后面的章才揭开，这里碰都不碰")
        blemishes = _blemishes(row, scene["outcome"]) if not faults else []
        if not faults:
            places = _out_of_reach([*row["stands"], *({"who": name, "where": OUT_OF_REACH, "reach": SAFE} for name in missing)], scene["outcome"])
            held.clear()
            held.update({**row, **{key: _plain(row[key]) for key in STEPS}, "stands": places, "sorts": kinds, "who": pov})
        if faults or blemishes and not asked_again:
            asked_again.append(1)
            raise ValueError("；".join([*faults, *blemishes][:5]))

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": ARRIVAL_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.6, max_tokens=1400, timeout_seconds=240, workload="planning", schema=ARRIVAL_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception:  # noqa: BLE001 - what was good enough is kept; without it the scene is written as planned
        pass
    if not held:
        return {**plan, "arrival": {}}
    row = held
    apart, comes_in = _apart(scenes, day["scene"] - 1, matters, row.pop("sorts"), row)
    if len(apart) > MAX_SCENES + 2:
        apart, comes_in = scenes, day["scene"]
    return {
        **plan, "scenes": apart, "scene_beats": list(map(scene_beat, apart)),
        "arrival": {"scene": comes_in, "since": day["since"], "date": day["date"], "event": day["event"], **row},
    }


def _settled(plan: dict[str, Any]) -> dict[str, Any]:
    row = plan.get("arrival") if isinstance(plan.get("arrival"), dict) else {}
    return row if row.get("scene") and all(row.get(key) for key in STEPS) else {}


def _in_their_places(row: dict[str, Any]) -> str:
    return "；".join(f"{item['who']}，{item['where']}" for item in row.get("stands") or [])


def arrival_note(day: dict[str, Any], plan: dict[str, Any], number: int) -> str:
    """For the writer of the scene in which it comes, of the one before it and the one after; ``day`` is what ``awaited`` says of the chapter."""
    row, places = _settled(plan), ""
    if not row:
        return awaited_note(day, number)
    places = _in_their_places(row)
    if number == row["scene"] - 1:
        return f"下一场{row['date']}的那一下才到跟前，这一场它还没有到。末了把人安顿好，各人已经在：{places}。"
    if number == row["scene"] + 1:
        return (
            f"上一场{row['date']}的那一下已经过去。带走的：{row['takes']}；眼前：{row['left']}。从这以后写起，不再写它来；"
            "它没了的、坏了的、挪了地方的，这一场里也是那样，人也是从退开的地方过来的。"
        )
    if number != row["scene"]:
        return ""
    return (
        f"读者从第 {row['since']} 章起就在等{row['date']}（{row['event']}），这一场它来了。这一场只写它：前面争的、劝的都已经办完，不再拿出来说。给它留够地方，照这个次序写：\n"
        f"- 它到的时候各人在哪里：{places}；\n"
        f"- 头一个动静：{row['far']}；\n- 近了：{row['near']}；\n- 到跟前：{row['here']}。写足它有多大、来得多快，不用数目；\n"
        f"- 头一个碰上的：{row['strikes']}；\n- 带走的：{row['takes']}；\n"
        f"- {row['who']}这时候：{row['does']}。只写看得见的，旁白不解释他心里怎么想；\n- 过去以后：{row['left']}。\n"
        "这里写的是意思，话和动作由你来写，不照抄，也不必一条一段。眼睛跟着它走，手边的小东西点到一回就够，不一再回去写。计划里写的“只坏了什么、没伤着谁”是事后点出来的结果，不是说它来得轻："
        "它来得越重，前面担的那些才越值得。"
    )
