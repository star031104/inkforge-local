"""A dated beat sheet and the route checks have to agree, or planning stops for good."""
from __future__ import annotations

import asyncio
import contextlib
import json

import pytest

from app.planning import director_planning, prompts, route_validation
from app.planning.author_facts import merge_author_text
from app.planning.beats import review_beats, saved_beats, volume_duties
from app.planning.route_validation import (
    _audit_route_checkpoint_prefix,
    guarded_outcomes,
    own_beat_text,
    takes_turn,
)
from app.storage.schema.project import ensure_project_defaults

TURN = "六月三十廖三按期上门，钟四娘以盐户绳结账挡下四十贯赌债，宋九欠下查清三年前真相的承诺。"
EVENT = "钟四娘来潮房问三年前潮簿缺页的事，宋九说缺了三页，钟四娘用绳结比出一百一十八，两人约定他查真相她挡债。"
ROUTE = {
    "number": 1, "title": "绳结上的四十贯",
    "goal": "钟四娘到潮房追问三年前缺页，宋九据实答缺三页；她与宋九立下约定：她以盐户绳结账替他挡下四十贯赌债，他须查清决口的真相。",
    "conflict": "宋九怕应下此事便把自己绑进盐户与官府的旧账；钟四娘只把绳结拍在他案上，逼他当场认下这桩交易。",
    "turning_point": "钟四娘把打了一百一十八个结的麻绳压在缺页的潮簿上，宋九第一次没有推脱，用左手在私簿上记下这笔账。",
    "ending_hook": "钟四娘走时说，六月三十她会来。", "must_keep": ["宋九只能用左手写字"], "must_avoid": ["廖三不在本章出现"],
}


def _book(**volume) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "genre": "历史穿越架空小说",
        "settings": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
        "characters": [{"id": str(n), "name": name, "role": "人物"} for n, name in enumerate(("宋九", "钟四娘", "廖三"))],
        "planning": {
            "master": {"mystery_answers": [
                {"question": "谁推的人", "truth": "潮房书吏推的", "reveal": "约第二章，当面对质"},
                {"question": "谁收的簿子", "truth": "巡使奉令收的", "reveal": "约第二十六章"},
            ]},
            "volumes": [
                {"id": "v1", "number": 1, "title": "四十一级台阶", "chapter_start": 1, "chapter_end": 2,
                 "goal": "宋九查清旧账", "conflict": "债主催逼", "turning_points": [TURN],
                 "subplots": ["钟四娘的绳结：本卷走到六月三十挡债，宋九欠下查清真相的承诺"],
                 "beats": [
                     {"number": 1, "date": "定波七年五月廿一", "event": EVENT, "turns": [], "duties": []},
                     {"number": 2, "date": "定波七年六月三十", "event": "廖三按期上门，钟四娘挡债。", "turns": [TURN], "duties": []},
                 ], **volume},
                {"id": "v2", "number": 2, "title": "未时三刻", "chapter_start": 3, "chapter_end": 4},
            ],
        },
    })


def _plan(project: dict, monkeypatch, answers: list[dict], how: list[dict] | None = None) -> tuple[dict, list[str], list[str]]:
    asked: list[str] = []

    def answer(messages) -> dict:
        asked.append(messages[-1]["content"])
        return {"route": answers[min(len(asked), len(answers)) - 1]}

    async def chat(_settings, messages, **options):
        (how if how is not None else []).append(options)
        return json.dumps(answer(messages), ensure_ascii=False)

    async def completion(_settings, messages, **options):
        (how if how is not None else []).append(options)
        return answer(messages), []

    monkeypatch.setattr(director_planning, "chat_once", chat)
    service = director_planning.create_director_planning_service(completion)
    volume = project["planning"]["volumes"][0]
    route, warnings = asyncio.run(service.plan_chapter_route(project, volume, 1, []))
    return route, warnings, asked


def test_whoever_lays_out_a_chapter_plays_it_through_first(monkeypatch):
    """In four seconds a second half of the token had appeared in the officer's hand, and the scar on the wrong man."""
    how: list[dict] = []
    _plan(_book(), monkeypatch, [ROUTE], how)
    assert len(how) == 3 and all(item["think"] == director_planning.PLAN and item["workload"] == "reasoning" for item in how)
    for plain in (_book(), _book(beats=[])):
        if plain["planning"]["volumes"][0]["beats"]:
            plain["settings"] = {**plain["settings"], "base_url": "http://127.0.0.1:11434/v1"}
        how.clear()
        with contextlib.suppress(ValueError):
            _plan(plain, monkeypatch, [ROUTE], how)
        assert how and all("think" not in item and item["json_mode"] for item in how), "no switch for it, or no sheet to play from"
    rules = prompts.DIRECTOR_CHAPTER_ROUTE_PROMPT
    assert "照先后把这一章演一遍" in rules and "不另添线索" in rules
    assert not [word for word in ("潮", "塘", "书手", "盐户", "宋九", "鼓", "绳结", "知府", "调查", "证据", "证物") if word in rules]


def test_a_route_that_follows_its_beat_never_stops_the_book(monkeypatch):
    project = _book()
    volume = project["planning"]["volumes"][0]
    route, warnings, asked = _plan(project, monkeypatch, [ROUTE])
    assert route["title"] == ROUTE["title"] and route["story_date"] == "定波七年五月廿一"
    # Asked again without being told to throw the planned event away, then kept with a note.
    assert len(asked) == 3 and all("本章的事件不变" in text and EVENT in text for text in asked[1:])
    assert route["quality_warnings"] and "提前占用第 2 章" in warnings[0]
    # A resumed run keeps it as well; a route nobody accepted is still planned again.
    assert _audit_route_checkpoint_prefix(project, volume, [route]) == (1, "")
    assert _audit_route_checkpoint_prefix(project, volume, [{**route, "quality_warnings": []}])[0] == 0


def test_without_a_beat_the_strict_checks_still_apply(monkeypatch):
    project = _book(beats=[])
    with pytest.raises(ValueError, match="提前占用第 2 章"):
        _plan(project, monkeypatch, [ROUTE])


def test_the_authors_own_limits_are_never_waived(monkeypatch):
    project = _book()
    monkeypatch.setattr(route_validation, "_director_chapter_forbidden_terms", lambda *_args: ["缺页"])
    with pytest.raises(ValueError, match="作者章级禁入词"):
        _plan(project, monkeypatch, [ROUTE])


def test_words_of_the_own_beat_do_not_count_as_a_leak():
    volume = _book()["planning"]["volumes"][0]
    event = "钟四娘用盐户的绳结账记下他欠的四十贯赌债，说六月三十她来挡。"
    text = event + "宋九不敢应声，盐户们在塘上等着。"
    assert takes_turn(text, TURN) and not takes_turn(text, TURN, own=event)
    assert EVENT in own_beat_text(volume, 1) and own_beat_text(volume, 9) == ""


def test_an_outcome_the_beat_itself_delivers_is_not_guarded():
    result = "宋九实测满十五天，确认大潮会早来一个多时辰，误差缩到两刻"
    beats = [{"number": 1, "event": "宋九实测满十五天，确认大潮早来一个多时辰。", "turns": [], "duties": []}]
    volume = _book(goal=result, beats=beats)["planning"]["volumes"][0]
    assert result not in guarded_outcomes(volume, 1)
    beats[0]["event"] = "廖三第一次登门。"
    assert result in guarded_outcomes(volume, 1)


def test_each_chapter_gets_its_own_step_of_a_long_duty():
    project = _book()
    volume = project["planning"]["volumes"][0]
    duties = volume_duties(project, volume)
    shown = {item["code"]: item["text"] for item in duties}
    assert "本卷揭开（约第 2 章）。真相：潮房书吏推的" in shown["M1"] and "只留一条具体线索" in shown["M2"]
    rows = saved_beats([
        {"number": 1, "date": "", "scene": "", "event": "", "method": "", "reader_learns": "", "climax": False, "covers": ["S1", "M1", "M2"]},
        {"number": 2, "date": "", "scene": "", "event": "", "method": "", "reader_learns": "", "climax": False, "covers": ["S1", "M1", "T1"]},
    ], duties)
    first, second = "；".join(rows[0]["duties"]), "；".join(rows[1]["duties"])
    # Neither the end of the subplot nor the answer is handed to a chapter that must not reach it.
    assert "支线“钟四娘的绳结”往前走一步" in first and "挡债" not in first and "潮房书吏推的" not in first + rows[0]["event"]
    assert "揭开谜团“谁推的人”：潮房书吏推的" in second and "巡使奉令" not in first + second
    assert rows[1]["turns"] == [TURN]


def test_a_turn_told_too_early_is_named_in_the_review():
    duties = [{"code": "T1", "kind": "T", "text": TURN}]
    beats = [
        {"number": 1, "date": "五月廿一", "event": "廖三按期上门，钟四娘以绳结账挡下四十贯赌债，宋九欠下查清真相的承诺。", "method": "a",
         "scene": "潮房门口，雨刚停", "covers": [], "reader_learns": "他是谁，为什么着急", "climax": False},
        {"number": 2, "date": "六月三十", "event": "钟四娘再次来到潮房，要宋九兑现答应过的事。", "method": "b",
         "scene": "潮房里，天黑", "covers": ["T1"], "reader_learns": "他欠下了什么人情", "climax": False},
    ]
    text = "；".join(review_beats(beats, duties, span=(1, 2), final=False))
    assert "第 1 章把第 2 章的关键转折提前写掉了" in text


def test_a_card_does_not_say_the_same_thing_twice():
    author = ["宇字塘段长，二十九岁，管六十二户盐户，不识字，记事靠绳结。", "她有一根打了一百一十八个结的麻绳，一个结是一条命。"]
    model = "宇字塘段长，二十九岁，管六十二户盐户。不识字，记事靠绳结，一根麻绳打了一百一十八个结。常年在塘上走，手背有盐渍裂口。"
    assert merge_author_text(author, model, 600) == "".join(author) + "常年在塘上走，手背有盐渍裂口。"
