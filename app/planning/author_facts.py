"""Carry the author's own sentences into every planning step.

The opening brief is a rewrite of the author's idea, and every later step used
to work from that rewrite.  A blind eye, a two-piece tally or a due date was
gone before the first character card existed, and nothing downstream could
notice.  Here the idea is cut into numbered sentences, the model only says
which sentence belongs to which person, rule, mystery or date, and the
sentences themselves are copied.  A fact is never retyped by a model.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.story.calendar import find_dates
from app.story.memory import lexical_similarity, terms

MAX_UNITS = 240
MAX_PEOPLE = 16
MAX_RULES = 14
MAX_MYSTERIES = 8
_NEVER_TOLD = re.compile(
    r"没有?[跟对向和][^，。；]{0,6}[说提讲]|谁[也都]没[告说提讲]|没有?告诉|从[没未]有?[跟对向和]?[^，。；]{0,6}[说提讲]"
    r"|只有[他她](?:自己)?(?:一个人)?(?:知道|晓得|清楚|明白)"
)
MAX_LIMITS = 6
# 再也说不出话, 治不好, 回不去: nobody has to be asked whether the author means it for good.
_NEVER_AGAIN = re.compile(r"再也[^，。；！？]{0,6}(?:不能|不了|不出|不到|不见|不着|不动|不起|无法|没法)|[治医]不好|好不了|回不去")
# The clause that says what somebody has lost, out of a sentence that also gives his age and his office.
_LACKS = re.compile(r"[不无](?:能|会|见|出|了|到|动|起|清|得|住|着|法|好|去)|没法|没有办法|再也|瞎|盲|聋|哑|瘸|跛|断|残|废|缺|坏")
# 不许进宫 is a rule, people in the book may break it at a price; 背上的伤还没有结痂 will heal, and so will 至少两个月握不了笔.
_NOT_FOR_GOOD = re.compile(r"不许|不准|不得|禁止|按律|犯法|有罪|还没|尚未|刚|暂时|眼下|至少|个月|[日天]前")
# What he can do no more, said as somebody would see him do it.  Speech, hearing and sight are named outright: what a man says
# with his hands is said as well, and it is not what he has lost.
_SENSES = (
    (re.compile(r"说不[出了](?!口)|[不没][能会]?说话|哑|失[声语]|发不出声|开不了口"), "出声说话"),
    (re.compile(r"听不[见到清]|聋|失聪"), "听见声音"),
    (re.compile(r"看不[见到清]|瞎|盲|失明"), "看见东西"),
    (re.compile(r"瘫|[走站]不[了动起]|下不了床"), "自己走路"),
)
_ONE_SIDE = re.compile(r"([左右])(?:边|侧|面)?的?(?:那只|一只|只)?([眼耳手])")
_NOT_ABLE = re.compile(r"([\u3400-\u9fff])不([了出到见着动起住得去清回上下来开成])([\u3400-\u9fff]{0,4})")
_NO_MORE = re.compile(r"再也(?:不能|不会|不得|没法|无法|没有办法)([\u3400-\u9fff]{2,8})")
# 听不见, 哑, 瞎: somebody who is like that on the first page is so on the last, unless the author says it will be better.
_LASTING = re.compile(r"[听看]不见(?=[，。；、！？]|$)|(?<![沙嘶子音])哑(?![口然谜火])|(?<!欲)聋(?!作)|瞎(?![说猜忙编扯话])|失[明聪语]|瘫")
_FEIGNED = re.compile(r"装(?:作|成|着)?(?:听不|看不|说不|聋|哑|瞎|瘫)|有时|一到|一[^，。]{1,4}就|夜|晚上|天黑|暗处")
_GETS_BETTER = re.compile(r"治好|医好|复明|好转|痊愈|恢复|重新(?:听|看|说|站|走)|又能|慢慢(?:听|看|说|好)")
MAX_DATES = 12
_OPENS = re.compile(r"[^，。；、]{0,4}(?:开始|开篇|开场|起笔)")
_THE_BOOK = re.compile(r"故事|全书|本书|小说|剧情|正文|开篇|开场|第一章|写到")
# Share of a model sentence found in the author's text that makes it a restatement.
REPEATED_SHARE = 0.6
# What a sentence that mostly repeats the author has to add to be worth keeping.
NEW_PART = 8
# Below this the idea fits into every prompt as it is; sorting it would cost a
# call and give nothing back.
MIN_UNITS = 5
MIN_CHARS = 160

_MARKER = re.compile(
    r"^\s*(?:[-*•·]|\d{1,3}[.、)）]|[（(]\d{1,3}[）)]|[一二三四五六七八九十]{1,3}、)\s*"
)
_BRACKET_HEADING = re.compile(r"^\s*【([^】]{1,24})】\s*(.*)$")
_HASH_HEADING = re.compile(r"^\s*#{1,4}\s*(.{1,30}?)\s*#*\s*$")
_COLON_HEADING = re.compile(r"^\s*([^：:，。,\s]{2,12})[：:]\s*$")
_OWNER = re.compile(r"^([\u3400-\u9fffA-Za-z·]{1,12})[：:]\s*(?=\S)")
# Volume and chapter plans written by the author have their own parser.
_PLAN_LINE = re.compile(r"^\s*(?:第\s*[0-9一二三四五六七八九十百零]+\s*[章卷回幕]|\d{1,3}\s*[.、]\s*《)")
_SENTENCE = re.compile(r"[^。！？!?]*[。！？!?]+[”’」』）)]*|[^。！？!?]+$")

_PEOPLE_SECTION = ("人物", "角色", "主角", "主人公", "配角", "反派")
_LEAD_SECTION = ("主角", "主人公", "男主", "女主")
_RULE_SECTION = (
    "世界", "规矩", "规则", "设定", "制度", "背景", "时代", "地理", "地点", "势力", "组织",
    "物件", "道具", "器物", "体系", "历史", "旧事",
)
_NOTE_SECTION = ("想写", "主题", "文风", "风格", "要求", "说明", "备注", "立意")

_NUMBER = r"(?:\d+|[零〇一二两三四五六七八九十百千万半]+)"
_AGE = re.compile(rf"({_NUMBER})\s*(?:多|余|来)?\s*(?:岁|上下|出头|许)")
_FIGURE = re.compile(rf"{_NUMBER}(?=[\u3400-\u9fff])")
# 一, 两半, 另一半: a part of something, never an amount that could be wrong.
_NO_FIGURE = re.compile(r"^[一两半几]+$")
_CLAUSE = re.compile(r"[^，。；！？]+[，。；！？]?")
# 就是谁约他上台的 hangs on the clause before it and says nonsense alone.
_LEANS = re.compile(r"^(?:就|便|才|则|也|都|却|所以|因此|因而|于是|结果|这样|那么|而|并|从而|以致)")
# A day by which something has to be done belongs to a person as much as a scar does.
_DUE = re.compile(r"到期|期限|为限|截止|约定|说好|定在|限在|前(?![后面头去来往日天夜])")


def _has(section: str, words: Iterable[str]) -> bool:
    return any(word in section for word in words)


def _sentences(text: str) -> list[str]:
    """Sentences of one line; fragments under 8 characters join their neighbour."""
    pieces = [item.strip() for item in _SENTENCE.findall(text) if item.strip()]
    merged: list[str] = []
    for piece in pieces:
        if merged and (len(piece) < 8 or len(merged[-1]) < 8):
            merged[-1] += piece
        else:
            merged.append(piece)
    return merged


def author_units(seed: Any) -> list[dict[str, Any]]:
    """The idea as numbered verbatim sentences: ``{id, section, owner, text}``."""
    units: list[dict[str, Any]] = []
    section = ""
    for raw_line in str(seed or "").splitlines():
        line = raw_line.strip()
        if not line or _PLAN_LINE.match(line):
            continue
        heading = _HASH_HEADING.match(line) if line.startswith("#") else _COLON_HEADING.match(line)
        if heading:
            section = heading.group(1).strip()
            continue
        bracket = _BRACKET_HEADING.match(line)
        if bracket:
            section, line = bracket.group(1).strip(), bracket.group(2).strip()
            if not line:
                continue
        line = _MARKER.sub("", line, count=1).strip()
        owner_match = _OWNER.match(line) if _has(section, _PEOPLE_SECTION) else None
        owner = owner_match.group(1) if owner_match else ""
        for sentence in _sentences(line):
            if len(units) >= MAX_UNITS:
                return units
            units.append({"id": len(units) + 1, "section": section, "owner": owner, "text": sentence[:400]})
    return units


def worth_sorting(units: list[dict[str, Any]]) -> bool:
    return len(units) >= MIN_UNITS and sum(len(item["text"]) for item in units) >= MIN_CHARS


def numbered_units(units: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    section = None
    for unit in units:
        if unit["section"] != section:
            section = unit["section"]
            if section:
                lines.append(f"〔{section}〕")
        owner = unit["owner"]
        prefix = f"（{owner}）" if owner and not unit["text"].startswith(owner) else ""
        lines.append(f"{unit['id']}. {prefix}{unit['text']}")
    return "\n".join(lines)


def _ids(value: Any, known: set[int]) -> list[int]:
    found: list[int] = []
    for item in value if isinstance(value, list) else []:
        match = re.search(r"\d+", str(item))
        number = int(match.group()) if match else 0
        if number in known and number not in found:
            found.append(number)
    return found


def _text(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _strings(value: Any, limit: int, size: int) -> list[str]:
    items = value if isinstance(value, list) else []
    return list(dict.fromkeys(text for item in items if (text := _text(item, size))))[:limit]


def deed_of(text: str) -> str:
    """他再也说不出话 as what he would be seen doing if it were otherwise: 出声说话; empty when the words do not say."""
    side = f"用{match[1]}{match[2]}" if (match := _ONE_SIDE.search(text)) else ""
    if deed := next((deed for lost, deed in _SENSES if lost.search(text)), ""):
        return side + deed
    if match := _NO_MORE.search(text):
        return side + match[1]
    if match := _NOT_ABLE.search(text):
        return side + match[1] + ("" if match[2] == "了" else match[2]) + match[3]
    return ""


def _limits(raw: Any, units: list[dict[str, Any]], people: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``{who, cannot, ids}`` of what the author has fixed for good about somebody: 他再也说不出话.

    The model names the sentence; where the sentence itself says 再也, or that somebody is deaf and will not be cured, it need not
    be asked.  What he would have to do for it to be otherwise the program says: the model left that out, or wrote 再也说不出话
    once more, and whoever read the plan took 让人看见他自己怎么说 for speech.
    """
    by_id, limits = {item["id"]: item for item in units}, []
    whole = "".join(item["text"] for item in units)

    def add(who: str, number: int, cannot: str = "") -> None:
        text = by_id[number]["text"]
        own = "，".join(clause for clause in _CLAUSE.findall(text) if _LACKS.search(clause)) or text
        limits.append({"who": who, "cannot": deed_of(own) or ("" if len(cannot) < 2 or re.search(r"[不没无]|再也", cannot) else cannot), "ids": [number]})

    def best(numbers: list[int]) -> int:
        """The one sentence that says it: 知道他哑了的只有四个人 will not be so on the last page."""
        said = [number for number in numbers if _NEVER_AGAIN.search(by_id[number]["text"]) or not _NOT_FOR_GOOD.search(by_id[number]["text"])]
        return max(said, key=lambda number: (bool(_NEVER_AGAIN.search(by_id[number]["text"])), bool(_LACKS.search(by_id[number]["text"]))), default=0)

    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        name, cannot = _text(item.get("who"), 16), _text(item.get("cannot"), 14).strip("。，“”")
        who = next((person["name"] for person in people if name and name in (person["name"], *person["aliases"])), "")
        number = best(_ids(item.get("ids"), set(by_id)))
        if who and number and not any(number in other["ids"] and who == other["who"] for other in limits):
            add(who, number, cannot)
    named = {number for item in limits for number in item["ids"]}
    for unit in units:
        if unit["id"] in named:
            continue
        who = next((person["name"] for person in people if unit["id"] in (*person["ids"], *person["hidden_ids"])), "")
        if who and _NEVER_AGAIN.search(unit["text"]):
            add(who, unit["id"])
        elif unit["owner"] and any(unit["owner"] in (person["name"], *person["aliases"]) for person in people if person["name"] == who) and _is_lasting(unit["text"], whole):
            add(who, unit["id"])
    return limits[:MAX_LIMITS]


def _is_lasting(text: str, whole: str) -> bool:
    """Whether a sentence of somebody's own entry says that he is deaf, dumb, blind or lame, and nothing in the author's text that it will be better."""
    return bool(_LASTING.search(text)) and not (_FEIGNED.search(text) or _NOT_FOR_GOOD.search(text) or _GETS_BETTER.search(whole))


def limit_words(facts: dict[str, Any], limit: dict[str, Any]) -> str:
    """The author's clauses that say it: 他再也说不出话 out of 半年前一场高热以后，他再也说不出话."""
    text = "".join(fact_lines(facts, limit["ids"]))
    clauses = [clause.strip("，。；！？ ") for clause in _CLAUSE.findall(text) if _LACKS.search(clause)]
    return "，".join(clauses) or text.rstrip("。")


def validate_author_facts(units: list[dict[str, Any]]):
    """Validator for the sorting step: usable lists with real sentence numbers."""
    known = {item["id"] for item in units}

    def validate(result: dict[str, Any]) -> None:
        people, rules = result.get("people"), result.get("rules")
        if not isinstance(people, list) or not isinstance(rules, list):
            raise ValueError("people 和 rules 必须是数组")
        used = {
            number
            for group in ("people", "rules", "limits", "mysteries", "dates")
            for item in (result.get(group) or [])
            if isinstance(item, dict)
            for key in ("ids", "hidden_ids")
            for number in _ids(item.get(key), known)
        }
        if not used:
            raise ValueError("没有任何一条写出有效的句子编号")

    return validate


def _merge_people(people: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One entry per person, even when a name and an alias arrive separately."""
    merged: list[dict[str, Any]] = []
    for person in people:
        names = {person["name"], *person["aliases"]}
        same = next((item for item in merged if names & {item["name"], *item["aliases"]}), None)
        if same is None:
            merged.append(person)
            continue
        same["aliases"] = [
            name for name in dict.fromkeys([*same["aliases"], person["name"], *person["aliases"]])
            if name != same["name"]
        ][:5]
        same["on_stage"] = same["on_stage"] or person["on_stage"]
        for key in ("ids", "hidden_ids"):
            same[key] = sorted({*same[key], *person[key]})
    return merged


def normalize_author_facts(raw: Any, units: list[dict[str, Any]]) -> dict[str, Any]:
    """Trust the model only for the grouping; everything else comes from the text.

    A name has to occur in the author's text.  A line written as "姓名：…"
    belongs to that person whatever the model says, and sentences of a rule
    section that nobody claimed still become a setting of their own.
    """
    raw = raw if isinstance(raw, dict) else {}
    by_id = {item["id"]: item for item in units}
    known = set(by_id)
    full_text = "\n".join(item["text"] for item in units) + "\n" + "\n".join(item["owner"] for item in units)

    people: list[dict[str, Any]] = []
    for item in raw.get("people") or []:
        if not isinstance(item, dict):
            continue
        name = _text(item.get("name"), 16)
        aliases = [alias for alias in _strings(item.get("aliases"), 5, 16) if alias in full_text and alias != name]
        if name not in full_text:
            if not aliases:
                continue
            name, aliases = aliases[0], aliases[1:]
        if not name:
            continue
        people.append({
            "name": name, "aliases": aliases, "on_stage": item.get("on_stage", True) is not False,
            "ids": _ids(item.get("ids"), known), "hidden_ids": _ids(item.get("hidden_ids"), known),
        })
    for unit in units:
        if unit["owner"] and not any(unit["owner"] in (item["name"], *item["aliases"]) for item in people):
            people.append({"name": unit["owner"], "aliases": [], "on_stage": True, "ids": [], "hidden_ids": []})
    people = _merge_people(people)
    for person in people:
        names = {person["name"], *person["aliases"]}
        person["hidden_ids"] = [number for number in person["hidden_ids"] if number in known]
        owned = [item["id"] for item in units if item["owner"] in names]
        person["ids"] = sorted({*person["ids"], *owned} - set(person["hidden_ids"]))
    people = [item for item in people if item["ids"] or item["hidden_ids"]][:MAX_PEOPLE]

    rules: list[dict[str, Any]] = []
    for item in raw.get("rules") or []:
        if not isinstance(item, dict):
            continue
        numbers = _ids(item.get("ids"), known)
        title = _text(item.get("title"), 24)
        if not numbers or not title:
            continue
        text = "".join(by_id[number]["text"] for number in numbers)
        keys = [key for key in _strings(item.get("keys"), 6, 12) if key in text] or [title]
        rules.append({
            "title": title, "category": _text(item.get("category"), 12) or "世界设定",
            "keys": keys, "ids": numbers,
        })
    claimed = {number for item in rules for number in item["ids"]}
    claimed |= {number for item in people for number in (*item["ids"], *item["hidden_ids"])}
    unclaimed: dict[str, list[int]] = {}
    for unit in units:
        if unit["id"] in claimed or not _has(unit["section"], _RULE_SECTION) or _has(unit["section"], _NOTE_SECTION):
            continue
        unclaimed.setdefault(unit["section"], []).append(unit["id"])
    for section, numbers in unclaimed.items():
        rules.append({"title": section[:24], "category": "世界设定", "keys": [section[:12]], "ids": numbers})

    mysteries = []
    for item in raw.get("mysteries") or []:
        question = _text(item.get("question"), 60) if isinstance(item, dict) else ""
        numbers = _ids(item.get("ids"), known) if question else []
        if numbers and not any(lexical_similarity(question, other["question"]) >= 0.7 for other in mysteries):
            mysteries.append({"question": question, "ids": numbers})
    if untold := _untold(people, by_id, mysteries):
        mysteries.insert(MAX_MYSTERIES - 1, untold)

    dates = []
    for item in raw.get("dates") or []:
        if not isinstance(item, dict):
            continue
        date, numbers = _text(item.get("date"), 30), _ids(item.get("ids"), known)
        source = "".join(by_id[number]["text"] for number in numbers)
        if date and date.replace(" ", "") in source.replace(" ", ""):
            dates.append({"date": date, "event": _text(item.get("event"), 40), "ids": numbers})
    if opening := opening_day(units, dates):
        dates.insert(0, opening)

    return {
        "units": units, "people": people, "rules": rules[:MAX_RULES], "limits": _limits(raw.get("limits"), units, people),
        "mysteries": mysteries[:MAX_MYSTERIES], "dates": dates[:MAX_DATES],
    }


def opening_day(units: list[dict[str, Any]], dates: list[dict[str, Any]]) -> dict[str, Any]:
    """故事从五月初三开始 as a date of its own; ``{}`` when it is among them or nowhere.

    One sorting in three left it out as no event at all, and every table that
    counts the days of the book then began with the second date.  Interest
    that runs 从三月初五开始 is not the beginning of the book.
    """
    named = {(day.month, day.day) for item in dates for day, _start, _end in find_dates(item["date"])}
    for unit in units:
        for day, start, end in find_dates(unit["text"]):
            if day.exact and _OPENS.match(unit["text"][end:]) and _THE_BOOK.search(unit["text"]):
                return {} if (day.month, day.day) in named else {"date": unit["text"][start:end], "event": "故事开始", "ids": [unit["id"]]}
    return {}


def _untold(people: list[dict[str, Any]], by_id: dict[int, dict[str, Any]], mysteries: list[dict[str, Any]]) -> dict[str, Any]:
    """这件事他没跟任何人说过 asks a question of its own: whom will he tell?  ``{}`` when it is asked already.

    Left to the model it was among the questions in three books out of five;
    in the other two nobody planned a word about it in thirty chapters.
    """
    lead = people[0] if people else {"hidden_ids": [], "ids": []}
    said = [number for number in (*lead["hidden_ids"], *lead["ids"]) if number in by_id and _NEVER_TOLD.search(by_id[number]["text"])]
    secret = lead["hidden_ids"] or said
    if not said or any({*secret, *said} & set(item["ids"]) for item in mysteries):
        return {}
    text = "".join(by_id[number]["text"] for number in secret)
    about = next((item["name"] for item in people[1:] if not item["on_stage"] and item["name"] in text), "")
    return {"question": f"{lead['name']}会说出{f'{about}的事' if about else '一直没跟人说过的那件事'}吗？", "ids": secret}


def fallback_author_facts(units: list[dict[str, Any]]) -> dict[str, Any]:
    """Grouping by the author's own headings, for when the sorting step fails."""
    return normalize_author_facts({}, units)


def fact_lines(facts: dict[str, Any], numbers: Iterable[int]) -> list[str]:
    by_id = {item["id"]: item for item in facts.get("units", [])}
    return [by_id[number]["text"] for number in numbers if number in by_id]


def lead_lines(facts: dict[str, Any]) -> list[str]:
    """Sentences of the "主角" section, used when nobody was named there."""
    return [item["text"] for item in facts.get("units", []) if _has(item["section"], _LEAD_SECTION)]


def person_for(facts: dict[str, Any], name: str, aliases: Iterable[str] = ()) -> dict[str, Any] | None:
    names = {str(name).strip(), *(str(item).strip() for item in aliases)} - {""}
    return next(
        (item for item in facts.get("people", []) if names & {item["name"], *item["aliases"]}), None
    )


def required_people(facts: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in facts.get("people", []) if item["on_stage"]]


def person_lines(facts: dict[str, Any], person: dict[str, Any] | None) -> tuple[list[str], list[str]]:
    """``(public, hidden)`` sentences about one person, without the "姓名：" prefix."""
    if not person:
        return [], []
    names = (person["name"], *person["aliases"])

    def lines(numbers: list[int]) -> list[str]:
        result = []
        for text in fact_lines(facts, numbers):
            for name in names:
                text = re.sub(rf"^{re.escape(name)}\s*[：:]\s*", "", text)
            if text:
                result.append(text)
        return result

    return lines(person["ids"]), lines(person["hidden_ids"])


def _figures(text: str) -> set[str]:
    return {match for match in _FIGURE.findall(text) if not _NO_FIGURE.match(match)}


def _said_already(sentence: str, base: str) -> bool:
    """Whether most of ``sentence`` is in ``base``, however long ``base`` is."""
    pairs = {term for term in terms(sentence) if len(term) > 1}
    return bool(pairs) and len(pairs & terms(base)) / len(pairs) >= REPEATED_SHARE


def merge_author_text(author: list[str], model: Any, limit: int, known: str = "") -> str:
    """The author's sentences first, then what the model really adds.

    A model sentence is dropped when it repeats the author, gives another age,
    or states a figure found neither here nor in ``known`` (the whole idea).
    """
    base = "".join(author).strip()
    if not base:
        return str(model or "").strip()[:limit]
    ages, figures = set(_AGE.findall(base)), _figures(base) | _figures(known)
    kept = []
    for sentence in _sentences(str(model or "").strip()):
        if ages and set(_AGE.findall(sentence)) - ages:
            continue
        if _figures(sentence) - figures:
            continue
        # 他相信……；三年前是他签的字: the half the author has said already is not said again.
        added = "".join(part for part in re.findall(r"[^；]+；?", sentence) if not _said_already(part, base))
        if not added or (len(added) < NEW_PART and _said_already(sentence, base)):
            continue
        kept.append(added)
    merged = base
    for sentence in kept:
        if len(merged) + len(sentence) > limit:
            break
        merged += sentence
    return merged


def drop_conflicts(value: Any, author: str, known: str = "") -> str:
    """``value`` without the clauses that give another age or an unknown figure."""
    text = str(value or "").strip()
    ages, figures = set(_AGE.findall(author)), _figures(author) | _figures(known)
    kept: list[str] = []
    dropped = ""
    for clause in _CLAUSE.findall(text):
        hangs = dropped and dropped[-1] not in "。；！？" and _LEANS.match(clause)
        if hangs or (ages and set(_AGE.findall(clause)) - ages) or _figures(clause) - figures:
            dropped = clause
            continue
        kept.append(clause)
        dropped = ""
    result = "".join(kept).strip()
    return result if result.endswith(("。", "！", "？", "”")) or not kept else result.rstrip("，；") + (
        "。" if text.endswith("。") else ""
    )


def drop_dated_events(value: Any, author: str) -> str:
    """``value`` without the clauses that say what somebody did on an exact day the author has not given.

    五月初三上门，给宋九定下四十贯的账: the book opens on that day.  The card
    told its first morning as an old story, and four chapters later the debt
    had been made on the day he woke up.
    """
    text = str(value or "").strip()
    known = {(date.month, date.day) for date, _start, _end in find_dates(author) if date.exact}
    kept = [
        clause for clause in _CLAUSE.findall(text)
        if _DUE.search(clause) or all((date.month, date.day) in known for date, _start, _end in find_dates(clause) if date.exact)
    ]
    result = "".join(kept).strip()
    return result.rstrip("，；") + "。" if kept and text.endswith("。") and not result.endswith("。") else result


def card_from_author(facts: dict[str, Any], person: dict[str, Any], role: str = "") -> dict[str, Any]:
    """A plain card in the author's words, for people beyond the detailed cast."""
    public, hidden = person_lines(facts, person)
    text = "".join(public)
    return {
        "name": person["name"], "role": role or (public[0][:40] if public else "次要人物"),
        "aliases": person["aliases"][:3], "description": text, "personality": text[:120],
        "secrets": "".join(hidden), "dialogue_examples": [],
    }


def rule_entries(facts: dict[str, Any]) -> list[dict[str, Any]]:
    """World-book entries made only of the author's sentences."""
    entries = []
    for item in facts.get("rules", []):
        content = "".join(fact_lines(facts, item["ids"]))
        if content:
            entries.append({
                "title": item["title"], "category": item["category"], "keys": item["keys"],
                "content": content, "canon": "hard", "constant": True, "source": "author",
            })
    return entries


def seed_excerpt(seed: Any, limit: int) -> str:
    """The author's text for a prompt, cut at a sentence when it is too long."""
    text = str(seed or "").strip()
    if len(text) <= limit:
        return text
    cut = max(text.rfind(mark, 0, limit) for mark in "。！？\n")
    return text[: cut + 1 if cut > limit // 2 else limit].rstrip() + "\n……（其余见作者原文）"
