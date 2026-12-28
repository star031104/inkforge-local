"""Whoever is told at last what was kept from him takes it up before anything else.

For twenty-three chapters nobody had heard from the lead who he was.  In the
twenty-fourth he says it, to the woman whose people he wants up on the high
ground, and she asks who is going to pay for the lost day.  That was no slip of
the writer: the exchange had been worked out beforehand, what he says was one
card in it among others, and the one who stands in the way is not to accept the
card that should settle it.  Nobody had been asked what she makes of it.

So that is asked first: in which scene somebody says for the first time what he
has kept back, what the other one takes it for, who knows only a world of his
own, the one thing in it he asks about, what is answered in words he has, and
what he does otherwise from that moment on.  A plan is full of people who tell
each other something; whether it had been kept back, and whether it comes out,
is picked from a list for every scene in which somebody speaks up, with the
words of the plan that say so.

He had two things to say, who he is and whom he once let die, and said them in
one breath: whoever listens takes up the second, and 我不是原来的宋九 hangs in
the air.  So the second waits until the first has been asked about.  And asked
what she asks about, the model let her go on demanding proof, as she had all
along; the program sends that back.

Told to say the second thing after a pause, the writer had nobody who made him:
it let her ask 为什么非再核一遍 before a word of it had been said, and the story
became the answer.  So she says something first that he cannot get around, out
of what she has to answer for herself and without a trace of what she does not
know yet; and what he answers to her question is not the same story again.

凭什么让六十二户信你, she had said, and what he told her was how a man had died:
true, moving, and no answer.  That he will not wait for certainty a second time
is the answer, and it is asked for by itself; with a phrase in the question for
how it might begin, seven of eight answers began with that phrase.

How long 二十分钟 is in her words the program works out; the model had made half
as much again of it.  He says it her way from the start.  Where he did not, all
she had left to ask about the dead man was how long that is; where he did, she
asked why he had not called them off first.

Asked where the other one is, a man who woke up in somebody else's life said
that he had come to in this body.  It was the strangest thing in the chapter,
said by the way, and the salt woman went on about the calendar; once she even
asked how the body had come to him, of which nobody had told her.  He cannot
explain it himself, so he says what he saw when he opened his eyes.

The keeper of the tower speaks up in front of everybody, and against somebody
who stands there and calls him blind.  That is no confidence: nobody is sent
out of hearing, and who holds out is neither the one who speaks nor the one he
tells it to but the third, so the odd moves are his and the course is another.
And thirteen chapters before he had said to the lead that he did not see the
face.  Told only 说过的话再提起时要一样, a writer has him say two things and does
not notice; the reader does.  So what he once said is laid beside what he says
today, and where both cannot be true he owns up to it.  Shown the sentence whole
and asked for the words that matter, the model picked 除了他还有两个人, which was
true, three times of three; so the program cuts it up and every piece is judged
by itself.  Only what he told the one he speaks to now counts where it is the
lead himself: he was made to confess to his enemy that he had not been reading
the register aloud, which nobody had asked, and which gave the salt woman away.

The planner may write such a scene as a debate, with the arguments of both
sides.  One plan of three for that chapter did, and nobody asked whether
somebody speaks up there for the first time.  He does, so the exchange is worked
out like any other, out of the same arguments.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.amounts import figures
from app.planning.long_stay import goes_on
from app.planning.opening import author_block
from app.planning.scenes import normalize_scenes, scene_beat
from app.planning.validation import _chinese_bigrams
from app.story.authority_text import render_settled
from app.story.cast import card_names, in_full, names_of, person_meant
from app.story.chapter_contract import render_contract
from app.story.chapter_moves import move_kind
from app.story.debate import has_debate, normalize_debate
from app.story.epistemics import claims_made, gives_away, kept_past
from app.story.evidence import verify_quote
from app.story.gap_slips import gap_slips, gaps_note
from app.story.his_reason import only_reasons
from app.story.lead_names import lead_of, seen_by, taken_over
from app.story.matters import chapter_day
from app.story.scales import render_scales
from app.story.time_words import MODERN, conversions, in_old_words

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

FIRST_TIME, KNOWN, NEWS, ASKS_HIM, PLEDGE, UNSAID = "头一回说破", "早就知道", "报信回话", "求人办事", "应承表态", "没有说出口"
HEART_TO_HEART = "谈心交底"
# Nobody confides more than twice in a chapter, or none of it is the moment the book has waited for.
AT_MOST = 2
WHAT_CHARS, LINE_CHARS = (4, 60), (6, 90)
LINES, SECOND = ("takes", "asks", "answer", "after"), ("then", "then_asks", "then_answer")
# What makes him come out with the second thing, and how that is an answer to it.
CUE, BACK = "cue", "back"
SAID_BY_HIM = ("what", "answer", "then", "then_answer", BACK)
# 二十分钟＝一刻多: what he calls it before her, for whoever writes the scene.
LENGTHS = "lengths"
# Who holds out there when it is neither of the two; and that he says it for everybody to hear.
AGAINST, IN_PUBLIC = "against", "public"
# What he told somebody there before, and it was not so: 剩下那个没看清脸.
ONCE, HOLDS, WAS_NOT_SO, NOT_OF_IT = "once", "对得上", "没有照实说", "没有说到"
# So many of his sentences, cut into so many pieces of at least so many characters; so much of a piece finds it on the page.
SAID_BEFORE, PIECES, PIECE, AS_SPOKEN = 6, 16, 4, 0.5
SPOKEN = "spoken"
# So much of the quotation stands in the plan: 那一夜的门是我开的, for 是他开的.
AS_PLANNED = 0.4
# So much of what he asks stands in what he was stopping the other one with all along.
ASKED_BEFORE = 0.5
# So much of the second thing stands in the first answer: it is out already.
OUT_ALREADY = 0.6
# Words she cannot have before he has said them: 再核一遍.
FORETOLD = 4
# So much of a clause of the second thing stands in the answer to her question: he tells it again.
OVER_AGAIN = 0.8
_CLAUSE, _WHOLE = re.compile(r"[^\W_]{5,}"), re.compile(r"[\u3400-\u9fff]+")
# How somebody who lives by 时辰 and 刻 names a length of time, and how she asks about one she cannot count.
_OLD_TIME = re.compile(r"时辰|[一二两三四五六七八九十半几]刻|炷香|支香|盏茶")
_HOW_LONG = re.compile(r"多久|多长|多少工夫|多大工夫|几刻|是多少|什么意思|分钟|小时")
_ON_WHAT_GROUNDS = re.compile(r"凭什么|拿什么|凭哪|为什么|为何|怎么信|叫我信|要我信")
_INTO_A_BODY = re.compile(r"身[子体]里|[这那][副个具]?身[子体]|附[身体]|还魂|借尸|夺舍|转世|投胎|穿越")
_WANTS_PROOF = re.compile(r"凭什么[^，。；？]{0,6}[信听]|凭据|凭证|作证|拿什么[^，。；？]{0,4}[担保赔]|谁[来去]?担|担责")
_BEFORE_ALL = re.compile(r"(?<![不别没能肯敢愿])(?:当众|当堂|在众人面前|当着[^，。；]{1,12}(?:的面|说|讲|认|指))")
_PART = re.compile(r"[，。；：、,;:]+")
# Somebody named as the one who does it, not as the one it is done to, nor by what is his.
_DOER = r"(?<![对给向替跟和与把骗瞒害救帮])(?<![骗瞒害救帮欠][了着过]){}(?![的家])"
_SPEECH, _SENTENCE = re.compile(r"“([^”]+)”"), re.compile(r"[^。！？；]+[。！？；]?")
# Somebody opens his mouth there; whether it is news or a secret is for the model to say.
_SPEAKS_UP = re.compile(
    r"说(?:出|破|穿|明|清|开|实话|真话)|坦白|交(?:底|代|心)|吐(?:露|出|实)|道(?:出|破)|认(?:下|了|错)|承认|告诉|透露|摊牌|亮明|"
    r"讲(?:给|出|明)|招(?:认|供|了)|托出|松口|开口|不再(?:瞒|隐瞒)|实情|底细|身份"
)
_TEXT = {"type": "string"}
CONFIDED_SCHEMA = object_schema({
    "scenes": {"type": "array", "items": object_schema({
        "scene": {"type": "integer"}, "who": _TEXT, "to": _TEXT, "quote": _TEXT,
        "kind": {"type": "string", "enum": [FIRST_TIME, KNOWN, NEWS, ASKS_HIM, PLEDGE, UNSAID]},
    }, ["scene", "kind"])},
    "told": {"type": "array", "items": object_schema({
        "scene": {"type": "integer"}, "what": _TEXT, **{key: _TEXT for key in ("takes", "asks", "answer", CUE, *SECOND, BACK, "after")},
    })},
}, ["scenes", "told"])
ONCE_SCHEMA = object_schema({"items": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "verdict": {"type": "string", "enum": [HOLDS, WAS_NOT_SO, NOT_OF_IT]}}, ["n", "verdict"],
)}}, ["items"])

CONFIDED_SYSTEM = f"""你是长篇小说的场面设计。下面是一章的计划，正文还没有写。有的场里，有人把一直瞒着的一件事头一回当面说给了人听。这样的一下读者等了很久，最怕他说完了，听的人像没听见，接着谈别的。请你先认出来，再替听的人想好他怎么接。
先写 scenes，输入里问到的每一场答一条，说的是这一场里最要紧的那一次开口：
- who 说的人，to 听的人，只写名字；quote 计划里写他说出口的那几个字，逐字照抄；
- kind 从六个里选一个：
  “{FIRST_TIME}”：他自己的来历身份、做过的亏心事、藏着的东西、心里真正的打算，或者他亲眼看见却一直不肯说的事，这一场里头一回当面说给一个不知道的人；对方听了，会重新看他这个人，或者重新看一件旧事；
  “{KNOWN}”：听的人已经知道，或者早就拿住了他；
  “{NEWS}”：告诉一个消息、一个数目、一样查出来的结果，转一句话，回一句问话，讲一个道理；
  “{ASKS_HIM}”：请对方做一件事，自己请一件差事；
  “{PLEDGE}”：应下、回绝一件事，或者说自己认什么、担什么、往后怎么待他；
  “{UNSAID}”：话到嘴边没有说，或者瞒过去了。
再写 told，每一场“{FIRST_TIME}”写一条，没有就留空：
- what：先出口的是哪一件事，照资料写，30 字以内。计划里他有两件要说（自己是谁，又做过什么），别让他一口气说完：what 只写头一件，另一件写在 then；
- takes：听的人头一个念头把它当成什么。从他自己过的日子、他懂的事去想；他没见过的，他只会往他见过的上面靠。10 到 40 字；
- asks：他当场追问这一件的哪一处：他最听不懂的，或者和他自己最要紧的那件事碰上了的。对方说自己不是他以为的那个人，他多半先问原来那个人呢。他先前拿来拦人的话（凭什么信、谁担责、要什么凭据）不算追问，那等于没有听见。写意思，不写台词，10 到 45 字；
- answer：说的人怎么答这一问：只用听的人懂的东西讲，讲得比他想说的短；资料里他这时候已经知道的，照实说，资料里没有的、要留到后面的，他说不知道，或者只说一半，不编；takes 里听的人想岔了的，他不顺着认下来。第二件不在这里说出来；第二件要是正好就是这一问的答案，这里写他停住了、没有接上话。10 到 45 字；
- then：接着说出来的第二件，照资料写，30 字以内。计划里写着的时候长短是听的人不懂的说法，他一出口就换成听的人的说法，照输入里的【时长换算】写，不另外算；计划里只有一件，then、cue、then_asks、then_answer、back 都留空；
- cue：第二件不会自己冒出来。听的人听完头一件，拿自己正担着的人和事回来逼他一句，说的人绕不过去，才讲出第二件。他还没有听过第二件，这一句里不能有它的影子。10 到 40 字；
- then_asks、then_answer：听完第二件，他追问哪一处，说的人怎么答，规矩和 asks、answer 一样。挑这件事里最重的一处问：说的人当时怎么会那样做，或者那个人后来怎么样；一个数就能答完的不问。then_answer 只答他没听过的那一点，then 里说过的不再说一遍；
- back：cue 那一句要是问他凭什么，光有一件旧事还不算回答。这里写他末了怎么答上那一句：出过 then 里的事以后，眼前这一件他要怎么做、不肯再怎么做、拿自己的什么去担。落在眼前的人、日子和东西上，照计划里他这一场的打算写，是只有他才说得出的意思；then 里的事不再说一遍，8 到 45 字；第二件本身就答了 cue 那一句，留空；
- after：从这一刻起，听的人待他哪一样和先前不同，要当场看得见：一个动作，一个叫法，给他或者不再给他的一样东西。他还瞒着别人的，当着别人一切照旧，写明只在没有旁人的时候。10 到 40 字。
守住：计划写好的结果不改；资料里没有的人、东西、数目不要添，资料里写定的数目和东西的样子不要动；谁还不知道的事，他不能拿来问；后面的章才揭开的事，碰都不碰。
只输出严格 JSON：{{"scenes":[{{"scene":1,"who":"","to":"","quote":"","kind":"{NEWS}"}}],"told":[{{"scene":1,"what":"","takes":"","asks":"","answer":"","then":"","cue":"","then_asks":"","then_answer":"","back":"","after":""}}]}}"""


def _speaking(plan: dict[str, Any], route: Any) -> list[int]:
    """The numbers of the scenes in which somebody may speak up; none where the route wants a debate, which has its own order.

    That is every scene of a chapter that answers a question of the book, or is carried by people opening their hearts to
    each other.  Only those with a 说 or a 告诉 in them had been asked about, and the one the book had waited for
    twenty-three chapters said 认下自己不是宋九.
    """
    if isinstance(route, dict) and has_debate(route.get("debate")):
        return []
    answers = (
        plan.get("chapter_type") == "revelation" or move_kind(plan.get("means_kind")) == HEART_TO_HEART
        or any("payoff" in str(action) for action in plan.get("thread_actions") or [])
    )
    return [
        number for number, scene in enumerate(normalize_scenes(plan.get("scenes")), start=1)
        if answers or _SPEAKS_UP.search("；".join(scene[key] for key in ("choice", "outcome", "by", "tells")))
    ]


def _line(value: Any) -> str:
    return str(value or "").strip().strip("“”").rstrip("。；; ")


def _as_planned(beat: str, quote: Any) -> bool:
    """Whether the plan has him say it, word for word or in another person's mouth."""
    words = _chinese_bigrams(str(quote or ""))
    return verify_quote(beat, quote)["verified"] or bool(words) and len(words & _chinese_bigrams(beat)) >= AS_PLANNED * len(words)


def _asked_before(line: str, scene: dict[str, str], said: str) -> bool:
    """凭什么让六十二户信: whether he only goes on demanding what he demanded before he was told."""
    words = _chinese_bigrams(line) - _chinese_bigrams(said)
    return bool(_WANTS_PROOF.search(line)) or len(words & _chinese_bigrams(f"{scene['want']}；{scene['obstacle']}")) > ASKED_BEFORE * len(words)


def _second_faults(number: int, row: dict[str, Any]) -> list[str]:
    """What is wrong with how the second thing comes out and is taken; the row is worth having all the same."""
    who, to, then, faults = row["who"], row["to"], row["then"], []
    second = _chinese_bigrams(then)
    if len(second & _chinese_bigrams(f"{row['what']}；{row['answer']}")) >= OUT_ALREADY * len(second):
        faults.append(f"第 {number} 场的第二件（{then[:24]}）前面已经说出来了：换成资料里他还没有说的那一件；没有就把 then、cue、then_asks、then_answer 留空")
    known = f"{row['what']}；{row['takes']}；{row['answer']}"
    for key in ("asks", CUE):
        said = row.get(key, "")
        early = next((
            then[place:place + FORETOLD] for place in range(len(then) - FORETOLD + 1)
            if _WHOLE.fullmatch(then[place:place + FORETOLD]) and then[place:place + FORETOLD] in said and then[place:place + FORETOLD] not in known
        ), "")
        if early:
            faults.append(f"第 {number} 场的 {key} 里有“{early}”，这时候{to}还没有听{who}说起第二件，不会这样问；换成{to}自己正担着的事")
    if CUE not in row:
        faults.append(f"第 {number} 场没有写 cue：{to}哪一句话逼得{who}把第二件也说出来")
    elif BACK not in row and _ON_WHAT_GROUNDS.search(row[CUE]):
        faults.append(f"第 {number} 场的 cue 问的是{who}凭什么，说出第二件还没有答上：写 back，出过那样的事，眼前这一件{who}要怎么做、拿什么去担")
    for key, instead in (("then_answer", f"只答{to}问的那一处"), (BACK, "只写眼前这件事他怎么做")):
        words = _chinese_bigrams(row.get(key, ""))
        again = next((clause for clause in _CLAUSE.findall(then) if len(_chinese_bigrams(clause) & words) >= OVER_AGAIN * len(_chinese_bigrams(clause))), "")
        if again:
            faults.append(f"第 {number} 场的 {key} 又说了一遍“{again}”，then 里已经说过；{instead}")
    return faults


_TOLD_ASKED_ANSWERED = (("answer", "asks", "answer"), ("then", "then_asks", "then_answer"))


def _explained(number: int, row: dict[str, Any], beat: str) -> list[str]:
    """What nobody there has a word for, how a man comes into another one's body, said or asked by the way; the plan may want it said."""
    faults = []
    for key in () if _INTO_A_BODY.search(beat) else ("what", "asks", "answer", "then", "then_asks", "then_answer"):
        if found := _INTO_A_BODY.search(row.get(key, "")):
            faults.append(
                f"第 {number} 场的 {key} 里有“{found[0]}”：{row['to']}没有听说过这种事，" + (
                    f"{row['who']}也没有这样说过，问不出来；只从{row['who']}说出口的那几个字里去问" if key.endswith("asks")
                    else f"接不住。只写{row['who']}睁开眼看见的、旁人管他叫的；怎么会这样，他也不知道"
                )
            )
    return faults[:2]


def _strange_time(row: dict[str, Any], user: str) -> str:
    """A length of time he tells her and she cannot count: 二十分钟, to somebody who lives by 时辰 and 刻."""
    found = next((match for key in SAID_BY_HIM if (match := MODERN.search(row.get(key, "")))), None) if "时辰" in user else None
    return found[0] if found else ""


def _her_way(row: dict[str, Any], user: str, table: str) -> dict[str, Any]:
    """What is still left of that, put into her words by the program: in what he says, or in his answer when she asks how long it was."""
    better = {**row}
    for said, asked, answer in _TOLD_ASKED_ANSWERED if _strange_time(row, user) else ():
        found = MODERN.search(better.get(said, ""))
        called = in_old_words(found[0], table) if found else []
        if not called:
            continue
        if answer != said and _HOW_LONG.search(better.get(asked, "")):
            if not _OLD_TIME.search(better[answer]):
                better[answer] = f"那工夫照这里的说法是{called[0]}；{better[answer]}"
        else:
            better.update({key: better[key].replace(found[0], called[0]) for key in {said, asked, answer} if key in better and called[0] not in better[key]})
    return better


ONCE_SYSTEM = f"""长篇小说里的一个人，今天要把一件一直瞒着的事说出来，今天说的这件事是真的。下面是他从前当面对人说过的话，程序一小截一小截编了号。一截一截答：今天这件事既然是真的，这一截还能不能是真的？
- 不能：从前说没看见、没看清、不知道、没有这回事，今天却说得出来，或者从前说的是这样、今天说的是那样，写“{WAS_NOT_SO}”；
- 能：说的是同一件事，只是从前说得少，写“{HOLDS}”；
- 这一截说的是别的事，写“{NOT_OF_IT}”。
每一截只看它自己，同一句里别的几截对不对，不管。
只返回 JSON：{{"items":[{{"n":1,"verdict":"{NOT_OF_IT}"}}]}}"""


def _as_spoken(project: dict[str, Any], number: int, piece: str) -> str:
    """How he put it on the page: 剩下那个，我没看清脸, where the ledger has 剩下那个他没看清脸; empty when it is not found."""
    chapters, words = project.get("chapters") or [], _chinese_bigrams(piece)
    text = str(chapters[number - 1].get("content") or "") if 0 < number <= len(chapters) else ""
    said = [line.strip() for speech in _SPEECH.findall(text) for line in _SENTENCE.findall(speech)]
    best = max(said, key=lambda line: (len(words & _chinese_bigrams(line)), -len(line)), default="")
    return best.rstrip("。，") if words and len(words & _chinese_bigrams(best)) >= AS_SPOKEN * len(words) else ""


async def _said_otherwise(project: dict[str, Any], index: int, row: dict[str, Any], beat: str, pov: str, completion: Completion) -> dict[str, Any]:
    """``{"chapter", "to", "words"}``: what he once told somebody who is there today, and it was not so; ``spoken`` as it stands on the page."""
    names, today = card_names(project), f"{row['what']}；{row.get('then', '')}".rstrip("；")
    card = next((item for item in project.get("characters") or [] if names_of(item)[:1] == [row["who"]]), {})
    near = _chinese_bigrams(today)
    said = []
    for number, _text, to, words in claims_made(project.get("memory") or {}, card, index + 1):
        heard = person_meant(names, to)
        there = heard in (row["to"], pov) or any(alias in beat for alias, name in names.items() if name == heard)
        if heard == row["to"] if row.get("lead") else there:
            said.append((number, heard, words))
    said = sorted(sorted(said, key=lambda claim: -len(_chinese_bigrams(claim[2]) & near))[:SAID_BEFORE])
    pieces = [
        (number, heard, part) for number, heard, words in said for part in (part.strip("“” ") for part in _PART.split(words)) if len(part) >= PIECE
    ][:PIECES]
    if not pieces:
        return {}
    held: list[dict[str, Any]] = []

    def validate(result: dict[str, Any]) -> None:
        verdicts = {item.get("n"): item.get("verdict") for item in result.get("items") or [] if isinstance(item, dict)}
        if missing := [str(place) for place in range(1, len(pieces) + 1) if place not in verdicts]:
            raise ValueError(f"第 {'、'.join(missing)} 截没有答")
        held[:] = [
            {"chapter": number, "to": heard, "words": part}
            for place, (number, heard, part) in enumerate(pieces, start=1) if verdicts[place] == WAS_NOT_SO
        ]

    listed, before = [], None
    for place, (number, heard, part) in enumerate(pieces, start=1):
        if (number, heard) != before:
            listed.append(f"第 {number} 章对{heard}说：")
        listed.append(f"{place}. {part}")
        before = (number, heard)
    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": ONCE_SYSTEM}, {"role": "user", "content": f"【今天说出来的】{row['who']}：{today}\n【他从前说过的】\n{chr(10).join(listed)}"}],
            temperature=0.1, max_tokens=800, timeout_seconds=90, workload="planning", schema=ONCE_SCHEMA, validate=validate,
        )
    except Exception:  # noqa: BLE001 - then nobody is reminded of it
        return {}
    once = max(held, key=lambda item: (len(_chinese_bigrams(item["words"]) & near), item["chapter"]), default={})
    spoken = _as_spoken(project, once["chapter"], once["words"]) if once else ""
    return {**once, SPOKEN: spoken} if spoken else once


def _acting(obstacle: str, names: dict[str, str]) -> list[str]:
    """Who does something in what stands in the way there, clause by clause; ``""`` where a clause begins with nobody's name."""
    return [
        next((names[alias] for alias in sorted(names, key=len, reverse=True) if part.strip().casefold().startswith(alias)), "")
        for part in _PART.split(obstacle)
    ]


def _accused(row: dict[str, Any], scene: dict[str, str], names: dict[str, str]) -> bool:
    """Whether he tells it to the very man who has done it and holds out against him.

    推宋九的人是韩敬斋, said to 韩敬斋: what he makes of it is nothing new, and nobody hears it.  豆子的爹 is not 豆子,
    and 他骗了钟四娘 is no deed of hers.
    """
    to, said = row["to"], f"{row['what']}；{row.get('then', '')}".casefold()
    named = any(re.search(_DOER.format(re.escape(alias)), said) for alias, name in names.items() if len(alias) > 1 and name == to)
    return named and to in _acting(scene["obstacle"], names)


def _third_there(row: dict[str, Any], obstacle: str, names: dict[str, str]) -> str:
    """Somebody else who holds out there.  韩敬斋以他左眼瞎为由不认.

    The one it is said against, wherever the plan's obstacle has him act; or whoever acts in it when neither of the two does.
    The keeper is afraid as well, and says so in half a sentence: that made him the one in the way, and the man he
    speaks against stood by for ten moves.
    """
    acting = _acting(obstacle, names)
    said, two = f"{row['what']}；{row.get('then', '')}".casefold(), {row["who"], row["to"]}
    spoken_of = {name for alias, name in names.items() if len(alias) > 1 and alias in said}
    accused = next((name for name in acting if name and name in spoken_of - two), "")
    return accused or ("" if two & {*acting} else next((name for name in acting if name), ""))


async def settle_confidences(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> dict[str, Any]:
    """The plan with ``confided``: ``[{"scene", "who", "to", "lead", "own", "what", "takes", "asks", "answer", "after"}]``.

    ``lead`` where it is the one we look on with who says it, ``own`` where it is about himself: both together, that is
    the scene the chapter is there for.  Where he has a
    second thing to say, ``then`` with ``cue``, what makes him say it, ``then_asks`` and ``then_answer``.  ``against`` is
    a third one who holds out there, ``public`` that everybody is to hear it, ``once`` what he had said of it before and
    was not so.  Without a row the scene is written as planned.  Where one of them carries the chapter the exchange is
    worked out as well, in place of the planner's debate: ``pleas`` keeps the arguments of the other side for it.
    """
    numbers = _speaking(plan, project["chapters"][index].get("route"))
    if not numbers:
        return {**plan, "confided": []}
    scenes, names = normalize_scenes(plan.get("scenes")), card_names(project)
    listed = "\n".join(f"第 {number} 场：{scene_beat(scene)}" for number, scene in enumerate(scenes, start=1))
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    contract, table = render_contract({**project["chapters"][index], "plan": plan}), render_scales(project)
    lengths, today = conversions(f"{listed}\n{contract}", table) if "时辰" in table else "", chapter_day(project, index)
    lead, former = (names_of(lead_of(project)) or [""])[0], taken_over(project)
    reasoning = only_reasons(plan.get("owed"))
    user = "\n\n".join(part for part in (
        author_block(project, author, 3000, 600, number=index + 1),
        render_settled(project, listed, index),
        f"【第{index + 1}章的合同】\n{contract}",
        f"【这一章的场次】\n{listed}",
        f"【时长换算】听的人不懂的说法，照这个换：{lengths}" if lengths else "",
        gaps_note(f"{listed}\n{contract}", table, today),
        f"【{lead}要是说起自己的来历】怎么会成了{former}，他自己也讲不清，就说不知道，不替听的人解释。他说得出口的，只有睁开眼看见的地方、"
        f"旁人管他叫什么；再往前的{former}，他没有见过。听的人也只能从他说出口的那几个字里去猜、去问。" if former else "",
        f"【还没有到说破的时候】{'、'.join(reasoning)}：这一章他拿自己的道理当面拦人，瞒着的照旧瞒着。那是讲一个道理，kind 写“{NEWS}”。" if reasoning else "",
        f"【要答的】第 {'、'.join(map(str, numbers))} 场",
    ) if part)
    held: list[dict[str, Any]] = []
    pov = seen_by(project, plan, names)
    unknown = {names_of(card)[0]: kept_past(card, index + 1) for card in project.get("characters") or [] if isinstance(card, dict) and names_of(card)}

    def validate(result: dict[str, Any]) -> None:
        spoken = {row.get("scene"): row for row in result.get("scenes") or [] if isinstance(row, dict) and row.get("scene") in numbers}
        faults = [f"第 {number} 场没有答" for number in numbers if number not in spoken]
        told = {row.get("scene"): row for row in result.get("told") or [] if isinstance(row, dict)}
        rows = []
        for number, row in spoken.items():
            if row.get("kind") != FIRST_TIME:
                continue
            who, to = (person_meant(names, _line(row.get(key))) for key in ("who", "to"))
            if who == to or {who, to} - set(names.values()) or who in reasoning:
                continue  # nobody of the book says it there, or it is not his secret, whatever has been picked
            scene = scenes[number - 1]
            if not _as_planned(scene_beat(scene), row.get("quote")):
                faults.append(f"第 {number} 场的 quote 计划里没有：照抄计划里写他说出口的那几个字，不替他编台词；计划里他没有说，kind 就不是“{FIRST_TIME}”")
                continue
            answer = told.get(number) or {}
            lines = {key: _line(answer.get(key)) for key in ("what", *LINES, *(SECOND if _line(answer.get("then")) else ()))}
            if "then" in lines and LINE_CHARS[0] <= len(cue := _line(answer.get(CUE))) <= LINE_CHARS[1]:
                lines[CUE] = cue
            if "then" in lines and LINE_CHARS[0] <= len(back := _line(answer.get(BACK))) <= LINE_CHARS[1]:
                lines[BACK] = back
            short = [
                key for key, line in lines.items()
                if not (WHAT_CHARS if key in ("what", "then") else LINE_CHARS)[0] <= len(line) <= (WHAT_CHARS if key in ("what", "then") else LINE_CHARS)[1]
            ]
            lines = {key: in_full(project, line) for key, line in lines.items()}
            figure = next((found for found in figures("，".join(lines.values())) if found not in user), "")
            wrong_day = next(iter(gap_slips("。".join(lines.values()), table, today)), None)
            if short:
                faults.append(f"第 {number} 场的 {'、'.join(short)} 没有写，或者长短不合")
            elif figure:
                faults.append(f"第 {number} 场里的“{figure}”资料里没有，数目不要自己添")
            elif wrong_day:
                faults.append(f"第 {number} 场里的“{wrong_day['said']}”不对，照尺度表，{wrong_day['fact']}")
            else:
                for key in SAID_BY_HIM:
                    if not_told := gives_away(lines.get(key, ""), unknown.get(who, [])):
                        faults.append(f"第 {number} 场的 {key} 里，{who}说出了他自己还不知道的事（{not_told}）：没有人告诉过他。他知道多少说多少，问到这里就说不知道")
                        if key != "what":
                            lines[key] = f"{who}照实说，这个他也不知道，没有人告诉过他"
                rows.append(row := {"scene": number, "who": who, "to": to, "lead": who == pov, "own": _his_own(who, lines["what"], names), **lines})
                if _accused(row, scene, names) and (listening := others_there(project, scenes, number, row)):
                    faults.append(
                        f"第 {number} 场说破的正是{to}自己做过的事，他早就知道，算不上听见：to 换成在场头一回听见这件事的人（{listening}里的一个），"
                        f"takes、asks、after 都照那个人写；{to}当面不认，另外会排"
                    )
                faults += [
                    f"第 {number} 场的 {key}“{lines[key][:24]}”是他先前就拿来拦人的话，等于没有听见；换成他对刚听见的这件事的一问"
                    for key in ("asks", "then_asks") if key in lines and _asked_before(lines[key], scene, f"{lines['what']}；{lines.get('then', '')}")
                ]
                faults += _second_faults(number, row) if "then" in row else []
                faults += _explained(number, row, scene_beat(scene)) if former and who == lead else []
                if strange := _strange_time(row, user):
                    called = next(iter(in_old_words(strange, table)), "")
                    faults.append(
                        f"第 {number} 场的“{strange}”{to}听不懂：{who}一出口就换成{to}的说法（" + (f"说成“{called}”" if called else "一刻、几刻、半个时辰")
                        + f"），{to}也就不用问这是多久，追问这件事本身"
                    )
        held[:] = rows[:AT_MOST]
        if faults:
            raise ValueError("；".join(faults[:6]))

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": CONFIDED_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.6, max_tokens=2000, timeout_seconds=200, workload="planning",
            schema=CONFIDED_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception:  # noqa: BLE001 - what holds of the answer is better than nothing, and nothing is the plan as it was
        pass
    rows = []
    for row in held:
        scene = scenes[row["scene"] - 1]
        beat = scene_beat(scene)
        more = {
            LENGTHS: lengths, AGAINST: row["to"] if _accused(row, scene, names) else _third_there(row, scene["obstacle"], names),
            IN_PUBLIC: bool(_BEFORE_ALL.search(beat)),
            ONCE: await _said_otherwise(project, index, row, beat, pov, completion),
        }
        rows.append({**_her_way(row, user, table), **{key: value for key, value in more.items() if value}})
    # What he tells the very man somebody speaks up against there is a move in the quarrel with him.
    against = {row[AGAINST] for row in rows if row.get(AGAINST)}
    plan = {**plan, "confided": [row for row in rows if row["to"] not in against or row.get(AGAINST)]}
    if not has_debate(plan.get("debate")) or not any(carries(row) or row["scene"] == plan.get("answer_scene") for row in plan["confided"]):
        return plan
    debate = normalize_debate(plan["debate"])
    pleas = [*debate["opponent_strongest_arguments"], debate["opponent_counterattack"]]
    return {**{key: value for key, value in plan.items() if key != "debate"}, "pleas": [line for line in pleas if line]}


def carries(row: dict[str, Any]) -> bool:
    """Whether a chapter can be there for it: the lead speaks of himself, or somebody speaks up against a man who stands there."""
    return bool(row.get("lead") and row.get("own", True) or row.get(AGAINST))


def passed_on(row: dict[str, Any]) -> bool:
    """Whether the one we look on with only tells what he has heard or found out about somebody else, and nobody stands up against it."""
    return bool(row.get("lead") and not row.get("own", True) and not row.get(AGAINST))


def _his_own(who: str, what: str, names: dict[str, str]) -> bool:
    """Whether it is about himself.

    What the errand boy had seen at night, passed on by the lead, took the room of the main scene and its exchange: the
    inspector he tells it to stood in his way there, and the name on the slip was given one line.
    """
    said = {name for alias, name in names.items() if len(alias) > 1 and alias in what}
    return "自己" in what or who in said or not said


def confided_in(plan: dict[str, Any], number: int) -> dict[str, Any]:
    """What somebody says there for the first time, and how it is taken; empty for most scenes."""
    rows = plan.get("confided") if isinstance(plan.get("confided"), list) else []
    return next((row for row in rows if isinstance(row, dict) and row.get("scene") == number and row.get("asks")), {})


def others_there(project: dict[str, Any], scenes: list[dict[str, str]], number: int, row: dict[str, Any]) -> str:
    """Who else the plan names in that scene; whether he is there to hear it, it does not say.  一个潮房书手 is not 邬书手.

    The guard sat on the threshold in the scene before and in the one after; that
    of the confession did not name him, so nobody asked how he is not to hear it.
    """
    around = scenes[max(0, number - 2) : number + 1]
    there = [scenes[number - 1], *(one for one, other in zip(around, around[1:], strict=False) if goes_on(one, other)), *(
        other for one, other in zip(around, around[1:], strict=False) if goes_on(one, other)
    )]
    beat = "\n".join(map(scene_beat, there))
    named = [names_of(item) for item in project.get("characters", []) or [] if isinstance(item, dict)]
    return "、".join(names[0] for names in named if names and names[0] not in (row["who"], row["to"]) and any(name in beat for name in names))


def in_the_way(row: dict[str, Any], obstacle: str, pov: str) -> str:
    """Which of the two holds out against the other there.

    The guard on the threshold was in the plan's obstacle as well; given every
    odd move, he left her one of ten, and nobody made him speak of the dead man.
    """
    who, to = row["who"], row["to"]
    if row.get(AGAINST):
        return str(row[AGAINST])
    held_by_hearer = to in obstacle if (to in obstacle) != (who in obstacle) else who == pov
    return to if held_by_hearer else who


def _once_said(row: dict[str, Any]) -> str:
    """What he said then, in the words of the page where they were found."""
    once = row.get(ONCE)
    return str(once.get(SPOKEN) or once.get("words") or "") if isinstance(once, dict) else ""


def _owns_up(row: dict[str, Any]) -> str:
    """The keeper had said thirteen chapters before that he did not see the face."""
    if not (said := _once_said(row)):
        return ""
    who, once = row["who"], row[ONCE]
    heard = once["to"]
    return (
        f"{who}第{once['chapter']}章对{heard}说的是“{said}”，那一回没有照实说，读者记得："
        + (f"{heard}这一问里就带出那半句" if heard == row["to"] else f"这句话只有{heard}听过，旁人不知道，不会拿来问他")
        + f"，{who}自己认下来，只用半句说那时候为什么"
    )


def _testimony(row: dict[str, Any]) -> tuple[str, ...]:
    """The moves where a third one holds out against what is said, and says so to his face; it ends as the plan has it, and what was said has been heard."""
    who, to, against = row["who"], row["to"], row[AGAINST]
    owns = f"。{owns}" if (owns := _owns_up(row)) else ""
    taken = f"{to}接这件事本身，不转去谈别的：头一个念头是{row['takes']}，追问的是{row['asks']}；{who}答：{row['answer']}{owns}"
    second = (
        f"{against}再拆一处，拿别的压他：{who}为什么到今天才说，或者说出来要连累谁",
        f"{who}绕不过去，才说出第二件（{row['then']}），也只说最短的一句",
    ) if row.get("then") else ()
    return (
        f"{against}拿计划里“受阻”写的那一样压下来",
        f"要过关的人把手里的那一样摆出来顶住，{against}不认",
        f"{against}加码：当场就要收走一样东西、带走一个人，逼得一直没有开口的{who}再也站不住",
        f"{who}把一直瞒着的事说出了口（{row['what']}），只说最短的一句，说完停住",
        f"{against}当众拆这句话，不喊冤，挑{who}最难答的一处问：他凭什么知道得这么清楚。这一手最难接",
        taken, *second,
        f"{against}不再争这句话，拿自己管得着的那一样压下来：第 3 手他要收走的东西、要带走的人，到底收没收走、带没带走，在这一手里写明；"
        "计划里的“结果”是他占了上风的，也在这一手里定下来",
        "要过关的人接住：计划里“代价”写的那一样当场丢掉；说出口的话收不回去了，在场的人都听见了",
    )


def course_of(row: dict[str, Any], obstacle: str, pov: str, others: str = "") -> tuple[str, ...]:
    """The moves of a scene in which it comes out, the odd ones his who stands in the way: six, and ten where he has two things to say."""
    if row.get(AGAINST) and row[AGAINST] != row["to"]:
        return _testimony(row)
    who, to = row["who"], row["to"]
    others = "" if row.get(IN_PUBLIC) or row.get(AGAINST) else others
    aside = (
        f"。{others}这时候要是在跟前听得见，先有一件看得见的事把人支开，或者两个人挪到听不见的地方，再开口；不靠一路咬耳朵。"
        f"谁是躲着{others}进来的，就不能叫{others}看见，更不去支使他"
    ) if others else ""
    takes = f"{to}先接这件事本身，不许当没听见、转去谈别的：头一个念头是{row['takes']}，追问的是{row['asks']}"
    begun = (
        "拦的人拿计划里“受阻”写的那一样拦住他",
        "他拿面上说得过去的理由应付，不管用",
    )
    answers = f"{who}答这一问：{row['answer']}" + (f"。{owns}" if (owns := _owns_up(row)) else "")
    back = f"，末了接回{to}逼他的那一句：{row[BACK]}" if row.get(BACK) else ""
    if not row.get("then"):
        second: tuple[str, ...] = ()
    elif row.get(CUE):
        answers += "，答完不往下讲"
        second = (
            f"{to}拿自己担着的事逼回来：{row[CUE]}。{to}还没有听过第二件，这一手里不提", f"{who}绕不过去，才说出第二件（{row['then']}），也只说最短的一句",
        )
    else:
        answers += f"。停一停，才说出第二件（{row['then']}），也只说最短的一句"
        second = ()
    if in_the_way(row, obstacle, pov) == to:
        moves = (
            *begun,
            f"拦的人加码：换一样凭的，逼到{who}一直绕开的那一处",
            f"{who}把瞒着的事说出了口（{row['what']}），只说最短的一句，说完停住{aside}",
            takes if row.get("then") else f"{takes}。这一手最难接",
            answers, *second,
        )
        if row.get("then"):
            moves = (*moves, f"{to}接这第二件，不转去谈别的，追问的是{row['then_asks']}。这一手最难接", f"{who}答：{row['then_answer']}{back}")
        return (
            *moves[:-1], f"{moves[-1]}；计划里“代价”写的那一样也在这时候丢掉。计划里的“结果”就是靠说出来的这些来的，"
            f"{to}听完是什么样子、怎么答应的，写在 yields 里，不挤进这一手",
        )
    said = f"{who}把一直瞒着的事说出了口（{row['what']}），说得最短，不是服了，是再瞒不下去{aside}"
    begun = (*begun, "拦的人加码：换一样凭的，或者不说话先动手", "他拿出真正管用的那一样，拦的人守不住了", said)
    if row.get("then"):
        return (*begun, takes, answers, *second, f"{to}接这第二件，追问的是{row['then_asks']}；{who}答：{row['then_answer']}{back}")
    return (*begun, f"{takes}；{answers}")


def confided_note(plan: dict[str, Any], number: int) -> str:
    """For the writer of the scene in which it comes out."""
    row = confided_in(plan, number)
    if not row:
        return ""
    who, to = row["who"], row["to"]
    second = "" if not row.get("then") else (
        f"- {row[AGAINST]}再拆一处，逼到{who}为什么到今天才说，说出来要连累谁；{who}绕不过去，才说出第二件：{row['then']}，也说得短，前面说过的不再说一遍；\n"
    ) if row.get(AGAINST) else (
        (
            f"- 答完不往下讲。{to}拿自己担着的事逼回来：{row[CUE]}；{who}绕不过去，才说出第二件：{row['then']}，也说得短。"
            f"这一句出口以前，{to}没有听过这件事，问话里不能先提到它；\n" if row.get(CUE) else f"- 答完停一停，{who}才说出第二件：{row['then']}，也说得短；\n"
        ) + f"- {to}追问：{row['then_asks']}；{who}答：{row['then_answer']}，刚说过的不再说一遍。两件不要一口气说完；\n"
        + (f"- {who}末了把话接回{to}逼他的那一句：{row[BACK]}。这一句要让读者听得出，他说这件旧事就是在答{to}；\n" if row.get(BACK) else "")
    )
    return (
        f"这一场里{who}把一直瞒着的一件事头一回说给了{to}：{row['what']}。这是读者等了很久的一下，给它留够地方。\n"
        f"- {who}说得短，说完停住，不接着讲道理；\n"
        f"- {to}先接这件事本身，再谈别的。头一个念头：{row['takes']}；追问的：{row['asks']}；\n"
        f"- {who}答：{row['answer']}；\n"
        + second
        + (f"- {who}对{to}说到时候长短，照{to}的说法：{row[LENGTHS]}。他自己惯用的说法留在心里，不说出口，也不当面讲解；\n" if row.get(LENGTHS) else "")
        + (f"- {owns}；\n" if (owns := _owns_up(row)) else "")
        + f"- {to}听完，先给一下反应：一个动作、半句话，或者一时没有出声；从这一刻起待{who}有一样和先前不同：{row['after']}；\n"
        + f"- {_who_hears(row)}\n"
        "这里写的是意思，话由你来写，不照抄；写成话、停顿和动作，旁白不解释他们心里怎么想。"
    )


def _who_hears(row: dict[str, Any]) -> str:
    if row.get(AGAINST):
        return f"这是当着众人说的，不把人支开：在场的人各有一下反应，{row[AGAINST]}也听着，不服；{row['who']}不跟他争，只答自己知道的那一点。"
    if row.get(IN_PUBLIC):
        return "这是当着众人说的，不把人支开：在场的人各有一下反应。"
    return "旁边有听不得的人，开口以前先写他离了跟前，说完他再回来；不写成两个人一路咬耳朵。"


def own_part(plan: dict[str, Any], names: list[str]) -> list[str]:
    """What one person says or asks when it comes out, for his rehearsal."""
    lines = []
    for row in plan.get("confided") or []:
        if not isinstance(row, dict) or not row.get("asks"):
            continue
        if any(name and name in str(row.get("who", "")) for name in names):
            pressed = f"；答完先停住，等对方再逼一句（{row[CUE]}），你" if row.get(CUE) else "；然后你"
            second = f"{pressed}才说出第二件：{row['then']}；再追问，你答：{row['then_answer']}" if row.get("then") else ""
            second += f"；末了答上对方逼你的那一句：{row[BACK]}" if row.get(BACK) else ""
            if said := _once_said(row):
                second += f"；第{row[ONCE]['chapter']}章你对{row[ONCE]['to']}说的是“{said}”，那回没有照实说，今天自己认下来"
            lines.append(f"把一直瞒着的事说给{row['to']}：{row['what']}，只说一两句；对方追问，你答：{row['answer']}{second}")
        elif any(name and name in str(row.get("to", "")) for name in names):
            pressed = f"；听他答完，你拿自己担着的事逼回去：{row[CUE]}" if row.get(CUE) else ""
            second = f"{pressed}；他这才说出第二件，你先前不知道：{row['then']}，你追问：{row['then_asks']}" if row.get("then") else ""
            lines.append(f"头一回听{row['who']}说：{row['what']}。你头一个念头：{row['takes']}；你追问：{row['asks']}{second}")
        if (said := _once_said(row)) and any(name and name in str(row[ONCE]["to"]) for name in names):
            lines.append(f"你记得，{row['who']}第{row[ONCE]['chapter']}章当面对你说的是“{said}”，和今天说的对不上")
    return lines
