"""A truncated JSON answer is retried with real headroom, not +256 tokens; a refused one is mended, not drawn anew."""
import asyncio
import json

import pytest

import app.llm.structured_output as so
from app.llm.completion import ModelOutputTruncatedError


def test_truncated_structured_output_retries_with_double_budget(monkeypatch):
    calls = []

    async def fake(settings, messages, **kwargs):
        calls.append(kwargs.get("max_tokens"))
        if len(calls) == 1:
            raise ModelOutputTruncatedError("length")
        return '{"ok": true}'

    monkeypatch.setattr(so, "chat_once", fake)
    settings = {"base_url": "https://api.deepseek.com", "model": "deepseek-flash", "context_budget": 64000}
    result, warnings = asyncio.run(so.structured_completion(
        settings, [{"role": "user", "content": "规划"}], max_tokens=6000,
        timeout_seconds=5, temperature=0.3, token_ceiling=40000,
    ))
    assert result == {"ok": True}
    assert calls == [6000, 12000]
    assert warnings


TABLE = {"rows": ["一炷香：两刻", "台阶：上下各一刻"], "tide": "十一刻"}


@pytest.mark.parametrize(("first", "error", "budget", "mends"), [
    (json.dumps(TABLE, ensure_ascii=False), "台阶那一条没有写死", 64000, True),
    (json.dumps(TABLE, ensure_ascii=False), "台阶那一条没有写死", 1700, False),  # no room for the old answer and the new one
    (json.dumps(TABLE, ensure_ascii=False), "梗概过短", 64000, False),  # too thin to be worth keeping
    ("不是 JSON", "", 64000, False),
])
def test_a_refused_answer_goes_back_to_be_mended(monkeypatch, first, error, budget, mends):
    """The table with one vague word in it was drawn anew, and the new one had the tide wrong."""
    asked, answers = [], [first, '{"rows": [], "tide": "十一刻"}']

    async def fake(settings, messages, **kwargs):
        asked.append(messages)
        return answers[len(asked) - 1]

    def validate(result):
        if result["rows"]:
            raise ValueError(error)

    monkeypatch.setattr(so, "chat_once", fake)
    # What this one holds nobody has said, so its answers have to fit into the budget as well.
    settings = {"base_url": "https://api.example.com/v1", "model": "m", "context_budget": budget}
    result, _warnings = asyncio.run(so.structured_completion(
        settings, [{"role": "user", "content": "定一张表。" * 100}], max_tokens=1000, timeout_seconds=5, temperature=0.3, validate=validate,
    ))
    assert result["tide"] == "十一刻" and asked[1][0] == asked[0][0]
    again = [message["role"] for message in asked[1][1:]]
    if mends:
        assert again == ["assistant", "user"] and json.loads(asked[1][1]["content"]) == TABLE
        assert error in asked[1][2]["content"] and "其余照你上面写的抄下来" in asked[1][2]["content"]
    else:
        assert again == ["user"] and "重新从头作答" in asked[1][1]["content"]
