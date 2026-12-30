"""ConStory-style focused critics.

The single critic received ~14k tokens of mixed context and returned at most
four issues, mostly unverifiable.  ConStory-Bench (ACL 2026 Findings) groups
long-form consistency errors into five families; each family needs different
evidence.  Here every family gets its own small checker that sees only the
context it needs plus the numbered draft (the same evidence-ID protocol as the
single critic), and the results are merged into the existing audit format.

The draft is sent as the first user message of every checker so endpoints
with prefix caching reuse it across the checkers.
"""
from __future__ import annotations

import hashlib
import re
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from app.llm.budget import estimate_tokens
from app.llm.json_schemas import _ISSUE, object_schema
from app.llm.providers import settings_for_workload
from app.llm.structured_output import CHECK, reasons_first
from app.llm.together import all_answers, is_roomy
from app.review.in_hearing import listen
from app.review.page_reading import PROOF, Change, changes, page_messages, page_ranges, proof_findings, seam_messages, stood_here
from app.review.same_findings import come_back, merge_same, without_the_rest
from app.review.second_look import second_look
from app.story.evidence import (
    PENALTIES,
    _parse_ids,
    _resolve_ids,
    apply_contradiction_conditions,
    bind_evidence,
    downgrade_self_cleared,
    penalty_total,
    split_draft_units,
    verify_quote,
)
from app.story.memory import nearness

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]


@dataclass(frozen=True)
class Checker:
    key: str
    label: str
    focus: str
    blocks: tuple[str, ...]


CHECKERS: tuple[Checker, ...] = (
    Checker(
        "character", "人物记忆与能力",
        "人物是否使用了不该知道的信息、忘记已知的事、说话方式或人格核心漂移、能力突然增强或丢失已掌握的技能、关系态度无铺垫突变。"
        "逐条对照出场人物的“设定（不可改写）”和“绝不可写偏”：识字与否、伤残、年龄、职务、年数、亲属和手下关系写得与它相反，一律报 high，"
        "没有卡片的配角也一样：同一个名字前后不是同一个人、身份或手下关系变了，报 medium；"
        "人物说起自己的来历、年头、什么时候来的、从前经没经手过一件事，和设定或前文对不上，正文又没有让读者看出他在瞒人，报 medium；"
        "authority_evidence 抄写那句设定。",
        ("characters", "epistemic", "relationships"),
    ),
    Checker(
        "facts", "事实细节",
        "外貌与可变外观、人名/称谓/地名写法、数量与数字、道具归属与状态、伤势是否与既有事实或人物设定矛盾；"
        "正文写到“不能写反的底”里的任何一条而说反了（谁早谁晚、谁对谁错、差多少、一个数字指的是什么），或者还没到揭开的章就说破了，"
        "一律报 high，authority_evidence 抄写那一条；"
        "把一样东西的数目安到另一样东西上，或者隔了几天重新量、重新数的结果和上次一字不差，报 low；"
        "快慢、早晚、多少这类说法前后是否自相矛盾，挨着的两三句也要对；同一件东西、同一个人在本章里先后写在两个地方，中间没有拿起、放下、走动；挨个数下去的数目倒退或跳了号；同一个动作做了两遍、前面说已经画押后面又说不画押、走开的人没有回来却又在场说话、讲定的事换个说法又讲定一遍，都算。"
        "“正文提到的往事”用 recall_status 逐条作答；列出的原文里没有这件事，别处的资料也没有，报 medium，"
        "authority_evidence 抄写最接近的那句原文；以及是否原样复用近期显著描写。",
        ("grounds", "characters", "facts", "continuity_state", "matters", "recalls", "description_ledger"),
    ),
    Checker(
        "pov", "视角与语气",
        "叙事视角是否越界（限知视角写出他人内心或未见之事）、人称是否混乱、整体语气与本书叙事策略是否一致；开头是否自然承接已有正文结尾；"
        "一样东西的来历、含意，要数过、问过才知道的数目，视角人物还没有听说、当场也看不出来，叙述就替他说破了，报 low"
        "（合同里列为事实只说明它是真的，不说明他知道）。",
        ("narrative", "existing_tail"),
    ),
    Checker(
        "timeline", "时间线、因果与弃坑",
        "事件时间先后与已知时间线是否矛盾；正文里的还剩几天、几天前、昨天、第几夜、限期、活计办到哪一步，逐个和“日子与没办完的事”核对，"
        "那里的天数是程序算好的，对不上就报 medium，authority_evidence 抄写那一行；夜里的事写着白天的时辰、白天的事写着夜里的时辰，也报 medium；"
        "因果是否成立、是否完成章节合同里的任务、是否提前写出后续事件；"
        "合同里的目标或转折在正文里完全没有发生时报 high，authority_evidence 抄写合同原句，"
        "evidence_ids 指向正文中最接近的句子；"
        "只有合同里列为任务的伏笔才算本章应推进，其余没写到不是问题；是否违规提前回收伏笔；若列出上章钩子，逐条判断承接情况。",
        ("route", "matters", "facts", "threads", "hooks"),
    ),
    Checker(
        "world", "世界规则与地理",
        "是否违反本书不可违背规则、世界书设定、能力体系限制、地理位置与移动距离、时代制度与器物；"
        "东西的轻重大小合不合常理：一个人拿不拿得动，一只匣子、一只袖子装不装得下，差得离谱时报 medium。",
        ("rules", "world"),
    ),
)

# Runs only when the chapter is a debate / confrontation scene (the editorial
# route then fills the ``debate`` block); ordinary chapters never pay for it.
DEBATE_CHECKER = Checker(
    "debate", "交锋强度",
    "对手每条最强论点是否以完整、有力的形式出现（不得被削弱成稻草人或一句带过）；主角是否靠一句对方无法回应的现代金句、"
    "超时代概念或作者替对手失语取胜；对手是否抓住主角软肋反击；胜负是否由利益、权力与裁决者的考量决定并让主角付出代价；"
    "是否出现对手当场折服、纳头便拜、众人齐声叫好之类降智收场。",
    ("debate", "characters"),
)
ALL_CHECKERS: tuple[Checker, ...] = (*CHECKERS, DEBATE_CHECKER)

# Needs the whole text of the last chapters and nothing else, so it is always
# asked on its own, beside the others: ledgers hold what somebody thought worth
# writing down, the reader remembers the page.
NEAR_CHECKER = Checker(
    "near", "和前两章接不接",
    "下面是读者刚读完的原文，接着就读这一份草稿。你是记性最好的那种读者，只找两类问题，先报要紧的。\n"
    "一类是接不上：东西在谁手里、放在哪里、坏没坏、有几件；人在哪里、谁在场、谁已经走了；哪只手伤了、好到哪一步；"
    "哪句话是谁说的、哪件事是谁做的；说定的话、约好的日子、欠的数目；谁已经知道、谁还不知道；彼此怎么称呼。"
    "原文写得清清楚楚，草稿写成另一样，中间又没有交代怎么变的，报 medium，authority_evidence 抄原文里的那一句。\n"
    "一类是又来一遍：原文里演过、讲过、算过的事，草稿又从头来一遍（回忆、解释、算账、盘问、劝说），读者没有得到一点新东西，"
    "报 medium，message 以“又来一遍”开头；同一个比喻、同一句话、同一个手势又拿来写同样的意思，报 low。"
    "authority_evidence 抄原文里的那一句，evidence_ids 列出草稿里重复的几句，suggestion 写删成半句，或者换成什么。\n"
    "只提到一句、接着用它往前走一步，不算又来一遍；一个人的口头禅、手艺上的动作、天天要做的活，不算重复。",
    ("near",),
)


def active_checkers(blocks: dict[str, str]) -> tuple[Checker, ...]:
    """The five consistency checkers, plus the debate checker when it has context."""
    return ALL_CHECKERS if str(blocks.get("debate", "") or "").strip() else CHECKERS


# Shared by every checker so system + draft form one cacheable prefix; the
# checker's own focus and context follow in the last message.
CHECKER_SYSTEM = """你是长篇小说一致性审计组的成员。每次只负责最后一条消息指定的类别，不检查未指定的类别，不因个人文风偏好报错。
人物没有表现你期待的情绪、或采用不同但合理的写法，都不是错误。
只报告你确认存在的问题：若分析后认为并不矛盾、只是可以更好、或只想提醒后文注意，就不要输出该条。
穿越、重生题材中，穿越者本人随身带来的现代衣物器物、口音、知识和内心里的现代概念不是时代错误；只有当时的人或叙述把现代事物写成当时常见之物时才算。
严重度：high=与权威事实明确矛盾或泄露被禁止的真相；medium=有较强证据表明可能断裂；low=轻微问题。
判定“矛盾”须同时满足三条：前文或设定明确说过（写进 authority_evidence）；本稿对同一人物/物件在同一时间点说法相反（用 evidence_ids 指出）；本稿没有交代变化的过渡叙述（transition 写“无”；若有，写出那句过渡并改报 low 或不报）。成长、揭秘、伤愈等有交代的变化不是矛盾。
候选草稿每句前有编号，如 [P3-S2]。每个问题必须在 evidence_ids 里给出 1-3 个真实存在的句子编号（连续多句写 "P3-S2~P3-S4"）；evidence 只可选填不超过30字的逐字摘录。
单一类别最多返回3个问题，多类别合并审计最多8个；message 不超过60字，suggestion 不超过40字。没有问题就返回空数组。
多类别合并审计时每个问题须用 checker 字段写明类别代号。若最后一条消息列出了带编号的章末钩子，用 hook_status 逐条给出 paid/advanced/ignored；没有钩子就省略。若最后一条消息的章节合同列出 C1、C2 等任务，用 contract_status 逐项回答 done/partial/missing，done 和 partial 要给出能证明的句子编号，partial 再用 lacks 写出缺的是哪一件；没有合同就省略。
合同里列出 F1、F2 等不能写错的事实时，先用 fact_status 逐条核对：在正文里找到写到它的句子，把正文的说法（数目、日期、名字、东西在谁手里、放在哪）抄进 draft_says，再和这一条比。
有一处说得不一样，正文又没有写出它是怎样变的，就是 broken，并给出句子编号；对得上，或者正文写出了变化的经过，是 kept；正文没有写到是 absent。broken 的不必在 issues 里再报一遍。
“正文提到的往事”列出 R1、R2 等句子时，用 recall_status 逐条核对：正文说那时是谁、在哪、怎么做的、对谁说的、多少，抄进 draft_says；下面那几句前文原文里，同一件事是谁、在哪、怎么做的，抄进 source_says；然后比这两句。句子数到纸上第几行、第几页的，比同一张纸的同一处写着什么、是全的还是残的；前文说的是另一张纸，是 unclear。
有一样不同（换了人、换了动作、先后颠倒、数目或日子不对）就是 different；样样对得上是 same；那几句原文说的不是这件事是 unclear。前文已经写定，合同里照样写错了也算 different。different 的不必在 issues 里再报一遍。
只输出 JSON：{"fact_status":[{"id":"F1","draft_says":"正文的说法，不超过20字","status":"kept/broken/absent","evidence_ids":["P3-S2"]}],"recall_status":[{"id":"R1","draft_says":"正文说谁做了什么，不超过20字","source_says":"前文里谁做了什么，不超过20字","status":"same/different/unclear"}],"issues":[{"checker":"类别代号（仅合并审计）","severity":"high/medium/low","message":"具体问题","suggestion":"最小修复建议","evidence_ids":["P3-S2"],"evidence":["可选摘录"],"authority_evidence":"对应设定或历史事实","transition":"无/过渡句","reason":"为何冲突"}],"hook_status":[{"id":"H1a2b3c4d","status":"paid/advanced/ignored"}],"contract_status":[{"id":"C1","status":"done/partial/missing","lacks":"partial 才写：没有写到的那一件","evidence_ids":["P3-S2"]}]}"""

BLOCK_LABELS = {
    "grounds": "不能写反的底",
    "characters": "人物状态",
    "epistemic": "人物与读者知情边界",
    "relationships": "动态关系状态",
    "facts": "相关历史事实",
    "continuity_state": "物品与伤势状态",
    "matters": "日子与没办完的事（天数由程序按日期算好）",
    "recalls": "正文提到的往事，和前文最接近的原文",
    "description_ledger": "近期已经用过的显著描写",
    "narrative": "叙事策略与视角",
    "existing_tail": "当前章节已有正文结尾",
    "route": "章节合同（写手收到的是同一份）",
    "threads": "伏笔与暗线治理议程",
    "rules": "本书不可违背规则",
    "world": "相关世界书设定",
    "hooks": "章末钩子承接",
}
# Optional blocks kept out of BLOCK_LABELS so callers that fill every label do
# not switch on conditional checkers by accident.
OPTIONAL_BLOCK_LABELS = {"debate": "本章交锋结构", "near": "前两章原文"}


def _block_label(key: str) -> str:
    return BLOCK_LABELS.get(key) or OPTIONAL_BLOCK_LABELS.get(key, key)

# Per-block character caps keep every checker small for local models.
BLOCK_CAPS = {
    "grounds": 900,
    "characters": 2600, "epistemic": 2400, "relationships": 1200,
    "facts": 2400, "continuity_state": 1000, "matters": 1000, "recalls": 1200, "description_ledger": 1000,
    "narrative": 900, "existing_tail": 900, "route": 2600, "threads": 2200,
    "rules": 2200, "world": 1800, "hooks": 900, "debate": 1800, "near": 4000,
}
# The merged low-risk checker sees every block at roughly half size.
MERGED_CAP_SHARE = 0.5
# A cloud model reads far more than this without losing anything: cutting the
# cast to a few hundred characters is what let contradictions pass unseen.
CLOUD_CAP_FACTOR = 2.5
MERGED_MAX_ISSUES = 8


_HOOK_STATUS = {
    "type": "array",
    "items": object_schema(
        {"id": {"type": "string"}, "status": {"type": "string", "enum": ["paid", "advanced", "ignored"]}},
    ),
}
_CONTRACT_STATUS = {
    "type": "array",
    "items": object_schema(
        {
            "id": {"type": "string"},
            "status": {"type": "string", "enum": ["done", "partial", "missing"]},
            "lacks": {"type": "string"},
            "evidence_ids": {"type": "array", "items": {"type": "string"}},
        },
        ["id", "status"],
    ),
}
_FACT_STATUS = {
    "type": "array",
    "items": object_schema(
        {
            "id": {"type": "string"},
            "draft_says": {"type": "string"},
            "status": {"type": "string", "enum": ["kept", "broken", "absent"]},
            "evidence_ids": {"type": "array", "items": {"type": "string"}},
        },
        ["id", "status"],
    ),
}
_RECALL_STATUS = {
    "type": "array",
    "items": object_schema(
        {
            "id": {"type": "string"},
            "draft_says": {"type": "string"},
            "source_says": {"type": "string"},
            "status": {"type": "string", "enum": ["same", "different", "unclear"]},
        },
        ["id", "status"],
    ),
}
CHECKER_SCHEMA = object_schema(
    {
        "fact_status": _FACT_STATUS,
        "recall_status": _RECALL_STATUS,
        "issues": {"type": "array", "items": _ISSUE, "maxItems": 3},
        "hook_status": _HOOK_STATUS,
        "contract_status": _CONTRACT_STATUS,
    },
    ["issues"],
)
_MERGED_ISSUES = {
    "type": "array",
    "items": {
        **_ISSUE,
        "properties": {
            **_ISSUE["properties"],
            "checker": {"type": "string", "enum": [item.key for item in ALL_CHECKERS]},
        },
    },
    "maxItems": MERGED_MAX_ISSUES,
}
MERGED_SCHEMA = object_schema(
    {
        "fact_status": _FACT_STATUS,
        "recall_status": _RECALL_STATUS,
        "issues": _MERGED_ISSUES,
        "hook_status": _HOOK_STATUS,
        "contract_status": _CONTRACT_STATUS,
    },
    ["issues"],
)
# The same reading in two: what may be wrong, and the lists that are answered line by line.
SEARCH_SCHEMA = object_schema({"issues": _MERGED_ISSUES}, ["issues"])
LISTS_SCHEMA = object_schema(
    {
        "fact_status": _FACT_STATUS,
        "recall_status": _RECALL_STATUS,
        "contract_status": _CONTRACT_STATUS,
        "hook_status": _HOOK_STATUS,
        "issues": {**_MERGED_ISSUES, "maxItems": 2},
    },
    [],
)


# Rendered most relevant first, so what does not fit is cut from the end.
RANKED_BLOCKS = {
    "grounds", "characters", "relationships", "continuity_state", "matters", "recalls", "description_ledger", "world", "rules",
}


def block_cap(key: str, *, roomy: bool = False, merged: bool = False) -> int:
    """Characters one context block may use; ``roomy`` for cloud models."""
    size = BLOCK_CAPS.get(key, 1500)
    if roomy:
        return int(size * CLOUD_CAP_FACTOR)
    return int(size * MERGED_CAP_SHARE) if merged else size


def _block(blocks: dict[str, str], key: str, *, roomy: bool, merged: bool) -> str:
    text, limit = str(blocks.get(key, "") or "").strip(), block_cap(key, roomy=roomy, merged=merged)
    if key in RANKED_BLOCKS and len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        return text[: cut if cut > limit // 2 else limit] + "\n……（其余从略）"
    return _bounded(text, limit)


def _bounded(text: str, limit: int) -> str:
    text = str(text or "").strip()
    if len(text) <= limit:
        return text
    head = int(limit * 0.6)
    return text[:head] + "\n……（中段省略）……\n" + text[-(limit - head):]


def checker_messages(
    checker: Checker, blocks: dict[str, str], numbered_draft: str, *, roomy: bool = False
) -> list[dict[str, str]] | None:
    """Messages for one checker, or ``None`` when it has no context to check against."""
    parts = []
    for key in checker.blocks:
        content = _block(blocks, key, roomy=roomy, merged=False)
        if content:
            parts.append(f"【{_block_label(key)}】\n{content}")
    if not parts and checker.key != "pov":
        return None
    return [
        {"role": "system", "content": CHECKER_SYSTEM},
        {"role": "user", "content": f"【候选草稿（每句前为证据编号）】\n{numbered_draft}"},
        {
            "role": "user",
            "content": (
                f"【本轮只负责：{checker.label}】\n检查：{checker.focus}\n\n"
                + ("\n\n".join(parts) or "（无额外权威上下文，仅依据草稿自身检查）")
            ),
        },
    ]


def merged_messages(
    blocks: dict[str, str], numbered_draft: str, *, roomy: bool = False
) -> list[dict[str, str]]:
    """One low-risk checker covering all five families with a compact context.

    System and draft messages are identical to the focused checkers', so an
    escalation to the full set reuses the cached prefix.
    """
    checkers = active_checkers(blocks)
    focus = "\n".join(f"- {checker.key}（{checker.label}）：{checker.focus}" for checker in checkers)
    parts = []
    seen: set[str] = set()
    for checker in checkers:
        for key in checker.blocks:
            if key in seen:
                continue
            seen.add(key)
            content = _block(blocks, key, roomy=roomy, merged=True)
            if content:
                parts.append(f"【{_block_label(key)}】\n{content}")
    return [
        {"role": "system", "content": CHECKER_SYSTEM},
        {"role": "user", "content": f"【候选草稿（每句前为证据编号）】\n{numbered_draft}"},
        {
            "role": "user",
            "content": (
                f"{_ALL_FAMILIES}\n" + focus + "\n\n"
                + ("\n\n".join(parts) or "（无额外权威上下文，仅依据草稿自身检查）")
            ),
        },
    ]


# One reader was given four lists to answer line by line, the ledgers of the whole
# book and six kinds of faults to look for, all at once.  In fourteen of
# thirty-nine readings he thought until there was no room left to answer in, and
# what he said the third time he said without thinking.  So a reader who thinks
# first gets the lists alone, and another one everything that may be wrong.
LIST_BLOCKS = ("route", "hooks", "recalls")
LISTS_TASK = """【本轮为合并审计之一：只答清单】
下面资料里编了号的条目，回到正文里找到写到它的那一句，一条一条回答；没有列出的种类就省略：
- F 开头的是不能写错的事实，用 fact_status；
- R 开头的是正文提到的往事，用 recall_status；
- C 开头的是章节任务，用 contract_status；任务里写了好几件事的一件一件对，判 partial 的，用 lacks 照任务的原话抄下没有写到的那一件。“目标”“转折”“一步一步写出来”里的事，正文只用一句话交代了结果、看不见谁怎样做的，也算没有写到；
- H 开头的是上章钩子，用 hook_status。
别的毛病另有人找。issues 只写一种：合同里的目标或转折在正文里完全没有发生，报 high，checker 写 timeline，authority_evidence 抄写合同原句，evidence_ids 指向正文中最接近的句子。

"""
_ALL_FAMILIES = "【本轮为合并审计，负责以下全部类别】"
_SEARCH_ONLY = "【本轮为合并审计之二：只找写错的地方，负责以下全部类别】"
_LISTS_APART = "资料里编了号的清单（F、R、C、H）另有人逐条回答：fact_status、recall_status、contract_status、hook_status 都不用写，只写 issues。\n"
_PORTION = (
    "\n\n【这一章几个人分着读】你负责第 {first} 段到第 {last} 段（P{first} 到 P{last}），逐句去和资料、和全章对照；其余各段另有人负责，"
    "你只拿来对照，不必逐句检查。两处对不上，有一处在你负责的段里就由你报。"
)


def list_messages(
    blocks: dict[str, str], numbered_draft: str, *, roomy: bool = False
) -> list[dict[str, str]] | None:
    """The numbered lists of the merged checker alone, or ``None`` when nothing is numbered."""
    parts = {key: content for key in LIST_BLOCKS if (content := _block(blocks, key, roomy=roomy, merged=True))}
    if not (
        "hooks" in parts or _facts_to_check(blocks) or _recalls_to_check(blocks) or _TASK_LINE.search(str(blocks.get("route", "") or ""))
    ):
        return None
    return [
        {"role": "system", "content": CHECKER_SYSTEM},
        {"role": "user", "content": f"【候选草稿（每句前为证据编号）】\n{numbered_draft}"},
        {"role": "user", "content": LISTS_TASK + "\n\n".join(f"【{_block_label(key)}】\n{content}" for key, content in parts.items())},
    ]


# Rid of the lists, he still thought five hard chapters out of ten to the last word he
# had room for.  Every sentence is held against the whole ledger, so half the sentences
# are half the work; how much there is to compare with does not shrink, nor may it.
# It is the sentences that count, though: with sixty to eighty of them one reader in four
# still came to no answer and was asked again, with fewer than sixty one in fourteen.
SEARCHED_AT_ONCE = 2400
SENTENCES_AT_ONCE = 50


def search_portions(numbered_draft: str) -> list[tuple[int, int]]:
    """First and last paragraph of what each reader answers for, shared out by length."""
    paragraphs = [
        (int(match.group(1)), len(line)) for line in numbered_draft.splitlines() if (match := re.match(r"\[P(\d+)-S\d+\]", line))
    ]
    total = sum(length for _number, length in paragraphs)
    sentences = len(re.findall(r"\[P\d+-S\d+\]", numbered_draft))
    shares = min(len(paragraphs), max(-(-total // SEARCHED_AT_ONCE), -(-sentences // SENTENCES_AT_ONCE)))
    if shares < 2:
        return []
    portions: list[tuple[int, int]] = []
    first, read = paragraphs[0][0], 0
    for place, ((number, length), (following, its_length)) in enumerate(zip(paragraphs, paragraphs[1:], strict=False), 1):
        read += length
        left = shares - len(portions) - 1
        if left and (total * (len(portions) + 1) / shares - read < its_length / 2 or len(paragraphs) - place == left):
            portions.append((first, number))
            first = following
    return [*portions, (first, paragraphs[-1][0])]


def search_messages(
    blocks: dict[str, str], numbered_draft: str, *, roomy: bool = False, portion: tuple[int, int] | None = None,
) -> list[dict[str, str]]:
    """The merged checker without its lists; with ``portion``, for these paragraphs only."""
    messages = merged_messages(blocks, numbered_draft, roomy=roomy)
    body = messages[-1]["content"].replace(f"{_ALL_FAMILIES}\n", f"{_SEARCH_ONLY}\n{_LISTS_APART}", 1)
    if portion:
        # At the very end, so that everything before it is one and the same text for all of them.
        body += _PORTION.format(first=portion[0], last=portion[1])
    return [*messages[:-1], {"role": "user", "content": body}]


def estimate_focused_tokens(blocks: dict[str, str], numbered_draft: str) -> int:
    total = 0
    for checker in active_checkers(blocks):
        messages = checker_messages(checker, blocks, numbered_draft)
        if messages:
            total += estimate_tokens("\n".join(item["content"] for item in messages))
    return total


def _validate_checker(result: dict[str, Any]) -> None:
    if not isinstance(result.get("issues", []), list):
        raise ValueError("字段 issues 必须是数组")
    for issue in result.get("issues", []):
        if not isinstance(issue, dict):
            raise ValueError("审计问题必须是对象")
        if issue.get("severity") in {"high", "medium"} and not (issue.get("evidence_ids") or issue.get("evidence")):
            raise ValueError("严重审计问题必须提供 evidence_ids 句子编号或逐字引文")


# ---------------------------------------------------------------------------
# Revision re-audit = verification
#
# The refinement loop audits the same chapter again after every revision.  A
# fresh full audit re-reads the whole chapter and invents new nitpicks, so the
# score never converges.  When the new draft is a small revision of the last
# audited one, the re-audit instead
#
# 1. verifies every previously reported issue (resolved/partially/unresolved)
#    in one model call, and
# 2. checks only the changed/new sentences for new problems (issues whose
#    evidence lies outside the changed sentences are dropped).
#
# The memory is process-local on purpose: after a restart, for a non-revision,
# or when too much changed, the audit is a full one again.
# ---------------------------------------------------------------------------
REVISION_SIMILARITY = 0.5
# A revision that rewrites more than this share of sentences gets a full audit.
CHANGED_SHARE_FULL_RERUN = 0.35
# After this many consecutive verification rounds the next audit is full, so
# accumulated small edits cannot drift arbitrarily far from the last full read.
MAX_VERIFY_CHAIN = 3
# Audits of the same chapter kept besides the last one.
EARLIER_RUNS = 2
_RUN_MEMORY_LIMIT = 256
_last_runs: OrderedDict[str, dict[str, Any]] = OrderedDict()
# Authority blocks that do not depend on the draft text.  facts / epistemic /
# world / threads are retrieved with the draft as the query and legitimately
# shift between revisions, so they do not invalidate a verification.
STABLE_CONTEXT_KEYS = (
    "characters", "relationships", "continuity_state", "description_ledger", "narrative",
    "existing_tail", "route", "rules", "hooks", "debate",
)
VERIFY_STATUSES = ("resolved", "partially", "unresolved")
_DOWNGRADE = {"high": "medium", "medium": "low", "low": "low"}


def _draft_similarity(left: str, right: str) -> float:
    from app.review.manuscript_quality import _similarity

    return _similarity(left, right)


def _context_hash(blocks: dict[str, str], keys: tuple[str, ...] | None = None) -> str:
    selected = sorted(keys if keys is not None else blocks)
    canonical = "\x1f".join(f"{key}\x1e{blocks.get(key, '')}" for key in selected)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _compact_sentence(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def changed_units(old: str, new: str) -> list[tuple[str, str]]:
    """``(evidence_id, sentence)`` of sentences in ``new`` that ``old`` lacks."""
    old_set = {_compact_sentence(sentence) for _id, _start, sentence in split_draft_units(old)}
    return [
        (unit_id, sentence)
        for unit_id, _start, sentence in split_draft_units(new)
        if _compact_sentence(sentence) not in old_set
    ]


def _revision_changes(
    previous: dict[str, Any] | None, draft: str, blocks: dict[str, str] | None
) -> list[tuple[str, str]] | None:
    """Changed sentences when ``draft`` is a small revision of the last audit, else ``None``."""
    if not previous:
        return None
    if hashlib.sha256(draft.encode("utf-8")).hexdigest() == previous["draft_hash"]:
        return None  # same text audited again on purpose: give a full answer
    if blocks is not None and previous.get("stable_hash") != _context_hash(blocks, STABLE_CONTEXT_KEYS):
        return None  # route/rules/characters changed: earlier verdicts are stale
    if _draft_similarity(previous["draft"], draft) < REVISION_SIMILARITY:
        return None
    total = len(split_draft_units(draft))
    changed = changed_units(previous["draft"], draft)
    if not total or len(changed) > CHANGED_SHARE_FULL_RERUN * total:
        return None
    return changed


def plan_verification(
    audit_key: str, draft: str, blocks: dict[str, str] | None = None
) -> dict[str, Any] | None:
    """``{"previous", "changed"}`` when the re-audit can be a verification, else ``None``.

    A refused revision was audited last, but the next one starts from the draft
    before it: of the drafts read lately, the closest one is compared.
    """
    latest = _last_runs.get(audit_key) if audit_key else None
    if not latest or int(latest.get("verify_chain", 0)) >= MAX_VERIFY_CHAIN:
        return None
    best: dict[str, Any] | None = None
    for previous in [latest, *latest.get("earlier", [])]:
        if not previous.get("complete"):
            continue
        changed = _revision_changes(previous, draft, blocks)
        if changed is None or (not changed and not previous.get("issues")):
            continue
        if best is None or len(changed) < len(best["changed"]):
            best = {"previous": previous, "changed": changed}
    return best


def has_previous_run(audit_key: str) -> bool:
    return bool(audit_key) and audit_key in _last_runs


def _issue_quotes(draft: str, issue: dict[str, Any]) -> list[str]:
    quotes = [
        str(item["quote"]) for item in _resolve_ids(draft, _parse_ids(issue.get("evidence_ids", [])))
        if item.get("verified")
    ]
    raw = issue.get("evidence", [])
    for item in raw if isinstance(raw, list) else [raw]:
        text = str(item.get("quote", "") if isinstance(item, dict) else item or "").strip()
        if text:
            quotes.append(text)
    return [quote[:120] for quote in dict.fromkeys(quotes)][:3]


CARRIED_KEYS = ("authority_evidence", "transition", "second_look", "second_look_note")


def _memory_issue(draft: str, issue: dict[str, Any]) -> dict[str, Any]:
    return {
        "issue_id": str(issue.get("issue_id", "")),
        "checker": str(issue.get("checker", "")),
        "category": str(issue.get("category", "")),
        "severity": str(issue.get("severity", "medium")).lower(),
        "message": str(issue.get("message", ""))[:200],
        "suggestion": str(issue.get("suggestion", ""))[:160],
        "quotes": _issue_quotes(draft, issue),
        # Without its authority a contradiction would lose its weight on the next check;
        # and what was for the author to look at would count as proven the next time.
        **{key: str(issue[key])[:240] for key in CARRIED_KEYS if issue.get(key)},
        **({"needs_review": True} if issue.get("needs_review") else {}),
    }


def with_what_was_there(issues: list[dict[str, Any]], previous: dict[str, Any], draft: str) -> list[dict[str, Any]]:
    """Findings about a sentence the last revision changed say what it was before, and what had been wrong with it.

    A chapter went from 第十一回 to 第十回 because fifteen days did not come
    out, and was to go back again because ten pages did not: whoever judged,
    or mended, saw one side of it.  未时末 was put in for 酉时 so that the stick
    of incense came out right, and the lamp for the night hung in broad day.
    """
    told = []
    for issue in issues:
        was = stood_here(previous["draft"], draft, _parse_ids(issue.get("evidence_ids", []))) if previous.get("draft") else ""
        if not was:
            told.append(issue)
            continue
        plain = "".join(was.split())
        why = [
            str(item.get("message", "")) for item in previous.get("issues", [])
            if item.get("issue_id") != issue.get("issue_id") and any(
                quote and (quote[:16] in plain or plain[:16] in quote) for quote in ("".join(str(text).split()) for text in item.get("quotes", []))
            )
        ]
        told.append({**issue, "was": was[:200], "was_wrong": "；".join(why)[:240]})
    return told


def assign_issue_ids(issues: list[dict[str, Any]], start: int) -> int:
    """Give every issue without one a stable ``issue_id``; returns the next number."""
    number = start
    for issue in issues:
        if not issue.get("issue_id"):
            issue["issue_id"] = f"I{number}"
            number += 1
    return number


def remember_run(
    audit_key: str,
    draft: str,
    report: list[dict[str, Any]],
    blocks: dict[str, str] | None = None,
    mode: str = "full",
    *,
    issues: list[dict[str, Any]] | None = None,
    hook_status: list[dict[str, str]] | None = None,
    contract_status: list[dict[str, Any]] | None = None,
    verify_chain: int = 0,
    next_issue: int = 1,
) -> None:
    if not audit_key:
        return
    before = _last_runs.get(audit_key, {})
    flagged = [
        item["checker"] for item in report
        if item.get("status") == "failed"
        or (item.get("status") in {"completed", "carried"} and int(item.get("issues", 0) or 0) > 0)
    ]
    _last_runs[audit_key] = {
        "draft": draft[:20000],
        "draft_hash": hashlib.sha256(draft.encode("utf-8")).hexdigest(),
        "context_hash": _context_hash(blocks) if blocks is not None else "",
        "stable_hash": _context_hash(blocks, STABLE_CONTEXT_KEYS) if blocks is not None else "",
        "flagged": flagged,
        "mode": mode,
        # A run where a checker failed has blind spots: never verify against it.
        "complete": not any(item.get("status") == "failed" for item in report),
        "issues": [_memory_issue(draft, item) for item in issues or [] if isinstance(item, dict)],
        "hook_status": list(hook_status or []),
        "contract_status": list(contract_status or []),
        "verify_chain": verify_chain,
        "next_issue": next_issue,
        "earlier": [
            {key: value for key, value in run.items() if key != "earlier"} for run in [before, *before.get("earlier", [])] if run
        ][:EARLIER_RUNS],
    }
    _last_runs.move_to_end(audit_key)
    while len(_last_runs) > _RUN_MEMORY_LIMIT:
        _last_runs.popitem(last=False)


VERIFY_SCHEMA = object_schema(
    {
        "results": {
            "type": "array",
            "items": object_schema(
                {
                    "id": {"type": "string"},
                    "status": {"type": "string", "enum": list(VERIFY_STATUSES)},
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                    "note": {"type": "string"},
                },
                ["id", "status"],
            ),
        }
    },
    ["results"],
)

VERIFY_TASK = """【本轮为修订复核，不是重新审计】
上一轮审计对旧稿提出了下列问题（带编号）。候选草稿是据此修订后的新稿。逐条判断每个问题在新稿中的状态：
- resolved：问题已消除；
- partially：有改善但仍有残留，evidence_ids 写出残留所在句编号；
- unresolved：问题仍然存在，evidence_ids 写出新稿中的证据句编号。
写着“复判认定”的，只看它认定的那一处改好了没有；问题和建议里说的别处是头一个人猜的，没有照着改不算残留。
编号以 C 开头的是章节任务，上一轮没有写到位，或者写它的句子这一回动过：resolved 表示现在正文里写到了，partially 表示只写到一部分（说明了缺的是哪一件，正文还是只用一句话交代结果、看不见谁怎样做的，也算），unresolved 表示没有写；evidence_ids 写出能证明的句编号。
只判断列出的问题，不得提出新问题，不得因措辞偏好改判；每个编号都必须给出一条结果。
本轮输出格式改为：{"results":[{"id":"I1","status":"resolved/partially/unresolved","evidence_ids":["P3-S2"],"note":"不超过30字"}]}"""

DELTA_TASK = """【本轮为修订稿增量审计（合并审计各类别，仅限改动句）】
本稿是对已审计旧稿的局部修订，未改动的句子已经审计过，它们自己的问题不得再报。
只检查下列改动或新增的句子：
{changed}
先看它们本身对不对，再看它们和前后没有改动的句子接不接得上：同一样东西、同一件事、同一个数，改动的句子换了说法，没有改动的句子还是旧说法，就是问题；同一句话、同一个动作写了两遍，也是问题。
资料里编了号的事实（F）、往事（R），改动的句子碰到哪一条就和那一条对一对，说得不一样就报出来，authority_evidence 抄那一条；没有碰到的不用管。
每个问题的 evidence_ids 至少有一个取自上述编号，两处对不上时两处的编号都写。最多4个问题，没有问题就返回空数组。
清单这一回不用作答，只写 issues。

"""
_DELTA_CHANGED_CAP = 3000

# How far from a corrected sentence a finding about its seam may point.
SEAM_REACH = 5


_TASK_LINE = re.compile(r"^(C\d+) (.+)$", re.MULTILINE)
_FACT_LINE = re.compile(r"^(F\d+) (.+)$", re.MULTILINE)
# R2 [P3-S1] 正文的一句，and below it, two spaces in, the closest earlier text.
_RECALL_LINE = re.compile(r"^(R\d+) \[(P\d+-S\d+)\] .+((?:\n +\S.*)*)", re.MULTILINE)
# Output room for the answer about one fact, and about one callback.
FACT_TOKENS = 50
RECALL_TOKENS = 80
_TASK_VERDICTS = {"resolved": "done", "partially": "partial"}
_TASK_WAS = {"missing": "没有写", "done": "写到了，写它的句子这一回改过或者删了"}


def unfinished_tasks(run: dict[str, Any], blocks: dict[str, str]) -> list[dict[str, Any]]:
    """Contract tasks the audited draft had not finished, with their text."""
    texts = dict(_TASK_LINE.findall(str(blocks.get("route", "") or "")))
    return [
        {**item, "text": texts[item["id"]]} for item in run.get("contract_status", [])
        if item.get("status") in {"partial", "missing"} and item.get("id") in texts
    ]


def touched_tasks(run: dict[str, Any], blocks: dict[str, str], draft: str) -> list[dict[str, Any]]:
    """Contract tasks that were done in sentences the new draft has changed or no longer has.

    What was done before still is, as long as the words that did it are there.
    """
    texts = dict(_TASK_LINE.findall(str(blocks.get("route", "") or "")))
    before = {unit_id: _compact_sentence(sentence) for unit_id, _start, sentence in split_draft_units(run["draft"])}
    now = {_compact_sentence(sentence) for _id, _start, sentence in split_draft_units(draft)}
    return [
        {**item, "text": texts[item["id"]]} for item in run.get("contract_status", [])
        if item.get("status") == "done" and item.get("id") in texts
        and any(before[unit_id] not in now for unit_id in _expand_ids(item.get("evidence_ids"), list(before)) or [])
    ]


def _follow_ids(ids: Any, old: str, new: str) -> list[str]:
    """Where the sentences behind ``ids`` stand once paragraphs were added or taken out."""
    before = {unit_id: _compact_sentence(sentence) for unit_id, _start, sentence in split_draft_units(old)}
    now = {_compact_sentence(sentence): unit_id for unit_id, _start, sentence in reversed(split_draft_units(new))}
    cited = _expand_ids(ids, list(before)) or []
    moved = [now[before[unit_id]] for unit_id in cited if before[unit_id] in now]
    # The sentence itself was corrected: it is still about here.
    return moved or [unit_id for unit_id in cited if unit_id in set(now.values())] or list(now.values())[:1]


def _tasks_now(
    run: dict[str, Any], tasks: list[dict[str, Any]], verdicts: dict[str, dict[str, Any]], draft: str
) -> list[dict[str, Any]]:
    """The contract as it stands in the new draft; a task nobody was asked about is where it was."""
    asked = {item["id"] for item in tasks}
    states = []
    for item in run.get("contract_status", []):
        verdict = verdicts.get(item["id"]) if item["id"] in asked else None
        said = str((verdict or {}).get("status", "")).lower()
        status = "missing" if said == "unresolved" and item["status"] == "done" else _TASK_VERDICTS.get(said, item["status"])
        states.append({
            "id": item["id"], "status": status,
            "evidence_ids": (verdict or {}).get("evidence_ids") or _follow_ids(item.get("evidence_ids"), run["draft"], draft),
            **({"lacks": item["lacks"]} if item.get("lacks") and status == "partial" else {}),
        })
    return states


def verification_messages(
    prior: list[dict[str, Any]], numbered_draft: str, tasks: list[dict[str, Any]] | None = None
) -> list[dict[str, str]]:
    lines = [
        f"[{item['id']}]（章节任务，上一轮判为{_TASK_WAS.get(item['status'], '只写了一部分')}{'，缺的是“' + item['lacks'] + '”' if item.get('lacks') else ''}）{item['text']}"
        for item in tasks or []
    ]
    for issue in prior:
        quotes = "｜".join(issue.get("quotes", [])) or "（无）"
        lines.append(
            f"[{issue['issue_id']}]（{issue.get('category') or issue.get('checker')}｜{issue.get('severity')}）"
            f"问题：{issue.get('message', '')}；"
            + (f"复判认定：{issue['second_look_note']}；" if issue.get("second_look_note") else "")
            + f"建议：{issue.get('suggestion', '') or '无'}；旧稿证据：{quotes}"
        )
    return [
        {"role": "system", "content": CHECKER_SYSTEM},
        {"role": "user", "content": f"【候选草稿（每句前为证据编号）】\n{numbered_draft}"},
        {"role": "user", "content": VERIFY_TASK + "\n\n【上一轮问题清单】\n" + "\n".join(lines)},
    ]


def delta_messages(
    blocks: dict[str, str], numbered_draft: str, changed: list[tuple[str, str]], *, roomy: bool = False
) -> list[dict[str, str]]:
    """The merged checker restricted to the changed sentences (same cached prefix)."""
    messages = merged_messages(blocks, numbered_draft, roomy=roomy)
    listing = _bounded("\n".join(f"[{unit_id}]{sentence}" for unit_id, sentence in changed), _DELTA_CHANGED_CAP)
    body = messages[-1]["content"].replace(_ALL_FAMILIES, "【负责类别】", 1)
    messages[-1] = {"role": "user", "content": DELTA_TASK.format(changed=listing) + body}
    return messages


def _validate_verification(result: dict[str, Any]) -> None:
    if not isinstance(result.get("results", []), list):
        raise ValueError("字段 results 必须是数组")


def _unit_ids(draft: str) -> list[str]:
    return [unit_id for unit_id, _start, _sentence in split_draft_units(draft)]


def _expand_ids(raw: Any, order: list[str]) -> list[str] | None:
    """Evidence ids with ranges expanded; ``None`` when any id does not exist."""
    expanded: list[str] = []
    for item in _parse_ids(raw):
        if isinstance(item, tuple):
            if item[0] not in order or item[1] not in order:
                return None
            left, right = sorted((order.index(item[0]), order.index(item[1])))
            expanded.extend(order[left:right + 1])
        elif item in order:
            expanded.append(item)
        else:
            return None
    return expanded


def within_changed(issue: dict[str, Any], order: list[str], changed_ids: set[str]) -> bool:
    """Whether a finding is about a changed sentence, alone or against one that stayed."""
    ids = _expand_ids(issue.get("evidence_ids", []), order)
    return any(item in changed_ids for item in ids or [])


def beside_changed(issue: dict[str, Any], order: list[str], changed_ids: set[str]) -> bool:
    """Whether a finding is about a changed sentence or one that stands right next to it."""
    ids = _expand_ids(issue.get("evidence_ids", []), order) or []
    places = [order.index(item) for item in changed_ids if item in order]
    return any(abs(order.index(item) - place) <= SEAM_REACH for item in ids for place in places)


def _locate_quotes(draft: str, quotes: list[str]) -> list[str]:
    units = split_draft_units(draft)
    for quote in quotes:
        found = verify_quote(draft, quote, aside=True)
        if found.get("verified"):
            start = int(found.get("start", 0))
            unit_id = next((uid for uid, ustart, _s in reversed(units) if ustart <= start), "")
            if unit_id:
                return [unit_id]
    return []


def carry_prior_issue(
    prior: dict[str, Any], verdict: dict[str, Any] | None, draft: str, order: list[str]
) -> dict[str, Any] | None:
    """The prior issue as it stands in the new draft, or ``None`` when resolved.

    A missing verdict counts as unresolved.  ``partially`` keeps the issue one
    severity lower; an unresolved issue whose evidence cannot be located in the
    new draft is kept as ``low`` so it stays visible without blocking.
    """
    status = str((verdict or {}).get("status", "unresolved")).lower()
    if status not in VERIFY_STATUSES:
        status = "unresolved"
    if status == "resolved":
        return None
    severity = prior.get("severity", "medium")
    if severity not in PENALTIES:
        severity = "medium"
    ids = _expand_ids((verdict or {}).get("evidence_ids", []), order) or _locate_quotes(draft, prior.get("quotes", []))
    item = {
        "issue_id": prior["issue_id"],
        "checker": prior.get("checker", ""),
        "category": prior.get("category", ""),
        "message": prior.get("message", ""),
        "suggestion": prior.get("suggestion", ""),
        "severity": _DOWNGRADE[severity] if status == "partially" else severity,
        "verification": status,
        "evidence_ids": ids[:3],
        **{key: prior[key] for key in (*CARRIED_KEYS, "needs_review") if prior.get(key)},
    }
    if not ids:
        item["severity"] = "low"
        item["evidence_unlocated"] = True
    if (verdict or {}).get("note"):
        item["verification_note"] = str(verdict["note"])[:60]
    return item


# ---------------------------------------------------------------------------
# Risk-gated critic budget (ConWriter): a cheap deterministic risk score picks
# between one merged checker and the five focused checkers.
# ---------------------------------------------------------------------------
RISK_WEIGHTS = {
    "key_chapter": 30,
    "continuity_conflict": 30,
    "prior_debt": 20,
    "continuity_mention": 10,
    "first_audit": 10,
}
DEFAULT_RISK_THRESHOLD = 40


def score_critic_risk(signals: dict[str, Any], threshold: int = DEFAULT_RISK_THRESHOLD) -> dict[str, Any]:
    """Turn deterministic draft signals into ``{score, level, reasons}``."""
    score = 0
    reasons: list[str] = []

    def add(points: int, reason: str) -> None:
        nonlocal score
        if points > 0:
            score += points
            reasons.append(f"{reason}（+{points}）")

    if signals.get("key_chapter"):
        add(RISK_WEIGHTS["key_chapter"], "关键章节（开篇/高潮/计划标记）")
    if int(signals.get("continuity_conflicts", 0) or 0):
        add(RISK_WEIGHTS["continuity_conflict"], "本地检出道具/伤势连续性冲突")
    elif int(signals.get("continuity_mentions", 0) or 0):
        add(RISK_WEIGHTS["continuity_mention"], "涉及被追踪的道具或伤势")
    entities = list(signals.get("new_entities", []) or [])
    if entities:
        add(min(20, 8 * len(entities)), f"新出现命名实体 {len(entities)} 个：{'、'.join(entities[:4])}")
    mechanical = int(signals.get("mechanical_issues", 0) or 0)
    if mechanical:
        add(min(20, 10 * mechanical), f"机械门禁问题 {mechanical} 项")
    if int(signals.get("slop_excess", 0) or 0):
        add(5, f"残留套话 {int(signals['slop_excess'])} 处")
    obligations = int(signals.get("obligations", 0) or 0)
    if obligations:
        add(min(20, 10 * obligations), f"本章有到期线索/钩子 {obligations} 项")
    if signals.get("prior_debt"):
        add(RISK_WEIGHTS["prior_debt"], "本章有历史质量债")
    if signals.get("first_audit"):
        add(RISK_WEIGHTS["first_audit"], "首次审计")
    return {
        "score": score,
        "threshold": int(threshold),
        "level": "high" if score >= int(threshold) else "low",
        "reasons": reasons,
    }


def choose_budget(setting: str, risk: dict[str, Any] | None, settings: dict[str, Any] | None = None) -> str:
    """``"full"`` or ``"merged"`` for a ``critic_budget`` setting and a risk score.

    One reading that reasons first finds what five short ones find, for half
    the price, so an endpoint that can reason needs no risk to be weighed.
    """
    if setting == "full":
        return "full"
    if setting == "light" or (settings and critic_reasons(settings)):
        return "merged"
    return "full" if risk and risk.get("level") == "high" else "merged"


def critic_reasons(settings: dict[str, Any]) -> bool:
    return reasons_first(settings_for_workload(settings, "critic"), CHECK)


def _sort_and_score(
    issues: list[dict[str, Any]], weights: dict[str, Any] | None = None
) -> tuple[int, bool]:
    order = {"high": 0, "medium": 1, "low": 2}
    for item in issues:
        if isinstance(item, dict):
            apply_contradiction_conditions(item)
            downgrade_self_cleared(item)
    issues.sort(key=lambda item: order.get(str(item.get("severity", "medium")).lower(), 1))
    score = max(0, 100 - penalty_total(issues, weights))
    has_high = any(str(item.get("severity", "")).lower() == "high" for item in issues)
    return score, has_high


def _hook_status(result: dict[str, Any]) -> list[dict[str, str]]:
    raw = result.get("hook_status", []) if isinstance(result.get("hook_status"), list) else []
    return [
        {"id": str(item.get("id", "")).strip(), "status": str(item.get("status", "")).strip().lower()}
        for item in raw
        if isinstance(item, dict) and str(item.get("id", "")).strip()
        and str(item.get("status", "")).strip().lower() in {"paid", "advanced", "ignored"}
    ]


def _contract_status(result: dict[str, Any]) -> list[dict[str, Any]]:
    raw = result.get("contract_status", []) if isinstance(result.get("contract_status"), list) else []
    return [
        {
            "id": str(item.get("id", "")).strip(),
            "status": str(item.get("status", "")).strip().lower(),
            "evidence_ids": item.get("evidence_ids") if isinstance(item.get("evidence_ids"), list) else [],
            **({"lacks": lacks} if (lacks := str(item.get("lacks", "") or "").strip()[:80]) else {}),
        }
        for item in raw
        if isinstance(item, dict) and str(item.get("id", "")).strip()
    ]


def _facts_to_check(blocks: dict[str, str]) -> dict[str, str]:
    return dict(_FACT_LINE.findall(str(blocks.get("route", "") or "")))


def broken_facts(result: dict[str, Any], blocks: dict[str, str]) -> list[dict[str, Any]]:
    """Facts of the contract the draft tells differently, as findings of the facts checker.

    Asked for loose findings, a critic reads over the ninth line of a list;
    asked about every line, it has to find the sentence and compare.
    """
    facts = _facts_to_check(blocks)
    found = []
    for item in result.get("fact_status", []) if isinstance(result.get("fact_status"), list) else []:
        fact = facts.get(str(item.get("id", "")).strip().upper()) if isinstance(item, dict) else None
        if not fact or str(item.get("status", "")).strip().lower() != "broken":
            continue
        says = str(item.get("draft_says", "") or "").strip()[:60]
        ids = item.get("evidence_ids") if isinstance(item.get("evidence_ids"), list) else []
        if not ids and not says:
            continue  # nothing in the draft to point at
        found.append({
            "checker": "facts", "category": "事实细节/不能写错的事实", "severity": "medium",
            "message": f"正文写的是“{says}”，和不能写错的事实对不上" if says else "这几句和不能写错的事实对不上",
            "suggestion": f"照这一条改正文：{fact}"[:160],
            "evidence_ids": ids[:3], "evidence": [says] if says and not ids else [],
            "authority_evidence": fact, "transition": "无", "reason": "逐条核对本章事实时发现",
        })
    return found


def _recalls_to_check(blocks: dict[str, str]) -> dict[str, tuple[str, list[str]]]:
    """``{R1: (sentence id, earlier passages)}`` of the callbacks the critics were shown."""
    return {
        code: (unit, [line.strip() for line in passages.splitlines() if line.strip()])
        for code, unit, passages in _RECALL_LINE.findall(str(blocks.get("recalls", "") or ""))
    }


def changed_callbacks(result: dict[str, Any], blocks: dict[str, str]) -> list[dict[str, Any]]:
    """What the draft says happened before and an earlier chapter tells differently, as findings.

    The plan of a chapter can carry the same mistake, and a critic who has
    just ticked it off there does not look at the old text any more.
    """
    recalls = _recalls_to_check(blocks)
    found = []
    for item in result.get("recall_status", []) if isinstance(result.get("recall_status"), list) else []:
        unit, passages = recalls.get(str(item.get("id", "")).strip().upper(), ("", [])) if isinstance(item, dict) else ("", [])
        if not unit or str(item.get("status", "")).strip().lower() != "different":
            continue
        says, source = (str(item.get(key, "") or "").strip()[:60] for key in ("draft_says", "source_says"))
        written = [line for line in passages if "原文：" in line]
        if not source or not written:
            continue  # nothing written that the draft could contradict
        found.append({
            "checker": "facts", "category": "事实细节/提到的往事", "severity": "medium",
            "message": f"正文说从前“{says}”，前文写的是“{source}”" if says else f"和前文写的不一样，前文是“{source}”",
            "suggestion": f"照前文改这一句：{source}"[:160], "evidence_ids": [unit], "evidence": [],
            "authority_evidence": max(zip(nearness(source, written), written, strict=True), key=lambda row: row[0])[1],
            "transition": "无", "reason": "逐条核对正文提到的往事时发现",
        })
    return found


@dataclass(frozen=True)
class NoAnswer:
    """A checker whose call failed for good although the endpoint works."""

    reason: str


async def _ask_checkers(
    settings: dict[str, Any], jobs: list[tuple[Checker, list[dict[str, str]]]], completion: Completion,
    room: dict[str, int] | None = None,
) -> list[tuple[dict[str, Any], list[str]] | NoAnswer]:
    """The answer of every checker, in order.

    All of them read the same draft first: one checker is answered alone, which
    puts that text into the endpoint's cache.  ``room`` is what a checker may
    write beyond its findings, because it answers for a list line by line.
    """
    room = room or {}

    async def ask(checker: Checker, messages: list[dict[str, str]]) -> tuple[dict[str, Any], list[str]] | NoAnswer:
        try:
            return await completion(
                settings,
                messages,
                temperature=0.1,
                # The timeline checker also answers for every task of the contract.
                max_tokens=(1200 if checker.key == "timeline" else 900) + room.get(checker.key, 0),
                timeout_seconds=150,
                validate=_validate_checker,
                schema=CHECKER_SCHEMA,
                workload="critic",
                think=CHECK,
            )
        except Exception as exc:  # noqa: BLE001 - one failing checker must not sink the audit
            from app.llm.errors import planning_exception_detail, recoverable_model_error

            if not recoverable_model_error(exc):
                raise
            return NoAnswer(planning_exception_detail(exc))

    first = [await ask(*job) for job in jobs[:1]]
    return first + await all_answers(settings, [partial(ask, *job) for job in jobs[1:]])


async def _run_checkers(
    settings: dict[str, Any],
    blocks: dict[str, str],
    numbered_draft: str,
    *,
    completion: Completion,
    prepare: Callable[[list[dict[str, str]]], list[dict[str, str]]] | None,
    only: set[str] | None,
) -> dict[str, Any]:
    jobs: list[tuple[Checker, list[dict[str, str]]]] = []
    states: dict[str, dict[str, Any]] = {}
    for checker in (NEAR_CHECKER,) if only == {NEAR_CHECKER.key} else active_checkers(blocks):
        states[checker.key] = {"checker": checker.key, "status": "skipped"}
        if only is not None and checker.key not in only:
            states[checker.key] = {"checker": checker.key, "status": "carried", "issues": 0}
        elif (messages := checker_messages(checker, blocks, numbered_draft, roomy=is_roomy(settings))) is not None:
            jobs.append((checker, prepare(messages) if prepare is not None else messages))
    issues: list[dict[str, Any]] = []
    warnings: list[str] = []
    hook_status: list[dict[str, str]] = []
    contract_status: list[dict[str, Any]] = []
    failures = 0
    answers = await _ask_checkers(settings, jobs, completion, {
        "timeline": FACT_TOKENS * len(_facts_to_check(blocks)), "facts": RECALL_TOKENS * len(_recalls_to_check(blocks)),
    })
    for (checker, _messages), answer in zip(jobs, answers, strict=True):
        if isinstance(answer, NoAnswer):
            failures += 1
            warnings.append(f"“{checker.label}”审计未完成：{answer.reason}")
            states[checker.key] = {"checker": checker.key, "status": "failed"}
            continue
        result, checker_warnings = answer
        warnings.extend(f"{checker.label}：{item}" for item in checker_warnings)
        if checker.key == "timeline":
            hook_status = _hook_status(result)
            contract_status = _contract_status(result)
            issues.extend(broken_facts(result, blocks))
        if checker.key == "facts":
            issues.extend(changed_callbacks(result, blocks))
        found = 0
        for issue in result.get("issues", [])[:3]:
            if not isinstance(issue, dict):
                continue
            item = dict(issue)
            item["category"] = f"{checker.label}" + (
                f"/{issue['category']}" if issue.get("category") and issue.get("category") != checker.label else ""
            )
            item["checker"] = checker.key
            issues.append(item)
            found += 1
        states[checker.key] = {"checker": checker.key, "status": "completed", "issues": found}
    return {
        "issues": issues, "warnings": warnings, "report": list(states.values()), "ran": len(jobs),
        "failures": failures, "hook_status": hook_status, "contract_status": contract_status,
    }


async def _run_merged(
    settings: dict[str, Any],
    blocks: dict[str, str],
    numbered_draft: str,
    *,
    completion: Completion,
    prepare: Callable[[list[dict[str, str]]], list[dict[str, str]]] | None,
    messages: list[dict[str, str]] | None = None,
    schema: dict[str, Any] = MERGED_SCHEMA,
) -> dict[str, Any]:
    messages = messages or merged_messages(blocks, numbered_draft, roomy=is_roomy(settings))
    if prepare is not None:
        messages = prepare(messages)
    labels = {checker.key: checker.label for checker in active_checkers(blocks)}
    try:
        result, call_warnings = await completion(
            settings,
            messages,
            temperature=0.1,
            max_tokens=1600 + (
                0 if schema is SEARCH_SCHEMA else FACT_TOKENS * len(_facts_to_check(blocks)) + RECALL_TOKENS * len(_recalls_to_check(blocks))
            ),
            timeout_seconds=180,
            validate=_validate_checker,
            schema=schema,
            workload="critic",
            think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - escalation to the full set handles it
        from app.llm.errors import recoverable_model_error

        if not recoverable_model_error(exc):
            raise
        return {
            "issues": [], "warnings": [f"合并审计未完成：{exc}"], "ran": 1, "failures": 1,
            "report": [{"checker": "merged", "status": "failed"}], "hook_status": [],
            "contract_status": [],
        }
    issues = []
    for issue in result.get("issues", [])[:MERGED_MAX_ISSUES]:
        if not isinstance(issue, dict):
            continue
        item = dict(issue)
        key = str(issue.get("checker", "")).strip()
        label = labels.get(key, "合并审计")
        item["category"] = label + (
            f"/{issue['category']}" if issue.get("category") and issue.get("category") != label else ""
        )
        item["checker"] = key if key in labels else "merged"
        issues.append(item)
    issues.extend([*broken_facts(result, blocks), *changed_callbacks(result, blocks)])
    return {
        "issues": issues,
        "warnings": [f"合并审计：{item}" for item in call_warnings],
        "ran": 1,
        "failures": 0,
        "report": [{"checker": "merged", "status": "completed", "issues": len(issues)}],
        "hook_status": _hook_status(result),
        "contract_status": _contract_status(result),
    }


async def _run_apart(
    settings: dict[str, Any], blocks: dict[str, str], numbered_draft: str, *, completion: Completion, prepare: Prepare,
) -> dict[str, Any]:
    """The merged checker by several readers at once: one answers its lists, the others look for what is wrong, each in his part."""
    roomy = is_roomy(settings)
    ask = partial(_run_merged, settings, blocks, numbered_draft, completion=completion, prepare=prepare)
    jobs = [
        partial(ask, messages=search_messages(blocks, numbered_draft, roomy=roomy, portion=portion), schema=SEARCH_SCHEMA)
        for portion in search_portions(numbered_draft) or [None]
    ]
    if lists := list_messages(blocks, numbered_draft, roomy=roomy):
        jobs.append(partial(ask, messages=lists, schema=LISTS_SCHEMA))
    found, *answered = await all_answers(settings, jobs)
    for part in answered:
        whole = {key: found[key] + part[key] for key in ("issues", "warnings", "ran", "failures", "hook_status", "contract_status")}
        found = {**whole, "report": [{
            "checker": "merged", "status": "failed" if whole["failures"] else "completed", "issues": len(whole["issues"]),
        }]}
    return found


def _escalates(issue: dict[str, Any], escalate_on: tuple[str, ...], draft: str) -> bool:
    """Whether a merged-checker issue triggers the full checker set.

    ``"medium_verified"`` escalates on a medium issue only when its evidence
    actually resolves in the draft, so a vague model claim cannot double the
    audit cost.
    """
    severity = str(issue.get("severity", "")).lower()
    if severity in escalate_on:
        return True
    if severity == "medium" and "medium_verified" in escalate_on and draft:
        try:
            return bool(bind_evidence(draft, issue).get("evidence_verified"))
        except Exception:  # noqa: BLE001 - unverifiable evidence simply does not escalate
            return False
    return False


def _carry_merged(merged: dict[str, Any], outcome: dict[str, Any]) -> dict[str, Any]:
    """Keep merged findings the full checker set could not re-examine.

    An escalated issue must not vanish because its focused checker then
    failed: merged issues of every checker that did not complete are kept,
    as are unattributed ones when any checker failed.  When every checker
    failed the merged result stands in for the whole audit.
    """
    completed = {
        item.get("checker") for item in outcome["report"] if item.get("status") == "completed"
    }
    if outcome["ran"] and outcome["failures"] == outcome["ran"]:
        return {
            **merged,
            "warnings": [],
            "report": outcome["report"],
            "carried": len(merged["issues"]),
            "issues": [dict(item, carried_from="merged") for item in merged["issues"]],
        }
    carried = [
        dict(item, carried_from="merged")
        for item in merged["issues"]
        if (item.get("checker") != "merged" and item.get("checker") not in completed)
        or (item.get("checker") == "merged" and outcome["failures"])
    ]
    return {
        **outcome,
        "issues": [*outcome["issues"], *carried],
        "carried": len(carried),
        "hook_status": outcome["hook_status"] or merged["hook_status"],
        "contract_status": outcome["contract_status"] or merged["contract_status"],
    }


Prepare = Callable[[list[dict[str, str]]], list[dict[str, str]]] | None


async def _full_audit(
    settings: dict[str, Any],
    blocks: dict[str, str],
    numbered_draft: str,
    *,
    completion: Completion,
    prepare: Prepare,
    draft: str,
    budget: str,
    escalate_on: tuple[str, ...],
    pages: bool = True,
) -> dict[str, Any]:
    """The checkers over the whole draft and, beside them, those who read it as readers do.

    One has the last chapters in mind, the others go through the page itself,
    and one stands beside whoever is not to know yet and listens.
    """
    jobs = [partial(
        _check_families, settings, blocks, numbered_draft, completion=completion, prepare=prepare, draft=draft,
        budget=budget, escalate_on=escalate_on,
    )]
    if str(blocks.get(NEAR_CHECKER.key, "") or "").strip():
        jobs.append(partial(
            _run_checkers, {**settings, "_critic_budget": "near"}, blocks, numbered_draft, completion=completion, prepare=prepare,
            only={NEAR_CHECKER.key},
        ))
    if pages and draft and is_roomy(settings):
        jobs.append(partial(_read_pages, settings, numbered_draft, draft, completion=completion, prepare=prepare))
        if kept := str(blocks.get("hearing", "") or "").strip():
            jobs.append(partial(
                listen, settings, kept, numbered_draft, draft=draft, system=CHECKER_SYSTEM, completion=completion, prepare=prepare,
            ))
    full, *beside = await all_answers(settings, jobs)
    for near in beside:
        # The run is whole without this reading, so a failed one is told and no reason to audit all over again.
        full = {
            **full, "calls": full["calls"] + near["ran"], "issues": [*full["issues"], *near["issues"]],
            "warnings": [*full["warnings"], *near["warnings"]], "report": [*full["report"], *near["report"]],
        }
    return full


async def _check_families(
    settings: dict[str, Any],
    blocks: dict[str, str],
    numbered_draft: str,
    *,
    completion: Completion,
    prepare: Prepare,
    draft: str,
    budget: str,
    escalate_on: tuple[str, ...],
) -> dict[str, Any]:
    """Merged checker (escalating) or the full checker set over the whole draft."""
    mode = "merged" if budget == "merged" else "full"
    escalated = False
    merged_report: list[dict[str, Any]] = []
    warnings: list[str] = []
    calls = 0
    if mode == "merged":
        # Only a reader who thinks first loses himself in it, and only then are two calls worth their price.
        merged = await (_run_apart if critic_reasons(settings) and is_roomy(settings) else _run_merged)(
            {**settings, "_critic_budget": "merged"}, blocks, numbered_draft, completion=completion, prepare=prepare,
        )
        calls += merged["ran"]
        warnings.extend(merged["warnings"])
        # A finding that was reasoned out goes to the second look, not to five more readings.
        triggers = [] if critic_reasons(settings) else [item for item in merged["issues"] if _escalates(item, escalate_on, draft)]
        if merged["failures"] or triggers:
            escalated = True
            merged_report = [{**merged["report"][0], "status": "escalated"}]
            mode = "full"
        else:
            outcome = merged
    if mode == "full":
        outcome = await _run_checkers(
            {**settings, "_critic_budget": "merged→full" if escalated else "full"}, blocks, numbered_draft, completion=completion, prepare=prepare, only=None,
        )
        calls += outcome["ran"]
        warnings.extend(outcome["warnings"])
        if escalated and not merged["failures"]:
            outcome = _carry_merged(merged, outcome)
            if outcome.get("carried"):
                warnings.append(f"分类审计未覆盖的类别沿用合并审计结论 {outcome['carried']} 条")
        if outcome["ran"] and outcome["failures"] == outcome["ran"]:
            raise RuntimeError(f"全部分类审计调用均失败：{outcome['warnings'][0][:200]}")
    return {
        **outcome,
        "mode": mode,
        "warnings": warnings,
        "calls": calls,
        "report": merged_report + outcome["report"],
        "memory_report": outcome["report"],
        "budget_used": "merged→full" if escalated else mode,
    }


async def _verify_prior(
    settings: dict[str, Any],
    prior: list[dict[str, Any]],
    tasks: list[dict[str, Any]],
    numbered_draft: str,
    *,
    completion: Completion,
    prepare: Prepare,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """One model call: ``{issue_id: {"status", "evidence_ids", "note"}}``."""
    messages = verification_messages(prior, numbered_draft, tasks)
    if prepare is not None:
        messages = prepare(messages)
    result, call_warnings = await completion(
        {**settings, "_critic_budget": "verify"},
        messages,
        temperature=0.1,
        max_tokens=min(1200, 200 + 90 * (len(prior) + len(tasks))),
        timeout_seconds=150,
        validate=_validate_verification,
        schema=VERIFY_SCHEMA,
        workload="critic",
        think=CHECK,
    )
    raw = result.get("results", []) if isinstance(result.get("results"), list) else []
    verdicts = {
        str(item.get("id", "")).strip().upper(): item for item in raw if isinstance(item, dict)
    }
    return verdicts, [f"修订复核：{item}" for item in call_warnings]


async def _proof(
    settings: dict[str, Any], messages: list[dict[str, str]], *, budget: str, completion: Completion, prepare: Prepare,
) -> dict[str, Any]:
    """One proof-reader's remarks; a reading that fails is told and costs nothing else."""
    answer = (await _ask_checkers(
        {**settings, "_critic_budget": budget}, [(NEAR_CHECKER, prepare(messages) if prepare is not None else messages)], completion,
    ))[0]
    if isinstance(answer, NoAnswer):
        return {"issues": [], "warnings": [f"{PROOF}有一段没有读完：{answer.reason}"], "status": "failed"}
    result, call_warnings = answer
    return {
        "issues": proof_findings(result, checker=NEAR_CHECKER.key, seam=budget == "seam"),
        "warnings": [f"{PROOF}：{item}" for item in call_warnings], "status": "completed",
    }


async def _read_pages(
    settings: dict[str, Any], numbered_draft: str, draft: str, *, completion: Completion, prepare: Prepare,
) -> dict[str, Any]:
    """The whole draft sentence by sentence, every stretch by a reader of its own."""
    read = await all_answers(settings, [
        partial(
            _proof, settings, page_messages(CHECKER_SYSTEM, numbered_draft, first, last), budget="pages", completion=completion, prepare=prepare,
        )
        for first, last in page_ranges(draft) if f"[{first}]" in numbered_draft
    ])
    issues = [issue for page in read for issue in page["issues"]]
    return {
        "issues": issues, "warnings": [text for page in read for text in page["warnings"]], "ran": len(read),
        "report": [{"checker": "pages", "status": "failed" if any(page["status"] == "failed" for page in read) else "completed", "issues": len(issues)}],
    }


def _open_slips(previous: dict[str, Any] | None, draft: str, again: bool) -> list[dict[str, Any]]:
    """What the proof-readers found in this very draft and nobody has mended: they do not read it a second time."""
    if not again or not previous or previous.get("draft_hash") != hashlib.sha256(draft.encode("utf-8")).hexdigest():
        return []
    order = _unit_ids(draft)
    still = (carry_prior_issue(issue, None, draft, order) for issue in previous.get("issues", []) if str(issue.get("category", "")).startswith(PROOF))
    return [issue for issue in still if issue]


async def _verify_audit(
    settings: dict[str, Any],
    blocks: dict[str, str],
    numbered_draft: str,
    plan: dict[str, Any],
    *,
    completion: Completion,
    prepare: Prepare,
    draft: str,
    proof: bool = True,
) -> dict[str, Any] | None:
    """Verification of prior issues + check of changed sentences; ``None`` → full audit."""
    prior = plan["previous"].get("issues", [])
    tasks = [*unfinished_tasks(plan["previous"], blocks), *touched_tasks(plan["previous"], blocks, draft)]
    changed = plan["changed"]
    order = _unit_ids(draft)
    warnings: list[str] = []
    report: list[dict[str, Any]] = []
    verdicts: dict[str, dict[str, Any]] = {}
    jobs: dict[str, Callable[[], Awaitable[Any]]] = {}
    if prior or tasks:
        jobs["verify"] = partial(
            _verify_prior, settings, prior, tasks, numbered_draft, completion=completion, prepare=prepare
        )
    if changed:
        jobs["delta"] = partial(
            _run_merged, {**settings, "_critic_budget": "verify"}, blocks, numbered_draft, completion=completion, prepare=prepare,
            messages=delta_messages(blocks, numbered_draft, changed, roomy=is_roomy(settings)), schema=SEARCH_SCHEMA,
        )
    made: list[Change] = changes(plan["previous"]["draft"], draft) if proof and is_roomy(settings) else []
    if made:
        jobs["seam"] = partial(
            _proof, settings, seam_messages(CHECKER_SYSTEM, numbered_draft, made), budget="seam", completion=completion, prepare=prepare,
        )
    answers = dict(zip(jobs, await all_answers(settings, list(jobs.values())), strict=True))
    calls = len(jobs)
    if "verify" in answers:
        verdicts, call_warnings = answers["verify"]
        warnings.extend(call_warnings)
    carried: list[dict[str, Any]] = []
    resolved: list[dict[str, Any]] = []
    for issue in prior:
        verdict = verdicts.get(issue["issue_id"].upper())
        item = carry_prior_issue(issue, verdict, draft, order)
        if item is not None:
            carried.append(item)
            continue
        resolved.append({
            key: issue.get(key, "") for key in ("issue_id", "checker", "category", "severity", "message")
        } | {"note": str((verdict or {}).get("note", ""))[:60]})
    if prior:
        report.append({"checker": "verify", "status": "completed", "issues": len(carried), "resolved": len(resolved)})
    new_issues: list[dict[str, Any]] = []
    dropped = 0
    if changed:
        delta = answers["delta"]
        if delta["failures"]:
            return None
        warnings.extend(delta["warnings"])
        changed_ids = {unit_id for unit_id, _sentence in changed}
        for item in delta["issues"]:
            if within_changed(item, order, changed_ids):
                new_issues.append(item)
            else:
                dropped += 1
        report.append({"checker": "delta", "status": "completed", "issues": len(new_issues), "dropped": dropped})
    if "seam" in answers:
        seam = answers["seam"]
        warnings.extend(seam["warnings"])
        places = {unit_id for change in made for unit_id in change.ids}
        beside = [item for item in seam["issues"] if beside_changed(item, order, places)]
        new_issues.extend(beside)
        report.append({"checker": "seam", "status": seam["status"], "issues": len(beside)})
    if dropped:
        warnings.append(f"增量审计有 {dropped} 条问题的证据不在改动句内，已忽略")
    return {
        "issues": carried + new_issues,
        "contract_status": _tasks_now(plan["previous"], tasks, verdicts, draft),
        "resolved": resolved,
        "warnings": warnings,
        "report": report,
        "calls": calls,
        "verification": [
            {"id": issue["issue_id"], "status": str((verdicts.get(issue["issue_id"].upper()) or {}).get("status", "unresolved"))}
            for issue in prior
        ],
        "changed_ids": [unit_id for unit_id, _sentence in changed],
        "dropped": dropped,
    }


def _assemble(
    issues: list[dict[str, Any]], *, ran: int, failures: int, warnings: list[str], extra: dict[str, Any],
    weights: dict[str, Any] | None = None,
) -> dict[str, Any]:
    score, has_high = _sort_and_score(issues, weights)
    verdict = "pass" if not has_high and score >= 85 and ran > failures else "revise"
    if ran == 0:
        # Nothing was actually checked: never report a clean pass.
        warnings.append("本轮没有任何分类审计实际运行，不能判定为通过")
    brief = "；".join(
        f"[{item['category']}] {item.get('suggestion') or item.get('message', '')}" for item in issues[:4]
    )[:160]
    return {
        "score": score,
        "verdict": verdict,
        "issues": issues,
        "strengths": [],
        "revision_brief": brief,
        "critic_mode": "focused",
        "adaptive_rerun": None,
        **extra,
    }


async def run_focused_critics(
    settings: dict[str, Any],
    blocks: dict[str, str],
    numbered_draft: str,
    *,
    completion: Completion,
    prepare: Prepare = None,
    audit_key: str = "",
    draft: str = "",
    budget: str = "full",
    escalate_on: tuple[str, ...] = ("high", "medium"),
    force_full: bool = False,
    recheck: bool = False,
    proof: bool = True,
) -> tuple[dict[str, Any], list[str]]:
    """Run the category checkers and merge into the audit format.

    ``budget="merged"`` runs one compact checker covering all families and
    escalates to the full set when it reports an issue whose severity is in
    ``escalate_on`` (or fails).  With ``audit_key`` and ``draft``, a small
    revision of the last audited draft is *verified* instead (see
    ``plan_verification``): ``audit_mode`` in the result says which happened.
    ``force_full`` always reads the whole draft again.  ``recheck`` has every
    serious finding judged a second time before it counts (``second_look``).
    ``proof`` has a first draft and the places of every correction read sentence
    by sentence as well (``page_reading``), where the endpoint answers at once.
    """
    async def confirmed(found: list[dict[str, Any]], number: int) -> dict[str, Any]:
        """What a second reader leaves standing; what had been put to a finding he withdraws is read on its own."""
        looked: dict[str, Any] = {"kept": [], "dismissed": [], "warnings": [], "calls": 0, "next_issue": number}
        while found:
            looked["next_issue"] = assign_issue_ids(found, looked["next_issue"])
            read = {"kept": found, "dismissed": [], "warnings": [], "calls": 0} if not recheck or not draft else await second_look(
                settings, found, blocks, numbered_draft,
                draft=draft, system=CHECKER_SYSTEM, completion=completion, prepare=prepare,
            )
            looked = {**looked, **{key: looked[key] + read[key] for key in ("kept", "dismissed", "warnings", "calls")}}
            found = come_back((item["issue_id"] for item in read["dismissed"]), found, _unit_ids(draft))
        return {**looked, "kept": without_the_rest(looked["kept"])}

    previous = _last_runs.get(audit_key) if audit_key else None
    next_issue = int((previous or {}).get("next_issue", 1))
    warnings: list[str] = []
    # Author-calibrated scoring (``settings.audit_weights``); None → defaults.
    weights = settings.get("audit_weights") if isinstance(settings, dict) else None
    plan = plan_verification(audit_key, draft, blocks) if draft and not force_full else None
    if plan is not None:
        try:
            verified = await _verify_audit(
                settings, blocks, numbered_draft, plan, completion=completion, prepare=prepare, draft=draft, proof=proof,
            )
        except Exception as exc:  # noqa: BLE001 - a failed verification falls back to a full audit
            from app.llm.errors import recoverable_model_error

            if not recoverable_model_error(exc):
                raise
            verified = None
            warnings.append(f"修订复核未完成，改为完整审计：{exc}")
        if verified is not None:
            looked = await confirmed(
                with_what_was_there(merge_same(verified["issues"], _unit_ids(draft)), plan["previous"], draft), next_issue,
            )
            issues, next_issue = looked["kept"], looked["next_issue"]
            warnings.extend(looked["warnings"])
            hook_status = list(plan["previous"].get("hook_status", []))
            remember_run(
                audit_key, draft, verified["report"], blocks, mode=str(plan["previous"].get("mode", "full")),
                issues=issues, hook_status=hook_status, contract_status=verified["contract_status"],
                verify_chain=int((previous or {}).get("verify_chain", 0)) + 1, next_issue=next_issue,
            )
            warnings.extend(verified["warnings"])
            return _assemble(issues, ran=verified["calls"], failures=0, warnings=warnings, extra={
                "critic_budget": "verify",
                "critic_calls": verified["calls"] + looked["calls"],
                "dismissed_issues": looked["dismissed"],
                "checkers": verified["report"],
                "hook_status": hook_status,
                "contract_status": verified["contract_status"],
                "audit_mode": "verify",
                "prior_issue_ids": [item["issue_id"] for item in plan["previous"].get("issues", [])],
                "resolved_issues": verified["resolved"],
                "verification": verified["verification"],
                "changed_sentence_ids": verified["changed_ids"],
                "out_of_scope_dropped": verified["dropped"],
            }, weights=weights), warnings
    full = await _full_audit(
        settings, blocks, numbered_draft, completion=completion, prepare=prepare, draft=draft,
        # Every reading finds other slips: what passed its corrections is not proof-read from the start again.
        budget=budget, escalate_on=escalate_on, pages=proof and not force_full,
    )
    warnings.extend(full["warnings"])
    found = merge_same([*full["issues"], *_open_slips(previous, draft, force_full)], _unit_ids(draft)) if draft else full["issues"]
    looked = await confirmed(found, next_issue)
    issues, next_issue = looked["kept"], looked["next_issue"]
    warnings.extend(looked["warnings"])
    if draft:
        remember_run(
            audit_key, draft, full["memory_report"], blocks, mode=full["mode"],
            issues=issues, hook_status=full["hook_status"], contract_status=full["contract_status"], next_issue=next_issue,
        )
    return _assemble(issues, ran=full["ran"], failures=full["failures"], warnings=warnings, extra={
        "critic_budget": full["budget_used"],
        "critic_calls": full["calls"] + looked["calls"],
        "dismissed_issues": looked["dismissed"],
        "checkers": full["report"],
        "hook_status": full["hook_status"],
        "contract_status": full["contract_status"],
        "audit_mode": "full",
        "prior_issue_ids": [],
        "resolved_issues": [],
    }, weights=weights), warnings
