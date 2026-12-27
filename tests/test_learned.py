"""What somebody has not been told yet he does not say, twenty chapters later as little as on the first morning."""
from __future__ import annotations

import asyncio
from copy import deepcopy

from app.api import container
from app.planning.learned import AT_ONCE, KNOWS, LEARNED_SYSTEM, NOT_YET, READINGS, look_up
from app.planning.standoff import settle_rounds
from app.storage.schema.project import default_project, ensure_project_defaults
from app.story.authority_text import brief_card, character_card
from app.story.epistemics import NOT_YET_KNOWN, gives_away, kept_past, lines_about, not_yet_known, render_epistemic_context
from app.story.series import build_sequel
from tests.test_confided import PLAN, SPOKEN, TOLD, _project as _telling, _settled
from tests.test_round3_runtime_director import store  # noqa: F401
from tests.test_settled_before_writing import ELSEWHERE, FILLER, TALK, _three_chapters
from tests.test_standoff import MOVES, SETTLED, _answering, _plan, _project as _quarrel, _with

PUSHED = "原来的宋九是被人推下楼的：后来才听人说起"
DEBT = "他欠着四十贯：翻见欠条"
WHERE = "另外半块牌在谁手里：后面才查出来"
PAGES = "缺了三页：后来宋九告诉她"
CLOUD = {"base_url": "https://model.example/v1"}


def _answers_of_the_book(**chapters: int) -> dict:
    told = {"who": 8, "where": 7, "pages": 3} | chapters
    return {"master": {"mystery_answers": [
        {"question": "是谁把宋九推下楼的？", "truth": "通判约他上楼，趁他不备推了下去。", "reveal_chapter": told["who"]},
        {"question": "另外半块牌在谁手里？", "truth": "在通判袖里。", "reveal_chapter": told["where"]},
        {"question": "缺了三页，写的是什么？", "truth": "收尸的人数。", "reveal_chapter": told["pages"]},
    ]}}


def _book(chapters: int = 8, **more) -> dict:
    return ensure_project_defaults({
        "title": "旧牌", "settings": {"target_words": 3000}, "planning": _answers_of_the_book(),
        "characters": [
            {
                "name": "孟川", "aliases": ["宋九"], "importance": "main", "description": "原来的宋九是被人推下楼的，他顶着这个名字。",
                "knowledge_baseline": "只记得自己原来的事", "learns_later": [PUSHED, DEBT, WHERE],
                "knowledge_ledger": [
                    {"text": "差役说他欠着赌坊四十贯", "chapter_number": 2, "certainty": "confirmed"},
                    {"text": "邬书手说，楼上跌一回，回来就成老爷了", "chapter_number": 1, "certainty": "confirmed"},
                ],
            },
            {"name": "钟四娘", "learns_later": [PAGES]},
        ],
        "memory": {"facts": [{"id": "f", "text": "孟川衣里藏着半块旧牌", "valid_from_chapter": 4, "tags": ["孟川"]}]},
        "chapters": [{"id": str(number), "title": f"第{number}章", "content": "正文"} for number in range(1, chapters + 1)],
        **more,
    })


def _looked(project: dict, index: int, *answers: list[dict] | None) -> tuple[dict, list[str], list[dict]]:
    """The book after the question, answered with these; ``None`` where the answer does not come."""
    asked, left = [], list(answers)

    async def completion(_settings, messages, *, validate=None, **options):
        asked.append({"system": messages[0]["content"], "user": messages[1]["content"], **options})
        while left:
            answer = left.pop(0)
            if answer is None:
                break
            try:
                validate({"items": answer})
            except ValueError as exc:
                asked[-1].setdefault("faults", []).append(str(exc))
                continue
            return {"items": answer}, []
        raise RuntimeError("nobody answers")

    cast, notes = asyncio.run(look_up(project, index, completion))
    return {**project, "characters": cast}, notes, asked


def _place(project: dict, index: int, words: str) -> int:
    """The number that stands before the line with these words."""
    return next(number for number, (_chapter, text) in enumerate(lines_about(project, index, "孟川"), start=1) if words in text)


def _verdicts(*lines: int) -> list[dict]:
    return [{"n": number, "line": line, "verdict": KNOWS if line else NOT_YET} for number, line in enumerate(lines, start=1)]


def test_what_the_book_keeps_back_nobody_knows_before_its_chapter():
    book = _book()
    known, notes, asked = _looked(book, 5, _verdicts(0, 0))
    lead, woman = known["characters"]
    assert lead["kept_from"] == [{"text": PUSHED, "until": 8}, {"text": WHERE, "until": 7}] and lead["learned_upto"] == 5
    assert asked[0]["system"] == LEARNED_SYSTEM and "【孟川，也叫宋九】" in asked[0]["user"] and "think" not in asked[0]
    assert "1. 原来的宋九是被人推下楼的（后来才听人说起）\n2. 另外半块牌在谁手里" in asked[0]["user"] and "[3] 第2章：差役说他欠着赌坊四十贯" in asked[0]["user"]
    assert "他欠着四十贯" not in asked[0]["user"], "a debt is no answer the book keeps for a chapter: nothing is asked of it, nor said"
    assert notes == ["对着前面写好的正文查过，孟川到第 6 章还不知道：原来的宋九是被人推下楼的；另外半块牌在谁手里"]
    assert not_yet_known(lead, 6) == [PUSHED, WHERE] and not_yet_known(lead, 2) == [PUSHED, WHERE]
    assert "钟四娘" not in asked[0]["user"] and not_yet_known(woman, 6) == [] and not_yet_known(woman, 3) == [PAGES], "chapter 3 has told of the pages"
    assert not_yet_known(lead, 8) == [], "nobody has looked at chapters 6 and 7"
    assert not_yet_known(book["characters"][0], 6) == [] and not_yet_known(book["characters"][0], 1) == [PUSHED, DEBT, WHERE]
    late = _looked(_book(planning=_answers_of_the_book(who=4, where=5)), 5)
    assert late[2] == [] and not_yet_known(late[0]["characters"][0], 6) == [] and late[1] == [], "both have been told"


def test_whoever_was_told_before_his_time_is_not_asked_again():
    book, _notes, _asked = _looked(_book(), 5, _verdicts(0, 0))
    later, _notes, asked = _looked(book, 6)
    assert asked == [] and later["characters"][0]["learned_upto"] == 6, "chapter 6 has nothing of him"
    book["memory"]["facts"].append({"id": "g", "text": "崔守拙对孟川说：那夜他是叫人推下去的", "valid_from_chapter": 6, "tags": ["孟川"]})
    later, notes, asked = _looked(book, 6, _verdicts(_place(book, 6, "叫人推下去的"), 0))
    lead = later["characters"][0]
    assert lead["kept_from"] == [{"text": PUSHED, "until": 6}, {"text": WHERE, "until": 7}] and not_yet_known(lead, 7) == [WHERE]
    assert not_yet_known(lead, 6) == [PUSHED, WHERE], "a chapter written again does not know its own end"
    assert notes == ["对着前面写好的正文查过，孟川到第 7 章还不知道：另外半块牌在谁手里"]
    later["memory"]["facts"].append({"id": "h", "text": "孟川在楼口站了一夜", "valid_from_chapter": 7, "tags": ["孟川"]})
    assert _looked(later, 7)[2] == [], "who pushed him he has heard, and where the other half is stood in chapter 7"


def test_two_of_three_have_to_find_it():
    book = _book(settings=CLOUD)
    line = _place(book, 5, "楼上跌一回")
    once, _notes, asked = _looked(book, 5, _verdicts(line, 0), _verdicts(0, 0), _verdicts(0, 0))
    assert len(asked) == READINGS == 3 and not_yet_known(once["characters"][0], 6) == [PUSHED, WHERE]
    twice = _looked(book, 5, _verdicts(line, 0), _verdicts(0, 0), _verdicts(line, 0))[0]["characters"][0]
    assert not_yet_known(twice, 6) == [WHERE] and twice["kept_from"][0]["until"] == 1
    # Of two answers that came one is enough: that he does not know it is the costlier thing to say of him wrongly.
    split = _looked(book, 5, _verdicts(line, 0), _verdicts(0, 0), None)[0]["characters"][0]
    assert not_yet_known(split, 6) == [WHERE]


def test_what_nobody_could_tell_is_not_said_of_him():
    missing = _looked(_book(), 5, None)[0]["characters"][0]
    assert not_yet_known(missing, 6) == [] and not missing.get("learned_upto"), "and it is asked again before the next chapter"
    half, _notes, asked = _looked(_book(), 5, _verdicts(0), _verdicts(0))
    assert "第 2 件没有答" in asked[0]["faults"][0] and not_yet_known(half["characters"][0], 6) == []
    # The model says twice that he knows it, and cannot say from where.
    loose, _notes, asked = _looked(_book(), 5, _verdicts(99, 0), _verdicts(99, 0))
    assert "第 1 件写了“已经知道”，line 不是孟川名下的一行" in asked[0]["faults"][0]
    assert not_yet_known(loose["characters"][0], 6) == [WHERE]


def test_a_book_that_keeps_nothing_back_says_nothing_of_anybody():
    assert _looked(_book(), 0)[2] == [], "the first chapter needs no question"
    for book in (_book(planning={}), _book(planning=_answers_of_the_book(who=2, where=2))):
        read, notes, asked = _looked(book, 5)
        assert asked == notes == [] and not_yet_known(read["characters"][0], 6) == [] and read["characters"][0]["learned_upto"] == 5


def test_a_big_cast_takes_several_calls():
    book = _book()
    for number in range(4):
        name, things = f"塘丁{'甲乙丙丁'[number]}", [f"{part}号门是谁开的" for part in "一二三四五六"]
        book["characters"].append({"name": name, "active": True, "learns_later": [f"{thing}：听说" for thing in things]})
        book["memory"]["facts"].append({"id": name, "text": f"{name}在门口站着", "valid_from_chapter": 3, "tags": [name]})
    book["planning"]["master"]["mystery_answers"] += [{"question": f"{part}号门是谁开的？", "truth": "巡丁开的。", "reveal_chapter": 8} for part in "一二三四五六"]
    asked = _looked(book, 5)[2]
    assert [call["user"].count("这几件事：") for call in asked] == [3, 2] and AT_ONCE == 16


def test_everybody_who_reads_his_card_is_told():
    lead = _looked(_book(), 5, _verdicts(0, 0))[0]["characters"][0]
    said = f"{NOT_YET_KNOWN}：{PUSHED}；{WHERE}"
    for card in (character_card(lead, 6), brief_card(lead, 6)):
        assert card.splitlines()[card.splitlines().index(said) - 1].startswith("设定（不可改写）：原来的宋九是被人推下楼的")
    assert NOT_YET_KNOWN not in character_card(lead, 1), "the first morning has its own list"
    book = {**_book(), "characters": [lead]}
    assert said in render_epistemic_context(book, 5, active_character_names={"孟川"})
    assert DEBT in render_epistemic_context(book, 0, active_character_names={"孟川"}), "on the first morning he had yet to hear of everything"


def test_a_question_may_be_asked_and_an_answer_may_not_be_given():
    unknown = [PUSHED, WHERE]
    assert gives_away("原来那个宋九叫人从楼上推下去了", [PUSHED]) == "", "said in other words it is for the model to see"
    assert gives_away("原来的宋九是被人推下楼的，两指也断了", unknown) == "原来的宋九是被人推下楼的"
    for fine in ("只知宋九从楼上跌下来，别的不知道", "原来的宋九是不是被人推下楼的，他也不清楚", "另外半块牌得去找", "这半块牌给你看"):
        assert gives_away(fine, unknown) == "", fine


def _knowing(project: dict) -> dict:
    project["characters"][0].update(learns_later=["原来的宋九是被人推下望楼的：后来才听人说起"], learned_upto=0)
    return project


def test_the_answer_he_cannot_have_goes_back_and_then_he_says_so():
    wrong = TOLD | {"answer": "原来的宋九是被人推下望楼的，两指也断了"}
    right = TOLD | {"answer": "只听人说他从楼上跌下来，别的不知道"}
    rows, asked = _settled({"scenes": [SPOKEN], "told": [wrong]}, {"scenes": [SPOKEN], "told": [right]}, project=_knowing(_telling()))
    assert "孟川说出了他自己还不知道的事（原来的宋九是被人推下望楼的）" in asked[0]["faults"][0] and rows[0]["answer"] == right["answer"]
    twice = {"scenes": [SPOKEN], "told": [wrong]}
    assert _settled(twice, twice, project=_knowing(_telling()))[0][0]["answer"] == "孟川照实说，这个他也不知道，没有人告诉过他"
    assert _settled(twice, project=_telling())[0][0]["answer"] == wrong["answer"], "whom nothing is kept from may say it"
    assert PLAN["scenes"], "the plan of the other tests is left alone"


def test_no_move_of_a_quarrel_gives_it_away():
    slipped = {**deepcopy(SETTLED), **_with(2, does="说原来的宋九是被人推下望楼的，牌从他身上来")}
    completion, asked = _answering({"scenes": [slipped]}, {"scenes": [SETTLED]})
    plan = asyncio.run(settle_rounds(_knowing(_quarrel(plan=_plan())), 0, _plan(), completion))
    assert "孟川说出了他自己还不知道的事（原来的宋九是被人推下望楼的）" in asked[0]["fault"]
    assert plan["rounds"][0]["moves"][1]["does"] == MOVES[1]["does"]


def test_the_chapter_that_opens_it_may_speak_of_it():
    """He is told in the twenty-sixth: what he says of it there afterwards is no slip."""
    project = _knowing(_quarrel(plan=_plan()))
    lead = project["characters"][0]
    assert kept_past(lead, 1) == not_yet_known(lead, 1) == lead["learns_later"], "nobody has said when"
    lead["kept_from"] = [{"text": lead["learns_later"][0], "until": 2}]
    assert kept_past(lead, 1) == lead["learns_later"]
    lead["kept_from"][0]["until"] = 1
    assert kept_past(lead, 1) == [] and not_yet_known(lead, 1) == lead["learns_later"], "when it begins he does not know"
    told = {**deepcopy(SETTLED), **_with(2, does="说原来的宋九是被人推下望楼的，牌从他身上来")}
    completion, asked = _answering({"scenes": [told]})
    plan = asyncio.run(settle_rounds(project, 0, _plan(), completion))
    assert not asked[0].get("fault") and "推下望楼" in plan["rounds"][0]["moves"][1]["does"]


def test_a_sequel_begins_with_what_he_had_learned():
    two_books = _answers_of_the_book() | {"volumes": [{"id": "v", "chapter_start": 1, "chapter_end": 9}]}
    book, _notes, _asked = _looked(_book(5, planning=two_books), 5, _verdicts(0, 0))
    lead = build_sequel(book, "旧牌·续", default_project("续", "旧牌·续", "now"))["characters"][0]
    assert lead["learns_later"] == [PUSHED, WHERE] and lead["kept_from"] == [] and lead["learned_upto"] == 0
    unread = build_sequel(_book(5), "旧牌·续", default_project("续", "旧牌·续", "now"))["characters"][0]
    assert unread["learns_later"] == [], "what nobody has looked up is not held against him in another book"


def test_the_director_looks_it_up_before_every_chapter(monkeypatch, store):  # noqa: F811
    seen = []

    async def learned(project, index):
        seen.append(index)
        cast = deepcopy(project["characters"])
        cast[0]["learned_upto"] = index
        return cast, [f"查到第 {index} 章"]

    monkeypatch.setattr(container, "director_learned", learned)
    created = store.create
    monkeypatch.setattr(store, "create", lambda title: created(title) | {"characters": [{"name": "孟川", "importance": "main"}]})
    task, _prompts, _texts = _three_chapters(
        monkeypatch, store, lambda prompt: ELSEWHERE if "现在只写第 2/2 场" in prompt else f"{TALK}{FILLER}",
    )
    assert seen == [1, 2], "nothing can have been learned before the first"
    assert store.get(task["project_id"])["characters"][0]["learned_upto"] == 2
    assert [event["message"] for event in task["events"] if event["message"].startswith("查到")] == ["查到第 1 章", "查到第 2 章"]
