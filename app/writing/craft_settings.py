"""Defaults and lookup for the prose-quality (P1) knobs.

All knobs live in ``project.settings`` so the manual workspace, the director
and the audit router read one source.  A director task ``config`` may
override any of them for that run.

Keys (settings):
    antislop_enabled        bool  – detect and locally rewrite AI clichés (default True)
    antislop_max_rewrites   int   – max sentences rewritten per draft (default 6)
    antislop_logit_bias     bool  – on llama.cpp, also bias cliché tokens down (default True)
    candidate_count         int   – 1-3 drafts for key chapters, best one selected (default 1)
    candidate_scope         str   – "key" (openings/climaxes/plan-flagged) or "all"
    dialogue_rehearsal      str   – "auto" (director only), "always" or "off"
    critic_mode             str   – "focused" (category checkers) or "single"
    rolling_replan          bool  – re-plan the next chapters after each settlement, and read a volume's
                                    plan again next to the text before its first chapter (default True)
    rolling_replan_window   int   – how many following chapters to re-plan (default 3)
    critic_budget           str   – "auto" (1 merged checker where it can reason first, else risk-gated),
                                    "full" (5 checkers) or "light" (1 merged)
    critic_risk_threshold   int   – auto mode: risk score at/above which all 5 checkers run (default 40)
    thorough_chapters       str   – "all", or "key": outside the key chapters critic_budget is then "light" and
                                    think_checks is off, whatever they say (default "all")
    hook_ledger             bool  – track planned ending hooks and hook debts (default True)
    hook_window             int   – chapters a hook may wait before it becomes a debt (default 2)
    experience_bank         bool  – inject cross-book audit lessons into writing (default True)
    volume_review           bool  – director runs a whole-volume review after a volume's last chapter (default True)
    lookback_tools          str   – "auto" (cloud endpoints), "always" or "off": let the writer
                                    search/re-read earlier chapters through read-only tools first
    plan_review             bool  – check each chapter plan before writing and restage it once (default True)
    plan_facts              bool  – compare each chapter plan with what already happened and correct
                                    lines that contradict it (default True)
    tell_apart              bool  – every thing with writing in it that a chapter plan touches gets its full name, and
                                    a page written in one of them is not found in another (default True)
    critic_second_look      bool  – a second reading of serious findings before they count (default True)
    proof_pages             bool  – a first draft, and the lines around every correction, are read sentence by
                                    sentence too, and once more for what is said in front of somebody who is not
                                    to know it yet; cloud endpoints, not with the light budget (default True)
    tighten                 bool  – in a chapter that passes, an editor strikes out what is told twice or
                                    explained after it was seen; a cut stays only when a blind reader prefers
                                    it twice; cloud endpoints, not with the light budget (default True)
    weigh_choice            bool  – in a chapter that passes, a line goes in before the lead's key choice when
                                    nothing shows the reader what it costs him; cloud endpoints, not with the
                                    light budget; over a whole book these lines come out of one mould
                                    (default False)
    standoffs               bool  – before a chapter is written, the exchange with whoever stands in the way is worked
                                    out move by move, how somebody takes it who is told at last what was kept from
                                    him, in which order it comes out when he finds it himself, and how the day comes
                                    the book has long been running towards (default True)
    old_days                bool  – when the lead has a past, or a life before this one, he is given a list of small
                                    things to remember, one for each chapter that has to come back to it (default True)
    think_checks            bool  – let DeepSeek and GLM reason before they answer a check that
                                    compares many lines; prose is never affected (default True)
    think_plans             bool  – the same before the story bible, a volume's synopsis, its beat sheet, a
                                    batch of routes, each chapter plan and each rolling re-plan (default True)
    think_prose             bool  – the same before each scene the director writes (default True)
    literary_review         bool  – director adds a non-blocking literary note per chapter (default True)
    story_upkeep            bool  – at the end of an arc, write its digest and settle old threads (default True)
    scene_writing           str   – "auto" (cloud endpoints), "always" or "off": the director writes the
                                    planned scenes one by one, each after the text of the ones before it
    near_text               bool  – planner and writer read the last two chapters word for word, when the
                                    context budget has 40000 tokens or more (default True)
    small_issues            bool  – keep leftover findings per arc and warn about recurring ones (default True)
    craft_study             bool  – use the switched-on technique cards from 拆书 (default True)
    audit_votes             int   – 1, or 3 readings of each first draft with a vote (default 1)
    web_lookup              str   – "auto": before a chapter is planned, what it touches of the real world is looked up
                                    on the web, where the endpoint is DeepSeek's or the author chose a search
                                    service; "off": never (default "auto")
Keys (governance):
    banned_phrases          list  – author-defined phrases that must never appear
"""
from __future__ import annotations

from typing import Any

from app.core.effort import plain_chapter

CRAFT_DEFAULTS: dict[str, Any] = {
    "antislop_enabled": True,
    "antislop_max_rewrites": 6,
    "antislop_logit_bias": True,
    "candidate_count": 1,
    "candidate_scope": "key",
    "dialogue_rehearsal": "auto",
    "critic_mode": "focused",
    "rolling_replan": True,
    "rolling_replan_window": 3,
    "critic_budget": "auto",
    "critic_risk_threshold": 40,
    "thorough_chapters": "all",
    "hook_ledger": True,
    "hook_window": 2,
    "experience_bank": True,
    "volume_review": True,
    "lookback_tools": "auto",
    "plan_review": True,
    "plan_facts": True,
    "tell_apart": True,
    "critic_second_look": True,
    "proof_pages": True,
    "tighten": True,
    "weigh_choice": False,
    "standoffs": True,
    "old_days": True,
    "think_checks": True,
    "think_plans": True,
    "think_prose": True,
    "literary_review": True,
    "story_upkeep": True,
    "scene_writing": "auto",
    "near_text": True,
    "small_issues": True,
    "craft_study": True,
    "audit_votes": 1,
    "web_lookup": "auto",
}


def craft_setting(
    project: dict[str, Any] | None, key: str, config: dict[str, Any] | None = None
) -> Any:
    if config and key in config and config[key] is not None:
        value = config[key]
    else:
        settings = (project or {}).get("settings", {}) if isinstance(project, dict) else {}
        value = settings.get(key, CRAFT_DEFAULTS.get(key)) if isinstance(settings, dict) else CRAFT_DEFAULTS.get(key)
    default = CRAFT_DEFAULTS.get(key)
    if isinstance(default, bool):
        if isinstance(value, str):
            return value.strip().lower() not in {"0", "false", "off", "no", ""}
        return bool(value)
    if isinstance(default, int):
        try:
            number = int(value)
        except (TypeError, ValueError):
            return default
        if key == "candidate_count":
            return max(1, min(3, number))
        if key == "rolling_replan_window":
            return max(1, min(5, number))
        if key == "antislop_max_rewrites":
            return max(0, min(12, number))
        if key == "critic_risk_threshold":
            return max(0, min(100, number))
        if key == "audit_votes":
            return 3 if number >= 3 else 1
        if key == "hook_window":
            return max(1, min(5, number))
        return number
    if key == "candidate_scope":
        return "all" if str(value).strip().lower() == "all" else "key"
    if key == "thorough_chapters":
        return "key" if str(value).strip().lower() == "key" else "all"
    if key == "dialogue_rehearsal":
        text = str(value or "").strip().lower()
        return text if text in {"auto", "always", "off"} else "auto"
    if key == "scene_writing":
        # It was a switch once.  Every save of the settings stored its untouched "false", so that says nothing.
        text = str(value).strip().lower()
        return {"true": "always"}.get(text, text if text in {"always", "off"} else "auto")
    if key == "critic_budget":
        if plain_chapter() and not (config and config.get(key)):
            return "light"
        text = str(value or "").strip().lower()
        return text if text in {"auto", "full", "light"} else "auto"
    if key == "web_lookup":
        return "off" if str(value).strip().lower() in {"off", "false", "0"} else "auto"
    if key == "critic_mode":
        return "single" if str(value or "").strip().lower() == "single" else "focused"
    return value
