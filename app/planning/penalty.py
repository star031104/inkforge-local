"""What the book has threatened him with from the start comes down on him in a passage of its own.

私自推算潮时，查实杖八十、刺配, the author wrote.  The lead reads it in the third chapter, is told it in the sixth and the
fifteenth, and goes on measuring all the same: that it can happen to him is what the book lives on.  In the plan of the day on
which it does, it stands among the results of the scene in which the judge decides, 当堂受杖八十、革去差事并判刺配.  The flood
had stood like that in a plan, 潮午时初刻到，只冲走祭器, and so had the dead whose names were to be read, and what stands as half
a sentence of a result is written as one.

So the program knows the rule, the chapters in which the reader has heard what it costs, and the scene that speaks of it now.  The
model says first whether it is done to somebody there or only pronounced, in the words of the plan, and then works out how: what he
has to put down before, what he holds on to while it lasts, who of those standing round moves, what he can no longer do after it.

It is no part of the quarrel over it.  Planned once more, the same day had 孟川当堂受杖八十 among the costs of the scene in which the
two sides are at each other: the last move of the exchange already took the eighty strokes, a rope was counted beside it, and the
steps for the strokes began with the book he had pushed across the table four moves before.  So before the moves are settled the
strokes get a scene behind that one (``struck_apart``), the moves end where it is pronounced, and no step does over what a move did.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.awaited import WAITED
from app.planning.opening import author_block
from app.planning.rule_breaks import rules_to_keep
from app.planning.scenes import MAX_SCENES, ORDINARY, SCENE_KEYS, normalize_scenes, one_more, scene_beat
from app.planning.steps import FEWEST, MOST, as_step, opening, share, step_faults, step_schema
from app.story.authority_text import render_settled
from app.story.cast import card_names, in_full, names_of, person_meant
from app.story.chapter_contract import render_contract
from app.story.clauses import CLAUSE
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# How often the reader is shown to have heard of it, and how much of each time.
HEARD_BEFORE, LINE_CHARS = 4, 80
HOLDS_CHARS = (4, 70)
# So much of one clause in another one is the same deed; 右手裹布 in both is only the same hand.
AGAIN = 0.7
# Where a scene says that something is done; what somebody wants or fears is not done yet.
_DONE = ("choice", "outcome", "cost", "by")
_COUNT = r"[零一二两三四五六七八九十百千\d]+"
_BLOWS = r"杖|笞|鞭|大?板子?|军?棍"
# Done to somebody's body, his liberty, his place or his people.  罚, 问罪 and 按律 do not say what is done, and a stick is a thing
# to walk with until somebody counts.
_DEED = re.compile(
    rf"(?P<before>{_COUNT})[下记]?(?P<given>{_BLOWS})|(?P<taken>{_BLOWS})责?(?P<after>{_COUNT})"
    r"|(?P<other>凌迟|斩首|斩(?![断钉获草])|绞刑|砍头|杀头|处死|处决|枪毙|枪决|廷杖|杖[责刑毙]|鞭[刑笞]|板子|军棍|刺配|流放|充军|徒刑"
    r"|革职|革去|除名|开除|逐出|赶出|废去|抄家|连坐|下狱|坐牢|收监|戴枷|示众|反噬|折寿)"
)
_INSTRUMENT = re.compile(r"[杖笞鞭板棍]")
# What takes its time and is done to his body; a place is lost with the word that says so.  受杖八十 is under it, 判杖八十 is not yet.
_BODILY = re.compile(rf"{_INSTRUMENT.pattern}|凌迟|斩|绞刑|砍头|杀头|处[死决]|枪[毙决]|戴枷|示众|反噬|折寿")
_UNDER_IT = re.compile(r"[受挨领吃]|落[在到下]|[打行]完|毕|[行动]刑")
_ONLY_SAID = re.compile(r"[判该应若要怕免愿]|将|按律|照律|问[成了]|定[成为了下]|[以之]前")
_CLAUSES = re.compile(r"[^，；。：、]+[，；。：、]?")
# What stands in every book at this point, and says nothing of this man.
_ANYBODY = re.compile(r"一声(?:没|不)[吭响]|咬(?:紧|着|住)?牙|牙关|面不改色|眉头都?[没不]|昂[首着]|挺直|血肉模糊|皮开肉绽|鲜血淋漓|血肉横飞|惨叫")
_SENTENCES = re.compile(r"[^。；！？\n]+[。；！？]?”?")
# 右手食指中指裹布不能弯: he does not clench that one, 右手断指裹布攥紧, to bear it.
_LAME = re.compile(r"([左右])手[^，。；\n]{0,10}(?:[弯动]不[了得]|不能[弯动]|使不上|[握攥]不[住紧]|[断残废])")
_GRIPS = r"手[^，。；]{0,8}?[攥握抓捏抠揪提写]"
_TEXT = {"type": "string"}
PENALTY_SCHEMA = object_schema({"quote": _TEXT, "who": _TEXT, "holds": _TEXT, "steps": step_schema()}, ["quote", "who", "holds", "steps"])

PENALTY_SYSTEM = f"""你是长篇小说的场面设计。书里有一条规矩，读者从很早的一章起就知道，犯了要受什么罚。下面这一章的计划写到了这个罚，正文还没有写。计划里它往往只占结果里的几个字，写正文的人照着那几个字写，一句话就办完了，读者替他担了那么多章的心，一下子落了空。请你把它怎样落到他身上排成几步，正文由别人照着写。
先写 quote：计划里写这个罚这一章当场落到人身上的那几个字，逐字照抄。只是判了、念了，拿它吓人，或者往后才去受的，都不算；没有就留空，后面也都留空。
再写 who：落在谁身上，写名字。
再写 holds：受着的时候他拿什么撑。从资料里挑他平日做惯了的一件小事，或者他一直放不下的那个人、那件事，落成那一刻看得见的一个动作、半句话，10 到 40 字。
再写 steps，{FEWEST} 到 {MOST} 步，按先后排。每一步三样：
- does：这一步里看得见、听得见、他身上觉得到的是什么，20 到 60 字；
- back：在场的谁因此动了一下：一个动作、半句话，或者别过脸去，10 到 40 字。每一步换一个人，和他平日待他的样子对得上；
- names：这一步用到的人名、数目，逐字照资料抄；资料里没有的不编。
守住这几条：
- 头一步是落下来以前：叫他做什么，他手里放下了哪一样；末一步是完了以后：他身上怎样，哪一件他天天做的事眼下做不成了，谁上前来，或者谁也没有上前；
- 当中只挑两处写：头一下，和最难熬的那一处。不从头数到尾；
- 熬不住就是熬不住，不写成好汉；不写伤口的样子；人人都会写的那几句不写，写只有这个人才会有的；
- 他身上原来的伤照旧在。他是自己认下来的，还是被人指认的，照计划；
- 没有人出来讲道理，也没有人替他喊冤，各人怎么想，从动作里看；
- 计划写好的结果不改，不添新的人、东西和事；后面的章才发生的不碰；不打比方。
只输出严格 JSON：{{"quote":"","who":"","holds":"","steps":[{{"does":"","back":"","names":[""]}}]}}"""


def _deeds(text: str) -> list[tuple[str, str]]:
    """``(deed, how many)`` for everything ``text`` says is done to somebody: 杖八十 and 八十杖 are the same, and so are 板子 and 大板."""
    found = []
    for match in _DEED.finditer(text):
        deed = match["given"] or match["taken"] or match["other"]
        found.append((blow[0] if (blow := _INSTRUMENT.search(deed)) else deed, match["before"] or match["after"] or ""))
    return found


def _speaks(text: str, named: list[tuple[str, str]]) -> bool:
    """Whether ``text`` has one of them; a figure has to be the same where both give one."""
    return any(deed == other and (not count or not many or count == many) for deed, count in _deeds(text) for other, many in named)


def undergone(text: str, named: list[tuple[str, str]]) -> str:
    """The clause that has somebody under one of them, and not only sentenced to it; ``""`` without one."""
    for clause in _CLAUSES.findall(text):
        deeds = [found for found in _deeds(clause) if _BODILY.search(found[0])]
        if _UNDER_IT.search(clause) and not _ONLY_SAID.search(clause) and any(
            deed == other and (not count or not many or count == many) for deed, count in deeds for other, many in named
        ):
            return clause.strip("，；。：、")
    return ""


def comes_due(project: dict[str, Any], index: int, plan: dict[str, Any]) -> dict[str, Any]:
    """``{"rule", "since", "scenes", "heard"}`` where a scene of the plan speaks of what the reader has long known it costs."""
    scenes, chapters = normalize_scenes(plan.get("scenes")), project.get("chapters") or []
    settled = [row for chapter in chapters[:index] if isinstance(row := (chapter.get("plan") or {}).get("penalty"), dict)]
    for rule in rules_to_keep(project):
        named = [] if rule.alone else _deeds(rule.text)
        there = [number for number, scene in enumerate(scenes, start=1) if named and _speaks("；".join(scene[key] for key in _DONE), named)]
        if not there or any(row.get("rule") == rule.text for row in settled):
            continue
        heard = [
            (number, line.strip()[:LINE_CHARS]) for number, chapter in enumerate(chapters[:index], start=1)
            for line in _SENTENCES.findall(str(chapter.get("content", "") or "")) if _speaks(line, named)
        ]
        if heard and index + 1 - heard[0][0] >= WAITED:
            return {"rule": rule.text, "since": heard[0][0], "scenes": there, "heard": heard}
    return {}


def costs_of(due: dict[str, Any]) -> list[tuple[str, str]]:
    """What the rule that has come due costs, for ``undergone``; nothing where none has."""
    return _deeds(due["rule"]) if due else []


def struck_in(due: dict[str, Any], scenes: list[dict[str, str]]) -> int:
    """The scene in which he is under it by the plan's own words; 0 when it is only spoken of."""
    named = costs_of(due)
    return next((number for number in due.get("scenes") or [] if any(undergone(scenes[number - 1][key], named) for key in _DONE)), 0)


def struck_apart(project: dict[str, Any], index: int, plan: dict[str, Any], number: int) -> dict[str, Any]:
    """The plan in which he is under it in a scene of its own, behind scene ``number`` in which they are at each other over it."""
    due, scenes = comes_due(project, index, plan), normalize_scenes(plan.get("scenes"))
    if number not in (due.get("scenes") or []) or len(scenes) >= MAX_SCENES + 2:
        return plan
    scene, named = scenes[number - 1], costs_of(due)
    struck = undergone(scene["outcome"], named)
    at = scene["outcome"].index(struck) if struck else len(scene["outcome"])
    stays, goes = (part.strip("，；。、 ") for part in (scene["outcome"][:at], scene["outcome"][at:]))
    parts = {key: [part.strip() for part in re.split(r"[；。]", scene[key]) if part.strip()] for key in ("by", "cost", "tells")}
    his = {key: "；".join(part for part in lines if undergone(part, named)) for key, lines in parts.items()}
    if not goes:
        goes, his["cost"] = his["cost"], ""
    if not stays or not goes:
        return plan
    left = {key: "；".join(part for part in lines if not undergone(part, named)) for key, lines in parts.items()}
    behind = {
        **dict.fromkeys(SCENE_KEYS, ""), **his, "when": f"{scene['when']}，紧接着" if scene["when"] else "", "place": scene["place"],
        "choice": goes, "outcome": goes, "size": ORDINARY,
    }
    return one_more({**plan, "scenes": [*scenes[: number - 1], {**scene, **left, "outcome": stays}, *scenes[number:]]}, number, behind)


def _done_over(steps: list[dict[str, Any]], moves: list[dict[str, Any]]) -> list[str]:
    """What a step has somebody do that the exchange has had him do: he pushes the book across the table once."""
    made = [part for move in moves for part in re.split(r"[，。；：]", str(move.get("does", "") or "")) if len(part) >= CLAUSE]
    return [
        f"“{part}”两边争的那几手里已经做过了（“{same}”）：从那以后往下写，换他还放得下的一样"
        for step in steps for part in re.split(r"[，。；：]", f"{step['does']}。{step['back']}") if len(part) >= CLAUSE
        for same in [next((other for other in made if share(part, other) >= AGAIN), "")] if same
    ]


def _with_a_lame_hand(project: dict[str, Any], who: str, lines: list[str]) -> str:
    """What he is to do with the hand that by his card he cannot use; ``""`` when he does nothing of the kind."""
    card = next((item for item in project.get("characters") or [] if isinstance(item, dict) and who in names_of(item)), {})
    lame = _LAME.search("。".join(str(card.get(key, "") or "") for key in ("appearance", "appearance_state", "description")))
    if not lame:
        return ""
    # 差役右手攥着杖 is somebody else's hand.
    his = re.compile(rf"(?:{'|'.join(map(re.escape, names_of(card)))}|[他她]|自己|[的又只仍还用拿把])*({lame[1]}{_GRIPS})")
    grips = next((found[1] for line in lines for clause in re.split(r"[，。；]", line) if (found := his.match(clause))), "")
    return f"“{grips}”：{who}的{lame[1]}手使不上，换另一只手，或者换别的" if grips else ""


def _of_each_chapter(heard: list[tuple[int, str]]) -> str:
    """One line for each chapter in which it was heard, the first and the last ones."""
    first = list({number: (number, line) for number, line in reversed(heard)}.values())[::-1]
    shown = first if len(first) <= HEARD_BEFORE else [first[0], *first[1 - HEARD_BEFORE:]]
    return "\n".join(f"- 第{number}章：{line}" for number, line in shown)


async def settle_penalty(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> dict[str, Any]:
    """The plan with ``penalty``: ``{"scene", "since", "rule", "what", "who", "holds", "steps"}`` when it falls in this chapter.

    A plan in which it is only pronounced comes back as it was, and so does one for which nothing holds.
    """
    due = comes_due(project, index, plan)
    if not due:
        return plan
    scenes, names = normalize_scenes(plan.get("scenes")), card_names(project)
    beats = [scene_beat(scene) for scene in scenes]
    listed = "\n".join(f"第 {number} 场：{beat}" for number, beat in enumerate(beats, start=1))
    struck = struck_in(due, scenes)
    # The quarrel over it is in the same scene, or in the one before.
    near = {*due["scenes"], (struck or min(due["scenes"])) - 1}
    row = next((row for row in plan.get("rounds") or [] if isinstance(row, dict) and row.get("moves") and row.get("scene") in near), {})
    moves = "\n".join(f"{place}. {move['who']}：{move['does']}" for place, move in enumerate(row.get("moves") or [], start=1))
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    user = "\n\n".join(part for part in (
        author_block(project, author, 3000, 600, number=index + 1),
        render_settled(project, listed, index),
        f"【第{index + 1}章的合同】\n{render_contract({**project['chapters'][index], 'plan': plan})}",
        f"【这一章的场次】\n{listed}",
        f"【第 {row['scene']} 场里两边的几手，已经定了】\n{moves}\n到这里定下来：{row.get('yields', '')}" if row else "",
        f"【那条规矩，和读者在前文哪几章听到过】\n{due['rule']}\n{_of_each_chapter(due['heard'])}",
        f"【要排的事】第 {'、'.join(map(str, due['scenes']))} 场写到了这个罚：它当场落到人身上了没有，是怎样落下来的",
    ) if part)
    named, found = _deeds(due["rule"]), {}

    def validate(result: dict[str, Any]) -> None:
        found.clear()
        quote = str(result.get("quote", "") or "").strip()
        if not quote:
            return
        place = next((number for number in ([struck] if struck else due["scenes"]) if verify_quote(beats[number - 1], quote)["verified"]), 0)
        if not place or not _speaks(quote, named):
            raise ValueError(f"quote“{quote[:40]}”要从写到这个罚的那一场里逐字照抄，带上罚的是什么；计划里没有当场落下来，就留空")
        given = [item for item in result["steps"] if isinstance(item, dict)] if isinstance(result.get("steps"), list) else []
        steps, who, holds = [as_step(project, item) for item in given], str(result.get("who", "") or "").strip(), str(result.get("holds", "") or "").strip()
        faults = [*step_faults(steps, user), *_done_over(steps, row.get("moves") or [])]
        if person_meant(names, who) not in names.values():
            faults.insert(0, f"who“{who[:12]}”不在人物名单里，写落到谁身上")
        if not HOLDS_CHARS[0] <= len(holds) <= HOLDS_CHARS[1]:
            faults.insert(0, "holds 写 10 到 40 字：受着的时候他拿什么撑")
        faults += [
            f"“{opening(step)}”里的“{worn[0]}”放在谁身上都行，写只有他才会有的" for step in steps if (worn := _ANYBODY.search(step["does"]))
        ]
        if lame := _with_a_lame_hand(project, person_meant(names, who), [holds, *(step["does"] for step in steps)]):
            faults.insert(0, lame)
        if faults:
            raise ValueError("；".join(faults[:5]))
        what = "、".join(dict.fromkeys(match[0] for match in _DEED.finditer(due["rule"])))
        found.update(
            scene=place, since=due["since"], rule=due["rule"], what=what, who=person_meant(names, who),
            holds=in_full(project, holds).rstrip("。；"), steps=steps,
        )

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": PENALTY_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.6, max_tokens=1800, timeout_seconds=240, workload="planning",
            schema=PENALTY_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception as exc:  # noqa: BLE001 - the scene can be written from the plan as it is
        return {**plan, "warnings": [*(plan.get("warnings") or []), f"等了很久的那个罚怎样落下来没有排出步子，照计划写：{str(exc)[:120]}"]}
    return {**plan, "penalty": dict(found)} if found else plan


def comes_down(plan: dict[str, Any], number: int) -> bool:
    """Whether it falls on somebody in that scene, step by step."""
    row = plan.get("penalty") if isinstance(plan.get("penalty"), dict) else {}
    return bool(row.get("steps")) and row.get("scene") == number


def penalty_note(plan: dict[str, Any], number: int) -> str:
    """For the writer of that scene."""
    if not comes_down(plan, number):
        return ""
    row = plan["penalty"]
    steps = "\n".join(f"- {step['does']}" + (f"；{step['back']}" if step.get("back") else "") for step in row["steps"])
    return (
        f"读者从第 {row['since']} 章起就知道，犯了那一条要{row['what']}。这一场里它落到{row['who']}身上，照下面几步写：每一步是看得见的一小段，"
        f"不用一句话交代它办完了，也不从头数到尾。\n{steps}\n他拿这个撑着：{row['holds']}。写进动作里，不解释。\n"
        "这里写的是意思，话和动作由你来写，不照抄；旁白不替谁喊冤，也不讲道理。"
    )
