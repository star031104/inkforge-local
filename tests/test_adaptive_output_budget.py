"""Output allowance grows only for the model/workload pairs that keep truncating."""
from __future__ import annotations

import asyncio

from app.llm import structured_output, telemetry as model_telemetry


def _record(model: str, workload: str, finish: str, completion: int, count: int, reasoning: int = 0) -> None:
    for _ in range(count):
        call = model_telemetry.Call({"model": model, "_workload": workload}, [{"content": "x"}])
        model_telemetry.observe({
            "choices": [{"finish_reason": finish, "delta": {"reasoning_content": "想" * 40}}],
            "usage": {
                "prompt_tokens": 100, "completion_tokens": completion,
                "completion_tokens_details": {"reasoning_tokens": reasoning},
            },
        })
        call.finish()


def test_adaptive_budget_only_for_truncating_model(tmp_path, monkeypatch):
    monkeypatch.setattr(model_telemetry, "_path", None)
    model_telemetry.configure(tmp_path / "calls.db")
    model_telemetry.reset_adaptive_cache()
    _record("chatty-flash", "extraction", "length", 2000, 7)
    _record("chatty-flash", "extraction", "stop", 1500, 3)
    _record("tidy-flash", "extraction", "stop", 500, 10)

    assert model_telemetry.adaptive_output_tokens("tidy-flash", "extraction", 900) == 900
    assert model_telemetry.adaptive_output_tokens("chatty-flash", "planning", 900) == 900
    raised = model_telemetry.adaptive_output_tokens("chatty-flash", "extraction", 900)
    assert 2000 <= raised <= 2700
    profile = model_telemetry.output_profile("chatty-flash", "extraction")
    assert profile["truncation_rate"] == 0.7
    _record("deep-flash", "critic", "length", 9000, 8, reasoning=8400)
    assert model_telemetry.output_profile("deep-flash", "critic")["p90_output"] == 600, "reasoning is not part of the answer"

    import sqlite3
    import json
    with sqlite3.connect(tmp_path / "calls.db") as db:
        payload = json.loads(db.execute("SELECT payload FROM model_calls LIMIT 1").fetchone()[0])
    assert payload["estimated_reasoning_tokens"] == 40


def test_structured_completion_uses_raised_allowance(tmp_path, monkeypatch):
    monkeypatch.setattr(model_telemetry, "_path", None)
    model_telemetry.configure(tmp_path / "calls.db")
    model_telemetry.reset_adaptive_cache()
    _record("chatty-flash", "extraction", "length", 2000, 10)
    seen: list[int] = []

    async def fake_chat_once(settings, messages, **kwargs):
        seen.append(kwargs["max_tokens"])
        return '{"ok": true}'

    monkeypatch.setattr(structured_output, "chat_once", fake_chat_once)
    result, warnings = asyncio.run(structured_output.structured_completion(
        {"model": "chatty-flash", "context_budget": 0},
        [{"role": "user", "content": "提取"}],
        max_tokens=900, timeout_seconds=5, temperature=0.1,
        token_ceiling=1200, workload="extraction",
    ))
    assert result == {"ok": True}
    assert seen and seen[0] > 900
    assert any("提高到" in item for item in warnings)
