"""What somebody has not been told yet he does not say, twenty chapters later as little as on the first morning."""
from __future__ import annotations

import asyncio
from copy import deepcopy

from app.api import container
from app.planning.learned import AT_ONCE, KNOWS, LEARNED_SYSTEM, NOT_YET, look_up
from app.planning.standoff import settle_rounds
from app.storage.schema.project import default_project, ensure_project_defaults
from app.story.authority_text import brief_card, character_card
from app.story.epistemics import NOT_YET_KNOWN, gives_away, lines_about, not_yet_known, render_epistemic_context
from app.story.series import build_sequel
from tests.test_confided import PLAN, SPOKEN, TOLD, _project as _telling, _settled
from tests.test_round3_runtime_director import store  # noqa: F401
from tests.test_settled_before_writing import ELSEWHERE, FILLER, TALK, _three_chapters
from tests.test_standoff import MOVES, SETTLED, _answering, _plan, _project as _quarrel, _with

PUSHED = "原来的宋九是被人推下楼的：后来才听人说起"
DEBT = "他欠着四十贯：翻见欠条"
WHERE = "另外半块牌在谁手里：后面才查出来"


def _book(chapters: int = 6) -> dict:
    return ensure_project_defaults({
        "title": "旧牌", "settings": {"target_words": 3000},
        "characters": [
            {
                "name": "孟川", "aliases": ["宋九"], "importance": "main", "description": "原来的宋九是被人推下楼的，他顶着这个名字。",
                "knowledge_baseline": "只记得自己原来的事", "learns_later": [PUSHED, DEBT, WHERE],
                "knowledge_ledger": [
                    {"text": "差役说他欠着赌坊四十贯", "chapter_number": 2, "certainty": "confirmed"},
                    {"text": "邬书手说，楼上跌一回，回来就成老爷了", "chapter_number": 1, "certainty": "confirmed"},
                ],
            },
            {"name": "钟四娘", "learns_later": ["缺了三页：后来宋九告诉她"]},
        ],
        "memory": {"facts": [{"id": "f", "text": "孟川衣里藏着半块旧牌", "valid_from_chapter": 4, "tags": ["孟川"]}]},
        "chapters": [{"id": str(number), "title": f"第{number}章", "content": "正文"} for number in range(1, chapters + 1)],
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


def _said(user: str, words: str) -> int:
    """The number that stands before the line with these words."""
    return next(int(line[1:].split("]")[0]) for line in user.splitlines() if line.startswith("[") and words in line)


def _answers(line: int) -> list[dict]:
    return [
        {"n": 1, "line": 0, "verdict": NOT_YET}, {"n": 2, "line": line, "verdict": KNOWS}, {"n": 3, "line": 0, "verdict": NOT_YET},
    ]


def test_what_he_has_learned_is_kept_with_its_chapter_and_the_rest_is_said():
    book = _book()
    lines = [text for _number, text in lines_about(book, 5, "孟川")]
    assert lines == ["只记得自己原来的事", "邬书手说，楼上跌一回，回来就成老爷了", "差役说他欠着赌坊四十贯", "孟川衣里藏着半块旧牌"]
    debt = lines.index("差役说他欠着赌坊四十贯") + 1
    known, notes, asked = _looked(book, 5, _answers(debt))
    lead, woman = known["characters"]
    assert lead["learned"] == [{"text": DEBT, "chapter_number": 2}] and lead["learned_upto"] == 5
    assert asked[0]["system"] == LEARNED_SYSTEM and "【孟川，也叫宋九】" in asked[0]["user"] and "think" not in asked[0]
    assert _said(asked[0]["user"], "四十贯") == debt and f"[{debt}] 第2章：" in asked[0]["user"] and "1. 原来的宋九是被人推下楼的（后来才听人说起）" in asked[0]["user"]
    assert "钟四娘" not in asked[0]["user"] and not_yet_known(woman, 6) == woman["learns_later"], "the book has said nothing of her yet"
    assert notes == ["对着前面写好的正文查过，孟川到第 6 章还不知道：原来的宋九是被人推下楼的；另外半块牌在谁手里"]
    assert not_yet_known(lead, 6) == [PUSHED, WHERE] and not_yet_known(lead, 2) == [PUSHED, DEBT, WHERE], "a chapter written again does not know its own end"
    assert not_yet_known(lead, 8) == [], "nobody has looked at chapters 6 and 7"
    assert not_yet_known(book["characters"][0], 6) == [] and not_yet_known(book["characters"][0], 1) == [PUSHED, DEBT, WHERE]


def test_only_what_is_open_is_asked_again_and_only_when_something_was_said_of_him():
    book, _notes, _asked = _looked(_book(8), 5, _answers(3))
    later, _notes, asked = _looked(book, 6)
    assert asked == [] and later["characters"][0]["learned_upto"] == 6, "chapter 6 has nothing of him"
    book["memory"]["facts"].append({"id": "g", "text": "崔守拙对孟川说：那夜他是叫人推下去的", "valid_from_chapter": 7, "tags": ["孟川"]})
    line = [text for _number, text in lines_about(book, 7, "孟川")].index("崔守拙对孟川说：那夜他是叫人推下去的") + 1
    later, notes, asked = _looked(book, 7, [{"n": 1, "line": line, "verdict": KNOWS}, {"n": 2, "line": 0, "verdict": NOT_YET}])
    assert "欠着四十贯（" not in asked[0]["user"] and "2. 另外半块牌在谁手里" in asked[0]["user"]
    assert not_yet_known(later["characters"][0], 8) == [WHERE] and notes == ["对着前面写好的正文查过，孟川到第 8 章还不知道：另外半块牌在谁手里"]
    assert _looked(later, 7)[2] == [], "looked up already"


def test_what_nobody_could_tell_is_not_said_of_him():
    missing = _looked(_book(), 5, None)[0]["characters"][0]
    assert "learned" not in missing or not missing["learned"]
    assert not_yet_known(missing, 6) == [] and not missing.get("learned_upto"), "and it is asked again before the next chapter"
    half, _notes, asked = _looked(_book(), 5, [_answers(3)[0]], [_answers(3)[0]])
    assert "第 2 件没有答；第 3 件没有答" in asked[0]["faults"][0] and not_yet_known(half["characters"][0], 6) == []
    # He says twice that the man knows it, and cannot say from where.
    loose, _notes, asked = _looked(_book(), 5, _answers(99), _answers(99))
    assert "第 2 件写了“已经知道”，line 不是孟川名下的一行" in asked[0]["faults"][0]
    assert not_yet_known(loose["characters"][0], 6) == [PUSHED, WHERE]


def test_the_first_chapter_needs_no_question_and_a_big_cast_takes_several():
    assert _looked(_book(), 0)[2] == []
    book = _book()
    for number in range(4):
        name = f"塘丁{'甲乙丙丁'[number]}"
        book["characters"].append({"name": name, "active": True, "learns_later": [f"第{part}件事：听说" for part in range(6)]})
        book["memory"]["facts"].append({"id": name, "text": f"{name}在门口站着", "valid_from_chapter": 3, "tags": [name]})
    asked = _looked(book, 5)[2]
    assert [call["user"].count("这几件事：") for call in asked] == [3, 2] and AT_ONCE == 16


def test_everybody_who_reads_his_card_is_told():
    lead = _looked(_book(), 5, _answers(3))[0]["characters"][0]
    said = f"{NOT_YET_KNOWN}：{PUSHED}；{WHERE}"
    for card in (character_card(lead, 6), brief_card(lead, 6)):
        assert card.splitlines()[card.splitlines().index(said) - 1].startswith("设定（不可改写）：原来的宋九是被人推下楼的")
    assert NOT_YET_KNOWN not in character_card(lead, 1), "the first morning has its own list"
    book = {**_book(), "characters": [lead]}
    assert said in render_epistemic_context(book, 5, active_character_names={"孟川"})
    assert DEBT in render_epistemic_context(book, 1, active_character_names={"孟川"}), "in the second chapter he had yet to hear of it"


def test_a_question_may_be_asked_and_an_answer_may_not_be_given():
    unknown = [PUSHED, WHERE]
    assert gives_away("原来那个宋九叫人从楼上推下去了", [PUSHED]) == "", "said in other words it is for the model to see"
    assert gives_away("原来的宋九是被人推下楼的，两指也断了", unknown) == "原来的宋九是被人推下楼的"
    for fine in ("只知宋九从楼上跌下来，别的不知道", "原来的宋九是不是被人推下楼的，他也不清楚", "另外半块牌得去找", "这半块牌给你看"):
        assert gives_away(fine, unknown) == "", fine


def _knowing(project: dict) -> dict:
    project["characters"][0].update(learns_later=["原来的宋九是被人推下望楼的：后来才听人说起"], learned=[], learned_upto=0)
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


def test_a_sequel_begins_with_what_he_had_learned():
    book, _notes, _asked = _looked(_book(5), 5, _answers(3))
    lead = build_sequel(book, "旧牌·续", default_project("续", "旧牌·续", "now"))["characters"][0]
    assert lead["learns_later"] == [PUSHED, WHERE] and lead["learned"] == [] and lead["learned_upto"] == 0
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
