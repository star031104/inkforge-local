"""What the program itself asks of a volume, whatever else its listener finds.

Three holes no reader of a sheet has minded, all of them where a reader of the
book looks first.  On the day of the great tide everybody was warned, persuaded
by a page four years old and led away from the dyke, and no line said that the
tide came.  The man who had pushed the lead was named before witnesses and gave
orders two days later.  The last chapter told what became of the creditor, the
watchman and the boy, and the man the whole book is about was a name on a list
of debts.

A fourth is asked wherever it applies.  The first time the lead speaks up, he
talks sixty-two families into leaving their work for a small tide.  A listener
who makes a list of what has no end yet missed it in one hearing of three, and
in another he asked for the rubbing they gave the lead afterwards.  Whether
the tide came is not left to him.

The fifth looks back.  On the stubs of three missing pages the lead makes out
the first characters of a few lines, and the plan says that the count of the
dead is incomplete; seven chapters later, in the next volume, he reads
thirty-one names off that page, and the whole old case rests on them.  Both
lines are sound by themselves.  Asked to list where the things came from that
turn a scene, a listener left this one out in three hearings of three.

The sixth belongs to the first page of a book whose lead wakes up as somebody
else.  Asked where the man had gone whose life he leads, the author had the
others say that the old one never woke, and call the lead by his name in the
same breath.

The seventh is asked when the measures of the book let two tables drift apart
day by day.  The calendar was one quarter late in May and eleven in August; the
lead measured all summer, and in no line of thirty did he or anybody else see
the distance grow.  To the reader, one quarter in the fourth chapter and five
in the tenth are a slip of the author's.

The eighth looks back from the day everything runs towards.  An emperor who cannot speak has to read a prayer himself, and when
the princes will not have it read by another the chancellor turns up a clause in a book of rites.  No chapter had mentioned the
book: what saves everybody in the last moment and was never heard of before has been put there by the author.

The ninth is asked once, of a book that runs towards a day on which something will prove to be wrong that everybody goes by.
The great tide comes every year on the same date, and the calendar was as wrong the year before: thirty chapters later a
reader still wanted to know why nothing had happened then.

The tenth is for a book whose lead comes from another life.  In thirty chapters he had been an observer at a tide station in
one line of the first, and what was left of it afterwards was the friend he had lost: whoever opens such a book wants to see
what somebody from over there makes of this place, and where he goes wrong in it.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from app.planning.danger import greatest_danger, tells
from app.planning.doubts import Row, chapter_of
from app.planning.schedule import Finale
from app.story.anchors import former_life, lead_past
from app.story.cast import names_of
from app.story.crossing import crossing, waking
from app.story.daily import gaps_on
from app.story.evidence import verify_quote
from app.story.lead_names import lead_of
from app.story.scales import render_scales

Question = dict[str, str]

_CLAUSE = re.compile(r"[^，、；;。：:！？\n]+")
# 是谁推的, 谁抽走了那三页; 在谁手里 and 替谁做事 ask for something else.
_WHO_DID = re.compile(r"(?<![在替给向跟和同为对帮])(?:谁|什么人|何人|哪个人)(?!的)")
# He talks somebody into getting out of the way of something: 劝六十二户停工避小潮.
_WARNED = re.compile(r"(?:劝|说服|说动)[^。；]{0,16}?(?<![没不])[避躲]")
# It came or stayed away, early or late.  当场照做, 事后交水痕, 宁白停半日 and 后来 say nothing of the kind.
_CAME = re.compile(r"(?<![后原从本以将])来|(?<![收拿得等])到|[早晚迟]了|比[^，。；]*[早晚]|准[了时]|漫|淹|塌|响|落空|果然|(?<![宁愿可肯])白[忙停等]")
# A paper that has lost a part: 收尸页残迹, 半张药方.  半张脸 and the ink left in a brush are none.
_REMNANT = re.compile(r"残(?:页|迹|文|字|卷|片|稿|信|图|本|册|简|章|篇|契|经|谱)|半(?:张|幅|封)[^，。；、]{0,2}[图画契信方]|断简")
# 三十一个名字, 三十一人: what he reads off it is counted or named.
_READ_OFF = re.compile(r"名字|姓名|名单|[十百千][一二三四五六七八九十百]*(?:人|个|户|名|结)")
_SENTENCE = re.compile(r"[^，；;。！？\n]+")
# 一天比一天晚, 越差越多: somebody sees that a distance grows.  误差越来越小 is about how well he measures.
_GROWS = re.compile(
    r"一[天日]比一[天日]|(?<![天色])越来越|越[^，。；来]{1,6}越|日[渐益]|(?:逐日|天天|日日|每[天日])[^，。；]{0,3}?[多添加又]|[拉变加扩][大宽]"
)
_APART = re.compile(r"(?<!误)差(?![役事人遣官使])|早(?![晚上起饭间])|(?<![早夜今昨当每])晚(?![上饭间])")
# 翻出《大朔礼典》, 取出先帝手谕: something written that is brought out and settles it.
_BROUGHT_OUT = re.compile(
    r"(?:翻|搬|找|拿|取|查|亮|请|捧|掏)出(?:了|来)?(?:一[份张条卷封道本页])?"
    r"(?P<what>《[^《》]{2,24}》|[^，。；：“”《》]{1,14}?(?:条文|条例|旧例|旧礼|先例|手谕|遗诏|密诏|供词|口供|契书|律条|[律诏旨令契约典]))"
)
_TITLE = re.compile(r"[《》·•]+")
# 去年那天人还没上塘, 往年差得少，没出过事: somebody says how it went off the last time.  历年都晚 is only the mistake once more.
_LAST_TIME = re.compile(r"去年|前年|往年|历年|年年|头[几两]年|从前|上一?[回次届]|以往|头一[回次年]")
_WENT_OFF = re.compile(r"没有?出(?:过)?事|平安|无事|侥幸|躲过|幸[亏好]|没有?人(?:在|去|上|到|伤)|散得早|改[了过期日到]|推迟|取消|停办|没有?办|死[了过伤]|伤了|淹了|差得[少小]|没有?当回事")
# 照从前的法子, 原来那边, 老本行: something of the other life at work.  Two pairs of characters of what his card tells of it
# say so too, and a volume with two such chapters is not asked.
_BROUGHT = re.compile(r"从前|上辈子|前世|原来那(?:边|里|个)|那边(?:的|管|叫)|后世|现代|老本行|[他她]那一行")
OF_HIS_LIFE, AT_WORK = 2, 2
# So much of what it is called stands in one line before: the reader has met it.
MET = 0.6
QUOTE, TORN, FORETOLD = 40, 110, 2
# One quarter and two are nothing anybody would stumble over.
CLEARLY = 2
# So many characters of other people's business may stand in front of what the lead does in the last chapter.
BEHIND = 40


def others(project: dict[str, Any]) -> list[str]:
    """The names of everybody who has a card, except for the lead's."""
    lead = names_of(lead_of(project))
    return [
        name for person in project.get("characters", []) or [] if isinstance(person, dict)
        for name in names_of(person) if len(name) > 1 and name not in lead
    ]


def _row(items: list[dict[str, Any]], number: int) -> dict[str, Any]:
    return next((item for item in items if int(item["number"]) == number and str(item.get("event", "") or "").strip()), {})


def _about(row: dict[str, Any], key: str, ask: str, why: str, *, here: bool = True) -> Question:
    """A question about what happens in a chapter; ``here`` when the answer has to stand in that very line."""
    code = f"{row['number']}.event"
    asked = {"key": key, "code": code, "quote": str(row["event"]).strip()[:QUOTE], "ask": ask, "why": why}
    return asked | ({"within": code} if here else {})


def awaited(items: list[dict[str, Any]], finale: Finale) -> Question | None:
    """What came of the day everything runs towards, and what made the others give way."""
    row = _row(items, finale.climax)
    return _about(
        row, "awaited",
        f"{finale.date}（{finale.event}）是全书一直在等的那一天：它当场来了没有？来的那一刻在场的人看见了什么，跟主角事先说的是不是一回事？"
        "原来不肯的人，又是当场亲眼看见了什么才改的主意？从他改主意到它来，还剩多少时候，写到的那些事来得及做完吗？",
        "只讲大家怎么准备、怎么争、怎么避开，还不算讲完：读者等的是它到来的那一刻，和主角攒了一整本书的本事当场派上用场。"
        "靠别人替他说话、靠一张从前的纸，证明不了眼前的事。“事件”里已经写了的，settled 照抄写到它到来的那半句；没有写，就写进这一章的“事件”",
    ) if row else None


def exposed(items: list[dict[str, Any]], duties: list[dict[str, str]], people: list[str]) -> Question | None:
    """Where the culprit is between the chapter that names him and the next one he appears in."""
    for duty in reversed(duties):
        if duty.get("kind") != "M" or not duty.get("revealed") or not _WHO_DID.search(duty.get("question", "")):
            continue
        name = min((name for name in people if name in duty["truth"]), key=duty["truth"].index, default="")
        told = max((int(item["number"]) for item in items if duty["code"] in item.get("covers", [])), default=0)
        row = _row(items, told)
        later = next((
            int(item["number"]) for item in items if int(item["number"]) > told and name in f"{item.get('scene', '')}{item.get('event', '')}"
        ), 0) if name else 0
        if row and later:
            return _about(
                row, "exposed",
                f"第{told}章说破了“{duty['question']}”，是{name}。到第{later}章{name}再出场，这中间{name}在哪里、手里还有没有权？"
                f"知道了的人为什么没有当场拿{name}、告{name}，{name}自己又为什么没有走、没有先动手？",
                f"谁做的一说破，读者下一句就问：那{name}现在怎么样了。缘由写进说破的那一章，或者后面{name}在场的那一章，半句就够",
                here=False,
            )
    return None


def aftermath(
    items: list[dict[str, Any]], duties: list[dict[str, str]], people: list[str], reasons: list[str], last: int
) -> Question | None:
    """What becomes of the culprit, and of what he was afraid of, when the book goes on without him."""
    for duty in reversed(duties):
        if duty.get("kind") != "M" or not _WHO_DID.search(duty.get("question", "")):
            continue
        name = min((name for name in people if name in duty.get("truth", "")), key=duty["truth"].index, default="")
        seen = max((int(item["number"]) for item in items if name in f"{item.get('scene', '')}{item.get('event', '')}"), default=0) if name else 0
        row = _row(items, seen)
        if not row or seen >= last:
            return None
        reason = next((line.partition("：")[2].strip() for line in reasons if line.startswith(name)), "")
        return _about(
            row, "aftermath",
            f"第{seen}章以后再没有写到{name}。做的事说破了，{name}最后怎么样了？"
            + (f"{name}这样做自有{name}的道理（“{reason[:TORN]}”）：{name}怕的那件事，到书的结尾来了没有，谁看见了？" if reason else ""),
            f"读者恨过{name}，也听过{name}的道理，合上书以前要看见一个下落。写进后面剩下的一章里，半句就够：在场的人看得见的一个样子，听得见的一句话；"
            "不另开一场戏，不替谁判对错", here=False,
        )
    return None


def own_deed(text: Any, names: list[str], people: list[str] | None = None) -> tuple[int, str]:
    """``(where it begins, what he does)`` for the first thing somebody of these names does himself; ``(-1, "")`` for none.

    宋九扶正白灯 is his own, and so is 差役押宋九过台脚，他扶正白灯.  It goes on
    until the text turns to somebody else.
    """
    whole, start, end, before = str(text or ""), -1, 0, ""
    for match in _CLAUSE.finditer(whole):
        clause = match[0].strip()
        his = clause.startswith(tuple(names)) or clause[:1] in ("他", "她") and any(name in before for name in names)
        if start < 0 and his:
            start = match.start()
        elif start >= 0 and not his and clause.startswith(tuple(people or [])):
            break
        end, before = match.end(), clause
    return (start, whole[start:end].strip()) if start >= 0 else (-1, "")


def acts(text: Any, names: list[str]) -> bool:
    """Whether somebody of these names does something himself."""
    return own_deed(text, names)[0] >= 0


def left_out(items: list[dict[str, Any]], last: int, names: list[str], people: list[str] | None = None) -> Question | None:
    """Where the lead is when the book closes: he has nothing to do in its last chapter, or comes in behind everybody else.

    The first thing in a line is what its chapter is laid out around.  The last
    one of a book began with who stands surety for the lead's debt, and the
    route took its aim, its obstacle and its turn from there.
    """
    row = _row(items, last)
    if not row or not names:
        return None
    place, deed = own_deed(row["event"], names, people)
    if 0 <= place <= BEHIND:
        return None
    # The sheet calls him by one of his names, and the question should as well.
    name = max(names, key=lambda item: sum(item in str(other.get("event", "")) for other in items))
    if deed:
        return _about(
            row, "left_out",
            f"全书停在这一章，“事件”一上来讲的却是“{str(row['event']).strip()[:BEHIND]}……”，{name}自己做的事（“{deed[:TORN // 2]}”）排在后头。合上书，读者记住的应该是哪一件？",
            f"最后一章写{name}：把{name}自己做的那件事放到最前面，写出谁拦着、为什么还是要做、旁人看见了什么。别人的去处、没有还清的钱，"
            "各压成半句跟在后面，怎么算、怎么折、谁作保，都不用写；同一章另外几行跟着改短",
        )
    return _about(
        row, "left_out",
        f"全书停在这一章，可是“事件”里没有{name}自己做的事。合上书以前，读者最后看见{name}在哪里、手里在做什么、自己拿定了什么主意？",
        f"读者跟了一整本书的是{name}，别人的去处都讲完了，{name}只在别人嘴里出现。让{name}到场，亲手做一件小事就够，不添新的事端",
    )


def taken_for(items: list[dict[str, Any]], crossed: dict[str, str] | None) -> Question | None:
    """Whom the others see in him, in the chapter in which he wakes up as somebody else."""
    row = _row(items, 1)
    if not crossed or not row or not waking(row):
        return None
    name = crossed["name"]
    return _about(
        row, "taken_for",
        f"在旁人眼里，醒过来的这个还是{name}：他们亲眼看见{name}出了什么事、昏了多久？他认不得人、手脚口气都跟从前不一样，旁人又怪到什么上头，才没有起疑？",
        f"原来的{name}已经不在了，这一层只有{crossed['lead']}自己心里明白。旁人嘴里要是说得出“原来的{name}没再醒”，读者就要问，那他们眼前站着的是谁。"
        "写进这一章的“事件”，半句就够；已经写明白、也没有这样说漏的，settled 照抄那半句",
    )


def foretold(items: list[dict[str, Any]], day: str = "") -> list[Question]:
    """Whether what he warned of came, for every chapter in which somebody gets out of its way on his word.

    What he foretells for the last fixed ``day`` is asked in the chapter of that
    day, and what he says while a volume closes belongs to the next one.
    """
    found = []
    for item in items[:-1]:
        event = str(item.get("event", "") or "").strip()
        if event and _WARNED.search(f"{event}。{item.get('gain', '')}") and not (day and day in f"{item.get('date', '')}{event}"):
            found.append(_about(
                item, f"foretold {item['number']}",
                "他劝人躲，人也照着做了，这才讲了一半。到了他说的那一刻，那件事到底来了没有，比他说的早还是晚？照着做的人当场躲开了什么，或者白忙了什么？",
                "读者等着看他说得准不准，从前应验过几回不算。当天见分晓的，把来的那一刻和当场的样子写进这一章的“事件”，半句就够；过几天才见分晓的，"
                "写进到了那一天的那一章；后面的章已经写到的，settled 照抄那半句", here=False,
            ) | {"since": str(item["number"])})
    return found[:FORETOLD]


def _torn(text: Any, most: int = TORN) -> str:
    """A text from the clause on that speaks of a remnant, up to where a clause ends; ``""`` when none does."""
    whole = str(text or "")
    start = next((clause.start() for clause in _SENTENCE.finditer(whole) if _REMNANT.search(clause[0])), None)
    if start is None:
        return ""
    said = whole[start:start + most]
    return (said if start + most >= len(whole) else said[:max(said.rfind(mark) for mark in "，；。") + 1] or said).strip().rstrip("，；。")


def _shared(left: str, right: str) -> int:
    """How many pairs of neighbouring characters of one text stand in the other as well."""
    return sum(left[index:index + 2] in right for index in range(len(left) - 1))


def remnant(items: list[dict[str, Any]], before: list[str], after: list[str]) -> Question | None:
    """What exactly could be read of a torn paper on which something great depends afterwards.

    Asked where it first turns up when anything later leans on it.  When that
    was in a volume ``before``, it is asked in the first chapter that reads
    names or a number off it, or else in the first that uses it.  The words
    for how little could be read are not looked for: the answer of the first
    volume had put 只余 and 不能定数 in the place of 只认出 and 不全, and the
    second was not asked.
    """
    rows = [item for item in items if _REMNANT.search(str(item.get("event", "") or ""))]
    if not rows:
        return None
    row = next((item for item in rows if _READ_OFF.search(_torn(item["event"], TORN // 2))), rows[0])
    used = _torn(row["event"], TORN // 2)
    # Of two torn papers, the one that is told in the same words as this one.
    earlier = max((found for text in before if (found := _torn(text))), key=lambda found: _shared(used, found), default="")
    if not earlier:
        later = next((found for text in [*(item["event"] for item in rows[1:]), *after] if (found := _torn(text, TORN // 2))), "")
        return _about(
            rows[0], "remnant",
            f"“{_torn(rows[0]['event'])}”：当场认出来的，到底是哪几个字、几行、几个名字、什么数目？剩下的只有这一点，凭什么断定它是什么？"
            f"后面要靠它办成大事（“{later}”），到时候拿得出来的，只能是这一章认出来的这些，够不够用？",
            "读者记得它残成什么样，后面忽然念得出整份，就不信了。剩下来的是哪一块、为什么正好剩下、上面认得出什么，写进这一章的“事件”，半句就够",
        ) if later else None
    return _about(
        row, "remnant",
        f"“{used}”：这样东西得来的时候写的是“{earlier}”。这一章用上的名字、数目、字句，那时候认出来了没有？没有，就是谁在什么时候、怎么补上的？",
        "读者记得它得来的时候残成什么样。补得出来路的，在用上它的这一行添半句；补不出来，就只让他用那时认出来的那些，后面靠着它的行也跟着改；"
        "那时已经写明认出来了的，settled 照抄那半句", here=False,
    )


def _met(what: str, lines: list[str]) -> bool:
    """Whether one of the lines mentions it, by its whole name or by a part of its title."""
    names = [part for part in _TITLE.split(what) if len(part) >= 2]
    return any(
        name in line or _shared(name, line) >= MET * (len(name) - 1) for name in names for line in lines
    )


def out_of_nowhere(items: list[dict[str, Any]], peak: int, before: list[str], author: str = "") -> Question | None:
    """Something written that is brought out on the great day or behind it, and stands in no line in front of it.

    ``before`` tells the chapters of the volumes ahead, ``author`` is his own text: what he has written there is known.
    """
    for row in items if peak else []:
        if int(row["number"]) < peak:
            continue
        event = str(row.get("event", "") or "")
        ahead = [*before, *(f"{_told(item)}。{item.get('scene', '')}" for item in items if int(item["number"]) < int(row["number"]))]
        for match in _BROUGHT_OUT.finditer(event):
            what = match["what"].strip()
            if _met(what, [author, *ahead, event[:match.start()]]):
                continue
            return _about(
                row, "nowhere",
                f"第{row['number']}章翻出“{what}”，局面就此定了，前面却没有一章提过它。谁早就知道有这样东西，为什么一直没有说？"
                "读者在前面哪一章先见过它，当时只当它是一样寻常东西？",
                "到了要紧关头头一回冒出来的凭据，读者觉得是塞进来救场的。在前面现成的一章里添半句：谁手里翻着它，谁提了半句又停住，谁避开不答；不另开一场戏。"
                "前面已经写到、只是换了叫法的，把叫法改成一样，settled 照抄那半句", here=False,
            )
    return None


def _told(row: dict[str, Any]) -> str:
    return "。".join(str(row.get(key, "") or "") for key in ("event", "gain", "reader_learns"))


def _grows(text: str) -> bool:
    return any(_GROWS.search(clause) and _APART.search(clause) for clause in _CLAUSE.findall(text))


def growing(items: list[dict[str, Any]], table: str, last: str = "", before: list[dict[str, Any]] | None = None) -> Question | None:
    """Who sees that two tables lie further apart from day to day, asked where the reader meets a figure clearly unlike the first.

    ``table`` holds the measures of the book, ``before`` the chapters in front
    of these, and ``last`` is the day the book runs towards.
    """
    rows = [*(before or []), *items]
    first = str(rows[0].get("date", "") or "") if rows else ""
    start = {what: (amount, said) for what, amount, said in gaps_on(table, first)}
    if not start or any(_grows(_told(row)) for row in rows):
        return None
    for item in items:
        for what, amount, said in gaps_on(table, str(item.get("date", "") or "")):
            then, was = start.get(what, (amount, said))
            if abs(amount - then) < CLEARLY or max(amount, then) < CLEARLY * min(amount, then) or not str(item.get("event", "") or "").strip():
                continue
            end = next((words for name, value, words in gaps_on(table, last) if name == what and value != amount), "") if last else ""
            # Whoever answers may write it into a later chapter, and does not see the table.
            on = {words: row["number"] for row in reversed(items) for name, _value, words in gaps_on(table, str(row.get("date", "") or "")) if name == what}
            later = "、".join(f"第{number}章{words}" for words, number in sorted(on.items(), key=lambda pair: pair[1]) if number > item["number"])
            return _about(
                item, "growing",
                f"“{what}”天天在变：{first.split('年')[-1]}是{was}，到第{item['number']}章这一天是{said}"
                f"{f'（往后{later}）' if later else ''}{f'，到{last}是{end}' if end else ''}。"
                "是谁、在哪一章看出它在变，不是量错了？他把哪两回量来的数摆在一起比，当场说了什么？",
                "读者前面读到一个数，后面读到另一个，没有人点破，就当是写错了；要凭它推后面哪一天会怎样，也得先有人看出它天天在变。"
                "写进量得出不一样的那一章的“事件”，半句就够：谁拿哪两回的数一比，看出差得比从前多还是少。已经写明白的，settled 照抄那半句", here=False,
            )
    return None


def once_before(items: list[dict[str, Any]], danger: tuple[str, str, str]) -> Question | None:
    """How the same mistake went off without harm the last time, asked in the first volume of a book that has one."""
    _line, clause, direction = danger
    row = next((item for item in items if clause and str(item.get("event", "") or "").strip() and tells(_told(item), clause, direction)), None)
    if row is None or any(_LAST_TIME.search(said) and _WENT_OFF.search(said) for item in items for said in re.split(r"[。；！？\n]", _told(item))):
        return None
    return _about(
        row, "once_before",
        f"“{clause}”，这个错不是今天才有的：从前到了同样的日子，大家也是照着它办的，那几回怎么过来的？在场的人遇上了什么，为什么没有出事，后来又为什么没有人提？"
        "真是头一回碰上，就写明为什么偏偏是这一回",
        "读者一想就问：上一回怎么没事。写进头一回看出不对、翻旧账、或者问老人的那一章的“事件”，半句就够：旧账上的一行字，经过那一回的人一句话。"
        "已经写明白的，settled 照抄那半句", here=False,
    )


def other_life(items: list[dict[str, Any]], project: dict[str, Any]) -> Question | None:
    """What he makes of this place with what he was before, in a volume in which nothing of it is at work but his grief."""
    crossed, life, grief = crossing(project), former_life(project), (lead_past(project) or {"words": []})["words"]
    if not crossed or not life:
        return None
    own = {life[place:place + 2] for place in range(len(life) - 1)}

    def at_work(row: dict[str, Any]) -> bool:
        return any(
            _BROUGHT.search(clause) or len({clause[place:place + 2] for place in range(len(clause) - 1)} & own) >= OF_HIS_LIFE
            for clause in _CLAUSE.findall(_told(row)) if not any(word in clause for word in grief)
        )

    rows = [item for item in items if str(item.get("event", "") or "").strip() and not (int(item["number"]) == 1 and waking(item))]
    if not rows or sum(map(at_work, rows)) >= AT_WORK:
        return None
    name = crossed["lead"]
    return _about(
        rows[0], "other_life",
        f"{name}从前是另一个人（{life[:TORN]}），这一卷里他从前那一行却没有派上过用场。哪一章，他凭从前做事的法子、见过的事，看出了在场的人都没看出的一点？"
        "又有哪一章，他照从前想当然去办，在这里偏偏行不通，吃了亏才改？",
        f"读者翻开这样的书，就是要看从那边来的一个人在这里怎么看、怎么想、怎么出错；只剩一桩伤心事，{name}就和这里的人没有两样了。"
        "两样各挑一章，写进那一章的“事件”，半句就够，要具体到一样东西、一个动作或者一句说漏的话；不靠它一下子办成大事，也不让他造出这里没有的东西。"
        "已经写到的，settled 照抄那半句", here=False,
    )


def came(question: Question, said: str, edits: list[dict[str, str]], rows: list[Row]) -> bool:
    """Whether what happens from that chapter on tells that the thing he warned of came or stayed away.

    ``said`` are words the plan has already, ``edits`` lines that have been
    written for it.  In the chapter itself only what follows his warning counts:
    见水痕比官历早 is why they believe him, and it was a week ago.
    """
    since = int(question["since"])
    if any(
        edit["code"].endswith(".event") and chapter_of(edit["code"]) >= since
        and any(_CAME.search(clause) for clause in _CLAUSE.findall(edit["after"]) if clause not in edit["before"]) for edit in edits
    ):
        return True
    for code, _label, text in rows if _CAME.search(said) else []:
        if code.endswith(".event") and chapter_of(code) >= since:
            warned = _WARNED.search(text) if chapter_of(code) == since else None
            if verify_quote(text[warned.end():] if warned else text, said, 0.75)["verified"]:
                return True
    return False


def own_questions(
    project: dict[str, Any], duties: list[dict[str, str]], finale: Finale | None, last: int
) -> Callable[[list[dict[str, Any]]], list[Question]]:
    """What the program asks of this volume; ``last`` is the last chapter of the book, 0 while volumes follow."""
    lead, people = names_of(lead_of(project)), others(project)
    reasons = [str(line) for line in project.get("planning", {}).get("master", {}).get("reasons") or []]
    fixed = project.get("planning", {}).get("fixed_dates") or [{}]
    day, table = str(finale.date if finale else fixed[-1].get("date", "") or "").split("年")[-1], render_scales(project)
    volumes = [item for item in project.get("planning", {}).get("volumes") or [] if isinstance(item, dict)]

    def around(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
        """The chapters of the volumes before these ones, and the turns of those behind them."""
        first, end = int(items[0]["number"]), int(items[-1]["number"])
        before = [row for volume in volumes for row in volume.get("beats") or [] if int(row.get("number", 0) or 0) < first]
        return before, [str(turn) for volume in volumes if int(volume.get("chapter_start", 0) or 0) > end for turn in volume.get("turning_points") or []]

    def asks(items: list[dict[str, Any]]) -> list[Question]:
        before, behind = around(items) if items else ([], [])
        peak = finale.climax if finale else next((int(item["number"]) for item in items if item.get("climax")), 0)
        found = [
            taken_for(items, crossing(project)), None if before else once_before(items, greatest_danger(project)), other_life(items, project),
            awaited(items, finale) if finale else None, exposed(items, duties, people),
            left_out(items, last, lead, people) if last else None, aftermath(items, duties, people, reasons, last) if last else None,
            *foretold(items, day), remnant(items, [str(row.get("event", "") or "") for row in before], behind),
            growing(items, table, day, before),
            out_of_nowhere(items, peak, [f"{_told(row)}。{row.get('scene', '')}" for row in before], str(project.get("production_spec", "") or "")),
        ]
        return [question for question in found if question]

    return asks
