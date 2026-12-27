"""Things left unfinished: deadlines, work in progress, and running counts.

A long story forgets these first.  Four days are given to move the registers,
and three chapters later there are four days left again; the April sheets are
copied twice; the seventh night stays the seventh.  Each chapter's extraction
notes who owes what to whom and how far it has come, the program works out
the day it falls due and where a count stands today, and planner, writer and
critics read the same lines.

Stored as an append-only, chapter-stamped log in ``memory.matters`` like the
item events, so the view of any earlier chapter stays correct.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from app.story.calendar import days_between, later_day, parse_story_dates
from app.story.clock import clock_orders
from app.story.day_count import day_names, day_table, distance_label, read_number
from app.story.memory import lexical_similarity, nearness
from app.story.scales import scales_beside, scales_today
from app.story.scene_days import names_in_scenes, scene_days, scenes_line
from app.story.season import season_line
from app.story.standing_errors import render_standing_errors

STATUSES = {
    "open": "open", "done": "done", "dropped": "dropped",
    "未完": "open", "进行中": "open", "已完成": "done", "完成": "done", "办完": "done", "作废": "dropped", "取消": "dropped",
}
CODE = re.compile(r"^\W*K?(\d{1,3})\W*$", re.IGNORECASE)
# The answer for an old matter the chapter did not touch.
UNCHANGED = "same"
# 第三夜 goes on by itself; seventeen registers and three missing pages do not.
_DAILY = re.compile(r"第\s*(?P<number>\d{1,3}|[一二两三四五六七八九十百廿卅]{1,5})\s*个?(?:夜|晚|天|日|宿)")
# Work done anew every night or day, and how often so far: 每夜测三组，已测两夜.
_EACH = re.compile(r"每(?:天|日|夜|晚)|夜夜|天天|日日|逐[日夜]|一[天日夜晚]都?不(?:能|可|许|得|准)?(?:断|停|落|缺|少|误)")
_TIMES = re.compile(
    r"(?<![第差剩要限够凑\d一二两三四五六七八九十百廿卅])(?P<number>\d{1,3}|[一二两三四五六七八九十百廿卅]{1,5})\s*个?(?:夜|晚|天|日)"
)
# 连测十五日, 一共抄满二十天: how many there are to be in the end.
_IN_ALL = re.compile(
    r"(?:连|共|满|足|够)[^，。；！？\d一二两三四五六七八九十百廿卅]{0,3}(?P<number>\d{1,3}|[一二两三四五六七八九十百廿卅]{1,5})\s*个?(?:夜|晚|天|日)"
)
# 五根竹片 on the ninth night: what grows with the work was copied from the chapter before.
GROWS = "跟着这件事一天天多起来的数（几条、几根、几页）也照天数加上去，不照抄前面写过的"
LINES = 12
# Whoever settles a chapter answers for every one of them: 补欠清页五张 was never on a list of twelve again, and never closed.
ALL_LINES = 30
ALL_OPEN = 999
# Without a deadline, a matter nobody has touched for this many chapters is no longer pressing.
QUIET_CHAPTERS = 10
MAX_DAYS = 400
RECENT_CHAPTERS = 5
# After so many days there is at least one night nobody has written about.
SKIPPED = 2
# 还赌坊四十贯 and 还廖三的四十贯, both due on one day, are one debt.
FIGURE = re.compile(r"[\d零〇一二两三四五六七八九十百千万]{1,8}(?:贯|两|吊|文|元|块|册|张|页|本|石|斤|斗|亩|条|根|件|箱|车|船)")
TWIN = 0.6
# One of the few matters the same chapter began: nearly half the words are enough, fewer when it falls due the same day.
SAME_START, SAME_DAY = 0.5, 0.25
MAX_UNSAID = 2
# A chapter that was asked for a word and did not give it leaves the next ones in peace, and nobody asks a third time.
ASKED_LATELY, ASKED_AT_MOST = 2, 2
# So many chapters after its day, a small thing that was due has been settled for any reader; money has not.
OWED_FOR = 3
# 八月十三当众验牌 was agreed in chapter 21.  On the eleventh and the twelfth it was no longer among the twelve that are
# shown, newer things without a day had taken its place; the thirteenth went by, and nobody in the book ever spoke of it.
SOON = 3
# Offered 办成了、宽限了，还是误了 to choose from, an editor took the one in the middle: 底下批的是“宽限一日”, which nobody in the book had granted.
# 缺一日具文不发: one day was missed, a scene later the paper was there all the same, and nobody lost a word about it.
CAME_OF_IT = "办成了没有、因为什么，写明白；写没办成，约好的后果就跟着来，后面的场次不能照办成了写；前文写过缘由的照前文说，不另编一个结果"
# What a chapter closed on, or began between two people when most of it was over, is what its reader turns the page for.
LEFT_BEHIND = "上一章留下的事"
# So many pairs of characters of an old appointment, its day and its people aside, make a line of a later chapter one about it.
ABOUT_IT = 3
HEARD_LINES = 2
AT_THE_END, LATE = 0.9, 0.6
SPOKEN_OF = 0.4
_HAN = re.compile(r"[\u3400-\u9fff]+")


def _integer(value: Any) -> int:
    match = re.search(r"\d+", str(value if value is not None else ""))
    return int(match.group()) if match else 0


def running_count(item: dict[str, Any]) -> int:
    """The number of a count that grows by one a day, when the matter's own words show it is one."""
    count = _integer(item.get("count"))
    said = " ".join(str(item.get(key, "") or "") for key in ("what", "progress", "evidence"))
    return count if count and any(read_number(match["number"]) == count for match in _DAILY.finditer(said)) else 0


def unchanged(raw: Any) -> bool:
    return isinstance(raw, dict) and str(raw.get("status", "") or "").strip().lower() == UNCHANGED


def _due(raw: dict[str, Any], today: str) -> str:
    """The day it falls due: as written, or counted from the chapter's own day."""
    written = parse_story_dates(raw.get("due"))
    if written and written[-1].exact:
        return str(raw["due"]).strip()[:40]
    days = _integer(raw.get("days"))
    return later_day(today, days) if 0 < days <= MAX_DAYS else ""


def matter_states(memory: dict[str, Any], before_number: int = 0) -> dict[str, dict[str, Any]]:
    """The latest entry of every matter from chapters before ``before_number``; ``due_chapter`` is where its present day was named."""
    states: dict[str, dict[str, Any]] = {}
    entries = sorted(
        (item for item in memory.get("matters", []) if isinstance(item, dict) and item.get("code")),
        key=lambda item: int(item.get("chapter_number", 0) or 0),
    )
    for item in entries:
        if before_number and int(item.get("chapter_number", 0) or 0) >= before_number:
            continue
        earlier = states.get(item["code"], {})
        kept = {key: item.get(key) or earlier.get(key, "") for key in ("what", "who", "to", "due", "set_chapter", "set_date")}
        same_day = kept["due"] == earlier.get("due", "") or days_between(kept["due"], earlier.get("due")) == 0
        kept["due_chapter"] = earlier["due_chapter"] if earlier and same_day else int(item.get("chapter_number", 0) or 0)
        states[item["code"]] = {**earlier, **item, **kept}
    return states


def _known_code(raw: dict[str, Any], states: dict[str, dict[str, Any]]) -> str:
    match = CODE.match(str(raw.get("id", "") or ""))
    code = f"K{int(match.group(1))}" if match else ""
    return code if code in states else ""


def _twin(what: str, due: str, states: dict[str, dict[str, Any]]) -> str:
    """The code of an open matter this one repeats under new words: due the same day, and nearly the same words or the same figure.

    The extraction that does not recognise a debt enters it once more, and from
    then on it falls due twice in every plan.
    """
    figures = set(FIGURE.findall(what))
    for code, item in states.items():
        if item.get("status") != "open" or days_between(due, item.get("due")) != 0:
            continue
        said = str(item.get("what", "") or "")
        if figures & set(FIGURE.findall(said)) or lexical_similarity(what, said) >= TWIN:
            return code
    return ""


def _begun_before(what: str, due: str, begun: dict[str, dict[str, Any]]) -> str:
    """The code a matter had when its chapter was settled the last time, however it is worded now."""
    likeness = {
        code: lexical_similarity(what, str(item.get("what", "") or "")) + (SAME_DAY if due and days_between(due, item.get("due")) == 0 else 0)
        for code, item in begun.items()
    }
    best = max(likeness, key=likeness.get, default="")
    return best if best and likeness[best] >= SAME_START else ""


def apply_matter_updates(
    memory: dict[str, Any],
    chapter: dict[str, Any],
    number: int,
    result: dict[str, Any],
    verify: Callable[[Any], tuple[str, bool]],
) -> list[str]:
    """Append the matters of one accepted chapter; settling it again replaces them.

    What this chapter had begun keeps its code: the chapters behind it go on
    with that code, and a second one would stay open for good.
    """
    chapter_id = str(chapter.get("id", ""))
    entries = [item for item in memory.get("matters", []) if isinstance(item, dict)]
    begun = {
        item["code"]: item for item in entries
        if str(item.get("source_chapter_id", "")) == chapter_id and item.get("code") and item.get("set_chapter")
    }
    memory["matters"] = [item for item in entries if str(item.get("source_chapter_id", "")) != chapter_id]
    today = str(chapter.get("story_date", "") or "")
    warnings = []
    for raw in result.get("matters", []) or []:
        if not isinstance(raw, dict) or unchanged(raw):
            continue
        states = matter_states(memory)
        code = _known_code(raw, states)
        what = str(raw.get("what", "") or "").strip()[:60]
        if len(what) < 4 and not code:
            continue
        code = code or _begun_before(what, _due(raw, today), begun) or _twin(what, _due(raw, today), states)
        quote, verified = verify(raw.get("evidence"))
        if not verified:
            warnings.append(f"“{what or code}”的期限或进度缺少可核验正文证据，未写入")
            continue
        if not code:
            code = f"K{max((int(item[1:]) for item in states), default=0) + 1}"
        memory["matters"].append({
            "code": code, "what": what,
            "who": str(raw.get("who", "") or "").strip()[:24], "to": str(raw.get("to", "") or "").strip()[:24],
            "due": _due(raw, today), "progress": str(raw.get("progress", "") or "").strip()[:60],
            "count": running_count({**raw, "evidence": quote}),
            "status": STATUSES.get(str(raw.get("status", "") or "").strip().lower(), "open"),
            **({} if code in states and code not in begun else {"set_chapter": number, "set_date": today}),
            "date": today, "chapter_number": number, "source_chapter_id": chapter_id, "evidence": quote,
        })
    memory["matters"] = memory["matters"][-400:]
    return warnings


def _untold(item: dict[str, Any]) -> bool:
    """Whether the page left an open matter before its day was over.

    “今日抄齐，戌时我来收”: the chapter closed on that line, the next began five
    days later, and nobody ever learned what happened at 戌时.  A day an earlier
    chapter had named, and a later one took up when it came, has been told: what
    is owed every month stays open after it, and a reckoning that filled one
    chapter was asked for once more in the next, and read there for the third time.
    """
    left = days_between(item.get("date"), item.get("due"))
    if left is None or left < 0:
        return False
    return left > 0 or int(item.get("chapter_number", 0) or 0) == int(item.get("due_chapter", 0) or 0)


def _told(item: dict[str, Any], today: str) -> bool:
    """Whether its day lies behind and the pages have said what came of it."""
    gap = days_between(today, item.get("due")) if item.get("due") else None
    return gap is not None and gap < 0 and not _untold(item)


def _over(item: dict[str, Any], today: str) -> bool:
    """Whether it was to be done every day until a day that is past and told.

    连测十五日 stood open for two months after its fifteenth day.  Every plan heard
    that it was 64 days late and that a word was owed about the nights since; a new
    task of the same kind was booked under it, and in the end a chapter told the
    reader of a stretch gone wrong that nobody had ever heard of.
    """
    what = str(item.get("what", "") or "")
    return _told(item, today) and bool(_EACH.search(what) or _IN_ALL.search(what))


def _day_of(item: dict[str, Any], today: str) -> tuple[int, int]:
    """``(day, days in all)`` of a stretch with a number and an end: 连测十五日, set on the thirteenth, is in its tenth on the twenty-third.

    Left to count for themselves, planner and critics made it 第十一回 with five
    of fifteen to go, and three rounds of corrections were lost over it.
    """
    found, due = _IN_ALL.search(str(item.get("what", "") or "")), str(item.get("due", "") or "")
    days = read_number(found["number"]) if found else 0
    long, left = days_between(item.get("set_date"), due), days_between(today, due)
    if not days or long not in {days - 1, days} or left is None or not 0 <= left < days:
        return 0, 0
    return days - left, days


def _stretch_text(item: dict[str, Any], today: str) -> str:
    """Where a stretch with a number stands, counted both ways.

    他测了十一回，还差五天: the first evening, before anything was settled, was
    in the one number and not in the other.  Three readings of that chapter
    each asked for another figure, and every one of them was right.
    """
    day, days = _day_of(item, today)
    if not day:
        return ""
    text = f"一共 {days} 天，今天是第 {day} 天，" + (f"做完今天还差 {days - day} 天" if days > day else "做完今天就满了")
    if days_between(item.get("set_date"), str(item.get("due", "") or "")) != days:
        return text
    return text + f"（从定下的第二天数起；定下那天要是也做过一回，连它数今天是第 {day + 1} 回，两种数法不要混在一句里）"


def _long_settled(item: dict[str, Any], number: int = 0) -> bool:
    """Whether its day lies so many chapters back that nobody waits to hear what came of it.

    Counted from the day, not from the last word about it: what is agreed four chapters ahead is quiet until then.
    """
    since = item["late"] if "late" in item else number - int(item.get("chapter_number", 0) or 0)
    return since > OWED_FOR and not FIGURE.search(str(item.get("what", "") or ""))


def _pressing(item: dict[str, Any], today: str) -> bool:
    """Whether its day is at hand, or went by the other day and no page has said what came of it."""
    gap = days_between(today, item.get("due")) if item.get("due") else None
    return gap is not None and (0 <= gap <= SOON or gap < 0 and _untold(item) and not _long_settled(item))


def heard_since(project: dict[str, Any], index: int, item: dict[str, Any]) -> str:
    """What the chapters since its day say of the same thing, word for word; empty while its day is not over or its end is told.

    The plate was to be tried before everybody on 八月十三.  No page said what came of it, and a plan made it up, 牌上旧水痕与私记合,
    when two chapters before the plate had been held against its slip in a cupboard, on the fourteenth.
    """
    due, what = str(item.get("due", "") or ""), str(item.get("what", "") or "")
    today = chapter_day(project, index)
    if not due or (days_between(today, due) or 0) >= 0 or not _untold(item) or _long_settled(item, index + 1):
        return ""
    own = _runs(what, 2) - _runs(due, 2) - _runs(item.get("who"), 2) - _runs(item.get("to"), 2)
    found = []
    for place, chapter in enumerate((project.get("chapters") or [])[:index]):
        gap = days_between(due, chapter_day(project, place))
        if gap is None or gap < 0:
            continue
        for line in re.split(r"[。；;\n]", str(chapter.get("summary", "") or "")):
            if (share := len(own & _runs(line, 2))) >= ABOUT_IT:
                found.append((share, place, line.strip()))
    best = sorted(sorted(found, key=lambda row: (-row[0], -row[1]))[:HEARD_LINES], key=lambda row: row[1])
    return f"。那天以后前文里和它有关的：{'；'.join(f'第{place + 1}章，{line}' for _share, place, line in best)}。写的结果要和这些合得上" if best else ""


def _due_text(item: dict[str, Any], today: str, number: int = 0) -> str:
    """How far off its day is; a day nobody has written to its end needs a word, from the chapters that come next.

    A key was to be handed back at 酉时 and no page said so.  Twelve chapters
    later the plan of another matter altogether was corrected because of it:
    he had it still, and neither of them dared to speak of it.
    """
    due = str(item.get("due", "") or "")
    gap = days_between(today, due) if due else None
    if not due:
        return ""
    if gap is None:
        return f"{due}到期"
    if gap >= 0:
        return f"{due}到期，{distance_label(gap)}"
    late = f"{due}到期，已经过期 {-gap} 天"
    if not _untold(item):
        return f"{late}，那天怎么样前面已经写过"
    if _long_settled(item, number):
        return f"{late}，正文一直没有再说起：这一章用不着它就不提，也不为它另编一个结果"
    return f"{late}；那天的结果正文还没有交代，本章要带一句：{CAME_OF_IT}"


def _has_an_end(item: dict[str, Any]) -> bool:
    """Whether there is something to be reached: a number of days in all, or a day."""
    return bool(item.get("due") or _IN_ALL.search(str(item.get("what", "") or "")))


def _count_text(item: dict[str, Any], today: str) -> str:
    """Where a count that grows by one a day stands today."""
    count, passed = running_count(item), days_between(item.get("date"), today)
    if not count:
        return ""
    if passed is None or passed <= 0:
        return f"数到第 {count}"
    return f"{item.get('date')}数到第 {count}，照每天都算，今天是第 {count + passed}，{GROWS}" + (
        "；中间隔着的几天正文没有交代，本章要带一句" if passed >= SKIPPED and _has_an_end(item) else ""
    )


def _daily_text(item: dict[str, Any], today: str) -> str:
    """Work for every night that the pages have passed over for some days."""
    passed = days_between(item.get("date"), today) or 0
    progress = str(item.get("progress", "") or "")
    each = _EACH.search(f"{item.get('what')} {progress}")
    if passed < SKIPPED or not each or running_count(item):
        return ""
    unit = "夜" if re.search("[夜晚]", each[0]) else "天"
    done, (day, _days) = _TIMES.search(progress), _day_of(item, today)
    # 连测十五日的话没对谁说 repeats how many there are to be; nobody has done them.
    known = bool(done) and done[0] not in str(item.get("what", "") or "")
    most = f"，今天就是第 {day} {unit}" if day else f"，最多做到第 {read_number(done['number']) + passed} {unit}" if known else ""
    said = "本章要带一句，" if _has_an_end(item) else "这一章用不着它就不必提，要用就写明"
    return (
        f"从{item['date']}到今天过了 {passed} 天，中间这几{unit}做没做，正文没有交代：{said}"
        f"是照做了{most}，还是断了、为什么；{GROWS}"
    )


def unsaid(project: dict[str, Any], index: int, who: set[str]) -> list[str]:
    """What the days since the last chapter owe the reader a word about.

    A deadline that fell on a day nobody wrote about, and work of ``who`` for
    every night when nights have passed: 一夜一道，不会错, said on the third
    night by a man who stayed in his room and had measured once.

    Only where the days lead somewhere.  A job that is done every day and never
    finished goes on by itself for any reader: asked for a word about it in every
    chapter, a clerk counted his fair copies aloud from 第二十一张 to 第四十一张.
    """
    today = chapter_day(project, index)
    plans = [chapter.get("plan") for chapter in project.get("chapters", [])[:index]]
    asked = [(plan.get("owed") or []) if isinstance(plan, dict) else [] for plan in plans]

    def tired(what: str, day: str) -> bool:
        """Whether chapters were asked for a word about this very day before."""
        times = [place for place, lines in enumerate(asked) if any(line.startswith(f"{what}：") and day in line for line in lines)]
        return len(times) >= ASKED_AT_MOST or bool(times and index - times[-1] <= ASKED_LATELY)

    lines, told = [], set()
    for item in open_matters(project, index, limit=ALL_OPEN):
        what, due = str(item.get("what", "") or ""), str(item.get("due", "") or "")
        seen, count = str(item.get("date", "") or ""), running_count(item)
        passed, gap = days_between(seen, today) or 0, days_between(today, due) if due else None
        if not what:
            continue
        if gap is not None and gap < 0:
            # Two things one man owes another on one day have one outcome.
            between = (due, str(item.get("who", "") or ""), str(item.get("to", "") or ""))
            if _untold(item) and not _long_settled(item) and not tired(what, due) and between not in told:
                told.add(between)
                lines.append(f"{what}：{due}已经过了，那天的结果还没有交代：{CAME_OF_IT}{heard_since(project, index, item)}")
        elif (
            passed >= SKIPPED and (count or _EACH.search(what)) and _has_an_end(item) and not tired(what, seen)
            and any(name in str(item.get("who", "") or "") for name in who)
        ):
            stretch = _stretch_text(item, today)
            lines.append(
                # Words a writer can copy get copied: 上一次写到定波七年六月十三，第三十一张 stood on a page.
                f"{what}：{seen}以后正文没有再说起"
                + (f"（那天是第 {count}；照每天都做，今天是第 {count + passed}）" if count else f"，{stretch}" if stretch else "")
                + "；中间几天照做了还是断了，今天做到哪一步，写明白"
            )
    return list(dict.fromkeys(lines))[:MAX_UNSAID]


def _runs(text: Any, size: int) -> set[str]:
    return {run[place:place + size] for run in _HAN.findall(str(text or "")) for place in range(len(run) - size + 1)}


def left_behind(project: dict[str, Any], index: int, who: set[str], route: str) -> str:
    """What the last chapter left standing between ``who`` and somebody else, when the route of this one has forgotten it.

    “宋九从石槛水沟进的塘，我记下了！” was shouted twice and carried to the man who
    had forbidden it.  Two days later he stood in the door, had the room
    searched for something else, and never said a word of it.  And the day after
    he had been told before everybody to stop measuring, the lead measured on
    under the eyes of that man's servant, and neither of them minded.
    """
    chapters = project.get("chapters", []) or []
    if not 0 < index <= len(chapters):
        return ""
    before = str(chapters[index - 1].get("content", "") or "")
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    told, found = _runs(route, 3), []
    for item in matter_states(memory, index + 1).values():
        what, said = str(item.get("what", "") or ""), str(item.get("evidence", "") or "").strip()
        others = [name for name in (str(item.get("to", "") or ""), str(item.get("who", "") or "")) if name and name not in who]
        place = before.find(said[:12]) / max(1, len(before)) if said else -1
        fresh = int(item.get("set_chapter", 0) or 0) == index and place >= LATE
        if (
            item.get("status") != "open" or int(item.get("chapter_number", 0) or 0) != index or not others or _EACH.search(what)
            or not (fresh or place >= AT_THE_END)
        ):
            continue
        pairs = _runs(what, 2)
        if _runs(f"{what}，{said}", 3) & told or len(pairs & _runs(route, 2)) >= SPOKEN_OF * max(1, len(pairs)):
            continue
        doer = str(item.get("who", "") or "")
        found.append((place, what, said, f"{doer}办到哪一步了" if doer in others else f"{others[0]}知道了没有、怎么处置"))
    if not found:
        return ""
    _place, what, said, asked = max(found)
    return (
        f"{LEFT_BEHIND}，{what}：第{index}章写到“{said.strip('“”')[:40]}”；到这一章怎样了，{asked}，写明白；"
        "要是有人故意放着不提，也让读者看出来为什么"
    )


def matter_line(item: dict[str, Any], today: str, number: int = 0) -> str:
    """One open matter as chapter ``number`` finds it."""
    where = f"第{item.get('set_chapter') or item.get('chapter_number')}章"
    if item.get("set_date"):
        where += f"，{item['set_date']}定下"
    # The answer to 谁在等 is often 钟四娘在等 already, and somebody does not wait for himself.
    who, to = (str(item.get(key) or "").removesuffix(ending) for key, ending in (("who", "来办"), ("to", "在等")))
    people = "，".join(part for part in (f"{who}来办" if who else "", f"{to}在等" if to and to != who else "") if part)
    parts = [f"{item.get('what')}（{where}{'；' + people if people else ''}）"]
    if due := _due_text(item, today, number):
        parts.append("，".join(part for part in (due, _stretch_text(item, today)) if part))
    if item.get("progress"):
        parts.append(f"到第{item.get('chapter_number')}章：{item['progress']}")
    if counted := _count_text(item, today) or _daily_text(item, today):
        parts.append(counted)
    return "；".join(parts)


def open_matters(project: dict[str, Any], index: int, focus: str = "", limit: int = LINES) -> list[dict[str, Any]]:
    """What is still open before chapter ``index + 1``: what falls due these days first, then the chapter's own things.

    ``late`` is how many of the last chapters lie after its day; 0 for the first one after it, and for a day still to come.
    """
    memory = project.get("memory", {}) if isinstance(project.get("memory"), dict) else {}
    today, days = chapter_day(project, index), [chapter_day(project, place) for place in range(max(0, index - OWED_FOR - 1), index)]
    rows = [
        {**item, "late": sum((days_between(day, item["due"]) or 0) < 0 for day in days) if item.get("due") else 0}
        for item in matter_states(memory, index + 1).values()
        if item.get("status") == "open" and not _over(item, today)
        and (item.get("due") or index + 1 - int(item.get("chapter_number", 0) or 0) <= QUIET_CHAPTERS)
    ]
    near = nearness(focus, [f"{item.get('what')}{item.get('who')}{item.get('to')}" for item in rows])
    order = sorted(
        range(len(rows)), reverse=True,
        key=lambda place: (_pressing(rows[place], today), near[place], int(rows[place].get("chapter_number", 0) or 0)),
    )
    return [rows[place] for place in order[:limit]]


def render_matters(project: dict[str, Any], index: int, today: str, focus: str = "", *, codes: bool = False) -> str:
    """One line per open matter, with its days counted from ``today``; with ``codes``, all of them, to be answered for."""
    lines = []
    for item in open_matters(project, index, focus, ALL_LINES if codes else LINES):
        code = f"[{item['code']}] " if codes else ""
        lines.append(f"- {code}{matter_line(item, today, index + 1)}{heard_since(project, index, item)}")
    return "\n".join(lines)


def chapter_day(project: dict[str, Any], index: int) -> str:
    """The story day of a chapter, or of the last dated chapter before it."""
    chapters = project.get("chapters", [])
    for chapter in reversed(chapters[: index + 1]):
        if parse_story_dates(chapter.get("story_date")):
            return str(chapter["story_date"])
    return ""


def yesterday_line(project: dict[str, Any], index: int, plan: Any = None) -> str:
    """What 昨天 and 昨夜 mean in chapter ``index + 1``, scene by scene when it runs over several days.

    Empty when the last chapter was yesterday or today and all of this one is set on its own day.
    """
    if index <= 0:
        return ""
    today, before, chapter = chapter_day(project, index), chapter_day(project, index - 1), f"第{index}章"
    chapters = project.get("chapters", [])
    plan = plan if plan is not None else chapters[index].get("plan") if index < len(chapters) else None
    if rows := names_in_scenes(plan, today, before, chapter):
        return scenes_line(rows)
    line, after = day_names(today, before, chapter), later_day(before, 1)
    # Nothing is planned yet: nobody knows which scene will be put on one of the days between.
    if line and after and not scene_days(plan, today):
        line += f"要是有一场排在{after}，那一场里的“昨天”“昨夜”说的才是上一章那天。"
    return line


def render_reckoning(project: dict[str, Any], index: int, *texts: str) -> str:
    """Every day and deadline chapter ``index + 1`` touches, counted from its own day."""
    chapters = project.get("chapters", [])
    today = chapter_day(project, index)
    fixed = [
        (str(item.get("date", "")), str(item.get("event", ""))) for item in project.get("planning", {}).get("fixed_dates", [])
        if isinstance(item, dict)
    ]
    behind = [
        (str(chapter.get("story_date", "")), f"第{number}章")
        for number, chapter in enumerate(chapters[max(0, index - RECENT_CHAPTERS): index], start=max(0, index - RECENT_CHAPTERS) + 1)
    ]
    table = day_table(today, texts, [*fixed, *reversed(behind)])
    matters = render_matters(project, index, today, "\n".join(texts))
    # 鼓是卯时三刻敲的，历上写卯时 is late, whatever the next sentence calls it.
    orders = clock_orders("\n".join(texts))
    wrong = render_standing_errors(project, index)
    moving, near = scales_today(project, today), scales_beside(project, today)
    return "\n".join(part for part in (
        f"前面几章里写错、还没有改的地方（不要跟着写，也不能拿来当依据）：\n{wrong}" if wrong else "",
        season_line(project, today), table, yesterday_line(project, index), f"照尺度表推到今天（程序已经算好，直接用；人物没有量过、问过的，不能张口就说）：{moving}" if moving else "",
        f"挨着的两天（历书、旧簿上一天一个时刻，写到哪一天用哪一天的，没有两天是一样的）：{near}" if near else "",
        f"正文比较过的时刻：{'；'.join(orders)}" if orders else "", f"没办完的事：\n{matters}" if matters else "",
    ) if part)
