"""What somebody does not know yet is not said in front of him.

The plan had a line of its own for it: the guard on the threshold does not know
that the sheets are the list of names.  He had just been told that they were
scrap paper.  Then a neighbour asked over the guard's head 全页呢, and was told
誊清了，压在砚台下头.  Four critics had the line before them, and all four read
over it: asked whether somebody knows too much, they look at what he says and
never at what he gets to hear.

So every line gets its answer.  Which of the words spoken where he can hear
them come nearest to the thing, and would he know it after that?
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.json_schemas import object_schema
from app.story.cast import card_names, person_meant
from app.story.evidence import split_draft_units, verify_quote
from app.story.lead_names import seen_by

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
Prepare = Callable[[list[dict[str, str]]], list[dict[str, str]]] | None

MOST_LINES = 6
NOT_TOLD = "当着他说漏了"
HE_KNOWS, CANNOT_TELL, NOT_NEAR, NOT_THERE = "会知道", "听不出", "没有说起", "不在场"
_UNKNOWN = r"(?:并|还|尚|仍|也|都|此刻|至此|眼下|这时|现在|依旧|一直)*不(?:知道?|晓得|清楚)(?:道)?"
_WHO = re.compile(rf"^(?P<who>[^，。；：]{{1,20}}?){_UNKNOWN}[：:]?(?P<what>.+)$")
_AND_NOT = re.compile(rf"，?{_UNKNOWN}")
# 只知残字够认十一户, 以为全页在宋九手里: what he does know.
_KNOWS = re.compile(r"，(?:只|以为|当是|还当|而是)")
_SEVERAL = re.compile(r"[、和与及]")
_LINE = re.compile(r"^(K\d+) (.+?)不知道：(.+)$", re.MULTILINE)
_TEXT = {"type": "string"}
HEARD_SCHEMA = object_schema({"heard": {"type": "array", "items": object_schema(
    {"id": _TEXT, "where": _TEXT, "nearest": _TEXT, "verdict": {"type": "string", "enum": [HE_KNOWS, CANNOT_TELL, NOT_NEAR, NOT_THERE]}},
    ["id", "verdict"],
)}}, ["heard"])

HEARD_TASK = """【本轮只核对一件事：不该知道的人，有没有当场听了去】
下面每一条写着：谁，这一章里还不知道什么。一条一条回到正文里看，每一条都要答：
1. where：这个人在哪几段里就在跟前，听得见别人说话、看得见别人手里的东西，写段号，比如“P3～P9”。隔着屋子、走开了、压低声音避着他说的，都不算在跟前。整章没有这样的时候，verdict 写“不在场”。
2. nearest：他在跟前的那几段里，有人说出口的话，或者摆到他眼前的东西，哪一句离这件事最近，从正文里逐字抄一句。别人心里想的、叙述讲给读者听的，他听不见，不算。
3. verdict：他听了这一句、看了这一眼，会怎么样。
- “会知道”：说的就是这件事，或者接着他刚听过、看过的，一想就明白；
- “听不出”：说得含糊，或者说的是别的事；
- “没有说起”：他在跟前的时候，没有人说到它的边上，nearest 留空。
这时不用 issues，只输出 JSON：{"heard":[{"id":"K1","where":"P3～P9","nearest":"正文原话","verdict":"会知道/听不出/没有说起/不在场"}]}

【谁还不知道什么】
"""


def kept_from(project: dict[str, Any], chapter: dict[str, Any], draft: str) -> list[dict[str, str]]:
    """``{"id", "who", "what"}`` of what somebody other than the lead does not know and could hear in ``draft``."""
    plan = chapter.get("plan") if isinstance(chapter.get("plan"), dict) else {}
    names = card_names(project)
    lead = seen_by(project, plan, names)

    def there(person: str) -> bool:
        return any(alias in draft.casefold() for alias, name in names.items() if name == person) if person in names.values() else person in draft

    found: list[dict[str, str]] = []

    def keep(who: str, what: str) -> None:
        people = [person for part in _SEVERAL.split(who) if (person := person_meant(names, part.strip()))]
        what = _KNOWS.split(what)[0].strip("，。：: ")
        if len(what) > 3 and not any(name == lead and alias in who.casefold() for alias, name in names.items()) and any(map(there, people)):
            if all((who, what) != (row["who"], row["what"]) for row in found):
                found.append({"id": f"K{len(found) + 1}", "who": who, "what": what})

    limits = plan.get("knowledge_limits") if isinstance(plan.get("knowledge_limits"), list) else []
    for line in (part.strip() for limit in limits for part in re.split(r"[；。\n]", str(limit or ""))):
        if match := _WHO.match(line):
            for what in _AND_NOT.split(match["what"]):
                keep(match["who"], what)
    for row in plan.get("rounds") if isinstance(plan.get("rounds"), list) else []:
        for item in (row.get("unsaid") or []) if isinstance(row, dict) else []:
            if isinstance(item, dict) and item.get("before") and item.get("what"):
                keep(str(item["before"]), str(item["what"]))
    return found[:MOST_LINES]


def render_kept(rows: list[dict[str, str]]) -> str:
    """The numbered lines as they go to whoever answers them; ``_kept`` reads them back."""
    return "\n".join(f"{row['id']} {row['who']}不知道：{row['what']}" for row in rows)


def _kept(block: str) -> dict[str, tuple[str, str]]:
    return {code: (who, what) for code, who, what in _LINE.findall(block)}


def _units_of(draft: str, quote: Any) -> tuple[str, list[str]]:
    """The passage as it stands in the draft, and the numbers of its sentences."""
    located = verify_quote(draft, str(quote or "").strip().strip("“”\"「」"), aside=True)
    if not located["verified"]:
        return "", []
    first, last = located["start"], located["start"] + len(located["quote"])
    return located["quote"], [code for code, start, sentence in split_draft_units(draft) if start < last and start + len(sentence) > first][:3]


def _answered(block: str, draft: str) -> Callable[[dict[str, Any]], None]:
    rows = _kept(block)

    def check(answer: dict[str, Any]) -> None:
        heard = {str(item.get("id", "")).strip().upper(): item for item in answer.get("heard") or [] if isinstance(item, dict)}
        faults = [f"{code} 没有回答" for code in rows if code not in heard]
        faults += [
            f"{code} 判了“{HE_KNOWS}”，nearest 却不是正文里的原话，请逐字抄他听见、看见的那一句"
            for code, item in heard.items() if code in rows and item.get("verdict") == HE_KNOWS and not _units_of(draft, item.get("nearest"))[0]
        ]
        if faults:
            raise ValueError("；".join(faults[:4]))

    return check


def said_before_him(answer: dict[str, Any], block: str, draft: str) -> list[dict[str, Any]]:
    """The lines that were given away, as findings of the audit."""
    rows, found = _kept(block), []
    for item in answer.get("heard") or []:
        who, what = rows.get(str(item.get("id", "")).strip().upper(), ("", "")) if isinstance(item, dict) else ("", "")
        if not who or item.get("verdict") != HE_KNOWS:
            continue
        quote, units = _units_of(draft, item.get("nearest"))
        if not units or any(row["evidence_ids"] == units and row["who"] == who for row in found):
            continue
        found.append({
            "checker": "character", "category": f"人物记忆与能力/{NOT_TOLD}", "severity": "medium", "who": who,
            "message": f"“{quote[:40]}”是{who}在跟前听得见、看得见的，他一听就知道了“{what[:40]}”，可这一章里他还不知道",
            "suggestion": f"{who}在跟前时只说他听不出来的半句，或者用眼神、手势带过，要紧的话等他不在跟前再说"[:160],
            "evidence_ids": units, "evidence": [], "authority_evidence": f"{who}不知道：{what}", "transition": "无",
            "reason": "逐条核对谁还不知道什么时发现",
        })
    return [{key: value for key, value in row.items() if key != "who"} for row in found]


async def listen(
    settings: dict[str, Any], block: str, numbered_draft: str, draft: str, *, system: str, completion: Completion, prepare: Prepare,
) -> dict[str, Any]:
    """One reader who answers every line; when he fails, that is told and costs nothing else."""
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": f"【候选草稿（每句前为证据编号）】\n{numbered_draft}"},
        {"role": "user", "content": HEARD_TASK + block},
    ]
    try:
        answer, noted = await completion(
            {**settings, "_critic_budget": "hearing"}, prepare(messages) if prepare is not None else messages,
            temperature=0.1, max_tokens=300 + 110 * len(_kept(block)), timeout_seconds=120,
            validate=_answered(block, draft), schema=HEARD_SCHEMA, workload="critic",
        )
    except Exception as exc:  # noqa: BLE001 - the audit is whole without this reading
        from app.llm.errors import recoverable_model_error

        if not recoverable_model_error(exc):
            raise
        return {"issues": [], "warnings": [f"谁当场听见了什么，没有核对成：{exc}"], "ran": 1, "report": [{"checker": "hearing", "status": "failed", "issues": 0}]}
    issues = said_before_him(answer, block, draft)
    return {"issues": issues, "warnings": list(noted), "ran": 1, "report": [{"checker": "hearing", "status": "completed", "issues": len(issues)}]}
