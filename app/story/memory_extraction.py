"""Staged chapter-memory extraction.

A single "full" memory call asked a small model for seven arrays at once.
Production telemetry showed 64% of those calls ended with
``finish_reason=length``: the JSON was truncated and then repaired or
degraded, silently dropping state.

Extraction now runs as several small, independent stages.  Each stage asks
only for its own fields and receives only the prior state it needs.  The
shared chapter text is placed in an identical leading message so providers
with prefix caching can reuse it across stages.

When a stage fails to produce closed JSON (the typical symptom of
truncation) it is retried with halved item caps instead of repairing broken
JSON.  A failing optional stage contributes an empty array plus a warning; only
the ``core`` stage (summary + rolling progress) is mandatory.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import partial
from typing import Any

from app.llm.budget import ContextBudgetError
from app.core.schema_validation import into_shape
from app.core.text import bounded_excerpt
from app.story.cast import who_is_who
from app.story.chapter_contract import plan_itself
from app.story.chapter_moves import MOVE_KINDS
from app.story.core_facts import render_core_facts
from app.story.continuity_state import render_continuity_state
from app.llm.json_schemas import memory_stage_schema
from app.llm.client import ModelContentFilteredError
from app.llm.structured_output import CHECK, shape_shown
from app.llm.together import all_answers
from app.story.matters import chapter_day, render_matters, unchanged
from app.story.memory import normalize_thread_status
from app.story.minor_people import render_minor_people
from app.story.standing_errors import error_line, standing_errors
from app.story.thread_ledger import new_thread_allowance, open_threads
from app.llm.errors import planning_exception_detail, recoverable_model_error

MEMORY_STAGE_SYSTEM_PROMPT = """你是长篇小说的状态观察员。只根据“本章正文”输出本章造成的增量，不得推测未来，不得把修辞、计划或人物猜测当成客观事实。
旧状态与计划只用于判断什么是新增，绝不能当作本章已经发生。每次只输出当前阶段要求的字段，宁少勿猜。
evidence 必须是本章正文中逐字连续出现的 8-30 字短句，不要改写；没有可靠证据的条目不要输出。
必须先保证 JSON 完整闭合，只输出一个 JSON 对象，不要 Markdown，不要解释。"""


@dataclass(frozen=True)
class MemoryStage:
    name: str
    label: str
    fields: tuple[str, ...]
    schema: str
    caps: dict[str, int]
    state_keys: tuple[str, ...]
    max_tokens: int
    required: bool = False
    # Read next to what the core stage settled, so nothing that moved is missed.
    settled: bool = False
    # Asked only of a chapter that says one of these words often enough, and thought through before the answer.
    when: str = ""
    think: str = ""


MEMORY_STAGES: tuple[MemoryStage, ...] = (
    MemoryStage(
        name="core",
        label="摘要与场景结算",
        fields=("summary", "story_so_far", "scene_settlement", "continuity_notes"),
        schema="""{{
  "summary":"120-220字因果摘要，包含关键选择、结果和结尾状态；后面的章只看得到这一段，看不到正文，所以每个人都写名字，不写他、她",
  "story_so_far":"在已有全书进展基础上更新成300-500字滚动摘要",
  "scene_settlement":{{"goal_achieved":"yes/partial/no","irreversible_changes":["最多{notes}条"],"open_questions":["最多{notes}条"],"closing_state":"不超过60字","moves":{{"kind":"从这些里选一个：{kinds}","scene":"主要场景","obstacle":"主要阻力","means":"主角靠什么手段推进","new_info":"读者新知道的事","result":"造成的结果"}}}},
  "continuity_notes":["正文里两处写得对不上的地方：两处都照抄原句，说明对不上在哪，最多{notes}条"]
}}
continuity_notes 多数章节是空数组。正文没交代的、留到后面再说的、和计划写法不同的、你只是拿不准的，都不写。""",
        caps={"notes": 3},
        state_keys=("story_so_far",),
        max_tokens=1900,
        required=True,
    ),
    MemoryStage(
        name="facts",
        label="原子事实与描写账本",
        fields=("facts", "description_updates"),
        schema="""{{
  "facts":[{{"text":"以后必须保持一致的原子事实，不超过45字","tags":["人物或地点"],"importance":1,"confidence":"confirmed或suspected","visibility":"objective/private/rumor","evidence":"正文连续原句8-30字","supersedes_id":"若替代旧事实则填旧事实ID"}}],
  "description_updates":[{{"character":"人物名","aspect":"外貌/动作/情绪/环境意象","phrase":"本章已用、后续不宜机械复述的显著描写，8-30字"}}]
}}
facts 最多{facts}项，description_updates 最多{descriptions}项；importance 为 1-5。
有人亲口说起自己或别人的来历、年份、职务、经没经手过哪件事、人在哪里，真话谎话都要记，各占一项，text 写成“谁对谁说：……”，照他的原意写，不改成客观事实；importance 写 4，visibility 写 private，tags 写上说的人、听的人和说到的人。以后有人问起，他得答得和这一次一样。""",
        caps={"facts": 8, "descriptions": 4},
        state_keys=("facts",),
        max_tokens=1700,
    ),
    MemoryStage(
        name="characters",
        label="人物章末状态与知情",
        fields=("character_updates",),
        schema="""{{
  "character_updates":[{{"name":"人物名","state":"章末新状态，不超过35字","goal":"仅当本章改变了此人的当前目标时填写新目标，不超过40字","location":"章末位置","knowledge_gains":[{{"text":"此人新知道的原子信息","learned_how":"亲历/被告知/推断","certainty":"confirmed或suspected","evidence":"正文连续原句8-30字"}}],"items":"获得、失去或仍持有的重要道具","emotion":"结束时情绪","appearance_state":"仅记录衣着/伤势/伪装等可变外观","evidence":"能证明状态变化的正文连续原句8-30字"}}]
}}
character_updates 最多{characters}项，每人 knowledge_gains 最多{gains}项；只写本章真正发生变化的人物。
只写“已有角色”名单上、本章确实露面的人。名单以外的人（杂役、伙计、只有一个称呼的人）说的话、做的事、知道的消息，不要记到名单上别的人头上。""",
        caps={"characters": 5, "gains": 2},
        state_keys=("characters",),
        max_tokens=1700,
        settled=True,
    ),
    MemoryStage(
        name="threads",
        label="伏笔与事件时间线",
        fields=("plot_threads", "timeline"),
        schema="""{{
  "plot_threads":[{{"thread_id":"更新既有线索时必须使用输入中的ID；新线索留空","title":"稳定线索名","type":"mystery/promise/threat/relationship/goal","tier":"main或minor","status":"open/progressing/deferred/ready/closed","latest":"本章推进","expected_payoff":"最终要回答或兑现什么","payoff_condition":"满足什么正文条件才可回收","target_window":"immediate/near/mid/slow/endgame","stakeholders":["相关人物"],"knowledge_holders":["当前真正知情者"],"payoff":"仅closed时写实际回收结果","evidence":"正文连续原句8-30字"}}],
  "timeline":[{{"time":"故事内时间或相对时间","event":"可验证事件","participants":["亲历人物"],"location":"地点","causes":["直接前因"],"effects":["已发生后果"],"evidence":"正文连续原句8-30字"}}]
}}
plot_threads 最多{threads}项，timeline 最多{timeline}项。既有线索只更新，不得换名复制；换了说法但问的是同一件事，就填旧线索的 ID。
新线索须是读者会期待答案的问题，且不超过输入里写明的名额；场景内的小障碍、一次性文书往来不算线索。tier 为 main 表示影响全书或本卷走向。
每条输入线索都要检查：expected_payoff 所问的事如果本章正文已经给出答案，必须改为 closed 并写明 payoff。只有正文已经兑现 expected_payoff 且满足 payoff_condition 才能 closed。""",
        caps={"threads": 4, "timeline": 4},
        state_keys=("plot_threads",),
        max_tokens=1800,
    ),
    MemoryStage(
        name="relations",
        label="人物关系与信息差",
        fields=("relationship_updates",),
        schema="""{{
  "relationship_updates":[{{"left":"人物A","right":"人物B","state":"章末关系事实","tension":"具体张力","trust":"信任变化","knowledge_gap":"双方信息差","evidence":"正文连续原句8-30字"}}]
}}
relationship_updates 最多{relations}项，只写本章真正发生变化的关系。""",
        caps={"relations": 4},
        state_keys=("relationships",),
        max_tokens=1000,
    ),
    MemoryStage(
        name="objects",
        label="道具与伤势状态",
        fields=("item_updates", "injury_updates"),
        schema="""{{
  "item_updates":[{{"item":"重要道具名（与旧状态同名）","state":"active/lost/destroyed/transferred","holder":"章末在谁手里，没有人持有则留空","place":"章末放在哪里，例如某处暗格、某人衣襟、某只箱子；不知道就留空","access":"再拿到它要先做什么，例如撬开灰浆、当面拆封、向谁要钥匙；随手可取就留空","note":"变化原因，不超过30字","evidence":"正文连续原句8-30字"}}],
  "injury_updates":[{{"character":"人物名","injury":"伤势名称（如左臂刀伤）","state":"fresh/healing/healed","severity":"light/medium/severe","evidence":"正文连续原句8-30字"}}]
}}
item_updates 最多{items}项，injury_updates 最多{injuries}项；只写本章真正发生变化的重要道具与伤势，普通物件不要输出。
钥匙、信物、文书、钱、兵器这类以后还会用到的东西，只要在本章换了人、换了地方、被藏起、封存、交还、打开，就写一条。
不在主角手里的也一样要写：被别人拿走、收起、封箱上锁、扣下、毁掉的，写明现在归谁、放在哪、再拿到它要先做什么。先对照“本章结算”，里面动过的每一件东西都要有一条，再补正文里另外的。
成批的东西写明一共几件，例如“药箱（三只）”；一件东西分成几份、去了不同地方时，每份各写一条，名称里写明是哪一份，例如“账册（前半）”“账册（后半）”。
旧状态里已有的东西沿用旧名称，不要换说法。""",
        caps={"items": 8, "injuries": 3},
        state_keys=("objects",),
        max_tokens=1500,
        settled=True,
    ),
    MemoryStage(
        name="matters",
        label="期限与没办完的事",
        fields=("matters",),
        schema="""{{
  "matters":[{{"id":"输入里已有的事照抄编号，例如 K2；新的事留空","what":"什么事，不超过25字；已有的事沿用旧说法","who":"要办的人，只写人名","to":"定下这件事或者在等结果的人，只写人名","days":0,"due":"正文写明的到期日，例如 九月初一；没写日子就留空","progress":"章末办到哪一步，写出数量，例如 二十箱搬了十二箱、修到第三段","count":0,"status":"open/done/dropped/same","evidence":"正文连续原句8-30字"}}]
}}
只记三类事：
1. 有期限的：谁限谁几日之内办成什么，约好哪一天来。正文写几日就填 days（三日之内填 3），写了哪一天就填 due。
2. 要办好几章的活：抄写、测量、修补、查找、筹钱，progress 写到章末的进度，册数、页数、户数都写在这里。每夜、每天都要做一回的，what 里写明“每夜”“每天”，progress 写明一共做了几夜、几天，中间断过的写明断了哪几夜。
3. 每天加一的数：正文写“第三夜”“第五天”这种，count 填那个数，what 写清数的是什么；别的数目不填 count。
输入里列出的每一件旧事都要按编号回答：本章没提到、没有变化的只写 {{"id":"K2","status":"same"}}；有进展、改了期限的照抄编号写全；办完了、交出去了、用不着再办了的写 done 或 dropped，并写 evidence。
新的事先和旧事比一比，只是换了说法的就用旧编号。新的事最多{matters}条。""",
        caps={"matters": 5},
        state_keys=("matters",),
        max_tokens=2800,
        settled=True,
    ),
    MemoryStage(
        name="people",
        label="没有人物卡的配角",
        fields=("minor_people",),
        schema="""{{
  "minor_people":[{{"name":"正文里怎么叫他，例如 何三、瘸腿车夫","who":"他是谁：做什么的、跟谁一伙、和主角什么关系，不超过30字","look":"一眼认得出他的特征，没写就留空","did":"他在本章做了什么、说定了什么，不超过40字","clash":"输入里已有同名的人而身份对不上时，写明哪里不同；否则留空","evidence":"正文连续原句8-30字"}}]
}}
minor_people 最多{people}项。只记“已有角色”名单以外、有名字或固定称呼、以后可能再出现的人；一闪而过的路人和泛指的“士兵”“村民”不记。
输入里已经有的人再出场，照抄原来的称呼；同一个人不要换一个新称呼再记一遍。""",
        caps={"people": 4},
        state_keys=("minor_people",),
        max_tokens=900,
    ),
    MemoryStage(
        name="marks",
        label="书里自己定的记号",
        fields=("marks",),
        schema="""{{
  "marks":[{{"what":"它叫什么；没有名字就写第几个、哪一串里的，例如“开门的暗号”“头一式”","looks":"什么样：怎么做、怎么念、怎么画，照正文写全，不超过40字","means":"什么意思；正文没说就留空","evidence":"正文连续原句8-30字"}}]
}}
这一栏只记书里自己定下、往后还要照样再用的：记号、暗语、口诀、招式、阵法、约好的动作。后面的章节看不到正文，只看得到这一栏，照它再写一遍。
1. 从头到尾过一遍正文：凡是写出了样子的，一个一条，不合并；连着做的一串也拆开，一下一条，what 写明是哪一串里的第几下；拿它把谁说过的话重说一遍的，也一样。
2. 同一个后来又写了一遍，样子换了的，后来那个另写一条，what 前面加“后来的”。做到一半改了的，记改对以后的样子。
3. 只说做了、念了，没有写出样子的，不写。人人都会的动作（点头、拱手、敲门）、平常东西的样子、谁的习惯、只用这一回的，不写。“前面定下的”里已经有、样子没有变的，不写。
没有就返回空数组，最多{marks}项。""",
        # One lesson had seventeen of them; with room for twelve, five others were missing every time.
        caps={"marks": 24},
        state_keys=("marks",),
        max_tokens=2800,
        when=(
            r"暗号|暗语|暗记|口令|口诀|切口|记号|手势|手诀|手语|法诀|咒语|念咒|招式|剑招|拳谱|剑谱|阵法|阵图|阵眼|符文|符箓|密语|旗语|信号"
            r"|比(?:出|划|完|着|“|了[一两三几]?[下遍个])|所比"
        ),
        think=CHECK,
    ),
)
EVERY_CHAPTER = tuple(stage for stage in MEMORY_STAGES if not stage.when)
# A book that has a thing of this kind speaks of it more than once in the chapter that shows it.
SPOKEN_OF = 3

ARRAY_FIELDS = (
    "character_updates", "facts", "marks", "plot_threads", "timeline",
    "relationship_updates", "continuity_notes", "description_updates",
    "item_updates", "injury_updates", "matters", "minor_people",
)

StructuredCompletion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# Absolute ``time.monotonic()`` deadline for staged extraction in the current
# context.  Callers that wrap the whole memory request in an outer timeout
# (the director) set it so that finished stages are returned instead of being
# discarded when the outer timeout fires.
_MEMORY_DEADLINE: ContextVar[float | None] = ContextVar("memory_extraction_deadline", default=None)
# A stage is not started with less time than this left.
MIN_STAGE_SECONDS = 15.0


@contextmanager
def memory_time_budget(seconds: float) -> Iterator[None]:
    """Bound staged extraction started inside this block to ``seconds``."""
    token = _MEMORY_DEADLINE.set(time.monotonic() + max(0.0, float(seconds)))
    try:
        yield
    finally:
        _MEMORY_DEADLINE.reset(token)


def memory_deadline() -> float | None:
    """The deadline of the :func:`memory_time_budget` around this call."""
    return _MEMORY_DEADLINE.get()


def _halved(caps: dict[str, int]) -> dict[str, int]:
    return {key: max(1, value // 2) for key, value in caps.items()}


def _stage_validator(stage: MemoryStage) -> Callable[[dict[str, Any]], None]:
    # Read off the example the prompt gives: the schema of the call names no more than the lists.
    shape = shape_shown(stage.schema.format_map(defaultdict(int)))

    def validate(result: dict[str, Any]) -> None:
        shaped = into_shape(result, shape)
        result.clear()
        result.update(shaped)
        if stage.required:
            for key in ("summary", "story_so_far"):
                if not str(result.get(key, "")).strip():
                    raise ValueError(f"模型缺少必要字段：{key}")
        for key in stage.fields:
            if key == "scene_settlement":
                if key in result and not isinstance(result[key], dict):
                    raise ValueError("字段 scene_settlement 必须是对象")
            elif key in ("summary", "story_so_far"):
                continue
            elif key in result and not isinstance(result[key], list):
                raise ValueError(f"字段 {key} 必须是数组")

    return validate


_QUOTED = re.compile(r"[“「『\"]([^“”「」『』\"]{4,})[”」』\"]")
_ABOUT_THE_PLAN = re.compile(r"(?:本章|按|与|和|同|跟)计划|计划(?:中|里|写|要求|不符)")


def real_clashes(notes: list[Any], text: str) -> list[str]:
    """The notes that quote the chapter.

    What a page leaves open, or a plan had worded another way, is nothing an
    author has to settle, and later chapters would read it as an open question.
    """
    squeezed = re.sub(r"\s", "", text)
    return [
        note for note in map(str, notes)
        if not _ABOUT_THE_PLAN.search(note) and any(re.sub(r"\s", "", part) in squeezed for part in _QUOTED.findall(note))
    ]


# The tag of a fact that says how a sign goes.
MARK = "记号"


def marks_as_facts(marks: list[Any]) -> list[dict[str, Any]]:
    """A sign, a password, a move: the way it goes the first time is the way it goes whenever it comes back.

    Five signs were taught in one scene; what was kept of them was that eight
    had been written down on a sheet.  The next morning they were other signs.
    """
    facts = []
    for item in marks:
        if not isinstance(item, dict):
            continue
        what, looks, means = (str(item.get(key, "") or "").strip().rstrip("。；") for key in ("what", "looks", "means"))
        means = re.sub(r"^(?:意思)?(?:就?是|表示)", "", means)
        if what and looks and looks != what:
            facts.append({
                "text": f"{what}：{looks}" + (f"，意思是{means}" if means else ""), "tags": [MARK, what[:24]], "importance": 4,
                "confidence": "confirmed", "visibility": "objective", "evidence": item.get("evidence", ""),
            })
    return facts


def settled_block(summary: Any, settlement: Any) -> str:
    """What a chapter changed for good, as a checklist for the stages that keep the books.

    The page is long and its hero fills it: what other people lock away or
    carry off is told in half a sentence and was left out of the ledger.
    """
    settlement = settlement if isinstance(settlement, dict) else {}
    changes = settlement.get("irreversible_changes")
    lines = [
        str(summary or "").strip(),
        *(str(item).strip() for item in (changes if isinstance(changes, list) else [])),
        str(settlement.get("closing_state") or "").strip(),
    ]
    lines = list(dict.fromkeys(line for line in lines if line))
    return "【本章结算（前一步从同一段正文得出；逐条对照，不要漏掉，也不要写出正文没有的事）】\n- " + "\n- ".join(lines) if lines else ""


def _asked_of(stage: MemoryStage, shared_context: str) -> bool:
    """Whether a stage that only some chapters need is asked of this one."""
    return not stage.when or len(re.findall(stage.when, shared_context.rpartition("本章正文：")[2])) >= SPOKEN_OF


def _trim_to_caps(stage: MemoryStage, result: dict[str, Any], caps: dict[str, int]) -> dict[str, Any]:
    limits = {
        "facts": caps.get("facts"), "marks": caps.get("marks"), "description_updates": caps.get("descriptions"),
        "character_updates": caps.get("characters"), "plot_threads": caps.get("threads"),
        "timeline": caps.get("timeline"), "relationship_updates": caps.get("relations"),
        "continuity_notes": caps.get("notes"),
        "item_updates": caps.get("items"), "injury_updates": caps.get("injuries"),
        "matters": caps.get("matters"), "minor_people": caps.get("people"),
    }
    picked: dict[str, Any] = {}
    for key in stage.fields:
        if key not in result:
            continue
        value = result[key]
        limit = limits.get(key)
        if isinstance(value, list) and limit:
            if key == "matters":
                # An answer about an old matter never crowds out a new one, or the other way round.
                value = [item for item in value if not unchanged(item)]
                known = [item for item in value if isinstance(item, dict) and str(item.get("id", "") or "").strip()]
                value = [*known, *[item for item in value if item not in known][:limit]]
            else:
                value = value[: max(limit, 1)]
        picked[key] = value
    return picked


async def extract_staged_memory(
    settings: dict[str, Any],
    shared_context: str,
    state_blocks: dict[str, str],
    *,
    completion: StructuredCompletion,
    stages: tuple[MemoryStage, ...] = MEMORY_STAGES,
    deadline: float | None = None,
    only: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Run every stage and merge the results.

    ``only`` restricts extraction to the named stages (used to repair the
    stages that failed on an earlier pass).  The core stage is then mandatory
    only when it is selected.

    ``deadline`` is an absolute ``time.monotonic()`` value (defaults to the
    one set by :func:`memory_time_budget`).  Each call is bounded by the
    remaining time; optional stages that cannot start or finish in time are
    reported in ``failed_stages`` and the completed stages are returned.

    ``shared_context`` contains the protocol and chapter text and is sent as
    an identical first user message for every stage.  ``state_blocks`` maps a
    stage's ``state_keys`` to rendered prior state; its ``settled`` block stands
    in for the core stage when a repair runs without it.

    Raises the core stage's exception when the mandatory stage cannot be
    recovered, so callers can apply their existing local fallback.
    """
    merged: dict[str, Any] = {key: [] for key in ARRAY_FIELDS}
    merged["scene_settlement"] = {}
    warnings: list[str] = []
    report: list[dict[str, Any]] = []
    if deadline is None:
        deadline = memory_deadline()
    if only is not None:
        selected = {str(name) for name in only}
        stages = tuple(stage for stage in stages if stage.name in selected)
    stages = tuple(stage for stage in stages if _asked_of(stage, shared_context))

    def remaining() -> float | None:
        return None if deadline is None else deadline - time.monotonic()

    async def run(stage: MemoryStage) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
        """``(fields, warnings, report)`` of one stage; raises only when a required stage is lost."""
        caps = dict(stage.caps)
        attempts = 0
        last_error: Exception | None = None
        left = remaining()
        if left is not None and left < MIN_STAGE_SECONDS and not stage.required:
            return {}, [f"{stage.label}因记忆提取时间预算用尽而跳过，本阶段暂不更新"], {
                "stage": stage.name, "status": "skipped", "attempts": 0, "error": "time_budget_exhausted",
            }
        while attempts < 3:
            left = remaining()
            if left is not None and left <= 0 and attempts:
                last_error = asyncio.TimeoutError("记忆提取时间预算用尽")
                break
            attempts += 1
            state = "\n".join(
                state_blocks.get(key, "") for key in stage.state_keys if state_blocks.get(key)
            )
            if stage.settled:
                known = settled_block(merged.get("summary"), merged["scene_settlement"]) or state_blocks.get("settled", "")
                state = "\n".join(part for part in (state, known) if part)
            instruction = (
                f"【当前阶段：{stage.label}】\n"
                + (f"{state}\n" if state else "")
                + "只返回以下结构的严格 JSON：\n"
                + stage.schema.format(kinds="/".join(MOVE_KINDS), **caps)
            )
            call_timeout = 180.0 if left is None else max(1.0, min(180.0, left))
            try:
                pending = completion(
                    settings,
                    [
                        {"role": "system", "content": MEMORY_STAGE_SYSTEM_PROMPT},
                        {"role": "user", "content": shared_context},
                        {"role": "user", "content": instruction},
                    ],
                    temperature=0.15 if attempts == 1 else 0.1,
                    max_tokens=stage.max_tokens,
                    timeout_seconds=call_timeout,
                    validate=_stage_validator(stage),
                    # A list that did not fit gets room for all of it: made to fit, it loses what moved least.
                    token_ceiling=stage.max_tokens * 2,
                    workload="extraction",
                    schema=memory_stage_schema(stage.fields),
                    **({"think": stage.think} if stage.think else {}),
                )
                # structured_completion retries internally; bound the whole call.
                result, noted = (
                    await pending if left is None else await asyncio.wait_for(pending, call_timeout)
                )
            except (ContextBudgetError, ModelContentFilteredError) as exc:
                last_error = exc
                break
            except Exception as exc:  # noqa: BLE001 - classified below
                if not recoverable_model_error(exc):
                    raise
                last_error = exc
                left = remaining()
                if left is not None and left < MIN_STAGE_SECONDS:
                    break
                if all(value <= 1 for value in caps.values()):
                    break
                caps = _halved(caps)
                continue
            told = [f"{stage.label}：{item}" for item in noted]
            if attempts > 1:
                told.append(
                    f"{stage.label}首次输出未闭合，已按减半条目上限重新提取（上限 {caps}）"
                )
            return _trim_to_caps(stage, result, caps), told, {
                "stage": stage.name, "status": "completed", "attempts": attempts, "caps": caps,
            }
        if stage.required and last_error is not None:
            raise last_error
        detail = planning_exception_detail(last_error) if last_error is not None else ""
        return {}, [f"{stage.label}提取失败，本阶段暂不更新：{detail}"], {
            "stage": stage.name, "status": "failed", "attempts": attempts, "error": detail,
        }

    def keep(answer: tuple[dict[str, Any], list[str], dict[str, Any]]) -> None:
        fields, noted, entry = answer
        merged.update(fields)
        warnings.extend(noted)
        report.append(entry)

    # The required stage comes first: the others read what it settled, and the
    # chapter text is in the endpoint's cache by then.  They do not read each other.
    first = [stage for stage in stages if stage.required]
    for stage in first:
        keep(await run(stage))
    for answer in await all_answers(settings, [partial(run, stage) for stage in stages if stage not in first]):
        keep(answer)
    for key in ARRAY_FIELDS:
        if not isinstance(merged.get(key), list):
            merged[key] = []
    if not isinstance(merged.get("scene_settlement"), dict):
        merged["scene_settlement"] = {}
    merged["facts"] = [*marks_as_facts(merged.pop("marks")), *merged["facts"]]
    merged["continuity_notes"] = real_clashes(merged["continuity_notes"], shared_context)
    merged["summary"] = str(merged.get("summary", ""))
    merged["story_so_far"] = str(merged.get("story_so_far", ""))[:4000]
    merged["warnings"] = warnings
    merged["extraction_stages"] = report
    failed = [item["stage"] for item in report if item["status"] != "completed"]
    # Settlement must not treat the chapter as fully settled while these
    # stages' fields are missing (see memory_settlement).
    merged["failed_stages"] = failed
    merged["memory_mode"] = "staged" if not failed else "staged_partial"
    merged["fallback"] = False
    return merged


def thread_state_block(active_threads: list[dict[str, Any]], later: Sequence[dict[str, Any]] = ()) -> str:
    """Open threads for the extractor, with how many new ones this chapter may add.

    ``later`` are the ones that this chapter, read once before, or a chapter behind it has opened: only what they ask,
    or a chapter in the middle of a written book asks it under another name.
    """
    keys = ("id", "title", "tier", "status", "latest", "expected_payoff", "payoff_condition", "stakeholders")
    compact = [{key: item[key] for key in keys if item.get(key)} for item in active_threads[-50:]]
    known = [{"id": item.get("id", ""), "title": item.get("title", "")} for item in later[-50:]]
    unanswered = len(active_threads) + len(open_threads(list(later)))
    return (
        "【章前开放线索（更新时必须复用 id，不得换名复制）】\n"
        + bounded_excerpt(json.dumps(compact, ensure_ascii=False), 9000)
        + ("\n【后面的章已经记着的线索】这一章写在那些章前面。本章正文里露出来的要是同一件事，就填那一条的 id，不要换个名字另开一条：\n"
           + bounded_excerpt(json.dumps(known, ensure_ascii=False), 5000) if known else "")
        + f"\n当前有 {unanswered} 条未回收线索，本章最多新增 {new_thread_allowance(unanswered)} 条。"
    )


def build_stage_inputs(
    project: dict[str, Any], chapter_index: int, content: str
) -> tuple[str, dict[str, str]]:
    """Render ``(shared_context, state_blocks)`` for one chapter.

    Prior state is the chapter-local view (``chapter_context``): what was true
    before this chapter, never later chapters' state.
    """
    from app.story.temporal_context import chapter_context  # local: avoids an import cycle

    chapter = project.get("chapters", [])[chapter_index]
    prior = chapter_context(project, chapter_index)
    memory = prior.get("memory", {})
    active_threads = [
        item for item in memory.get("plot_threads", [])
        if isinstance(item, dict) and normalize_thread_status(item.get("status")) != "closed"
    ]
    places = {str(item.get("id", "")): place for place, item in enumerate(project.get("chapters", []))}
    later_threads = [
        item for item in project.get("memory", {}).get("plot_threads", [])
        if isinstance(item, dict) and places.get(str(item.get("chapter_id") or ""), -1) >= chapter_index and not item.get("merged_into")
        # What nobody but an earlier text of this chapter has asked goes with that text.
        and places.get(str(item.get("last_chapter_id") or ""), -1) > chapter_index
    ]
    people = who_is_who(project)
    one_name = "写人名一律用括号前的名字，正文里用的是别的叫法也一样。\n" if "（也叫" in people else ""
    shared_context = (
        "【提取协议】\n"
        f"当前是第 {chapter_index + 1} 章。下面“本章正文”是唯一事件证据；计划、旧状态和线索表只用于识别增量，绝不能当成本章已经发生。\n"
        "【当前章节】\n"
        f"章节：{chapter.get('title', '')}\n"
        f"已有角色：{people}\n{one_name}"
        f"本章计划：{json.dumps(plan_itself(chapter.get('plan')), ensure_ascii=False)}\n"
        "本章正文：\n"
        f"{bounded_excerpt(content, 18000)}"
    )
    if wrong := standing_errors(chapter):
        shared_context += (
            "\n【审校确认本章写错的地方】写错的说法不要记进摘要、事实、状态和任何台账，照“应当以这句为准”的说法记：\n- "
            + "\n- ".join(error_line(item) for item in wrong)
        )
    grounds = render_core_facts(prior, chapter_index + 1)
    state_blocks = {
        "story_so_far": f"【已有全书滚动进展】\n{memory.get('story_so_far', '')}",
        "characters": "【章前人物权威状态】\n" + bounded_excerpt(
            json.dumps(prior.get("characters", []), ensure_ascii=False), 9000
        ),
        "facts": (
            f"【全书的底（正文里和它相反的说法是写错了，不要记成事实；人物的误会和谎话记作 rumor）】\n{grounds}\n" if grounds else ""
        ) + "【章前权威事实（更新事实时保留来源，替换时填写 supersedes_id）】\n" + bounded_excerpt(
            json.dumps(memory.get("facts", [])[-80:], ensure_ascii=False), 7000
        ),
        "plot_threads": thread_state_block(active_threads, later_threads),
        "relationships": "【章前动态关系】\n" + bounded_excerpt(
            json.dumps(memory.get("relationships", [])[-50:], ensure_ascii=False), 5000
        ),
        "objects": "【章前道具与伤势状态】\n" + (render_continuity_state(prior, chapter_index, content) or "暂无记录"),
        "matters": f"【本章日期】{chapter_day(prior, chapter_index) or '没有写明'}\n【前面没办完的事】\n" + (
            render_matters(prior, chapter_index, chapter_day(prior, chapter_index), content, codes=True) or "暂无记录"
        ),
        "minor_people": "【已经出过场的配角】\n" + (render_minor_people(prior, chapter_index, content, 20) or "暂无记录"),
        "marks": "【前面定下的】\n" + ("\n".join(
            f"- {item['text']}" for item in memory.get("facts", [])
            if isinstance(item, dict) and MARK in (item.get("tags") or []) and item.get("active", True) is not False
        )[-3000:] or "暂无记录"),
    }
    return shared_context, state_blocks


def _sentences(text: str) -> list[str]:
    return [
        item.strip()
        for item in re.split(r"(?<=[。！？!?])|\n+", text)
        if item.strip()
    ]


def local_memory_result(
    project: dict[str, Any], chapter: dict[str, Any], content: str, reason: str
) -> dict[str, Any]:
    sentences = _sentences(content)
    selected = []
    for item in sentences[:2] + sentences[-3:]:
        if item not in selected:
            selected.append(item)
    summary = "".join(selected)[:500]
    old = str(project.get("memory", {}).get("story_so_far", "")).strip()
    addition = f"{chapter.get('title', '本章')}：{summary}"
    story_so_far = "\n".join(item for item in (old, addition) if item)[-4000:]
    return {
        "summary": summary,
        "story_so_far": story_so_far,
        "character_updates": [],
        "facts": [],
        "plot_threads": [],
        "timeline": [],
        "description_updates": [],
        "continuity_notes": [
            f"AI记忆提取未完成，仅生成了保守的本地基础摘要；人物状态、事实、"
            f"伏笔和时间线未自动推断，请按需手工补充。原因：{reason}"
        ],
        "fallback": True,
        "warnings": [f"已使用本地基础记忆。原因：{reason}"],
    }


CHAPTER_MEMORY_COMPACT_PROMPT = """你是长篇小说的状态观察员。上一轮完整记忆结构对当前模型过重。现在执行“最小事实包”恢复，只保留摘要、最重要事实、人物章末状态和场景结算。
只根据“本章正文”取证；旧状态和计划仅用于判断什么是新增，绝不能当作已发生事实。内容宁少勿猜。必须先闭合 JSON，不要解释。
返回严格 JSON：
{
  "summary":"80-160字因果摘要，只写本章关键选择、结果和结尾状态，每个人都写名字，不写他、她",
  "facts":[{"text":"以后必须保持一致的一条原子事实，不超过45字","tags":["人物或地点，最多3个"],"importance":1,"confidence":"confirmed或suspected","visibility":"objective/private/rumor","evidence":"正文连续原句8-30字"}],
  "character_updates":[{"name":"人物","state":"章末新状态，不超过35字","location":"章末地点，不超过20字","knowledge_gain":"本章新增知情，不超过35字","evidence":"正文连续原句8-30字"}],
  "scene_settlement":{"goal_achieved":"yes/partial/no","irreversible_changes":["最多2条"],"open_questions":["最多2条"],"closing_state":"不超过60字"}
}
facts 最多4项、character_updates 最多3项；没有可靠证据就输出空数组。不要输出 story_so_far、关系、时间线、伏笔、描写账本或连续性备注字段。evidence 必须逐字来自正文。不要输出 Markdown。"""
