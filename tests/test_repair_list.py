"""What stands on a chapter's repair list is done, looked at, and only then ticked off."""
from __future__ import annotations

import asyncio
import re

import pytest
from fastapi.testclient import TestClient

from app.api import container
from app.director import refinement
from app.director.context import DirectorContext
from app.llm.completion import ModelOutputTruncatedError
from app.main import app
from app.review.chapter_edits import ChapterEdit
from app.review.editorial_workflow import READER, enqueue_repair, lock_chapter, rebuild_repair_queue
from app.review.next_chapter import CATEGORY
from app.review.repair_list import (
    AFTERWARDS,
    ASKED_SYSTEM,
    CHECK_SYSTEM,
    CLASH_SYSTEM,
    FITS_SYSTEM,
    GONE,
    NOT_HERE,
    THIS_TIME,
    UNCHECKED,
    asked_for,
    carry_out,
    kept_until_the_end,
    tick_off,
    worth_another_try,
)
from app.review.side_by_side import SIDES_SYSTEM, said_twice
from app.review.tightening import Tighter
from app.review.volume_review import enqueue_review_tasks
from app.review.weighing import Weighed
from app.storage.project_store import ProjectStore
from app.story.chapter_contract import render_contract

LINES = [
    "他把灯挂上桅杆，潮还在涨。",
    "“我记得台上不止一个人。”他说。",
    "老人低头擦鼓槌，没有应。",
    *(f"第{number}级台阶上有水，他扶着墙慢慢往下走。" for number in range(8)),
    "他数完台阶，又把灯绳理了一遍。",
]
TEXT = "\n\n".join(LINES)
ASKS = {"id": "r1", "source": "整卷回顾", "category": "整卷回顾·人物一致性", "severity": "high",
        "message": "把“我记得台上不止一个人”改掉，他醒来以后什么都不记得", "suggestion": ""}
CUTS = {"id": "r2", "source": "整卷回顾", "category": "整卷回顾·重复", "severity": "low", "message": "删去结尾又理灯绳的一句", "suggestion": ""}


def _edit(number: int, place: str, text: str) -> dict:
    return {"n": [number], "from": place, "to": place, "text": text}


class Answers:
    """Plays the readers: ``edits``, ``checks``, ``fits``, ``judged`` and ``sides`` are what they answer, one for each time they are asked."""

    def __init__(self, edits: list, checks: list, fits: list = (), judged: list = (), sides: list = ()) -> None:
        self.edits, self.checks, self.asked, self.shown = list(edits), list(checks), [], []
        self.fits, self.judged, self.read, self.weighed = list(fits), list(judged), [], []
        self.sides, self.laid = list(sides), []

    async def __call__(self, _settings, messages, *, validate=None, **_options):
        system, user = (message["content"] for message in messages)
        if system == ASKED_SYSTEM:
            self.asked.append(user)
            answers = self.edits.pop(0)
        elif system == CHECK_SYSTEM:
            self.shown.append(user)
            answers = self.checks.pop(0)
        elif system == FITS_SYSTEM and self.fits:
            self.read.append(user)
            answers = self.fits.pop(0)
        elif system == CLASH_SYSTEM:
            self.weighed.append(user)
            answers = self.judged.pop(0)
        elif system == SIDES_SYSTEM and self.sides:
            self.laid.append(user)
            answers = self.sides.pop(0)
        else:
            return {"threads": [], "issues": []}, []
        if isinstance(answers, Exception):
            raise answers
        problem = ""
        for answer in answers if isinstance(answers, list) else [answers]:
            try:
                validate(answer)
                return answer, []
            except ValueError as exc:
                problem = str(exc)
        raise ModelOutputTruncatedError(problem)


def _checked(*rows: tuple) -> dict:
    return {"checked": [{"n": number, "verdict": verdict, "now": now, "why": why} for number, verdict, now, why in rows]}


def _fit(number: int, around: str = "通", again: str = "没有", agree: str = "合", what: str = "") -> dict:
    return {"n": number, "around": around, "again": again, "agree": agree, "what": what}


def _carry(
    edits: list, checks: list, items: list[dict] | None = None, fits: list = (), judged: list = (), naming: str = "", sides: list = (), number: int = 0,
):
    readers = Answers(edits, checks, fits, judged, sides)
    done = asyncio.run(carry_out(
        "灯", TEXT, items or [ASKS], settings={}, completion=readers, contract="他要问出台上还有谁", naming=naming, number=number,
    ))
    return done, readers


ASKED = "“那晚台上还有谁？”他说。"


def test_what_is_asked_for_is_done_and_looked_at():
    done, readers = _carry(
        [{"edits": [_edit(1, "P2-S1", ASKED), _edit(2, "P12-S1", "")]}],
        [_checked((1, "做到了", "那晚台上还有谁", ""), (2, "做到了", GONE, ""))], [ASKS, CUTS],
    )
    assert ASKED in done.draft and "理了一遍" not in done.draft and "第7级" in done.draft
    assert [item["id"] for item in done.done] == ["r1", "r2"] and not done.left
    assert "P2-S1" in readers.asked[0].split("【正文")[0], "the sentence it quotes is pointed at"
    assert "他要问出台上还有谁" in readers.asked[0]
    assert LINES[1] in readers.shown[0] and ASKED in readers.shown[0] and "（整个删掉了）" in readers.shown[0]


def test_what_is_not_what_was_asked_for_is_taken_back_and_tried_once_more():
    wrong, right = "“我记得台上还有旁人。”他说。", ASKED
    done, readers = _carry(
        [{"edits": [_edit(1, "P2-S1", wrong)]}, {"edits": [_edit(1, "P2-S1", right)]}],
        [_checked((1, "没做到", "我记得台上还有旁人", "他还是说自己记得")), _checked((1, "做到了", "那晚台上还有谁", ""))],
    )
    assert right in done.draft and done.done and not done.left
    assert wrong not in readers.asked[1] and "正文还是原来的：他还是说自己记得" in readers.asked[1]


def test_after_the_second_time_it_stays_on_the_list_with_the_reason():
    wrong = "“我记得台上还有旁人。”他说。"
    done, _readers = _carry([{"edits": [_edit(1, "P2-S1", wrong)]}] * 2, [_checked((1, "没做到", "我记得台上还有旁人", "他还是说自己记得"))] * 2)
    assert done.draft == TEXT and not done.done and done.left[0]["why"] == "他还是说自己记得"


def test_half_of_it_is_no_better_than_nothing():
    """Two passages were to change places; the first was cut, the second never came, and the text kept the hole."""
    half = "“我记不清台上有几个人。”他说。"
    done, readers = _carry(
        [{"edits": [_edit(1, "P2-S1", half), _edit(2, "P12-S1", "")]}, {"edits": [], "left": [{"n": 1, "why": "要挪动整段，得由作者来改"}]}],
        [_checked((1, "做了一半", "我记不清", "还说得像记得一点"), (2, "做到了", GONE, ""))], [ASKS, CUTS],
    )
    assert half not in done.draft and LINES[1] in done.draft and "理了一遍" not in done.draft, "what was done of the others stays"
    assert LINES[1] in readers.asked[1] and "还说得像记得一点" in readers.asked[1]
    assert [item["why"] for item in done.left] == ["要挪动整段，得由作者来改"] and [item["id"] for item in done.done] == ["r2"]


def test_the_reader_is_told_who_is_who_and_which_words_still_stand():
    """一共报了三回 was right where it was said first, and the entry was called undone because it still stood there."""
    asks = {**ASKS, "message": "“我记得台上不止一个人”改掉；“他数完台阶，又把灯绳理了一遍”留着；第三章的“灯是红的”不用管；改成“那晚台上还有谁”"}
    _done, readers = _carry(
        [{"edits": [_edit(1, "P2-S1", ASKED)]}], [_checked((1, "做到了", "那晚台上还有谁", ""))], [asks], [{"places": [_fit(1)]}],
        naming="孟川和宋九是同一个人。",
    )
    assert readers.shown[0].startswith("孟川和宋九是同一个人。") and readers.read[0].startswith("孟川和宋九是同一个人。")
    facts = readers.shown[0].partition("引的话：")[2]
    assert "“我记得台上不止一个人”已经没有了" in facts and "理了一遍”还在" in facts
    assert "“那晚台上还有谁”现在写上了" in facts and "“灯是红的”" not in facts, "four characters are no quotation"


LAMP = {**CUTS, "id": "r3", "message": "开头点灯的一句压短，只留涨潮"}


def test_what_does_not_fit_the_rest_is_tried_again_and_then_taken_back():
    """The old man was made to come down the stairs, and two lines on he came down them once more."""
    cut, reason = "潮还在涨。", "灯没有挂上去，结尾又理灯绳"
    for second, kept in (([_checked((1, "做到了", "潮还在涨", ""))], True), ([_checked((1, "做到了", "潮还在涨", ""))], False)):
        wrong = {"places": [_fit(1, again="他数完台阶，又把灯绳理了一遍", agree="不合", what=reason)]}
        done, readers = _carry(
            [{"edits": [_edit(1, "P1-S1", cut)]}, {"edits": [_edit(1, "P1-S1", "灯挂上了，潮还在涨。")]}],
            [_checked((1, "做到了", "潮还在涨", "")), *second], [LAMP], [wrong, {"places": [_fit(1)]} if kept else wrong],
            [{"checked": [{"n": 1, "verdict": "打架"}]}] * 2,
        )
        assert "后一句：" + LINES[1] in readers.read[0] and "前一句：（这是开头）" in readers.read[0] and cut in readers.read[0]
        assert "后面还提到：“把灯" not in readers.read[0] and LINES[11] in readers.weighed[0] and reason in readers.weighed[0]
        assert LINES[0] in readers.asked[1] and reason in readers.asked[1], "the second time it starts from what was there"
        assert (done.draft.startswith("灯挂上了，潮还在涨。"), bool(done.done), bool(done.left)) == (kept, kept, not kept)
        assert kept or done.draft == TEXT and reason in done.left[0]["why"]


def test_a_doubt_nobody_shares_changes_nothing():
    done, readers = _carry(
        [{"edits": [_edit(1, "P2-S1", ASKED)]}], [_checked((1, "做到了", "那晚台上还有谁", ""))], None,
        [{"places": [_fit(1, around="不通", what="老人没有应，像是没人问他")]}], [{"checked": [{"n": 1, "verdict": "不打架"}]}],
    )
    assert ASKED in done.draft and done.done and len(readers.asked) == 1 and "他说和它打架的" not in readers.weighed[0]


def test_whoever_holds_the_places_against_each_other_has_to_point_at_another_one():
    answers = [
        {"places": [_fit(1, again="他在台上看见两个人", agree="不合", what="前后对不上")]},
        {"places": [_fit(1, again="那晚台上还有谁", agree="不合", what="前后对不上")]},
    ]
    done, readers = _carry([{"edits": [_edit(1, "P2-S1", ASKED)]}], [_checked((1, "做到了", "那晚台上还有谁", ""))], None, [answers[:1]])
    assert done.done and not readers.weighed, "words that are nowhere in the chapter are no reason"
    done, readers = _carry(
        [{"edits": [_edit(1, "P2-S1", ASKED)]}], [_checked((1, "做到了", "那晚台上还有谁", ""))], None, [answers],
        [{"checked": [{"n": 1, "verdict": "不打架"}]}],
    )
    assert done.done and len(readers.read) == 1


def test_words_a_later_line_comes_back_to_are_pointed_out():
    drops = {**CUTS, "id": "r4", "message": "“老人低头擦鼓槌”一句删掉"}
    longer = TEXT.replace(LINES[11], "他想起老人低头擦鼓槌的样子，又把灯绳理了一遍。")
    readers = Answers([{"edits": [_edit(1, "P3-S1", "")]}], [_checked((1, "做到了", GONE, ""))], [{"places": [_fit(1)]}])
    done = asyncio.run(carry_out("灯", longer, [drops], settings={}, completion=readers))
    assert "没有应" not in done.draft and "后面还提到：“老人低头擦鼓槌”，在“他想起老人低头擦鼓槌的样子" in readers.read[0]


def test_a_sentence_that_got_nothing_but_a_filler_is_left_alone():
    filler = "他数完台阶，仍又把灯绳照旧理了一遍。"
    done, _readers = _carry(
        [{"edits": [_edit(1, "P2-S1", ASKED), _edit(1, "P12-S1", filler)]}], [_checked((1, "做到了", "那晚台上还有谁", ""))],
    )
    assert ASKED in done.draft and LINES[11] in done.draft and filler not in done.draft


def test_nobody_is_believed_who_points_at_words_that_are_not_there():
    done, _readers = _carry(
        [{"edits": [_edit(1, "P2-S1", ASKED)]}], [[_checked((1, "做到了", "他摇头说不记得", ""))] * 2],
    )
    assert not done.done and done.left[0]["why"] == UNCHECKED and ASKED in done.draft


def test_what_grew_is_not_gone():
    longer = "他数完台阶，又把灯绳细细地理了一遍，从头理到尾。"
    done, _readers = _carry([{"edits": [_edit(1, "P12-S1", longer)]}], [[_checked((1, "做到了", GONE, ""))] * 2], [CUTS])
    assert not done.done and done.left


NOT_ONE = "把“那天夜里雨下得正紧”改掉，那一夜没有下雨"


@pytest.mark.parametrize(("why", "message", "off"), [
    (NOT_HERE, NOT_ONE, True), ("会改掉前一章读者读到的事", ASKS["message"], False),
    ("本章为第1章，按要求保留这组对白", "第1章保留，第2章、第9章改掉", True), ("这一章保留这句才讲得通", ASKS["message"], False),
    (NOT_HERE, "第1章保留“我记得台上不止一个人”，第2章删去", True),
])
def test_what_does_not_concern_the_chapter_leaves_the_list_and_what_may_not_be_changed_does_not(why, message, off):
    done, readers = _carry([{"edits": [], "left": [{"n": 1, "why": why}]}], [], [{**ASKS, "message": message}], number=1)
    assert done.draft == TEXT and bool(done.done) is off and bool(done.left) is not off
    assert len(readers.asked) == 1 and not readers.shown


def test_nothing_to_do_here_is_not_believed_while_the_words_it_quotes_stand_there():
    """Six pages were owed and the chapter said five; its editor had nothing to change, and the entry was ticked off."""
    refusal = {"edits": [], "left": [{"n": 1, "why": NOT_HERE}]}
    done, readers = _carry([refusal, {"edits": [_edit(1, "P2-S1", ASKED)]}], [_checked((1, "做到了", "那晚台上还有谁", ""))])
    assert [item["id"] for item in done.done] == ["r1"] and ASKED in done.draft
    assert f"上一次这一条没有动，说的是：{NOT_HERE}。可是它引的“我记得台上不止一个人”就在这一章里" in readers.asked[1]
    done, _readers = _carry([refusal, refusal], [])
    assert not done.done and done.left[0]["why"] == NOT_HERE, "it stays on the list, with what he said"


def test_what_the_author_asks_for_is_not_refused_once():
    """Two lines had lost their quotation marks; the editor answered that they had them."""
    mine = {**ASKS, "source": READER, "message": "他这一句的语气太满，收一收"}
    refusal = {"edits": [], "left": [{"n": 1, "why": "语气合他的脾气"}]}
    done, readers = _carry([refusal, {"edits": [_edit(1, "P2-S1", ASKED)]}], [_checked((1, "做到了", "那晚台上还有谁", ""))], [mine])
    assert done.done and "说的是：语气合他的脾气。提要求的人看过了，还是要改" in readers.asked[1]
    scenes = {"edits": [], "left": [{"n": 1, "why": "要挪动整段，得由作者来改"}]}
    done, readers = _carry([scenes], [], [mine])
    assert done.left and len(readers.asked) == 1, "a few sentences cannot do that, however often he is asked"


MORE = "“那晚台上还有谁？”他说。“我只见过一只红灯笼。”"


def test_what_nobody_asked_for_is_put_right_the_second_time():
    sides = {"gone": [{"n": 1, "now": "没有", "by": 1}, {"n": 2, "now": "没有", "by": 0}], "come": [{"n": 1, "by": 1}, {"n": 2, "by": 0}]}
    first = {"edits": [{"n": [1], "from": "P2-S1", "to": "P3-S1", "text": MORE}]}
    second = {"edits": [_edit(1, "P2-S2", LINES[2]), ]}
    done, readers = _carry([first, second], [_checked((1, "做到了", "那晚台上还有谁", "")), _checked((1, "做到了", "老人低头擦鼓槌", ""))], sides=[sides])
    laid = readers.laid[0]
    assert f"1. {ASKS['message']}" in laid and f"去1：{LINES[1]}\n去2：{LINES[2]}\n现在：\n添1：“那晚台上还有谁？”他说。" in laid
    again = readers.asked[1]
    assert f"原来的“{LINES[2]}”没有人要求删" in again and "“我只见过一只红灯笼。””没有人要求添" in again
    assert [item["id"] for item in done.done] == ["r1"] and not done.left, "the list hears nothing of it"
    assert LINES[2] in done.draft and "那晚台上还有谁" in done.draft


def test_the_first_try_stands_when_nothing_comes_of_the_second():
    sides = {"gone": [{"n": 1, "now": "添1", "by": 1}], "come": [{"n": 1, "by": 1}, {"n": 2, "by": 0}]}
    answers = [{"edits": [_edit(1, "P2-S1", MORE)]}, {"edits": [_edit(1, "P2-S1", "“台上还有谁？”他说，声音不大。")]}]
    done, readers = _carry(answers, [_checked((1, "做到了", "那晚台上还有谁", "")), _checked((1, "没做到", "", "还在"))], sides=[sides])
    assert "“我只见过一只红灯笼。””没有人要求添" in readers.asked[1]
    assert MORE in done.draft and [item["id"] for item in done.done] == ["r1"] and not done.left


def test_a_sentence_with_three_other_characters_was_changed_and_not_brought_in():
    """瘦高盐户退到石板边……闸官在点人 for 在数人头: called new, and taken out with all that had always stood there."""
    changed = "老人低着头擦鼓槌，没有应声。"
    edits = [{"edits": [{"n": [1], "from": "P2-S1", "to": "P3-S1", "text": f"{ASKED}{changed}"}]}]
    checks = [_checked((1, "做到了", "那晚台上还有谁", ""))]
    done, readers = _carry(edits, checks, sides=[{"gone": [{"n": 1, "now": "添1", "by": 1}], "come": [{"n": 1, "by": 1}]}])
    laid = readers.laid[0].partition("【第 1 处】")[2]
    assert f"　　{LINES[2]}" in laid and f"　　{changed}" in laid and "去2" not in laid and "添2" not in laid
    assert changed in done.draft and len(readers.asked) == 1
    done, readers = _carry([{"edits": [_edit(1, "P3-S1", changed)]}], [_checked((1, "做到了", "没有应声", ""))], sides=[{}])
    assert done.done and not readers.laid, "nothing went and nothing came: nobody is asked"


def test_a_new_line_does_not_say_what_stands_further_down():
    asked = "他数完台阶，又把灯绳理了一遍"
    new = "他把灯挂上桅杆，数完台阶又把灯绳理了一遍。"
    edits = [{"edits": [_edit(1, "P1-S1", new)]}, {"edits": [_edit(1, "P1-S1", LINES[0])]}]
    done, readers = _carry(edits, [_checked((1, "做到了", "把灯挂上桅杆", ""))] * 2, [{**ASKS, "message": "开头挂灯的一句太平，换一种写法"}])
    assert "“数完台阶又把灯绳理了一遍”现在说了两遍" in readers.asked[1] and new in readers.asked[1]
    assert done.draft == TEXT
    assert said_twice(TEXT, TEXT.replace(LINES[0], new), asked) == [], "that is what was asked for"
    assert said_twice(TEXT, TEXT.replace(LINES[9], "他数完台阶又把灯绳理了一遍，没有出声。"), "") == [], "an echo of the next line but one is meant"
    assert said_twice(TEXT + LINES[11], TEXT.replace(LINES[0], new) + LINES[11], "") == [], "it was there twice before"


def test_an_answer_that_misses_a_line_is_asked_for_again_and_a_reader_who_is_gone_stops_nothing():
    short = {"gone": [], "come": [{"n": 1, "by": 1}]}
    whole = {"gone": [{"n": 1, "now": "添1", "by": 1}], "come": [{"n": 1, "by": 1}]}
    checks = [_checked((1, "做到了", "那晚台上还有谁", ""))]
    done, readers = _carry([{"edits": [_edit(1, "P2-S1", ASKED)]}], checks, sides=[[short, whole]])
    assert done.done and len(readers.asked) == 1
    done, readers = _carry([{"edits": [_edit(1, "P2-S1", ASKED)]}], checks, sides=[ModelOutputTruncatedError("没有回答")])
    assert done.done and len(readers.asked) == 1
    assert AFTERWARDS not in {item["source"] for item in (*done.done, *done.left)}


def test_an_editor_who_cannot_be_reached_leaves_everything_as_it_is():
    done, _readers = _carry([ModelOutputTruncatedError("没有回答")] * 2, [])
    assert done.draft == TEXT and done.left and not done.done


def test_a_later_correction_may_have_put_the_old_words_back():
    done, _readers = _carry(
        [{"edits": [_edit(1, "P2-S1", ASKED), _edit(2, "P12-S1", "")]}],
        [_checked((1, "做到了", "那晚台上还有谁", ""), (2, "做到了", GONE, ""))], [ASKS, CUTS],
    )
    assert len(kept_until_the_end(done, done.draft).done) == 2
    assert [item["id"] for item in kept_until_the_end(done, TEXT).left] == ["r1", "r2"]
    other_words = done.draft.replace("那晚台上还有谁", "那天夜里台上还有谁")
    assert len(kept_until_the_end(done, other_words).done) == 2, "said in other words it is still done"


def _queue(*items: dict) -> dict:
    return {"repair_queue": [{"chapter_id": "c1", "status": "queued", **item} for item in items]}


def test_the_author_comes_first_and_what_failed_twice_last():
    project = _queue(
        {**CUTS, "id": "low"}, {**ASKS, "id": "high"}, {**ASKS, "id": "tried", "tried": 2}, {**CUTS, "id": "mine", "source": READER},
        {**ASKS, "id": "audit", "source": "audit"}, {**ASKS, "id": "gone", "status": "resolved"}, {**ASKS, "id": "other", "chapter_id": "c2"},
    )
    assert [item["id"] for item in asked_for(project, "c1")] == ["mine", "high", "low", "tried"]
    assert [item["source"] for item in asked_for(project, "c1", "少解释")][:2] == [THIS_TIME, READER]
    assert [worth_another_try(item) for item in project["repair_queue"]] == [True, True, False, True, True, True, True]


def test_the_list_says_what_became_of_each_entry():
    project = _queue(ASKS, CUTS)
    done, _readers = _carry(
        [{"edits": [_edit(1, "P2-S1", ASKED)], "left": [{"n": 2, "why": "后面要用到"}]}],
        [_checked((1, "做到了", "那晚台上还有谁", ""))], [ASKS, CUTS],
    )
    tick_off(project, done)
    first, second = project["repair_queue"]
    assert (first["status"], first["note"]) == ("resolved", "那晚台上还有谁")
    assert (second["status"], second["note"], second["tried"]) == ("queued", "后面要用到", 1)


def test_a_chapter_that_passes_takes_nothing_off_the_list_that_somebody_asked_for():
    project = {**_queue(ASKS, {**ASKS, "id": "r3", "source": CATEGORY}, {**ASKS, "id": "r4", "source": "audit"}), "chapters": [
        {"id": "c1", "title": "灯", "content": TEXT, "execution": {"status": "accepted"}, "authority_state": "locked"},
    ]}
    rebuild_repair_queue(project)
    assert [item["status"] for item in project["repair_queue"]] == ["queued", "queued", "resolved"]


def test_a_task_for_several_chapters_stands_on_the_list_of_each():
    said = "厅上认不出左手字，半册不算"
    project = {"repair_queue": [], "chapters": [
        {"id": f"c{number}", "title": str(number), "content": f"“{said}。”" if number in (2, 4) else "没有这句话。"} for number in range(1, 6)
    ]}
    task = {"chapter": 1, "category": "重复", "priority": "medium", "reason": "",
            "instruction": f"第1章保留，第2章、第 3 章、第4章三处“{said}”改为不同说法，第9章再用一次"}
    results = enqueue_review_tasks(project, [task])
    assert [item["chapter"] for item in results] == [1, 2, 4] and len({item["repair_id"] for item in results}) == 3
    assert [item["chapter_id"] for item in project["repair_queue"]] == ["c1", "c2", "c4"]


def _refine(
    tmp_path, readers, *, source: str = "整卷回顾", instruction: str = "", score=None, approved: bool = True, chosen: bool = False,
    entry: dict | None = None,
):
    """``(the chapter, its entry on the list, what was said, the drafts that were judged with their contracts)``."""
    store = ProjectStore(tmp_path / "list.db")
    project = store.create("测试书")
    chapter = {"id": "c1", "title": "灯", "content": TEXT, "plan": {"goal": "问出台上还有谁"}, "execution": {"status": "accepted", "audit_score": 94}}
    project["chapters"] = [chapter]
    if approved:
        lock_chapter(chapter, actor="test", audit={"score": 94, "verdict": "pass"}, contract_scan={})
    if source:
        enqueue_repair(project, chapter, entry or {**ASKS, "category": source}, source=source)
    project = store.save(project["id"], project, reason="seed")
    task = store.create_director_task(project["id"], {
        "phase": "refinement", "task_type": "refinement", "refinement_targets": ["c1"], "refine_index": 0, "quality_debts": [],
        "config": {"quality_threshold": 85, "max_revision_attempts": 1, "target_words": 300, "instruction": instruction, "chosen": chosen},
    })
    task = store.save_director_task(task["id"], {**task, "status": "running"})
    said, read = [], []

    def note(task, message=None, _level="info"):
        said.append(str(message))
        return task

    async def audit(request):
        chapter = request.project["chapters"][0]
        read.append((request.draft, render_contract(chapter)))
        points = score(request.draft) if score else 95
        found = [] if points >= 85 else [{
            "severity": "high", "category": "设定", "message": "和第三章对不上", "suggestion": "", "issue_id": "x", "checker": "world",
            "evidence_verified": True, "evidence": [{"id": "P2-S1", "quote": "台上"}], "authority_evidence": "第三章写着只有一个人",
        }]
        return {"score": points, "verdict": "pass" if points >= 85 else "revise", "issues": found, "local_checks": {"issues": []}, "audit_mode": "full"}

    async def unchanged(_project, _chapter, text, _found, *_spoiled):
        return ChapterEdit(text)

    async def prose(_task, _project, _chapter, **options):
        return options["selection"]

    async def memory(_request):
        return {"summary": "他问了台上还有谁", "warnings": []}

    async def nothing(*_args, **_options):
        return []

    async def as_it_is(_project, _chapter, text, *_args):
        return Tighter(text)

    async def weigh(_project, _chapter, _index, text, *_args):
        return Weighed(text, seen="他舍不得那盏灯。")

    refinement.install(ctx := DirectorContext(
        store=store, chapter_audit=audit, chapter_memory=memory, run_structured_completion=readers,
        find_chapter=lambda book, chapter_id: next((index, item) for index, item in enumerate(book["chapters"]) if item["id"] == chapter_id),
        _director_candidate_gate_failures=lambda *_args: [], _save_director_task=note, _quality_debt_index=lambda *_args: -1,
        _remove_quality_debt=lambda *_args: False, _director_repair_memory=nothing, _director_after_audit=lambda *_args: "",
        _director_settle_hooks=lambda *_args: None, _director_generate_prose=prose, _director_mend_chapter=unchanged,
        _director_tighten=as_it_is, _director_weigh=weigh,
    ))
    asyncio.run(ctx._run_auto_refinement(task, project))
    book = store.get(project["id"])
    return book["chapters"][0], next(iter(book["repair_queue"]), {}), said, read


GOOD = [{"edits": [_edit(1, "P2-S1", ASKED)]}], [_checked((1, "做到了", "那晚台上还有谁", ""))]


def test_a_few_chapters_that_were_refined_are_no_round_of_the_whole_book(tmp_path):
    """One chapter of an unfinished book was refined once, and the log said that three rounds had brought nothing."""
    _chapter, _entry, said, _read = _refine(tmp_path, Answers(*GOOD), chosen=True)
    assert said[-1] == "精修完成，共 1 章：第 1 章 94 分"
    (whole := tmp_path / "whole").mkdir()
    _chapter, _entry, said, _read = _refine(whole, Answers(*GOOD))
    assert said[-1] == "AI 全书精修完成，1 章已通过复核，可以导出"


def test_the_refinement_does_the_list_before_it_judges(tmp_path):
    """Twelve tasks stood on the list; the chapters were read from the start, and all twelve were ticked off."""
    chapter, entry, said, read = _refine(tmp_path, readers := Answers(*GOOD))
    assert ASKED in chapter["content"] and chapter["authority_state"] == "locked"
    assert all(ASKED in draft for draft, _contract in read), "it is the changed text that is judged"
    assert (entry["status"], entry["note"]) == ("resolved", "那晚台上还有谁")
    assert ASKS["message"] in readers.asked[0] and any("照清单改好 1 条" in line for line in said)
    assert "asked_for" not in chapter, "what a volume review asks for does not stand above the plan"


def test_what_could_not_be_done_is_not_ticked_off(tmp_path):
    chapter, entry, said, _read = _refine(tmp_path, Answers([{"edits": [], "left": [{"n": 1, "why": "后面三章都照这句写的"}]}], []))
    assert chapter["content"] == TEXT and chapter["authority_state"] == "locked"
    assert (entry["status"], entry["tried"], entry["note"]) == ("queued", 1, "后面三章都照这句写的")
    assert any("1 条没有改成，还留在清单上" in line for line in said)


def test_what_the_author_noted_stands_above_the_plan(tmp_path):
    chapter, entry, _said, read = _refine(tmp_path, readers := Answers(*GOOD), source=READER)
    assert entry["status"] == "resolved" and chapter["asked_for"] == [ASKS["message"]]
    assert "[作者]" in readers.asked[0]
    contract = read[0][1]
    assert contract.startswith("作者读完这一章以后要求改过的") and ASKS["message"] in contract and "问出台上还有谁" in contract


def test_what_is_asked_of_one_refinement_is_done_in_a_chapter_that_passes(tmp_path):
    """减少解释性句子 was read only when a chapter had to be written again anyway."""
    chapter, _entry, said, _read = _refine(tmp_path, readers := Answers(*GOOD), source="", instruction="别让他说自己记得什么")
    assert ASKED in chapter["content"] and "别让他说自己记得什么" in readers.asked[0]
    assert chapter["asked_for"] == ["别让他说自己记得什么"]


def test_a_chapter_that_no_longer_passes_stays_as_it_was(tmp_path):
    chapter, entry, said, _read = _refine(tmp_path, Answers(*GOOD), source=READER, score=lambda draft: 60 if ASKED in draft else 95)
    assert chapter["content"] == TEXT and chapter["authority_state"] == "locked" and chapter["execution"]["audit_score"] == 94
    assert entry["status"] == "queued" and "照着改了以后审校没有过" in entry["note"] and not chapter["asked_for"]
    assert any("这一章保持原样" in line for line in said)


def test_a_chapter_that_had_not_passed_goes_on_from_the_better_text(tmp_path):
    chapter, entry, _said, _read = _refine(
        tmp_path, Answers(*GOOD), approved=False, score=lambda draft: 70,
    )
    assert ASKED in chapter["content"] and entry["status"] == "resolved"


def test_without_a_list_nobody_is_asked(tmp_path):
    chapter, _entry, _said, read = _refine(tmp_path, readers := Answers([], []), source="")
    assert not readers.asked and chapter["content"] == TEXT and read[0][0] == TEXT


def test_the_prompts_name_nothing_from_a_book():
    for prompt in (ASKED_SYSTEM, CHECK_SYSTEM, FITS_SYSTEM, CLASH_SYSTEM, SIDES_SYSTEM):
        assert not re.search("潮|塘|书手|盐户|宋九|鼓|绳结|知府|调查|证据|证物", prompt)


def test_the_author_puts_down_what_is_wrong_while_reading(monkeypatch, tmp_path):
    monkeypatch.setattr(container, "store", store := ProjectStore(tmp_path / "remark.db"))
    created = store.create("书")
    saved = store.save(created["id"], {
        **created, "chapters": [{"id": "c1", "title": "灯", "content": TEXT, "execution": {"status": "accepted"}, "authority_state": "locked"}],
    })
    with TestClient(app) as client:
        path = "/api/project/repairs/add"
        added = client.post(path, json={"project": saved, "chapter_id": "c1", "text": " 他说好午时前回来，误了没有交代 "}).json()
        assert (added["task"]["source"], added["task"]["message"]) == (READER, "他说好午时前回来，误了没有交代")
        assert client.post(path, json={"project": saved, "chapter_id": "none", "text": "他说好午时前回来"}).status_code == 404
        assert client.post(path, json={"project": saved, "chapter_id": "c1", "text": "短"}).status_code == 422
        rebuilt = client.post("/api/project/repairs/rebuild", json={"project": added["project"]}).json()["project"]
        assert [item["status"] for item in rebuilt["repair_queue"]] == ["queued"], "the chapter has passed, the wish stays"
        done = client.post("/api/project/repairs/status", json={"project": rebuilt, "task_id": added["task"]["id"], "status": "resolved"}).json()
        again = client.post(path, json={"project": done["project"], "chapter_id": "c1", "text": "他说好午时前回来，误了没有交代"}).json()
        assert [item["status"] for item in again["project"]["repair_queue"]] == ["queued"], "asked for once more"
