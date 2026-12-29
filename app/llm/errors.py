"""User-facing model failure classification and safe text excerpts."""
from __future__ import annotations

import asyncio
import logging
import re
from contextvars import ContextVar

import httpx

from app.core.text import bounded_excerpt

__all__ = [
    "AccountRefused", "account_trouble", "bounded_excerpt", "halt_if_refused", "planning_exception_detail",
    "recoverable_model_error", "stop_when_refused",
]

# An empty account is told as 402 (DeepSeek), as 429 with a code (OpenAI, Zhipu), as 400 or 403 with one
# (Alibaba) and as 403 with a sentence (SiliconFlow).
_NO_MONEY_CODES = {"1113", "insufficient_quota", "arrearage"}
_NO_MONEY = re.compile(
    r"余额不足|余额已用|欠费|资源包|insufficient.{0,16}(?:balance|quota|credit)|balance.{0,24}insufficient"
    r"|account is in good standing|out of credits",
    re.IGNORECASE,
)
# What Python says when an answer has another shape than the code took for granted; nobody wrote these for a reader.
_NOT_FORESEEN = (TypeError, AttributeError, LookupError, ArithmeticError, NameError, AssertionError, RecursionError)
# True inside a run of the director, and in whatever that run starts.
_IN_A_RUN: ContextVar[bool] = ContextVar("a_refused_account_ends_the_run", default=False)


class AccountRefused(BaseException):
    """The provider has stopped serving this account: it is out of money, or its key is not taken.

    Every optional step of a run says ``except Exception`` and goes on without an answer.  That is
    right for one answer that did not come.  Without an account none comes any more, and a chapter
    went through with its proof-reading, its second look and its memory check left out, each of them
    with a line of its own in the log and none of them with the reason.  So this is no ``Exception``,
    for the same reason as ``asyncio.CancelledError``: no step can pass over it, not even one that is
    written next year.
    """


def _provider_says(response: httpx.Response) -> tuple[str, str]:
    """``(code, message)`` of an error answer, both may be empty."""
    try:
        body = response.json()
    except Exception:  # noqa: BLE001 - an answer that was not read, or no JSON
        try:
            return "", response.text.strip()[:300]
        except Exception:  # noqa: BLE001 - a stream nobody read
            return "", ""
    if not isinstance(body, dict):
        return "", ""
    error = body.get("error")
    said = error if isinstance(error, dict) else body
    message = said.get("message") or (error if isinstance(error, str) else "") or body.get("detail") or ""
    return str(said.get("code") or said.get("type") or "").strip(), str(message).strip()


def account_trouble(exc: BaseException) -> str:
    """Why the provider does not serve this account, in the author's words; empty for a fault that waiting may cure."""
    if not isinstance(exc, httpx.HTTPStatusError):
        return ""
    status = exc.response.status_code
    code, message = _provider_says(exc.response)
    if status == 402 or (status in {400, 403, 429} and (code.lower() in _NO_MONEY_CODES or _NO_MONEY.search(message))):
        return f"模型服务账户余额不足（{code if code.isdigit() else f'HTTP {status}'}），请充值或更换账户后再继续"
    if status == 401:
        return "模型服务不认这个 API Key（HTTP 401），请在“模型设置”里检查或更换 Key 后再继续"
    return ""


def stop_when_refused() -> None:
    """From here on trouble with the account ends the run: in this task and in all that it starts."""
    _IN_A_RUN.set(True)


def halt_if_refused(exc: BaseException) -> None:
    """Raise :class:`AccountRefused` for such an error inside a run; elsewhere the caller reports it as it always did."""
    if _IN_A_RUN.get() and (trouble := account_trouble(exc)):
        raise AccountRefused(trouble) from exc


def planning_exception_detail(exc: BaseException) -> str:
    if isinstance(exc, (httpx.TimeoutException, asyncio.TimeoutError)):
        return "模型响应超时"
    if isinstance(exc, httpx.ConnectError):
        return "无法连接模型服务，请检查 API 地址、网络连接以及模型服务是否可用"
    if trouble := account_trouble(exc):
        return trouble
    if isinstance(exc, httpx.HTTPStatusError):
        code, detail = _provider_says(exc.response)
        if exc.response.status_code == 429:
            if "quota" in detail.lower():
                return "模型服务账户的可用额度不足，请补充额度或更换可用 Key 后从检查点继续"
            if code == "1305" or "访问量过大" in detail:
                return (
                    "模型服务当前访问量过大（错误码 1305）；"
                    "系统已完成多次自动退避重试，请稍后从检查点继续"
                )
            return "模型接口请求过于频繁；系统已自动退避重试，请稍后从检查点继续"
        return (
            f"模型服务返回 HTTP {exc.response.status_code}"
            + (f"：{detail}" if detail else "")
        )
    text = str(exc).strip()
    if isinstance(exc, _NOT_FORESEEN):
        logging.getLogger(__name__).error("a model answer the program could not handle", exc_info=exc)
        return f"模型这一次的回答不是约定的样子，程序没能处理（{type(exc).__name__}：{text[:80]}），再试一次多半就好；日志里有详细记录"
    return text or exc.__class__.__name__


def recoverable_model_error(exc: Exception) -> bool:
    return isinstance(
        exc,
        (
            httpx.HTTPError,
            asyncio.TimeoutError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
        ),
    )

