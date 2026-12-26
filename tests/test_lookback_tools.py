"""Writer look-ups read only earlier accepted text and inject verbatim excerpts."""
from __future__ import annotations

import asyncio
import json

from app.writing import lookback
from app.writing.context_builder import build_prompt


def _project() -> dict:
    return {
        "id": "p",
        "settings": {"base_url": "https://api.example.com/v1", "model": "cloud-writer"},
        "characters": [
            {"name": "沈鸢", "location": "渡口", "items": ["青霜剑"], "last_state_chapter_number": 1,
             "knowledge_ledger": [{"chapter_number": 1, "fact": "灯塔下埋着账册"},
                                  {"chapter_number": 3, "fact": "师父未死"}]},
        ],
        "chapters": [
            {"id": "c1", "title": "渡口", "content": "沈鸢把青霜剑压在船舷下。\n\n她记得灯塔下埋着账册。"},
            {"id": "c2", "title": "夜雨", "content": "雨落了一夜，渡口无人。"},
            {"id": "c3", "title": "后事", "content": "第三章：沈鸢得知师父未死。"},
        ],
    }


def test_tools_never_read_current_or_later_chapters(monkeypatch):
    project = _project()
    assert "青霜剑" in lookback.search_manuscript(project, 2, "青霜剑")
    assert "师父未死" not in lookback.search_manuscript(project, 2, "师父")
    assert "不在可读范围" in lookback.read_chapter(project, 2, 3)
    state = lookback.character_state(project, 2, "沈鸢")
    assert "灯塔下埋着账册" in state and "师父未死" not in state


def test_should_lookback_respects_setting_and_endpoint(monkeypatch):
    monkeypatch.setenv("INKFORGE_LOOKBACK", "")
    project = _project()
    assert lookback.should_lookback(project, 2, "continue") is True
    assert lookback.should_lookback(project, 0, "continue") is False
    assert lookback.should_lookback(project, 2, "rewrite") is False
    local = {**project, "settings": {"base_url": "http://127.0.0.1:8080/v1"}}
    assert lookback.should_lookback(local, 2, "continue") is False
    assert lookback.should_lookback({**local, "settings": {**local["settings"], "lookback_tools": "always"}}, 2, "continue")
    monkeypatch.setenv("INKFORGE_LOOKBACK", "off")
    assert lookback.should_lookback(project, 2, "continue") is False


def test_run_lookback_injects_only_tool_excerpts():
    project = _project()
    script = [
        {"content": "", "tool_calls": [
            {"id": "1", "type": "function", "function": {"name": "search_manuscript", "arguments": json.dumps({"query": "青霜剑"})}},
            {"id": "2", "type": "function", "function": {"name": "character_state", "arguments": json.dumps({"name": "沈鸢"})}},
        ]},
        {"content": "已核对。另外我猜她有一匹白马。"},
    ]
    seen = []

    async def chat_tools(settings, messages, tools):
        seen.append([m["role"] for m in messages])
        return script.pop(0)

    report = asyncio.run(lookback.run_lookback(project, 2, chat_tools=chat_tools))
    assert [call["tool"] for call in report["calls"]] == ["search_manuscript", "character_state"]
    assert "青霜剑" in report["material"] and "白马" not in report["material"]
    assert seen[1][-2:] == ["tool", "tool"]
    build = build_prompt(project, {"project": project, "chapter_id": "c3", "mode": "continue",
                                   "_lookback_material": report["material"]})
    joined = "\n".join(str(m.get("content", "")) for m in build.messages)
    assert "前文回查摘录" in joined and "青霜剑压在船舷下" in joined


def test_rejected_endpoint_is_skipped_afterwards(monkeypatch):
    monkeypatch.setenv("INKFORGE_LOOKBACK", "")
    project = _project()
    project["settings"]["base_url"] = "https://no-tools.example.com/v1"

    class Rejected(Exception):
        class response:
            status_code = 400

    async def chat_tools(settings, messages, tools):
        raise Rejected()

    report = asyncio.run(lookback.run_lookback(project, 2, chat_tools=chat_tools))
    assert report["skipped"] and report["material"] == ""
    assert lookback.should_lookback(project, 2, "continue") is False


def test_chat_with_tools_sends_tools_and_returns_message(monkeypatch):
    import httpx

    from app.llm import client as llm_client

    captured = {}

    def handler(request):
        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": None,
            "tool_calls": [{"id": "x", "type": "function", "function": {"name": "read_chapter", "arguments": "{}"}}]}}]})

    original = httpx.AsyncClient
    monkeypatch.setattr(llm_client.httpx, "AsyncClient",
                        lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(handler)))
    message = asyncio.run(llm_client.chat_with_tools(
        {"base_url": "https://api.example.com/v1", "model": "m", "context_budget": 0},
        [{"role": "user", "content": "核对"}], lookback.TOOLS))
    assert captured["tools"][0]["function"]["name"] == "search_manuscript"
    assert captured["stream"] is False and captured["tool_choice"] == "auto"
    assert message["tool_calls"][0]["function"]["name"] == "read_chapter"


def test_every_look_up_is_answered_and_a_later_failure_keeps_what_was_found(monkeypatch):
    monkeypatch.setenv("INKFORGE_LOOKBACK", "")
    project = _project()
    project["settings"]["base_url"] = "https://strict.example.com/v1"
    asked = [
        {"id": str(number), "type": "function", "function": {"name": "search_manuscript", "arguments": json.dumps({"query": query})}}
        for number, query in enumerate(["青霜剑", "船舷", "沈鸢", "师父", "渡口"])
    ]

    class Refused(Exception):
        class response:
            status_code = 400

    async def chat_tools(settings, messages, tools):
        if messages[-1]["role"] == "user":
            return {"content": None, "reasoning_content": "先查剑在哪里", "tool_calls": asked}
        turn = next(item for item in messages if item["role"] == "assistant")
        answered = [item["tool_call_id"] for item in messages if item["role"] == "tool"]
        # An endpoint refuses a history in which a call has no answer.
        assert [item["id"] for item in turn["tool_calls"]] == answered == ["0", "1", "2", "3", "4"]
        assert turn["reasoning_content"] == "先查剑在哪里"
        raise Refused("busy")

    report = asyncio.run(lookback.run_lookback(project, 2, chat_tools=chat_tools))
    assert len(report["calls"]) == 5 and report["skipped"] == "busy"
    assert report["material"].count("沈鸢把青霜剑压在船舷下") == 1, "three searches found the same paragraph"
    # The tools worked, so the next chapter may look back again.
    assert lookback.should_lookback(project, 2, "continue") is True


def test_a_long_list_of_look_ups_is_cut_in_the_history_too():
    project = _project()
    asked = [
        {"id": str(number), "type": "function", "function": {"name": "read_chapter", "arguments": json.dumps({"chapter_number": 1})}}
        for number in range(lookback.MAX_CALLS + 4)
    ]
    histories = []

    async def chat_tools(settings, messages, tools):
        histories.append(messages)
        return {"content": "", "tool_calls": asked}

    report = asyncio.run(lookback.run_lookback(project, 2, chat_tools=chat_tools))
    assert len(report["calls"]) == lookback.MAX_CALLS and len(histories) == 1
    turn = next(item for item in histories[0] if item["role"] == "assistant")
    assert len(turn["tool_calls"]) == lookback.MAX_CALLS
