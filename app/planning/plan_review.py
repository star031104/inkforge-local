"""Check a chapter plan before any prose is written.

A weak plan costs a draft, an audit and a rewrite; fixing it costs one short
call.  The checks are deterministic and look for plans that repeat recent
chapters, hold more than the chapter can carry, or leave the character nothing
to decide.  The model is asked again only when a check fires, and it may change
only the staging: the route stays the author's.  Whether the plan contradicts
what already happened is checked separately, in ``plan_facts``.

Asked for the whole staging again and without a moment to think, the model gave
back the very plan it had been shown, nine times out of ten, and the chapter
was written with every gap it had.  Now it thinks first and hands in the lines
that change.  Some of what the checks miss is in the plan in other words, and
no count of common characters can see that: whoever reads it quotes the words,
and a quote that really stands in a scene settles the matter.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable
from copy import deepcopy
from functools import reduce
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.answer_scene import told_beside
from app.planning.conflicts import bare_line
from app.planning.face_to_face import still_to_hand_over
from app.planning.granted import granted_before
from app.planning.long_stay import long_stay, one_visit, stay_message, when_and_where
from app.planning.model import find_planning_for_chapter
from app.planning.price import ASIDE, LEDGER, main_scene, needed_later, price_findings, steps_aside
from app.planning.reader_tasks import FEWEST_QUOTED, THERE, unplaced
from app.planning.route_validation import volume_beat
from app.planning.same_matter import played_before
from app.planning.scenes import MAIN, MAX_SCENES, ORDINARY, PASSING, SCENE_SCHEMA, normalize_scenes, scene_beat, scene_capacity, staged_text
from app.planning.validation import _chinese_bigrams
from app.story.cast import named_in, names_of
from app.story.chapter_contract import HIS_WISH
from app.story.chapter_moves import MOVE_KINDS, about_records, move_kind, overused_means, plan_means
from app.story.clock import clock_times
from app.story.evidence import verify_quote
from app.story.last_meeting import only_business
from app.story.memory import lexical_similarity
from app.story.obstacles import OTHERWISE, by_somebody
from app.story.own_plan import wish_lines, wish_of

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

MAX_THREAD_ACTIONS = 2
SAME_OUTCOME = 0.6
SAME_AS_EARLIER = 0.55
# Two scenes that are to tell the reader the same thing share at least so many pairs of characters; others share nine at most.
SAME_TOLD = 10
LOOKBACK = 6
# What an answer may rewrite: the lines of a scene, all but its day, and the three that speak of the whole chapter.
SCENE_LINES = (
    ("place", "地点"), ("want", "想要"), ("obstacle", "受阻"), ("choice", "选择"), ("outcome", "结果"), ("by", "凭什么知道"),
    ("starts", "谁先动手"), ("cost", "代价"), ("size", "轻重"), ("tells", "让读者弄明白"),
)
CHAPTER_LINES = (("opening_beat", "开场"), ("key_choice", "关键选择"), ("emotional_turn", "态度变化"))
SIZES = (MAIN, ORDINARY, PASSING)
EMPTY, NOTHING = "（空）", ("无", "没有", "（空）", "空")
LONGEST_LINE, FEWEST_CHARS = 160, 2
# What the chapter is to close on and a part of the last outcome are one picture when they share so much, and so many pairs.
SAME_PICTURE, SEEN_AGAIN = 0.5, 3
# What a scene told its reader before stays when it is to tell one thing more.
KEEPS_LESSON = 0.6
# Something is told where somebody wants, does or finds out something, not where the scene is or who begins it.
TOLD_IN = {"want", "obstacle", "choice", "outcome", "tells"}
UNTOLD, TWICE, WORN, GROUNDLESS, PLAYED, OPEN, UNSTAGED = "读者不明白", "讲了两遍", "手段重复", "没有来由", "重演", "没有下文", "没有落到场上"
NOT_GIVEN, ALL_DAY, BESIDE, OUT_OF_SIGHT, GRANTED = "当面没有交", "一待大半天", "谜底说破在小场里", "章末看不见", "准了又拦"
FAREWELL, HELD = "最后一面只谈了公事", "总有人拦"
# Lines that may stay empty: not every scene costs somebody something, teaches the reader something, finds something out or
# has anything in the way.
MAY_BE_EMPTY = {"by", "cost", "tells", "obstacle"}
# Somebody measures, counts, recognises; what comes of it has to come to him from something.
_FINDS_OUT = re.compile(r"[测量数核算查验辨认听看][出得](?!来)|断定|认定|料定|识破|看破|坐实|对得上|对不上")
_ARRANGED = re.compile(r"约|限|说好|定在|改到|等到")
# 水漫过石槛 tells him that it has come, and not that it is six quarters past the hour.
_KEEPS_TIME = re.compile(r"[漏香钟鼓梆锣更晷影刻星月表铃哨]|时辰|日头|太阳|报时")
# 晚一刻就贴条子, 误一次就别来, 否则不抵: a word given for a case that may come.
_GIVEN = re.compile(
    r"(?:(?:再|要是|若是?|如果|倘若|只要|但凡)[^，。；“”]{1,14}，?(?:就|便)|[晚早误差少迟多缺错漏过][^，。；“”]{1,8}(?:就|便)|否则|不然)"
    r"(?P<then>[^，。；“”]{2,18})"
)
_LATER_DAY = re.compile(r"[限等到]|往后|以后|下[次回月]|明[天日]|月底|年底")
TAKEN_UP = 2

# 官历潮时与鼓点为何差十一刻？：advance + 八月初十实测差十刻，记进册子: what the chapter does for a thread stands behind the word.
_FOR_A_THREAD = re.compile(r"[：:]\s*(?:plant|advance|payoff|埋下|推进|回收)\s*[+＋—–\-：:]*\s*(?P<deed>\S.*)$", re.IGNORECASE)
# 旧闸口闸桩边、府衙堂前: one after the other.
_AND_THEN = re.compile(r"[、，,；;/／|]|再到|转到|后到|然后到|→|—+|－")
# With less of its words anywhere in the scenes it is in none of them.
STAGED_SHARE, FEWEST_DEED = 0.4, 6
_TEXT, _NUMBER = {"type": "string"}, {"type": "integer"}
REVIEW_SCHEMA = object_schema(
    {
        "answers": {"type": "array", "items": object_schema({"problem": _NUMBER, "there": _TEXT})},
        "changes": {"type": "array", "items": object_schema({"problem": _NUMBER, "code": _TEXT, "rewrite": _TEXT}, ["code", "rewrite"])},
        "drop": {"type": "array", "items": _NUMBER},
        "thread_actions": {"type": "array", "items": _TEXT},
        "may_defer": {"type": "array", "items": _TEXT},
        "means_kind": _TEXT,
        "scenes": {"type": "array", "items": SCENE_SCHEMA, "maxItems": MAX_SCENES},
    },
    ["changes"],
)

REVIEW_SYSTEM = """你是长篇小说的章节规划编辑。下面的章节计划还没有动笔，检查出了几处问题，每一处前面有编号。一处一处想清楚怎么解决，只改非改不可的那几行，别的一个字也不动，不要把整份计划抄回来。
目标、阻力、转折、章末结果和各项禁令已经定稿，不能改，也不能用新的安排绕开。写了“作者交代”的也一样：谁来、谁先开口、说哪句话、做什么都照它；要改就改它没有说到的那一场，几场它都说到了，这一处就不改。

说“没有哪一场让读者弄明白”的，先看计划里是不是已经换一种说法写明白了：
- 已经写明白的，把写明白它的那半句从场次的某一行里逐字抄进 answers 的 there，这一处就不用改。
- 只沾到一点边，少了是谁、多少、结果怎么样的，不算写明白。挑最合适的一场，改它的 tells：原来写了的留着，把这一件接在后面，数目、日子和谁在场照抄。那一场里没有地方说的，把 choice 或者 outcome 也改半句，让他的一个念头、一句话或一个动作把它带出来；只有他自己知道、对人瞒着的事，只写成他心里想起，不写成说出口的话。
说同一件事讲了两遍的，只在最要紧的一场里讲全，那一场不动；另一场的 tells 去掉这件事，换成他当场的一个动作，让读者自己接上，没有别的要讲就写“无”。
说“没有来由”的，补那一场的 by：写一样他在那个地方看得见、听得见、摸得着的东西，它一变他就知道；或者写谁当场告诉他。只写“量过”“算过”“一看便知”不算。结果里有几时几刻的，两样都写：凭什么知道那件事来了，身边哪一样东西报得出是几刻；报不出，就把结果里的时刻改成他说得出的早晚。
说“没有下文”的，看讲定的那个情况在后面哪一场里来了：在那一场的 outcome 里接上半句，写谁照着做了，或者谁、为了什么放过了。要到这一章以后才会来的，不用改。
说“当面没有交”的，等着的人自己来了，从前为什么没有送到就不作数了：在两个人都在的那一场的 outcome 里接上半句，写东西当场交到他手里，他收在身上哪里。跟前有不该看见的人，就写怎么避开那双眼睛递过去。
说“一待大半天”的，一个人进来、说话、离开本来是一口气的事：照那一条里写的，只改他进来的那一场的 when。
说“准了又拦”的，前一场的结果不退回去：改后一场的 obstacle，从已经准了的地方往下走，换一样还没有办成的来拦。
说“最后一面只谈了公事”的，那一场的 choice 和 outcome 各改半句：公事一句带过；来的那个人把前面写过的、和两个人都有干系的一样东西交到他手里，写明是哪一样，他收在哪里；或者两个人说一句旁人听了只当平常的话，写明说的是从前哪一件事。跟前有外人，没有对外人说过的事不说破。
说“谜底说破在小场里”的，照那一条改两场的 size。那一条说谁来晚了的，只改说破那一场的 obstacle，让他在跟前当面不认；后一场里同一番话不再争，choice 从说破以后往下走。
说“总有人拦”的，留住那一条里说要留的那一场，一个字不动；点到要换的那几场，把 obstacle 里拦人、逼人的那半句拿掉，换成这件事自己带着的难处，或者写“无”。choice 跟着改半句，写他对着这个难处怎么办；原来的 cost 是拦他的人拿走的，也跟着换掉，没有就写“无”。outcome 里真正变了的那件事留着。
说“没有落到场上”的，挑时候、地方合得上的一场，把这件事写进它的 choice 或者 outcome：谁在那里亲手做了什么，于是得到了什么。要量、要数、要查出来的，写他量、数、翻看的那一下，不只写一个得数；原来那一行的内容留着。已经有一场换一种说法做了这件事的，不用改。
说“重演”的，读者刚在前面读过：这一场改成从那时的结果往下走一步，多知道一样、换了条件、换了人、这一回成了或者断了；没有下一步可走，就把它的 size 写成“过场”，outcome 缩成半句，只说它如今怎么样，把“重头戏”给别的场。只是用着同样的东西、办的是另一件事，不用改。
要求换手段时，目标和结果照旧，换的是人物用什么办法得到它：把翻册子、核对换成当面开口、亲手去做、去现场试、求人、冒险、救人；一章里至少一半的场次离开纸面和账目。
场次太多的，把能并的并进别的场：要紧的内容写进留下来的那一场，并掉的场次编号写进 drop，实在装不下的写进 may_defer。伏笔太多的，在 thread_actions 里照抄留下的两条。
改过的每一场仍然要有人想要一样东西、有人选择、有新的结果；不为了改别的毛病，往场里再添一个人来拦。相邻两场的选择和结果不能一样；关键选择要让人物放弃或承担一样具体的东西。starts 写这一场谁先动手，写名字；cost 写他为这个结果付出了什么、被谁拿住了什么；size 写“重头戏”“普通”或“过场”，重头戏一章只有一场。每一场的日子不改；列出了 when 的那一场才能改时候。
只使用计划里已经出现的人物、地点和物品。每一行不超过60字，tells 可以到90字。
means_kind 只在要求换手段时写，从这些里选一个：""" + "、".join(MOVE_KINDS) + """。
scenes 只在计划里一场戏也没有的时候写：两场以上，每场写清什么时候、在哪里、人物想要什么、什么挡住了他、他怎样选择、因此发生了什么。别的时候留空。
只输出 JSON：{"answers":[{"problem":1,"there":"计划里写明白它的原话"}],"changes":[{"problem":2,"code":"3.tells","rewrite":"这一行改好以后的全文"}],"drop":[],"thread_actions":[],"may_defer":[],"means_kind":"","scenes":[]}"""


def _earlier_texts(project: dict[str, Any], index: int) -> list[tuple[int, str]]:
    rows = []
    chapters = project.get("chapters", [])
    for number in range(max(0, index - LOOKBACK), index):
        chapter = chapters[number]
        plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
        text = f"{plan.get('goal', '')} {plan.get('turning_point', '')}".strip()
        if text and str(chapter.get("content", "")).strip():
            rows.append((number + 1, text))
    return rows


def _drifts_to_paper(project: dict[str, Any], index: int, scenes: list[dict[str, str]]) -> str:
    """The chapter's dated event when it happens on site but most scenes stay with documents."""
    event = str(volume_beat(find_planning_for_chapter(project, index)[0] or {}, index + 1).get("event", "") or "").strip()
    if not event or about_records(event, 1):
        return ""
    paper = [str(number) for number, scene in enumerate(scenes, start=1) if about_records(staged_text(scene))]
    if len(paper) * 2 <= len(scenes):
        return ""
    return (
        f"这一章安排的是“{event[:80]}”，第 {'、'.join(paper)} 场却都围着簿册、抄件、账目转；"
        "把这件事放回现场，由人物当场去做，纸面的东西最多留一场"
    )


def _told_twice(scenes: list[dict[str, str]]) -> str:
    """The two scenes that are both to tell the reader the same thing."""
    told = [_chinese_bigrams(scene.get("tells", "")) for scene in scenes]
    for later in range(1, len(scenes)):
        for earlier in range(later):
            if len(told[earlier] & told[later]) >= SAME_TOLD:
                return (
                    f"第 {earlier + 1} 场和第 {later + 1} 场要把同一件事讲给读者两遍（“{scenes[later]['tells'][:60]}”）；"
                    "只在一场里讲全，另一场只留他当场的一个动作或者半句话"
                )
    return ""


def _held_again(plan: dict[str, Any], scenes: list[dict[str, str]]) -> str:
    """The scenes besides the one that matters in which somebody stands in his way as well.

    One had the wind blow the incense out, and a guard on the doorstep; the next a child fall on the dark stairs, and two
    guards.  He is stopped, he squeezes past: eight chapters of it, and a reader said they were one chapter eight times.
    """
    if not any(scene["size"] for scene in scenes):
        return ""  # a plan from before the sizes, or the author's own
    held = [number for number, scene in enumerate(scenes, start=1) if by_somebody(scene["obstacle"])]
    main, line = main_scene(scenes, plan), str(plan.get("conflict", "") or "")
    kept = main if main in held else 0
    if not kept and by_somebody(line):
        words = _chinese_bigrams(line)
        kept = max(held, key=lambda number: (len(words & _chinese_bigrams(scenes[number - 1]["obstacle"])), number), default=0)
    spare = [number for number in held if number != kept]
    if not spare:
        return ""
    quoted = "、".join(f"第 {number} 场（“{scenes[number - 1]['obstacle'][:40]}”）" for number in spare)
    stays = f"留第 {kept} 场，" if kept else f"路线写的难处是“{line[:60]}”，没有写有人拦；" if line else ""
    return f"{stays}{quoted}又是有人拦着、逼着他，换掉：{OTHERWISE}，挑这件事自己带着的一种；没有难处就写“无”，让两个人好好说上一回话，或者一起把一件事做成"


def _groundless(scene: dict[str, str], number: int, names: Iterable[str]) -> str:
    """What is missing where a scene finds something out, or names the hour it came, and does not say by what anybody there knows."""
    parts, ground = re.split(r"[；。]", scene["outcome"]), scene.get("by", "")
    seen = reduce(lambda text, name: text.replace(name, ""), names, ground)  # 钟四娘 is no clock
    timed = [part for part in parts if any(time.exact for time, _start, _end in clock_times(part)) and not _ARRANGED.search(part)]
    if ground and timed and not _KEEPS_TIME.search(seen):
        return f"第 {number} 场的结果写着“{timed[0][:60]}”，{number}.by 只说得出它来了（“{ground[:40]}”），说不出是几刻"
    found = next((part for part in parts if part in timed or _FINDS_OUT.search(part)), "") if not ground else ""
    return f"第 {number} 场的结果是“{found[:60]}”，{number}.by 却空着：他在那个地方凭哪一样知道的，没有写" if found else ""


def _left_open(scenes: list[dict[str, str]]) -> str:
    """A word given in one scene for a case that a later one may bring, and no later scene speaks of it again."""
    for number, scene in enumerate(scenes[:-1], start=1):
        behind = _chinese_bigrams("。".join(f"{staged_text(later)}。{later.get('cost', '')}" for later in scenes[number:]))
        for part in re.split(r"[；。]", f"{scene['outcome']}。{scene.get('cost', '')}"):
            given = _GIVEN.search(part) if not _LATER_DAY.search(part) else None
            if given and len(_chinese_bigrams(given["then"]) & behind) < TAKEN_UP:
                return f"第 {number} 场讲定了“{part.strip()[:60]}”，后面哪一场也没有写那个情况来了没有、谁照着做了"
    return ""


def _unstaged(plan: dict[str, Any], scenes: list[dict[str, str]]) -> str:
    """What the chapter is to do for a thread and does in none of its scenes, nor in the lines it ends on.

    八月初十实测差十刻，记进册子 stood among the threads alone.  In the chapter two sticks of incense were taken out to
    measure the tide and put back unlit, and then the figure was in the book.  What she says as she leaves is the end of
    the chapter: asked for in a scene as well, it was put into the one before, and she said it twice.
    """
    ending = str(plan.get("ending_hook", "") or "")
    staged = _chinese_bigrams("。".join([*(f"{scene_beat(scene)}。{scene.get('cost', '')}" for scene in scenes), ending]))
    for action in map(str, plan.get("thread_actions") or []):
        deed = _FOR_A_THREAD.search(action)
        words = _chinese_bigrams(deed["deed"]) if deed else set()
        if len(words) >= FEWEST_DEED and len(words & staged) < STAGED_SHARE * len(words):
            return f"这一章要办的“{deed['deed'].strip()[:80]}”，没有哪一场写谁在哪里把它做出来，照这样写，正文里只会剩一句交代"
    return ""


def _out_of_sight(plan: dict[str, Any], scenes: list[dict[str, str]]) -> str:
    """The picture the chapter is to close on stands at a place he has left by then.

    印留在闸桩石上，没人收 was to be the end, and the last scene had him led off to the yamen.  The writer had him look back and see
    the seal across half the town; the critic took that out, for nobody can; and the chapter ended on a look at nothing.
    """
    places = [part.strip() for part in _AND_THEN.split(scenes[-1]["place"]) if len(part.strip()) > 1] if scenes else []
    if len(places) < 2:
        return ""
    left, there = (_chinese_bigrams("。".join(part)) for part in (places[:-1], places[-1:]))
    picture = re.split(r"[；。]", str(plan.get("ending_hook", "") or "").rstrip("。；"))[-1].strip()
    seen = _chinese_bigrams(picture)
    if not seen & (left - there) or seen & (there - left):
        return ""
    return (
        f"最后一场先在“{'、'.join(places[:-1])}”，后来到了“{places[-1]}”，章末却停在“{picture[:60]}”：那是前面那个地方，他走开以后看不见了。"
        f"这一场就停在“{places[-2]}”，“{places[-1]}”那边的事写成他看着谁动身去办，或者挪到前面先写"
    )


def picture_last(plan: dict[str, Any], names: Iterable[str]) -> dict[str, Any]:
    """The plan with the outcome of its last scene told so that it ends on what the chapter is to close on.

    韩敬斋印留石上没人收，孟川被押回潮房: a scene is written in the order of its outcome, so after the seal that nobody
    picked up came the walk back, a clerk met on the way, and a door that was opened; the chapter ended on 进去。
    """
    scenes = plan.get("scenes") if isinstance(plan.get("scenes"), list) else []
    if not scenes or not isinstance(scenes[-1], dict):
        return plan
    names = [name for name in names if name]
    called = set().union(*map(_chinese_bigrams, names))
    ending = re.sub(r"[“”「」『』]", "", str(plan.get("ending_hook", "") or "")).strip().rstrip("。；")
    picture = _chinese_bigrams(re.split(r"[；。]", ending)[-1]) - called
    parts = [part.strip() for part in re.split(r"[；。]", str(scenes[-1].get("outcome", "") or "")) if part.strip()]

    def like(text: str) -> float:
        own = _chinese_bigrams(text) - called
        return len(own & picture) / max(1, min(len(own), len(picture))) if len(own & picture) >= SEEN_AGAIN else 0.0

    def seen_in(part: str) -> float:
        return max(map(like, (part, *part.split("，"))))

    if not parts or max(map(seen_in, parts)) < SAME_PICTURE:
        return plan
    place = max(range(len(parts)), key=lambda number: (seen_in(parts[number]), number))
    clauses = parts[place].split("，")
    shown = max(range(len(clauses)), key=lambda number: (like(clauses[number]), number))
    after = clauses[shown + 1:] if like(clauses[shown]) >= SAME_PICTURE else []
    if any(not clause.startswith(tuple(names)) for clause in after):
        # 裴让之把旧簿翻回缺页，指节压在纸茬上: what follows goes on about the same man.
        after = []
    told = [*parts[:place], *parts[place + 1:], *after, "，".join(clauses[:len(clauses) - len(after)])]
    if told == parts:
        return plan
    return {**plan, "scenes": [*scenes[:-1], {**scenes[-1], "outcome": "；".join(told) + "。"}]}


def review_plan(
    project: dict[str, Any], index: int, plan: dict[str, Any], target_words: int
) -> list[dict[str, str]]:
    """Findings as ``{"kind", "message"}``; an empty list means go ahead."""
    findings: list[dict[str, str]] = []

    def add(kind: str, message: str, **about: str) -> None:
        findings.append({"kind": kind, "message": message, **about})

    scenes = normalize_scenes(plan.get("scenes"))
    capacity = scene_capacity(target_words)
    if len(scenes) > capacity:
        add("过满", f"安排了 {len(scenes)} 场戏，约 {target_words} 字最多写好 {capacity} 场")
    if len(plan.get("thread_actions") or []) > MAX_THREAD_ACTIONS:
        add("过满", f"同时处理 {len(plan['thread_actions'])} 条伏笔，本章最多处理 {MAX_THREAD_ACTIONS} 条")
    if not str(plan.get("key_choice", "")).strip():
        add("缺少选择", "没有写明主要人物在本章要做的、需要付出代价的选择")
    for position in range(1, len(scenes)):
        if any(
            lexical_similarity(scenes[position]["outcome"], earlier["outcome"]) >= SAME_OUTCOME
            for earlier in scenes[:position]
        ):
            add("场景重复", f"第 {position + 1} 场的结果和前面的场次几乎一样")
            break
    current = f"{plan.get('goal', '')} {plan.get('turning_point', '')}".strip()
    repeated = [
        number for number, text in _earlier_texts(project, index)
        if current and lexical_similarity(current, text) >= SAME_AS_EARLIER
    ]
    if repeated:
        add("重复前文", f"目标和转折与第 {'、'.join(map(str, repeated))} 章很接近，本章必须写出不同的过程和新的结果")
    if twice := _told_twice(scenes):
        add(TWICE, twice)
    for text in unplaced(project, index, plan) if scenes else []:
        add(UNTOLD, f"没有哪一场让读者弄明白这件事：{text}", task=text)
    names = [name for person in project.get("characters", []) or [] for name in names_of(person)]
    for number, scene in enumerate(scenes, start=1):
        if missing := _groundless(scene, number, names):
            add(GROUNDLESS, missing)
    if again := _held_again(plan, scenes):
        add(HELD, again)
    if left := _left_open(scenes):
        add(OPEN, left)
    for number, scene in enumerate(scenes, start=1):
        held, place, given = granted_before(scene["obstacle"], [earlier["outcome"] for earlier in scenes[: number - 1]], names)
        if held:
            add(GRANTED, f"第 {number} 场受阻于“{held}”，第 {place} 场的结果已经是“{given}”，不能再拿它来拦")
    if cold := only_business(project, index, scenes):
        add(FAREWELL, cold)
    if waiting := still_to_hand_over(project, index, scenes):
        add(NOT_GIVEN, waiting)
    if visit := long_stay(project, scenes):
        add(ALL_DAY, stay_message(scenes, *visit))
    if scenes and (nowhere := _unstaged(plan, scenes)):
        add(UNSTAGED, nowhere)
    if gone := _out_of_sight(plan, scenes):
        add(OUT_OF_SIGHT, gone)
    if beside := told_beside(project, index, scenes):
        add(BESIDE, beside)
    for number, chapter, result in played_before(project, index, scenes):
        add(PLAYED, f"第 {number} 场和第 {chapter} 章的一场几乎是同一件事，那时的结果是“{result[:80]}”，读者刚读过")
    for kind, message in price_findings(project, index, plan, scenes):
        add(kind, message)
    drifted = _drifts_to_paper(project, index, scenes)
    if drifted:
        add("偏离安排", drifted)
    staged = " ".join(scene["choice"] for scene in scenes) or " ".join(plan.get("scene_beats") or [])
    for name in sorted(plan_means(plan, staged) & set(overused_means(project, index))):
        add(WORN, f"最近几章多次靠“{name}”推进，本章的关键场景换一种手段")
    return findings


def _shown(plan: dict[str, Any], scenes: list[dict[str, str]], timed: int = 0) -> str:
    """The staging line by line, each under the code an answer names it by; ``timed`` is the scene whose hour may change."""
    lines = []
    for number, scene in enumerate(scenes, start=1):
        lines.append(f"第{number}场（{scene['when'] or '时候没有写'}）")
        lines += [f"[{number}.when] 时候：{scene['when']}"] if number == timed else []
        lines += [f"[{number}.{key}] {label}：{scene[key] or EMPTY}" for key, label in SCENE_LINES]
    lines += [f"[{key}] {label}：{str(plan.get(key, '') or '').strip() or EMPTY}" for key, label in CHAPTER_LINES]
    lines += [f"处理的伏笔：{item}" for item in plan.get("thread_actions") or []]
    lines += [f"可以留到后面：{item}" for item in plan.get("may_defer") or []]
    return "\n".join(lines if scenes else ["（一场戏也没有写）", *lines])


def _people(project: dict[str, Any], text: str) -> set[str]:
    return {names_of(person)[0] for person in project.get("characters", []) or [] if names_of(person) and named_in(person, text)}


def _covered(scenes: list[dict[str, str]], findings: list[dict[str, str]], answers: Any) -> dict[str, str]:
    """``{what the reader has to understand: the words of the plan that say it}``, for quotes that really stand in a scene."""
    staged, found = "\n".join(map(scene_beat, scenes)), {}
    for item in answers if isinstance(answers, list) else []:
        number = item.get("problem") if isinstance(item, dict) else None
        task = findings[number - 1].get("task") if isinstance(number, int) and 1 <= number <= len(findings) else None
        quote = verify_quote(staged, str(item.get("there", "") or "").strip(), THERE) if task else {"verified": False}
        if quote["verified"] and len(quote["quote"]) >= FEWEST_QUOTED:
            found[task] = quote["quote"]
    return found


def _edits(
    project: dict[str, Any], plan: dict[str, Any], scenes: list[dict[str, str]], findings: list[dict[str, str]], changes: Any
) -> list[dict[str, str]]:
    """The usable rewrites, as ``{"code", "label", "before", "after"}``; nobody new comes in with one."""
    lines = {
        **{f"{number}.{key}": (f"第{number}场{label}", scene[key]) for number, scene in enumerate(scenes, start=1) for key, label in SCENE_LINES},
        **{key: (label, str(plan.get(key, "") or "").strip()) for key, label in CHAPTER_LINES},
    }
    _who, first, last = long_stay(project, scenes) or ("", 0, 0)
    if first:
        lines[f"{first}.when"] = (f"第{first}场时候", scenes[first - 1]["when"])
    said, wish = "\n".join([_fixed(plan), _shown(plan, scenes), *(item["message"] for item in findings)]), wish_of({"plan": plan})
    here, taken, begun = _people(project, said), [], set()
    for item in changes if isinstance(changes, list) else []:
        code = str(item.get("code", "") or "").strip().strip("[]") if isinstance(item, dict) else ""
        if code not in lines or any(code == other["code"] for other in taken):
            continue
        (label, before), key, number = lines[code], code.rpartition(".")[2], item.get("problem")
        text = bare_line(item.get("rewrite"), lines[code][0].partition("场")[2] or label)
        if text in NOTHING:
            text = ""
        finding = findings[number - 1] if isinstance(number, int) and 1 <= number <= len(findings) else {}
        if key == "tells" and before and finding.get("kind") != TWICE and (words := _chinese_bigrams(before)):
            if len(words & _chinese_bigrams(text)) < KEEPS_LESSON * len(words):
                text = f"{before.rstrip('。；')}；{text}" if text else before
        if text == before or len(text) > LONGEST_LINE or _people(project, text) - here:
            continue
        if key == "starts" and before and before in wish:
            begun.add((number, code.partition(".")[0]))
            continue
        if key == "when" and not one_visit(scenes, first, last, text):
            continue
        if not text and key not in MAY_BE_EMPTY or text and len(text) < FEWEST_CHARS or key == "size" and text not in SIZES:
            continue
        task = finding.get("task", "") if text and key in TOLD_IN else ""
        stands = finding.get("kind") == ASIDE and key == "choice" and not steps_aside(text)
        taken.append({
            "code": code, "label": label, "before": before, "after": text, **({"problem": number} if finding else {}),
            **({"task": task} if task else {}), **({"stands": True} if stands else {}), **({"until": last} if key == "when" else {}),
        })
    # She was to come and say it to him; he had to ask her for it, so that one scene should begin with him.
    return [edit for edit in taken if (edit.get("problem"), edit["code"].partition(".")[0]) not in begun]


def _new_words(edit: dict[str, str]) -> str:
    """What a rewritten line says that it did not say before."""
    before = _chinese_bigrams(edit["before"])
    fresh = [part for part in re.split(r"[，。；]", edit["after"]) if (words := _chinese_bigrams(part)) and len(words & before) * 2 < len(words)]
    return "，".join(fresh) or edit["after"]


def _restaged(
    plan: dict[str, Any], scenes: list[dict[str, str]], edits: list[dict[str, str]], drop: set[int]
) -> dict[str, Any]:
    """The plan with these lines rewritten and these scenes gone."""
    better, staged = {**plan}, deepcopy(scenes)
    for edit in edits:
        number, _dot, key = edit["code"].rpartition(".")
        if key == "when":
            staged = one_visit(staged, int(number), edit["until"], edit["after"]) or staged
            better["time_location"] = when_and_where(staged, str(plan.get("time_location", "") or ""))
        elif number:
            staged[int(number) - 1][key] = edit["after"]
        else:
            better[key] = edit["after"]
    # Whoever rewrote a line for the sake of something says that it is told there now, whatever words it took.
    if told := {edit["task"]: _new_words(edit) for edit in edits if edit.get("task")}:
        better["told_by"] = {**told, **(plan.get("told_by") or {})}
    if stood := [edit["code"].partition(".")[0] for edit in edits if edit.get("stands")]:
        better["stands"] = int(stood[0])
    staged = [scene for number, scene in enumerate(staged, start=1) if number not in drop]
    return {**better, "scenes": staged, "scene_beats": list(map(scene_beat, staged))} if staged else better


def _fixed(plan: dict[str, Any]) -> str:
    lines = [
        f"{label}：{plan.get(key)}"
        for key, label in (
            ("goal", "目标"), ("conflict", "阻力"), ("turning_point", "转折"), ("ending_hook", "章末结果"),
            ("must_keep", "必须保持"), ("must_avoid", "不能发生"),
        )
        if plan.get(key)
    ]
    return "\n".join([*lines, *(f"{HIS_WISH}：{line}" for line in wish_lines({"plan": plan}))])


async def improve_plan(
    project: dict[str, Any],
    index: int,
    plan: dict[str, Any],
    target_words: int,
    completion: Completion,
) -> dict[str, Any]:
    """Return the plan, restaged once when that leaves fewer findings.

    ``plan["review"]`` records what was found, ``plan["told_by"]`` which words
    of the plan already say what a check could not find in it.  Remaining
    findings are advice and never stop the chapter.
    """
    findings = review_plan(project, index, plan, target_words)
    if not findings:
        return {**plan, "review": {"revised": False, "findings": []}}
    scenes = normalize_scenes(plan.get("scenes"))
    needed = needed_later(project, index) if any(item["kind"] == LEDGER for item in findings) else ""
    timed = (long_stay(project, scenes) or ("", 0))[1]
    user = (
        f"【已定稿，不能改】\n{_fixed(plan)}\n\n【当前场景安排】\n{_shown(plan, scenes, timed)}\n\n"
        + (f"【后面两章要办的事，那里还要用的东西不能在这一章丢掉】\n{needed}\n\n" if needed else "") +
        f"【篇幅】约 {target_words} 字，最多 {scene_capacity(target_words)} 场\n\n【要解决的问题】\n"
        + "\n".join(f"{number}. {item['kind']}：{item['message']}" for number, item in enumerate(findings, start=1))
    )
    try:
        result, _warnings = await completion(
            project.get("settings", {}),
            [{"role": "system", "content": REVIEW_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.3,
            max_tokens=2400,
            timeout_seconds=240,
            workload="planning",
            schema=REVIEW_SCHEMA,
            think=PLAN,
        )
    except Exception as exc:  # noqa: BLE001 - the original plan is still usable
        return {**plan, "review": {"revised": False, "findings": findings, "error": str(exc)[:160]}}
    base, kinds = {**plan}, {item["kind"] for item in findings}
    if not scenes and len(first := normalize_scenes(result.get("scenes"))) >= 2:
        scenes, base["scenes"], base["scene_beats"] = first, first, list(map(scene_beat, first))
    if told := _covered(scenes, findings, result.get("answers")):
        base["told_by"] = {**(plan.get("told_by") or {}), **told}
    if len(known := plan.get("thread_actions") or []) > MAX_THREAD_ACTIONS:
        # It may drop thread work, not invent new work.
        named = result.get("thread_actions") if isinstance(result.get("thread_actions"), list) else []
        base["thread_actions"] = ([item for item in known if item in named] or known)[:MAX_THREAD_ACTIONS]
    if WORN in kinds and move_kind(result.get("means_kind")):
        base["means_kind"] = move_kind(result["means_kind"])
    later = [str(item).strip()[:120] for item in result.get("may_defer") or [] if str(item).strip()] if isinstance(result.get("may_defer"), list) else []
    base["may_defer"] = list(dict.fromkeys([*(plan.get("may_defer") or []), *later]))[:4]

    def left(candidate: dict[str, Any]) -> list[dict[str, str]]:
        return review_plan(project, index, candidate, target_words)

    edits = _edits(project, plan, scenes, findings, result.get("changes"))
    drop = {number for number in result.get("drop") or [] if isinstance(number, int)} if isinstance(result.get("drop"), list) else set()
    drop = drop if len(scenes) - len(drop & set(range(1, len(scenes) + 1))) >= 2 else set()
    best, remaining, kept = base, left(base), []
    whole = _restaged(base, scenes, edits, drop)
    if len(found := left(whole)) < len(remaining):
        best, remaining, kept = whole, found, edits
    else:  # one of them brought a new fault: the others may still help, those for one fault together
        same = [[edit for edit in edits if edit.get("problem") == number] for number in dict.fromkeys(edit.get("problem") for edit in edits) if number]
        for some in [*(group for group in same if len(group) > 1), *([edit] for edit in edits)]:
            if any(edit in kept for edit in some):
                continue
            candidate = _restaged(base, scenes, [*kept, *some], set())
            if len(found := left(candidate)) < len(remaining):
                best, remaining, kept = candidate, found, [*kept, *some]
    if len(remaining) >= len(findings):
        return {**plan, "review": {"revised": False, "findings": findings}}
    changed = any(best.get(key) != plan.get(key) for key in ("scenes", "thread_actions", "means_kind", *(key for key, _label in CHAPTER_LINES)))
    return {**best, "review": {"revised": changed, "findings": remaining, "resolved": len(findings) - len(remaining), "edits": kept}}
