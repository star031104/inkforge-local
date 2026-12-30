"""What the reader should be reminded of: premise, danger, deadline.

A long book drifts into its current errand, and ten chapters can pass without
a word about who the hero really is or what is coming.  The story bible names
a few anchors with the words that mark them on the page.  An anchor that has
been quiet for a while is handed to the planner and the writer as something to
bring back in a line or two.  An offer alone is not taken: in forty-three
chapters of three drafts it was left out thirty times, nine times in a row for
the danger the whole book runs towards.  So the one that has been away longest
becomes a task of the chapter, one at a time.

What the lead carries with him from before the first page is more than that.
The man who once reported twenty minutes too late was, in five drafts of ten
and more chapters, thought of in a single one, and after it he was anybody.
So his own past becomes a task of the chapter once it has been away too long.

And where he lives on in the life of somebody else, what he used to be is why
the book was opened.  He measured the water with a stick of incense for six
chapters, and not once did he think of the gauge he had read for fourteen
years: that comes back sooner than the rest.

Neither of the two comes back as the sentence on his card once the reader has
had that.  The chapter is given one small thing out of his old days that no
chapter has told (``old_days``).
"""
from __future__ import annotations

import re
from collections.abc import Callable
from functools import lru_cache, partial
from typing import Any, NamedTuple

from app.story.cast import cast_names, names_of
from app.story.core_facts import told_in
from app.story.crossing import begins_with_it, crossing
from app.story.fact_slips import SURNAMES
from app.story.lead_names import lead_of, narrated_name, told_by_him
from app.story.matters import FIGURE, matter_states
from app.story.old_days import EVERY_DAY, OLD_MATTER, THIS_TIME, Side, given_in, not_given, side_in

STALE_AFTER = 3
MAX_REMINDERS = 2
# How a matter the anchor speaks of stands today: so many of them, the last touched, and so much of each.
NOW_MATTERS, NOW_CHARS = 2, 80
# 三十六贯 is that debt and no other; 四贯 and 两册 may be anything.
OWN_FIGURE = 3
# An anchor offered in one of the chapters just before makes room for the next.
OFFERED_LATELY = 3
# Away for so long, an anchor is asked for and no longer offered; one no page has mentioned waits for the opening to pass.
ASKED_AFTER = 5
ASKED_FROM = 3
# What the lead was before he woke up as somebody else is asked for after this many chapters without it.
FORMER_LIFE_AFTER = 3
# So many chapters may pass without the lead's own past, and by this one the reader has met it.
# A chapter that was asked for it and told it in words nobody can look for leaves the next ones in peace.
PAST_AFTER = 4
PAST_ASKED = 2
# He who has read of it four times needs it less often than he who has read of it once: every time it stays away for longer.
PAST_LONGER, PAST_LONGEST = 2, 10
# So many of the sentences he has had are shown to whoever writes of it again, and so much of each.
PAST_SHOWN, PAST_SENTENCE = 4, 90
# Before it is due the planner may use it, for a chapter in which he has to decide the very thing he once decided wrongly.
PAST_OFFERED = 2
PAST_BY = 2
PAST_CHARS = 100
# Pairs of characters two sentences in a row must share with it when none of its own words is there.
PAST_SHARED = 5
# The mug on the sill is in no other chapter: so many pairs of characters of it on a page, and it has been told.
SIDE_SHARED = 3
_LONG_AGO = re.compile(r"[一二两三四五六七八九十几百0-9]+多?(?:年|个月)(?:以?前|之前)|当年|那年|早年|小时候|少年时|曾经|从前|上辈子|前世")
_OWN_WORDS = re.compile(
    r"[零一二两三四五六七八九十百千半几0-9]+多?(?:年前|个月前|分钟|小时|秒)" + rf"|[老小阿][{''.join(sorted(SURNAMES))}]"
)
_SENTENCES = re.compile(r"[^。！？!?\n]+")
# 一个多时辰（十一刻）: said again for whoever reckons with it, and on no page.
_GLOSS = re.compile(r"[（(]([^（）()]*)[）)]")


def without_gloss(text: str) -> str:
    return _GLOSS.sub("", text)


def glosses(text: str) -> list[str]:
    return _GLOSS.findall(text)


def reader_anchors(project: dict[str, Any], names: set[str]) -> list[dict[str, Any]]:
    """The anchors with the words that show them on a page; one that another says as well is left out.

    A word with a gloss in brackets was looked for in vain for a whole book:
    the danger was offered in every chapter as never told, and the only
    chapter that could have woken the lead's own trade was asked for it.
    """
    rows = []
    for anchor in project.get("planning", {}).get("master", {}).get("reader_anchors", []):
        # A name on stage in every chapter says nothing about the anchor.
        words = [word for word in dict.fromkeys(without_gloss(str(word)).strip() for word in anchor["words"]) if word and word not in names]
        if words:
            rows.append({"text": anchor["text"], "words": words})
    return [
        row for place, row in enumerate(rows)
        if not any(
            set(row["words"]) < set(other["words"]) or (number < place and set(row["words"]) == set(other["words"]))
            for number, other in enumerate(rows)
        )
    ]


def _matters_of(project: dict[str, Any], index: int, words: list[str]) -> list[dict[str, Any]]:
    """The matters of the chapters before ``index + 1`` that speak of an anchor, the last touched at the end."""
    memory = project.get("memory") if isinstance(project.get("memory"), dict) else {}
    found = [
        state for state in matter_states(memory, index + 1).values()
        if str(state.get("progress", "") or "").strip() and any(word in str(state.get("what", "") or "") for word in words)
    ]
    return sorted(found, key=lambda state: int(state.get("chapter_number") or 0))


def anchor_today(project: dict[str, Any], index: int, anchor: dict[str, Any]) -> dict[str, Any]:
    """The anchor as it stands before chapter ``index + 1``: ``now`` says what has become of it, ``words`` how it is spoken of since.

    An anchor is the author's sentence from before the first page.  四十贯, due
    on the last of the sixth month, had been settled as 三十六贯 in chapter
    nine; chapter seventeen was asked for it in the old words, the collector
    named the old sum, and the judge let it pass because the contract did.
    """
    matters = _matters_of(project, index, anchor["words"])
    figures = [
        figure for state in matters for figure in FIGURE.findall(str(state["progress"])) if len(figure) >= OWN_FIGURE
    ]
    now = "；".join(
        f"第{state['chapter_number']}章，{str(state['progress']).strip(' 。；')[:NOW_CHARS]}" for state in matters[-NOW_MATTERS:]
    )
    return {**anchor, "words": list(dict.fromkeys([*anchor["words"], *figures])), "now": now}


def _stands(item: dict[str, Any]) -> str:
    return f"；如今是这样，和前面那句对不上的以这个为准：{item['now']}" if item.get("now") else ""


def quiet_anchors(project: dict[str, Any], index: int) -> list[dict[str, Any]]:
    """Anchors off the page for ``STALE_AFTER`` chapters before chapter ``index``.

    ``last_chapter`` is 0 for one the prose has never mentioned; those come
    first, then the ones quiet for longest.  What the last chapters were
    offered and did not take stands behind the others.
    """
    if index <= 0:
        return []
    names = cast_names(project)
    chapters = project.get("chapters", [])[:index]
    offered = [
        str(text) for chapter in chapters[-OFFERED_LATELY:] if isinstance(chapter.get("plan"), dict)
        for text in chapter["plan"].get("reminders") or []
    ]
    quiet = []
    for anchor in reader_anchors(project, names):
        anchor = anchor_today(project, index, anchor)
        last = max(
            (number for number, chapter in enumerate(chapters, start=1)
             if any(word in str(chapter.get("content", "")) for word in anchor["words"]) or _given(chapter, anchor)),
            default=0,
        )
        if last == 0 or index - last >= STALE_AFTER:
            quiet.append({**anchor, "last_chapter": last})
    return sorted(quiet, key=lambda item: (sum(text.startswith(item["text"]) for text in offered), item["last_chapter"]))


def speaks_of(recall: Any, anchor: dict[str, Any]) -> bool:
    """Whether the reminder in a plan is this anchor: it begins with it, or names it behind the small thing it asks for."""
    text = str(recall or "")
    return text.startswith(anchor["text"]) or THIS_TIME in text and anchor["text"] in text


def _given(chapter: dict[str, Any], anchor: dict[str, Any]) -> bool:
    """Whether a chapter brought it back as one of the small things, which have none of its words."""
    return given_in(chapter, "recall") and speaks_of(chapter["plan"]["recall"], anchor)


def _asked(project: dict[str, Any], index: int, key: str, chapters: int) -> str:
    """The tasks of one kind the plans of the last chapters carried."""
    plans = [chapter.get("plan") for chapter in project.get("chapters", [])[max(0, index - chapters):index]]
    return "\n".join(text for plan in plans if isinstance(plan, dict) and (text := str(plan.get(key, "") or "").strip()))


def _planned_rows(project: dict[str, Any], first: int, last: int) -> list[dict[str, Any]]:
    """Beats and routes of the chapters ``first`` to ``last``."""
    return [
        row for volume in project.get("planning", {}).get("volumes", []) if isinstance(volume, dict)
        for key in ("beats", "chapters") for row in volume.get(key) or []
        if isinstance(row, dict) and first <= int(row.get("number", 0) or 0) <= last
    ]


def _coming(project: dict[str, Any], index: int) -> str:
    """What the next chapters are planned to tell."""
    return "。".join(
        str(value) for row in _planned_rows(project, index + 2, index + 1 + ASKED_AFTER)
        for key in ("event", "reader_learns", "goal", "turning_point", "ending_hook", "must_keep", "duties") if (value := row.get(key))
    )


def former_life(project: dict[str, Any]) -> str:
    """What the lead's card says of him from before he woke up in the life of somebody else; ``""`` when he did not."""
    crossed, lead = crossing(project), lead_of(project)
    return "。".join(
        sentence for field in ("role", "origin", "description") for sentence in _SENTENCES.findall(str(lead.get(field, "") or ""))
        if crossed["name"] not in sentence
    ) if crossed else ""


def his_own_eyes(project: dict[str, Any]) -> str:
    """A word to the writer of a lead who comes from another life: it is he who looks at things here; ``""`` for anybody else."""
    crossed, life = crossing(project), former_life(project)
    if not crossed or not life or str((project.get("narrative") or {}).get("pov", "")) == "omniscient":
        return ""
    return (
        f"{crossed['lead']}骨子里还是从前那个人（{life[:PAST_CHARS]}），不是{crossed['name']}：看东西、算账、打比方、着急的时候，先冒出来的是从前那一套，"
        "说出口以前才换成这里的话。这一章他的心里话，至少有一处只有他这样的人才会这么想：拿从前见惯的什么一比，看出这里哪里不同；"
        "或者照从前想当然，马上碰了壁。每一章换一样，要具体；不报从前的年头和职务，也不借机讲他的旧事。"
    )


def _today(project: dict[str, Any], index: int) -> str:
    """What chapter ``index + 1`` is about, as far as the route and the beat say."""
    chapters = project.get("chapters", [])
    route = chapters[index].get("route") if index < len(chapters) else None
    return "。".join(str(value) for row in [route, *_planned_rows(project, index + 1, index + 1)] if isinstance(row, dict) for value in row.values())


def another_side(project: dict[str, Any], index: int, of: str) -> Side | None:
    """The next small thing of his old days for chapter ``index + 1``: of those no chapter was given, the one nearest to it."""
    today = _pairs(_today(project, index))
    return max(
        not_given(project, index, lead_of(project), of), key=lambda side: len(_pairs(side.when + side.what) & today), default=None,
    )


def anchor_due(project: dict[str, Any], index: int, planned: str = "") -> dict[str, Any] | None:
    """The anchor chapter ``index + 1`` has to bring back: what the lead used to be, else the one that has been away longest.

    ``planned`` is what the chapter does anyway: an anchor that stands in it
    comes back by itself.  So does the lead's own past, which has its own
    rule, and one the next chapters are about to tell for the first time.
    ``side`` is what comes back of the lead's old days, once the reader knows of them.
    """
    past, former = lead_past(project) or {"words": []}, former_life(project)

    def waits(item: dict[str, Any]) -> int:
        return FORMER_LIFE_AFTER if any(word in former for word in item["words"]) else ASKED_AFTER

    def wanted(item: dict[str, Any]) -> bool:
        words, last = item["words"], item["last_chapter"]
        asked = _asked(project, index, "recall", waits(item))
        if item["text"] in asked or any(word in planned for word in words) or set(words) & set(past["words"]):
            return False
        if last:
            return index - last >= waits(item)
        return (
            index >= ASKED_FROM and told_in(project, {"line": item["text"]}) <= index + 1
            and not any(word in _coming(project, index) for word in words)
        )

    due = min(filter(wanted, quiet_anchors(project, index)), key=lambda item: (waits(item), item["last_chapter"]), default=None)
    if due and due["last_chapter"] and waits(due) == FORMER_LIFE_AFTER and (side := another_side(project, index, EVERY_DAY)):
        return {**due, "side": side}
    return due


def _away(item: dict[str, Any]) -> str:
    return f"第{item['last_chapter']}章以后没再提" if item["last_chapter"] else "正文还没写到过"


def anchor_task(item: dict[str, Any] | None) -> str:
    """The same as a task of the chapter's contract."""
    if item and item.get("side"):
        return (
            f"他想起从前的日子，{item['side'].told}。写成连着的三五句：眼前的什么让他想起来，那时候是什么光景，他心里是什么滋味，今天又怎么看；想完了就回到眼前的事"
            f"（{item['text']}：这一句读者早知道了，{_away(item)}，这回也不再说）"
        )
    return (
        f"{item['text']}（{_away(item)}；让他想到、说到或者碰上，一两句，要正好碍着或帮上眼前这件事，不讲来历；"
        f"照它今天的样子写，已经了结的就写它留下了什么{_stands(item)}）" if item else ""
    )


def reminders(project: dict[str, Any], index: int, asked: dict[str, Any] | None = None) -> list[str]:
    left = [item for item in quiet_anchors(project, index) if not asked or item["text"] != asked["text"]]
    return [f"{item['text']}（{_stands(item).strip('；')}）" if item.get("now") else item["text"] for item in left[:MAX_REMINDERS]]


def render_quiet_anchors(project: dict[str, Any], index: int, asked: dict[str, Any] | None = None) -> str:
    what = "" if not asked else anchor_task(asked) if asked.get("side") else f"{asked['text']}（{_away(asked)}{_stands(asked)}）"
    lines = [f"- 【本章必须碰到，排进其中一场】{what}"] if asked else []
    left = [item for item in quiet_anchors(project, index) if not asked or item["text"] != asked["text"]]
    return "\n".join([*lines, *(f"- {item['text']}（{_away(item)}{_stands(item)}）" for item in left[:MAX_REMINDERS])])


def _pairs(text: str) -> set[str]:
    return {run[place:place + 2] for run in re.findall(r"[\u3400-\u9fff]+", text) for place in range(len(run) - 1)}


def lead_past(project: dict[str, Any]) -> dict[str, Any] | None:
    """What weighs on the lead from before the story: his card's words for it, and those only this matter has."""
    lead = lead_of(project)
    told = next((
        (sentence, field) for field in ("secrets", "origin", "description", "fears")
        for sentence in _SENTENCES.findall(str(lead.get(field, "") or "")) if _LONG_AGO.search(sentence)
    ), None)
    if told is None:
        return None
    text = told[0].strip(" ，；")[:PAST_CHARS]
    others = "\n".join(
        str(item.get(key, "") or "") for item in [*project.get("characters", []), *project.get("lore", [])]
        if isinstance(item, dict) and item is not lead for key in ("description", "secrets", "content", "state")
    )
    words = [word for word in dict.fromkeys(_OWN_WORDS.findall(text)) if word not in others]
    return {"text": text, "words": words}


def touches(content: str, past: dict[str, Any], names: set[str]) -> bool:
    """Whether a chapter comes back to it, by one of its own words or in much the same words."""
    if any(word in content for word in past["words"]):
        return True
    known = {pair for pair in _pairs(past["text"]) if not any(pair in name for name in names)}
    sentences = [_pairs(sentence) for sentence in _SENTENCES.findall(content)]
    return any(
        len(set().union(*sentences[place:place + 2]) & known) >= PAST_SHARED for place in range(len(sentences))
    )


def _past_open(project: dict[str, Any], index: int) -> dict[str, Any] | None:
    """The lead's own past, unless the plot keeps it for later or a chapter just before was asked for it."""
    past = lead_past(project)
    if past is None or told_in(project, {"line": past["text"]}) > index + 1 or past["text"] in _asked(project, index, "past", PAST_ASKED):
        return None
    return past


def _touched(project: dict[str, Any], index: int, past: dict[str, Any]) -> list[int]:
    """The chapters before ``index + 1`` that came back to it."""
    names = cast_names(project)
    return [
        number for number, chapter in enumerate(project.get("chapters", [])[:index], start=1)
        if given_in(chapter, "past") or touches(str(chapter.get("content", "") or ""), past, names)
    ]


# What a plan says happens in its chapter; the rest are facts to go by, things to keep back and notes of its checks.
_HAPPENS = (
    "event", "scene", "gain", "reader_learns", "goal", "conflict", "must_keep", "turning_point", "opening_beat", "key_choice", "scenes",
    "emotional_turn", "ending_hook", "exit_state", "duties",
)


class OldMatter(NamedTuple):
    """What weighs on the lead, as far as the reader has had it: in which chapters, in what words, and how to know it on a page."""

    chapters: list[int]
    said: list[str]
    speaks: Callable[[str], bool]


def _speaks_of_it(words: tuple[str, ...], known: frozenset[str], sentence: str) -> bool:
    return any(word in sentence for word in words) or len(_pairs(sentence) & known) >= PAST_SHARED


@lru_cache(maxsize=1024)
def _said_of_it(content: str, words: tuple[str, ...], known: frozenset[str]) -> tuple[str, ...]:
    """The sentences of a chapter that speak of it; every later chapter asks for them again."""
    return tuple(sentence.strip() for sentence in _SENTENCES.findall(content) if _speaks_of_it(words, known, sentence))


def matter_read(project: dict[str, Any], index: int) -> OldMatter | None:
    """What the reader of chapter ``index + 1`` has read of it already; ``None`` when that is nothing."""
    if (past := lead_past(project)) is None:
        return None
    names, words = cast_names(project), tuple(past["words"])
    known = frozenset(pair for pair in _pairs(past["text"]) if not any(pair in name for name in names))
    rows = [
        (number, sentence) for number, chapter in enumerate(project.get("chapters", [])[:index], start=1)
        for sentence in _said_of_it(str(chapter.get("content", "") or ""), words, known)
    ]
    return OldMatter(list(dict.fromkeys(number for number, _said in rows)), [said for _number, said in rows], partial(_speaks_of_it, words, known)) if rows else None


def _asked_for(project: dict[str, Any], index: int, plan: Any, matter: OldMatter) -> bool:
    """Whether anybody has planned that chapter ``index + 1`` comes back to it: what is only to be kept from the reader plans nothing."""
    plan, chapters = plan if isinstance(plan, dict) else {}, project.get("chapters", [])
    route = chapters[index].get("route") if index < len(chapters) else None
    told = "。".join(
        str(row[key]) for row in (plan, route, *_planned_rows(project, index + 1, index + 1)) if isinstance(row, dict)
        for key in _HAPPENS if row.get(key)
    )
    return bool(plan.get("past")) or any(map(matter.speaks, _SENTENCES.findall(told)))


def out_of_place(project: dict[str, Any], index: int, plan: Any) -> OldMatter | None:
    """What the reader has had of it, for a chapter that has no use for it.

    A man who has stopped for a moment thinks of the one thing his card says of him: in five chapters of thirty he did, in
    two of them because somebody had asked for it.
    """
    matter = matter_read(project, index)
    return None if matter is None or _asked_for(project, index, plan, matter) else matter


def old_matter_note(project: dict[str, Any], index: int, plan: Any) -> str:
    """For whoever writes chapter ``index + 1``: how the reader has it already, and what becomes of it here."""
    if (matter := matter_read(project, index)) is None:
        return ""
    if isinstance(plan, dict) and plan.get("past"):
        rule = "这一章要写到它，换一面写：那一天还有什么没有说过，他今天又怎么看。数目和名字点一个就够，下面的句子一句也不重样。"
    elif _asked_for(project, index, plan, matter):
        rule = "这一章的计划提到它：点到就够，来龙去脉不再讲一遍；要是说给人听，说出来的里面要有一样读者还没有听过的，下面的句子不照搬。"
    else:
        rule = "这一章没有安排他想起它：不写，也不拿它来解释他为什么停一停、为什么再核一遍。"
    said = [text if len(text) <= PAST_SENTENCE else f"{text[:PAST_SENTENCE]}……" for text in dict.fromkeys(matter.said[-PAST_SHOWN:])]
    # Without the numbers of the chapters: whoever is told them puts them on the page.
    return f"{rule}\n前面有 {len(matter.chapters)} 章写过它，读者读到的是：\n" + "\n".join(f"- {text}" for text in said)


def shows_side(project: dict[str, Any], index: int, side: Side) -> Callable[[str], bool]:
    """Whether a page of chapter ``index + 1`` has told one of the small things: by the words no page before it had."""
    before = _pairs("\n".join(str(chapter.get("content", "") or "") for chapter in project.get("chapters", [])[:index]))
    own = _pairs(side.what) - before or _pairs(side.what)
    return lambda text: len(own & _pairs(text)) >= min(SIDE_SHARED, len(own))


def side_given(project: dict[str, Any], task: Any) -> Side | None:
    """The small thing out of the lead's old days that a task of the chapter's plan names."""
    return side_in(lead_of(project), task)


def sides_given(project: dict[str, Any], chapter: dict[str, Any]) -> list[str]:
    """What the lead remembers in this chapter: no editor strikes it out for having nothing to do with the matter in hand."""
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    return [side.what for key in ("past", "recall") if (side := side_given(project, plan.get(key)))]


def past_due(project: dict[str, Any], index: int) -> dict[str, Any] | None:
    """``{"text", "chapters"}`` when the lead's own past has been away too long before chapter ``index + 1``.

    What the plot keeps from the reader until a later chapter is never due.
    Once he has read of it, ``side`` is what the chapter tells of it.
    """
    past = _past_open(project, index)
    if past is None:
        return None
    before = _touched(project, index, past)
    last = before[-1] if before else 0
    away = index - last if last else 0
    waited = away >= min(PAST_AFTER + PAST_LONGER * (len(before) - 1), PAST_LONGEST) if last else index >= PAST_BY
    return {"text": past["text"], "chapters": away, "side": another_side(project, index, OLD_MATTER) if last else None} if waited else None


def _first_shock(project: dict[str, Any]) -> str:
    """Waking up in the life of somebody else is the scene such a book is opened for; two drafts passed it in a clause.

    Where the plan of the first chapter does not speak of it at all, the
    author still does.
    """
    rows = _planned_rows(project, 1, 1)
    told = [str(row.get(key, "") or "") for row in rows for key in ("scene", "event", "goal", "conflict", "turning_point")]
    crossed = begins_with_it(project, told)
    if not crossed:
        return ""
    name = crossed["name"]
    return (
        f"他第一次明白自己成了{name}：先看见、摸到哪里不对，不肯信，拿手边的东西再核一遍，然后才怕；"
        "睁眼以前最后记得的是什么、眼下是什么年月什么地方、还回不回得去，他都要想到，第一个怕的是什么要写出来；"
        "他原来是谁、做什么、从什么样的地方来，也要让读者在这一场里看明白，不能只留半句暗示；"
        f"拿定主意先照{name}活下去，也要看得见是哪一样东西、哪一句话让他拿定的"
    )


def _past_offer(project: dict[str, Any], index: int) -> str:
    """Before it is due: a word for the planner, who alone can see that today is like that day.

    The man who once reported too late had to choose whether to speak too early,
    a whole chapter was about nothing else, and he did not think of it.
    """
    past = _past_open(project, index)
    before = _touched(project, index, past) if past else []
    last = before[-1] if before else 0
    if not last or index - last < PAST_OFFERED + len(before) - 1:
        return ""
    return (
        f"上一次碰到是第 {last} 章：{past['text']}。\n本章要是有一场，他正要在很像的事上拿主意，就让那一次影响这个选择，"
        "把这一下写进那一场的 choice，只在他自己心里，不把上面这一句再说一遍；没有这样的一场就不写。"
    )


def past_note(project: dict[str, Any], index: int) -> str:
    """For the planner of a chapter: what to let the lead run into."""
    if index == 0 and (shock := _first_shock(project)):
        return f"{shock}。\n开头一场就写这件事，写够一整场，不要用一两句交代过去；这一场的 want 是弄清自己在哪里、成了谁。"
    due = past_due(project, index)
    if due is None:
        return _past_offer(project, index)
    away = f"已经 {due['chapters']} 章没有碰到" if due["chapters"] else "正文还没有写到过"
    side = f"\n{due['side'].told}。用这一件；那件事本身读者早知道了，不再说一遍。" if due["side"] else ""
    return (
        f"{away}：{due['text']}。{side}\n本章挑一场，让眼前的处境和那一次有相像的地方，他因此多犹豫一下，或者反而快了一步；"
        "把这一下写进那一场的 choice。路线没有安排他说出来，就只在他自己心里。"
    )


def past_task(project: dict[str, Any], index: int, plan: dict[str, Any]) -> str:
    """The same as a task of the chapter's contract, when the chapter is told by him."""
    due, lead = past_due(project, index), lead_of(project)
    if not told_by_him(project, {"plan": plan}, names_of(lead)):
        return ""
    if index == 0 and (shock := _first_shock(project)):
        return f"{shock}；占住开头一整场，写在他的动作和念头里，不用旁白一两句带过"
    if due is None:
        return ""
    name = narrated_name(project, index) or names_of(lead)[0]
    calls = (
        f"，{due['side'].told}（{due['text']}：这件事本身读者早知道了，不再说一遍）；" if due["side"] else f"（{due['text']}），"
    )
    return (
        f"眼前的事让{name}想起自己的旧事{calls}他因此多犹豫一下，或者反而快一步；"
        "在他心里停上几句：当时怎么回事，他到今天还放不下的是哪一点；本章没有安排他说出来，就不对人说"
    )
