"""What somebody goes on doing while the others are at each other.

钟四娘 was to read a hundred and eighteen knots to the gate post, one for everybody the water had taken, before the man who had
signed for thirty-one.  The book had been on its way there for twenty-four chapters.  The exchange of that scene had six moves,
three of his side and three of the lead's, and not one of them was hers: so the writer spent the scene on the six, and when it was
over she had not come to the last knot.  The check found that out, somebody put in 一结一结往下念，念到第一百一十八结, and this
one sentence was all there was of it.  No name was called, and nobody answered.

So whoever has something to get done in the contested scene and no move in the exchange gets steps of his own, set between the
moves: which one he has come to, and who of those standing round does what at it.  Their matter comes out of the book.  The page on
which it was done before is shown word for word, because nobody wants to see the same again; a name or a number has to stand
somewhere; and the heaviest step is one in which the doer himself has a part, or the one in his way.

A thing that is done with one movement of the hand needs none of this, and the model says so first.

The next time she did have a move, the second: 把全页按在闸桩石上，从第一结往下念.  A hundred and eighteen of them were one move
of six, and so again one sentence.  Whoever has one move only is asked after as well, and what is counted off one by one gets
its steps whoever does it.  And the steps she got said 第三结, 第七十结, 第八十七结: figures, before a crowd every one of whom had
called out a name on that very spot eight chapters earlier.  The program looks up who of them has a name the reader has heard, and
what was said of him; two of the steps have to call one of them.

What is gone through one by one, and what one of the last two chapters has gone through already, ``counted`` tells.  Nor does the
number have to stand there: 交绳重数并核旧契 had the hundred and eighteen knots counted again from the first to the last, in five
steps, on the morning after.  Of such a deed what is not counting is left, and where nothing is left there are no steps.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.counted import NUMERALS, counts, gone_through, lately, one_by_one
from app.planning.opening import author_block
from app.planning.scenes import normalize_scenes, scene_beat
from app.planning.steps import DOES_CHARS, FEWEST, MOST, SAME, as_step, opening, share, step_faults, step_schema
from app.story.authority_text import render_settled
from app.story.cast import card_names, names_of, person_meant
from app.story.chapter_contract import render_contract
from app.story.epistemics import gives_away, kept_past
from app.story.fact_slips import OFFICES, surname_of
from app.story.lead_names import seen_by

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

LASTS, AT_ONCE = "要做上一阵子", "一下就成"
# He has done it before where so many lines of one page are about it, each with so many of its telling characters.
AT_LENGTH, TELLING = 4, 3
PAGE_CHARS = 1800
# So much of something hidden on his card stands in what a later chapter is to bring out.
FOR_LATER = 0.35
_WANTS = re.compile(r"^(?:想要|想|打算|准备|决意|一心|定要|非要|得|要)+")
_PARTS, _SENTENCES = re.compile(r"[；。！？\n]"), re.compile(r"[^。；！？\n]+")
_AND = re.compile(r"[，、]|并且?|然后|(?<=[\u4e00-\u9fff]{2})[再又]")
_HAN, _LITTLE = re.compile(r"[\u4e00-\u9fff]"), "不了的地得着过我你他她它这那从把被在是有也就再来去上下里外到个逼让叫给和与跟一二两三四五六七八九十百千零第"
# So many of them are called by name, where the reader has heard that many; so many he is told of.
CALLED, LISTED, SAID_CHARS = 2, 8, 60
_KIN = (
    "兄弟|哥哥?|弟弟?|姐姐?|妹妹?|爹|娘|爸爸?|妈妈?|父亲|母亲|儿子|女儿|闺女|孩子|男人|丈夫|老婆|媳妇|婆娘|妻子?|公公|婆婆|舅舅?|叔叔?|伯伯?|爷爷|奶奶|侄子?"
    "|徒弟|师[父傅]|搭档|战友|同学"
)
_NAME = r"([\u4e00-\u9fff]{3,4})"
# 第三行，李阿六。  周大勇，我兄弟。  我家，冯三喜。
_BY_NAME = re.compile(
    rf"第[{NUMERALS}]+[\u4e00-\u9fff]?[，、：:]{_NAME}(?=[，。！？、…”])"
    rf"|(?<![\u4e00-\u9fff]){_NAME}(?:，|是)(?:是)?我们?家?的?(?:{_KIN})"
    rf"|我们?家?的?(?:{_KIN})?(?:叫|，){_NAME}(?=[，。！？”])"
)
_TO_A_STOP = re.compile(r".*[。！？!?”」』]", re.S)
UNDERWAY_SCHEMA = object_schema({
    "lasts": {"type": "string", "enum": [LASTS, AT_ONCE]}, "before": {"type": "string"}, "steps": step_schema(("after", {"type": "integer"})),
}, ["lasts", "steps"])

UNDERWAY_SYSTEM = f"""你是长篇小说的场面设计。下面这一场里，两边一手一手地争，先后已经排好；争的同时，在场的另一个人有自己的一件事要做。没有给它排出步子，写正文的人就会一句话带过去，读者等了很久的一件事就这样没了。请你把这件事排成几步，插在各手中间，正文由别人照着写。
先写 lasts：这件事要当着众人做上一阵子的，写“{LASTS}”；一下就成的，或者只是一个打算，写“{AT_ONCE}”，后面都留空。
再写 before：这件事前文做过没有。做过，写那一回是当着谁、做到哪里，这一回有什么不一样（地方、在场的人、谁听着会难受），40 字以内；没有做过，留空。
再写 steps，{FEWEST} 到 {MOST} 步，按先后排。每一步四样：
- after：接在第几手后面；头一手以前写 0，拦的人停手以后写输入里给的那个数；
- does：他做到了哪一处，旁人看得见、听得见的是什么，20 到 60 字。一步只写一处，写具体的那一个：轮到谁，轮到哪一样；
- back：在场的人里谁因为这一步动了一下：一个动作、半句话，或者该接话的没有接，10 到 40 字。每一步换一个人，换一种反应；
- names：这一步用到的人名、数目，逐字照资料抄；资料里没有名字的不编，写看得见的样子。
守住这几条：
- 头一步让人看明白这件事怎么做，后面不再讲做法；
- 两边争的时候它没有停在旁边等：有一步是被前一手拦断的，写断在哪里，又怎么接着做下去；
- 一步比一步重。最重的那一步放在最难接的一手后面，轮到的那一个，和做的人、或者和拦的人自己有牵连；人物资料里有他一直没有对人说过的事，就从那里露出来一句，不解释。后面的章才发生的、这一场里不能说的，不碰；
- 停在哪里照计划：“结果”“转折”写了他被叫停，就有一步写他怎么被叫停；合同又写着他要做完的，他被叫停以后还是做到了末一个；
- 前文做过的，读者看过了：同一个人再出来，要往前走一步，那一回说过的话、做过的动作不再来一遍；
- 输入里列了【读者听过名字的】，轮到他们就叫出名字：至少两步各叫出其中一个，最重的那一步也从里面挑，守着他的人这时候就在场。谁排在第几、是谁家的，照那里写的来；
- 两边的几手里已经有他的一手的，那一手照旧算数：步子接在它前后，不把它再写一遍；
- 两边的手和先后不改，也不替他们添话；不添资料里没有的人名、数目、东西和往事；谁还不知道的，不从他嘴里出来。
只输出严格 JSON：{{"lasts":"{LASTS}","before":"","steps":[{{"after":0,"does":"","back":"","names":[""]}}]}}"""


def underway(project: dict[str, Any], index: int, plan: dict[str, Any]) -> dict[str, str]:
    """``{"who", "deed"}``: what somebody wants to get done in the contested scene and the moves of the exchange do not show.

    That is somebody without a move, or with a single one who is not the lead; and whoever it is, what is counted off one by one.
    """
    row = next((row for row in plan.get("rounds") or [] if isinstance(row, dict) and row.get("moves")), {})
    scenes, names = normalize_scenes(plan.get("scenes")), card_names(project)
    if not row or not 0 < int(row.get("scene") or 0) <= len(scenes):
        return {}
    gone = gone_through(project, index, plan)
    at_it, lead = Counter(person_meant(names, str(move.get("who", ""))) for move in row["moves"]), seen_by(project, plan, names)
    blocks = {person_meant(names, part) for part in re.split(r"[、，,]", str(row.get("blocks", ""))) if part}
    found = []
    for place, part in enumerate(_PARTS.split(scenes[row["scene"] - 1]["want"])):
        alias = max((alias for alias in names if part.casefold().startswith(alias)), key=len, default="")
        deed, who = _WANTS.sub("", part[len(alias):]).strip("，、 "), names.get(alias, "")
        counted, _one = one_by_one(deed)
        # They were gone through in the chapter before: that they tally is one sentence now.
        if counted and lately(project, index, counted):
            continue
        if gone and not counted and counts(deed):
            deed = "，".join(piece for piece in _AND.split(deed) if piece and not counts(piece))
        if who and who not in blocks and len(deed) >= DOES_CHARS[0] and (counted or at_it[who] <= (who != lead)):
            found.append((not counted, at_it[who], place, {"who": who, "deed": deed}))
    return min(found, key=lambda item: item[:3])[3] if found else {}


def _said_of(name: str, chapters: list[dict[str, Any]]) -> str:
    """Whose he is and what has been said of him, word for word; nothing where the book has only read him out."""
    whose = re.compile(rf"{name}(?:，|是)(?:是)?我?们?家?的?(?:{_KIN})|(?:{_KIN})(?:叫|，|是){name}")
    said = []
    for number, chapter in enumerate(chapters, start=1):
        for line in str(chapter.get("content", "") or "").split("\n"):
            for found in re.finditer(re.escape(name), line):
                start = max(line.rfind(mark, 0, found.start()) for mark in "。！？!?") + 1
                part = line[start:].lstrip("”」』 ")[:SAID_CHARS]
                part = stop[0] if (stop := _TO_A_STOP.match(part)) else part
                said.append((bool(whose.search(part)), len(part) > 2 * len(name) + 8, -number, f"第{number}章：{part}"))
    kin = max((line for line in said if line[0]), default=None)
    more = max((line for line in said if line[1] and line != kin), default=None)
    return "；".join(line[3] for line in sorted(filter(None, (kin, more)), key=lambda line: -line[2]))


def called_by_name(project: dict[str, Any], index: int, number: int) -> dict[str, str]:
    """Who was read out in chapter ``number`` and has a name of his own, each with what the book has said of him."""
    chapters, cast, names = project["chapters"][:index], [alias for alias in card_names(project) if len(alias) > 1], []
    for match in _BY_NAME.finditer(str(chapters[number - 1].get("content", "") or "") if number else ""):
        name = next(filter(None, match.groups())).removesuffix("家")
        # 孟川顿住 stands between two marks as well.
        if len(name) == 2 + len(surname_of(name) or "　　　") and not any(word in name for word in (*cast, *OFFICES)) and name not in names:
            names.append(name)
    return {name: _said_of(name, chapters) for name in names[:LISTED]}


def done_before(project: dict[str, Any], index: int, who: str, deed: str) -> tuple[int, str]:
    """``(chapter, page)`` where he has done it at length already, word for word; ``(0, "")`` when he has not.

    What is counted off one by one, 一百一十八结, is found by 第八结 and 第十二结; anything else by the words of the deed.
    """
    bare = deed
    for name in card_names(project):
        bare = bare.replace(name, "")
    (_counted, one), telling = one_by_one(bare), set(_HAN.findall(bare)) - set(_LITTLE)
    one_of_them = re.compile(f"[{NUMERALS}]个?{one}") if one else None
    found = (0, 0, "")
    for number, chapter in enumerate(project["chapters"][:index], start=1):
        lines = [line.strip() for line in str(chapter.get("content", "") or "").split("\n") if line.strip()]
        about = [bool(one_of_them and one_of_them.search(line)) or len(telling & set(line)) >= TELLING for line in lines]
        for start in range(len(lines)):
            end, size = start, 0
            while end < len(lines) and (not size or size + len(lines[end]) <= PAGE_CHARS):
                size += len(lines[end])
                end += 1
            page = "\n".join(lines[start:end])
            if (hits := sum(about[start:end])) >= max(AT_LENGTH, found[0] + (number == found[1])) and who in page:
                found = (hits, number, page)
    return found[1:]


def _untold(project: dict[str, Any], plan: dict[str, Any], who: str) -> str:
    """What his card says he has never told, without what a later chapter is to bring out."""
    card = next((item for item in project.get("characters") or [] if isinstance(item, dict) and who in names_of(item)), {})
    later = [str(line) for key in ("reserved", "must_avoid") for line in plan.get(key) or []]
    return "；".join(
        sentence.strip() for sentence in _SENTENCES.findall(str(card.get("secrets", "") or ""))
        if not any(share(sentence, line) >= FOR_LATER for line in later)
    )


def _whole(value: Any) -> int:
    return int(value) if str(value).strip().lstrip("-").isdigit() else -1


def _faults(
    steps: list[dict[str, Any]], row: dict[str, Any], known: str, page: str, own: dict[str, str], unknown: list[str], people: dict[str, str],
    gone: dict[str, int],
) -> list[str]:
    """What keeps these from being steps of one thing that is done while the others argue."""
    faults, last = step_faults(steps, known, page), len(row["moves"]) + 1
    places = [step["after"] for step in steps]
    if places != sorted(places) or any(not 0 <= place <= last for place in places):
        faults.insert(0, f"after 从小到大，只能是 0 到 {last}")
    elif not any(0 < place < last for place in places):
        faults.insert(0, "两边争的时候它没有停：至少有一步接在当中的某一手后面")
    if len(called := _called(steps, people)) < (least := min(CALLED, len(people))):
        faults.insert(0, f"读者听过名字的有{'、'.join(people)}，步子里只叫出 {len(called)} 个：至少 {least} 个，最重的那一步也从里面挑")
    if gone and len(again := [step for step in steps if counts(step["does"])]) > 1:
        many, number = next(iter(gone.items()))
        faults.insert(0, f"第{number}章刚把{many}一个一个过了一遍，“{opening(again[1])}”又在数：至多一步写数目对不对，别的几步写还没有写过的")
    for step in steps:
        if place := next((place for place, move in enumerate(row["moves"], start=1) if share(step["does"], move["does"]) >= SAME), 0):
            his = own["who"] in row["moves"][place - 1]["who"]
            faults.append(f"“{opening(step)}”" + (f"就是第 {place} 手，那一手已经排了，步子接在它前后" if his else f"是两边争的一手，不是{own['who']}自己这件事"))
        if unknown and (told := gives_away(step["does"], unknown)):
            faults.append(f"“{opening(step)}”里{own['who']}说出了还不知道的事（{told}）")
    return faults


def _called(steps: list[dict[str, Any]], people: dict[str, str]) -> list[str]:
    return [name for name in people if any(name in f"{step['does']}{step['back']}" for step in steps)]


async def settle_underway(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> dict[str, Any]:
    """The plan whose exchange also has ``underway``: ``{"who", "deed", "before", "steps": [{"after", "does", "back", "names"}]}``,
    and ``people``, what the reader has heard of those who are called by name, where there are any.

    Without it, and when nothing holds, the chapter is written as before.
    """
    own = underway(project, index, plan)
    if not own:
        return plan
    row = next(row for row in plan["rounds"] if isinstance(row, dict) and row.get("moves"))
    listed = "\n".join(f"第 {number} 场：{scene_beat(scene)}" for number, scene in enumerate(normalize_scenes(plan.get("scenes")), start=1))
    (number, page), hidden = done_before(project, index, own["who"], own["deed"]), _untold(project, plan, own["who"])
    # Names are for a roll: a seal that is broken before everybody has none.
    rolled = one_by_one(own["deed"])[0] or counts(own["deed"]) or "名" in own["deed"]
    people = called_by_name(project, index, number) if rolled else {}
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    moves = "\n".join(f"{place}. {move['who']}：{move['does']}" for place, move in enumerate(row["moves"], start=1))
    user = "\n\n".join(part for part in (
        author_block(project, author, 3000, 600, number=index + 1),
        render_settled(project, f"{listed}\n{own['deed']}", index),
        f"【第{index + 1}章的合同】\n{render_contract({**project['chapters'][index], 'plan': plan})}",
        f"【这一章的场次】\n{listed}",
        f"【第 {row['scene']} 场里两边的几手，已经定了】\n{moves}\n到这里{row['blocks']}停手：{row.get('yields', '')}",
        f"【{own['who']}一直没有对人说过的】\n{hidden}" if hidden else "",
        f"【前文做过的那一回，第{number}章的原文，读者看过】\n{page}" if page else "",
        "【读者听过名字的】\n" + "\n".join(f"- {name}" + (f"（{said}）" if said else "") for name, said in people.items()) if people else "",
        f"【要排的事】第 {row['scene']} 场里，{own['who']}{own['deed']}。两边一共 {len(row['moves'])} 手，拦的人停手以后，after 写 {len(row['moves']) + 1}",
    ) if part)
    card = next((item for item in project.get("characters") or [] if isinstance(item, dict) and own["who"] in names_of(item)), {})
    unknown, found = kept_past(card, index + 1), {}

    def validate(result: dict[str, Any]) -> None:
        found.clear()
        if str(result.get("lasts", "")).strip() == AT_ONCE:
            if counted := one_by_one(own["deed"])[0]:
                raise ValueError(f"“{counted}”要一个一个来，不是一下就成的：lasts 写“{LASTS}”，排出几步")
            return
        given = [item for item in result["steps"] if isinstance(item, dict)] if isinstance(result.get("steps"), list) else []
        steps = [{"after": _whole(item.get("after")), **as_step(project, item)} for item in given]
        if faults := _faults(steps, row, user, page, own, unknown, people, gone_through(project, index, plan)):
            raise ValueError("；".join(faults[:5]))
        found.update(**own, before=str(result.get("before", "") or "").strip()[:80], steps=steps)
        if told := {name: people[name] for name in _called(steps, people) if people[name]}:
            found["people"] = told

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": UNDERWAY_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.6, max_tokens=1800, timeout_seconds=240, workload="planning",
            schema=UNDERWAY_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception as exc:  # noqa: BLE001 - the scene can be written from its exchange alone
        return {**plan, "warnings": [*(plan.get("warnings") or []), f"争的时候{own['who']}在做的事没有排出步子，照计划写：{str(exc)[:120]}"]}
    if not found:
        return plan
    return {**plan, "rounds": [{**item, "underway": found} if item is row else item for item in plan["rounds"]]}


def underway_note(row: dict[str, Any]) -> str:
    """For the writer of the scene: the steps, each at its place among the moves."""
    own = row.get("underway") if isinstance(row.get("underway"), dict) else {}
    if not own.get("steps"):
        return ""
    last = len(row["moves"]) + 1

    def place(after: int) -> str:
        return "头一手以前" if after <= 0 else f"{row['blocks']}停手以后" if after >= last else f"第 {after} 手以后"

    steps = "\n".join(
        f"- {place(step['after'])}：{step['does']}" + (f"；{step['back']}" if step.get("back") else "") for step in own["steps"]
    )
    return (
        f"争的时候，还有一件事从头到尾在做：{own['who']}{own['deed']}。它没有停在旁边等，照下面插在各手中间写。"
        "每一步是看得见的一小段，有人做，有人应，不并成一句“一个一个做完了”带过去：\n"
        f"{steps}\n"
        + ("".join(f"{name}，读者听过：{said}\n" for name, said in (own.get("people") or {}).items()))
        + (f"这件事前文做过一回（{own['before']}），那一回的话和动作不再来一遍。\n" if own.get("before") else "")
    )


def own_steps(row: dict[str, Any], names: list[str]) -> list[str]:
    """What one of ``names`` does step by step, when the thing that goes on is his."""
    own = row.get("underway") if isinstance(row.get("underway"), dict) else {}
    return [str(step["does"]) for step in own.get("steps") or []] if own.get("who") in names else []
