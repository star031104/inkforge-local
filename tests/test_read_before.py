"""What the reader has read in an earlier chapter is laid before the editor, and what weighs on the lead comes back less and less often."""
from __future__ import annotations

import asyncio
import re

import pytest

from app.planning.danger import kept_in_mind
from app.planning.own_questions import other_life
from app.review.said_again import out_of_season, read_again
from app.review.tightening import AGAIN_SYSTEM, CUT_SYSTEM, tighten
from app.story.anchors import (
    PAST_AFTER,
    PAST_LONGER,
    PAST_LONGEST,
    his_own_eyes,
    matter_read,
    old_matter_note,
    out_of_place,
    past_due,
    past_note,
)
from app.story.read_before import BACK, read_before, read_before_in
from tests.test_old_days import PAST, _book
from tests.test_tightening import _asked, _shorter

FIRST = "护士长胳膊底下夹着一叠没有盖章的病历，站在门边等人开口。\n“今天谁值夜？”她问。"
AGAIN = "天刚亮，电梯停在七楼。\n护士长胳膊底下夹着一叠没盖章的病历，站在窗边：“今天谁值夜？”\n林知遥把水杯推过去。"


def test_the_narrator_says_it_in_nearly_the_same_words_as_before():
    found, = read_before(AGAIN, [FIRST, "电梯坏了，她走楼梯上去，数着台阶。"])
    assert found.chapter == 1 and found.said.startswith("护士长胳膊底下") and AGAIN[found.place:].startswith(found.now) and found.share > 0.7
    # The same through the whole book at once, and only from the chapter on that is asked for.
    texts = [FIRST, "电梯坏了，她走楼梯上去，数着台阶。", AGAIN]
    assert [found.chapter for found in read_before_in(texts)[3]] == [1] and list(read_before_in(texts)) == [3] and read_before_in(texts, first=4) == {}


@pytest.mark.parametrize(("before", "now"), [
    ("“报晚了，结我自己添，用不着你们谁来替我添。”她说。", "她抬起头：“报晚了，结我自己添，用不着你们谁来替我添。”"),  # what is said twice is said on purpose
    ("三月十二日夜里十一点四十分，三床，体温三十九度二。", "他翻到三月十二日夜里十一点四十分，三床，体温三十九度二。"),  # days and figures have to be told again
    ("林知遥和周明远、陈小满一起下楼。", "林知遥、周明远和陈小满在楼下。"),
    ("他把门带上，一个人走了。", "他把门带上，走了。"),  # too short to be remembered
])
def test_what_has_to_be_told_again_is_no_repetition(before, now):
    assert read_before(now, [before], {"林知遥", "周明远", "陈小满"}) == []


def test_nobody_remembers_the_wording_of_a_chapter_far_back():
    between = ["走廊里没有人，灯一盏一盏地灭。"]
    assert read_before(AGAIN, [FIRST, *between * (BACK - 1)]) and read_before(AGAIN, [FIRST, *between * BACK]) == []
    late, = read_before(AGAIN, [*between * 60, FIRST])
    assert late.chapter == 61, "the number is the one in the book"


MORE = [f"走廊尽头的灯闪了第{number}回，她把体温计甩了甩，往下一间病房去。" for number in range(1, 25)]


def test_the_editor_and_the_second_reader_are_shown_where_it_stood():
    draft = "\n\n".join([*AGAIN.split("\n"), *MORE])
    told, = read_again(draft, [FIRST])
    assert told.line.startswith("第1章写过“护士长胳膊底下夹着一叠没有盖章的病历") and "P2-S1“护士长" in told.line and told.places[0][0] == "P2-S1"
    completion, seen = _asked([{"from": "P2-S1", "to": "P2-S1", "why": "第1章写过", "text": "“今天谁值夜？”"}], _shorter)
    better = asyncio.run(tighten("夜班", draft, settings={}, completion=completion, known=lambda text: read_again(text, [FIRST])))
    assert "没盖章" not in better.draft and "“今天谁值夜？”" in better.draft and len(better.kept) == 1
    assert "【程序数出来的】" in seen[0]["user"] and "第1章写过“护士长" in seen[0]["user"]
    assert "（前面的章写过，读者读过了：第1章“护士长胳膊底下" in seen[1]["user"]
    for system in (CUT_SYSTEM, AGAIN_SYSTEM):
        assert "前面的章写过、这里差不多原样又来一遍的" in system and "这一章没有安排他想起它的" in system


def test_a_page_full_of_hands_is_laid_before_the_editor_sentence_by_sentence():
    hands = "她把病历按在桌上，捏住一角，又往里推了推。\n\n他摸出笔，搁在碟边，又把笔帽扣上。"
    page = "\n\n".join([hands, *(f"第{number}张床空着，她把被角掖进去，按平，摸了摸枕头底下。" for number in range(1, 20))])
    completion, seen = _asked([{"from": "P1-S1", "to": "P1-S1", "why": "没有变样", "text": "她把病历按在桌上。"}], _shorter)
    better = asyncio.run(tighten("夜班", page, settings={}, completion=completion))
    assert "手上的小动作写得太密，每千字" in seen[0]["user"] and "P1-S1“她把病历按在桌上" in seen[0]["user"]
    assert "又往里推了推" not in better.draft and "别处还写着" not in seen[1]["user"], "the others say something else"
    quiet = "\n\n".join(f"第{number}张床空着，被子叠得好好的，她知道那个人昨天夜里就走了，也知道没有人来领他的东西。" for number in range(1, 20))
    completion, seen = _asked([], _shorter)
    asyncio.run(tighten("夜班", quiet, settings={}, completion=completion))
    assert "手上的小动作写得太密，每千字" not in seen[0]["user"]


HURT = "他想起老梁，想起晚报的那二十分钟。"


def test_a_chapter_that_has_no_use_for_what_weighs_on_him_is_told_so():
    project = _book(told={1: HURT, 4: "老梁没能撤下来。"})
    chapter = project["chapters"][6]
    chapter["plan"] = {"goal": "宋九把旧册子送回库房", "hard_facts": ["老梁没能撤下来"], "must_avoid": ["不写老梁"]}
    matter = out_of_place(project, 6, chapter["plan"])
    assert matter.chapters == [1, 4] and matter.said[-1].endswith("老梁没能撤下来")
    note = old_matter_note(project, 6, chapter["plan"])
    assert "没有安排他想起它：不写" in note and "前面有 2 章写过它" in note and "- 他想起老梁，想起晚报的那二十分钟" in note
    assert not re.search(r"第[\d、]+章", note), "a number of a chapter that the writer is told ends up on the page"
    told, = out_of_season(f"他停了一停。{HURT}“老梁是谁？”豆子问。他没有说。", matter)
    assert "读者在第1、4章读过，这一章没有安排他想起它：" in told.line and [text for _unit, text in told.places] == [HURT] and told.told.startswith("第4章“")
    assert out_of_season("他停了一停，把册子放回去。", matter) == [] == out_of_season(HURT, None)
    # Nothing keeps it on the page then; a chapter that wants it may not lose it altogether.
    assert not any("老梁" in item["words"] for item in kept_in_mind(project, past_too=False)) and any("老梁" in item["words"] for item in kept_in_mind(project))


@pytest.mark.parametrize(("plan", "says"), [
    ({"past": f"眼前的事让孟川想起自己的旧事（{PAST}）"}, "这一章要写到它，换一面写"),
    ({"scenes": [{"choice": "他把老梁的事说给豆子听"}]}, "点到就够，来龙去脉不再讲一遍"),
])
def test_a_chapter_that_wants_it_is_shown_the_sentences_that_are_used_up(plan, says):
    project = _book(told={1: HURT})
    assert out_of_place(project, 6, plan) is None and says in (note := old_matter_note(project, 6, plan)) and "- 他想起老梁" in note


def test_whoever_has_not_read_of_it_yet_is_told_nothing():
    project = _book()
    assert matter_read(project, 6) is None and old_matter_note(project, 6, {}) == "" and out_of_place(project, 6, {}) is None


def test_it_stays_away_for_longer_every_time():
    def waits(*told: int) -> int:
        project = _book(30, told=dict.fromkeys(told, HURT))
        return next(index - told[-1] for index in range(told[-1], 30) if past_due(project, index))

    assert waits(1) == PAST_AFTER and waits(1, 5) == PAST_AFTER + PAST_LONGER and waits(1, 3, 5, 7, 9, 11) == PAST_LONGEST
    # It is not offered to the planner any sooner either.
    assert "上一次碰到是第 1 章" in past_note(_book(9, told={1: HURT}), 3)
    assert past_note(_book(9, told={1: HURT, 2: HURT, 3: HURT}), 5) == ""


def _sheet(*events: str) -> list[dict]:
    return [{"number": number, "scene": "", "event": event} for number, event in enumerate(events, start=1)]


def test_a_life_that_is_never_at_work_is_asked_for():
    project = _book()
    question = other_life(_sheet("孟川醒来成了宋九", "宋九重抄一页册子", "他想起老梁没能撤下来"), project)
    assert question["code"] == "2.event" and "潮位站" in question["ask"] and "看出了在场的人都没看出的一点" in question["ask"] and "within" not in question
    at_work = _sheet("孟川醒来成了宋九", "宋九照从前值班的法子把数一格一格排开，看出漏了一天", "宋九拿潮位站的规矩要人签字，被当成刁难")
    assert other_life(at_work, project) is None and other_life(at_work[:2], project)["key"] == "other_life"
    # Whoever has always been himself has no other life.
    plain = _book()
    plain["production_spec"], plain["characters"][0]["aliases"] = "孟川，海边潮位站的观测员。", []
    assert other_life(_sheet("孟川上班", "孟川下班"), plain) is None and his_own_eyes(plain) == ""


def test_the_writer_is_told_whose_eyes_look_at_it():
    project = _book()
    line = his_own_eyes(project)
    assert line.startswith("孟川骨子里还是从前那个人（") and "潮位站" in line and "不是宋九" in line
    project["narrative"] = {**project.get("narrative", {}), "pov": "omniscient"}
    assert his_own_eyes(project) == ""
