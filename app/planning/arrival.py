"""What a book has long been running towards comes in a scene of its own, and how it comes is settled before it is written.

For twenty-four chapters one book had counted the days to a flood.  In the plan of that day it stood last among the results of
the scene in which the prefect is brought to clear the dyke: 知府喝令敲锣；民夫退尽；潮午时初刻到，只冲走祭器.  Two writers in
turn spent the scene on the prefect.  The flood had a hundred and sixty characters, and the people it was meant to drown stood
round the altar while it wet the steps.  A draft that had it 高过塘面半人多，拍在石塘上 was thrown away, for drafts are weighed
scene by scene, and in this one the prefect had been better.

``awaited`` finds the scene.  The model sorts what happens in it into what is there before the thing comes, what comes with it and
what people go on to do when it has passed, line by line, and works out the coming: how far it reaches, who stands where, what is
heard first, what it runs into, what it takes.  The program gives each of the three a scene of its own, and looks after what can be
looked after: everybody present has a place, nothing is done twice, no figure is made up, and the thing is not called small.

Told that everybody is out of its reach, the model wrote 它够不着 behind each of five names and left them where they were, on the
steps the flood 翻过; and because they stood there it came no higher than the foot of the altar.  So how far it reaches is settled
before anybody has a place, the ground that has just been cleared lies under it, and somebody who did not write it reads the steps
with the places beside them: does it get there, what would have become of whoever had stayed, can 铜漏还在原处 be true.

Only what comes by itself is worked out here.  A trial or a wedding is made by the people in it, move by move (``standoff``).
"""
from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK, PLAN
from app.planning.awaited import awaited, awaited_note, falls_on
from app.planning.opening import author_block
from app.planning.scenes import MAX_SCENES, ORDINARY, SCENE_KEYS, normalize_scenes, scene_beat
from app.planning.validation import _chinese_bigrams
from app.story.authority_text import render_people, render_settled
from app.story.calendar import gap_days, parse_story_dates
from app.story.cast import card_names, named_in, names_of, person_meant
from app.story.chapter_contract import render_contract
from app.story.clock import clock_times
from app.story.epistemics import gives_away, kept_past
from app.story.lead_names import seen_by

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

BY_ITSELF, BY_HANDS, NOT_HERE = "它自己到跟前", "靠人一步一步办成", "这一章里没有来"
BEFORE, WITH_IT, AFTER = KINDS = "它来以前", "它来了才有", "它过去以后"
SAFE, IN_REACH = "它够不着", "它够得着"
STEPS = ("far", "near", "here", "strikes", "takes", "left")
STEP_CHARS, PLACE_CHARS, DEED_CHARS, REACHES_CHARS = (6, 90), (2, 50), (4, 80), (6, 120)
# 潮头撞过祭台石脚往坡下泄开，水势一落，人又迈得动步；午时初刻潮到，随即过去 is no time of day.
MOMENT_CHARS = 24
CARD_CHARS = 1800
# So much of a step is in the one before it: the thing comes a second time.
SAME_AGAIN = 0.6
OUT_OF_REACH = "已经退到它够不着的地方"
# What would have become of whoever had not left the ground that was cleared for it, and whether a thing can still be as it was.
LOST, SHAKEN, UNHURT = "没命或者重伤", "湿了脏了吓一跳", "没事"
HOLDS, CANNOT_BE = "说得通", "说不通"
# Whether what he keeps his eyes on is with him, or still where it comes over it.
WITH_HIM, LEFT_THERE, NO_SUCH_THING = "在他跟前", "还留在它底下", "没有这样东西"
# 退到祭台后高坡 is away from 祭台, 祭台台基上 and 祭台高处石阶 are not, and nor is 祭台后石脚: that is the foot of it.
_AWAY = re.compile(
    r"(?:的?(?:左|右|正|斜|东|西|南|北)?(?:后|侧|旁|外|对面|背)(?:方|面|头|边)?|以[上外]|上方|往上|之上)的?(?!(?:石|台|墙)?(?:脚|基|阶|座|根|底))(?=[\u3400-\u9fff]{2})"
)
_GOT_THERE = re.compile(r"^(?:已经?|都|被[^，,]{0,8}[着]?|由[^，,]{0,8}[着]?|随[^，,]{0,4}|照[^，,]{0,4})*(?:退|撤|站|立|守|上|爬|带|躲)(?:在|到|上|回)*")
_HERE = "上下里内外中边前后旁侧处头面口沿高低 "
# 潮头冲走祭器后，他把左手按在湿沙上: what the deed itself says of when it is.
_ONCE_DONE = re.compile(r"([^，,；;。]{2,16}?)(?:以后|之后|过后|后)")
# What a scene says of itself besides its results, and what the question calls it.
SAYS = {"choice": "他做的", "want": "他要的", "obstacle": "拦着的", "cost": "代价", "by": "凭什么办成", "tells": "读者弄明白的"}
_SENTENCE, _CLAUSE, _SEVERAL = re.compile(r"[；;。\n]"), re.compile(r"[，,]"), re.compile(r"[、，,；;和与及]")
# 确认潮头按午时初刻到，并当众把私潮认在自己身上 are two things to want, one on each side of it.
_ALSO, _AND = re.compile(r"[，,](?=(?:并且?|再|然后|接着|随后|最后|还要|又要)[^，,]{3})"), re.compile(r"^(?:并且?|再|然后|接着|随后|最后)")
# So much of a clause in what he does afterwards is that deed told beforehand.
TOLD_BEFOREHAND, SAME_WORDS = 0.5, 3
# The measure of a plan's outcome, 只冲走祭器, taken for that of the thing; 那只铜炉 is one censer.
_SMALL = re.compile(r"(?<![一二两三四五六七八九十几数每这那哪半])只[^有见听看剩能]|仅[^有见听看剩能]|不过(?!去|来)|没什么|并不|不[高大重急]|轻轻|微微")
_WORN = re.compile(
    r"排山倒海|惊涛骇浪|铺天盖地|雷霆万钧|万马奔腾|千军万马|天崩地裂|震耳欲聋|势不可[挡当]|摧枯拉朽|遮天蔽日|[巨猛怪][兽龙蟒]|咆哮|怒吼|吞噬|吞没"
)
# How high, how far, how long, how many of them: 三条腿 of a table or 两页 of a book are nobody's figure.
_MEASURED = re.compile(r"[一二三四五六七八九十百千两\d]+(?:丈|尺|里|刻|个?时辰|户|口人|条人?命)|[十百千万][一二三四五六七八九十百千]*余?人")
# 快得像有人伸手一把扯走案上铺布: a likeness in the plan stands in the prose word for word, and makes the flood a tablecloth.
_LIKENESS = re.compile(r"好?像|如同|仿佛|犹如|宛如|好比|好似|似的|一般[^人是都]")
_ADVERB = re.compile(r"^[^，,；;。]{1,12}似的地?")
# Who has been sent away from there: 民夫百姓不到一刻退尽，六十二户上高墩.  潮水退下 is not, and nor is 撤回呈文.
_PEOPLE = r"(?:[人民夫众户兵丁匠客]|百姓|老少|村|镇)"
_SENT_AWAY = re.compile(rf"{_PEOPLE}[^；;。]{{0,16}}(?:撤|退[尽走开到上完光避让]|疏散|躲|避开|逃|搬[走开到]|让开|散[开尽]|[上到]高)|(?:撤|疏散|搬走|清空|腾空)[^；;。]{{0,8}}{_PEOPLE}")
_AS_BEFORE = re.compile(r"还在(?:原|老|那)|仍在|照旧|原样|原封|完好|好好的|纹丝|没有?[动倒湿坏翻]|未[动倒湿坏翻]")
_UNTIL = re.compile(r"(?:至|到|—+|–|-|~)\s*(?P<end>[^至到—–~-]+)$")
_TEXT = {"type": "string"}
ARRIVAL_SCHEMA = object_schema({"arrival": object_schema({
    "kind": {"type": "string", "enum": [BY_ITSELF, BY_HANDS, NOT_HERE]},
    "sorts": {"type": "array", "items": object_schema({"no": {"type": "integer"}, "kind": {"type": "string", "enum": list(KINDS)}}, ["no", "kind"])},
    "when": _TEXT, "over": _TEXT, "reaches": _TEXT,
    "stands": {"type": "array", "items": object_schema({"who": _TEXT, "where": _TEXT, "reach": {"type": "string", "enum": [SAFE, IN_REACH]}}, ["who", "where", "reach"])},
    "does": _TEXT, **{key: _TEXT for key in STEPS},
}, ["kind"])}, ["arrival"])
REACH_SCHEMA = object_schema({
    "places": {"type": "array", "items": object_schema({"n": {"type": "integer"}, "reach": {"type": "string", "enum": [IN_REACH, SAFE]}}, ["n", "reach"])},
    "stayed": {"type": "string", "enum": [LOST, SHAKEN, UNHURT]}, "watched": {"type": "string", "enum": [WITH_HIM, LEFT_THERE, NO_SUCH_THING]},
    "things": {"type": "array", "items": object_schema({"n": {"type": "integer"}, "after": {"type": "string", "enum": [HOLDS, CANNOT_BE]}}, ["n", "after"])},
}, ["places", "stayed", "watched", "things"])

ARRIVAL_SYSTEM = f"""你是长篇小说的场面设计。下面是一章的计划，正文还没有写。【等了很久的那一下】，读者从很早的一章起就在等，这一章里它来了。计划里它往往只占结果里的半句，写的人照着半句写，三两行就过去，读者白等一场。先把它怎样来的排出来，写的人再照着写。
先写 kind，它是怎样来的：
- {BY_ITSELF}：在场的人只能看着它来、躲开它，或者接住它；
- {BY_HANDS}：审、谈、比、行礼，要人一句一句、一手一手做出来；
- {NOT_HERE}：只有人提到它。
不是“{BY_ITSELF}”，别的都留空。是，接着写：
- sorts：把【这一场里的事】一条一条分到三段里，每条都写，no 是它的编号，kind 是哪一段：“{BEFORE}”，它到跟前以前就有的、已经办成的；“{WITH_IT}”，它到的那一下带来的；“{AFTER}”，它已经过去了，人接着做的、接着受的；
- when：它到跟前是什么时候，照计划里写的；over：它过去了，人又走得动了，是什么时候。各用十来个字；
- reaches：它来得最凶的时候到哪里：场上哪几处整个在它底下，哪几处它上不去。人刚从【刚撤空的地方】撤走，就是因为那里整个在它底下，高得过站着的人，没撤走的就没命了；
- stands：它到的时候，【在场的人】一个一个在哪里。它到以前，人一个不留，都离开了原先站的地方，退到 reaches 里它上不去的那几处，我们跟着看的那个人也一样，不逞强；被看住的、押着的，由看着他的人一起带走。where 先写他退到了哪一处，再写从那里看得见什么，reach 写“{SAFE}”。只有【这一场里的事】写明它伤着了谁、困住了谁，那个人 reach 才写“{IN_REACH}”，where 写它来了他身上怎样；
- does：我们跟着看的那个人，在他退到的那一处做的那一件，是他自己挑的：看哪里，守什么，护什么；他盯着、守着的那样东西这时候在哪里、是谁带过来的，也写明。他心里一直放不下的那件事，落在这个动作里，不说破；
- far：头一个动静。它还远，先听见或者先看见的是什么，谁先觉出来；
- near：它近了。场上哪一样先变了样，挑这一场里有的；
- here：它到跟前的那一下。有多大，来得多快：拿场上最高最大的那一样去比，拿人的身量和脚步去比，不写数目；
- strikes：它头一个碰上的是什么，那一下听见什么，人身上觉得什么；
- takes：它带走了、毁掉了、改了样子的是哪几样，怎样没的。先写最沉最大的那一样，平时几个人才动得了的；再写前文里有分量的那一样；
- left：过去以后，眼前剩下什么：在它底下待过的，没有一样还照原样，先前带走的才留得住；谁头一个动。【这一场里的事】有“{AFTER}”的，那些事另有一场写，这里不先做。
far 到 left 一项接一项往前走，每项 10 到 60 字，只写看得见、听得见、碰得到的事，不打比方；前一项写过的东西，后一项不再写。
守住：计划写好的结果不改，写了没有伤人就没有人受伤。可是不要把它写小：“只坏了什么”是事后点出来的，它来得越重，前面担的那些心才越值得。资料里没有的人、东西、数目不要添；后面的章才揭开的事，碰都不碰。
只输出严格 JSON：{{"arrival":{{"kind":"","sorts":[{{"no":1,"kind":""}}],"when":"","over":"","reaches":"","stands":[{{"who":"","where":"","reach":""}}],"does":"","far":"","near":"","here":"","strikes":"","takes":"","left":""}}}}"""

REACH_SYSTEM = f"""小说里有一件自己会来的事，它到跟前的几步已经写好。程序把另外几句摆在旁边，请你照着那几步写出来的字判断，不替它圆：
- places：一处一处看，它来的时候，站在那里的人它够得着够不着。它没过、翻过、漫上、卷过的正是那一处，或者那一处的一头、一级、一角，写“{IN_REACH}”；隔得远，或者高过它到的地方，写“{SAFE}”；
- stayed：【刚撤空的地方】要是还站着人，照这几步写的，他们会怎样：从“{LOST}”“{SHAKEN}”“{UNHURT}”里选一个。输入里没有【刚撤空的地方】，写“{LOST}”；
- watched：【他这时候】写了他盯着、守着一样东西的，它来的时候那样东西在哪里：从“{WITH_HIM}”“{LEFT_THERE}”“{NO_SUCH_THING}”里选一个。摆在它没过的地方，他退开了还在远处盯着的，是“{LEFT_THERE}”；有人先搬到他跟前的，是“{WITH_HIM}”；
- things：【它过去以后】一句一句看，它刚从那里过去，这一句还说得通吗：写“{HOLDS}”或者“{CANNOT_BE}”。输入里没有，留空。
只输出严格 JSON：{{"places":[{{"n":1,"reach":""}}],"stayed":"","watched":"","things":[{{"n":1,"after":""}}]}}"""


def _line(value: Any) -> str:
    return str(value or "").strip().strip("“”").rstrip("。；; ")


def _reach(value: Any) -> str:
    """够得着 is 它够得着, whatever the list to choose from says."""
    text = str(value or "")
    return SAFE if "够不" in text else IN_REACH if "够得" in text else ""


def results_of(outcome: str) -> list[str]:
    """What a scene comes to, thing by thing."""
    things = [part.strip(" ，,") for part in _SENTENCE.split(outcome) if part.strip(" ，,")]
    return things if len(things) != 1 else [part.strip() for part in _CLAUSE.split(things[0]) if part.strip()]


def _in_common(line: str, words: set[str]) -> float:
    own = _chinese_bigrams(line)
    return len(own & words) / len(own) if own else 0.0


def _matters(scene: dict[str, str], results: list[str]) -> list[tuple[str, str]]:
    """What happens in a scene, one matter to a line: its results, what the lead does, and whatever else is said of it."""
    more = [
        (key, part.strip()) for key in list(SAYS)[1:] for whole in _SENTENCE.split(scene[key]) for part in (_ALSO.split(whole) if key == "want" else [whole]) if part.strip()
    ]
    return [*(("outcome", line) for line in results), ("choice", scene["choice"]), *more]


def _sorted(given: Any, count: int) -> dict[int, str]:
    """The kind of each line by its place; a line the answer passes over has none."""
    kinds = {}
    for item in given if isinstance(given, list) else []:
        number, kind = (str(item.get("no", "")).strip(), _line(item.get("kind"))) if isinstance(item, dict) else ("", "")
        if number.isdigit() and 1 <= int(number) <= count and kind in KINDS:
            kinds[int(number) - 1] = kind
    return kinds


def _afterwards(kinds: dict[int, str], results: list[str], comes: int, deed: str) -> dict[int, str]:
    """The kinds, with a deed that says itself that it is done when the thing has passed; what comes of it is then done with it.

    潮头冲走祭器后，他把左手按在湿沙上，认了 was sorted to the coming, and the flood and what he owns up to had one scene again.
    """
    words = _chinese_bigrams(results[comes])
    if not any(words & _chinese_bigrams(found) for found in _ONCE_DONE.findall(deed)):
        return kinds
    kinds = {**kinds, len(results): AFTER}
    if AFTER not in [kinds.get(place) for place in range(len(results))]:
        kinds.update({place: AFTER for place in range(comes + 1, len(results))})
    return kinds


def _behind_it(kinds: dict[int, str], matters: list[tuple[str, str]], count: int, date: str) -> dict[int, str]:
    """The kinds, with what is told of an earlier day before the coming, and what stands in his way where he does something.

    With the flood in the air a chapter had to tell what had become of 八月十三 and 八月十四; and 差役围在祭台边 was in the way of a man on the slope,
    who only has to speak up when the water has gone.
    """
    days, deed = parse_story_dates(date), kinds.get(count)
    kinds = {**kinds}
    for at, (key, text) in enumerate(matters[count + 1:], start=count + 1):
        told = parse_story_dates(text) if key != "obstacle" else []
        if days and told and all((gap := gap_days(day, days[0])) is not None and gap > 0 for day in told):
            kinds[at] = BEFORE
        elif key == "obstacle" and deed and deed != WITH_IT and kinds.get(at) == WITH_IT:
            kinds[at] = deed
    return kinds


def _not_yet(scene: dict[str, str], deed: str, hours: list[str]) -> dict[str, str]:
    """A scene before the coming without what is told only then, and what the lead does when it has passed: 当众认私潮 was the price
    of the one and the deed of the other, and 大潮午时初刻到，与所报相合 stood in a scene that ends before it.
    """
    words = _chinese_bigrams("，".join(part for part in _CLAUSE.split(deed) if not _ONCE_DONE.search(part)))
    come = [re.compile(rf"^[^报说推算写该会要]*{hour}(?:就|便|已经|果然|真)?[到来]") for hour in hours]

    def early(part: str) -> bool:
        return any(sign.search(part) for sign in come) or (
            len(_chinese_bigrams(part) & words) >= SAME_WORDS and _in_common(part, words) >= TOLD_BEFOREHAND
        )

    kept = {key: "；".join(part.strip() for part in _SENTENCE.split(scene[key]) if part.strip() and not early(part)) for key in ("cost", "tells")}
    return {**scene, **{key: text for key, text in kept.items() if text or key == "tells"}}


def _moment(text: str, instead: str) -> str:
    """A time of day in a few words."""
    first = text if len(text) <= MOMENT_CHARS else re.split(r"[，,；;。]", text)[0].strip()
    return first if 0 < len(first) <= MOMENT_CHARS else instead


def _same_day(one: str, other: str) -> bool:
    left, right = parse_story_dates(one), parse_story_dates(other)
    return not left or not right or any(gap_days(first, second) == 0 for first in left for second in right)


def _and_more(scene: dict[str, str], more: dict[str, list[str]]) -> dict[str, str]:
    """The scene with some last lines to it."""
    joined = {key: "；".join(dict.fromkeys(part for part in [scene[key].strip("。；; "), *lines] if part)) for key, lines in more.items()}
    return {**scene, **joined}


def _apart(scenes: list[dict[str, str]], place: int, matters: list[tuple[str, str]], kinds: dict[int, str], row: dict[str, Any]) -> tuple[list[dict[str, str]], int]:
    """The scenes with the one at ``place`` as what is done before it comes, its coming, and what people do when it has passed;
    and the number of the coming.

    What follows the coming is a scene of its own only if the lead's deed is in it: 宋九认下私潮 is, 知府没作声 is the last line
    of the flood.  What goes before it without a deed of his, 民夫退尽, is the end of the scene before.
    Each line goes where it is sorted to, so that 差役站到他两边 is not paid once before the flood and once after it; and the hour
    it comes at goes with it: 浮箭指到午时初刻 was left in the scene before, and there the clock had struck already.
    """
    scene = scenes[place]
    count = sum(key == "outcome" for key, _text in matters)
    results = {kind: [text for at, (_key, text) in enumerate(matters[:count]) if kinds[at] == kind] for kind in KINDS}
    if kinds[count] != AFTER or not results[AFTER]:
        results[WITH_IT], results[AFTER] = [text for at, (_key, text) in enumerate(matters[:count]) if kinds[at] != BEFORE], []
    if not results[BEFORE] and not results[AFTER]:
        return scenes, place + 1
    deed, rest = kinds[count] if results[kinds[count]] else WITH_IT, BEFORE if results[BEFORE] else AFTER
    when = _moment(row["when"], scene["when"])
    hours = [time.text for time, _start, _end in clock_times(when) if time.exact]
    says: dict[str, dict[str, list[str]]] = {kind: {key: [] for key in list(SAYS)[1:]} for kind in KINDS}
    follows = place > 0 and _same_day(scenes[place - 1]["when"], scene["when"])
    told: dict[str, list[str]] = {"by": [], "cost": [], "tells": []}
    for at, (key, text) in enumerate(matters[count + 1:], start=count + 1):
        kind = WITH_IT if key == "by" and any(hour in text for hour in hours) else kinds.get(at, rest)
        if kind == BEFORE and not results[BEFORE] and follows and key in told:
            told[key].append(text)
        else:
            says[kind if results[kind] else deed if key == "obstacle" else WITH_IT][key].append(text)
    parts = {
        kind: {**scene, "choice": scene["choice"] if kind == deed else "；".join(results[kind]), "outcome": "；".join(results[kind])} | {key: "；".join(lines) for key, lines in says[kind].items()}
        for kind in KINDS if results[kind]
    }
    parts[WITH_IT] |= {"when": when, "starts": row["who"], "size": ORDINARY} | ({} if deed == WITH_IT else {"choice": f"{row['who']}{row['does']}"})
    earlier = scenes[:place]
    if any(told.values()):
        earlier[-1] = _and_more(earlier[-1], told)
    if AFTER in parts:
        wants = _AND.sub("", parts[AFTER]["want"])
        parts[AFTER] |= {"when": _moment(row["over"], f"{when}以后"), "starts": "" if results[BEFORE] else scene["starts"], "want": wants}
    if BEFORE in parts:
        ends = _UNTIL.search(scene["when"])
        until = scene["when"][:ends.start()] if ends and ends.start() and ends["end"].strip() in when else scene["when"]
        for hour in hours:
            until = re.sub(f"{hour}(?:前后|左右|以后)?", f"{hour}以前", until)
        parts[BEFORE]["when"] = until
        if deed != BEFORE and follows:
            earlier[-1] = _and_more(earlier[-1], {"outcome": results[BEFORE], **{key: says[BEFORE][key] for key in ("by", "tells")}})
            del parts[BEFORE]
    done = scene["choice"] if deed == AFTER else ""
    earlier = [_not_yet(item, done, hours) if _same_day(item["when"], scene["when"]) else item for item in earlier]
    return [*earlier, *parts.values(), *scenes[place + 1:]], len(earlier) + 1 + list(parts).index(WITH_IT)


def _places(given: Any, names: dict[str, str], known: str) -> list[dict[str, str]]:
    """Who stands where when it comes, everybody once and by the name on his card; nobody the plan does not know."""
    places: dict[str, dict[str, str]] = {}
    for item in given if isinstance(given, list) else []:
        where = _line(item.get("where")) if isinstance(item, dict) else ""
        if not PLACE_CHARS[0] <= len(where) <= PLACE_CHARS[1]:
            continue
        for part in _SEVERAL.split(_line(item.get("who"))):
            if (who := person_meant(names, part.strip())) and (who in names.values() or who in known):
                places.setdefault(who, {"who": who, "where": where, "reach": _reach(item.get("reach")) or SAFE})
    return list(places.values())


def _out_of_reach(places: list[dict[str, str]], results: str) -> list[dict[str, str]]:
    """Whoever is still in its way goes where the others are, unless what comes of it is said to happen to him.

    Asked why six people stood at the altar with the flood 高过祭台, the model gave each of them a reason to stay, 为主持祭典, and
    wrote that it would come no further than their feet.  Allowed one of them, it left the lead there, with two broken fingers
    holding on to a step under twice his height of water, 要把午时初刻认在自己身上.
    """
    safe = next((item["where"] for item in places if item["reach"] == SAFE), OUT_OF_REACH)
    return [{**item, "where": safe, "reach": SAFE} if item["reach"] == IN_REACH and item["who"] not in results else item for item in places]


def _without(text: str, unwanted: Callable[[str], Any]) -> str:
    """A line without some of its clauses, as far as something is left of it."""
    kept = "，".join(clause for part in _CLAUSE.split(text) if (clause := part.strip()) and not unwanted(clause))
    return kept if len(kept) >= STEP_CHARS[0] else text


def _plain(text: str) -> str:
    """A step without its likenesses."""
    kept = _without("，".join(_ADVERB.sub("", part.strip()) for part in _CLAUSE.split(text)), _LIKENESS.search)
    return text if _LIKENESS.search(kept) else kept


def _just_emptied(scenes: list[dict[str, str]], numbers: list[int], coming: str) -> tuple[str, int, str]:
    """The place people have just been sent away from, in which scene and in what words of the plan; ``coming`` is no such line."""
    for number in reversed(numbers):
        scene = scenes[number - 1]
        for line in (*results_of(scene["outcome"]), scene["choice"]):
            if line != coming and _SENT_AWAY.search(line):
                return scene["place"], number, line
    return "", 0, ""


def _spot(where: str) -> str:
    """The place itself: 退到祭台后高坡，看得见石脚 is 祭台后高坡."""
    return _GOT_THERE.sub("", re.split(r"[，,；;。]", where)[0].strip()).strip()


def _ground(spot: str) -> str:
    """What he has under his feet, in two characters: 石阶 of 祭台高处石阶上; ``""`` where there are not so many."""
    ground = _AWAY.split(spot)[-1].rstrip(_HERE)[-2:]
    return ground if len(ground) == 2 else ""


def _still_there(spot: str, emptied: str) -> bool:
    """Whether that is a part of the place they have been sent away from."""
    shared = max(
        (spot[start:end] for start in range(len(spot)) for end in range(start + 2, len(spot) + 1) if spot[start:end] in emptied), key=len, default="",
    )
    return bool(shared) and not _AWAY.match(spot[spot.index(shared) + len(shared):])


async def _looked_over(project: dict[str, Any], row: dict[str, Any], emptied: str, completion: Completion) -> dict[str, Any]:
    """``{"reached": [where …], "stayed": …, "watched": …, "still": [clause …]}``: where it does get to after all, what would have
    become of whoever had stayed, where the thing is that he keeps his eyes on, and which things are said to be as they were though
    it has been over them.  When nobody answers there is only what the program sees.

    Of five people on the same steps the reader named two, and then four; so whoever has the same ground under his feet as one it
    gets at goes with him, and so does whoever stands on a part of what has just been cleared: 祭台台基它上不去, one plan said.
    """
    spots = list(dict.fromkeys(item["where"] for item in row["stands"] if item["reach"] == SAFE and item["where"] != OUT_OF_REACH))
    things = [part.strip() for part in re.split(r"[，,；;。]", row["left"]) if _AS_BEFORE.search(part)]
    steps = (("reaches", "它到哪里"), ("near", "近了"), ("here", "到跟前"), ("strikes", "头一个碰上的"), ("takes", "带走的"))
    user = "\n\n".join(part for part in (
        "【它来的几步】\n" + "\n".join(f"{name}：{row[key]}" for key, name in steps if row.get(key)),
        "【人站的地方】\n" + "\n".join(f"{number}. {spot}" for number, spot in enumerate(spots, start=1)) if spots else "",
        f"【刚撤空的地方】{emptied}" if emptied else "",
        f"【他这时候】{row['does']}",
        "【它过去以后】\n" + "\n".join(f"{number}. {thing}" for number, thing in enumerate(things, start=1)) if things else "",
    ) if part)
    there = [spot for spot in spots if emptied and _still_there(_spot(spot), emptied)]
    seen: dict[str, Any] = {}

    def looked(reached: list[str]) -> list[str]:
        grounds = {_ground(_spot(spot)) for spot in reached} - {""}
        return [spot for spot in spots if spot in reached or _ground(_spot(spot)) in grounds]

    def validate(result: dict[str, Any]) -> None:
        places, after = (
            {item.get("n"): str(item.get(key, "")) for item in result.get(name) or [] if isinstance(item, dict)} for name, key in (("places", "reach"), ("things", "after"))
        )
        if missing := [str(number) for number in range(1, len(spots) + 1) if not _reach(places.get(number))]:
            raise ValueError(f"places 里第 {'、'.join(missing)} 处没有答")
        seen.update({
            "reached": looked([*there, *(spot for number, spot in enumerate(spots, start=1) if _reach(places[number]) == IN_REACH)]),
            "stayed": result.get("stayed") if emptied and result.get("stayed") in (SHAKEN, UNHURT) else LOST,
            "watched": result.get("watched"), "still": [thing for number, thing in enumerate(things, start=1) if CANNOT_BE in after.get(number, "")],
        })

    try:
        await completion(
            project.get("settings", {}), [{"role": "system", "content": REACH_SYSTEM}, {"role": "user", "content": user}],
            temperature=0.1, max_tokens=500, timeout_seconds=120, workload="planning", schema=REACH_SCHEMA, validate=validate, think=CHECK,
        )
    except Exception:  # noqa: BLE001 - then it is as it was written, but for what needs no reader
        return seen or {"reached": looked(there)}
    return seen


def _overlooked(row: dict[str, Any], seen: dict[str, Any], results: str, emptied: str) -> list[str]:
    """What is wrong with the coming as somebody else reads it, in words for whoever wrote it."""
    faults = []
    there = {spot: [item["who"] for item in row["stands"] if item["where"] == spot and item["who"] not in results] for spot in seen.get("reached") or []}
    if spots := "；".join(f"“{spot}”（{'、'.join(who)}）" for spot, who in there.items() if who):
        faults.append(f"照这几步写的，它还够得着这几处：{spots}。换到它上不去的地方，离得远的或者高出去的，刚撤空的那块地方哪一角都不算；does 和 near 到 left 也照他们在那里写")
    if seen.get("stayed", LOST) != LOST:
        faults.append(f"照这几步写的，没有撤走的人只是{seen['stayed']}，这一场就白撤了：{emptied}整个在它底下，高得过站着的人。reaches、here、strikes、takes 照这个写")
    if seen.get("watched") == LEFT_THERE:
        faults.append(f"{row['who']}盯着、守着的那样东西还留在它底下的地方，隔这么远也看不清：写明先前由谁搬到了他跟前，或者他改看、改守手边就有的一样。does 照这个写")
    return [*faults, *(f"left 里的“{thing}”说不通，它刚从那上面过去：写它成了什么样，或者先前由谁带走了" for thing in seen.get("still") or [])]


def _left_wrong(seen: dict[str, Any]) -> int:
    return len(seen.get("reached") or []) + len(seen.get("still") or []) + (seen.get("stayed", LOST) != LOST) + (seen.get("watched") == LEFT_THERE)


def _mended(row: dict[str, Any], seen: dict[str, Any], results: str) -> dict[str, Any]:
    """The coming with what is still wrong put right by hand: whoever it gets at stands with the others, and nothing is as it was."""
    reached = seen.get("reached") or []
    moved = {item["who"]: item["where"] for item in row["stands"] if item["where"] in reached and item["who"] not in results}
    places = _out_of_reach([{**item, "reach": IN_REACH} if item["who"] in moved else item for item in row["stands"]], results)
    does, still = row["does"], seen.get("still") or []
    if row["who"] in moved:
        # 左手按住摊在石阶上的私记: he is not on the steps any more.
        spot = _ground(_spot(moved[row["who"]]))
        does = _without(does, lambda clause: spot in clause)
        does = "望着它来的那一头" if spot in does else does
    return {**row, "stands": places, "does": does, "left": _without(row["left"], lambda clause: any(thing in clause for thing in still))}


def _blemishes(row: dict[str, Any], results: str) -> list[str]:
    """What is asked for once more and then left as it is."""
    faults = []
    if small := next((found for key in ("here", "strikes", "takes") if (found := _SMALL.search(row[key]))), None):
        faults.append(f"“{small.string[max(0, small.start() - 6):small.end() + 6]}”是在说它来得轻：写它到跟前是什么阵势")
    coming = "，".join(row[key] for key in STEPS)
    if worn := _WORN.search(coming):
        faults.append(f"“{worn[0]}”写哪一回都行：换成这一场里看得见的")
    if likeness := _LIKENESS.search(coming):
        faults.append(f"“{coming[likeness.start():likeness.end() + 8]}”是个比方：这里只写事情本身，它多高、多快，拿场上的东西去量")
    if near := [item["who"] for item in row["stands"] if item["reach"] == IN_REACH and item["who"] not in results]:
        faults.append(f"{'、'.join(near)}还在它够得着的地方，计划里没有写它伤着他：先退到它够不着的地方；does 和 near 到 left 也照他在那里写")
    for one, other in zip(STEPS, STEPS[1:]):
        if _in_common(row[other], _chinese_bigrams(row[one])) > SAME_AGAIN:
            faults.append(f"{other} 把 {one} 又写了一遍：从那里接着往下走")
    return faults


async def settle_arrival(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> dict[str, Any]:
    """The plan with ``arrival``, ``{"scene", "since", "date", "event", "who", "reaches", "does", "stands", "far" … "left"}``, and a
    scene for it.

    ``{}`` where no day comes that the reader has waited for, and where it is people who bring it about.
    """
    day, scenes = awaited(project, index, {**plan, "arrival": {}}, loosely=True), normalize_scenes(plan.get("scenes"))
    if not day:
        return {**plan, "arrival": {}}
    names, scene = card_names(project), scenes[day["scene"] - 1]
    results, pov = results_of(scene["outcome"]), seen_by(project, plan, names)
    that_day = [number for number in falls_on(project, index, scenes, day["date"]) if number <= day["scene"]]
    # 韩敬斋 stands at the altar in the scene before and is in no line of this one: where has he gone?
    staged = "\n".join(scene_beat({**scenes[number - 1], "tells": ""}) for number in that_day)
    present = [
        name for card in project.get("characters") or [] if isinstance(card, dict) and names_of(card)
        and (name := names_of(card)[0]) != pov and named_in(card, staged)
    ]
    matters = _matters(scene, results)
    words = _chinese_bigrams("，".join((day["date"], day["event"], day["deed"])))
    comes = max(range(len(results)), key=lambda place: (len(words & _chinese_bigrams(results[place])), place))
    emptied, left_in, sent_away = _just_emptied(scenes, that_day, results[comes])
    listed = "\n".join(f"第 {number} 场：{scene_beat(item)}" for number, item in enumerate(scenes, start=1))
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    user = "\n\n".join(part for part in (
        author_block(project, author, 3000, 600, number=index + 1), render_settled(project, listed, index),
        f"【第{index + 1}章的合同】\n{render_contract({**project['chapters'][index], 'plan': plan})}", f"【这一章的场次】\n{listed}",
        f"【我们跟着谁看】{pov}\n{render_people(project, pov, index + 1, CARD_CHARS, secrets=True)}" if pov else "",
        f"【等了很久的那一下】{day['date']}，{day['event']}" + (f"：{day['deed']}" if day["deed"] else "")
        + f"\n读者从第 {day['since']} 章起就在等，它在第 {day['scene']} 场。",
        f"【刚撤空的地方】{emptied}。第 {left_in} 场：{sent_away}" if emptied else "",
        "【这一场里的事】\n" + "\n".join(f"{number}. {SAYS[key] + '：' if key in SAYS else ''}{line}" for number, (key, line) in enumerate(matters, start=1)),
        f"【在场的人】{'、'.join([pov, *present])}；场次里写到的别的人也算",
    ) if part)
    unknown = [
        line for card in project.get("characters") or [] if isinstance(card, dict) and pov in names_of(card)[:1] for line in kept_past(card, index + 1)
    ]
    held: dict[str, Any] = {}
    written: dict[str, Any] = {}
    asked_again: list[int] = []

    def validate(result: dict[str, Any]) -> None:
        given = result.get("arrival") if isinstance(result.get("arrival"), dict) else {}
        if given.get("kind") != BY_ITSELF:
            held.clear()
            return
        kinds = _behind_it(_afterwards(_sorted(given.get("sorts"), len(matters)), results, comes, scene["choice"]), matters, len(results), day["date"])
        row = {key: _line(given.get(key)) for key in ("when", "over", "reaches", "does", *STEPS)}
        row["does"] = re.sub(r"^[他她][，,]?", "", row["does"].removeprefix(pov))
        row["stands"] = _places(given.get("stands"), names, user)
        faults = []
        if left_out := [str(place + 1) for place in range(len(results) + 1) if place not in kinds]:
            faults.append(f"sorts 里没有第 {'、'.join(left_out)} 条：写它是“{BEFORE}”“{WITH_IT}”还是“{AFTER}”")
        elif kinds[comes] != WITH_IT:
            faults.append(f"第 {comes + 1} 条“{results[comes][:24]}”写的就是它到了，是“{WITH_IT}”")
        if short := [key for key in STEPS if not STEP_CHARS[0] <= len(row[key]) <= STEP_CHARS[1]]:
            faults.append(f"{'、'.join(short)} 没有写，或者长短不合")
        if not DEED_CHARS[0] <= len(row["does"]) <= DEED_CHARS[1]:
            faults.append(f"does 没有写，或者长短不合：写{pov}这时候做的那一件")
        missing = [name for name in [*([pov] if pov else []), *present] if name not in {item["who"] for item in row["stands"]}]
        if missing and not asked_again:
            faults.append(f"stands 里没有{'、'.join(missing)}：写它到的时候人在哪里")
        if not asked_again and not REACHES_CHARS[0] <= len(row["reaches"]) <= REACHES_CHARS[1]:
            faults.append("reaches 没有写，或者长短不合：哪几处整个在它底下，哪几处它上不去")
        said = "，".join([row["reaches"], row["does"], *(row[key] for key in STEPS)])
        if figure := next((found for found in _MEASURED.findall(said) if found not in user), ""):
            faults.append(f"“{figure}”资料里没有，数目不要自己添：拿场上的东西和人去比")
        if early := gives_away(said, unknown):
            faults.append(f"{pov}还不知道“{early}”，后面的章才揭开，这里碰都不碰")
        blemishes = _blemishes(row, scene["outcome"]) if not faults else []
        if not faults:
            places = _out_of_reach([*row["stands"], *({"who": name, "where": OUT_OF_REACH, "reach": SAFE} for name in missing)], scene["outcome"])
            held.clear()
            held.update({**row, **{key: _plain(row[key]) for key in ("reaches", *STEPS)}, "stands": places, "sorts": kinds, "who": pov})
            written.update(result)
        if faults or blemishes and not asked_again:
            asked_again.append(1)
            raise ValueError("；".join([*faults, *blemishes][:5]))

    async def ask(messages: list[dict[str, str]]) -> None:
        try:
            await completion(
                project.get("settings", {}), messages,
                temperature=0.6, max_tokens=1600, timeout_seconds=240, workload="planning", schema=ARRIVAL_SCHEMA, validate=validate, think=PLAN,
            )
        except Exception:  # noqa: BLE001 - what was good enough is kept; without it the scene is written as planned
            pass

    messages = [{"role": "system", "content": ARRIVAL_SYSTEM}, {"role": "user", "content": user}]
    await ask(messages)
    if not held:
        return {**plan, "arrival": {}}
    row = {**held}
    seen = await _looked_over(project, row, emptied, completion)
    if faults := _overlooked(row, seen, scene["outcome"], emptied):
        asked_again.append(1)
        await ask([
            *messages, {"role": "assistant", "content": json.dumps(written, ensure_ascii=False)},
            {"role": "user", "content": "另一个人照你写的这几步核对过，有几处不对：\n" + "\n".join(f"- {fault}" for fault in faults[:5]) + "\n改这几处，跟着它变的也一起改，别的照旧，整份重新写出来，格式不变。"},
        ])
        if held and held != row:
            again = await _looked_over(project, held, emptied, completion)
            if _left_wrong(again) <= _left_wrong(seen):
                row, seen = {**held}, again
        row = _mended(row, seen, scene["outcome"])
    apart, comes_in = _apart(scenes, day["scene"] - 1, matters, row.pop("sorts"), row)
    if len(apart) > MAX_SCENES + 2:
        apart, comes_in = scenes, day["scene"]
    return {
        **plan, "scenes": apart, "scene_beats": list(map(scene_beat, apart)),
        "arrival": {"scene": comes_in, "since": day["since"], "date": day["date"], "event": day["event"], **row},
    }


def _settled(plan: dict[str, Any]) -> dict[str, Any]:
    row = plan.get("arrival") if isinstance(plan.get("arrival"), dict) else {}
    return row if row.get("scene") and all(row.get(key) for key in STEPS) else {}


def _in_their_places(row: dict[str, Any]) -> str:
    return "；".join(f"{item['who']}，{item['where']}" for item in row.get("stands") or [])


def arrival_note(day: dict[str, Any], plan: dict[str, Any], number: int) -> str:
    """For the writer of the scene in which it comes, of the one before it and the one after; ``day`` is what ``awaited`` says of the chapter."""
    row, places = _settled(plan), ""
    if not row:
        return awaited_note(day, number)
    places = _in_their_places(row)
    if number == row["scene"] - 1:
        return f"下一场{row['date']}的那一下才到跟前，这一场它还没有到。末了把人安顿好，各人已经在：{places}。"
    if number == row["scene"] + 1:
        return (
            f"上一场{row['date']}的那一下已经过去。带走的：{row['takes']}；眼前：{row['left']}。从这以后写起，不再写它来；"
            "它没了的、坏了的、挪了地方的，这一场里也是那样，人也是从退开的地方过来的。"
        )
    if number != row["scene"]:
        return ""
    return (
        f"读者从第 {row['since']} 章起就在等{row['date']}（{row['event']}），这一场它来了。这一场只写它：前面争的、劝的都已经办完，不再拿出来说。给它留够地方，照这个次序写：\n"
        f"- 它到的时候各人在哪里：{places}；\n"
        + (f"- 它最凶的时候到哪里：{row['reaches']}；\n" if row.get("reaches") else "")
        + f"- 头一个动静：{row['far']}；\n- 近了：{row['near']}；\n- 到跟前：{row['here']}。写足它有多大、来得多快，不用数目；\n"
        f"- 头一个碰上的：{row['strikes']}；\n- 带走的：{row['takes']}；\n"
        f"- {row['who']}这时候：{row['does']}。只写看得见的，旁白不解释他心里怎么想；\n- 过去以后：{row['left']}。\n"
        "这里写的是意思，话和动作由你来写，不照抄，也不必一条一段。眼睛跟着它走，手边的小东西点到一回就够，不一再回去写。计划里写的“只坏了什么、没伤着谁”是事后点出来的结果，不是说它来得轻："
        "它来得越重，前面担的那些才越值得。"
    )
