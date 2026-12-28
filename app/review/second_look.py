"""A second reading of serious audit findings before they count.

Critics compare a draft with pages of authority text and sometimes get it
wrong: they misread a date, take a guess for a fact, or report exactly what
the chapter contract asked for.  One such finding fails a sound chapter, and
the revision it causes spoils the text.  A real contradiction survives a
second look, so every high or medium finding is judged again next to the
authority line it relies on.  Rejected findings stay in the audit as
``dismissed_issues`` and cost nothing.

What is confirmed goes on in the words it was confirmed in.  第一行那个李阿六
stood against 第三行，李阿六, and the finding added a guess, that his name should
be in the eighth line or below.  The editor put the first right; the guess was
still there to be answered, so the next one moved the name to the ninth line
and made up another man for the third.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.llm.together import is_roomy
from app.story.clauses import pairs
from app.story.clock import clock_steps
from app.story.debate import left_unsaid
from app.story.evidence import (
    CONTRADICTION_CHECKERS,
    _parse_ids,
    _resolve_ids,
    apply_contradiction_conditions,
    downgrade_self_cleared,
    verify_quote,
)
from app.story.memory import nearness

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Prepare = Callable[[list[dict[str, str]]], list[dict[str, str]]] | None

MAX_FINDINGS = 8
CONFIRMED = "confirmed"
AUTHORITY_MATCH = 0.75
MIN_AUTHORITY = 6
RELATED_LINES = 2
# A finding with so much of an argument in it is about that argument.
SAME_ARGUMENT = 0.4
_ARGUED = re.compile(r"对手.{0,12}(?:论点|理由|反驳|软肋)|最强论点")
# Several facts cited in one line, what a quotation is wrapped in, and what says where it is from.
_SEVERAL, _AROUND = re.compile(r"[；;｜|＋+\n]"), " “”‘’「」『』\"'。"
_FROM = re.compile(r"^\s*(?:第\s*\d{1,3}\s*章|[A-Z]{1,2}\d{1,3})\s*[：:]\s*")
# 中间只是未写收起，读完接得上: whoever withdraws it sees the gap himself and fills it in.  When two others have stumbled over it
# as well, half a sentence is cheaper than a third reader who does.
_LEFT_OUT = re.compile(r"(?:未|没有?|省[去略]?了?|略[去过]?了?|少)(?:写|交代|提到|说明)|省略|可补|补得上")
LINE_CHARS = 320
CONTRACT_CHARS = 4000
RECKONING_CHARS = 2400
# Blocks that were noted down after a chapter was written.  Notes go wrong, the pages of the book do not.
NOTES = {"facts", "matters", "characters", "epistemic", "relationships", "continuity_state", "threads"}
PAGE, NOTED = "书里原话", "后来记的"

_TEXT = {"type": "string"}
SECOND_LOOK_SCHEMA = object_schema({
    "results": {
        "type": "array", "maxItems": MAX_FINDINGS,
        "items": object_schema(
            {
                "id": _TEXT, "check": _TEXT, "authority": _TEXT,
                "verdict": {"type": "string", "enum": ["keep", "reject"]}, "fix": _TEXT,
            },
            ["id", "verdict"],
        ),
    },
})

SECOND_LOOK_TASK = """【本轮为问题复判，不是重新审计】
审计员对候选草稿提出了下列问题（带编号），每条附有它引用的依据，以及资料里相关的原文。逐条回到正文和原文，重新判断它是不是真的写错了。
有下列任一情况就判 reject：
- 正文里写出了变化是怎样发生的（当场拆开、交还、说破、换人、改主意等），前后能接上；
- 依据说的不是同一个人、同一件东西或同一个时候，或者资料里根本没有这句依据；
- 两种说法可以同时成立：正文或资料里看得出一方在猜、在说谎、知道得不全，或者只是详略不同；
- 日期、天数、数量重新算过以后其实对得上（在 check 里先写出两边的数，再下判断）；“日子与没办完的事”里的天数是程序算好的，以它为准；
- 章节合同就是要求人物这样做、这样说；
- 它只是说“可以更清楚”“没有解释”“略显突兀”，或者它说缺的内容正文里已经写到了。
下面这些不能当作 reject 的理由，照样判 keep：
- “也许只是那一会儿”“可能另有一回”“他大概是指别的”：要靠正文和资料都没有写出来的情形才说得通，读者也看不到它，就是没说通；
- “合同也是这样写的”：合同里的日期、天数、数量、东西在哪，和程序算的、和前文对不上时，是合同写错了；
- “资料没有写，不能证明它没发生过”：正文说从前有过一件事，前文原文里却找不到，就是写错了，authority 抄写最接近的那句前文；
- “没写人物有反应，所以不矛盾”：人物亲口说出的事和前面已经认定的事相反，而正文没有交代谁弄错了，就是矛盾；
- “资料没有专门写这一条”：正文写到另一个时代、另一处地方、另一门行当，却用了只有本书这个世界才有的东西和规矩，常识就是依据，authority 写成“常识：……”；
- “规矩里没有写要这样做”“也许后来才做”：照常理少了这一步事情就不成（没有生火却端出热饭，没有解缆船却走远了），正文写明还没有做，往后也没有写做了，就是写错了，authority 抄写正文里那一句；
- “资料没有写两处隔多远、这件事要多久，无从判错”：拿写过的相近的路、相近的活作比，照常理最快也来不及，就是写错了，authority 抄写拿来作比的那一句；
- “只是省写了中间那一天”：正文从一天跳到了另一天，或者忽然说已经过了几夜、做了几回，中间却一句交代也没有，读者会以为还是同一天，就是漏写了，authority 抄写写到日子的那一句正文；
- “也可以理解成另一个意思”“说得含混，不算写错”：照字面读，读者头一个想到的就是和依据相反的意思，那就是写错了，要改到不会读错；
- “依据只写了那一天、那一件”：依据写明了每天怎么变、怎么换算，别的日子照着就算得出来，算出来对不上就是写错了，check 里写出算出来的数；
- “资料里就是这样记的”：标着“后来记的”的几句（摘要、事实、没办完的事办到哪一步）是一章写完以后归纳出来的，会记错；它和标着“书里原话”的句子对不上时，以书里原话为准，check 写明读者照书里原话会怎么想；
- “他是被别的事绊住了”“规矩没有要求他再去一回”：人物自己在这一章里说好了什么时候回来、什么时候去做，到了时候正文既没有写他做，也没有写他误了，读者会一直等着那一下，就是漏写了，authority 抄写他说好的那一句；
- “合同这一章没有列”：作者规则写明每一章都要有、整本都要守的事，这一章没有做到就是没有做到，authority 抄写那条规则。
判 keep 要同时做到：authority 逐字抄写一句资料原文（两处正文自相矛盾时，抄写其中一处正文），check 写明正文哪里和它不能同时成立。视角、人称类问题不需要 authority，check 写明越界在哪一句。
以“又来一遍”开头的问题不看矛盾不矛盾，只看读者从这几句里有没有得到新东西：没有就判 keep，authority 抄写前文里的那一句；只是提一句、接着用它往前走了，就判 reject。
以“读不通”“改坏了”开头的问题，照字面从头读到那一句：读者会读成另一个意思，或者要倒回去才明白，就判 keep，authority 抄写本稿里和它对不上的那一句；往下两三句自己就说清楚了，判 reject。
一条问题说到几处、几个钟点的，一处一处对：只要有一处成立就判 keep，check 写成立的那一处。两个钟点隔多久，以“钟点隔多久”里程序算好的为准。
写着“上一轮刚改过”的，两头都看：照这条问题改回去，上一轮的毛病就又回来了。现在这样写，照字面读得通，按写明的一种算法也算得对，就判 reject；现在这样确实说不通，才判 keep，check 写明怎样写两头都对得上。
""" + (_FIX := """判 keep 的再写 fix：只为 check 里写着成立的那一处，说清哪一句改成什么样，牵动越少越好。两处自相矛盾的，留下资料撑得住的那一处，改另一处。审计员的说法和建议里猜的、资料对不上的那一半，不写进 fix。判 reject 的，fix 写空字符串。
""") + """只判断列出的问题，不提新问题，每个编号都要有结果。
本轮输出格式改为：{"results":[{"id":"I1","check":"不超过60字","authority":"资料原文","verdict":"keep/reject","fix":"不超过60字"}]}"""


# Two readers disagree.  Asked to judge and to say why in one breath, the second
# one talks a mistake away: 两夜可同报一时辰, where the hour moves on every day.
# Whoever has to judge the excuse itself does not make it.
APPEAL_TASK = """【本轮为撤回的复核，不是重新审计】
审计员对候选草稿提出了下列问题，第二位读者要把它们撤回，理由写在“撤回的理由”里。你来定：这条理由站不站得住。
把自己当成头一次读到这里的读者，手里只有正文和资料，逐条做三步：
1. 先不看理由，自己把那几句照字面读一遍；有日期、时刻、天数、数目的，自己重新算一遍，两个钟点隔多久以“钟点隔多久”里程序算好的为准。
2. 再看理由：它说的那个解释，正文或资料里有没有一句话写出来？
3. 理由答的是不是问题说的那件事？问题说讲了两遍，理由却说内容不矛盾，就是没有答；问题说到两处，理由只圆得过一处，另一处就还成立。
理由站不住，问题成立，判 keep：
- 它靠的是正文和资料都没有写出来的情形，或者要读者自己替作者圆过去：“可以指另一回”“可能是同一样东西”“也可以理解成”“未必那么准”；
- 照资料里写明的规矩（每天怎么变、怎么换算、谁会谁不会）算一遍，它就不成立；
- 它靠的是标着“后来记的”的一句，而前面书里原话说的正相反：笔记是写完以后归纳的，会记错；
- 它只说“资料没有写要这样做”，可照常理人人都知道少了这一步事情就不成，正文又写明没有做；
- 它只说“没有写隔多远、要多久，算不出来”，可拿写过的相近的路、相近的活一比，最快也来不及；
- 它替人物找了没有做的缘故，可人物自己在正文里说好了要做，后面一个字也没有提做了还是误了；
- 它承认写得含混：读者头一个想到的意思是错的，就该改。
理由站得住，判 reject：
- 正文或资料里有一句明明白白的话支持它，authority 就抄那一句；
- 问题说的本来就不是矛盾，或者是读者根本不会在意的小处。
""" + _FIX + """每个编号都要有结果，不提新问题。
本轮输出格式改为：{"results":[{"id":"I1","check":"算出来的数，或者那一句话在哪里，不超过60字","authority":"和正文打架的那一句，或者支持撤回的那一句","verdict":"keep/reject","fix":"不超过60字"}]}"""


# What nobody says contradicts nothing.  An argument that was missing was reported in three audits of one chapter, and withdrawn
# in all three: 未出现在对手台词里, 属详略, 不是事实矛盾.
MISSING_ARGUMENT = (
    "以上两边都一样：问题说的是对手的哪一条理由没有人说出口，就不看矛盾不矛盾。“交锋结构”里每一条最强论点都要有人当面说出来，“只是详略”不算理由。"
    "正文里有人当面说了这条意思，authority 逐字抄他那一句，判 reject；翻遍了谁也没有说，判 keep，authority 抄这条论点，fix 写由谁在哪一句以后说出来。"
)


def _source(key: str, line: str) -> str:
    if key == "near" or line.startswith("【前文原文】"):
        return PAGE
    return NOTED if key in NOTES else ""


def _authority_lines(blocks: dict[str, str]) -> dict[str, str]:
    """Every line of the authority texts, with what kind of source it is from."""
    lines: dict[str, str] = {}
    for key, text in blocks.items():
        for line in (part.strip().lstrip("- ") for part in str(text or "").splitlines()):
            if len(line) >= MIN_AUTHORITY:
                lines.setdefault(line, _source(key, line))
    return lines


def _facts_in(authority: Any) -> list[str]:
    """What a finding cites, taken apart where it cites several facts in one line, without the marks around them."""
    return [fact for part in _SEVERAL.split(str(authority or "")) if len(fact := _bare(part)) >= MIN_AUTHORITY]


def _bare(quote: Any) -> str:
    """A quotation without its marks and without the 第19章： in front of it, which no page has."""
    return _FROM.sub("", str(quote or "").strip().strip(_AROUND)).strip(_AROUND)


def _on_record(sources: str, *cited: Any) -> str:
    """The first of ``cited`` that the sources hold, in their words; "" when they hold none of it.

    一支线香燃半个时辰，合四刻；六月初三涨潮未时七刻 stands nowhere in one line, and
    both halves are true.  Such a finding, confirmed by a second reader, went for
    one without a ground, and nobody mended what it was about.
    """
    whole = [[_bare(text)] for text in cited]
    for facts in [*whole, *(_facts_in(text) for text in cited)]:
        located = [verify_quote(sources, fact, AUTHORITY_MATCH, aside=True) for fact in facts if len(fact) >= MIN_AUTHORITY]
        if found := [item["quote"] for item in located if item["verified"]]:
            return "；".join(dict.fromkeys(found))
    return ""


def _related(issue: dict[str, Any], lines: dict[str, str]) -> list[str]:
    """The lines the critic cited where they exist, then the lines closest to the finding."""
    claimed = str(issue.get("authority_evidence", "") or "").strip()
    whole = next((line for line in lines if len(claimed) >= MIN_AUTHORITY and verify_quote(line, claimed, AUTHORITY_MATCH)["verified"]), "")
    cited = [whole] if whole else list(dict.fromkeys(
        found for fact in _facts_in(claimed)
        if (found := next((line for line in lines if verify_quote(line, fact, AUTHORITY_MATCH)["verified"]), ""))
    ))[:RELATED_LINES]
    subject = f"{issue.get('message', '')} {claimed}"
    ranked = sorted(zip(nearness(subject, [line[:LINE_CHARS] for line in lines]), lines, strict=True), key=lambda row: row[0], reverse=True)
    near = [line for score, line in ranked[:RELATED_LINES + 1] if score > 0 and line not in cited]
    return [(f"（{lines[line]}）" if lines[line] else "") + line[:LINE_CHARS] for line in [*cited, *near[:RELATED_LINES]]]


def _describe(issue: dict[str, Any], draft: str, lines: dict[str, str], reason: str = "") -> str:
    quotes = "｜".join(
        f"{item['id']}「{item['quote'][:120]}」"
        for item in _resolve_ids(draft, _parse_ids(issue.get("evidence_ids", []))) if item.get("verified")
    )
    related = _related(issue, lines)
    return "\n".join((
        f"[{issue['issue_id']}]（{issue.get('category') or issue.get('checker')}）问题：{issue.get('message', '')}",
        f"  正文：{quotes or '（没有给出句子）'}",
        f"  审计员引用的依据：{issue.get('authority_evidence') or '（没有写）'}",
        "  资料原文：" + ("｜".join(related) if related else "（资料里没有找到相关的句子）"),
        *([f"  钟点隔多久（程序算好的）：{'；'.join(steps)}"] if (steps := clock_steps(f"{issue.get('message', '')}\n{quotes}")) else []),
        *([f"  上一轮刚改过：原来写的是「{issue['was']}」" + (f"；当时要改，是因为：{issue['was_wrong']}" if issue.get("was_wrong") else "")]
          if issue.get("was") else []),
        *([f"  撤回的理由：{reason}"] if reason else []),
    ))


def second_look_messages(
    issues: list[dict[str, Any]], blocks: dict[str, str], numbered_draft: str, draft: str, system: str,
    reasons: dict[str, str] | None = None,
) -> list[dict[str, str]]:
    """System and draft repeat the critics' own prefix, so an endpoint can reuse its cache.

    With ``reasons``, by issue id, it is the withdrawal that is judged.
    """
    lines = _authority_lines(blocks)
    contract = str(blocks.get("route", "") or "").strip()[:CONTRACT_CHARS]
    reckoning = str(blocks.get("matters", "") or "").strip()[:RECKONING_CHARS]
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"【候选草稿（每句前为证据编号）】\n{numbered_draft}"},
        {"role": "user", "content": (
            f"{APPEAL_TASK if reasons else SECOND_LOOK_TASK}\n\n"
            + (f"{MISSING_ARGUMENT}\n\n" if str(blocks.get("debate", "") or "").strip() else "")
            + (f"【章节合同（写手收到的是同一份）】\n{contract}\n\n" if contract else "")
            + (f"【日子与没办完的事（天数由程序按日期算好）】\n{reckoning}\n\n" if reckoning else "")
            + "【要复判的问题】\n"
            + "\n".join(_describe(issue, draft, lines, (reasons or {}).get(str(issue["issue_id"]), "")) for issue in issues)
        )},
    ]


def _against_the_ground(quote: str, blocks: dict[str, str]) -> bool:
    """Whether the authority is one of the few facts the whole book stands on."""
    grounds = str(blocks.get("grounds", "") or "")
    return any(verify_quote(grounds, fact, AUTHORITY_MATCH).get("verified") for fact in (quote, *_facts_in(quote)))


def _serious(issue: dict[str, Any]) -> bool:
    return str(issue.get("severity", "")).lower() in {"high", "medium"}


def _known_to_be_unsaid(issue: dict[str, Any], unsaid: list[str]) -> None:
    """Confirms that the opponent's best argument is missing, where the program has looked through all that is said.

    Twice the critic had found that nobody holds his broken fingers and the two 刻 he is still out against him, and twice
    it was withdrawn: 属交锋详略，非事实矛盾, and then 断指见P6, where the narrator speaks of them.
    """
    if issue.get("checker") != "debate" and not _ARGUED.search(f"{issue.get('message', '')}{issue.get('authority_evidence', '')}"):
        return
    about = pairs(f"{issue.get('message', '')}。{issue.get('authority_evidence', '')}")
    argument = next((line for line in unsaid if len(pairs(line) & about) >= SAME_ARGUMENT * len(pairs(line))), "")
    if argument:
        issue.update(second_look=CONFIRMED, second_look_note=f"程序查过：全章没有一个人把这一条说出口：{argument[:80]}", authority_evidence=argument)


def _validate(result: dict[str, Any]) -> None:
    if not isinstance(result.get("results"), list):
        raise ValueError("字段 results 必须是数组")


def _rejects(verdict: dict[str, Any]) -> bool:
    return str(verdict.get("verdict", "")).strip().lower() == "reject"


def _said(verdict: dict[str, Any], key: str = "check") -> str:
    return str(verdict.get(key, "") or "").strip()[:160]


async def second_look(
    settings: dict[str, Any],
    issues: list[dict[str, Any]],
    blocks: dict[str, str],
    numbered_draft: str,
    *,
    draft: str,
    system: str,
    completion: Completion,
    prepare: Prepare = None,
) -> dict[str, Any]:
    """``{"kept", "dismissed", "warnings", "calls"}`` for findings that have ids.

    Findings without a verdict are kept.  A contradiction confirmed without
    any authority line that exists is kept for the author to check, one step
    lower.  A withdrawal is read by a third reader, who has only its reason to
    judge: two of three decide.  What several critics have stumbled over, and is
    withdrawn as something merely left out, stays as a small thing to mend.  Whoever confirms a finding says what of it holds
    and how that is mended, and this takes the place of the first suggestion.
    """
    unsaid = left_unsaid(str(blocks.get("debate", "") or ""), draft)
    for issue in issues:
        apply_contradiction_conditions(issue)
        downgrade_self_cleared(issue)
        _known_to_be_unsaid(issue, unsaid)
    doubted = [item for item in issues if _serious(item) and item.get("second_look") != CONFIRMED][:MAX_FINDINGS]
    if not doubted:
        return {"kept": issues, "dismissed": [], "warnings": [], "calls": 0}

    async def judged(asked: list[dict[str, Any]], reasons: dict[str, str]) -> tuple[dict[str, dict[str, Any]], list[str]]:
        messages = second_look_messages(asked, blocks, numbered_draft, draft, system, reasons)
        result, noted = await completion(
            {**settings, "_critic_budget": "appeal" if reasons else "second_look"},
            prepare(messages) if prepare is not None else messages,
            temperature=0.1,
            max_tokens=250 + 230 * len(asked),
            timeout_seconds=150,
            validate=_validate,
            schema=SECOND_LOOK_SCHEMA,
            workload="critic",
            think=CHECK,
        )
        return {
            str(item.get("id", "")).strip().strip("[]").upper(): item for item in result["results"] if isinstance(item, dict)
        }, noted

    from app.llm.errors import recoverable_model_error

    try:
        verdicts, warnings = await judged(doubted, {})
    except Exception as exc:  # noqa: BLE001 - without a second look the first reading stands
        if not recoverable_model_error(exc):
            raise
        return {"kept": issues, "dismissed": [], "warnings": [f"严重问题复判未完成，按第一次审校结论处理：{exc}"], "calls": 1}
    calls = 1
    withdrawn = {
        str(issue["issue_id"]): _said(verdict) for issue in doubted
        if _rejects(verdict := verdicts.get(str(issue["issue_id"]).upper(), {}))
    }
    if withdrawn and is_roomy(settings):
        calls += 1
        try:
            appeals, more = await judged([issue for issue in doubted if str(issue["issue_id"]) in withdrawn], withdrawn)
            warnings = [*warnings, *more]
            verdicts.update({key: verdict for key, verdict in appeals.items() if verdict.get("verdict") and not _rejects(verdict)})
        except Exception as exc:  # noqa: BLE001 - the withdrawal stands
            if not recoverable_model_error(exc):
                raise
            warnings = [*warnings, f"撤回的理由没有复核成，照撤回处理：{exc}"]
    sources = "\n".join([*(str(text or "") for text in blocks.values()), draft])
    kept, dismissed = [], []
    for issue in issues:
        verdict = verdicts.get(str(issue["issue_id"]).upper()) if issue in doubted else None
        if verdict is None:
            kept.append(issue)
            continue
        check = _said(verdict)
        if _rejects(verdict) and issue.get("also_found_by") and _LEFT_OUT.search(check):
            kept.append({
                **issue, "severity": "low", "original_severity": issue.get("severity", ""), "second_look": CONFIRMED,
                "second_look_note": f"几处审校都读到这里接不上，复判的人也说是没有写出来：{check}。补半句，或者把后一处改成接着前一处写",
            })
            continue
        if _rejects(verdict):
            dismissed.append({
                **{key: issue.get(key, "") for key in ("issue_id", "checker", "category", "severity", "message")},
                "evidence_ids": issue.get("evidence_ids", []), "reason": check,
            })
            continue
        confirmed = {**issue, "second_look": CONFIRMED, "second_look_note": check, "suggestion": _said(verdict, "fix") or issue.get("suggestion", "")}
        # “他只写抱灯上台，全文没有取纸卷的句子” is his reason and no quotation: then the one the finding came with counts.
        if found := _on_record(sources, verdict.get("authority"), issue.get("authority_evidence")):
            confirmed["authority_evidence"] = found
            if _against_the_ground(found, blocks) and str(issue.get("severity", "")).lower() == "medium":
                confirmed.update(original_severity="medium", severity="high", note="和全书的底相反，由中升为高")
        elif str(issue.get("checker", "")) in CONTRADICTION_CHECKERS:
            confirmed["needs_review"] = True
            if str(issue.get("severity", "")).lower() == "high":
                confirmed.update(original_severity="high", severity="medium", note="复判没有找到能对上的依据原文，由高降为中并待复核")
        kept.append(confirmed)
    return {"kept": kept, "dismissed": dismissed, "warnings": [f"严重问题复判：{item}" for item in warnings], "calls": calls}
