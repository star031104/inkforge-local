"""What the program finds suspicious in a plan, handed to the reader who decides.

A plan is shown as lines with a code each.  Counting and comparing belongs to
the program: days, deadlines, sums, hands a thing goes through, people who
are locked up.  Whether a finding is a fault is for the reader to say.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.planning.amounts import unearned
from app.planning.answers import unnamed_people
from app.planning.custody import out_of_custody
from app.planning.reveals import HALF_SEEN, known_words, seen_too_soon
from app.planning.same_matter import told_twice
from app.planning.validation import _chinese_bigrams
from app.story.calendar import find_dates, gap_days, parse_story_dates
from app.story.cast import names_of
from app.story.clock import clock_problems
from app.story.day_count import day_slips
from app.story.deadlines import countdown_doubts, unanswered
from app.story.names_apart import later_people
from app.story.obstacles import OTHERWISE, runs_of_it
from app.story.season import season_slips

Row = tuple[str, str, str]

# The beat a route was made from is read along with it, or the two would part.
LEARNS = ("reader_learns", "读者弄明白")
# 误差收到两刻 stayed behind when the event had been put right: what nobody is shown nobody corrects.
GAIN = ("gain", "主角当场办成")
BEAT_FIELDS = (("scene", "现场"), ("event", "要发生的事"), GAIN, LEARNS)
ROUTE_FIELDS = (("title", "章名"), ("goal", "目标"), ("conflict", "阻力"), ("turning_point", "转折"), ("ending_hook", "章末"))
ROUTE_LISTS = (("keep", "must_keep", "必须保持"), ("avoid", "must_avoid", "不能写"))
MAX_DOUBTS = 16
_GIVE = r"交给|交出|交到|递给|递到|送到|送给|收下|收走|收回|取走|取回|归还|还给|换给|换得|换出|拿走|带走|留下"
HANDED = re.compile(rf"(?:把|将)(?P<before>[^，。；！？\n把将]{{2,14}}?)(?:{_GIVE})|(?:{_GIVE})了?(?P<after>[^，。；！？\n]{{2,12}})")
HANDED_CHAPTERS = 3
_FIRST = re.compile(r"(?:第一次|头一回|头一次|首次)[^，。；！？\n]*")
FIRST_WORDS = 4
# “第一笔潮时” in one chapter and “第一笔实测时刻” in another: the same piece was the first twice.
_FIRST_PIECE = re.compile(r"第一(?P<unit>[笔份组段夜张封])[^，。；！？\n]{0,12}")
# What two chapter names share, and what the turns and hooks of a volume keep holding up.
SAME_IN_TITLES = 4
WORN_LENGTH, WORN_LONGEST, WORN_CHAPTERS = 5, 12, 5
# Endings this near to each other stop at the same spot when they share this part of the shorter one's words.
ENDINGS_APART, SAME_ENDING, SAME_WORDS = 4, 0.26, 7
_SHOWN = (".title", ".goal", ".turning_point", ".ending_hook", ".event")
_HAPPENS = (".event", ".goal", ".conflict", ".turning_point", ".ending_hook")
# 同日到赌坊领账页，又到旧闸帮抬民夫: a chapter has room for two such places at most.
_ON_TO, PLACES = re.compile(r"(?:同日|同一天|当天|当日|又|再|接着|随后|然后|转身)(?:又|再)?(?:赶|跑|绕)?(?:到|去|回到|回)(?!来)[^，。；！？\n]{1,14}"), 2
_HAN = re.compile(r"[\u3400-\u9fff]+")
# 吩咐明日辰时带着这箱档去对档: what somebody is told at the end of a chapter to do on the next day.
_TOMORROW = re.compile(r"(?:明[日天早晨晚](?!白|确)|次日|翌日|第二[天日]|隔[天日])(?:[子丑寅卯辰巳午未申酉戌亥]时|一早|清早|早上|上午|午后|下午|夜里|晚上)?")


def beat_rows(beats: list[dict[str, Any]], turns: dict[str, str]) -> list[Row]:
    """A beat sheet as ``(code, label, text)``; ``turns`` are the texts its codes stand for."""
    rows = []
    for item in beats:
        bound = "；".join(turns[code] for code in item.get("covers", []) if code in turns)
        about = "；".join(part for part in (item.get("date", ""), f"这一章必须写成：{bound}" if bound else "") if part)
        rows += [
            (f"{item['number']}.{key}", f"第{item['number']}章{label}{f'（{note}）' if note else ''}", str(item[key]))
            for key, label, note in (("scene", "现场", ""), ("event", "事件", about), (*GAIN, ""), (*LEARNS, ""))
            if str(item.get(key, "") or "").strip()
        ]
    return rows


def route_rows(routes: list[dict[str, Any]]) -> list[Row]:
    rows = []
    for item in routes:
        date = f"（{item['story_date']}）" if item.get("story_date") else ""
        rows += [
            (f"{item['number']}.{key}", f"第{item['number']}章{label}{date}", str(item[key]).strip())
            for key, label in BEAT_FIELDS if str(item.get(key, "") or "").strip()
        ]
        rows += [
            (f"{item['number']}.{key}", f"第{item['number']}章{label}{date}", str(item[key]).strip())
            for key, label in ROUTE_FIELDS if str(item.get(key, "") or "").strip()
        ]
        rows += [
            (f"{item['number']}.{code}{order}", f"第{item['number']}章{label}", str(text).strip())
            for code, key, label in ROUTE_LISTS
            for order, text in enumerate(item.get(key) or [], start=1) if str(text).strip()
        ]
    return rows


def chapter_of(code: str) -> int:
    return int(code.split(".")[0])


def forbids(code: str) -> bool:
    return code.split(".")[1].startswith("avoid")


def by_chapter(rows: Iterable[Row]) -> dict[int, str]:
    """What happens in each chapter; what it must not tell belongs to another one."""
    chapters: dict[int, str] = {}
    for code, _label, text in rows:
        if not forbids(code):
            chapters[chapter_of(code)] = f"{chapters.get(chapter_of(code), '')}{text}。"
    return chapters


def _handed_around(chapters: dict[int, str], names: set[str]) -> list[str]:
    """Things that change hands in many chapters: usually one hand-over told again."""
    seen: dict[str, set[int]] = {}
    for number, text in chapters.items():
        for match in HANDED.finditer(text):
            for word in _chinese_bigrams(match["before"] or match["after"]) - names:
                seen.setdefault(word, set()).add(number)
    doubts: list[str] = []
    taken: set[tuple[int, ...]] = set()
    for word, numbers in sorted(seen.items(), key=lambda row: (-len(row[1]), row[0])):
        places = tuple(sorted(numbers))
        if len(places) < HANDED_CHAPTERS or places in taken:
            continue
        taken.add(places)
        doubts.append(f"“{word}”在第 {'、'.join(map(str, places))} 章都被交出、收走或取回，逐次核对：同一份东西只能交一次")
    return doubts[:3]


def _firsts(chapters: dict[int, str], names: set[str]) -> list[str]:
    claims = [
        (number, claim, _chinese_bigrams(claim) - names - {"第一", "一次"})
        for number, text in chapters.items() for claim in _FIRST.findall(text)
    ]
    pieces: dict[str, tuple[int, str]] = {}
    twice = []
    for number, text in chapters.items():
        for match in _FIRST_PIECE.finditer(text):
            other, earlier = pieces.setdefault(match["unit"], (number, match[0]))
            if other != number:
                twice.append(f"第 {number} 章“{match[0]}”和第 {other} 章“{earlier}”都说是第一{match['unit']}，后一处改成接着往下")
    return [
        f"第 {number} 章“{claim[:30]}”和第 {other} 章“{earlier[:30]}”都说是第一次，只能留一处"
        for position, (number, claim, words) in enumerate(claims)
        for other, earlier, known in claims[:position]
        if number != other and len(words & known) >= FIRST_WORDS
    ][:3] + twice[:1]


def _crowded(rows: Iterable[Row]) -> list[str]:
    """Chapters that run from place to place: with four errands in it none of them becomes a scene."""
    return [
        f"第 {chapter_of(code)} 章一天里跑了好几处（{'；'.join(places[:3])}）：一章只写得下一两场，留下最要紧的，其余挪到前后的章，或者拿掉"
        for code, _label, text in rows if code.endswith(".event") and len(places := _ON_TO.findall(text)) >= PLACES
    ]


def _pieces(text: str, shortest: int, longest: int) -> set[str]:
    return {
        part[place:place + size] for part in _HAN.findall(text) for size in range(shortest, longest + 1)
        for place in range(len(part) - size + 1)
    }


def _worn_out(rows: Iterable[Row], names: set[str]) -> list[str]:
    """One thing held up in chapter after chapter: the reader has seen it, and it has nothing new to say."""
    seen: dict[str, set[int]] = {}
    for code, _label, text in rows:
        if code.endswith(_SHOWN):
            for _day, start, end in reversed(find_dates(text)):
                text = f"{text[:start]}，{text[end:]}"
            for piece in _pieces(text, WORN_LENGTH, WORN_LONGEST):
                if not _chinese_bigrams(piece) & names:
                    seen.setdefault(piece, set()).add(chapter_of(code))
    doubts: list[str] = []
    said: list[str] = []
    for piece, numbers in sorted(seen.items(), key=lambda row: (-len(row[1]), -len(row[0]), row[0])):
        if len(numbers) >= WORN_CHAPTERS and not any(_chinese_bigrams(piece) & _chinese_bigrams(other) for other in said):
            said.append(piece)
            doubts.append(
                f"“{piece}”在第 {'、'.join(map(str, sorted(numbers)))} 章的转折、章末里都拿出来用：每一次都要带来新的结果，"
                "说不出新结果的那几章，换成别的事"
            )
    return doubts[:2]


def _same_endings(rows: Iterable[Row], names: set[str]) -> list[str]:
    """Chapters near each other that stop at the same spot: between them nothing has moved for the reader."""
    endings = [(chapter_of(code), text, _chinese_bigrams(text) - names) for code, _label, text in rows if code.endswith(".ending_hook")]
    groups: list[tuple[set[int], str]] = []
    for place, (number, text, words) in enumerate(endings):
        for earlier, other, known in endings[:place]:
            shared = len(words & known)
            if number - earlier > ENDINGS_APART or shared < max(SAME_WORDS, SAME_ENDING * min(len(words), len(known))):
                continue
            piece = max((part for part in _pieces(text, 3, WORN_LONGEST) if part in other), key=len, default="")
            joined = next((group for group, _said in groups if group & {number, earlier}), None)
            if joined is None:
                groups.append(({number, earlier}, piece))
            else:
                joined.update((number, earlier))
    return [
        f"第 {'、'.join(map(str, sorted(numbers)))} 章的章末停在同一处{f'（“{piece}”）' if piece else ''}：读者会觉得中间没有往前走，"
        "只留一章这样停，其余的停在那一章里刚变了的那件事上"
        for numbers, piece in sorted(groups, key=lambda row: (-len(row[0]), min(row[0])))
    ][:3]


def _same_trouble(rows: Iterable[Row]) -> list[str]:
    """Chapters in a row that are all hard for one reason: somebody stands in his way."""
    return [
        f"第 {'、'.join(map(str, run))} 章的“阻力”都是有人守着、拦着、逼着他，读者会觉得章章一样：非和谁当面争不可的那几章不动，隔一章换掉一章的“阻力”，"
        f"写那一章的事自己带着的难处（{OTHERWISE}），目标、转折、章末照旧"
        for run in runs_of_it((chapter_of(code), text) for code, _label, text in rows if code.endswith(".conflict"))
    ][:2]


def _like_titles(rows: Iterable[Row], names: set[str]) -> list[str]:
    doubts: list[str] = []
    titles: list[tuple[int, str]] = []
    for code, _label, text in rows:
        if not code.endswith(".title"):
            continue
        for number, other in titles:
            shared = max((piece for piece in _pieces(text, SAME_IN_TITLES, len(text)) if piece in other), key=len, default="")
            if text == other:
                doubts.append(f"第 {chapter_of(code)} 章和第 {number} 章的章名一样")
            elif shared and not _chinese_bigrams(shared) & names:
                doubts.append(f"第 {chapter_of(code)} 章和第 {number} 章的章名里都有“{shared}”，换掉一个")
            else:
                continue
            break
        titles.append((chapter_of(code), text))
    return doubts


def people_of(project: dict[str, Any]) -> list[list[str]]:
    """The names of everybody with a card, the lead first, and of the culprits the answers bring in."""
    return [
        names for item in project.get("characters", []) if isinstance(item, dict) and (names := names_of(item))
    ] + [[name] for name in later_people(project, 0)]


def told_early(rows: Iterable[Row], secrets: Iterable[dict[str, Any]], project: dict[str, Any]) -> list[str]:
    """Lines in which somebody watches what a later chapter is there to bring out; notes for the writer are not on stage."""
    people, known = [name for names in people_of(project)[1:] for name in names], known_words(project)
    staged = [(code, text) for code, _label, text in rows if not code.split(".")[1].startswith(tuple(key for key, _field, _name in ROUTE_LISTS))]
    return [
        f"[{code}] 第 {item['reveal_chapter']} 章才揭开“{item['question']}”，这一行已经让人看见了谜底（{seen[:60]}）：{HALF_SEEN}"
        for code, text in staged for item in secrets
        if chapter_of(code) < item["reveal_chapter"] and (seen := seen_too_soon(text, item, people, known))
    ]


def _put_off(rows: Iterable[Row], dates: dict[int, str]) -> list[str]:
    """A chapter that closes on 明日辰时, with the next one still on the same day."""
    doubts = []
    for code, _label, text in rows:
        number = chapter_of(code)
        if not code.endswith(".ending_hook") or not (said := _TOMORROW.search(text)):
            continue
        today, then = (next((day for day in reversed(parse_story_dates(dates.get(at, ""))) if day.exact), None) for at in (number, number + 1))
        if today and then and gap_days(today, then) == 0:
            doubts.append(
                f"[{code}] 说的是“{said[0]}”，第{number + 1}章写的还是{dates[number + 1]}，和这一章同一天：“{said[0]}”换成当天的时候，"
                f"要是下一章里也写了时候，两处对得上"
            )
    return doubts


def program_doubts(
    rows: list[Row], dates: dict[int, str], fixed: list[tuple[str, str]], names: set[str], project: dict[str, Any] | None = None,
    past: Iterable[tuple[int, str, str]] = (),
) -> list[str]:
    """What the program finds suspicious; the reader decides about each line.

    ``past`` are the chapters in front as ``(number, date, text)``: a deadline set there may fall due here.
    """
    chapters = by_chapter(rows)
    people = people_of(project or {})
    doubts = clock_problems(text for _code, _label, text in rows)
    dated = [(number, dates.get(number, ""), text) for number, text in chapters.items()]
    doubts += [
        f"第{number}章：{date}到{item['day']}还有{item['right']}，不是{item['said']}"
        for number, date, text in dated for item in day_slips(text, date)
    ]
    doubts += [
        f"第{number}章：{date}是{item['season']}，这时候没有“{item['said']}”：换成这个时令会有的麻烦，写到它的章名和别的行一起改"
        for number, date, text in dated for item in season_slips(project or {}, text, date)[:1]
    ]
    doubts += _put_off(rows, dates)
    doubts += countdown_doubts(dated, fixed) + unanswered([*past, *dated], people, min(chapters, default=0))
    doubts += unearned(chapters) + out_of_custody(chapters, people)
    doubts += _crowded(rows)
    doubts += _firsts(chapters, names) + _handed_around(chapters, names) + _worn_out(rows, names)
    doubts += _same_endings(rows, names) + _same_trouble(rows)
    doubts += told_twice([(chapter_of(code), text) for code, _label, text in rows if code.endswith(_HAPPENS)], names)
    doubts += [
        f"第 {number} 章里{'、'.join(found)}，说的是不是这个人" for number, text in chapters.items()
        if project and (found := unnamed_people(project, text))
    ]
    doubts += _like_titles(rows, names)
    return list(dict.fromkeys(doubts))[:MAX_DOUBTS]
