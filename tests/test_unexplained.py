"""What everybody in the book must have wondered about is told to its reader, once."""
from __future__ import annotations

import pytest

from app.planning.own_questions import once_before
from app.planning.prompts import DIRECTOR_AFFAIR_PROMPT
from app.planning.reader_tasks import reader_tasks, unplaced
from app.review.volume_review import build_messages
from app.story.long_quiet import ASKED_AT_MOST, LONG_ASKED, QUIET, asked_aloud, turn_to_answer
from app.story.unexplained import ANY_FROM, GIVEN_LATELY, OPENING, SILENCE, UNEXPLAINED, tells_why, why_nobody_spoke

RULE = {"title": "车站的钟", "content": "车站的大钟由总局派人校准，本站的人不许动。", "enabled": True}
WHY = {
    "title": SILENCE, "enabled": True,
    "content": "车站的大钟由总局派人校准。扳道工看信号灯，不看钟；售票员按票面卖票；老乘客觉得钟慢，只当自己的表快了；报上去的人被调去守仓库，后来没人再报。",
}
PLAIN = "老宋头把信号灯擦了一遍。\n老乘客在长椅上打盹。\n售票员低头数票。"
TOLD = (
    "老宋头说：“我扳道看的是信号灯，几时看过那口钟。”\n他把棉纱塞回兜里。\n"
    "“老乘客来问过，说钟慢。售票员叫人家回去对自己的表。前年小周往总局报过一回，第二个月就去守仓库了，后来谁还去报。”"
)


def _project(*pages: str, entries: tuple = (RULE, WHY), chapters: int = 5) -> dict:
    texts = [*pages, *["正文。"] * (chapters - len(pages))]
    return {
        "characters": [{"name": "林知遥", "importance": "main"}, {"name": "老宋头"}], "world_entries": list(entries), "planning": {},
        "narrative": {"target_chapters": 40}, "memory": {"plot_threads": []},
        "chapters": [{"id": f"c{number}", "content": text, "plan": {}, "settlement": {}} for number, text in enumerate(texts, start=1)],
    }


GOOD_DAY = "林知遥跟着扳道工去擦信号灯，售票员来问钟的事。"


def test_the_chapter_that_meets_them_is_asked_to_tell_why():
    line = why_nobody_spoke(_project(PLAIN), 4, GOOD_DAY)
    assert line.startswith(f"{UNEXPLAINED}，{SILENCE}：车站的大钟由总局派人校准。扳道工看信号灯")
    assert "用他自己的口气" in line and "不照抄" in line and "他说不清" in line
    assert why_nobody_spoke(_project(PLAIN), 4, "林知遥在宿舍写信。") == "", "a chapter about something else is left in peace"
    assert why_nobody_spoke(_project(PLAIN, chapters=ANY_FROM), ANY_FROM - 1, "林知遥在宿舍写信。"), "but not for ever"


@pytest.mark.parametrize("project, index", [
    (_project(entries=(RULE,)), 4), (_project(entries=(RULE, WHY | {"enabled": False})), 4), (_project(), OPENING - 1), (_project("开头。", TOLD), 4),
])
def test_nobody_is_asked_without_a_reason_or_in_the_opening_or_once_it_is_told(project, index):
    assert why_nobody_spoke(project, index, GOOD_DAY) == ""


def test_the_words_of_the_place_alone_explain_nothing():
    assert tells_why(_project(), TOLD) and not tells_why(_project(), PLAIN)
    assert not tells_why(_project(), "车站的大钟由总局派人校准，谁也不许动，动了要挨罚，没人敢说。"), "a rule of the book is no reason to keep still"


def test_it_is_given_twice_at_most_and_not_in_a_row():
    project = _project(chapters=30)
    line = why_nobody_spoke(project, 8, GOOD_DAY)
    project["chapters"][8]["plan"] = {"owed": [line]}
    assert why_nobody_spoke(project, 8 + GIVEN_LATELY, GOOD_DAY) == "" and why_nobody_spoke(project, 9 + GIVEN_LATELY, GOOD_DAY) == line
    project["chapters"][20]["plan"] = {"owed": [line]}
    assert why_nobody_spoke(project, 29, GOOD_DAY) == ""


def test_a_scene_of_the_plan_has_to_have_it():
    project = _project()
    line = why_nobody_spoke(project, 4, GOOD_DAY)
    scene = {"when": "傍晚", "place": "扳道房", "want": "问钟的事", "obstacle": "", "outcome": "他明白了", "starts": "林知遥"}
    without = {"owed": [line], "scenes": [scene | {"choice": "老宋头低头擦灯"}]}
    given = {"owed": [line], "scenes": [scene | {"choice": "扳道工老宋头说他只看信号灯，报钟慢的人都去守仓库了，谁还去报"}]}
    assert unplaced(project, 4, without) == [line] and unplaced(project, 4, given) == []
    task = next(item for item in reader_tasks(project, 4, {"plan": given, "route": {}}) if item.text == line)
    assert task.told(TOLD) and not task.told(PLAIN)


QUESTION = "站上的钟慢十分钟，是这个冬天才慢的，还是年年都慢，林知遥不敢定。"


def _asked(chapters: int = 20) -> dict:
    project = _project(chapters=chapters)
    for number in (2, 5):
        project["chapters"][number]["settlement"] = {"open_questions": [QUESTION, "明晚的末班车何时能到，会不会误点。"]}
    return project


ABOUT = {"goal": "林知遥翻出站上的旧日志，对那口慢了十分钟的钟", "conflict": "日志缺页"}


def test_what_the_book_has_asked_twice_is_answered_in_a_chapter_about_it():
    project = _asked()
    assert asked_aloud(project, 20) == [(QUESTION.rstrip("。"), [3, 6])], "何时能到 is for the next chapters to show"
    line = turn_to_answer(project, 5 + QUIET, ABOUT)
    assert line.startswith(f"{LONG_ASKED}，“{QUESTION.rstrip('。')}”：第3、6章问起，隔了8章没有再提") and "为什么没有出事" in line
    assert turn_to_answer(project, 4 + QUIET, ABOUT) == "" and turn_to_answer(project, 15, {"goal": "林知遥去镇上买药"}) == ""


def test_the_narration_asks_aloud_and_a_question_put_once_in_the_notes_is_only_a_note():
    project = _project("他盯着那口钟。是这个冬天才慢的，还是年年都慢，只是没有人对过？", "“是这个冬天才慢的，还是年年都慢？”他问。")
    assert asked_aloud(project, 5) == [("是这个冬天才慢的，还是年年都慢，只是没有人对过？", [1])]
    project = _project()
    project["chapters"][1]["settlement"] = {"open_questions": [QUESTION]}
    assert asked_aloud(project, 5) == []


@pytest.mark.parametrize("line", [
    "难道她就这样在这间病房里住上一辈子吗？", "他为什么要拿自己的前程去换这一张单子？", "是当面认下这件事呢，还是再瞒他几天呢？", "我到底图的是什么，守着这么一口破钟？",
])
def test_what_somebody_turns_over_in_his_mind_is_no_question_of_the_book(line):
    """Eleven of the twenty a novel of 1932 seemed to have left open began with 难道."""
    assert asked_aloud(_project(line), 5) == []


def test_a_question_with_a_chapter_of_its_own_and_one_that_was_answered_rest():
    project = _asked()
    project["planning"] = {"master": {"mystery_answers": [{"question": "站上的钟慢十分钟，是谁动了手脚，还是年年都慢？", "reveal_chapter": 18}]}}
    assert asked_aloud(project, 20) == []
    project = _asked(30)
    line = turn_to_answer(project, 14, ABOUT)
    project["chapters"][14] |= {"plan": {"owed": [line]}, "content": "旧日志上写着，站上的钟年年都慢十分钟。这个冬天才慢的？不是。他不敢定的那一层，这一页写明了。"}
    assert turn_to_answer(project, 16, ABOUT) == "", "it was asked for, and given"
    project["chapters"][14]["content"] = "林知遥合上日志。"
    assert turn_to_answer(project, 16, ABOUT) == line.replace("隔了9章", "隔了11章")
    project["chapters"][16]["plan"] = {"owed": [line]}
    assert ASKED_AT_MOST == 2 and turn_to_answer(project, 18, ABOUT) == ""


def test_near_the_end_a_main_question_about_a_thing_is_answered_by_somebody_who_knows():
    project = _project(chapters=40)
    thread = {"id": "t", "title": "站上的钟为何一直慢十分钟？", "tier": "main", "status": "progressing", "created_chapter_number": 3, "last_advanced_chapter": 37}
    project["memory"]["plot_threads"] = [thread]
    assert turn_to_answer(project, 36, {}) == ""
    line = turn_to_answer(project, 37, {})
    assert line.startswith(f"{LONG_ASKED}，“{thread['title']}”：第3章问起，书快写完了") and "知道的人" in line
    for other in ({"tier": "minor"}, {"status": "closed"}, {"title": "末班车会不会误点，为什么？"}, {"title": "站上的钟"}, {"created_chapter_number": 35}):
        project["memory"]["plot_threads"] = [thread | other]
        assert turn_to_answer(project, 37, {}) == "", other


DANGER = ("大坝的图纸写高了，实际低三尺", "实际低三尺", "低")


def _rows(*events: str) -> list[dict]:
    return [{"number": number, "event": event, "gain": "", "reader_learns": ""} for number, event in enumerate(events, start=1)]


def test_the_plan_is_asked_once_how_it_went_off_the_last_time():
    question = once_before(_rows("沈渡到坝上报到", "沈渡拿尺子一量，坝顶比图纸低三尺"), DANGER)
    assert question["code"] == "2.event" and "从前到了同样的日子" in question["ask"] and "within" not in question
    assert once_before(_rows("沈渡到坝上报到", "沈渡拿尺子一量，坝顶比图纸低三尺；往年汛期都是这样"), DANGER), "that it was so before is only the mistake once more"
    assert once_before(_rows("沈渡拿尺子一量，坝顶比图纸低三尺；老站长说去年汛期水小，没出事"), DANGER) is None
    assert once_before(_rows("沈渡到坝上报到"), DANGER) is None is once_before(_rows("沈渡到坝上报到"), ("", "", ""))
    assert "那几回怎么没有出事" in DIRECTOR_AFFAIR_PROMPT


def test_whoever_reads_the_whole_volume_is_asked_for_the_answers_by_name():
    project = _asked(chapters=8)
    rows = [(number, chapter) for number, chapter in enumerate(project["chapters"], start=1)]
    volume = {"title": "冬天", "chapter_start": 1, "chapter_end": 8}

    def sent() -> str:
        return build_messages(project, volume, rows, {}, local=False, max_tokens=4000)[0][1]["content"]

    assert f"- 第3、6章问过：{QUESTION.rstrip('。')}" in sent() and f"- 设定里写着，正文里没有找到：{SILENCE}" in sent()
    assert "写进 unpaid_foreshadowing" in sent()
    project["chapters"][1]["content"] = TOLD
    assert SILENCE not in sent()
    for chapter in project["chapters"]:
        chapter["settlement"] = {}
    assert "书里自己问过读者的" not in sent()
