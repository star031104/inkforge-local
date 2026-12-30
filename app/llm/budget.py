"""One deterministic budget for prompt compilation, preview and model requests."""

from __future__ import annotations

import re
import math
from dataclasses import asdict, dataclass
from typing import Any

from app.llm.providers import context_window


class ContextBudgetError(ValueError):
    """The immutable input and requested output do not fit the configured window."""


def estimate_tokens(text: str) -> int:
    chinese = len(re.findall(r"[\u3400-\u9fff]", text))
    ascii_chars = sum(ord(char) < 128 for char in text)
    other_unicode = len(text) - chinese - ascii_chars
    # CJK is no longer discounted; emoji and other Unicode are not counted
    # like ASCII. This remains a conservative heuristic, not a tokenizer.
    return math.ceil(chinese + other_unicode * 2 + ascii_chars / 3.6) + 1


def safety_margin(window: int) -> int:
    return min(900, max(300, window // 24)) if window else 0


# A reminder, the answer that was refused, the page so far: they join a call that was full when it was put together.
JOINS_LATER = 1.25


def _holds_more(settings: dict[str, Any]) -> bool:
    """Whether the model is known to hold more than the author's context budget.

    The budget says how much a call may carry to be read, and every chapter of a long book
    fills more of it.  What the model writes, its reasoning as well as its answer, comes on
    top where there is space for it: a room kept free for them was taken out of the chapters
    before and out of what has happened in the book so far, and reasoning that had to live
    on what is left would be gone by the time there is most to remember.
    """
    return 0 < int(settings.get("context_budget", 0) or 0) < context_window(settings)


def room_to_read(settings: dict[str, Any], output_tokens: int) -> int:
    """Tokens of material a call may be put together with when it is to write ``output_tokens``."""
    budget = max(1200, int(settings.get("context_budget", 24000)))
    return budget - safety_margin(budget) - (0 if _holds_more(settings) else output_tokens)


@dataclass(frozen=True)
class RequestBudget:
    context_window: int
    input_tokens: int
    output_tokens: int
    safety_tokens: int
    available_output_tokens: int | None
    fits: bool

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "token_source": "estimated"}


def request_budget(settings: dict, messages: list, output_tokens: int) -> RequestBudget:
    window = max(0, int(settings.get("context_budget", 0) or 0))
    input_tokens = estimate_tokens("\n".join(str(m.get("content", "")) for m in messages))
    input_tokens += 8 * len(messages)
    margin = safety_margin(window)
    if _holds_more(settings):
        available = context_window(settings) - input_tokens - margin
        readable = input_tokens + margin <= window * JOINS_LATER
    else:
        available = window - input_tokens - margin
        readable = available >= 0
    return RequestBudget(
        window,
        input_tokens,
        max(0, output_tokens),
        margin,
        (max(0, available) if readable else 0) if window else None,
        not window or (readable and max(0, output_tokens) <= available),
    )


def validate_request_budget(settings: dict, messages: list, output_tokens: int) -> None:
    budget = request_budget(settings, messages, output_tokens)
    if not budget.fits:
        raise ContextBudgetError(
            f"上下文预算不足：输入估算 {budget.input_tokens}，"
            f"输出预留 {budget.output_tokens}，安全余量 {budget.safety_tokens}，"
            f"设置上限 {budget.context_window}。请缩短材料或降低输出长度；"
            "只有模型实际支持时才增大上下文上限。"
        )


def fit_output_tokens(
    settings: dict,
    messages: list,
    requested: int,
    *,
    minimum: int = 256,
) -> int:
    """Reduce output allowance only; never silently remove authoritative input."""
    budget = request_budget(settings, messages, requested)
    if budget.available_output_tokens is None:
        return requested
    fitted = min(requested, budget.available_output_tokens)
    if fitted < min(minimum, requested):
        validate_request_budget(settings, messages, min(minimum, requested))
    return fitted
