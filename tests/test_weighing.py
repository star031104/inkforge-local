"""Before the lead's choice of a chapter the reader sees what it costs him."""
from __future__ import annotations

import asyncio

import pytest

from app.director import prose
from app.director.context import DirectorContext
from app.director.final_fixes import weighed_draft, weighed_event
from app.llm.structured_output import CHECK
from app.review.tightening import CHOICE_SCHEMA, CUTS_SCHEMA
from app.review.weighing import LATELY, Weighed, lately_weighed, show_what_it_costs

CHOICE = "他把钥匙交给守门人，换夜里进库房一回"
LINES = [
    "灯油快尽了。守门人把手摊在桌上。",
    "“钥匙留下，人进去。”守门人说，“天亮以前出来。这话我只说一回。”",
    "他摸着腰里那把钥匙。钥匙是师父给的，磨得发亮。",
    "他解下钥匙，放进守门人手里。守门人没有数，揣了。",
    "库房的门开了一条缝。",
]
DRAFT = "\n\n".join(LINES)
LINE = "钥匙一离手，这道门往后就由不得他了，想再摸一摸也轮不着他"
SEEN = {"choice": "P4-S1", "weighs": "P3-S2", "about": "师父给的钥匙"}
NOWHERE = {"choice": "P4-S1", "weighs": "没有", "about": ""}


def _asked(*answers, draft=DRAFT, **options):
    """``(what became of the draft, what every call was shown)``; the validator sees each answer as the client would."""
    left, seen = [*answers], []

    async def completion(_settings, messages, *, validate=None, **asked):
        seen.append({"messages": messages, **asked})
        while True:
            answer = left.pop(0)
            try:
                validate(answer)
                return answer, []
            except ValueError as problem:
                seen[-1].setdefault("sent_back", []).append(str(problem))

    shown = asyncio.run(show_what_it_costs(draft, CHOICE, "沈三", settings={}, completion=completion, **options))
    return shown, seen


def _put(line=LINE, before="P4-S1", loses="钥匙", where="P3-S1"):
    return {"loses": loses, "from": where, "line": line, "before": before}


def test_where_he_weighs_it_nothing_is_touched():
    shown, seen = _asked(SEEN, SEEN)
    assert shown == Weighed(DRAFT, seen="钥匙是师父给的，磨得发亮。") and len(seen) == 2
    system, page = (message["content"] for message in seen[0]["messages"])
    assert "沈三做出关键选择时" in system and '{"choice":"P3-S2"' in system
    assert CHOICE in page and "[P4-S1]" in page and seen[0]["think"] == CHECK


def test_what_one_reader_misses_the_other_may_find():
    """推的时候他只想着一样：灯掉下去，这台口他这辈子别想再近: the first reader said that there was nothing."""
    shown, _seen = _asked(NOWHERE, SEEN)
    assert shown.seen == "钥匙是师父给的，磨得发亮。" and shown.draft == DRAFT


@pytest.mark.parametrize("weighs", [
    "没有", "", "P9-S9",
    "P2-S1",  # said aloud
    "P2-S4",  # said aloud too: the speech began two sentences before
])
def test_where_nothing_shows_it_a_line_goes_in_before_the_choice(weighs):
    shown, seen = _asked({**NOWHERE, "weighs": weighs}, NOWHERE, _put())
    assert shown.added == f"{LINE}。" and not shown.seen and len(seen) == 3
    assert shown.draft == "\n\n".join([*LINES[:3], f"{LINE}。", *LINES[3:]])
    page = seen[2]["messages"][1]["content"]
    assert "他做出选择的是 P4-S1" in page and "P3-S1" in page


def test_a_thought_far_from_the_choice_is_about_something_else():
    draft = "\n\n".join(["他怕丢了这份差事，值房也住不成。", *(f"第{n}级石阶是湿的。" for n in range(30)), *LINES])
    far = {"choice": "P35-S1", "weighs": "P1-S1", "about": "差事"}
    shown, _seen = _asked(far, far, _put(before="P35-S1"), draft=draft)
    assert shown.added


def test_inside_a_paragraph_the_line_joins_it():
    shown, _seen = _asked(NOWHERE, NOWHERE, _put(before="P3-S2"))
    assert shown.draft.split("\n\n")[2] == f"他摸着腰里那把钥匙。{LINE}。钥匙是师父给的，磨得发亮。"


@pytest.mark.parametrize("answer, why", [
    (_put(before="P5-S1"), "可以插的地方"),
    (_put(before="P2-S4"), "可以插的地方"),  # in the middle of what the gatekeeper says
    (_put(where="没有"), "正文没有写过的不能用"),
    (_put(line="舍不得钥匙"), "20 到 60 字"),
    (_put(line="他想，钥匙交出去就收不回来了，“人在钥匙在。”"), "不用引号"),
    (_put(loses="师父的恩情"), "照正文里的叫法"),
    (_put(loses="库房"), "line 里没有写到“库房”"),
    (_put(line="他知道这把钥匙交出去，往后就再也没有回头路了。"), "他知道"),
    (_put(line="他想起守门人收钥匙的时候，总要拿左手压一压衣襟，往后怕也一样。"), "想起"),
    (_put(line="他的手在钥匙上停了一停，朝守门人看了一眼，又慢慢收回来。"), "只写了动作和样子"),
    (_put(line="为了打这把钥匙，当掉了三亩水田，交出去就更还不上了。"), "三亩"),
    (_put(line="钥匙交出去，阿芸往后就只能在门外头等他了。"), "阿芸"),
    (_put(line="他摸着腰里那把钥匙。钥匙是师父给的，磨得发亮。"), "只写了动作"),
])
def test_what_may_not_go_in_is_sent_back(answer, why):
    """想起宋九收牌时总要压一压衣襟: he had never seen the man; and a hand that stops above the inkstone says nothing."""
    shown, seen = _asked(NOWHERE, NOWHERE, answer, _put(), names=["阿芸", "沈三"])
    assert why in seen[2]["sent_back"][0] and shown.added == f"{LINE}。"


def test_a_figure_or_a_person_the_book_knows_may_be_thought_of():
    line = "三亩水田换来的钥匙，一口气也没有喘匀就要交出去，阿芸往后还能指望谁。"
    shown, seen = _asked(NOWHERE, NOWHERE, _put(line=line), names=["阿芸"], known="阿芸家的三亩水田是那年当掉的。")
    assert shown.added == line and "sent_back" not in seen[2]


def test_whoever_writes_the_line_is_told_what_was_thought_of_lately_and_what_was_wrong_before():
    _shown, seen = _asked(
        NOWHERE, NOWHERE, _put(), contract="这一章要进库房", lately=["他想起师父。"], refused=["“旧的一句”：前文说钥匙已经丢了"]
    )
    page = seen[2]["messages"][1]["content"]
    assert "这一章换一样】\n- 他想起师父。" in page and "没有采用，因为】\n- “旧的一句”：前文说钥匙已经丢了" in page and "这一章要进库房" in page


def test_no_two_chapters_say_it_in_the_same_turn():
    """不另抄，眼前省一张纸 and, chapters later, 不递，眼前省这一问: eight lines of fifteen came out of one mould."""
    lately = ["另抄一张，旧页就压在案角；不另抄，眼前省一张纸。", "阿芸把灯交给他，灯就不是她的了。"]
    mould, other = "钥匙交出去，门就不归他管了；不交，眼前省这一问。", "钥匙交给他，门往后就不归自己管了。"
    shown, seen = _asked(NOWHERE, NOWHERE, _put(line=mould), _put(line=other), lately=lately, names=["阿芸"])
    assert "“眼前省”前几章这种时候已经这样写过" in seen[2]["sent_back"][0] and shown.added == other
    assert "眼前" not in seen[2]["messages"][0]["content"], "the words of the task come back in every line"


def test_the_choice_is_made_where_he_first_makes_it():
    """我抄 he had said long before he bent over the page."""
    shown, seen = _asked({**NOWHERE, "choice": "P5-S1"}, NOWHERE, _put())
    assert "他做出选择的是 P4-S1" in seen[2]["messages"][1]["content"] and shown.added


def test_a_plan_without_a_choice_asks_nobody():
    async def completion(*_args, **_options):
        raise AssertionError("nothing to ask")

    assert asyncio.run(show_what_it_costs(DRAFT, " ", "他", settings={}, completion=completion)) == Weighed(DRAFT)


def test_only_the_last_chapters_count_as_lately():
    project = {"chapters": [{"plan": {"weighed": f"第{n}句"}} for n in range(1, 8)] + [{"plan": None}, {}]}
    assert lately_weighed(project, 7) == [f"第{n}句" for n in range(8 - LATELY, 8)]
    assert lately_weighed(project, 9) == ["第6句", "第7句"] and lately_weighed(project, 0) == []


def _candidate(draft, *found):
    issues = [
        {"severity": severity, "category": "设定", "message": message, "suggestion": "", "checker": "world", "issue_id": message,
         "evidence_verified": True, "evidence": [{"id": "P1-S1", "quote": quote}], "authority_evidence": "前面写明了"}
        for severity, message, quote in found
    ]
    audit = {"score": 100 - 8 * len(issues), "verdict": "pass", "issues": issues, "local_checks": {"issues": []}, "audit_mode": "full"}
    return {"draft": draft, "audit": audit, "contract": {}, "attempt": 1}


def _weighed(lines, faults):
    """What stays of a sound draft when ``lines`` are tried one after the other and a reader finds ``faults`` with them."""
    asked, left = [], [*lines]

    async def weigh(draft, refused):
        asked.append([*refused])
        line = left.pop(0)
        return Weighed(f"{line}\n\n{draft}", added=line) if line else Weighed(draft, seen="他舍不得。")

    async def read(draft):
        return _candidate(draft, *((severity, message, line) for line, (severity, message) in faults.items() if line in draft))

    best, shown = asyncio.run(weighed_draft(_candidate(DRAFT), 85, weigh=weigh, read=read))
    return best["draft"], shown, asked


def test_a_line_nobody_objects_to_stays():
    draft, shown, asked = _weighed(["他舍不得那把钥匙。"], {})
    assert draft.startswith("他舍不得那把钥匙。") and shown.added and asked == [[]]
    assert weighed_event(7, shown) == ("第 7 章：主角做关键选择以前补了一笔他舍不得什么：他舍不得那把钥匙。", "success")


def test_a_line_at_odds_with_the_book_is_tried_once_more_and_then_left_out():
    wrong = {"钥匙是买来的。": ("medium", "前面说钥匙是师父给的"), "钥匙是捡来的。": ("medium", "前面说钥匙是师父给的")}
    draft, shown, asked = _weighed(["钥匙是买来的。", "他舍不得那把钥匙。"], wrong)
    assert shown.added == "他舍不得那把钥匙。" and "买来" not in draft
    assert asked[1] == ["“钥匙是买来的。”：前面说钥匙是师父给的"]
    draft, shown, asked = _weighed([*wrong], wrong)
    assert draft == DRAFT and shown == Weighed(DRAFT) and len(asked) == 2


def test_a_chapter_that_shows_it_already_is_not_read_again():
    draft, shown, asked = _weighed([""], {})
    assert draft == DRAFT and shown.seen == "他舍不得。" and not shown.added and len(asked) == 1


def _steps(completion):
    """The director's own steps that change a chapter which has passed."""
    names = (
        "store", "_attach_indexed_retrieval", "_persist_context_snapshot", "chat_stream", "chat_once",
        "_director_candidate_gate_failures", "_director_event", "_record_task_event", "_director_experience_hints",
    )
    prose.install(ctx := DirectorContext(run_structured_completion=completion, **dict.fromkeys(names)))
    return ctx._director_weigh, ctx._director_tighten


def _book(**settings):
    plans = [{"weighed": "他舍不得那盏灯。"}, {"key_choice": CHOICE, "pov_character": "沈三", "goal": "进库房"}]
    return {
        "settings": {"base_url": "https://api.example.com/v1", **settings}, "characters": [{"name": "沈三"}, {"name": "阿芸"}],
        "chapters": [{"content": "沈三守了三亩水田。", "plan": plans[0]}, {"content": DRAFT, "plan": plans[1]}],
    }


@pytest.mark.parametrize("settings, asks", [
    ({"weigh_choice": True}, True), ({}, False), ({"weigh_choice": True, "critic_budget": "light"}, False), ({"weigh_choice": True, "base_url": ""}, False),
])
def test_the_director_asks_with_what_the_book_has_said(settings, asks):
    seen = []

    async def completion(_settings, messages, *, validate=None, **_options):
        seen.append(messages)
        answer = NOWHERE if "【可以插的地方】" not in messages[1]["content"] else _put(line="钥匙交出去，守了这些年的三亩水田往后就由不得他了。")
        validate(answer)
        return answer, []

    book = _book(**settings)
    shown = asyncio.run(_steps(completion)[0](book, book["chapters"][1], 1, DRAFT, [], {}))
    assert bool(shown.added) is asks and len(seen) == (3 if asks else 0)
    if asks:
        assert "- 他舍不得那盏灯。" in seen[2][1]["content"] and "这一章里沈三做了一个要紧的选择" in seen[2][0]["content"]


def test_the_book_goes_on_when_nobody_answers():
    async def completion(*_args, **_options):
        raise ValueError("nothing usable came back")

    book = _book()
    assert asyncio.run(_steps(completion)[0](book, book["chapters"][1], 1, DRAFT, [], {})) == Weighed(DRAFT)


def test_the_editor_who_strikes_out_what_explains_leaves_the_line_alone():
    draft = DRAFT.replace("他解下钥匙", f"{LINE}。他解下钥匙") + "\n\n" + "风从窗缝里进来，灯芯又短了一截。" * 20
    book, cut = _book(), {"from": "P4-S1", "to": "P4-S2", "why": "替读者说破", "text": ""}

    async def completion(_settings, messages, *, schema=None, validate=None, **_options):
        if schema is CUTS_SCHEMA:
            validate({"cuts": [cut]})
        if schema is not CHOICE_SCHEMA:
            return {}, []
        first, _, second = messages[-1]["content"].split(" 处】\nA：\n")[1].partition("\n\nB：\n")
        return {"places": [{"n": 1, "lost": "没有", "seam": "通", "better": "B" if LINE in first and LINE not in second else "A"}]}, []

    tighten = _steps(completion)[1]
    assert LINE not in asyncio.run(tighten(book, book["chapters"][1], draft, 100, {})).draft
    book["chapters"][1]["plan"]["weighed"] = f"{LINE}。"
    assert LINE in asyncio.run(tighten(book, book["chapters"][1], draft, 100, {})).draft
