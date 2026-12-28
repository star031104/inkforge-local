"""What the author has fixed for good about somebody is still so on the last page, in the answers as well.

半年前一场高热以后，他再也说不出话, an author wrote of an emperor who has forty-five days until he must read a prayer aloud before
the whole court.  The step that thinks out the answers was asked 皇帝如何亲口念祭文 and answered it: his medicine is exchanged, he
practises, and on the day he reads the prayer 用气声.  The task was not solved, it was taken back, and four readings of the plan
had nothing against it: each of them compares figures, days and names, and nobody was asked about this one sentence.

So the sentence is picked out while the author's text is being sorted, and stands among the rules of the book, where every later
step has it before its eyes and the author can strike it out.  Whoever plans is told what an answer may not do.  And what has been
planned is laid beside the sentence line by line, by somebody who did not write it, with one question the program puts: does he do
it here?  Asked whether anything contradicts the author, a small model says no.

What he has lost is one deed, and the program names it: 出声说话.  亲手把新简式比到百官眼前 was taken for speech as well, and the
line in which everybody sees with his own eyes how the emperor says it, the one the author wrote the book for, was struck out.
Whatever has been found is therefore asked once more by itself: what does he do in these words, and is that the deed?

A line that only says what is hoped for is not seen: eight had him read 用气声, and 使皇帝能练气声 was let pass both times.  The word
for the way that was found is the plan's own, so the program looks where else it stands, and whoever writes the eight anew has
the others before him (``_same_way``).
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any

from app.core.text import where_changed
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK, PLAN
from app.planning.author_facts import deed_of, limit_words
from app.story.cast import names_of
from app.story.clauses import pairs
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Row = tuple[str, str, str]

TO_THE_END = "到全书最后一页都是这样"
_RULE = re.compile(rf"^(?P<who>[^：。，]{{1,16}})：(?P<text>[^\n]+?)。?{TO_THE_END}(?:，哪一章都不写(?P<cannot>[^。\n]{{2,40}}))?。?$")
# So many lines are looked at in one go, and so many are written anew.
AT_ONCE, MOST = 40, 12
ROUNDS = 2
# So many lines more may hang on the way that was found, by a word that stands in so many of the places.
ALSO, OFTEN = 8, 2
LINE_CHARS = (6, 400)
UNTOUCHED, STILL, LIFTED = "没写到", "还是那样", "变了"
THE_DEED, ANOTHER = "是那一件", "是别的事"
_TEXT = {"type": "string"}
LOOK_SCHEMA = object_schema({"rows": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "kept": {"type": "string", "enum": [UNTOUCHED, STILL, LIFTED]}, "quote": _TEXT}, ["n", "kept"],
)}})
SURE_SCHEMA = object_schema({"items": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "does": _TEXT, "same": {"type": "string", "enum": [THE_DEED, ANOTHER]}}, ["n", "does", "same"],
)}})
MEND_SCHEMA = object_schema({"way": _TEXT, "lines": {"type": "array", "items": object_schema({"code": _TEXT, "text": _TEXT})}})

LOOK_SYSTEM = f"""小说的作者写死了一件事：书里有一个人，有一件事他再也做不到了，到全书最后一页都是那样。另一个人照作者的设定写了规划，下面是规划里的几行。你没有参加写，只管逐行对着看：照这一行写的，那一件他自己又做到了吗？
只认那一件。他换一样办法把意思说明白、把事情办成，别人替他做，他心里想要、别人说他要，都不算。
只看写出来的字，也不替它圆：换了个轻一点的说法，加了“只这一回”“只有这几句”，做到了就是做到了。
每一行选一个词写进 kept，照抄：
- “{UNTOUCHED}”：这一行没有说到这个人的这件事；
- “{STILL}”：说到了，他照旧做不到，事情是靠别的办法、别的人办成的；
- “{LIFTED}”：照这一行写的，那一件他自己又做到了，好转了，本来就没有坏，或者有一样东西替他补上了。
选“{LIFTED}”的，quote 从那一行里逐字照抄写他做到了的那几个字；别的留空。每一行都要答。
只输出 JSON：{{"rows":[{{"n":1,"kept":"","quote":""}}]}}"""

SURE_SYSTEM = f"""小说的作者写死了一件事：书里有一个人，有一件事他再也做不到了，到全书最后一页都是那样。有人看了规划，说下面几处写成了他又做到了。一处一处核，有的是看错了。
- does：照这几个字写的，他自己在做什么，或者他身上怎么样了，照字面写，2 到 12 字。只是他想要、别人说他要、别人替他做，就照实这样写；
- same：他做的正是那一件，或者写明他那一处好转了、本来就没有坏，写“{THE_DEED}”；他做的是别的事，是拿别的办法把意思说明白，写“{ANOTHER}”。
只输出 JSON：{{"items":[{{"n":1,"does":"","same":""}}]}}"""

MEND_SYSTEM = """你是长篇小说的规划编辑。作者写死了一件事，到全书最后一页都是那样；规划里有几行却把它拿掉了：他又做到了，好了，或者有一样东西替他补上了。那不是把作者出的难题答了，是把难题撤了。把这几行重写：
1. 那件事还在，一点没有好转。要办成的事照样办成，只是不靠他去做他做不到的那一件。
2. 换成什么办法，先到作者原文里找：作者写了他还能怎么做、主角会什么、书里谁学会了什么、作者最后想写的是什么。
3. 他自己的那一份还在他手里：他还做得到的，由他自己当着众人做，众人看得见。不能让他站在一边，事情全由别人替他办了。
4. 这个办法别人未必肯认：谁当场不认，凭什么最后认下来，办成的人赔上什么，行里有地方就写出来。
5. 几行说的是同一件事，改出来也是同一个办法。专为老办法铺的东西一起去掉，去掉以后说不通的半句也改掉；别的人、别的事、日子和数目一样不动。
6. 每行写成能直接放回原处的整行，长短和原来差不多，不写编号，不解释为什么改。
way 先写一句：现在靠什么办成。先保证 JSON 完整闭合，不输出 Markdown 或解释：{"way":"","lines":[{"code":"照抄编号","text":""}]}"""


@dataclass(frozen=True)
class Limit:
    """``who`` can ``cannot`` no more; ``text`` is how the author says it."""

    who: str
    text: str
    cannot: str = ""

    def __str__(self) -> str:
        return f"{self.who}：{self.text}"


@dataclass(frozen=True)
class Lifted:
    """A line of the plan in which it is otherwise."""

    code: str
    text: str
    quote: str
    limit: Limit


def limit_rules(facts: dict[str, Any]) -> list[str]:
    """The rules of the book that say so, in the author's words."""
    return [
        f"{item['who']}：{limit_words(facts, item)}。{TO_THE_END}" + (f"，哪一章都不写{item['who']}{item['cannot']}。" if item["cannot"] else "。")
        for item in facts.get("limits") or []
    ]


def limits_of(project: dict[str, Any]) -> list[Limit]:
    """What stands among the rules of the book as fixed for good; the author may have put it there himself."""
    found = (_RULE.match(line.strip()) for line in str(project.get("book_rules", "") or "").splitlines())
    return [
        Limit(
            match["who"], match["text"].rstrip("。"),
            re.sub(rf"^(?:{re.escape(match['who'])}|[他她它])", "", match["cannot"] or "") or deed_of(match["text"]),
        )
        for match in found if match
    ]


def limits_text(project: dict[str, Any]) -> str:
    """For whoever is about to plan something."""
    return "\n".join(f"- {limit}。" for limit in limits_of(project))


def _called(project: dict[str, Any], who: str) -> list[str]:
    """Every name of somebody, the one the limit has first."""
    names = next((names_of(card) for card in project.get("characters") or [] if who in names_of(card)), [])
    return list(dict.fromkeys([who, *names]))


def about(project: dict[str, Any], text: str) -> list[Limit]:
    """The limits of everybody a line names, by whichever name."""
    return [limit for limit in limits_of(project) if any(name in text for name in _called(project, limit.who))]


async def lifted(project: dict[str, Any], rows: Iterable[Row], completion: Completion) -> list[Lifted]:
    """The lines in which somebody can do again what the author says he never will; none when nobody answers."""
    listed, found = [row for row in rows if len(row[2]) >= LINE_CHARS[0]], []
    for limit in limits_of(project):
        seen: list[Lifted] = []
        for start in range(0, len(listed), AT_ONCE):
            seen += await _look(project, limit, listed[start:start + AT_ONCE], completion)
        found += await _sure(project, limit, seen, completion)
    return found


def _the_deed(project: dict[str, Any], limit: Limit) -> str:
    """The one thing that is asked after, with the names by which the lines call him."""
    names = _called(project, limit.who)[1:4]
    called = f"（行里也叫{'、'.join(names)}）" if names else ""
    if limit.cannot:
        return f"【那一件】{limit.who}{called}自己{limit.cannot}。作者写的是“{limit.text}”，{TO_THE_END}。"
    return f"【作者写死的】{limit.who}{called}：{limit.text}。{TO_THE_END}。"


async def _sure(project: dict[str, Any], limit: Limit, seen: list[Lifted], completion: Completion) -> list[Lifted]:
    """Those in which it is that deed and no other; all of them when nobody answers."""
    if not seen:
        return []
    kept: list[Lifted] = []
    user = f"{_the_deed(project, limit)}\n\n【几处】\n" + "\n".join(
        f"{number}. “{item.quote}”（整行：{item.text}）" for number, item in enumerate(seen, start=1)
    ) + f"\n\n只答{limit.who}自己在做什么；同一行里别人做的事，不写进 does。"

    def validate(result: dict[str, Any]) -> None:
        given = {item.get("n"): str(item.get("same", "")) for item in result.get("items") or [] if isinstance(item, dict)}
        if missing := [str(number) for number in range(1, len(seen) + 1) if not any(word in given.get(number, "") for word in (THE_DEED, ANOTHER))]:
            raise ValueError(f"第 {'、'.join(missing[:12])} 处没有答，same 只写“{THE_DEED}”或“{ANOTHER}”")
        kept[:] = [item for number, item in enumerate(seen, start=1) if THE_DEED in given[number]]

    try:
        await completion(
            project.get("settings", {}), [{"role": "system", "content": SURE_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.1, max_tokens=300 + 60 * len(seen), timeout_seconds=150, workload="planning", schema=SURE_SCHEMA, validate=validate, think=CHECK,
        )
    except Exception:  # noqa: BLE001 - what has been seen stands
        return seen
    return kept


async def _look(project: dict[str, Any], limit: Limit, rows: list[Row], completion: Completion) -> list[Lifted]:
    user = "\n\n".join((
        _the_deed(project, limit),
        "【规划里的几行】\n" + "\n".join(f"{number}. {text}" for number, (_code, _label, text) in enumerate(rows, start=1)),
    ))
    found: list[Lifted] = []

    def validate(result: dict[str, Any]) -> None:
        given = {item.get("n"): item for item in result.get("rows") or [] if isinstance(item, dict)}
        if missing := [str(number) for number in range(1, len(rows) + 1) if number not in given]:
            raise ValueError(f"第 {'、'.join(missing[:12])} 行没有答")
        found.clear()
        for number, (code, _label, text) in enumerate(rows, start=1):
            quote = verify_quote(text, given[number].get("quote"))
            if LIFTED in str(given[number].get("kept", "")) and quote["verified"]:
                found.append(Lifted(code, text, quote["quote"], limit))

    try:
        await completion(
            project.get("settings", {}), [{"role": "system", "content": LOOK_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.1, max_tokens=400 + 40 * len(rows), timeout_seconds=150, workload="planning", schema=LOOK_SCHEMA, validate=validate, think=CHECK,
        )
    except Exception:  # noqa: BLE001 - nobody looked: the plan is as good as it was
        return []
    return found


def told(found: Iterable[Lifted]) -> list[str]:
    """In words for whoever wrote it."""
    return [f"“{item.quote}”：作者写死的是“{item.limit}”，照这样写他又做到了" for item in found]


def _same_way(project: dict[str, Any], author: str, found: list[Lifted], rows: list[Row]) -> list[str]:
    """The codes of other lines with the plan's own word for the way by which it was taken back."""
    ours = pairs(author) | pairs(str(project.get("production_spec", "") or ""))
    ours |= {pair for card in project.get("characters") or [] for name in names_of(card) for pair in pairs(name)}
    said = Counter(pair for quote in {item.quote for item in found} for pair in pairs(quote) - ours)
    way, done = {pair for pair, count in said.items() if count >= OFTEN}, {item.code for item in found}
    return [code for code, _label, text in rows if code not in done and way & pairs(text)][:ALSO]


async def keep_limits(
    project: dict[str, Any], author: str, rows: list[Row], completion: Completion
) -> tuple[list[dict[str, str]], list[str]]:
    """``(changes, notes)``: the lines that take back what the author has fixed, with another way found for what they are about.

    ``changes`` are ``{code, before, after}``; ``author`` is what the author wrote, for whoever has to find that way.
    """
    if not limits_of(project):
        return [], []
    texts, before = {code: text for code, _label, text in rows}, {code: text for code, _label, text in rows}
    found = await lifted(project, rows, completion)
    first, way = found, ""
    for _round in range(ROUNDS):
        if not found:
            break
        wanted = list({item.code: item for item in found}.values())[:MOST]
        now = [(code, label, texts[code]) for code, label, _text in rows]
        proposal = await _mend(project, author, now, wanted, completion, _same_way(project, author, found, now))
        if not proposal["lines"]:
            break
        way = way or proposal["way"]
        texts |= proposal["lines"]
        found = await lifted(project, [(code, label, texts[code]) for code, label, _text in rows if code in proposal["lines"]], completion)
    if not first:
        return [], []
    changes = [{"code": code, "before": before[code], "after": text} for code, text in texts.items() if text != before[code]]
    notes = []
    if changes:
        notes.append(
            f"规划里有 {len(changes)} 行把作者写死的“{first[0].limit}”拿掉了，已经重写" + (f"：{way}" if way else "")
            + "。" + "；".join(where_changed(item["before"], item["after"], 40) for item in changes[:3])
        )
    if left := found or ([] if changes else first):
        notes.append(f"请留意：规划里还有 {len(left)} 行和作者写死的“{left[0].limit}”打架，例如“{left[0].quote[:60]}”")
    return changes, notes


async def _mend(
    project: dict[str, Any], author: str, rows: list[Row], wanted: list[Lifted], completion: Completion, also: list[str],
) -> dict[str, Any]:
    """``{"way": …, "lines": {code: text}}``; no line when nobody answers.  Those of ``also`` come back changed or as they are."""
    codes, given = {item.code: item.text for item in wanted}, {"way": "", "lines": {}}
    may = {code: text for code, _label, text in rows if code in also}
    limits = "\n".join(f"- {limit}。" for limit in dict.fromkeys(item.limit for item in wanted))
    user = "\n\n".join((
        author, f"【作者写死的，{TO_THE_END}】\n{limits}",
        "【规划】\n" + "\n".join(f"[{code}] {text}" for code, _label, text in rows),
        "【要重写的几行，和里面把它拿掉的那几个字】\n" + "\n".join(f"[{item.code}] “{item.quote}”" for item in wanted),
        *(["【别处也提到这个老办法的几行】靠它的一起改，写进 lines；不靠它的不用写\n" + "\n".join(f"[{code}] {text}" for code, text in may.items())] if may else []),
    ))

    def validate(result: dict[str, Any]) -> None:
        lines = {
            str(item.get("code", "")).strip("[] "): re.sub(r"^\[[^\]]*\]\s*", "", str(item.get("text", "") or "").strip())
            for item in result.get("lines") or [] if isinstance(item, dict)
        }
        texts = may | codes
        usable = {code: text for code, text in lines.items() if code in texts and LINE_CHARS[0] <= len(text) <= max(LINE_CHARS[1], 2 * len(texts[code]))}
        if missing := [code for code in codes if code not in usable]:
            raise ValueError(f"lines 里缺这几行，或者长短不合：{'、'.join(missing[:8])}")
        if alike := [code for code, text in usable.items() if text == codes.get(code)]:
            raise ValueError(f"这几行还是原样，没有改：{'、'.join(alike[:8])}")
        given.update({"way": str(result.get("way", "") or "").strip()[:80], "lines": usable})

    try:
        await completion(
            project.get("settings", {}), [{"role": "system", "content": MEND_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.4, max_tokens=600 + 260 * (len(wanted) + len(may)), timeout_seconds=240, workload="planning", schema=MEND_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception:  # noqa: BLE001 - then it stays as it is, and the note says so
        pass
    return given
