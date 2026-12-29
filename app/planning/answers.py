"""Settle who stands behind each mystery before anything is built on the answer.

The bible writes its answers in one breath with everything else, and an
office slips in where a person belongs: 宇字塘段长与闸官 pushed the hero, and
宇字塘段长 is the woman who helps him for thirty chapters.  Every volume then
follows that answer.  So each answer is judged on its own: who did it, why,
how and in which chapter it comes out.  The program knows which office belongs
to whom and refuses an answer that names only the office, and it refuses one
that makes a culprit of somebody the author clears.  One deed has one doer:
where the pages are torn out by 陆五 in one answer and by 韩敬斋 in the next, the
judge is asked once more.  So it is where one answer names the man another
answer keeps back for ten chapters more: both come out together.  Why he did
it stays with the answer, or the man
who had tried everything else first is left with 怕旧事翻出来.  A culprit the
ending says nothing about gets a sentence in it, or nobody ever hears of him
again.  And the day a book has counted down to answers one question.  A boy
emperor who cannot speak lifted his hands before all the court at last, and the
chapter turned on something else: a servant girl was found out to be deaf there,
because that was where most people were looking.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_ANSWERS_PROMPT
from app.planning.schedule import chapter_days, climax_chapter, last_fixed_day
from app.planning.sides import cast_lines, cleared_lines, cleared_people, names_of
from app.planning.validation import _chinese_bigrams
from app.story.calendar import days_outside, find_dates
from app.story.core_facts import CHOICE

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

_CLAUSE_END = re.compile(r"[，,。；;、：:（(\s]")
_SENTENCE = re.compile(r"[^。；！？\n]+")
_ENDED = re.compile(r"[^。！？\n]+[。！？\n]*")
# 十一岁, 敲了四十年潮鼓 say something about a person, but do not name one.
_NO_TITLE = re.compile(r"[岁年\d]|人物|主角|角色")
_CHINESE = re.compile(r"[\u4e00-\u9fff]+")
TITLE_LENGTH = (3, 12)
TRUTH_LENGTH = (12, 160)
FATE_LENGTH, WHY_LENGTH = (6, 60), (8, 160)
# 另外半块在谁手里，就是谁约他上的台: how the author lets a reader tell who it was.
_TELLTALE = re.compile(r"[^，,。；;！？\n]{2,20}在谁(?:的?手[里上]|身上|那里|家里?)[，,]?(?:那?就是|便是)谁[^，,。；;！？\n]{2,24}")
TRIES = 2
# With so many mysteries one of them has to be answered while half of the book is still ahead.
MANY_ANSWERS = 4
# What one person does once in one affair, as an answer words it.
_DEEDS = {
    "撕": re.compile(r"撕(?!心|破脸)"), "推人": re.compile(r"推(?:[下落倒]|了下)"), "烧": re.compile(r"烧[掉毁了]"),
    "约人": re.compile(r"约[^，,。；;]{1,8}[上到去来见]"), "签字": re.compile(r"签[字了下]"),
}
_DONE_BY = r"[^，,。；;]{0,16}?的(?:人)?就?是"
# What is done to somebody.  That he kept a thing to himself is no such deed: everybody in a book does.
_HARMS = re.compile(
    r"推(?:[下落倒]|了下)|撕(?!心|破脸)|烧[掉毁了]|杀|[勒掐淹打逼]死|(?<![厉受要])害(?!怕|病|臊|羞|处)|下[了]?毒|灭[口证]|毁|嫁祸|栽赃|诬|陷|告[密发]|出卖|偷|调包|换掉|涂改|篡|伪造"
)
# 钟四娘与冯七合谋 accuses her; 钟四娘发现冯七与人合谋 does not.
_PLOT = r"[^，,。；;]{0,12}?(?:合谋|同谋|串通|联手|指使|主使|授意)"
_ONLOOKER = re.compile(r"发现|看见|撞见|知道|识破|揭|指认|怀疑|听|被|遭|逼")
_WHO = re.compile(r"谁|什么人|哪个人|何人")
_HOLDER = re.compile(r"在谁(?:的?手[里上]|身上|那里|家里?)|谁拿着")
# One answer may follow from the other for a chapter or two; for longer the people in the book look like fools.
SOON_AFTER = 2
# So much of the author's sign makes a question the one it speaks of.
OF_THE_SIGN = 2
# 六月三十上门那天 in the scene of an answer is wrong as soon as the answer moves to another chapter.
_DAY = re.compile(r"[正一二三四五六七八九十冬腊]月[初十廿卅一二三四五六七八九]")
# So many words of the last fixed day stand in the question that is asked about it.
OF_THAT_DAY = 3
# 死了多少人: what is counted, and the figures an answer has for it.
_HOW_MANY, _FIGURE = re.compile(r"(?:多少|几)([^\s，。、？?！!的了]{1,2})"), "[一二两三四五六七八九十百千万零〇\\d]{2,}"

_TEXT = {"type": "string"}
ANSWERS_SCHEMA = object_schema({
    "answers": {
        "type": "array",
        "items": object_schema(
            {
                "number": {"type": "integer"},
                "people": {"type": "array", "items": object_schema(
                    {"name": _TEXT, "identity": _TEXT, "harm": {"type": "boolean"}, "why": _TEXT, "fate": _TEXT},
                )},
                "problem": _TEXT, "truth": _TEXT, "reveal": _TEXT, "chapter": {"type": "integer"},
            },
            ["number", "people", "truth", "reveal"],
        ),
    },
})


def titles(project: dict[str, Any]) -> dict[str, list[str]]:
    """What a card calls its person before the first comma: ``{宇字塘段长: [钟四娘]}``.

    A title two cards share names nobody and is left out.
    """
    found: dict[str, list[str]] = {}
    shared: set[str] = set()
    for item in project.get("characters", []):
        if not isinstance(item, dict) or not (names := names_of(item)):
            continue
        for key in ("role", "description"):
            title = _CLAUSE_END.split(str(item.get(key, "") or "").strip(), maxsplit=1)[0]
            if not TITLE_LENGTH[0] <= len(title) <= TITLE_LENGTH[1] or _NO_TITLE.search(title):
                continue
            if any(name in title for name in names):
                continue
            if found.get(title, names) != names:
                shared.add(title)
            found[title] = names
    return {title: names for title, names in found.items() if title not in shared}


def _bare_titles(project: dict[str, Any], text: Any) -> dict[str, str]:
    """``{title: name}`` for every title in a sentence that does not say whose it is."""
    known = titles(project)
    return {
        title: names[0]
        for sentence in _SENTENCE.findall(str(text or ""))
        for title, names in known.items()
        if title in sentence and not any(name in sentence for name in names)
    }


def unnamed_people(project: dict[str, Any], text: Any) -> list[str]:
    """``“宇字塘段长”就是钟四娘`` for every bare title in the text."""
    return [f"“{title}”就是{name}" for title, name in _bare_titles(project, text).items()]


def _own_name(name: str, identity: str) -> str:
    """冯七 for 闸官冯七, when the identity says 闸官 as well."""
    if not _CHINESE.fullmatch(name):
        return name
    return next((name[cut:] for cut in range(len(name) - 2, 1, -1) if name[:cut] in identity), name)


def _newcomers(project: dict[str, Any], people: Any, truth: str) -> list[dict[str, str]]:
    """The guilty whom neither a card nor the author's text knows; they have to be met before they are unmasked."""
    known = {name for item in project.get("characters", []) if isinstance(item, dict) for name in names_of(item)}
    author = f"{project.get('production_spec', '')}{project.get('premise', '')}"
    rows: list[dict[str, str]] = []
    for item in people if isinstance(people, list) else []:
        if not isinstance(item, dict) or item.get("harm") is not True:
            continue
        identity = str(item.get("identity", "") or "").strip()
        name = _own_name(str(item.get("name", "") or "").strip(), identity)
        if not 2 <= len(name) <= 6 or name not in truth or name in author:
            continue
        if not any(name in other or other in name for other in known):
            rows.append({"name": name, "identity": identity[:40]})
    return rows


def with_fates(ending: str, fates: Iterable[tuple[list[str], str]]) -> str:
    """The ending with a sentence for every culprit it says nothing about, right behind the day of the climax.

    ``fates`` are ``(names of one person, what becomes of them)``.
    """
    sentences = _ENDED.findall(ending)
    # Two answers about one man each say what becomes of him; he is punished once, and the fuller sentence stays.
    missing: dict[str, str] = {}
    for names, text in fates:
        if not any(name in ending for name in names):
            missing[names[0]] = max(missing.get(names[0], ""), text or "", key=len)
    told = [f"{(text or f'{name}为自己做过的事受到追究').rstrip('。；！？')}。" for name, text in missing.items()]
    return "".join([*sentences[:1], *told, *sentences[1:]])


def _guilty(people: Any, truth: str) -> list[tuple[str, dict[str, Any]]]:
    """``(name, entry)`` of everybody who does harm in this answer."""
    rows = []
    for item in people if isinstance(people, list) else []:
        if not isinstance(item, dict) or item.get("harm") is not True:
            continue
        name = _own_name(str(item.get("name", "") or "").strip(), str(item.get("identity", "") or ""))
        if 2 <= len(name) <= 6 and name in truth:
            rows.append((name, item))
    return rows


def _doer(truth: str, deed: re.Pattern[str], names: list[str]) -> str:
    """Who does it: the guilty name that stands last before the deed, or the one it is said to be."""
    if not (match := deed.search(truth)):
        return ""
    for name in names:
        if re.match(_DONE_BY + re.escape(name), truth[match.end():]):
            return name
    before = truth[:match.start()]
    return max((name for name in names if name in before), key=before.rfind, default="")


def two_doers(rows: dict[int, dict[str, Any]]) -> list[str]:
    """Deeds that two answers lay at two people's doors."""
    lines = []
    for deed, pattern in _DEEDS.items():
        found: dict[str, tuple[int, str]] = {}
        for number, row in sorted(rows.items()):
            truth = str(row.get("truth", "") or "")
            if name := _doer(truth, pattern, [name for name, _item in _guilty(row.get("people"), truth)]):
                found.setdefault(name, (number, truth))
        if len(found) > 1:
            lines.append("；".join(f"第 {number} 条里“{deed}”的是{name}（{truth[:60]}）" for name, (number, truth) in found.items()))
    return lines


def told_by_another(
    rows: dict[int, dict[str, Any]], questions: list[str], chapters: dict[int, int], signs: list[str]
) -> list[tuple[int, int, str]]:
    """``(earlier, later, name)`` for every answer that names whom a later question asks for.

    Who holds the other half of the tally came out in chapter 15 and who pushed
    him in chapter 27, and the author had written that they are one man: for
    twelve chapters nobody in the book may see what every reader knows.
    """
    truths = {number: str(rows.get(number, {}).get("truth", "") or "") for number in chapters}
    guilty = {number: [name for name, _item in _guilty(rows.get(number, {}).get("people"), truth)] for number, truth in truths.items()}
    found = []
    for later, earlier in ((later, earlier) for later in chapters for earlier in chapters if 0 < chapters[earlier] < chapters[later] - SOON_AFTER):
        if not _WHO.search(questions[later - 1]):
            continue
        asked, told = questions[later - 1] + truths[later], questions[earlier - 1]
        by_sign = _HOLDER.search(told) and any(
            all(len(_chinese_bigrams(sign) & _chinese_bigrams(part)) >= OF_THE_SIGN for part in (told, asked)) for sign in signs
        )
        # 是谁推的 is not answered by who tore out the pages, though one man did both; whoever called him up there is another matter.
        deeds = [deed for deed, pattern in _DEEDS.items() if pattern.search(questions[later - 1])] or list(_DEEDS)
        deeds += ["约人"] if "推人" in deeds else []
        for name in guilty[later]:
            same_deed = any(
                name == _doer(truths[later], _DEEDS[deed], guilty[later]) == _doer(truths[earlier], _DEEDS[deed], guilty[earlier]) for deed in deeds
            )
            if name in guilty[earlier] and (by_sign or same_deed):
                found.append((earlier, later, name))
                break
    return found


def figures_told_early(questions: list[str], texts: dict[int, str], chapters: dict[int, int]) -> list[tuple[int, int, str]]:
    """``(earlier, later, figure)``: answers with the figure in them that a later one is there to settle.

    The missing pages said 一百一十八 in chapter twelve; when the woman who had
    counted the dead laid her knots on the table in chapter twenty, everybody
    knew the number.
    """
    found = []
    for later, question in enumerate(questions, start=1):
        if not (counted := _HOW_MANY.search(question)):
            continue
        figures = dict.fromkeys(re.findall(rf"({_FIGURE})[{re.escape(counted[1])}]", texts.get(later, "")))
        for earlier, text in texts.items():
            if 0 < chapters.get(earlier, 0) < chapters.get(later, 0):
                found += [(earlier, later, figure) for figure in figures if figure in re.findall(_FIGURE, text)]
    return found


def _on_that_day(text: str, day: dict[str, str]) -> bool:
    """Whether something happens there: 太庙上她跟着比 does, and 学到能读懂祭文，因为正月十五要他自己说 does not."""
    places = {day["event"][at : at + 2] for at in range(len(day["event"]) - 1)}
    return any(re.search(rf"{re.escape(word)}(?:上|里|中|当[天日场]|那[天日]|大?殿)", text) for word in places if _CHINESE.fullmatch(word)) or any(
        re.search(rf"{re.escape(text[start:end])}(?:当?[天日]?[，、]|当[天日]|那[天日])", text) for date, start, end in find_dates(text)
        if date.exact and days_outside(text[start:end], day["date"]) == 0
    )


def _asked_of_that_day(questions: list[str], chapters: dict[int, int], day: dict[str, str]) -> int:
    """The number of the question that is about the last fixed day; 0 when none is."""
    words = _chinese_bigrams(f"{day['date']}{day['event']}")
    about = {number: len(words & _chinese_bigrams(questions[number - 1])) for number in chapters}
    own = max(chapters, key=lambda number: (about[number], -number), default=0)
    return own if own and about[own] >= OF_THAT_DAY else 0


def great_day(project: dict[str, Any], answers: list[dict[str, Any]]) -> tuple[int, Callable[[str], bool], str]:
    """``(chapter, there, question)``: the chapter of the last great scene of the book, whether a line tells of that day, and the mystery
    that asks how it goes, when there is one."""
    total, day = _chapters(project), _last_day(project)
    chapters = {number: chapter for number, item in enumerate(answers, start=1) if (chapter := int(item.get("reveal_chapter") or 0))}
    own = _asked_of_that_day([str(item.get("question", "")) for item in answers], chapters, day) if day["date"] else 0
    chapter = chapters[own] if own else climax_chapter(total) if total else 0
    return chapter, lambda text: bool(day["date"]) and _on_that_day(text, day), str(answers[own - 1].get("question", "")) if own else ""


def crowded_day(rows: dict[int, dict[str, Any]], questions: list[str], chapters: dict[int, int], total: int, day: dict[str, str]) -> tuple[int, list[int]]:
    """``(answer, others)``: whose the book's last fixed day is, and which other answers come out on it as well; ``(0, [])`` when none do."""
    if not day.get("date") or not total or not chapters:
        return 0, []
    words = _chinese_bigrams(f"{day['date']}{day['event']}")
    told = {number: f"{rows.get(number, {}).get('truth', '')}{rows.get(number, {}).get('reveal', '')}" for number in chapters}
    own = _asked_of_that_day(questions, chapters, day)
    peak = chapters[own] if own else climax_chapter(total)
    there = [number for number in chapters if chapters[number] == peak or chapters[number] > peak and _on_that_day(told[number], day)]
    if len(there) < 2:
        return 0, []
    own = own if own in there else max(there, key=lambda number: (len(words & _chinese_bigrams(told[number])), -number))
    return own, [number for number in there if number != own]


def fates_of(people: Any, truth: str, aliases: dict[str, list[str]]) -> list[tuple[list[str], str]]:
    """``(names of one person, what becomes of them)`` for everybody who does harm in this answer."""
    rows = []
    for name, item in _guilty(people, truth):
        names = next((known for known in aliases.values() if name in known), [name])
        fate = str(item.get("fate", "") or "").strip()
        usable = FATE_LENGTH[0] <= len(fate) <= FATE_LENGTH[1]
        rows.append((names, fate if usable and name in fate else f"{name}{fate}" if usable else ""))
    return rows


def reasons_of(people: Any, truth: str, aliases: dict[str, list[str]]) -> dict[str, str]:
    """``{name on the card: why he did it}`` for everybody who does harm in this answer."""
    rows: dict[str, str] = {}
    for name, item in _guilty(people, truth):
        why = str(item.get("why", "") or "").strip().rstrip("。；")
        if WHY_LENGTH[0] <= len(why) <= WHY_LENGTH[1]:
            rows[next((card for card, names in aliases.items() if name in names), name)] = why
    return rows


def _accused(row: dict[str, Any], cleared: dict[str, dict[str, str]], aliases: dict[str, list[str]]) -> tuple[list[str], list[str]]:
    """``(made guilty, only named)``: the people the author clears, whom this answer accuses or names without saying what they did."""
    truth = str(row.get("truth", "") or "")
    judged = {str(item.get("name", "")).strip(): item for item in row.get("people", []) if isinstance(item, dict)}
    found, unsaid = [], []
    for person in cleared:
        names = aliases.get(person, [person])
        entries = [item for name, item in judged.items() if any(own in name for own in names)]
        plots = [match[0] for name in names for match in re.finditer(re.escape(name) + _PLOT, truth)]
        if any(item.get("harm") is True for item in entries) or any(not _ONLOOKER.search(plot) for plot in plots):
            found.append(f"{person}被写成了做这件事的人，可作者写的是“{cleared[person]['quote']}”，换成另一个人")
        elif not entries and any(name in truth for name in names):
            unsaid.append(f"truth 提到{person}，people 里没有写他在这件事里做了什么")
    return found, unsaid


def _not_guilty(row: dict[str, Any], question: str, cleared: dict[str, dict[str, str]], aliases: dict[str, list[str]]) -> None:
    """Take ``harm`` back from the author's own people where the answer lays nothing at their door.

    皇帝念不出祭文怎么办 is answered by what the emperor and the girl do together.  He has hidden something from everybody, so the
    model called him one of those who did harm, twice, and the whole explanation was sent back until nothing was left of it.
    Where somebody is looked for, what stands in ``harm`` is the answer, and stays.
    """
    if _WHO.search(question) or any(pattern.search(question) for pattern in _DEEDS.values()):
        return
    truth, everybody = str(row.get("truth", "") or ""), [name for names in aliases.values() for name in names]
    for item in row.get("people") or []:
        names = next((aliases.get(person, [person]) for person in cleared if isinstance(item, dict) and any(
            own in str(item.get("name", "")) for own in aliases.get(person, [person])
        )), [])
        if names and item.get("harm") is True and _doer(truth, _HARMS, everybody) not in names:
            item["harm"] = False


def names_by_card(project: dict[str, Any]) -> dict[str, list[str]]:
    return {names[0]: names for item in project.get("characters", []) if isinstance(item, dict) and (names := names_of(item))}


def check_answers(
    project: dict[str, Any], answers: list[dict[str, Any]], cleared: dict[str, dict[str, str]]
) -> Callable[[dict[str, Any]], None]:
    aliases, asked = names_by_card(project), []

    def validate(result: dict[str, Any]) -> None:
        """That somebody is only named is asked about once: 穆珩高热一夜后失声 in what the old servant knows is worth no explanation."""
        rows = by_number(result)
        for number, answer in enumerate(answers, start=1):
            truth = str(rows.get(number, {}).get("truth", "") or "").strip()
            if not TRUTH_LENGTH[0] <= len(truth) <= TRUTH_LENGTH[1]:
                raise ValueError(f"第 {number} 条谜底没有给出结论：{answer['question']}")
            if doubts := unnamed_people(project, truth):
                raise ValueError(
                    f"第 {number} 条谜底里{'、'.join(doubts)}：真是这个人做的就写名字，不是就另写一个人的名字和身份"
                )
            _not_guilty(rows[number], str(answer["question"]), cleared, aliases)
            accused, unsaid = _accused(rows[number], cleared, aliases)
            if accused or unsaid and not asked:
                asked.extend(unsaid)
                raise ValueError(f"第 {number} 条谜底：{'；'.join([*accused, *unsaid])}")
    return validate


def by_number(result: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {
        int(item["number"]): item for item in result.get("answers", [])
        if isinstance(item, dict) and str(item.get("number", "")).strip().isdigit()
    }


def telltales(text: Any) -> list[str]:
    """Where the author says by what a person will be known: 另外半块在谁手里，就是谁约他上的台."""
    return list(dict.fromkeys(_TELLTALE.findall(str(text or ""))))


# 另外, 那, 剩下的 only point at the thing.
_POINTING = re.compile(r"^(?:另外|另|剩下|其余|余下|那|这|此)的?")


def telltale_things(text: Any) -> list[str]:
    """What such a person has in his hands, by its last two characters: 半块 of 另外半块在谁手里."""
    things = (_POINTING.sub("", sign.partition("在谁")[0])[-2:] for sign in telltales(text))
    return list(dict.fromkeys(thing for thing in things if len(thing) == 2))


def _doubts(project: dict[str, Any], answers: list[dict[str, Any]], cleared: dict[str, dict[str, str]]) -> list[str]:
    """What the program sees in the first answers: whose office stands there, and whether the author clears them."""
    lines = []
    for number, item in enumerate(answers, start=1):
        for title, name in _bare_titles(project, item["truth"]).items():
            lines.append(
                f"- 第 {number} 条写的“{title}”是{name}的职务，写的时候没有认出来。作者写明{name}是清白的："
                f"这一条里害人、灭证、瞒人的事不是{name}做的，换成另一个人；只有受害、作证的地方才写{name}"
                if name in cleared else
                f"- 第 {number} 条写的“{title}”是{name}的职务：真是这个人做的就写名字，不是就换成另一个人"
            )
    total, lead = _chapters(project), next(iter(names_by_card(project).values()), [])
    for number, item in enumerate(answers, start=1):
        chapter, asked = int(item.get("reveal_chapter") or 0), str(item["question"])
        if 0 < chapter * 2 < total and CHOICE.search(asked) and any(name in asked for name in lead):
            lines.append(
                f"- 第 {number} 条问的是主角自己肯不肯的事，初定在第 {chapter} 章，全书 {total} 章，太早：前半本就说完，"
                "后面没有东西可等。放到后半，离他最后那个决定不远的地方"
            )
    if late := _nothing_early((int(item.get("reveal_chapter") or 0) for item in answers), total):
        lines.append(f"- {late}")
    for sign in telltales(project.get("production_spec", "") or project.get("premise", "")):
        lines.append(f"- 作者给了认人的记号：“{sign}”。哪一条谜底写这样东西丢了、被别人捡走、转到了别人手里，就改成到揭开时还在他手里")
    return lines


def _nothing_early(chapters: Iterable[int], total: int) -> str:
    """Every answer kept for the second half: fifteen chapters that only ask and never tell."""
    named = [chapter for chapter in chapters if chapter]
    if len(named) < MANY_ANSWERS or not total or any(chapter * 2 <= total for chapter in named):
        return ""
    return (
        f"{len(named)} 条谜团都排在后半本才揭开（第 {'、'.join(str(chapter) for chapter in sorted(named))} 章，全书 {total} 章）："
        f"前半本一个答案都没有。挑最小的、说破了也不妨碍别条的一条，放到第 {round(total / 3)}-{total // 2} 章之间揭开，说破的同时带出一个更大的疑问；"
        "问主角自己肯不肯说的那一条不算"
    )


def _still_open(rows: dict[int, dict[str, Any]], answers: list[dict[str, Any]], total: int, signs: list[str], day: dict[str, str]) -> str:
    """What the judge has to look at once more; ``""`` when his answers can stand."""
    parts, chapters = [], _chapters_of(rows, answers, total)
    if split := two_doers(rows):
        parts.append(
            "\n【上一次的结论里，同一件事写成了两个人做的】\n" + "\n".join(f"- {line}" for line in split)
            + "\n是同一件事，就定下一个人，每一条里都改成他；真是两件事，就各自写清楚是哪一件。"
        )
    early = told_by_another(rows, [str(item["question"]) for item in answers], chapters, signs)
    if early:
        parts.append(
            "\n【上一次的结论里，一条先说破了另一条】\n" + "\n".join(
                f"- 第 {one} 条（第 {chapters[one]} 章）一揭开，读者就知道第 {other} 条（第 {chapters[other]} 章）问的是{name}，"
                "后面的人物却还得装作不知道" for one, other, name in early
            )
            + "\n两条放到同一章揭开；要早一点给读者东西，前面就只写到有人起疑，不写明是谁。reveal 也照新的那一章写。"
        )
    own, others = crowded_day(rows, [str(item["question"]) for item in answers], chapters, total, day)
    # What has to come out together with it has just been said above.
    if others := [number for number in others if not any({number, own} == {one, other} for one, other, _name in early)]:
        parts.append(
            f"\n【上一次的结论里，别的谜底也挤在{day['date']}那一天揭开】\n- 那一天是第 {own} 条的（{answers[own - 1]['question']}）\n" + "\n".join(
                f"- 第 {number} 条（{answers[number - 1]['question']}）也写在那一天、那个地方" for number in others
            )
            + f"\n读者等那一天，等的是第 {own} 条，同一场里再揭开别的，两头都写不透。挤进来的换一天、换一个场面、换一件事揭开：早几章，成了主角那天那样选的一个缘故；"
            f"或者晚一两章，写成那天的后果，那时主角还能替他做一件事。truth、reveal、chapter 一起改，写明在哪里、凭什么看出来，不再写在那一天。第 {own} 条的 truth 里也只留它自己。"
        )
    told = {number: f"{row.get('truth', '')}{row.get('reveal', '')}" for number, row in rows.items()}
    if figures := figures_told_early([str(item["question"]) for item in answers], told, chapters):
        parts.append(
            "\n【上一次的结论里，数目说早了】\n" + "\n".join(
                f"- 第 {one} 条（第 {chapters[one]} 章）里已经写着“{figure}”，第 {other} 条（第 {chapters[other]} 章）问的正是多少" for one, other, figure in figures
            )
            + "\n前一条的 truth 和 reveal 里拿掉这个数，只写到看得出少了什么、有人不想让人看见什么；多少留给后一条。只是有人这么说、本来人人听过的数可以留，写明是谁说的。"
        )
    if late := _nothing_early(chapters.values(), total):
        parts.append(f"\n【上一次的结论里，揭开的时候排得不匀】\n- {late}")
    return "".join(parts)


def _frame(project: dict[str, Any], bible: dict[str, Any]) -> str:
    """How long the book is, where its last fixed day falls, and how it ends."""
    total = _chapters(project)
    fixed = project.get("planning", {}).get("fixed_dates", [])
    day = f"{fixed[-1].get('date', '')}（{fixed[-1].get('event', '')}）" if fixed else "高潮"
    length = f"全书 {total} 章，{day}大约在第 {climax_chapter(total)} 章，后面几章写它的后果。" if total else ""
    days = chapter_days(fixed, total)
    return "\n".join(part for part in (
        length, f"章数和日子大约这样对应：{days}" if days else "",
        f"主线：{bible['main_plot']}" if bible.get("main_plot") else "", f"结局：{bible['ending_state']}" if bible.get("ending_state") else "",
    ) if part)


def _last_day(project: dict[str, Any]) -> dict[str, str]:
    """The last of the author's fixed days, ``{"date", "event"}``; empty strings when the book has none."""
    fixed = project.get("planning", {}).get("fixed_dates", [])
    date = last_fixed_day(fixed)
    return {"date": date, "event": next((str(item.get("event", "") or "") for item in fixed if str(item.get("date", "")) == date), "")}


def _chapters(project: dict[str, Any]) -> int:
    return int(project.get("narrative", {}).get("target_chapters", 0) or 0)


def _chapter(row: dict[str, Any], total: int, before: Any) -> int:
    """The chapter a judged answer names, or the one it had."""
    named = row.get("chapter")
    return named if isinstance(named, int) and not isinstance(named, bool) and 1 <= named <= total else int(before or 0)


def _chapters_of(rows: dict[int, dict[str, Any]], answers: list[dict[str, Any]], total: int) -> dict[int, int]:
    return {number: _chapter(rows.get(number, {}), total, item.get("reveal_chapter")) for number, item in enumerate(answers, start=1)}


async def settle_answers(
    project: dict[str, Any], bible: dict[str, Any], completion: Completion, affair: dict[str, Any] | None = None
) -> tuple[dict[str, Any], list[str]]:
    """``(bible, notes)`` with every answer judged; a failed call leaves the answers as they were.

    ``affair`` is what was thought out before the bible: the past the answers
    come from, and whom the author clears.
    """
    raw = bible.get("mystery_answers") if isinstance(bible.get("mystery_answers"), list) else []
    answers = [item for item in raw if isinstance(item, dict) and item.get("question") and item.get("truth")]
    if not answers:
        return bible, []
    notes: list[str] = []
    affair = affair or {}
    try:
        cleared = affair["cleared"] if affair.get("cleared") else await cleared_people(project, completion)
    except Exception as exc:  # noqa: BLE001 - the answers are judged without the list
        cleared = {}
        notes.append(f"没有分清人物各站在哪一边：{str(exc)[:120]}")
    author = author_block(project, project.get("production_spec", "") or project.get("premise", ""), 12000, 4000)
    listed = "\n".join(
        f"{number}. 问：{item['question']}\n   初步的答案：{item['truth']}\n   怎样揭开：{item.get('reveal', '')}"
        + (f"\n   初定在第 {item['reveal_chapter']} 章揭开" if item.get("reveal_chapter") else "")
        for number, item in enumerate(answers, start=1)
    )
    signs = telltales(project.get("production_spec", "") or project.get("premise", ""))
    doubts, frame = _doubts(project, answers, cleared), _frame(project, bible)
    context = "\n".join(part for part in (
        author,
        f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
        f"【人物表】\n{cast_lines(project)}",
        f"【作者写明清白的人】\n{cleared_lines(cleared)}" if cleared else "",
        f"【全书的长短和结局】\n{frame}" if frame else "",
        f"【先单独想好的旧事，各条谜底都从它来】\n{affair['past']}" if affair.get("past") else "",
        f"【初步写好的谜底】\n{listed}",
        "【程序对照原文和人物表找到的】\n" + "\n".join(doubts) if doubts else "",
    ) if part)
    result: dict[str, Any] = {}
    for attempt in range(1, TRIES + 1):
        try:
            result, _warnings = await completion(
                project.get("settings", {}),
                [{"role": "system", "content": DIRECTOR_ANSWERS_PROMPT}, {"role": "user", "content": context}],
                temperature=0.2, max_tokens=800 + 440 * len(answers), timeout_seconds=240, workload="planning",
                schema=ANSWERS_SCHEMA, validate=check_answers(project, answers, cleared), think=CHECK,
            )
            if attempt == TRIES or not (still_open := _still_open(by_number(result), answers, _chapters(project), signs, _last_day(project))):
                break
            context += still_open
        except Exception as exc:  # noqa: BLE001 - the book can be planned on the first answers
            if result:
                break  # asked again only for these points: what it said first still stands
            if attempt == TRIES:
                return bible, [*notes, f"谜底没有逐条核对，照原来的继续：{str(exc)[:200]}", *(f"请留意：{line[2:]}" for line in doubts)]
            context += f"\n【上一次的结论没有通过检查】\n{str(exc)[:400]}"
    judged = by_number(result)
    settled = []
    fates: list[tuple[list[str], str]] = []
    reasons: dict[str, str] = {}
    aliases = names_by_card(project)
    lead = next(iter(aliases), "")
    chapters = _chapters_of(judged, answers, _chapters(project))
    for one, other, name in told_by_another(judged, [str(item["question"]) for item in answers], chapters, signs):
        chapters[one], held = max(chapters[one], chapters[other]), answers[other - 1]["question"]
        if _DAY.search(str(judged[one].get("reveal", "") or "")):
            judged[one] = {**judged[one], "reveal": f"和“{held}”在同一章揭开"}
        notes.append(f"谜底“{answers[one - 1]['question']}”挪到第 {chapters[one]} 章，和“{held}”一起揭开：说破了它，读者就知道后一条问的是{name}")
    for number, item in enumerate(answers, start=1):
        row = judged[number]
        truth = str(row["truth"]).strip()
        ends = fates_of(row.get("people"), truth, aliases)
        settled.append({
            **item, "truth": truth, "reveal": str(row.get("reveal", "") or "").strip() or item.get("reveal", ""),
            "reveal_chapter": chapters[number],
            "newcomers": _newcomers(project, row.get("people"), truth), "fates": [text for _names, text in ends if text],
        })
        fates += ends
        for name, why in reasons_of(row.get("people"), truth, aliases).items():
            if name != lead:
                # Two answers about one man each say why; the fuller sentence stays.
                reasons[name] = max(reasons.get(name, ""), why, key=len)
        problem = str(row.get("problem", "") or "").strip().rstrip("。")
        if truth != str(item["truth"]).strip() and problem:
            notes.append(f"谜底“{item['question']}”改过：{problem[:80]}。现在是：{truth[:100]}")
    ending = str(bible.get("ending_state", "") or "")
    # The past and its signs were thought out around whoever did it; for another culprit there are others.
    known = {name for names in affair.get("doers") or [] for name in names}
    another = [names[0] for names, _text in fates if names[0] != lead and not known.intersection(names)]
    return {
        **bible, "mystery_answers": settled, "ending_state": with_fates(ending, fates) if ending else ending,
        "reasons": [f"{name}：{why}" for name, why in reasons.items()],
        **({key: type(bible[key])() for key in ("past", "signs") if another and key in bible}),
    }, notes
