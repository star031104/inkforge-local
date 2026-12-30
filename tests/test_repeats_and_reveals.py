"""Chapters that look alike get a verdict, and a mystery is open from the chapter that answers it."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import httpx
import pytest

from app.llm import structured_output
from app.llm.budget import request_budget, room_to_read, validate_request_budget
from app.llm.completion import ModelOutputTruncatedError
from app.llm.providers import PayloadOptions, build_chat_payload, context_window
from app.planning.beats import saved_beats, unmet_newcomers, volume_duties
from app.planning.model import apply_volume_routes
from app.planning.doubts import beat_rows
from app.planning.read_through import Reading, read_through
from app.planning.repeats import ALIKE, alike, judge_pairs, likeness
from app.planning.reveals import reveal_duty, settle_reveals
from app.planning.schedule import ending_parts
from app.planning.validation import validate_route_batch
from app.storage.schema.planning import normalize_mystery_answers
from app.storage.schema.project import ensure_project_defaults

SHEET = {
    1: "宋九在滩地用竹竿量水位，记下第一个潮时",
    2: "廖三拦住宋九，把欠条拍在他胸口",
    3: "豆子夜里挂灯数台阶，数到三十九级踩空摔下，崔守拙承认豆子夜盲",
    4: "韩敬斋带民夫上塘搬石填堵，手掌磨出血",
    5: "裴让之到市集打听旧书铺，买走两册旧历",
    6: "豆子挂灯数到第三十九级时踩空摔倒，崔守拙终于承认豆子夜盲",
}
ANSWER = {"question": "是谁推宋九下台", "truth": "闸官冯七约宋九上台，怕他查缺页，把他推下去", "reveal": "", "reveal_chapter": 4,
          "newcomers": [{"name": "冯七", "identity": "闸官"}]}


def _beats() -> list[dict]:
    return [
        {"number": number, "date": f"定波七年六月初{'一二三四五六'[number - 1]}", "scene": "", "event": event, "method": "", "covers": []}
        for number, event in SHEET.items()
    ]


def _project(**extra) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "production_spec": "宋九在潮房抄历。", "settings": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
        "characters": [{"id": name, "name": name, "role": "人物", "description": ""} for name in ("宋九", "豆子", "崔守拙", "韩敬斋", "廖三", "裴让之")],
        **extra,
    })


def test_rare_words_make_two_chapters_alike():
    scores = likeness(SHEET, set())
    assert max(scores, key=scores.get) == (3, 6) and scores[(3, 6)] > 0.3 and scores[(1, 2)] < ALIKE
    everywhere = {number: f"宋九左手写字，{text}" for number, text in SHEET.items()}
    assert likeness(everywhere, set())[(1, 2)] < ALIKE, "what every chapter says does not count"
    assert alike(SHEET, set(), set(SHEET), set()) == [(3, 6)] and alike(SHEET, set(), {1, 2}, set()) == []
    assert alike(SHEET, set(), {6}, {(3, 6)}) == [] and likeness({1: "", 2: ""}, set()) == {}


def _reading(**extra) -> Reading:
    return Reading(**{"what": "第 1 卷的节拍表", "rows": lambda rows: beat_rows(rows, {}), "faults": lambda rows: 0, **extra})


def _answering(verdicts: list[dict], asked: list[str]):
    async def model(_settings, messages, **options):
        assert options["think"] == structured_output.CHECK
        if "pairs" not in options["schema"]["properties"]:
            return {"conflicts": []}, []
        asked.append(messages[1]["content"])
        result = {"pairs": [verdicts[min(len(asked), len(verdicts)) - 1]]}
        options["validate"](result)
        return result, []
    return model


def test_a_chapter_told_twice_is_rewritten_once():
    asked: list[str] = []
    new = "豆子在台下替挑担的老人指路，崔守拙把灯油分给邻家"
    again = {"number": 1, "both": "豆子踩空、崔守拙承认夜盲", "same": True, "chapter": 6, "rewrite": {"[6.event]": new}}
    fixed, notes = asyncio.run(read_through(_project(), _beats(), _reading(), _answering([again], asked)))
    assert fixed[5]["event"] == new and fixed[2]["event"] == SHEET[3] and "改正 1 处前后打架或重复" in notes[0]
    assert len(asked) == 1, "after the rewrite no pair is left to judge"
    assert "【第 1 对】" in asked[0] and "[3.event] 第3章事件（定波七年六月初三）" in asked[0] and "【这一卷的计划（还没有动笔）】" in asked[0]
    # A rewrite that tells the same thing in other words, or harms the plan, is not taken.
    same = {**again, "rewrite": {"event": "豆子挂灯数到第三十九级时踩空摔倒了，崔守拙只好承认豆子夜盲"}}
    kept, notes = asyncio.run(read_through(_project(), _beats(), _reading(), _answering([same], [])))
    assert kept == _beats() and notes == []
    # It is asked for once more, told that a few new words are not enough.
    asked.clear()
    fixed, _notes = asyncio.run(read_through(_project(), _beats(), _reading(), _answering([same, again], asked)))
    assert fixed[5]["event"] == new and "这一次把发生的事、地点和结果一起换掉" in asked[1] and "这一次把" not in asked[0]
    labelled = {**again, "rewrite": {"event": f"第6章事件（定波七年六月初六）：{new}"}}
    assert asyncio.run(read_through(_project(), _beats(), _reading(), _answering([labelled], [])))[0][5]["event"] == new
    harmed = _reading(faults=lambda rows: sum("指路" in item["event"] for item in rows))
    assert asyncio.run(read_through(_project(), _beats(), harmed, _answering([again], [])))[0] == _beats()


def test_what_is_settled_stays_and_every_pair_needs_a_verdict():
    asked: list[str] = []
    wrong_one = {"number": 1, "both": "踩空", "same": True, "chapter": 3, "rewrite": {"event": "豆子在台下替挑担的老人指路"}}
    reading = _reading(kept=frozenset({3}))
    fixed, _notes = asyncio.run(read_through(_project(), _beats(), reading, _answering([wrong_one], asked)))
    assert fixed == _beats() and "第3章（不能改）" in asked[0], "the chapter that may not change is shown, not changed"
    earlier = _reading(earlier=((0, "豆子挂灯数到三十九级踩空摔下，崔守拙承认豆子夜盲"),), before="第0章：豆子摔了")
    asked.clear()
    asyncio.run(read_through(_project(), _beats(), earlier, _answering([{"number": 9, "both": "", "same": False}], asked)))
    assert "第0章（不能改）：豆子挂灯数到三十九级" in asked[0]

    async def silent(_settings, _messages, **options):
        options["validate"]({"pairs": [{"number": 1, "both": "无", "same": False}, {"number": 2, "both": "无"}]})

    with pytest.raises(ValueError, match="第 2 对没有给出结论"):
        asyncio.run(judge_pairs({}, "", [(1, 2), (1, 3)], {1: {}, 2: {}, 3: {}}, str, {1, 2, 3}, set(), silent))
    notes = asyncio.run(read_through(_project(), _beats(), _reading(), _answering([{"number": 9}], [])))[1]
    assert len(notes) == 1 and "没有给出结论" in notes[0]


def test_the_chapter_that_answers_a_mystery_is_the_one_whose_beat_says_so():
    duties = [{"code": "M1", "kind": "M", "question": ANSWER["question"], "truth": ANSWER["truth"], "revealed": "yes", "text": ""}]
    beats = _beats()
    beats[1]["covers"] = beats[4]["covers"] = ["M1"]
    saved = saved_beats([{**item, "reader_learns": "", "climax": False} for item in beats], duties)
    answers = [deepcopy(ANSWER), {"question": "没人回答的事", "reveal_chapter": 3}]
    settle_reveals(answers, saved)
    assert [item["reveal_chapter"] for item in answers] == [5, 3] and answers[0]["reveal"] == SHEET[5], "told as its chapter tells it"
    settle_reveals(None, saved)


def test_a_volume_planned_again_by_hand_moves_its_answers_too():
    beats = [{"number": number, "date": "", "event": event, "turns": [], "duties": []} for number, event in SHEET.items()]
    beats[4]["duties"] = [reveal_duty(ANSWER["question"])]
    routes = [{"id": f"r{number}", "number": number, "title": f"路线{number}", "goal": event} for number, event in SHEET.items()]
    volume = {"id": "v1", "number": 1, "title": "卷", "chapter_start": 1, "chapter_end": 6, "chapters": routes, "beats": beats}
    applied = apply_volume_routes(_project(planning={"master": {"mystery_answers": [deepcopy(ANSWER)]}, "volumes": [volume]}), "v1")
    assert applied["planning"]["master"]["mystery_answers"][0]["reveal_chapter"] == 5


def test_somebody_only_the_answer_knows_is_met_before():
    volumes = [
        {"id": f"v{number}", "number": number, "title": "卷", "chapter_start": first, "chapter_end": first + 5, "chapters": [], "beats": []}
        for number, first in ((1, 1), (2, 7))
    ]
    project = _project(planning={"master": {"mystery_answers": [{**ANSWER, "reveal_chapter": 9}]}, "volumes": volumes})
    first, second = project["planning"]["volumes"]
    meet = [item["text"] for item in volume_duties(project, first) if "冯七" in item["text"] and item["kind"] == "P"]
    assert meet == ["让冯七（闸官）在第 9 章之前以平常身份出场办一件事，看不出和谜团有关"]
    first["beats"] = [{"number": 2, "date": "", "event": "闸官冯七拦住一车石料"}]
    assert unmet_newcomers(project, second) == []
    assert normalize_mystery_answers([{**ANSWER, "newcomers": ["坏的", {"name": " 冯七 "}]}])[0]["newcomers"] == [{"name": "冯七", "identity": ""}]


def test_the_ending_gives_every_person_room():
    ending = (
        "大潮提前到来，死亡压到数十。宋九杖责后逐出潮房；韩敬斋上疏自陈，被革职；钟四娘烧了绳结。宋九把真名告诉钟四娘。"
        "不可逆的代价：宋九失去差事，韩敬斋失去官位，钟四娘失去绳结，临潮府从此知道潮历也会错。"
    )
    parts = ending_parts(ending, 4, ["宋九", "钟四娘", "韩敬斋"])
    assert parts[0] == "大潮提前到来，死亡压到数十。" and len(parts) == 4
    assert not any("宋九杖责" in part and "烧了绳结" in part for part in parts), "one sentence, but not one chapter"
    assert parts[-1].endswith("临潮府从此知道潮历也会错。") and "失去" not in "".join(parts)


def _route(number: int, hook: str) -> dict:
    return {
        "number": number, "title": f"{'甲乙丙丁戊己'[number - 1]}字第一塘", "goal": f"{'石料车翻'  if number == 1 else '盐包淋雨' if number == 2 else '铜漏结冰'}在半路",
        "conflict": f"{number}个人不肯让路", "turning_point": f"第{number}个人松手", "ending_hook": hook, "must_keep": [], "must_avoid": [],
    }


def test_an_old_likeness_is_no_fault_of_the_next_chapter():
    twice = "他把沾血的麻绳压在潮簿底下，灯芯炸了一声"
    old = [_route(1, twice), _route(2, twice)]
    validate_route_batch({"chapters": [_route(3, "闸口的木板漂走了，没人去追")]}, [3], old)
    with pytest.raises(ValueError, match="第 1 与第 2 条章节章末变化高度重复"):
        validate_route_batch({"chapters": [old[1]]}, [2], old[:1])


# -- thinking before the answer ----------------------------------------------

DEEPSEEK = {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash", "top_p": 0.9, "context_budget": 64000}
# Reasons on demand as well, but nobody has said how much its models hold.
ZHIPU = {"base_url": "https://open.bigmodel.cn/api/paas/v4", "model": "glm-5", "context_budget": 64000}


def test_a_book_that_fills_its_budget_still_leaves_room_to_reason():
    wanted = structured_output.THINKING_TOKENS
    late = [{"role": "user", "content": "前" * 58000}]
    room = structured_output.thinking_room(DEEPSEEK, late, 4000, structured_output.CHECK, wanted)
    assert room == wanted, "the budget is for what the model has to read; it holds far more than that"
    validate_request_budget(DEEPSEEK, late, 4000 + room)
    # Nor does the answer take anything from the chapters before; where nobody knows what the model holds, it has to.
    assert room_to_read(DEEPSEEK, 8000) == 64000 - 900 and room_to_read(ZHIPU, 8000) == 64000 - 900 - 8000
    with pytest.raises(ValueError, match="上下文预算不足"):  # what it has to read is still held to the budget
        structured_output.thinking_room(DEEPSEEK, [{"role": "user", "content": "前" * 99000}], 4000, structured_output.CHECK, wanted)
    # What a model holds is not guessed: there the reasoning has to fit into the budget.
    assert structured_output.thinking_room(ZHIPU, late, 4000, structured_output.CHECK, wanted) == 0
    saved = {**DEEPSEEK, "capabilities": {"detected": True, "server": "deepseek", "thinking_object": True}}
    assert context_window(saved) == context_window(DEEPSEEK) == 1_000_000 and context_window(ZHIPU) == 0
    unlimited = {**DEEPSEEK, "context_budget": 0}
    assert request_budget(unlimited, late, wanted).fits and request_budget(unlimited, late, wanted).available_output_tokens is None


def test_only_a_check_that_asks_for_it_reasons_first():
    def payload(settings: dict, options: PayloadOptions | None = None, json_mode: bool = True) -> dict:
        return build_chat_payload(settings, [], stream=True, json_mode=json_mode, options=options)

    assert payload(DEEPSEEK)["thinking"] == {"type": "disabled"} and payload(DEEPSEEK)["top_p"] == 0.9
    thought = payload(DEEPSEEK, PayloadOptions(think=True))
    assert thought["thinking"] == {"type": "enabled"} and thought["top_p"] == 0.95 and thought["response_format"] == {"type": "json_object"}
    assert payload({**DEEPSEEK, "enable_thinking": True})["thinking"] == {"type": "disabled"}, "the writer's switch is not the checks'"
    assert payload({**DEEPSEEK, "enable_thinking": True}, json_mode=False)["top_p"] == 0.95
    assert "thinking" not in payload({**DEEPSEEK, "base_url": "https://api.example.com/v1"}, PayloadOptions(think=True))


def test_reasoning_gets_its_own_room_and_steps_back_when_it_fails(monkeypatch):
    calls: list[tuple[bool, int, float]] = []
    asked: list[list[dict]] = []
    replies: list = []

    async def fake(_settings, messages, *, options=None, max_tokens, timeout_seconds, **_kwargs):
        calls.append((bool(options and options.think), max_tokens, timeout_seconds))
        asked.append(messages)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def ask(settings: dict = DEEPSEEK, think: str = structured_output.CHECK, **extra):
        calls.clear()
        asked.clear()
        return asyncio.run(structured_output.structured_completion(
            settings, [{"role": "user", "content": "核对"}], max_tokens=1000, timeout_seconds=60, temperature=0.1, think=think, **extra,
        ))

    monkeypatch.setattr(structured_output, "chat_once", fake)
    replies[:] = ['{"ok": 1}']
    assert ask()[0] == {"ok": 1} and calls == [(True, 1000 + structured_output.THINKING_TOKENS, structured_output.THINKING_SECONDS)]
    replies[:] = ['{"ok": 1}']
    assert ask(think_tokens=structured_output.LONG_READ_TOKENS)[0] and calls[0][1] == 1000 + structured_output.LONG_READ_TOKENS
    replies[:] = [ModelOutputTruncatedError("到上限"), '{"ok": 2}']
    result, warnings = ask()
    assert result == {"ok": 2} and [call[0] for call in calls] == [True, True] and calls[0] == calls[1]
    assert asked[0] == asked[1][:-1] and asked[1][-1]["content"] == structured_output.COME_TO_AN_ANSWER and "重想一次" in warnings[0]
    replies[:] = [ModelOutputTruncatedError("到上限"), ModelOutputTruncatedError("到上限"), '{"ok": 2}']
    assert ask()[0] == {"ok": 2} and [call[0] for call in calls] == [True, True, False] and 2000 <= calls[2][1] < 1000 + structured_output.THINKING_TOKENS
    # A long reading fills the window to the last token: the reminder takes its own out of the room to reason in.
    narrow = {**ZHIPU, "context_budget": 20000}
    replies[:] = [ModelOutputTruncatedError("到上限"), '{"ok": 2}']
    assert ask(narrow, think_tokens=structured_output.LONG_READ_TOKENS)[0] == {"ok": 2} and calls[1][0] and calls[1][1] < calls[0][1]
    for messages, (_think, tokens, _seconds) in zip(asked, calls, strict=True):
        validate_request_budget(narrow, messages, tokens)
    for stalled in (httpx.ReadTimeout("停住了"), asyncio.TimeoutError()):
        replies[:] = [stalled, '{"ok": 6}']
        result, warnings = ask()
        assert result == {"ok": 6} and calls == [(True, 1000 + structured_output.THINKING_TOKENS, structured_output.THINKING_SECONDS), (False, 2000, 60)]
        assert "思考太久" in warnings[0]
        replies[:] = [stalled]
        with pytest.raises(type(stalled)):
            ask({**DEEPSEEK, "think_checks": False})
    refused = httpx.HTTPStatusError("400", request=httpx.Request("POST", "https://x"), response=httpx.Response(400))
    replies[:] = [refused, '{"ok": 3}']
    result, warnings = ask()
    assert result == {"ok": 3} and [call[0] for call in calls] == [True, False] and "先思考再输出 JSON" in warnings[0]
    for settings in ({**DEEPSEEK, "think_checks": False}, {**ZHIPU, "context_budget": 4000}, {**DEEPSEEK, "base_url": "http://127.0.0.1:8080/v1"}):
        replies[:] = ['{"ok": 4}']
        assert ask(settings)[0] == {"ok": 4} and calls[0][0] is False and calls[0][2] == 60
        assert calls[0][1] == 2000, "and writes in its answer what it would have thought"
    replies[:] = ['{"ok": 4}']
    assert ask({**DEEPSEEK, "think_checks": False}, token_ceiling=1500)[0] and calls[0][1] == 1500
    # Plans have a switch of their own; what asks for nothing never reasons.
    for settings, purpose, thinks in (
        ({**DEEPSEEK, "think_checks": False}, structured_output.PLAN, True),
        ({**DEEPSEEK, "think_plans": False}, structured_output.PLAN, False),
        ({**DEEPSEEK, "think_plans": False}, structured_output.CHECK, True),
        (DEEPSEEK, "", False),
    ):
        replies[:] = ['{"ok": 5}']
        assert ask(settings, purpose)[0] == {"ok": 5} and calls[0][0] is thinks
