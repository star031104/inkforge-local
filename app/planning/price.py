"""What it costs to get through a scene, and who moves first in it.

Fifteen chapters were read by an editor that only asks whether a chapter is
any good, and it said the same of ten: whoever stood in the way let him pass
after one question, whoever had grown suspicious did nothing about it, and
the lead waited to be asked.  The plan was to blame: 廖三 wants a hand-print,
he gives it, 廖三 leaves.  So a scene of the plan names what was paid for its
outcome and who set it going, one of them gets half the room, and what is
owed from earlier chapters is laid before the planner again.  And in ten of
the next fourteen chapters the lead met whoever stopped him with 不争 or 不辩:
no single one was wrong, and all of them together made a man who never stands
for anything.
"""
from __future__ import annotations

import re
from typing import Any

from app.planning.scenes import MAIN, PASSING, staged_text
from app.planning.validation import _chinese_bigrams
from app.story.cast import names_of
from app.story.lead_names import lead_of, told_by_him
from app.story.obstacles import by_somebody

# Chapters back whose debts can still be called in, and how many of them are shown.
OWED_BACK, OWED_LINES = 3, 6
# This share of a planned price has to stand in the chapter: what was not written is not owed.
WRITTEN = 0.3
FEWEST_CHARS = 4
# 不争, 不辩, 不夺灯绳: whoever is in his way gets it, and he does some small thing of his own beside him.
_STEPS_ASIDE = re.compile(r"不(?:去|再|肯)?(?:争|辩|抢|夺|吵|催|顶撞|回嘴|还嘴|强求|硬闯|硬拦)")
# Good for a careful man once in a while, and not for three of the last five chapters and this one.
ASIDE, ASIDE_BACK, ASIDE_OFTEN = "总在让", 5, 3
_NOTHING = re.compile(r"^(?:无|没有|暂无|不必|[—\-/]+$)")
# Somebody writes it down, or passes it on: it will hurt him one day, and nobody in the scene has lost anything.
# 她记住了 is no entry in anybody's book: that he had told her who he is counted as one, and was to cost him a paper instead.
_WRITTEN_DOWN = re.compile(
    r"记(?:下|进|在|走|了|入|名|成)(?![心情])|登记|笔下|画押|手印|报(?:往|去|给|上|到)|抄目|案卷|纸卷|[入上]册|(?:册|簿|账|纸)页?[上里]"
)
_CLAUSES = re.compile(r"[，,；;。！？\n]+")
# With this much said besides, the writing down is only a part of it.
MORE_THAN_THAT = 7
# Half of what the last chapters cost him was that; four times at least, or it is no habit.
LEDGER, LEDGER_BACK, LEDGER_SHARE, LEDGER_OFTEN = "代价总是记一笔", 5, 0.5, 4
LATER, LATER_CHARS = 2, 120


def price(scene: dict[str, Any]) -> str:
    """What the scene costs him; ``""`` for one that says he got away with nothing lost."""
    text = str(scene.get("cost", "") or "").strip()
    return "" if len(text) < FEWEST_CHARS or _NOTHING.match(text) else text


def only_written_down(line: Any) -> bool:
    """Whether all that happens is that somebody notes it or passes it on."""
    clauses = [part for part in _CLAUSES.split(str(line or "")) if part.strip()]
    noted = [part for part in clauses if _WRITTEN_DOWN.search(part)]
    return bool(noted) and sum(len(part.strip()) for part in clauses if part not in noted) < MORE_THAN_THAT


def _always_noted(project: dict[str, Any], index: int, plan: dict[str, Any], scenes: list[dict[str, str]]) -> str:
    """The main scene, when once more nothing hurts in it but an entry in somebody's book.

    From chapter 15 to 20 nearly every scene cost him that: 差役在纸卷上记下…, 牌号报往塘务厅.  Each was a consequence
    to come, few of them came, and after the third the reader is no longer afraid of a brush.
    """
    number = main_scene(scenes, plan)
    if not number or not _WRITTEN_DOWN.search(price(scenes[number - 1])):
        return ""
    paid = [
        price(scene) for chapter in project["chapters"][max(0, index - LEDGER_BACK):index] if str(chapter.get("content", "") or "").strip()
        for scene in (chapter.get("plan") or {}).get("scenes") or [] if isinstance(scene, dict) and price(scene)
    ]
    noted = sum(bool(_WRITTEN_DOWN.search(line)) for line in paid)
    if noted < max(LEDGER_OFTEN, LEDGER_SHARE * len(paid)):
        return ""
    return (
        f"第 {number} 场是重头戏，代价却是“{price(scenes[number - 1])[:60]}”：有人写他一笔、往上报，疼的日子在后头。前面几章 {len(paid)} 场里有 {noted} 场"
        f"都是这样，读者已经不怕了。{number}.cost 换成当场就少了的一样，而且要他舍不得：他正用着的东西被人扣下了，今天非办不可的事误了，"
        "或者先前给过他的方便当面收了回去。他本来就不要、不做的，不算少了什么。代价从这一场的结果里长出来：只用场上已经有的人和东西，"
        "写明是谁怎么做的，不另外添一桩打人、出事，也不抢这一场最要紧的那一下；结果照旧，outcome 里有半句跟着变的，一起改"
    )


def needed_later(project: dict[str, Any], index: int) -> str:
    """What the next chapters set out to do, so that nobody takes from him today what he needs tomorrow."""
    return "\n".join(
        f"- 第{place}章：{goal[:LATER_CHARS]}"
        for place, chapter in enumerate(project["chapters"][index + 1:index + 1 + LATER], start=index + 2)
        if (goal := str((chapter.get("route") or {}).get("goal", "") or "").strip())
    )


def main_scene(scenes: list[dict[str, str]], plan: dict[str, Any]) -> int:
    """The number of the scene that gets most of the room; 0 when the plan says nothing about sizes.

    With two of them, or none, it is the one the chapter's choice and turn belong to.  What the lead has kept back about
    himself and says there at last (confided.py) is what the chapter is there for, whatever size the plan gives it; not where
    somebody speaks up against a man who stands there, in the scene the plan has marked.  The lead laid his own record
    before that man a scene earlier, and the witness the book had waited for was left without an exchange.  Before all of
    that comes ``answer_scene`` (answer_scene.py), where the chapter is to solve something.
    """
    if not any(scene.get("size") for scene in scenes):
        return 0
    if plan.get("answer_scene") in range(1, len(scenes) + 1):
        return int(plan["answer_scene"])
    marked = [number for number, scene in enumerate(scenes, start=1) if MAIN in scene.get("size", "")]
    told = [row for row in plan.get("confided") or [] if isinstance(row, dict) and row.get("scene") in range(1, len(scenes) + 1)]
    if witness := next((row["scene"] for row in told if row.get("against") and row["scene"] in marked), 0):
        return witness
    if told_there := next((row["scene"] for row in told if row.get("lead") and row.get("own", True)), 0):
        return told_there
    if len(marked) == 1:
        return marked[0]
    turn = _chinese_bigrams(f"{plan.get('key_choice', '')} {plan.get('turning_point', '')}")
    return max(marked or range(1, len(scenes) + 1), key=lambda number: (len(turn & _chinese_bigrams(staged_text(scenes[number - 1]))), number))


def steps_aside(line: Any) -> bool:
    """Whether a planned choice is to let the other one have his way."""
    return bool(_STEPS_ASIDE.search(str(line or "")))


def _always_aside(project: dict[str, Any], index: int, plan: dict[str, Any], scenes: list[dict[str, str]]) -> str:
    """The scenes in which he gives way once more, after most of the last chapters went by like that.

    One of them is enough: ``plan["stands"]`` is the scene that has been rewritten for it.
    """
    again = [number for number, scene in enumerate(scenes, start=1) if steps_aside(scene.get("choice"))]
    before = []
    for number in range(max(0, index - ASIDE_BACK), index):
        chapter = project["chapters"][number]
        earlier = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
        staged = [scene for scene in earlier.get("scenes") or [] if isinstance(scene, dict)]
        if str(chapter.get("content", "") or "").strip() and any(steps_aside(scene.get("choice")) for scene in staged):
            before.append(number + 1)
    if not again or plan.get("stands") or len(before) < ASIDE_OFTEN:
        return ""
    main = main_scene(scenes, plan)
    number = main if main in again else again[0]
    others = f"第 {'、'.join(map(str, again))} 场都是这样，只改这一场。" if len(again) > 1 else ""
    return (
        f"第 {number} 场有人拦他，他又让开了（“{scenes[number - 1]['choice'][:60]}”），第 {'、'.join(map(str, before))} 章都是这样过来的。{others}"
        f"在 {number}.choice 里让他站住：当面回一句、开一个条件、拿手里的一样东西去换，或者明知要担后果也照做；"
        "写那句话、那个动作本身。拿来作保、作换的只能是这一场里已经有的，不把别的账、别的人押进去，"
        "也不许下后面没有人再提的诺；结果照旧，他因此多担的那一样写进 cost"
    )


def price_findings(project: dict[str, Any], index: int, plan: dict[str, Any], scenes: list[dict[str, str]]) -> list[tuple[str, str]]:
    """``(kind, message)`` for a chapter nobody makes difficult, or in which the lead only answers or only gives way."""
    if not any(scene.get("cost") or scene.get("starts") for scene in scenes):
        return []  # a plan from before these fields, or the author's own
    found = []
    # A price was asked of every other scene, whatever it was about, and so every other scene got somebody to exact one.
    held = [number for number, scene in enumerate(scenes, start=1) if by_somebody(scene.get("obstacle"))]
    if held and not any(price(scenes[number - 1]) for number in held):
        found.append(("太顺", (
            f"第 {'、'.join(map(str, held))} 场有人拦着他，写不出他付了什么。挑拦得最硬的那一场，让挡他的人多拦一步再让，"
            "或者干脆没有让；写明换走了什么、落下什么把柄（写进 cost），不动后面各章还要用的东西"
        )))
    if noted := _always_noted(project, index, plan, scenes):
        found.append((LEDGER, noted))
    names = names_of(lead_of(project))
    if not names or not told_by_him(project, {"plan": plan}, names):
        return found
    if not any(name in scene.get("starts", "") for name in names for scene in scenes):
        found.append(("一直在应付", (
            f"没有一场是{names[0]}先动手的：至少改一场，由他去要、去换、去套话、去拦，哪怕没有成（starts 写他的名字）"
        )))
    if aside := _always_aside(project, index, plan, scenes):
        found.append((ASIDE, aside))
    return found


def render_owed(project: dict[str, Any], index: int) -> str:
    """What the last chapters cost him and really wrote down, for somebody to call in."""
    lines = []
    for number in range(max(0, index - OWED_BACK), index):
        chapter = project["chapters"][number]
        plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
        there = _chinese_bigrams(str(chapter.get("content", "") or ""))
        for scene in plan.get("scenes") or []:
            text = price(scene) if isinstance(scene, dict) else ""
            words = _chinese_bigrams(text)
            if words and len(words & there) >= WRITTEN * len(words):
                lines.append(f"- 第{number + 1}章：{text}")
    return "\n".join(lines[-OWED_LINES:])


def scene_weight(scene: dict[str, str], number: int, main: int) -> float:
    """How much room a scene gets next to an ordinary one."""
    if number == main:
        return 1.9
    return 0.6 if PASSING in scene.get("size", "") else 1.0


def price_note(scene: dict[str, str]) -> str:
    """A word to the writer of a scene that costs him something.

    手里就攥住了他一条：潮房书手夜里约人换灯: the plan's own words, read out by
    the narrator, while nobody on the page has taken hold of anything.
    """
    return (
        "这一场的代价要当场付出来：由对方的一个动作或一句话让读者看出来（拿走、说破、开出条件、收回答应过的事），"
        "或者写他手里真的少了那一样。旁白不出来归纳，计划里写代价的那句话不照抄进正文。"
    ) if price(scene) else ""


def main_note(scenes: list[dict[str, str]], plan: dict[str, Any], number: int) -> str:
    """A word to the writer of the chapter's main scene, and of one that is only a passage."""
    if number == main_scene(scenes, plan):
        # Where the exchange has been worked out it is given step by step.
        settled = any(isinstance(row, dict) and row.get("scene") == number for row in plan.get("rounds") or [])
        again = "" if settled else "挡他的人至少再拦一次，每个来回都要变：换一种拦法、加一个条件、露出一点别的打算，同一句话不说第二遍；"
        return f"这是本章的重头戏，篇幅最多。{again}他拿定主意以前，让读者看见他舍不得的是什么。"
    return "这一场是过场，写短：只写清那一件变化，不铺开。" if PASSING in scenes[number - 1].get("size", "") else ""
