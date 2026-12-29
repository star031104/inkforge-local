"""Validated structured model output with bounded repair.

This module owns provider-independent JSON recovery. Domain validators are
injected by callers, which keeps the transport and story rules separate.
"""
from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from dataclasses import replace
from functools import lru_cache
from typing import Any

import httpx

from app.llm.client import ModelContentFilteredError, chat_once
from app.llm.budget import ContextBudgetError, fit_output_tokens
from app.llm.completion import ModelOutputTruncatedError
from app.llm import telemetry as model_telemetry
from app.llm.providers import PayloadOptions, context_window, resolve_capabilities, settings_for_workload
from app.core.effort import plain_chapter
from app.core.schema_validation import Validator, into_shape, require_fields, require_schema, shape_of

__all__ = [
    "parse_json_response",
    "require_fields",
    "require_schema",
    "structured_completion",
]

# What a call may reason for, named after the setting that switches it off.
CHECK, PLAN = "think_checks", "think_plans"
# Reasoning counts as output: this much on top of the answer, or none at all.
THINKING_TOKENS = 32000
# For a call that lays out or reads a whole volume: a quarter of those used up the usual room and had no answer.
LONG_READ_TOKENS = 60000
MIN_THINKING_TOKENS = 4000
COME_TO_AN_ANSWER = (
    "上一次你一直在想，到了长度上限还没有写出答案。这一次先挑出最要紧的几处，每处想清楚就往下走，不要来回推翻，然后直接写出完整的 JSON。"
)
THINKING_SECONDS = 420


def _escape_control_chars_in_json_strings(text: str) -> str:
    output: list[str] = []
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
                output.append(char)
            elif char == "\\":
                escaped = True
                output.append(char)
            elif char == '"':
                in_string = False
                output.append(char)
            elif char == "\n":
                output.append("\\n")
            elif char == "\r":
                continue
            elif char == "\t":
                output.append("\\t")
            else:
                output.append(char)
        else:
            output.append(char)
            if char == '"':
                in_string = True
    return "".join(output)


def parse_json_response(raw: str) -> dict[str, Any]:
    """Extract one complete JSON object from noisy model output."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.I | re.S).strip()
    cleaned = re.sub(r"^\s*```(?:json)?\s*|```\s*$", "", cleaned, flags=re.I).strip()
    start = cleaned.find("{")
    if start < 0:
        raise ValueError("模型响应中没有 JSON 对象")
    depth = 0
    in_string = False
    escaped = False
    end = -1
    for index, char in enumerate(cleaned[start:], start=start):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = index + 1
                break
    if end < 0:
        raise ValueError("模型返回的 JSON 未闭合，通常是输出被截断，请重试")
    # As written first: the repairs below would also change quotation marks inside a sound text.
    written = cleaned[start:end]
    repaired = re.sub(r"([\[{,:]\s*)[“”]", lambda match: f'{match.group(1)}"', written)
    repaired = re.sub(r"[“”](\s*[,}\]:])", lambda match: f'"{match.group(1)}', repaired)
    repaired = re.sub(r",\s*([}\]])", r"\1", repaired)
    parsed: Any = None
    for candidate in (written, _escape_control_chars_in_json_strings(written), repaired):
        try:
            parsed = json.loads(candidate)
            break
        except json.JSONDecodeError:
            continue
    else:
        parsed = json.loads(_escape_control_chars_in_json_strings(repaired))
    if not isinstance(parsed, dict):
        raise ValueError("模型没有返回 JSON 对象")
    return parsed


def reasons_first(settings: dict[str, Any], purpose: str) -> bool:
    """Whether a call may reason first: the author lets it, in this chapter too, and the provider has a switch for it."""
    if not purpose or settings.get(purpose, True) is False or (purpose == CHECK and plain_chapter()):
        return False
    return resolve_capabilities(settings).thinking_object


def with_space_to_think(settings: dict[str, Any], wanted: int) -> dict[str, Any]:
    """The settings of a call that reasons first.

    The author's context budget says how much material a call may carry.  Every
    chapter of a long book fills more of it, and reasoning that had to live on
    what is left would be gone by the time there is most to remember.  Where
    the model is known to hold more, reasoning therefore comes on top.
    """
    budget, window = int(settings.get("context_budget", 0) or 0), context_window(settings)
    return {**settings, "context_budget": min(window, budget + wanted)} if 0 < budget < window else settings


def thinking_room(
    settings: dict[str, Any], messages: list[dict[str, str]], answer_tokens: int, purpose: str, wanted: int
) -> int:
    """Tokens to reason with before the answer; 0 when it may not or when there is no space for it.

    The call itself has to be made ``with_space_to_think``.
    """
    if not reasons_first(settings, purpose):
        return 0
    room = fit_output_tokens(with_space_to_think(settings, wanted), messages, answer_tokens + wanted) - answer_tokens
    return room if room >= MIN_THINKING_TOKENS else 0


def _holds(settings: dict[str, Any], messages: list[dict[str, str]], least: int) -> bool:
    """Whether the context has room for ``messages`` and ``least`` tokens more."""
    try:
        return fit_output_tokens(settings, messages, least) >= least
    except ContextBudgetError:
        return False


def _asked_again(messages: list[dict[str, str]], error: Exception, answer: dict[str, Any] | None, *, longer: bool) -> list[dict[str, str]]:
    """The call with what was wrong the first time, and with the first ``answer`` when that is worth mending.

    Told only what was wrong with it, a model starts from nothing: a table
    that had one vague word in it came back with the tide of the book wrong.
    """
    wrong = f"上次输出未通过检查：{error}。"
    if answer is None:
        return [*messages, {"role": "user", "content": (
            f"{wrong}重新从头作答。"
            + ("必须补足详细程度并消除重复，严格达到长度、卷数和章数要求；" if longer else "适当压缩次要数组，但不能省略必填字段；")
            + "只输出一个完整闭合的 JSON 对象，不要解释，不要 Markdown。"
        )}]
    return [
        *messages, {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)},
        {"role": "user", "content": (
            f"{wrong}只改这里说到的地方，和它牵连的地方；其余照你上面写的抄下来，一条也不要丢。"
            "只输出一个完整闭合的 JSON 对象，不要解释，不要 Markdown。"
        )},
    ]


@lru_cache(maxsize=256)
def shape_shown(prompt: str) -> dict[str, Any]:
    """The shape of the example a prompt gives of its answer; nothing where it gives none that can be read."""
    try:
        return shape_of(parse_json_response(prompt))
    except ValueError:
        return {}


def _hold_against(answer: dict[str, Any], validate: Validator | None) -> None:
    """Run the check of the caller; an answer it stumbles over has a fault like any other.

    A list where a number was asked for ended the run of a whole book with the
    words of Python, because only what a check had thought of was asked again.
    """
    if validate is None:
        return
    try:
        validate(answer)
    except (TypeError, AttributeError, LookupError, ArithmeticError) as exc:
        raise ValueError(
            f"有的字段缺了，或者写成了别的类型（{type(exc).__name__}：{str(exc)[:80]}），每个字段都要照约定的结构写"
        ) from exc


async def structured_completion(
    settings: dict[str, Any],
    messages: list[dict[str, str]],
    *,
    max_tokens: int,
    timeout_seconds: float,
    temperature: float,
    validate: Validator | None = None,
    token_ceiling: int | None = None,
    workload: str = "planning",
    error_detail: Callable[[Exception], str] = str,
    schema: dict[str, Any] | None = None,
    think: str = "",
    think_tokens: int = THINKING_TOKENS,
) -> tuple[dict[str, Any], list[str]]:
    """Generate validated JSON and retry once for malformed or rejected output.

    A rejected answer goes back with what was wrong with it, so that the retry
    mends it; one that could not be read is written anew.

    ``schema`` enables constrained decoding when the endpoint supports it
    (llama.cpp ``json_schema`` / vLLM ``response_format``); other endpoints
    keep ``json_object`` plus the bounded repair below.  ``think`` (``CHECK`` or
    ``PLAN``) lets the model reason first where the provider has a switch for
    it: for checks that compare many lines and for plans, not for prose or
    plain extraction.  ``think_tokens`` is the most it may reason for.
    """
    routed = settings_for_workload(settings, workload)
    routed["_workload"] = workload
    options = (
        PayloadOptions(json_schema=schema)
        if schema and resolve_capabilities(routed).json_schema
        else None
    )
    if resolve_capabilities(routed).server == "modelscope":
        max_tokens = min(4096, max(2400, max_tokens))
        token_ceiling = min(4608, max(int(token_ceiling or 0), max_tokens + 512))
    warnings = []
    adapted = model_telemetry.adaptive_output_tokens(
        str(routed.get("model", "")), workload, max_tokens
    )
    if adapted > max_tokens:
        warnings.append(
            f"该模型近期在此类任务上经常输出截断，本次输出预算由 {max_tokens} 提高到 {adapted} tokens"
        )
        token_ceiling = max(int(token_ceiling or 0), adapted + 512) if token_ceiling else None
        max_tokens = adapted
    requested_tokens = max_tokens
    max_tokens = fit_output_tokens(routed, messages, max_tokens)
    room = thinking_room(routed, messages, max_tokens, think, think_tokens)
    # With nowhere else to reason a check does so in its answer: seven cards were never held against the answers of the book,
    # because what was wrong with them did not go into the 2000 tokens it needs when it has thought first.
    outright = fit_output_tokens(routed, messages, min(token_ceiling or 2 * max_tokens, 2 * max_tokens)) if think else max_tokens
    if not room:
        max_tokens = outright
    else:
        options = replace(options or PayloadOptions(), think=True)
        routed = with_space_to_think(routed, think_tokens)
    schema_state = {"options": options}

    def seconds() -> float:
        thinking = schema_state["options"] is not None and schema_state["options"].think
        return max(timeout_seconds, THINKING_SECONDS) if thinking else timeout_seconds

    async def ask(call_messages: list[dict[str, str]], **kwargs: Any) -> str:
        try:
            return await chat_once(
                routed, call_messages, json_mode=True, timeout_seconds=seconds(),
                options=schema_state["options"], **kwargs,
            )
        except httpx.HTTPStatusError as exc:
            # Some servers advertise constrained decoding but reject a given
            # schema (older llama.cpp grammar converter, vLLM backends), or
            # JSON output while reasoning.  Fall back to plain json_object mode.
            if schema_state["options"] is None or exc.response is None or exc.response.status_code != 400:
                raise
            refused = "先思考再输出 JSON" if schema_state["options"].think else "JSON Schema 约束"
            schema_state["options"] = None
            warnings.append(f"模型服务拒绝了 {refused}（400），已改用普通 JSON 模式")
            return await chat_once(
                routed, call_messages, json_mode=True, timeout_seconds=seconds(),
                options=None, **kwargs,
            )

    async def first_answer() -> str:
        try:
            return await ask(messages, temperature=temperature, max_tokens=max_tokens + room)
        except ModelOutputTruncatedError:
            if not room:
                raise
            # Told so, it mostly comes to an end, and a check that has reasoned
            # is worth far more than the plain answer that is left after this.
            warnings.append("想到长度上限还没有写出答案，已提醒后重想一次")
            reminded = [*messages, {"role": "user", "content": COME_TO_AN_ANSWER}]
            # The reminder takes a few tokens too, and a long reading has none to spare.
            space = fit_output_tokens(routed, reminded, max_tokens + room)
            return await ask(reminded, temperature=temperature, max_tokens=space)

    shape = schema or shape_shown(str(messages[0].get("content", "")) if messages else "")

    def answered(raw: str) -> dict[str, Any]:
        return into_shape(parse_json_response(raw), shape)

    if max_tokens < requested_tokens:
        warnings.append(f"保留全部输入，按剩余上下文将本批输出预算调整为 {max_tokens} tokens")
    given: dict[str, Any] | None = None
    try:
        try:
            raw = await first_answer()
        except (httpx.TimeoutException, asyncio.TimeoutError):
            if not room:
                raise
            # A stalled train of thought is not worth a second wait.
            room = 0
            schema_state["options"] = options and replace(options, think=False)
            warnings.append("思考太久没有写出答案，已改为直接回答")
            max_tokens = outright
            raw = await ask(messages, temperature=temperature, max_tokens=max_tokens)
        given = result = answered(raw)
        _hold_against(result, validate)
        return result, warnings
    except (ContextBudgetError, ModelContentFilteredError):
        # Neither changing JSON wording nor replaying the same request can
        # repair a fixed input overflow or a provider content filter.
        raise
    except (ValueError, KeyError, TypeError) as first_error:
        quality_failure = any(
            marker in str(first_error)
            for marker in ("至少需要", "过短", "高度重复", "标题重复", "章数合计")
        )
        truncated = isinstance(first_error, ModelOutputTruncatedError)
        if truncated and room:
            # It reasoned up to the limit twice; the answer itself was never too long.
            room, truncated, max_tokens = 0, False, outright
            schema_state["options"] = options and replace(options, think=False)
        # A truncated answer needs real headroom, not +256 tokens: double the
        # allowance (bounded by the caller's ceiling and the context window).
        grown = max_tokens * 2 if truncated else max_tokens + 256
        wanted = min(token_ceiling or (max_tokens * 2 if truncated else 8192), grown) + room
        retry_messages = _asked_again(messages, first_error, None if quality_failure else given, longer=quality_failure)
        if given is not None and not _holds(routed, retry_messages, wanted - room + min(room, MIN_THINKING_TOKENS)):
            # A small context cannot take the old answer besides the new one.
            retry_messages = _asked_again(messages, first_error, None, longer=quality_failure)
        retry_tokens = fit_output_tokens(routed, retry_messages, wanted)
        raw = await ask(
            retry_messages,
            temperature=max(0.48, temperature) if quality_failure else min(0.15, temperature),
            max_tokens=retry_tokens,
        )
        result = answered(raw)
        _hold_against(result, validate)
        return result, warnings + [f"首次结构化输出未通过检查，系统已自动重试并恢复：{error_detail(first_error)}"]
