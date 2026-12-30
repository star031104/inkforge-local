"""Whoever stands in the way comes back with something harder before he gives way.

An editor who only says how a chapter reads was asked after each of twenty-one
chapters, and after nineteen of them it said the same: whoever had stopped the
lead let him pass after one answer.  The writer is told in every main scene that
he has to be stopped once more, and the planner that nobody lets go without a
reason; but a scene of the plan has room for one obstacle, one choice and one
outcome.  韩敬斋 wants the plate, 裴让之 opens the register, 韩敬斋 goes: that is
what the page then says, in as many steps.

So the exchange is worked out before it is written, for the one scene in which
somebody has most in his way.  Asked for five to seven moves, the model dealt the
plan out move by move, and the plate on the gate post still settled everything
the moment it was shown.  So the moves have their places: what decides the scene
comes fourth, and the fifth is that the other one does not accept it.  Written
that way chapter after chapter every quarrel takes the same course, so there are
four of them, and a chapter gets the one that was not used for longest.

With more said on the page more slipped out, too: the lead read his own hour of
the tide to the man who may arrest him for it.  What nobody may say, and before
whom, is settled first, one thing of every kind: left to choose, the model gave
its three places to the secret everybody knows of and forgot what he does behind
their backs.  One thing to a line, or the listener judges the harmless half; and
only what the one through whose eyes we look can know, or the writer learns here
who the culprit is, five chapters early.  Afterwards somebody who does not know
listens to each of his moves and says whether he could tell, and what the other
one has known all along is taken off the list: the woman who had checked his
measuring three times was not to hear that he measures.  Asked again
because of that, the model may change its moves and not its list: the first time
it found its way out of the complaint by keeping other secrets.  The outcome
stays what the plan says.

Where both sides say their best before somebody who has to decide, the planner lists
the arguments, and for a long time that passed for an order: such a scene got no moves.
So the day the whole book ran towards was won in a page.  韩敬斋 spoke of the silver, the
incense burned down by half, the prefect had the gong struck; that the lead could not
make his own reckoning come out even, the hardest thing there was to say against him,
nobody said.  It has a course of its own now, in which the arguments fall one to a move.

Six moves leave no room for whoever is neither the one we follow nor the one in his way, and
sometimes the chapter turns on just him: 裴让之 lays the stub with the name on the gate post, and
韩敬斋 takes back his word.  In the exchange nobody laid anything down, and he gave in to nothing.
So that deed is looked up in the plan, and the fourth move is his.  What it makes the other one do is no part of it: the day he
gave in with the fourth move, 改口叫停，认数, he asked with the fifth who would answer for the silver, and there was nothing left
to ask for.  He gives in once, when the last move is over, and that stands in ``yields``.

Where the same two have met in the scene before, the exchange goes on from what
came of it: given all scenes and told to begin with what stands in the way, the
model began with the question she had asked a page earlier, and he showed her
the same line of the same book.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK, PLAN
from app.llm.together import all_answers
from app.planning.amounts import figures
from app.planning.confided import LENGTHS, confided_in, course_of, in_the_way, others_there, passed_on
from app.planning.found_out import found_in, found_line
from app.planning.granted import granted_before
from app.planning.opening import author_block
from app.planning.penalty import comes_due, costs_of, struck_in, undergone
from app.planning.price import main_scene, only_written_down
from app.planning.scenes import PASSING, normalize_scenes, scene_beat, staged_text
from app.planning.underway import own_steps, underway_note
from app.story.authority_text import render_settled
from app.story.cast import card_names, in_full, person_meant, named_in, names_of
from app.story.chapter_contract import render_contract, unsaid_lines
from app.story.clauses import clauses, pairs
from app.story.clock import clock_times
from app.story.debate import VOICED, chapter_debate, render_debate
from app.story.epistemics import gives_away, kept_past, lines_about
from app.story.evidence import verify_quote
from app.story.gap_slips import gap_slips, gaps_note
from app.story.lead_names import lead_of, seen_by
from app.story.matters import chapter_day
from app.story.memory import nearness
from app.story.obstacles import by_somebody
from app.story.scales import render_scales
from app.story.time_words import MODERN

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

Unsaid = dict[str, str]
# He stops him, comes back, and does not accept what should settle it; the other three are the answers.
MOVES = 6
DOES_CHARS, WITH_CHARS, YIELDS_CHARS = (6, 90), 60, (8, 120)
# The four things somebody keeps to himself, one of each at most.
UNSAID_KINDS = ("身份来历", "背着人做的事", "手里的东西", "心里的数")
UNSAID_CHARS = (4, 90)
OF_A_KIND = 2
# So much of one move stands in another of the same man: he says it once more.
SAME = 0.6
# So much of it stands in a scene before this one: the reader has just watched it.
SEEN = 0.5
# So much of a secret stands in something both of them were there for: it is none.
TOLD = 0.35
# Of everything he has seen and heard, so many lines that are about it.
HEARD_LINES = 12
NOBODY = "没有人"
# How a quarrel can go, the odd moves his who stands in the way.  One of them for a chapter, or they all read alike.
BY_ANOTHER = "旁人插手"
# Somebody says at last what he has kept back: that scene has a course of its own (confided.py).
OUT_WITH_IT = "说破"
COURSES: dict[str, tuple[str, ...]] = {
    "亮得晚": (
        "拦的人拿计划里“受阻”写的那一样拦住他",
        "他用头一个办法应付，不管用",
        "拦的人加码：换一样凭的，把在场的别人、眼前的东西扯进来，或者不说话先动手",
        "他拿出真正管用的那一样，计划里的“结果”就是靠它来的",
        "拦的人看见了还是不认：说它管不到这里，问他凭什么拿得出来，或者开一个条件。这一手最难接",
        "他接住这一下：一句话、一个动作，当场丢掉计划里“代价”写的那一样，让在场的人看见他少了什么",
    ),
    "话被拿住": (
        "拦的人拿计划里“受阻”写的那一样拦住他，话说得客气，像是有得商量",
        "他照实回了一句，自己觉得已经够了",
        "拦的人拿住这句话里的一处反过来压他：照这么说，就是他自己认下了一件事",
        "他不再讲自己的理，拿对方刚说过的话、对方自己守的规矩问回去，计划里的“结果”就是从这里来的",
        "拦的人被自己的话架住，不肯当众认，改口开一个条件，当场就要。这一手最难接",
        "他当场付了这个条件，丢掉的就是计划里“代价”写的那一样，让在场的人看见",
    ),
    "先吃亏": (
        "拦的人不多说，先动手：把东西按住、把路堵上、把人隔开",
        "他没有拦住，眼看着头一样已经不在自己手里（计划里“代价”写的那一样，或者它的一半）",
        "拦的人当他服了，往下多要一步，或者转头去为难在场的另一个人",
        "他这时候才开口、伸手，为的是这多出来的一步：拿出真正管用的那一样，计划里的“结果”就是靠它来的",
        "拦的人没有料到，当众问他一句最难答的。这一手最难接",
        "他答了一半就停住，宁可已经丢了的那一样不要回来，也不把剩下的一半说完",
    ),
    BY_ANOTHER: (
        "拦的人拿计划里“受阻”写的那一样拦住他",
        "他用头一个办法应付，不管用",
        "拦的人加码：换一样凭的，或者不说话先动手",
        "在场的另一个人替他做了一件事、说了一句话，自己要担干系的，计划里的“结果”就是靠它来的",
        "拦的人转过脸去压这个帮他的人。这一手最难接",
        "他把事情揽回自己身上，丢掉计划里“代价”写的那一样，让这个人脱身",
    ),
}
# Both sides say their best before somebody who has to decide.  It takes no turns with the others: the scene is one, or it is none.
IN_PUBLIC = "当众争"
IN_PUBLIC_COURSE = (
    "拦的人里先开口的那个，拿“对手最强论点”里官面上最硬的一条拦住他：照规矩就能办的，当场叫人动手",
    "他不跟这一条争，把头一样凭据摆到做主的人眼前；做主的人没有松口",
    "拦的人换一条，专打他自己也说不圆的那一处（“主角软肋”）",
    "他当众认下这一处说不圆，不往回找补；转过来指一样眼下摆在那里、在场的人自己看得见听得见的东西，让他们自己去看",
    "拦的人说出真正怕的：照他说的办了，后果落在谁头上，谁来担。这一手最有道理，也最难接",
    "他先接住上一手问的那件事，答不圆的就认答不圆，不拿别的话岔开；不保证自己对，拿自己去担，丢掉的就是计划里“代价”写的那一样。这一手只写他，做主的人怎么定，写进 yields",
)
# Where a third one brings what everybody can see, it is his move and not a part of what the lead says.
TURNED_IN_PUBLIC = "在场的另一个人替他把计划里的“转折”做出来，自己要担干系的：在场的人自己看得见听得见，他不替它添话"
WHO_DECIDES = (
    "拦的人可以不止一个：blocks 把他们都写上，用顿号隔开，单数的手由他们分着来，一手一个人。做主的人就是“场合与裁决者”里定下来的那一个，"
    "没有另外的人裁决，就是拦的人里说话算数的那个。讲道理的手归管着这件事的人，听差跑腿的只动手、传话，不替上头讲道理。每一条“对手最强论点”都要有一手把它说出来，照那个人自己的立场说足，别的手不重复它；"
    "两边只用这里写着的理由。undone 写做主的人亲眼看见、亲耳听见的哪一样让他照计划里的“结果”定下来，不是被谁说服，yields 写这一样碰着他自己的哪一处；"
    "结果是没有松口的，写他凭什么还挡得住"
)
# What a third one does and the chapter turns on is this move; so much of it stands there.
TURN, TURNS = 4, 0.35
TURN_CHARS = 60
# 崔守拙听见他数到第四十一级 is somebody who is won over, not somebody who does it.
_TAKES_IN = re.compile(r"(?:这才|才|又|当场|当众|低头|抬头|远远|也|自己)*(?:听|看|望|瞧|见|摸[到着出]|发现|明白|认出|断定|知道|想[到起])")
# So many clauses make one thing that he does; with more of them it is two or three.
ONE_THING, _PARTS = 3, re.compile(r"[^，；。：]+")
# He destroys something, and what makes a man do that.
_BREAKS = re.compile(r"[撕砸摔烧剪]|扯[下破断开碎]|割[下破断开]|折断|掰断|捏碎")
_BY_FORCE = re.compile(r"[夺抢抽拽扯揪扑搜掰]|[伸动]手")
# He gives in there.  改口 alone may be another condition, and 说他自己认下 is what he wants of the other one.
_GIVES_IN = re.compile(r"改口[^，。；]{0,4}[认放准停]|认了?数|松了?口|服软|让步|不再拦|放行")
# 改口认了, 交了印, 点头: how the plan says of an outcome that somebody has given in.
_GAVE_WAY = re.compile(rf"{_GIVES_IN.pattern}|改口|答应|应下|点头|肯了|让开|交印|作罢|罢手")
# 银子断, 签正对自己, 证言待勘, 部文未到: four reasons at once are none, and the reader saw him refute them one by one and then say yes.
UNDONE_CHARS, UNDONE_THERE, REASONS = (4, 24), 0.6, 4
_NOT_SO = re.compile(r"(?:[不没未别休才逼要]|[叫让说令]他)[^，。；]{0,3}$")
_WORDS = re.compile(r"\W+")
# 他没有交, 还打算接着记: two things that somebody keeps back.
_AND_ALSO = re.compile(r"[；;]|，(?=还|又|也|另|并|且)")
_LISTED = re.compile(r"\s*[、，,/／|]\s*")
_CLAUSE_ENDS = re.compile(r"([，；。：])")
# 知府命先录判词的吩咐: what stands in the way there is 知府, and the clerk writes.
_AN_ORDER = re.compile(r"吩咐|之命|命令|差遣|手令|的意思")
_BY_ORDER = re.compile(r"(?:照着?|按着?|奉了?|遵|依|凭)[^，。；：、]{1,8}?(?:之命|的?(?:命|令|吩咐|话|意思|手令|差遣))")
# 今早仍去点香, 还打算接着量: no line of an earlier chapter can have told anybody of it.
_NOT_LONG_AGO = re.compile(r"今[早晨天日晚夜]|昨[天日晚夜]|明[早晨天日晚夜]|刚才|方才|仍|还[在要想打]|接着|打算")
# 不亮半牌, 把另纸往袖底掖: the move is that he does not say it.
_KEEPS_IT = re.compile(r"[不没别](?:说|提|报|讲|露|亮|认|答|念|应)|瞒|藏|掖|岔开|绕开|咽|按住")
_TEXT = {"type": "string"}
STANDOFF_SCHEMA = object_schema({"scenes": {"type": "array", "items": object_schema({
    "scene": {"type": "integer"}, "blocks": _TEXT,
    "unsaid": {"type": "array", "items": object_schema(
        {"kind": {"type": "string", "enum": list(UNSAID_KINDS)}, "who": _TEXT, "before": _TEXT, "what": _TEXT},
    )},
    "moves": {"type": "array", "items": object_schema({"who": _TEXT, "does": _TEXT, "with": _TEXT})},
    "undone": _TEXT,
    "yields": _TEXT,
})}}, ["scenes"])
TELLS, QUIET = "听得出", "听不出"
HEARD_SCHEMA = object_schema({"pairs": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "hears": _TEXT, "verdict": {"type": "string", "enum": [TELLS, QUIET]}}, ["n", "hears", "verdict"],
)}}, ["pairs"])
KNOWS, NEW_TO_HIM = "早就知道", "还不知道"
KNOWN_SCHEMA = object_schema({"items": {"type": "array", "items": object_schema(
    {"n": {"type": "integer"}, "from": _TEXT, "verdict": {"type": "string", "enum": [KNOWS, NEW_TO_HIM]}}, ["n", "from", "verdict"],
)}}, ["items"])

STANDOFF_SYSTEM = f"""你是长篇小说的场面设计。下面是一章的计划，正文还没有写。程序挑出了有人拦在前面的一场，请你把两边怎么一手一手压下去排好，正文由别人照着写。
先写 blocks：这一场是谁拦着，写名字；几个人都拦着，写当场说了算的那一个，照他的话去记、去传、去动手的人放进他那几手里；没有人拦、只是事情难办，写“{NOBODY}”，别的留空。
再写 unsaid：这一场里谁有话不能当着谁说。四样各想一遍，没有的不写；一条只写一件事，同一样里有两件就写成两条：
- 身份来历：他瞒着的是谁、从哪里来；
- 背着人做的事：他这阵子没有得到准许、说出来就等于认下的事，包括他还打算接着做的；
- 手里的东西：对方还不知道在他身上、在他屋里的一样东西；
- 心里的数：他私下量出来、算出来、查出来的数目、时刻和结论，和官面上、对方嘴上说的不一样的那一句。
kind 照抄上面四个名称；who 谁；before 在场的谁，只写名字；what 不能说的是哪一件，照资料写具体，8 到 25 字。对方早就知道、已经当面说过的，不算；这一章正要他当面对这个人说破的，也不算。
然后排 moves，单数是拦的人，双数是要过关的人或者帮他的人。这一场走输入里给的“走法”，它写了几手就排几手，每一手照它写的去排；它说的“受阻”“结果”“代价”，都是这一场自己写着的，不是别场的。
每一手：who 谁；does 他做了什么，或者说的是什么意思，一句话 15 到 45 字，不写台词原话；with 他这一手凭的是什么：手里的东西、管着的事、知道的一件事、在场的哪个人，照资料里的叫法写。
最后写 undone 和 yields：
- undone：拦的人一路都有话回，只有一样他回不出来，就是它让他停了手。从双数的某一手里照抄，4 到 20 字。它多半不是又一条道理：是站到他跟前的一个人，是他自己从前写下的、说过的、做过的，是他一直绕开不看的那一样。他前面已经说过不算数的，不能又是它把他问住；双数的手里还没有这样的一样，就把它添进末一手。计划的结果是他没有让步的，写“无”；
- yields：为什么偏偏对着这一样他回不出来：它碰着他自己的哪一处，他怕什么、顾着什么、从前做过什么，20 到 50 字。只写这一个缘故，不把几条凑在一起。计划的结果是没有办成的，倒数第二手就把路堵死，末一手写他怎么收场，yields 写对方拿什么堵的。
排的时候守住这几条：
- 拦的人每一手各凭各的，同一个理由说第二遍不算一手；写一笔、报上去也不算，那是以后的事，眼前谁也没有少什么。
- 停在计划写好的“结果”上，结果不改。拦的人改口、认下来、放行，是末一手以后的事，只写进 yields；前面哪一手把他逼得最狠，写他手上、脸上一顿，不写他认了。
- 他做的每一个动作都是被前一手逼出来的。计划里写了要做、没写为什么偏要这样做的，在对方的前一手里给它一个来由，不另添人和东西。
- 每一手都照 unsaid 查一遍：把不能说的说出了口，或者让人一听就猜得出来，就换一个说法、换一样东西。计划里写着他这样说的，也要换。
- 只用资料里已经有的人、东西、规矩和事，不添新的人、新的东西、新的罪名、新的数目。东西是什么样子、怎么来的、放了多久，照资料写。谁还不知道的事，他不能拿来用；后面的章才发生的、不能说破的，碰都不碰。
- 合各人的脾气。拦路的人有自己的难处，他的话要站得住。
只输出严格 JSON：{{"scenes":[{{"scene":1,"blocks":"","unsaid":[{{"kind":"","who":"","before":"","what":""}}],"moves":[{{"who":"","does":"","with":""}}],"undone":"","yields":""}}]}}"""

HEARD_SYSTEM = f"""下面每一条是一场戏里的一手，和一件不能让在场的某个人知道的事。把自己当成在场的那个人：底细一概不知道，只听见、看见这一手。一条一条答。
- hears：听了、看了这一手，他事后说得出来的是什么，照字面写，20 字以内；
- verdict：他从这一手里就能知道那件事，或者有把柄一口咬定，写“{TELLS}”；他最多觉得有点怪，写“{QUIET}”。
只返回 JSON：{{"pairs":[{{"n":1,"hears":"","verdict":"{QUIET}"}}]}}"""

KNOWN_SYSTEM = f"""下面每一条是一个人瞒着另一个人的一件事，后面按先后列着书里写过的、和被瞒的那个人有关的事。一条一条答：有没有哪一行写着他当场看见、当面听见、有人告诉了他，所以他早就知道有这件事。要紧的是有没有这件事，不是数目：知道有，只是不清楚多少回、多少张，也算知道。
- from：那一行，逐字照抄；没有这样的一行，留空；
- verdict：有这样的一行，写“{KNOWS}”；没有，或者那一行只沾一点边、只够他起疑、只是别人背着他说的，写“{NEW_TO_HIM}”。
只返回 JSON：{{"items":[{{"n":1,"from":"","verdict":"{NEW_TO_HIM}"}}]}}"""


def argued_in(plan: dict[str, Any], scenes: list[dict[str, str]]) -> int:
    """The scene in which the debate of the plan is held, or 0 without one."""
    debate = chapter_debate({"plan": plan})
    if not debate or not debate["opponent_strongest_arguments"]:
        return 0
    words, main = pairs(render_debate(debate)), main_scene(scenes, plan)
    return max(range(1, len(scenes) + 1), key=lambda number: (len(words & pairs(staged_text(scenes[number - 1]))), number == main), default=0)


def contested(plan: dict[str, Any]) -> list[int]:
    """The number of the scene to work out, in a list: the one that matters, when there is anything in the way there.

    Another one used to be taken when nobody stood in the way in that.  Where a chapter turns on the weather, or on what he
    cannot make up his mind about, there are no two sides to it, and the man at the gate two scenes earlier got six moves
    and half the room instead.
    """
    scenes = normalize_scenes(plan.get("scenes"))
    if not any(scene["size"] or scene["cost"] for scene in scenes):
        return []  # a plan without these fields is from before them, or the author's
    if number := argued_in(plan, scenes):
        return [number]
    if main := main_scene(scenes, plan):
        return [main] if scenes[main - 1]["obstacle"] or confided_in(plan, main) else []
    held = [number for number, scene in enumerate(scenes, start=1) if by_somebody(scene["obstacle"])]
    return [max(held, key=lambda number: (bool(scenes[number - 1]["cost"]), number))] if held else []


def _pairs(text: str) -> set[str]:
    packed = _WORDS.sub("", text)
    return {packed[at:at + 2] for at in range(len(packed) - 1)}


def _share(one: str, other: str) -> float:
    left, right = _pairs(one), _pairs(other)
    return len(left & right) / min(len(left), len(right)) if left and right else 0.0


def _same(one: str, other: str) -> bool:
    return _share(one, other) >= SAME


def _seen_in(does: str, scenes: list[dict[str, str]], number: int) -> int:
    """The scene before ``number`` that has played this move, or 0: she asked 凭什么让六十二户撤 and saw the page there already."""
    def share(scene: dict[str, str]) -> float:
        return max(_share(does, scene.get(key, "")) for key in ("obstacle", "choice", "outcome", "cost"))

    least = max(SEEN, share(scenes[number - 1]))
    return next((place for place, scene in enumerate(scenes[: number - 1], start=1) if share(scene) >= least), 0)


def _rows(raw: Any, keys: tuple[str, ...], needed: tuple[str, ...]) -> list[dict[str, str]]:
    rows = [
        {key: str(item.get(key, "") or "").strip().strip("。；;") for key in keys}
        for item in (raw if isinstance(raw, list) else []) if isinstance(item, dict)
    ]
    return [row for row in rows if all(row[key] for key in needed)]


def _one_of(name: str, people: str) -> bool:
    return bool(name) and (name in people or people in name)


def course_for(project: dict[str, Any], index: int, scenes: list[dict[str, Any]]) -> str:
    """The course no chapter before this one has taken for longest; somebody can only help him where a third one is."""
    used = {
        str(row.get("course", "")): place for place, chapter in enumerate(project["chapters"][:index])
        for row in (chapter.get("plan") or {}).get("rounds") or [] if isinstance(row, dict)
    }
    cast = [item for item in project.get("characters", []) or [] if isinstance(item, dict)]
    there = min(sum(named_in(item, scene_beat(scene)) for item in cast) for scene in scenes)
    return min((name for name in COURSES if name != BY_ANOTHER or there > 2), key=lambda name: used.get(name, -1))


def turned_by(project: dict[str, Any], plan: dict[str, Any], scenes: list[dict[str, str]], number: int) -> dict[str, str]:
    """``{"who", "does"}`` when the chapter turns in this scene by what a third one does; empty when it is one of the two.

    Whoever is only won over there, by what he sees and hears, does nothing that could be a move.
    """
    text = in_full(project, plan.get("turning_point")).strip()
    parts, names = [part for part in re.split(r"[，；。！？]", text) if part], card_names(project)
    whose = [(len(alias), alias, name) for alias, name in names.items() if parts and parts[0].casefold().startswith(alias)]
    if not whose:
        return {}
    _length, alias, who = max(whose)
    words, scene = pairs(text), scenes[number - 1]
    here = max(range(1, len(scenes) + 1), key=lambda place: (len(words & pairs(staged_text(scenes[place - 1]))), place == number))
    card = next((item for item in project.get("characters") or [] if isinstance(item, dict) and who in names_of(item)), {})
    if (
        here != number or not card or card is lead_of(project) or who == seen_by(project, plan, names) or _TAKES_IN.match(parts[0][len(alias):])
        or not named_in(card, staged_text(scene)) or named_in(card, scene["obstacle"])
    ):
        return {}
    does = parts[0][len(alias):]
    for part in parts[1:]:
        if len(does) + len(part) >= TURN_CHARS or person_meant(names, part[:4]) in set(names.values()) - {who}:
            break
        does = f"{does}，{part}"
    return {"who": who, "does": does}


def _picked_up(project: dict[str, Any], scenes: list[dict[str, str]], number: int) -> str:
    """Where the scene before left him with somebody who is in this one too; empty when he meets others in it.

    There is whoever stood in his way.  Her name in what he wants, or in what he is told of her, does not bring her in,
    nor does 塘丁照韩敬斋令拦在门口 bring in the one who gave the order.
    """
    if number < 2:
        return ""
    before, now = scenes[number - 2 : number]
    stood = _BY_ORDER.sub("", f"{before['place']}。{before['obstacle']}")
    cast = [item for item in project.get("characters", []) or [] if isinstance(item, dict) and names_of(item) and item is not lead_of(project)]
    met = "、".join(names_of(item)[0] for item in cast if named_in(item, stood) and named_in(item, staged_text(now)))
    return (
        f"【第 {number} 场从哪里接起】第 {number - 1} 场停在：{before['outcome'].rstrip('。')}。{met}那一场里就在，"
        "那里问过的、答过的、拿出来过的，读者刚看过，不再来一遍，头一手就从这里往下走"
    ) if met else ""


def _lines_of_today(project: dict[str, Any], index: int, plan: dict[str, Any]) -> list[str]:
    """What the chapter is to do, line by line: whom he takes into his confidence there he keeps nothing from."""
    route = project["chapters"][index].get("route")
    route = route if isinstance(route, dict) else {}
    lines = [
        source.get(key) for source in (route, plan)
        for key in ("goal", "conflict", "turning_point", "key_choice", "reader_learns", "exit_state", "ending_hook")
    ]
    kept = [line for source in (route, plan) for line in (source.get("must_keep") if isinstance(source.get("must_keep"), list) else [])]
    return [str(line) for line in (*lines, *kept, *map(scene_beat, normalize_scenes(plan.get("scenes")))) if line]


def _known_to_him(project: dict[str, Any], index: int, today: list[str], item: dict[str, str], names: dict[str, str]) -> bool:
    """Whether the one it is kept from was there when it was said or done, or is to hear it in this very chapter.

    Her hundred and eighteen knots were not to be counted before the clerk; she
    had spread them out to him eight chapters earlier.
    """
    who, before = person_meant(names, item["who"]), person_meant(names, item["before"])
    if before not in names.values() or before == who:
        return False
    what = _pairs(item["what"])
    facts = [
        (str(fact.get("text", "") or ""), "、".join(map(str, fact.get("tags") or [])))
        for fact in project.get("memory", {}).get("facts", []) or []
        if isinstance(fact, dict) and int(fact.get("valid_from_chapter", 0) or 0) <= index
    ]
    for text, tags in (*facts, *((line, "") for line in today)):
        people = f"{text}、{tags}".casefold()
        if all(any(alias in people for alias, name in names.items() if name == one) for one in (who, before)) and len(what & _pairs(text)) >= TOLD * len(what):
            return True
    return False


def _kept_back(
    project: dict[str, Any], index: int, today: list[str], row: dict[str, str], names: dict[str, str], pov: str,
) -> bool:
    """Whether this is something to be kept back, and something the one who looks on knows of.

    What his opponent hides from him he learns when the book says so; written
    down here it is an answer in the hands of whoever writes the scene.
    """
    if not UNSAID_CHARS[0] <= len(row["what"]) <= UNSAID_CHARS[1] or _known_to_him(project, index, today, row, names):
        return False
    who = person_meant(names, row["who"])
    return not pov or who == pov or not _one_of(person_meant(names, row["before"]), pov) and _known_to_him(project, index, [], {**row, "before": pov}, names)


def _one_by_one(row: dict[str, str]) -> list[dict[str, str]]:
    """A line that keeps two things back, as two lines."""
    parts = [part.strip(" ，、。") for part in _AND_ALSO.split(row["what"])]
    return [{**row, "what": part} for part in parts] if min(map(len, parts)) >= UNSAID_CHARS[0] else [row]


def _sent_by(row: dict[str, Any], scene: dict[str, str]) -> str:
    """Who stands there himself while somebody he has told to is put in the way; ``""`` where nobody does.

    功不抵罪 was for the judge to say, and the plan has him say it.  With the clerk in the way, who goes by 知府命先录判词的吩咐,
    the judge had not a word in the scene in which he judges.
    """
    there = _BY_ORDER.sub("", f"{staged_text(scene)}。{scene['by']}")
    orders = [
        clause for move in row["moves"] if _one_of(move["who"], row["blocks"])
        for clause in re.split(r"[、，；。]", move["with"]) if _AN_ORDER.search(clause)
    ]
    who = next((clause[:size] for clause in orders for size in (4, 3, 2) if clause[:size] in there), "")
    return "" if _one_of(who, row["blocks"]) else who


def _his_alone(moves: list[dict[str, str]], blocks: str) -> list[dict[str, str]]:
    """The last move of a debate without what somebody else decides on it.

    当众认私潮，不求免；知府见水痕漫过石脚，合上官历喝令敲锣 reads as if the one were done because of the other, and what the
    prefect has seen no longer has a moment of its own: why he decides stands in ``yields``, and what he orders in the scene.
    """
    if not moves:
        return moves
    others = [name for name in _LISTED.split(blocks) if name]
    parts = _CLAUSE_ENDS.split(moves[-1]["does"])
    end = next((place for place in range(2, len(parts), 2) if any(parts[place].startswith(name) for name in others)), 0)
    his = "".join(parts[: end - 1]) if end else ""
    return [*moves[:-1], {**moves[-1], "does": his}] if len(his) >= DOES_CHARS[0] else moves


def _not_yet(moves: list[dict[str, str]], blocks: str, names: dict[str, str]) -> list[dict[str, str]]:
    """The moves before the last one without what says that he has given in: he is still in the way in the next of them."""
    left = []
    for move in moves[:-1]:
        parts, his, kept = _CLAUSE_ENDS.split(move["does"]), _one_of(move["who"], blocks), []
        for part, end in zip(parts[::2], [*parts[1::2], ""], strict=True):
            if whose := max((alias for alias in names if part.casefold().startswith(alias)), key=len, default=""):
                his = _one_of(names[whose], blocks)
            if not (his and (found := _GIVES_IN.search(part)) and not _NOT_SO.search(part[:found.start()])):
                kept += [part, end]
        does = "".join(kept).rstrip("，；。：")
        left.append({**move, "does": does} if len(does) >= DOES_CHARS[0] else move)
    return [*left, *moves[-1:]]


def _not_argued(plan: dict[str, Any], row: dict[str, Any]) -> list[str]:
    """What is strongest against him, and nobody's move."""
    his = [pairs(f"{move['does']}，{move['with']}") for move in row["moves"] if _one_of(move["who"], row["blocks"])]
    return [
        f"对手最强论点“{argument[:60]}”没有哪一手说出来：换掉最弱的一手，让{row['blocks']}拿它来拦"
        for argument in (chapter_debate({"plan": plan}) or {}).get("opponent_strongest_arguments", [])
        if (parts := clauses(argument)) and not any(len(part & move) >= VOICED * len(part) for part in parts for move in his)
    ]


def _not_turned(row: dict[str, Any], turn: dict[str, str], names: dict[str, str]) -> list[str]:
    """What makes the chapter turn, and nobody's move."""
    if not turn or _one_of(turn["who"], row["blocks"]):
        return []
    deed = f"{turn['who']}：{turn['does']}"
    if any(person_meant(names, move["who"]) == turn["who"] and _share(f"{move['does']}，{move['with']}", turn["does"]) >= TURNS for move in row["moves"]):
        return []
    return [f"这一章靠“{deed}”翻过来，没有哪一手写它：第 {TURN} 手就该是它，who 写{turn['who']}"]


def _slips_out(move: dict[str, str], item: dict[str, str], names: dict[str, str]) -> bool:
    """Whether he says in this move what he may not: the very hour, the very number, or the thing nearly word for word."""
    if not _one_of(person_meant(names, move["who"]), person_meant(names, item["who"])) or _KEEPS_IT.search(move["does"]):
        return False
    exact = [time.text for time, _start, _end in clock_times(item["what"]) if time.exact] + figures(item["what"])
    return any(text in move["does"] for text in exact) or _same(move["does"], item["what"])


def _faults(row: dict[str, Any], known: str, names: dict[str, str], pov: str, count: int = MOVES) -> list[str]:
    """What keeps an exchange from being one."""
    blocks, moves, faults = row["blocks"], row["moves"], []
    held = [place for place, move in enumerate(moves, start=1) if _one_of(move["who"], blocks)]
    if len(moves) != count or held != list(range(1, count, 2)):
        faults.append(
            f"moves 要正好 {count} 手，第 {'、'.join(map(str, range(1, count, 2)))} 手是{blocks}，"
            f"第 {'、'.join(map(str, range(2, count + 1, 2)))} 手是要过关的人；现在 {len(moves)} 手，{blocks}在第 {'、'.join(map(str, held)) or '0'} 手"
        )
    if row["course"] == BY_ANOTHER and len(moves) == count:
        helper = person_meant(names, moves[3]["who"])
        if helper not in names.values() or helper == pov or _one_of(helper, blocks):
            faults.append("第 4 手是在场的另一个人替他做的，要是人物里有名有姓、自己要担干系的一个，不是随便一个旁人")
    for move in moves:
        if figure := next((found for found in figures(move["does"] + "，" + move["with"]) if found not in known), ""):
            faults.append(f"“{move['does'][:24]}”里的“{figure}”资料里没有，数目不要自己添")
        if row["course"] != OUT_WITH_IT and (told := next((item for item in row["unsaid"] if _slips_out(move, item, names)), None)):
            faults.append(f"“{move['does'][:24]}”把{told['who']}不能当着{told['before']}说的说出了口（{told['what'][:30]}），换一个说法")
    return faults


def _blemishes(
    row: dict[str, Any], scenes: list[dict[str, str]], table: str, today: str, told_there: dict[str, Any], unknown: dict[str, list[str]],
    found: dict[str, Any], names: dict[str, str],
) -> list[str]:
    """What is asked for once more, and does not cost the scene its exchange when it is still there."""
    blocks, moves, faults = row["blocks"], row["moves"], []
    his = [move for move in moves if _one_of(move["who"], blocks)]
    for move in moves:
        if seen := _seen_in(move["does"], scenes, row["scene"]):
            faults.append(f"“{move['does'][:24]}”第 {seen} 场已经演过了，读者刚看过：从那一场停下的地方往下走，换一样还没有问过、没有拿出来过的")
    results, persons = [scene["outcome"] for scene in scenes[: row["scene"] - 1]], [*names, *(move["who"] for move in moves)]
    for move in his:
        held, place, given = granted_before(move["does"], results, persons)
        if held:
            faults.append(f"“{move['does'][:24]}”拿“{held}”来拦，第 {place} 场的结果已经是“{given}”：从那里往下走，换一样还没有办成的")
    for place, move in enumerate(his):
        if any(_same(move["does"], other["does"]) for other in his[:place]):
            faults.append(f"“{move['does'][:24]}”是{blocks}前面那一手又来一遍，换一样凭的")
        elif place and only_written_down(move["does"]):
            faults.append(f"“{move['does'][:24]}”是以后的事，换成眼前就难对付的一手")
    for move in moves:
        if not DOES_CHARS[0] <= len(move["does"]) <= DOES_CHARS[1]:
            faults.append(f"“{move['does'][:24]}”要写 15 到 45 个字")
        for name, things in unknown.items():
            if _one_of(move["who"], name) and (not_told := gives_away(move["does"], things)):
                faults.append(f"“{move['does'][:24]}”里{name}说出了他自己还不知道的事（{not_told}），没有人告诉过他：他知道多少说多少")
        for slip in gap_slips(f"{move['does']}。{move['with']}", table, today)[:1]:
            faults.append(f"“{move['does'][:24]}”里的“{slip['said']}”不对，照尺度表，{slip['fact']}")
        if told_there.get(LENGTHS) and (strange := MODERN.search(move["does"])):
            faults.append(f"“{move['does'][:24]}”里的“{strange[0]}”{told_there['to']}听不懂，照【时长换算】说，也不提原来的说法")
    faults += [*_in_a_heap(moves, found, names), *_without_cause(moves, blocks), *_not_undone(row, scenes[row["scene"] - 1]["outcome"])]
    if not YIELDS_CHARS[0] <= len(row["yields"]) <= YIELDS_CHARS[1]:
        faults.append("yields 要写 20 到 50 个字")
    return faults


def _not_undone(row: dict[str, Any], outcome: str) -> list[str]:
    """What is missing where he gives in, and nothing on the page is what he has no answer to.

    He refuted one thing after the other for five moves, and after the sixth he said 我认.  What had made him was a list of
    four reasons, three of which he had just called worthless; a reader wrote that the moment was missing in which he breaks.
    """
    said, blocks, faults = str(row.get("undone", "") or ""), row["blocks"], []
    if not said:
        gave = _GAVE_WAY.search(outcome)
        return [
            f"计划的结果里他让了步（“{gave[0]}”），undone 没有写：前面每一手他都有话回，哪一样他回不出来？从双数的某一手里照抄；还没有这样的一样，就添进末一手"
        ] if gave else []
    if not UNDONE_CHARS[0] <= len(said) <= UNDONE_CHARS[1]:
        faults.append("undone 要写 4 到 20 个字")
    there = [_share(said, f"{move['does']}，{move['with']}") >= UNDONE_THERE for move in row["moves"]]
    laid = next((place for place, move in enumerate(row["moves"]) if there[place] and not _one_of(move["who"], blocks)), -1)
    if laid < 0:
        faults.append(f"undone“{said[:24]}”不在双数的哪一手里：照抄那一手里的原话，或者把它写进末一手，读者才看得见他是被什么问住的")
    elif waved := next((place for place, move in enumerate(row["moves"][:laid], start=1) if there[place - 1] and _one_of(move["who"], blocks)), 0):
        faults.append(f"undone“{said[:24]}”第 {waved} 手里{blocks}已经说过不算数了，不能又是它把他问住：换一样他没有话回的")
    if len([part for part in _PARTS.findall(row["yields"].replace("、", "，")) if part.strip(" —")]) > REASONS:
        faults.append(f"yields 里凑了好几条缘故（“{row['yields'][:40]}”）：只留他对着“{said[:24]}”回不出话来的那一条")
    return faults


def _without_cause(moves: list[dict[str, str]], blocks: str) -> list[str]:
    """撕掉空白角, and the clerk before that had only asked him what right he had: nobody tears a paper over a question."""
    return [
        f"第 {place + 2} 手里的“{torn[0]}”没有来由，第 {place + 1} 手{before['who']}只是说话：让他这一手动了手，来夺、来抽、来搜，那一下是逼出来的"
        for place, (before, move) in enumerate(zip(moves, moves[1:], strict=False))
        if (torn := _BREAKS.search(move["does"])) and not _one_of(move["who"], blocks) and not _BY_FORCE.search(before["does"])
    ]


def _in_a_heap(moves: list[dict[str, str]], found: dict[str, Any], names: dict[str, str]) -> list[str]:
    """The name nobody knew came in the middle of five things done at once: 合缺口，摸到收存人三字韩敬斋，压签撕角，书吏手到纸边."""
    key = str(found.get("key") or "")
    if not key:
        return []
    place = next((place for place, move in enumerate(moves) if key in move["does"]), -1)
    if place < 0:
        return [f"没有哪一手写{found['who']}认出“{key}”：单独给它一手"]
    if person_meant(names, moves[place]["who"]) != found["who"]:
        return [f"“{key}”在第 {place + 1} 手由{moves[place]['who']}先说出来了：换别的叫法，留给{found['who']}自己认出来的那一手"]
    if len(_PARTS.findall(moves[place]["does"])) > ONE_THING:
        return [f"“{moves[place]['does'][:24]}”一手里挤了好几件事：只留{found['who']}认出“{key}”那一下，别的放到前后的手里"]
    return []


async def _still_kept(project: dict[str, Any], index: int, row: dict[str, Any], names: dict[str, str], completion: Completion) -> list[Unsaid | None]:
    """What is kept back, each from those who do not know it yet; ``None`` where all of them have known it for chapters.

    That somebody knows it counts only with the line that told him.
    """
    asked: list[tuple[int, str, list[str]]] = []
    for place, item in enumerate(row["unsaid"]):
        for part in () if _NOT_LONG_AGO.search(item["what"]) else _LISTED.split(item["before"]):
            lines = [
                f"第{number}章：{text}" if number else text for number, text in lines_about(project, index, listener)
            ] if (listener := person_meant(names, part)) in names.values() else []
            near = nearness(item["what"], lines)
            if kept := sorted(sorted(range(len(lines)), key=lambda number: -near[number])[:HEARD_LINES]):
                asked.append((place, part, [lines[number] for number in kept]))
    if not asked:
        return row["unsaid"]
    known: set[tuple[int, str]] = set()

    def validate(result: dict[str, Any]) -> None:
        answers = {answer.get("n"): answer for answer in result.get("items") or [] if isinstance(answer, dict)}
        if missing := [str(number) for number in range(1, len(asked) + 1) if number not in answers]:
            raise ValueError(f"第 {'、'.join(missing)} 条没有答")
        known.update(
            (place, part) for number, (place, part, lines) in enumerate(asked, start=1)
            if answers[number].get("verdict") == KNOWS and verify_quote("\n".join(lines), answers[number].get("from"))["verified"]
        )

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": KNOWN_SYSTEM}, {"role": "user", "content": "\n\n".join(
                f"【{number}】{row['unsaid'][place]['who']}瞒着{part}的：{row['unsaid'][place]['what']}\n和{part}有关的事：\n" + "\n".join(f"- {line}" for line in lines)
                for number, (place, part, lines) in enumerate(asked, start=1)
            )}],
            temperature=0.1, max_tokens=200 + 120 * len(asked), timeout_seconds=120, workload="planning",
            schema=KNOWN_SCHEMA, validate=validate, think=CHECK,
        )
    except Exception:  # noqa: BLE001 - it is kept back once more than it had to be
        return row["unsaid"]
    left = [[part for part in _LISTED.split(item["before"]) if (place, part) not in known] for place, item in enumerate(row["unsaid"])]
    return [{**item, "before": "、".join(parts)} if parts else None for item, parts in zip(row["unsaid"], left, strict=True)]


async def _heard(project: dict[str, Any], row: dict[str, Any], names: dict[str, str], completion: Completion) -> list[tuple[int, int]]:
    """Which move gives away which of the things that are kept back, as somebody says who is there and knows nothing of it."""
    pairs = [
        (place, move, which, item) for place, move in enumerate(row["moves"], start=1) for which, item in enumerate(row["unsaid"])
        if _one_of(person_meant(names, move["who"]), person_meant(names, item["who"]))
    ]
    if not pairs:
        return []
    verdicts: dict[Any, str] = {}

    def validate(result: dict[str, Any]) -> None:
        verdicts.update({item.get("n"): str(item.get("verdict", "")) for item in result.get("pairs") or [] if isinstance(item, dict)})
        if missing := [str(number) for number in range(1, len(pairs) + 1) if verdicts.get(number) not in (TELLS, QUIET)]:
            raise ValueError(f"第 {'、'.join(missing)} 条没有答")

    try:
        await completion(
            project.get("settings", {}),
            [{"role": "system", "content": HEARD_SYSTEM}, {"role": "user", "content": "\n".join(
                f"【{number}】{move['who']}这一手：{move['does']}\n在场的：{item['before'] or row['blocks']}｜不能让他知道的：{item['what']}"
                for number, (_place, move, _which, item) in enumerate(pairs, start=1)
            )}],
            temperature=0.1, max_tokens=200 + 50 * len(pairs), timeout_seconds=120, workload="planning",
            schema=HEARD_SCHEMA, validate=validate, think=CHECK,
        )
    except Exception:  # noqa: BLE001 - the writer still gets the list of what may not be said
        return []
    return [(place, which) for number, (place, _move, which, _item) in enumerate(pairs, start=1) if verdicts.get(number) == TELLS]


async def settle_rounds(project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion) -> dict[str, Any]:
    """The plan with ``rounds``: ``[{"scene", "course", "blocks", "unsaid", "moves", "yields"}]``, one row at most.

    Without it the chapter is written as before.
    """
    numbers = contested(plan)
    if not numbers:
        return plan
    chapter = {**project["chapters"][index], "plan": plan}
    scenes = normalize_scenes(plan.get("scenes"))
    listed = "\n".join(f"第 {number} 场：{scene_beat(scene)}" for number, scene in enumerate(scenes, start=1))
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    names, course = card_names(project), course_for(project, index, [scenes[number - 1] for number in numbers])
    pov, table, day = seen_by(project, plan, names), render_scales(project), chapter_day(project, index)
    argued, holder = numbers == [argued_in(plan, scenes)], ""
    turn = turned_by(project, plan, scenes, numbers[0])
    if turn:
        course = BY_ANOTHER
    steps = COURSES[course]
    if argued:
        course, steps = IN_PUBLIC, IN_PUBLIC_COURSE if not turn else (*IN_PUBLIC_COURSE[:TURN - 1], TURNED_IN_PUBLIC, *IN_PUBLIC_COURSE[TURN:])
    told_there = {} if argued else confided_in(plan, numbers[0])
    if told_there and passed_on(told_there):
        told_there = {}  # what the errand boy saw at night, passed on by the lead, is no confession: whoever is in the way there stays there
    if told_there:
        there = scenes[numbers[0] - 1]
        steps, holder = course_of(told_there, there["obstacle"], pov, others_there(project, scenes, numbers[0], told_there)), in_the_way(told_there, there["obstacle"], pov)
        course, turn = OUT_WITH_IT, {}
    today, contract = _lines_of_today(project, index, plan), render_contract(chapter)
    unknown = {name: kept_past(card, index + 1) for card in project.get("characters") or [] if isinstance(card, dict) for name in names_of(card)}
    due = comes_due(project, index, plan)
    falls, costs = struck_in(due, scenes), costs_of(due)
    user = "\n\n".join(part for part in (
        author_block(project, author, 3000, 600, number=index + 1),
        render_settled(project, listed, index),
        f"【第{index + 1}章的合同】\n{contract}",
        f"【这一章的场次】\n{listed}",
        f"【时长换算】说给{told_there['to']}听的，照这个说：{told_there[LENGTHS]}" if told_there.get(LENGTHS) else "",
        gaps_note(f"{listed}\n{contract}", table, day),
        f"【拦的人】{holder}：blocks 就写这个名字，单数的手都归他。别的在场的人做了什么，写进要过关的人那几手里" if holder else "",
        "【拦的人站得住的几条理由（计划里想好的，挑用得上的，一手只用一条）】\n" + "\n".join(f"- {line}" for line in plan["pleas"]) if plan.get("pleas") else "",
        f"【这一场是当众争，两边的理由】\n{render_debate(chapter_debate(chapter))}\n{WHO_DECIDES}。" if argued else "",
        *(_picked_up(project, scenes, number) for number in numbers), *(found_line(plan, number) for number in numbers),
        "【走法】\n" + "\n".join(f"第 {place} 手，{line}。" for place, line in enumerate(steps, start=1)),
        f"【转折】这一章翻过来，靠的是{turn['who']}：{turn['does']}。这一下单独占一手，就是第 {TURN} 手，who 写{turn['who']}，不由别人代做；"
        "前面几手把局面逼到他非动不可，后面几手对着它来。" if turn else "",
        f"【另外排的】罚怎样落到他身上，{f'在第 {falls} 场里' if falls > numbers[0] else ''}另外排：这一场的末一手停在判下来、认下来，还没有落下来。" if falls >= numbers[0] else "",
        f"【要排的】第 {numbers[0]} 场，正好 {len(steps)} 手",
    ) if part)
    settled: dict[int, dict[str, Any]] = {}
    nearly: list[tuple[int, dict[str, Any]]] = []  # an exchange that holds, with a blemish or two
    stands: list[dict[str, str]] = []  # what may not be said, once the first answer has said it

    def unsaid_in(item: dict[str, Any]) -> list[dict[str, str]]:
        kept: list[dict[str, str]] = []
        count: Counter[tuple[str, str]] = Counter()
        for written in _rows(item.get("unsaid"), ("kind", "who", "before", "what"), ("who", "what")):
            for row in _one_by_one({**written, "before": written["before"].removeprefix("当着")}):
                kind = (row["kind"], person_meant(names, row["who"]))
                if count[kind] < OF_A_KIND and _kept_back(project, index, today, row, names, pov):
                    count[kind] += 1
                    kept.append(row)
        return kept

    def validate(result: dict[str, Any]) -> None:
        faults = []
        given = [item for item in result.get("scenes") if isinstance(item, dict)] if isinstance(result.get("scenes"), list) else []
        for item in given:
            # Asked for one scene, and given one: it is that one, whatever number stands on it.
            number = numbers[0] if len(numbers) == len(given) == 1 else item.get("scene")
            if number not in numbers or number in settled:
                continue
            blocks, yields, undone = (str(item.get(key, "") or "").strip() for key in ("blocks", "yields", "undone"))
            blocks = holder or blocks
            if not blocks or NOBODY in blocks:
                settled[number] = {}
                continue
            row = {
                "scene": number, "course": course, "blocks": blocks, "unsaid": stands or unsaid_in(item),
                "moves": [
                    {**move, **{key: in_full(project, move[key]) for key in ("does", "with")}}
                    for move in _rows(item.get("moves"), ("who", "does", "with"), ("who", "does"))
                ],
                **({"undone": in_full(project, undone.strip("“”。；"))} if undone.strip("“”。；") not in ("", "无", "没有") else {}),
                "yields": in_full(project, yields),
            }
            row["moves"] = _not_yet(_his_alone(row["moves"], blocks) if argued else row["moves"], blocks, names)
            broken = _faults(row, user, names, pov, len(steps))
            slight = _blemishes(row, scenes, table, day, told_there, unknown, found_in(plan, number), names)
            slight += [*(_not_argued(plan, row) if argued else []), *_not_turned(row, turn, names)]
            slight += [
                f"“{move['does'][:24]}”里的“{under}”另外排了：这一手停在判下来、认下来"
                for move in row["moves"] if (under := undergone(move["does"], costs))
            ]
            if not argued and not holder and (sender := _sent_by(row, scenes[number - 1])):
                slight.append(f"{sender}就在场，{blocks}是照{sender}的话拦的：blocks 写{sender}，那几手归{sender}，{blocks}只在里面替{sender}记、传、动手")
            if broken or slight:
                faults += [f"第 {number} 场：{fault}" for fault in (*broken, *slight)]
                if not broken:
                    nearly.append((len(slight), row))
            else:
                settled[number] = row
        left = [number for number in numbers if number not in settled]
        if left and not any(settled.values()):
            raise ValueError("；".join([f"还差第 {left[0]} 场", *faults[:6]]))

    async def ask(again: str = "") -> dict[str, Any]:
        settled.clear()
        nearly.clear()
        try:
            await completion(
                project.get("settings", {}),
                [{"role": "system", "content": STANDOFF_SYSTEM}, {"role": "user", "content": f"{user}\n\n{again}" if again else user}],
                temperature=0.6, max_tokens=2600, timeout_seconds=240, workload="planning",
                schema=STANDOFF_SCHEMA, validate=validate, think=PLAN,
            )
        except Exception:
            if not nearly:
                raise
            return min(nearly, key=lambda item: item[0])[1]
        return next((settled[number] for number in numbers if settled.get(number)), {})

    try:
        row = await ask()
    except Exception as exc:  # noqa: BLE001 - the scene can be written from the plan as it is
        return {**plan, "warnings": [*(plan.get("warnings") or []), f"拦路的人怎么一手一手压下来没有排成，照计划写：{str(exc)[:120]}"]}
    heard: list[str] = []
    if row and row["unsaid"]:
        told, kept = await all_answers(project.get("settings", {}), [
            partial(_heard, project, row, names, completion), partial(_still_kept, project, index, row, names, completion),
        ])
        heard = [
            f"第 {place} 手“{row['moves'][place - 1]['does']}”：{item['before'] or row['blocks']}一听就知道“{item['what']}”"
            for place, which in told if (item := kept[which])
        ]
        row = {**row, "unsaid": [item for item in kept if item]}
    if heard:
        stands.extend(row["unsaid"])
        try:
            row = await ask(
                "【上一回排的】\n" + "\n".join(f"{place}. {move['who']}：{move['does']}" for place, move in enumerate(row["moves"], start=1))
                + "\n【漏了底的】\n" + "\n".join(f"- {line}" for line in heard)
                + "\n漏了底的那一手换一个说法，或者换一样东西，让在场的人猜不出来；别的手接得上就照旧。unsaid 已经定了，照抄：\n"
                + "\n".join(f"- {item['who']}当着{item['before'] or row['blocks']}：{item['what']}" for item in stands)
            ) or row
        except Exception:  # noqa: BLE001 - the first one stands, and its writer is told what may not be said
            pass
    return {**plan, "rounds": [row] if row else []}


def _round_of(plan: dict[str, Any], number: int) -> dict[str, Any]:
    rows = plan.get("rounds") if isinstance(plan.get("rounds"), list) else []
    return next((row for row in rows if isinstance(row, dict) and row.get("scene") == number and row.get("moves")), {})


def is_contested(plan: dict[str, Any], number: int) -> bool:
    return bool(_round_of(plan, number))


def goes_on_meanwhile(plan: dict[str, Any], number: int) -> bool:
    """Whether somebody has something of his own to get done in that scene all the while."""
    return bool(_round_of(plan, number).get("underway"))


def _undone_note(row: dict[str, Any], in_public: bool) -> str:
    """For the writer: the one thing he cannot answer has a moment to itself, before he gives in."""
    said = str(row.get("undone", "") or "")
    who = "做主的人" if in_public else row["blocks"]
    return (
        f"把{who}问住的只有一样：“{said}”。前面每一手都有人接得上话，到了它这里没有了。松口以前，这一刻单独写足一小段，"
        "让在场的人都看得出他是被这一样、不是被别的问住的，然后才写他松口。\n"
    ) if said else ""


def rounds_note(plan: dict[str, Any], number: int) -> str:
    """For the writer of one scene: the exchange in its order, as something to be written and not to be copied."""
    row = _round_of(plan, number)
    if not row:
        return ""
    moves = "\n".join(
        f"{place}. {move['who']}：{move['does']}" + (f"（凭：{move['with']}）" if move.get("with") else "")
        for place, move in enumerate(row["moves"], start=1)
    )
    unsaid, in_public = "\n".join(f"- {line}" for line in unsaid_lines(plan)), row.get("course") == IN_PUBLIC
    return (
        "这一场两边这样一手一手压下去，照这个先后写，后一手要让人觉得比前一手难过：\n"
        f"{moves}\n到这里{'做主的人才定下来' if in_public else row['blocks'] + '才停手'}：{row['yields']}\n"
        + _undone_note(row, in_public)
        + ("让他定下来的那样东西，先写众人看见、听见，再写他开口；他一开口要是紧跟着末一手，看着就像是被那句话说动的。\n" if in_public else "")
        + underway_note(row)
        + "这里写的是意思，话和动作由你来写，不照抄。别写成一人一句排着队来：有的一手只是一个动作，有的话说到一半停住，当中留一处谁也没有接话。"
        "他被顶回去了，从他接下来说什么、转去问谁、少说了半句里看出来。停手的那一刻要有他自己的半句话或者一个动作，让读者看得出是为了上面写的缘故，旁白不替他说破。"
        + (
            f"\n这一场里有话说不得：\n{unsaid}\n他心里可以清楚，嘴上不说，别人也不替他说出来；问到跟前了，写他换一句话、停一停，或者手上去做别的。"
            if unsaid else ""
        )
    )


def own_moves(plan: dict[str, Any], names: list[str]) -> list[str]:
    """What one person does in the exchange of the chapter, or all the while the others are at it, for his rehearsal."""
    return [
        does for row in plan.get("rounds") or [] if isinstance(row, dict)
        for does in (
            *(str(move["does"]) for move in row.get("moves") or [] if any(name and name in str(move.get("who", "")) for name in names)),
            *own_steps(row, names),
        )
    ]
