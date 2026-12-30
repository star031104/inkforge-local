"""Which scene of a chapter tells the reader what.

Every step of the plot had its scene in the plan; what the reader has to
understand had none.  In twenty plans two thirds of it stood in no scene, and
a chapter written scene by scene showed each scene the same list of tasks,
which each left to another: five first drafts told it only in part, and a man
out of another time was never called one.  So a scene of the plan says what
the reader understands after it, and the plan is asked again about whatever
has no scene.  What its scene leaves out is asked for until it stands on the
page, and in the last scene for good.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from app.planning.awaited import awaited, falls_on
from app.planning.comparisons import closing_words
from app.planning.danger import danger_passage, greatest_danger, tells
from app.planning.planned_days import undated
from app.planning.penalty import comes_down
from app.planning.price import main_scene, scene_weight
from app.planning.scenes import normalize_scenes, scene_beat
from app.planning.standoff import goes_on_meanwhile, is_contested
from app.planning.validation import _chinese_bigrams
from app.story.anchors import anchor_today, lead_past, reader_anchors, shows_side, side_given, speaks_of, touches
from app.story.calendar import days_between, find_dates, names_day, parse_story_dates
from app.story.cast import card_names, cast_names, names_of, on_stage
from app.story.chapter_contract import still_to_learn
from app.story.evidence import verify_quote
from app.story.lead_names import lead_of
from app.story.heard_before import TOLD_BEFORE, takes_it_up
from app.story.his_reason import HALF_SAID, HIS_REASON, most_said, reason_words
from app.story.last_meeting import LAST_MEETING, met
from app.story.long_quiet import LONG_ASKED
from app.story.matters import LEFT_BEHIND, chapter_day
from app.story.unexplained import ASKED, UNEXPLAINED, tells_why

# A clause is on the page when this share of its pairs of characters is; the ones the critics
# found missing had none to a sixth of them, and most of those they found had a third and more.
TOLD = 0.2
# The reader knows it already when so much of every clause stands in two neighbouring paragraphs of an
# earlier chapter: 0.57 and more where it had been told, a third and less everywhere else.
KNOWN = 0.5
# A scene's plan speaks of something when it has this share of it.
SPOKEN_OF = 0.3
# So many of its telling pairs of characters say that a scene takes up what the last chapter broke off on.
AFTERMATH_PAIRS = 3
_QUOTED, _LITTLE = re.compile(r"“([^”]+)”"), re.compile(r"[不了的地得着过我你他她它这那从把被在是有也就再来去上下里外一]")
# Words quoted from the plan: so much of them has to stand there, and so many characters say something.
THERE, FEWEST_QUOTED = 0.9, 6
FEWEST_PAIRS = 4
# What a scene has to make clear besides its own business needs lines of its own.
ROOM_PER_TASK, MOST_ROOM = 0.25, 2.2
# The first scene of somebody who wakes up in the life of another.
WAKING_ROOM = 1.5
# A scene in which the two sides come back at each other needs room for every one of their moves.
ROUNDS_ROOM = 1.5
# What goes step by step, something done all the while or done to somebody at last, comes on top of that, and of what the chapter
# was measured for.
STEPS_ROOM, WITH_THE_STEPS = 0.5, 1.1
# And so does the day the reader has been waiting for, next to the talk that comes before it.
AWAITED_ROOM = 1.5
# Its scene is one more than the chapter was measured for, and what the chapter tells of the days before is only the way there.
WITH_THE_DAY, ON_THE_WAY = 1.2, 0.6
FEWEST_CHARS = 320
# The first word about a day has explained it when it names whose day it is and this share of what happens on it.
EXPLAINED = 0.3
# So many of its characters beside the day it fell on make a sentence one about that errand.
ERRAND = 2
_NUMERALS = "零〇一二两三四五六七八九十百千万"
# 昨夜又量了一道, 第三夜, 断了一夜: a word about the days nobody saw.
_BETWEEN = re.compile(r"[昨前][天日夜晚]|[这那][几两三][天日夜晚]|第[一二三四五六七八九十百零\d]+[天日夜晚]|[夜天日]{2}|连着|照旧|照样|断了|落下")
_BRACKETS = re.compile(r"（[^（）]*）|\([^()]*\)")
# Whoever comes on stage for the first time is made known to the reader, not only named.
INTRODUCED = 3
FIRST_SEEN = "书里头一次写到"
# 崔守拙头一次和孟川碰面，…: somebody who keeps something about the lead to himself.
FIRST_MEETING = "头一次和"
BESIDE, KNOWN_BY = 160, 2
# So often in the narration of one chapter, and he was there.
THERE = 3
_AGE_ONLY = re.compile(r"^[一二三四五六七八九十百\d]+[多来几]?岁")
_PART = re.compile(r"主角|男主|女主|反派|配角|对手|盟友|导师|功能|剧情|线索")
_UNDERCOVER = re.compile(r"幕后|真凶|凶手|内鬼|卧底|奸细|主使|伪装|假扮|冒充|表面|实为|实则|真实身份|暗中|其实")
_SPOKEN = re.compile(r"“[^“”]*”|「[^「」]*」")


@dataclass(frozen=True)
class ReaderTask:
    text: str
    told: Callable[[str], bool]
    near: Callable[[str], float]
    # The plan says it in other words: its scene is shown both.
    reworded: bool = False
    # An old matter that is only to be closed: it has no business in the middle of a quarrel.
    aside: bool = False
    # Something that happens and is not explained to anybody.
    staged: bool = False


def _longest_first(project: dict[str, Any]) -> list[str]:
    return sorted(cast_names(project), key=len, reverse=True)


def _pairs(text: str, names: list[str]) -> set[str]:
    for name in names:
        text = text.replace(name, "|")
    return _chinese_bigrams(text)


def _clauses(part: str, names: list[str]) -> list[set[str]]:
    return [found for clause in _BRACKETS.sub("", part).split("，") if len(found := _pairs(clause, names)) >= FEWEST_PAIRS]


def known_before(project: dict[str, Any], index: int, lesson: Any) -> list[tuple[str, int]]:
    """``(part of the lesson, chapter)`` for whatever an earlier chapter has told its reader already.

    Every route is laid out before the first line is written.  The first
    chapter told of the twenty minutes that cost a man his life; the second
    was still to teach the reader just that, and told it again word for word.

    Every clause has to stand there, a short one as well, and with whoever it
    names.  Of 另半块宇十七牌是废闸闸官半牌，收存人韩敬斋 only the first half was
    looked for, because without the name the second is three letters long: the
    chapter that finds out who has kept it was told that its reader knew.
    """
    names, cards, rows = _longest_first(project), card_names(project), []
    lead = next(iter(names_of(lead_of(project))), "")

    def people(text: str) -> set[str]:
        low = text.casefold()
        return {name for alias, name in cards.items() if alias in low}

    def asked(clause: str) -> tuple[set[str], set[str]]:
        pairs = _pairs(clause, names)
        # The narration calls the lead 他 for pages on end; nobody else is meant when he is not named.
        return pairs if len(pairs) >= FEWEST_PAIRS else {pair for pair in pairs if not _LITTLE.search(pair)}, people(clause) - {lead}

    for part in still_to_learn({"reader_learns": lesson}, None):
        if not _clauses(part, names):
            continue
        clauses = [asked(clause) for clause in _BRACKETS.sub("", part).split("，")]
        for number, chapter in enumerate(project.get("chapters", [])[:index], start=1):
            pages = [line for line in str(chapter.get("content", "") or "").split("\n") if line.strip()]
            beside = [line + after for line, after in zip(pages, [*pages[1:], ""], strict=False)]
            if any(all(who <= people(text) and len(words & _pairs(text, names)) >= KNOWN * len(words) for words, who in clauses) for text in beside):
                rows.append((part, number))
                break
    return rows


def _learned(part: str, names: list[str]) -> ReaderTask | None:
    """One thing from the route's list of what the reader gets to know."""
    def pairs(text: str) -> set[str]:
        return _pairs(text, names)

    clauses = _clauses(part, names)
    if not clauses:
        return None
    whole = set().union(*clauses)

    def told(text: str) -> bool:
        there = pairs(text)
        return all(len(clause & there) >= TOLD * len(clause) for clause in clauses)

    return ReaderTask(part, told, lambda text: len(whole & pairs(text)) / len(whole))


def _named(text: str, there: Callable[[str], bool]) -> ReaderTask:
    return ReaderTask(text, there, lambda beat: float(there(beat)))


def _chore(line: str, what: str, asked: str) -> ReaderTask:
    """Work or a deadline the days since the last chapter have passed over.

    十三日验牌，没验成 is all there is to say of 八月十三当众验宇十七牌定去留, and has one pair of characters in common with it: the
    first scene told it, and the second, where the plate was only mentioned, was asked for it again.  So the day counts, with a
    word of what was to be done on it.
    """
    words, day = _chinese_bigrams(what), next((date for date in parse_story_dates(what) if date.exact), None)
    errand = set(_LITTLE.sub("", undated(what))) - set(_NUMERALS)

    def near(text: str) -> float:
        if day and any(len(errand & set(sentence)) >= ERRAND and names_day(sentence, day) for sentence in re.split(r"[。！？；\n]", text)):
            return 1.0
        return len(words & _chinese_bigrams(text)) / max(1, len(words))

    return ReaderTask(line, lambda text: near(text) >= TOLD and bool(_BETWEEN.search(text) or "已经过了" in asked), near, aside=True)


def _aftermath(line: str, names: list[str]) -> ReaderTask:
    """What the last chapter broke off on: whoever takes it up uses some of its words, and nobody can say which."""
    what, _colon, rest = line.partition("，")[2].partition("：")
    said = _QUOTED.search(rest)
    words = {pair for pair in _pairs(f"{what}。{said[1] if said else ''}", names) if not _LITTLE.search(pair)}
    enough = min(AFTERMATH_PAIRS, max(1, len(words)))

    def near(text: str) -> float:
        return min(1.0, SPOKEN_OF * len(words & _chinese_bigrams(text)) / enough)

    return ReaderTask(line, lambda text: near(text) >= SPOKEN_OF, near, aside=line.startswith(LONG_ASKED))


def _his_reason(project: dict[str, Any], line: str) -> ReaderTask:
    """Why somebody does what he does, in a scene he is in, and close together."""
    who, why, enough = reason_words(project, line)

    def told(text: str) -> bool:
        return most_said(text, why) >= enough

    def near(beat: str) -> float:
        return min(1.0, SPOKEN_OF * most_said(beat, why) / HALF_SAID) if any(name in beat for name in who) else 0.0

    return ReaderTask(line, told, near)


def _owed(project: dict[str, Any], line: str, names: list[str]) -> ReaderTask:
    """What the book owes the reader by now: each kind is known again in its own way."""
    what, _colon, asked = line.partition("：")
    if what.startswith(LAST_MEETING):
        return ReaderTask(line, lambda text: met(line, text) >= 1, lambda beat: met(line, beat), staged=True)
    if what.startswith(HIS_REASON):
        return _his_reason(project, line)
    if what == TOLD_BEFORE:
        return _named(line, partial(takes_it_up, line))
    if what.startswith(UNEXPLAINED):
        return _named(line, partial(tells_why, project, enough=ASKED))
    return _aftermath(line, names) if what.startswith((LEFT_BEHIND, LONG_ASKED)) else _chore(line, what, asked)


def _reworded(task: ReaderTask, quote: str, names: list[str]) -> ReaderTask:
    """A task the plan covers in words of its own: it belongs to the scene that has them, and is told once the page does."""
    words = _pairs(quote, names)

    def share(text: str) -> float:
        return len(words & _pairs(text, names)) / max(1, len(words))

    return ReaderTask(
        task.text, lambda text: task.told(text) or share(text) >= TOLD, lambda beat: max(task.near(beat), share(beat)),
        reworded=True, aside=task.aside, staged=task.staged,
    )


def _names_day(text: Any, day: Any) -> bool:
    return any(date.exact and (date.month, date.day) == (day.month, day.day) for date, _start, _end in find_dates(text))


def _explains(event: str, names: set[str]) -> Callable[[str], bool]:
    people, words = [name for name in names if name in event], _chinese_bigrams(event)
    return lambda text: all(name in text for name in people) and len(words & _chinese_bigrams(text)) >= EXPLAINED * len(words)


def first_told(project: dict[str, Any], index: int, planned: str, lesson: str = "") -> str:
    """The day chapter ``index + 1`` is the first to speak of, and what the reader has to be told about it.

    Everybody in the book knows what 六月三十 is.  A first chapter that closes
    on 六月三十，四十贯，还剩五十七天 and never says who wants the money tells
    its reader nothing.
    """
    written = [str(chapter.get("content", "") or "") for chapter in project.get("chapters", [])[:index]]
    elsewhere, names, today = f"{lesson}\n{danger_passage(project)}", cast_names(project), chapter_day(project, index)
    for item in project.get("planning", {}).get("fixed_dates", []) or []:
        written_as, event = (str(item.get(key, "") or "").strip() for key in ("date", "event")) if isinstance(item, dict) else ("", "")
        day = next((date for date in parse_story_dates(written_as) if date.exact), None) if event else None
        if day is None or not _names_day(planned, day) or _names_day(elsewhere, day):
            continue
        if (days_between(today, written_as) or 0) <= 0 and today:
            continue  # what happens today or happened long ago is told by the chapter itself
        if any(_names_day(text, day) for text in written) or _explains(event, names)("\n".join(written)):
            continue
        return f"{written_as}是什么日子：{event}（书里第一次说到，让读者看明白是谁、为了什么、到那天办不成会怎样）"
    return ""


def _office(person: dict[str, Any]) -> str:
    """What he is to anybody who sees him; nothing when the card gives only his age, his part in the plot or his secret."""
    role = str(person.get("role", "") or "")
    if _UNDERCOVER.search(role):
        return ""
    clauses = (clause.strip() for clause in re.split(r"[，。；,;、]", role))
    return next((
        clause for clause in clauses if 2 <= len(clause) <= 20 and not _AGE_ONLY.match(clause) and not _PART.search(clause)
    ), "")


def met_before(project: dict[str, Any], index: int) -> set[str]:
    """Card names of everybody who has been on stage before chapter ``index + 1``."""
    names = {
        str(name) for item in project.get("memory", {}).get("timeline", []) or []
        if isinstance(item, dict) and int(item.get("chapter_number", 0) or 0) <= index for name in item.get("participants") or []
    }
    told = [_SPOKEN.sub("", str(chapter.get("content", "") or "")) for chapter in project.get("chapters", [])[:index]]
    return {
        own[0] for person in project.get("characters", []) or [] if (own := names_of(person))
        and (names & set(own) or any(sum(text.count(name) for name in own) >= THERE for text in told))
    }


def first_seen(project: dict[str, Any], index: int, plan: dict[str, Any]) -> list[str]:
    """One line for everybody with a card who comes on stage for the first time in chapter ``index + 1``.

    孟川抬头看了一眼，是廖三: the reader is given a name and has to guess who
    the man is, and the lead, who has never seen him, knows it too.
    """
    lead, met = lead_of(project), met_before(project, index)
    stage = on_stage(project, {"plan": plan}) - met - {names_of(lead)[0] if lead else ""}
    text = "\n".join(scene_beat(scene) for scene in normalize_scenes(plan.get("scenes")))
    people = [person for person in project.get("characters", []) or [] if (names_of(person) or [""])[0] in stage]
    people.sort(key=lambda person: min((place for name in names_of(person) if (place := text.find(name)) >= 0), default=len(text)))
    return [
        f"{FIRST_SEEN}{person['name']}：读者要当场看明白他是谁" + (f"（{office}）" if (office := _office(person)) else "")
        + f"、和眼前的事有什么关系；{(names_of(lead) or ['主角'])[0]}不认得他的话，先写看见的样子，等旁人叫他、提到他，才用名字；没有人问，他不会自己报姓名、报来历"
        for person in people[:INTRODUCED]
    ]


def _introduction(line: str, person: dict[str, Any], places: str) -> ReaderTask:
    """He is known once a word of what he is, or of what he looks like, stands near his name.

    望潮台 in the plan's own places says nothing about the man who keeps it.
    """
    names = names_of(person)
    about = "，".join(str(person.get(key, "") or "")[:80] for key in ("role", "description", "appearance"))
    for name in names:
        about = about.replace(name, "|")
    words = _chinese_bigrams(about) - _chinese_bigrams(places)

    def told(text: str) -> bool:
        return any(
            len(words & _chinese_bigrams(text[max(0, found.start() - BESIDE) : found.end() + BESIDE])) >= KNOWN_BY
            for name in names for found in re.finditer(re.escape(name), text)
        )

    return ReaderTask(line, told, lambda beat: float(any(name in beat for name in names)))


def reader_tasks(project: dict[str, Any], index: int, chapter: dict[str, Any]) -> list[ReaderTask]:
    """What chapter ``index + 1`` has to make its reader understand, thing by thing."""
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    route = chapter.get("route") if isinstance(chapter.get("route"), dict) else {}
    names, longest_first = cast_names(project), _longest_first(project)
    tasks = [task for part in still_to_learn(route, plan) if (task := _learned(part, longest_first))]
    if plan.get("danger") and (known := greatest_danger(project))[0]:
        _line, clause, direction = known
        day = closing_words(project)
        tasks.append(ReaderTask(
            f"{danger_passage(project).rstrip('。；')}（差多少、那天谁会在那里，都说清）",
            lambda text: tells(text, clause, direction, day),
            lambda beat: float(tells(beat, clause, direction)),
        ))
    past = lead_past(project)
    if index and plan.get("past") and past:
        side = side_given(project, plan["past"])
        tasks.append(_named(
            f"他想起自己的旧事：{side.what if side else past['text']}（在他心里连着停上几句：眼前的什么让他想起来，他到今天还放不下的是哪一点；因此多犹豫一下，或者反而快一步）",
            shows_side(project, index, side) if side else lambda text: touches(text, past, names),
        ))
    if explain := str(plan.get("explain", "") or ""):
        event = explain.partition("：")[2].partition("（")[0]
        tasks.append(_named(explain, _explains(event, names)))
    for line in plan.get("introduce") or []:
        name = str(line).removeprefix(FIRST_SEEN).partition("：")[0]
        if person := next((item for item in project.get("characters", []) or [] if name and item.get("name") == name), None):
            tasks.append(_introduction(str(line), person, "".join(scene["place"] for scene in normalize_scenes(plan.get("scenes")))))
    tasks += [_owed(project, str(line), longest_first) for line in plan.get("owed") or []]
    if anchor := _recalled(project, index, plan):
        tasks.append(_named(
            recall_line(anchor), shows_side(project, index, anchor["side"]) if anchor.get("side")
            else lambda text, words=anchor["words"]: any(word in text for word in words),
        ))
    quotes = plan.get("told_by") if isinstance(plan.get("told_by"), dict) else {}
    return [_reworded(task, quotes[task.text], longest_first) if quotes.get(task.text) else task for task in tasks]


def recall_line(anchor: dict[str, Any]) -> str:
    if anchor.get("side"):
        return f"他想起从前的日子：{anchor['side'].what}（连着写三五句：眼前的什么让他想起来，那时候是什么光景，他心里是什么滋味；想完了回到眼前的事）"
    now = f"；如今是这样：{anchor['now']}" if anchor["now"] else ""
    return f"{anchor['text']}（让他想到，或者跟人说起，一两句{now}）"


def _recalled(project: dict[str, Any], index: int, plan: dict[str, Any]) -> dict[str, Any] | None:
    """What the reader of this chapter is to be reminded of, as it stands by now, with the words that show it on a page."""
    recall = str(plan.get("recall", "") or "")
    found = next((
        anchor for anchor in reader_anchors(project, set(cast_names(project))) if speaks_of(recall, anchor)
    ), None) if recall else None
    return {**anchor_today(project, index, found), "side": side_given(project, recall)} if found else None


def recall_told_by(project: dict[str, Any], index: int, plan: dict[str, Any], words: Any) -> dict[str, str]:
    """``{the reminder: the planner's words for it}``, when they really stand in one of his scenes.

    跟当年在水位站把一天读数排满才肯签字一个样 was his fourteen years at the tide
    station, and shared no word with them.  So the plan was asked for them once
    more, the first scene was told that nobody had spoken of them yet, and the
    chapter said the same thing twice.
    """
    anchor = _recalled(project, index, plan)
    if not anchor:
        return {}
    staged = "\n".join(map(scene_beat, normalize_scenes(plan.get("scenes"))))
    quote = verify_quote(staged, str(words or "").strip(), THERE)
    return {recall_line(anchor): quote["quote"]} if quote["verified"] and len(quote["quote"]) >= FEWEST_QUOTED else {}


def still_told(plan: dict[str, Any]) -> dict[str, str]:
    """``told_by`` without the words a later correction has taken out of the plan."""
    told = plan.get("told_by") if isinstance(plan.get("told_by"), dict) else {}
    staged = "\n".join(map(scene_beat, normalize_scenes(plan.get("scenes"))))
    return {task: words for task, words in told.items() if verify_quote(staged, words, THERE)["verified"]}


def _scene_of(task: ReaderTask, scenes: list[dict[str, str]]) -> int:
    """The number of the scene whose plan speaks of it most; 0 when none does."""
    shares = [task.near(scene_beat(scene)) for scene in scenes]
    best = max(shares, default=0.0)
    return shares.index(best) + 1 if best >= SPOKEN_OF else 0


def unplaced(project: dict[str, Any], index: int, plan: dict[str, Any]) -> list[str]:
    """What chapter ``index + 1`` has to tell its reader and no scene of ``plan`` speaks of."""
    chapter = {**project["chapters"][index], "plan": plan}
    scenes = normalize_scenes(plan.get("scenes"))
    return [task.text for task in reader_tasks(project, index, chapter) if not _scene_of(task, scenes)]


def _wakes_as_another(index: int, chapter: dict[str, Any]) -> str:
    """The task of the very first scene, when the lead wakes up in the life of somebody else."""
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    return "" if index else str(plan.get("past", "") or "").strip()


def scene_lengths(
    project: dict[str, Any], index: int, chapter: dict[str, Any], scenes: list[dict[str, str]], target: int,
) -> list[int]:
    """The chapter's length shared out: most to its main scene, and more to one that has more to make clear.

    Since the great tide has a scene of its own, the prefect had to be talked round in 971 characters: the day before took as
    much, with a clerk who measured the pile and a boy who watched the incense.
    """
    placed = [_scene_of(task, scenes) for task in reader_tasks(project, index, chapter)]
    plan = chapter["plan"] if isinstance(chapter.get("plan"), dict) else {}
    main, day = main_scene(scenes, plan), awaited(project, index, plan)
    that_day = falls_on(project, index, scenes, day["date"]) if day.get("scene") else []
    by_steps = [number for number in range(1, len(scenes) + 1) for there in (goes_on_meanwhile, comes_down) if there(plan, number)]
    weights = [
        min(MOST_ROOM, max(
            scene_weight(scene, number, main), ROUNDS_ROOM if is_contested(plan, number) else 0, AWAITED_ROOM if day.get("scene") == number else 0,
        ) + ROOM_PER_TASK * placed.count(number)) + STEPS_ROOM * by_steps.count(number)
        for number, scene in enumerate(scenes, start=1)
    ]
    if by_steps:
        target = round(target * WITH_THE_STEPS)
    if that_day:
        target = round(target * WITH_THE_DAY)
        weights = [
            weight if number in that_day or number in (main, day["scene"]) else min(weight, ON_THE_WAY) for number, weight in enumerate(weights, start=1)
        ]
    if scenes and _wakes_as_another(index, chapter):
        weights[0] = max(weights[0], WAKING_ROOM)
    return [max(FEWEST_CHARS, round(target * weight / sum(weights))) for weight in weights]


def _let_slip(project: dict[str, Any], chapter: dict[str, Any], scenes: list[dict[str, str]], number: int) -> list[str]:
    """What people with something to hide let slip in scene ``number``, the first one they are in.

    He is in a scene where he does something, not where somebody means to ask him.
    """
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    cast = {names[0]: names for person in project.get("characters", []) or [] if (names := names_of(person))}
    acts = ["\n".join(str(scene.get(key, "") or "") for key in ("obstacle", "choice", "outcome")) for scene in scenes]
    places = [*enumerate(acts, start=1), *enumerate(map(scene_beat, scenes), start=1)]
    return [
        line for line in map(str, plan.get("unspoken") or [])
        if number == next((
            place for place, text in places if any(name in text for name in cast.get(line.partition(FIRST_MEETING)[0], []))
        ), 1)
    ]


def reader_note(
    project: dict[str, Any], index: int, chapter: dict[str, Any], scenes: list[dict[str, str]], number: int, written: str = "",
) -> str:
    """What scene ``number`` makes clear to the reader, after what ``written`` has told."""
    lines = []
    if number == 1 and (shock := _wakes_as_another(index, chapter)):
        lines.append(f"这一场要做到：{shock}。")
    lines += [f"这一场里要让人看见的：{line}。" for line in _let_slip(project, chapter, scenes, number)]
    left = [task for task in reader_tasks(project, index, chapter) if not task.told(written)]
    placed = [_scene_of(task, scenes) for task in left]
    own = scenes[number - 1].get("tells", "")
    lesson = _learned(own, _longest_first(project))
    here = [own.rstrip("。；")] if lesson and not lesson.told(written) else []
    if staged := [task.text for task, scene in zip(left, placed, strict=True) if task.staged and scene <= number]:
        lines.append(f"这一场里还要写到：{'；'.join(staged)}。")
    explained = [(task, scene) for task, scene in zip(left, placed, strict=True) if not task.staged]
    here += [task.text for task, scene in explained if scene == number and (task.reworded or task.near(own) < SPOKEN_OF)]
    missed = [task.text for task, scene in explained if scene < number]
    aside = [task.text.partition("：")[0].removeprefix(f"{LONG_ASKED}，").strip("“”") for task in left if task.aside and task.text in (*here, *missed)]
    if here:
        lines.append(f"这一场还要让读者弄明白：{'；'.join(here)}。")
    if missed:
        lines.append(f"读者到这里还没有弄明白：{'；'.join(missed)}。" + (
            "这是最后一场，要在这里讲清楚；前面已经写明白的不再说。" if number == len(scenes) else
            "这一场里正好碰得上就讲清楚；要等后面的场才查出来、才发生的，这里不提。"
        ))
    # 韩敬斋 lays his finger on his own name, says what became of a roll of paper twelve chapters ago, and then owns up to the dead.
    if aside and is_contested(chapter["plan"], number):
        lines.append(
            f"{'、'.join(f'“{line}”' for line in aside)}是旁枝：放在两边争起来以前，或者事情已经定下来以后，一两句带过；"
            "不夹在一手一手压下去的当中，更不放在谁松口的前一句。"
        )
    if here or missed:
        lines.append(
            "讲清楚靠他心里怎么想、跟人怎么说，话长就连着写几句，不停下来讲解设定。他自己没有门路知道的，让知道的人当场说出口，"
            "或者只写他看见的样子，叙述不抢着替他说破。"
        )
    return "\n".join(lines)
