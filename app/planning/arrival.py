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
from app.planning.awaited import awaited, awaited_note
from app.planning.opening import author_block
from app.planning.scenes import MAX_SCENES, ORDINARY, SCENE_KEYS, normalize_scenes, scene_beat
from app.planning.validation import _chinese_bigrams
from app.story.authority_text import render_people, render_settled
from app.story.cast import card_names, named_in, names_of, person_meant
from app.story.chapter_contract import render_contract
from app.story.clock import clock_times
from app.story.epistemics import gives_away, kept_past
from app.story.lead_names import seen_by

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

BY_ITSELF, BY_HANDS, NOT_HERE = "它自己到跟前", "靠人一步一步办成", "这一章里没有来"
BEFORE, WITH_IT, AFTER = "它来以前", "它来了才有", "它过去以后"
SAFE, IN_REACH = "它够不着", "它够得着"
STEPS = ("far", "near", "here", "strikes", "takes", "left")
STEP_CHARS, PLACE_CHARS, DEED_CHARS = (6, 90), (2, 50), (4, 80)
CARD_CHARS = 1800
# So much of a step is in the one before it: the thing comes a second time.
SAME_AGAIN = 0.6
# So much of a line of what the reader learns there is in the results that come with it.
SAME_MATTER = 0.5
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
_UNTIL = re.compile(r"(?:至|到|—+|–|-|~)\s*(?P<end>[^至到—–~-]+)$")
_TEXT = {"type": "string"}
ARRIVAL_SCHEMA = object_schema({"arrival": object_schema({
    "kind": {"type": "string", "enum": [BY_ITSELF, BY_HANDS, NOT_HERE]},
    "results": {"type": "array", "items": {"type": "string", "enum": [BEFORE, WITH_IT, AFTER]}}, "when": _TEXT, "over": _TEXT,
    "stands": {"type": "array", "items": object_schema({"who": _TEXT, "where": _TEXT, "reach": {"type": "string", "enum": [SAFE, IN_REACH]}}, ["who", "where", "reach"])},
    "does": _TEXT, **{key: _TEXT for key in STEPS},
}, ["kind"])}, ["arrival"])

ARRIVAL_SYSTEM = f"""你是长篇小说的场面设计。下面是一章的计划，正文还没有写。【等了很久的那一下】，读者从很早的一章起就在等，这一章里它来了。计划里它往往只占结果里的半句，写的人照着半句写，三两行就过去，读者白等一场。先把它怎样来的排出来，写的人再照着写。
先写 kind，它是怎样来的：
- {BY_ITSELF}：在场的人只能看着它来、躲开它，或者接住它；
- {BY_HANDS}：审、谈、比、行礼，要人一句一句、一手一手做出来；
- {NOT_HERE}：只有人提到它。
不是“{BY_ITSELF}”，别的都留空。是，接着写：
- results：给【这一场里的事】每一条写一个词，照编号的次序：“{BEFORE}”，它到跟前以前就已经办成了；“{WITH_IT}”，它到的那一下带来的；“{AFTER}”，它已经过去了，人接着做的；
- when：它到跟前是什么时候，照计划里写的；over：它过去了，人又走得动了，是什么时候，照计划里写的；
- stands：它到的时候，【在场的人】一个一个在哪里。它到以前，人都退到它够不着的地方：where 写他退到了哪里，从那里看不看得见它，reach 写“{SAFE}”。真有非留下不可的，最多一个，写他为什么留下、它来了他身上会怎样，reach 写“{IN_REACH}”；
- does：我们跟着看的那个人，这时候做的那一件，是他自己挑的：看哪里，守什么，护什么；他盯着、守着的那样东西这时候摆在哪里，也写明。他心里一直放不下的那件事，落在这个动作里，不说破；
- far：头一个动静。它还远，先听见或者先看见的是什么，谁先觉出来；
- near：它近了。场上哪一样先变了样，挑这一场里有的；
- here：它到跟前的那一下。有多大，来得多快：拿场上最高最大的那一样去比，拿人的身量和脚步去比，不写数目；
- strikes：它头一个碰上的是什么，那一下听见什么，人身上觉得什么；
- takes：它带走了、毁掉了、改了样子的是哪几样，怎样没的。先写最沉最大的那一样，平时几个人才动得了的；再写前文里有分量的那一样；
- left：过去以后，眼前剩下什么，原先摆在那里的要紧东西各自成了什么样；谁头一个动。【这一场里的事】有“{AFTER}”的，那些事另有一场写，这里不先做。
far 到 left 一项接一项往前走，每项 10 到 60 字，只写看得见、听得见、碰得到的事，不打比方；前一项写过的东西，后一项不再写。
守住：计划写好的结果不改，写了没有伤人就没有人受伤。可是不要把它写小：“只坏了什么”是事后点出来的，它来得越重，前面担的那些心才越值得。资料里没有的人、东西、数目不要添；后面的章才揭开的事，碰都不碰。
只输出严格 JSON：{{"arrival":{{"kind":"","results":[""],"when":"","over":"","stands":[{{"who":"","where":"","reach":""}}],"does":"","far":"","near":"","here":"","strikes":"","takes":"","left":""}}}}"""


def _line(value: Any) -> str:
    return str(value or "").strip().strip("“”").rstrip("。；; ")


def results_of(outcome: str) -> list[str]:
    """What a scene comes to, thing by thing."""
    things = [part.strip(" ，,") for part in _SENTENCE.split(outcome) if part.strip(" ，,")]
    return things if len(things) != 1 else [part.strip() for part in _CLAUSE.split(things[0]) if part.strip()]


def _in_common(line: str, words: set[str]) -> float:
    own = _chinese_bigrams(line)
    return len(own & words) / len(own) if own else 0.0


def _apart(scene: dict[str, str], results: list[str], kinds: list[str], row: dict[str, Any]) -> list[tuple[str, dict[str, str]]]:
    """The scene as what is done before it comes, its coming, and what people do when it has passed; each with its kind.

    ``kinds`` has one more entry than ``results``, for what the lead does.  What follows the coming is a scene of its own only if
    that deed is in it: 宋九认下私潮 is, 知府没作声 is the last line of the flood.
    The hour it comes at goes with it: 浮箭指到午时初刻 was left in the scene before, and there the clock had struck already.
    """
    *sorts, deed = kinds
    parts = {kind: [line for line, sort in zip(results, sorts) if sort == kind] for kind in (BEFORE, WITH_IT, AFTER)}
    if deed != AFTER or not parts[AFTER]:
        parts[WITH_IT], parts[AFTER] = [line for line, sort in zip(results, sorts) if sort != BEFORE], []
    if not parts[BEFORE] and not parts[AFTER]:
        return [(WITH_IT, scene)]
    words = {kind: _chinese_bigrams("；".join([*lines, *([scene["choice"]] if kind == AFTER else [])])) for kind, lines in parts.items() if lines}
    when, rest = row["when"] or scene["when"], BEFORE if parts[BEFORE] else AFTER
    hours = [time.text for time, _start, _end in clock_times(when) if time.exact]
    shares: dict[str, dict[str, str]] = {kind: {} for kind in parts}
    for key in ("by", "tells"):
        clauses: dict[str, list[str]] = {kind: [] for kind in parts}
        for clause in (part.strip() for part in _SENTENCE.split(scene[key]) if part.strip()):
            goes = max((kind for kind in (WITH_IT, AFTER) if kind in words), key=lambda kind: _in_common(clause, words[kind]))
            timed = key == "by" and any(hour in clause for hour in hours)
            clauses[WITH_IT if timed else goes if _in_common(clause, words[goes]) >= SAME_MATTER else rest].append(clause)
        for kind, lines in clauses.items():
            shares[kind][key] = "；".join(lines)
    ends = _UNTIL.search(scene["when"])
    until = scene["when"][:ends.start()] if ends and ends.start() and ends["end"].strip() in when else scene["when"]
    staged = {
        BEFORE: {**scene, "when": until, **({"choice": "；".join(parts[BEFORE])} if parts[AFTER] else {})},
        WITH_IT: {**dict.fromkeys(SCENE_KEYS, ""), "when": when, "place": scene["place"], "choice": f"{row['who']}{row['does']}", "starts": row["who"], "size": ORDINARY},
        AFTER: {**scene, "when": row["over"] or f"{when}以后"},
    }
    return [(kind, {**staged[kind], "outcome": "；".join(lines), **shares[kind]}) for kind, lines in parts.items() if lines]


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


def _out_of_reach(places: list[dict[str, str]]) -> list[dict[str, str]]:
    """Whoever is still in its way goes where the others are, unless it is one man who stays behind.

    Asked why six people stood at the altar with the flood 高过祭台, the model gave each of them a reason to stay, 为主持祭典, and
    wrote that it would come no further than their feet.
    """
    near = [item for item in places if item["reach"] == IN_REACH]
    if len(near) < 2:
        return places
    safe = next((item["where"] for item in places if item["reach"] == SAFE), "已经退到它够不着的地方")
    return [{**item, "where": safe, "reach": SAFE} if item["reach"] == IN_REACH else item for item in places]


def _blemishes(row: dict[str, Any]) -> list[str]:
    """What is asked for once more and then left as it is."""
    faults = []
    if small := next((found for key in ("here", "strikes", "takes") if (found := _SMALL.search(row[key]))), None):
        faults.append(f"“{small.string[max(0, small.start() - 6):small.end() + 6]}”是在说它来得轻：写它到跟前是什么阵势")
    coming = "，".join(row[key] for key in STEPS)
    if worn := _WORN.search(coming):
        faults.append(f"“{worn[0]}”写哪一回都行：换成这一场里看得见的")
    if likeness := _LIKENESS.search(coming):
        faults.append(f"“{coming[likeness.start():likeness.end() + 8]}”是个比方：这里只写事情本身，它多高、多快，拿场上的东西去量")
    if near := [item["who"] for item in row["stands"] if item["reach"] == IN_REACH]:
        faults.append(f"{'、'.join(near)}还在它够得着的地方：先退到它够不着的地方，最多留下一个非留不可的，写明它来了他身上会怎样")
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
    present = [
        name for card in project.get("characters") or [] if isinstance(card, dict) and names_of(card)
        and (name := names_of(card)[0]) != pov and named_in(card, scene_beat({**scene, "tells": ""}))
    ]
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
        f"【这一场里的事】\n" + "\n".join(f"{number}. {line}" for number, line in enumerate([*results, f"他做的：{scene['choice']}"], start=1)),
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
        kinds = [str(kind or "").strip() for kind in given.get("results") or []] if isinstance(given.get("results"), list) else []
        row = {key: _line(given.get(key)) for key in ("when", "over", "does", *STEPS)}
        row["does"] = row["does"].removeprefix(pov)
        row["stands"] = _places(given.get("stands"), names, user)
        faults = []
        if len(kinds) != len(results) + 1 or set(kinds) - {BEFORE, WITH_IT, AFTER}:
            faults.append(f"results 要正好 {len(results) + 1} 个词，每条一个，“{BEFORE}”“{WITH_IT}”或者“{AFTER}”")
        elif kinds[comes] != WITH_IT:
            faults.append(f"第 {comes + 1} 条“{results[comes][:24]}”写的就是它到了，是“{WITH_IT}”")
        if short := [key for key in STEPS if not STEP_CHARS[0] <= len(row[key]) <= STEP_CHARS[1]]:
            faults.append(f"{'、'.join(short)} 没有写，或者长短不合")
        if not DEED_CHARS[0] <= len(row["does"]) <= DEED_CHARS[1]:
            faults.append(f"does 没有写，或者长短不合：写{pov}这时候做的那一件")
        if missing := [name for name in [*([pov] if pov else []), *present] if name not in {item["who"] for item in row["stands"]}]:
            faults.append(f"stands 里没有{'、'.join(missing)}：写它到的时候人在哪里")
        said = "，".join([row["does"], *(row[key] for key in STEPS)])
        if figure := next((found for found in _MEASURED.findall(said) if found not in user), ""):
            faults.append(f"“{figure}”资料里没有，数目不要自己添：拿场上的东西和人去比")
        if early := gives_away(said, unknown):
            faults.append(f"{pov}还不知道“{early}”，后面的章才揭开，这里碰都不碰")
        blemishes = _blemishes(row) if not faults else []
        if not faults:
            held.clear()
            held.update({**row, "stands": _out_of_reach(row["stands"]), "results": kinds, "who": pov})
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
    place, row = day["scene"] - 1, held
    parts = _apart(scene, results, row.pop("results"), row)
    parts = parts if len(scenes) + len(parts) <= MAX_SCENES + 3 else [(WITH_IT, scene)]
    staged = [*scenes[:place], *(part for _kind, part in parts), *scenes[place + 1:]]
    comes_in = place + 1 + next(number for number, (kind, _part) in enumerate(parts) if kind == WITH_IT)
    return {
        **plan, "scenes": staged, "scene_beats": list(map(scene_beat, staged)),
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
