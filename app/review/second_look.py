"""A second reading of serious audit findings before they count.

Critics compare a draft with pages of authority text and sometimes get it
wrong: they misread a date, take a guess for a fact, or report exactly what
the chapter contract asked for.  One such finding fails a sound chapter, and
the revision it causes spoils the text.  A real contradiction survives a
second look, so every high or medium finding is judged again next to the
authority line it relies on.  Rejected findings stay in the audit as
``dismissed_issues`` and cost nothing.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.story.evidence import (
    CONTRADICTION_CHECKERS,
    _parse_ids,
    _resolve_ids,
    apply_contradiction_conditions,
    downgrade_self_cleared,
    verify_quote,
)
from app.story.memory import relevance

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Prepare = Callable[[list[dict[str, str]]], list[dict[str, str]]] | None

MAX_FINDINGS = 8
CONFIRMED = "confirmed"
AUTHORITY_MATCH = 0.75
MIN_AUTHORITY = 6
RELATED_LINES = 2
LINE_CHARS = 320
CONTRACT_CHARS = 4000
RECKONING_CHARS = 2400

_TEXT = {"type": "string"}
SECOND_LOOK_SCHEMA = object_schema({
    "results": {
        "type": "array", "maxItems": MAX_FINDINGS,
        "items": object_schema(
            {
                "id": _TEXT, "check": _TEXT, "authority": _TEXT,
                "verdict": {"type": "string", "enum": ["keep", "reject"]},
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
- “只是省写了中间那一天”：正文从一天跳到了另一天，或者忽然说已经过了几夜、做了几回，中间却一句交代也没有，读者会以为还是同一天，就是漏写了，authority 抄写写到日子的那一句正文；
- “合同这一章没有列”：作者规则写明每一章都要有、整本都要守的事，这一章没有做到就是没有做到，authority 抄写那条规则。
判 keep 要同时做到：authority 逐字抄写一句资料原文（两处正文自相矛盾时，抄写其中一处正文），check 写明正文哪里和它不能同时成立。视角、人称类问题不需要 authority，check 写明越界在哪一句。
以“又来一遍”开头的问题不看矛盾不矛盾，只看读者从这几句里有没有得到新东西：没有就判 keep，authority 抄写前文里的那一句；只是提一句、接着用它往前走了，就判 reject。
只判断列出的问题，不提新问题，每个编号都要有结果。
本轮输出格式改为：{"results":[{"id":"I1","check":"不超过60字","authority":"资料原文","verdict":"keep/reject"}]}"""


def _authority_lines(blocks: dict[str, str]) -> list[str]:
    lines = [line.strip().lstrip("- ") for text in blocks.values() for line in str(text or "").splitlines()]
    return list(dict.fromkeys(line for line in lines if len(line) >= MIN_AUTHORITY))


def _related(issue: dict[str, Any], lines: list[str]) -> list[str]:
    """The line the critic cited when it exists, then the lines closest to the finding."""
    claimed = str(issue.get("authority_evidence", "") or "").strip()
    cited = [
        line for line in lines if len(claimed) >= MIN_AUTHORITY and verify_quote(line, claimed, AUTHORITY_MATCH)["verified"]
    ][:1]
    subject = f"{issue.get('message', '')} {claimed}"
    ranked = sorted(lines, key=lambda line: relevance(subject, line[:LINE_CHARS]), reverse=True)
    near = [line for line in ranked[:RELATED_LINES + 1] if line not in cited and relevance(subject, line[:LINE_CHARS]) > 0]
    return [line[:LINE_CHARS] for line in [*cited, *near[:RELATED_LINES]]]


def _describe(issue: dict[str, Any], draft: str, lines: list[str]) -> str:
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
    ))


def second_look_messages(
    issues: list[dict[str, Any]], blocks: dict[str, str], numbered_draft: str, draft: str, system: str
) -> list[dict[str, str]]:
    """System and draft repeat the critics' own prefix, so an endpoint can reuse its cache."""
    lines = _authority_lines(blocks)
    contract = str(blocks.get("route", "") or "").strip()[:CONTRACT_CHARS]
    reckoning = str(blocks.get("matters", "") or "").strip()[:RECKONING_CHARS]
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"【候选草稿（每句前为证据编号）】\n{numbered_draft}"},
        {"role": "user", "content": (
            f"{SECOND_LOOK_TASK}\n\n"
            + (f"【章节合同（写手收到的是同一份）】\n{contract}\n\n" if contract else "")
            + (f"【日子与没办完的事（天数由程序按日期算好）】\n{reckoning}\n\n" if reckoning else "")
            + "【要复判的问题】\n" + "\n".join(_describe(issue, draft, lines) for issue in issues)
        )},
    ]


def _against_the_ground(quote: str, blocks: dict[str, str]) -> bool:
    """Whether the authority is one of the few facts the whole book stands on."""
    return bool(verify_quote(str(blocks.get("grounds", "") or ""), quote, AUTHORITY_MATCH).get("verified"))


def _serious(issue: dict[str, Any]) -> bool:
    return str(issue.get("severity", "")).lower() in {"high", "medium"}


def _validate(result: dict[str, Any]) -> None:
    if not isinstance(result.get("results"), list):
        raise ValueError("字段 results 必须是数组")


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
    lower.
    """
    for issue in issues:
        apply_contradiction_conditions(issue)
        downgrade_self_cleared(issue)
    doubted = [item for item in issues if _serious(item) and item.get("second_look") != CONFIRMED][:MAX_FINDINGS]
    if not doubted:
        return {"kept": issues, "dismissed": [], "warnings": [], "calls": 0}
    messages = second_look_messages(doubted, blocks, numbered_draft, draft, system)
    if prepare is not None:
        messages = prepare(messages)
    try:
        result, warnings = await completion(
            {**settings, "_critic_budget": "second_look"},
            messages,
            temperature=0.1,
            max_tokens=250 + 170 * len(doubted),
            timeout_seconds=150,
            validate=_validate,
            schema=SECOND_LOOK_SCHEMA,
            workload="critic",
            think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - without a second look the first reading stands
        from app.llm.errors import recoverable_model_error

        if not recoverable_model_error(exc):
            raise
        return {"kept": issues, "dismissed": [], "warnings": [f"严重问题复判未完成，按第一次审校结论处理：{exc}"], "calls": 1}
    verdicts = {
        str(item.get("id", "")).strip().strip("[]").upper(): item for item in result["results"] if isinstance(item, dict)
    }
    sources = "\n".join([*(str(text or "") for text in blocks.values()), draft])
    kept, dismissed = [], []
    for issue in issues:
        verdict = verdicts.get(str(issue["issue_id"]).upper()) if issue in doubted else None
        if verdict is None:
            kept.append(issue)
            continue
        check = str(verdict.get("check", "") or "").strip()[:160]
        if str(verdict.get("verdict", "")).strip().lower() == "reject":
            dismissed.append({
                **{key: issue.get(key, "") for key in ("issue_id", "checker", "category", "severity", "message")},
                "evidence_ids": issue.get("evidence_ids", []), "reason": check,
            })
            continue
        confirmed = {**issue, "second_look": CONFIRMED, "second_look_note": check}
        authority = str(verdict.get("authority", "") or "").strip()
        found = verify_quote(sources, authority, AUTHORITY_MATCH) if len(authority) >= MIN_AUTHORITY else {}
        if found.get("verified"):
            confirmed["authority_evidence"] = found["quote"]
            if _against_the_ground(found["quote"], blocks) and str(issue.get("severity", "")).lower() == "medium":
                confirmed.update(original_severity="medium", severity="high", note="和全书的底相反，由中升为高")
        elif str(issue.get("checker", "")) in CONTRADICTION_CHECKERS:
            confirmed["needs_review"] = True
            if str(issue.get("severity", "")).lower() == "high":
                confirmed.update(original_severity="high", severity="medium", note="复判没有找到能对上的依据原文，由高降为中并待复核")
        kept.append(confirmed)
    return {"kept": kept, "dismissed": dismissed, "warnings": [f"严重问题复判：{item}" for item in warnings], "calls": 1}
