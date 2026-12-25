"""Deterministic editorial gates and refinement ranking."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from app.story.evidence import CONTRADICTION_CHECKERS
from app.story.fact_slips import SLIPS
from app.writing.prose import _director_candidate_gate_failures


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()

def _audit_issues(result: dict[str, Any]) -> list[dict[str, Any]]:
    issues = []
    for source, values in (
        ("本地", result.get("local_checks", {}).get("issues", [])),
        ("AI", result.get("issues", [])),
    ):
        for item in values if isinstance(values, list) else []:
            if isinstance(item, dict):
                issues.append({**item, "source": source})
    return issues[:8]


def _systemic_quality_issues(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Issues that point at the plan or prompts rather than one chapter.

    Only cross-chapter repetition, stalled or off-target arcs and era-language
    drift qualify.  Ordinary per-chapter findings – including the focused
    critic family "时间线、因果与弃坑" – must not count, otherwise every chapter
    with one timeline nitpick tripped the systemic breaker after three chapters.
    """
    systemic_categories = {
        "跨章重复段落", "跨章重复长句", "重复段落", "重复内容",
        "剧情停滞", "章节目标偏离", "时代语汇失真",
    }
    systemic = []
    for item in _audit_issues(result):
        category = str(item.get("category", ""))
        severity = str(item.get("severity", "")).lower()
        if severity == "low":
            continue
        if (
            category in systemic_categories
            or any(marker in category for marker in ("跨章", "阶段偏离", "目标偏离", "时代语汇"))
            or (severity == "high" and any(marker in category for marker in ("重复", "目标")))
        ):
            systemic.append(item)
    return systemic


def _quality_directives(result: dict[str, Any]) -> list[str]:
    directives: list[str] = []
    issues = _audit_issues(result)
    local_issues = [item for item in issues if item.get("source") == "本地"]
    # AI audit may lower the score correctly while proposing a new future
    # foreshadowing or prop. Do not feed creative audit hallucinations into the
    # next draft when deterministic findings already give a sufficient brief.
    for issue in (local_issues or issues):
        category = str(issue.get("category", "问题"))
        suggestion = str(issue.get("suggestion", "")).strip()
        message = str(issue.get("message", "")).strip()
        directives.append(f"避免再次出现[{category}]：{suggestion or message}")
    return list(dict.fromkeys(directives))[:6]


def _director_manuscript_gate_failures(
    health: dict[str, Any], *, final: bool = False, genre: str = ""
) -> list[str]:
    """Translate the deterministic health report into production stop reasons.

    Intermediate checkpoints stop only on structural contamination that will
    become more expensive to repair later.  The final checkpoint additionally
    enforces release-level language and memory integrity requirements.
    """
    failures: list[str] = []
    if health.get("duplicate_titles"):
        failures.append("出现重复章名")
    if int(health.get("duplicate_passage_count", 0)):
        failures.append("出现跨章完全重复段落")
    if health.get("similar_chapters"):
        failures.append("出现高相似章节")
    if health.get("volume_progression_issues"):
        failures.append("分卷状态或场域发生结构性重复")
    if final:
        score = int(health.get("score", 0))
        if score < 82:
            failures.append(f"全稿健康分 {score}，低于定稿线 82")
        memory_issues = health.get("memory_integrity_issues", [])
        if memory_issues:
            failures.append(f"仍有 {len(memory_issues)} 项记忆或线索完整性问题")
        historical = any(
            marker in str(genre) for marker in ("历史", "古代", "战国", "架空")
        )
        if historical:
            total_jargon = sum(
                int(item.get("count", 0) or 0)
                for item in health.get("modern_jargon", [])
                if isinstance(item, dict)
            )
            character_count = int(health.get("character_count", 0) or 0)
            jargon_limit = max(12, character_count // 1500)
            if total_jargon > jargon_limit:
                policy = health.get("jargon_policy", {}) if isinstance(health.get("jargon_policy"), dict) else {}
                note = "（已按现代视角加权：叙述中按 1/3 计）" if policy.get("pov_modern_allowed") else ""
                failures.append(
                    f"现代抽象术语共 {total_jargon} 次{note}，超过定稿线 {jargon_limit} 次"
                )
    return failures


def merge_contract_violations(
    audit: dict[str, Any], contract_result: dict[str, Any], suggestion: str
) -> None:
    """Add failed hard contracts to ``audit`` as verified findings."""
    if contract_result.get("passed", False):
        return
    audit.setdefault("issues", []).extend(
        {
            "severity": str(item.get("severity", "high")),
            "category": "硬契约",
            "message": str(item.get("message", "硬契约未满足")),
            "suggestion": suggestion,
            "evidence": item.get("evidence", []),
            "evidence_verified": True,
        }
        for item in contract_result.get("violations", [])
        if isinstance(item, dict)
    )
    audit["score"] = min(int(audit.get("score", 0) or 0), 74)
    audit["verdict"] = "revise"


def _issue_list(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _severity(item: dict[str, Any]) -> str:
    return str(item.get("severity", "")).lower()


def hard_findings(audit: dict[str, Any]) -> list[dict[str, Any]]:
    """Findings that must be fixed whatever the score is.

    Deterministic high findings, and high AI findings whose quotation exists in
    the draft.  Everything else is a reminder: it stays visible and lowers the
    score, but one reminder alone never rejects a chapter.
    """
    local = audit.get("local_checks", {})
    return [
        *(
            item for item in _issue_list(local.get("issues") if isinstance(local, dict) else [])
            if _severity(item) == "high"
        ),
        *(
            item for item in _issue_list(audit.get("issues"))
            if _severity(item) == "high" and item.get("evidence_verified")
        ),
    ]


def accepted_contradictions(audit: dict[str, Any]) -> list[dict[str, Any]]:
    """Contradictions with both sides quoted, whatever the score says."""
    local = audit.get("local_checks")
    return [
        item for item in [
            # What a program worked out itself needs no critic to vouch for it.
            *(row for row in _issue_list(local.get("issues") if isinstance(local, dict) else []) if row.get("source") == SLIPS),
            *(row for row in _issue_list(audit.get("issues")) if str(row.get("checker", "")) in CONTRADICTION_CHECKERS),
        ]
        if _severity(item) in {"high", "medium"}
        and item.get("evidence_verified") and not item.get("needs_review")
        and len(str(item.get("authority_evidence", "") or "").strip()) >= 4
    ]


def audit_failure_reasons(
    audit: dict[str, Any], contract_result: dict[str, Any], threshold: int
) -> list[str]:
    """Every reason a draft is not accepted, in plain words; empty means it passes."""
    reasons: list[str] = []
    unverified = [
        item for item in _issue_list(audit.get("issues"))
        if _severity(item) in {"high", "medium"} and not item.get("evidence_verified")
    ]
    incomplete = audit.get("requires_review") or audit.get("verdict") == "partial"
    if audit.get("fallback") or (incomplete and not unverified):
        reasons.append("审校没有完整跑完，不能判定通过")
    for item in unverified:
        if _severity(item) == "high":
            reasons.append(f"严重问题的引文在正文中找不到，需要复核：{_brief(item)}")
    hard = hard_findings(audit)
    if contract_result and not contract_result.get("passed", False):
        if not any(item.get("category") == "硬契约" for item in hard):
            reasons.append("硬契约没有满足")
    reasons.extend(f"硬伤：{_brief(item)}" for item in hard)
    score = int(audit.get("score", 0) or 0)
    if score < int(threshold):
        reasons.append(f"综合 {score} 分，低于及格线 {int(threshold)} 分")
    return reasons


def _brief(item: dict[str, Any]) -> str:
    return f"[{item.get('category') or '问题'}] {str(item.get('message', ''))[:60]}"


def failure_summary(reasons: list[str], limit: int = 2) -> str:
    shown = "；".join(reasons[:limit]) or "原因未记录"
    return shown + (f"；另有 {len(reasons) - limit} 项" if len(reasons) > limit else "")


def _refinement_candidate_passes(
    audit: dict[str, Any], contract_result: dict[str, Any], threshold: int
) -> bool:
    """Accept on the user-selected threshold plus the absence of hard findings."""
    return not audit_failure_reasons(audit, contract_result, threshold)


def _refinement_candidate_rank(
    draft: str,
    audit: dict[str, Any],
    contract_result: dict[str, Any],
    threshold: int,
    target_chars: int,
) -> tuple[int, int, int]:
    """Prefer passing drafts, then fewer hard findings, then score."""
    blockers = len(hard_findings(audit))
    if contract_result and not any(
        item.get("category") == "硬契约" for item in _issue_list(audit.get("issues"))
    ):
        blockers += len(contract_result.get("violations", []))
    blockers += len(_director_candidate_gate_failures(draft, target_chars))
    passed = _refinement_candidate_passes(audit, contract_result, threshold)
    return (1 if passed else 0, -blockers, int(audit.get("score", 0) or 0))


def _resolve_project_repairs(project: dict[str, Any], chapter_id: str) -> None:
    for item in project.get("repair_queue", []):
        if (
            isinstance(item, dict)
            and str(item.get("chapter_id", "")) == chapter_id
            and str(item.get("status", "queued")) in {"queued", "in_progress"}
        ):
            item["status"] = "resolved"
            item["resolved_by"] = "auto-refine"
            item["updated_at"] = _utc_now()


MAX_PATCH_FINDINGS = 5
MAX_PATCH_EXCERPTS = 6
# Something is absent from the chapter: no existing passage can be patched.
_MISSING_CONTENT = re.compile(
    r"未完成|未出现|没有出现|未写出|没有写|未兑现|未交付|未落地|缺失|缺少|未发生|没有发生|未执行"
)


def _targeted_refinement_findings(audit: dict[str, Any]) -> list[dict[str, Any]]:
    """Return located excerpts when every serious finding can be repaired in place.

    Local and AI findings qualify alike once their quotation is verified.  An
    empty list means the chapter needs a wider revision: too many problems, a
    problem without a location, or a scene that was never written.
    """
    local = audit.get("local_checks", {})
    serious = [
        ("本地", item) for item in _issue_list(local.get("issues") if isinstance(local, dict) else [])
        if _severity(item) in {"high", "medium"} and str(item.get("category", "")) != "长度"
    ] + [
        ("AI", item) for item in _issue_list(audit.get("issues"))
        if _severity(item) in {"high", "medium"} and item.get("evidence_verified")
    ]
    if not serious or len(serious) > MAX_PATCH_FINDINGS:
        return []
    findings: dict[str, dict[str, Any]] = {}
    for source, item in serious:
        category = str(item.get("category", "局部问题"))
        message = str(item.get("message", ""))
        if category == "硬契约" or (source == "AI" and _MISSING_CONTENT.search(message)):
            return []
        # AI findings cite single sentences, which can be short.
        minimum, limit = (18, 6) if source == "本地" else (8, 2)
        evidence = item.get("evidence", [])
        located = []
        for entry in evidence if isinstance(evidence, list) else []:
            quote = str(entry.get("quote", "") if isinstance(entry, dict) else entry).strip()
            if len(quote) >= minimum:
                start = entry.get("start", -1) if isinstance(entry, dict) else -1
                located.append((quote, start if isinstance(start, int) else -1))
        if not located:
            return []
        authority = str(item.get("authority_evidence", "") or "").strip()
        for quote, start in located[:limit]:
            known = findings.get(quote)
            if known:
                if message not in known["message"]:
                    known["message"] += f"；{message}"
                    known["suggestion"] += f"；{item.get('suggestion', '')}"
                    known["authority"] = _joined(known["authority"], authority)
                continue
            findings[quote] = {
                "quote": quote, "start": start, "category": category,
                "message": message, "suggestion": str(item.get("suggestion", "")),
                "authority": authority,
            }
    return list(findings.values())[:MAX_PATCH_EXCERPTS]


def _joined(left: str, right: str) -> str:
    return left if not right or right in left else f"{left}；{right}" if left else right


def locate_excerpts(draft: str, findings: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Exact, non-overlapping spans in draft order; ``None`` when any is uncertain."""
    spans: list[dict[str, Any]] = []
    for finding in findings:
        quote = finding["quote"]
        start = int(finding.get("start", -1))
        if start < 0 or not draft.startswith(quote, start):
            start = draft.find(quote)
            if start < 0 or draft.find(quote, start + 1) >= 0:
                return None
        end = start + len(quote)
        if len(quote) >= 240 and quote[-1] not in "。！？!?”」』…\n":
            # Stored quotations are capped: never replace half a sentence.
            tail = re.search(r"[。！？!?…\n]+[”」』]?", draft[end:])
            end = end + tail.end() if tail else len(draft)
            while draft[end - 1] == "\n":
                end -= 1
        spans.append({**finding, "start": start, "end": end})
    spans.sort(key=lambda item: (item["start"], -item["end"]))
    merged: list[dict[str, Any]] = []
    for span in spans:
        previous = merged[-1] if merged else None
        if previous is None or span["start"] >= previous["end"]:
            merged.append(span)
        elif span["end"] <= previous["end"]:
            previous["message"] += f"；{span['message']}"
            previous["suggestion"] += f"；{span['suggestion']}"
            previous["authority"] = _joined(previous.get("authority", ""), span.get("authority", ""))
        else:
            return None
    return [{**item, "quote": draft[item["start"]:item["end"]]} for item in merged]


CONVERGENCE_MIN_GAIN = 1
CONVERGENCE_WINDOW = 2


def failure_signature(failures: list[Any]) -> tuple[str, ...]:
    """Failure reasons with numbers removed, so "健康分 79/80" compare equal."""
    return tuple(sorted({re.sub(r"\d+", "#", str(item)) for item in failures if str(item).strip()}))


CONVERGENCE_METRIC_MIN_CHANGE = 2
CONVERGENCE_METRIC_MIN_RATIO = 0.1


def _failure_metrics_moved(before: list[Any], after: list[Any]) -> bool:
    """True when any number inside a repeated failure changed materially."""
    def metrics(failures: list[Any]) -> dict[str, list[float]]:
        return {
            re.sub(r"\d+(?:\.\d+)?", "#", str(item)): [
                float(value) for value in re.findall(r"\d+(?:\.\d+)?", str(item))
            ]
            for item in failures
            if str(item).strip()
        }

    old, new = metrics(before), metrics(after)
    for key, values in new.items():
        for left, right in zip(old.get(key, []), values):
            change = abs(right - left)
            if change >= max(
                CONVERGENCE_METRIC_MIN_CHANGE,
                CONVERGENCE_METRIC_MIN_RATIO * max(abs(left), abs(right)),
            ):
                return True
    return False


def refinement_convergence(
    previous_rounds: list[dict[str, Any]], current: dict[str, Any]
) -> dict[str, Any]:
    """Decide whether repeated whole-book refinement has stopped converging.

    ``previous_rounds`` are earlier refinement results for the same project,
    oldest first, each ``{"score": int, "failures": [...]}``.  Refinement is
    considered stalled when, across the last ``CONVERGENCE_WINDOW`` rounds
    plus the current one, the release score improved by less than
    ``CONVERGENCE_MIN_GAIN`` point, or the same failure list repeated in every
    one of those rounds.  A ready manuscript is never "stalled".

    "Same failure list" means the same failures (numbers ignored) whose
    numbers also did not move materially over the window: a gate that keeps
    failing while its count falls ("术语 90 次" → "30 次") is converging, not
    stalled, but "83 次" → "81 次" is.  Rounds up to and including the last one that
    stopped with ``release_status == "needs_author"`` are ignored, so after the
    author intervenes (edits or forces a rerun) the window starts afresh.
    """
    valid = [item for item in previous_rounds if isinstance(item, dict)]
    stops = [
        position for position, item in enumerate(valid)
        if str(item.get("release_status", "")) == "needs_author"
    ]
    if stops:
        valid = valid[stops[-1] + 1:]
    rounds = [
        {"score": int(item.get("score", 0) or 0), "failures": list(item.get("failures", []) or [])}
        for item in valid
    ][-CONVERGENCE_WINDOW:]
    now = {"score": int(current.get("score", 0) or 0), "failures": list(current.get("failures", []) or [])}
    result = {"stalled": False, "rounds": len(rounds) + 1, "gain": None, "unresolved": now["failures"], "reason": ""}
    if not now["failures"] or len(rounds) < CONVERGENCE_WINDOW:
        return result
    gain = now["score"] - rounds[0]["score"]
    result["gain"] = gain
    same = all(
        failure_signature(item["failures"]) == failure_signature(now["failures"])
        for item in rounds
    ) and not _failure_metrics_moved(rounds[0]["failures"], now["failures"])
    if gain < CONVERGENCE_MIN_GAIN:
        result.update(stalled=True, reason=f"连续 {len(rounds) + 1} 轮精修，定稿分仅变化 {gain:+d} 分")
    elif same:
        result.update(stalled=True, reason=f"连续 {len(rounds) + 1} 轮精修后仍是同样的未通过项")
    return result


def convergence_message(convergence: dict[str, Any]) -> str:
    reasons = "；".join(str(item) for item in convergence.get("unresolved", [])) or "无"
    return (
        f"自动精修已停止：{convergence.get('reason', '')}，继续重跑不会改善。"
        f"仍未解决：{reasons}。请人工处理这些问题（例如调整术语白名单/现代视角设置、"
        "改写高贡献章节或修改定稿要求），之后再启动精修。"
    )
