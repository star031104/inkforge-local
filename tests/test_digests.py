"""Each chapter of a finished arc gets a line, held against its summary; the recap uses it for the oldest chapters first."""
from __future__ import annotations

import asyncio

import pytest

from app.director.digests import cut_to, digest_arc, short_lines
from app.story.memory_extraction import CHAPTER_MEMORY_COMPACT_PROMPT, MEMORY_STAGES
from app.story.story_digest import arc_line, chapter_lines, next_digest, render_story_digest, store_digest
from app.story.summary_names import SYSTEM as NAMES_SYSTEM
from app.story.summary_names import name_people, pronouns
from app.storage.schema.project import ensure_project_defaults

ASKED = "宋九翻定波四年旧簿，认下欠页，换来值房钥匙，限酉时前还。"
TAKEN = "裴让之先问日子天气再看旧簿，韩敬斋随后到，抽走明抄，命交塘务厅、不许再推潮时；裴让之把旧簿翻回缺页，没说话。"
WRONG = "宋九认下欠页，翻旧簿见缺页；裴让之抽走明抄交塘务厅。"
RIGHT = "宋九认下欠页，翻旧簿见缺页；韩敬斋抽走明抄交塘务厅。"
SOURCES = {"12": ASKED + TAKEN}


def _book(count: int = 15) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "书", "narrative": {"target_chapters": max(count, 15)},
        "characters": [{"name": "孟川", "aliases": ["宋九"]}, {"name": "韩敬斋"}, {"name": "裴让之"}],
        "planning": {"volumes": [{"chapter_start": 1, "chapter_end": 15}]},
        "chapters": [
            {"id": f"c{number}", "title": f"题{number}", "content": "正文。" * 30, "summary": f"第{number}件事，宋九办完了，花了一夜。" * 9}
            for number in range(1, count + 1)
        ],
    })


def _answering(*calls):
    """A model that gives these answers; one its caller refuses goes back with the reason, as ``structured_completion`` does it."""
    sent, refused, waiting = [], [], list(calls)

    async def completion(_settings, messages, **options):
        sent.append((messages, options))
        fault = None
        for answer in waiting.pop(0):
            if isinstance(answer, Exception):
                raise answer
            try:
                options["validate"](answer)
            except ValueError as exc:
                refused.append(str(exc))
                fault = exc
            else:
                return answer, []
        raise fault

    return completion, sent, refused


def _person(code: str, by: str, quote: str, did: str = "抽走明抄") -> dict:
    return {"code": code, "did": did, "quote": quote, "by": by}


FIRST = {"lines": [{"code": "12", "text": WRONG}]}
SONG = _person("12.宋九", "宋九", "宋九翻定波四年旧簿，认下欠页", "认下欠页")
SHOWN = "韩敬斋随后到，抽走明抄，命交塘务厅"


def _lines(*answers):
    completion, sent, refused = _answering([FIRST], list(answers))
    lines, report = asyncio.run(short_lines(_book(), SOURCES, 90, completion))
    return lines["12"], report, sent, refused


def test_what_one_man_did_does_not_stay_under_the_name_of_another():
    """The model found the wrong sentence and quoted the sentence itself as its proof: nothing was corrected."""
    itself = {"people": [SONG, _person("12.裴让之", "裴让之", "裴让之抽走明抄交塘务厅")], "wrong": [
        {"code": "12", "quote": "裴让之抽走明抄交塘务厅", "now": RIGHT}]}
    found = {"people": [SONG, _person("12.裴让之", "韩敬斋", SHOWN)], "wrong": [{"code": "12", "quote": SHOWN, "now": RIGHT}]}
    line, report, sent, refused = _lines(itself, found)
    assert line == RIGHT and report.corrected == ["12"] and not report.cut
    assert "12.裴让之 的 quote 在编号 12 的【原文】里找不到" in refused[0]
    messages, options = sent[1]
    assert f"12.【原文】{SOURCES['12']}\n12.【缩写】{WRONG}\n   （12.宋九；12.裴让之）" in messages[1]["content"] and options["think"]


def test_a_line_nobody_can_vouch_for_is_cut_from_the_summary():
    """Whoever says twice that somebody else did it, and leaves the line as it is, has not saved it."""
    left = {"people": [SONG, _person("12.裴让之", "韩敬斋", SHOWN)], "wrong": []}
    line, report, _sent, refused = _lines(left, left)
    assert line == SOURCES["12"] and report.cut == ["12"], "all of it, where it is no longer than a line may be"
    assert "12.裴让之：缩写说是裴让之做的，by 却写着韩敬斋，wrong 里没有改这一行" in refused[0]
    porter = {"people": [SONG, _person("12.裴让之", "塘务厅", SHOWN)], "wrong": []}
    assert _lines(porter, porter)[1].cut == ["12"], "somebody without a card is somebody else as well"
    stranger = {"people": [SONG, _person("12.裴让之", "他", SHOWN)], "wrong": []}
    assert _lines(stranger)[0] == WRONG, "a word that names nobody says nothing"
    silent = {"people": [SONG], "wrong": []}
    line, report, _sent, refused = _lines(silent, {"people": [SONG, _person("12.裴让之", "", "", "只提到")], "wrong": []})
    assert line == WRONG and not report.cut and refused == ["people 里漏了 12.裴让之"]


@pytest.mark.parametrize("wrong", [
    {"code": "12", "quote": "韩敬斋把明抄烧成了灰", "now": RIGHT},
    {"code": "12", "quote": SHOWN, "now": "众人散去，天色已晚，潮水退到了石槛外头。"},
    {"code": "12", "quote": SHOWN, "now": RIGHT * 6},
    {"code": "12", "quote": SHOWN, "now": ""},
])
def test_a_correction_needs_words_of_the_summary_and_stays_that_line(wrong):
    answer = {"people": [SONG, _person("12.裴让之", "裴让之", "裴让之先问日子天气再看旧簿")], "wrong": [wrong]}
    line, report, _sent, refused = _lines(answer, answer)
    assert line != wrong["now"] and report.cut == ["12"] and "now 要写改好的整行" in refused[0]


def test_the_lines_stand_when_nobody_can_check_them():
    completion, *_ = _answering([FIRST], [asyncio.TimeoutError()])
    lines, report = asyncio.run(short_lines(_book(), SOURCES, 90, completion))
    assert lines == {"12": WRONG} and report.unchecked == ["12"]
    completion, *_ = _answering([FIRST], [RuntimeError("a fault of the program")])
    with pytest.raises(RuntimeError):
        asyncio.run(short_lines(_book(), SOURCES, 90, completion))


def test_every_chapter_has_its_line_and_none_runs_on():
    """Copied into one paragraph, five chapters filled the room with three."""
    sources = {str(number): f"第{number}件事办完了，花了一夜。" * 9 for number in range(1, 8)}
    nobody = {"people": [], "wrong": []}
    copied = {"lines": [{"code": code, "text": text} for code, text in sources.items()]}
    short = {"lines": [{"code": code, "text": f"第{code}件事办完了。"} for code in sources if code != "3"]}
    completion, sent, refused = _answering([copied, short], [nobody], [nobody])
    lines, report = asyncio.run(short_lines(_book(), sources, 90, completion))
    assert "每行不超过 90 个字：1 写了 117 字" in refused[0] and refused[1] == "lines 里漏了编号 3"
    assert list(lines) == list(sources) and lines["4"] == "第4件事办完了。" and lines["3"] == cut_to(sources["3"], 112.5)
    assert len(sent) == 3 and not report.cut, "five of them are checked at a time"
    completion, *_ = _answering([{"lines": []}, {"lines": short["lines"][:2]}])
    with pytest.raises(ValueError):
        asyncio.run(short_lines(_book(), sources, 90, completion))


def test_a_cut_ends_where_a_clause_ends():
    assert cut_to("他来了，看了看，又走了。", 8) == "他来了，看了看。" and cut_to("他来了。又走了，", 5) == "他来了。"
    assert cut_to("他说“知道了。”便走了", 8) == "他说“知道了。”" and cut_to("没有一处停顿的长句子", 5) == "没有一处停" + "。"
    assert cut_to("短的，", 9) == "短的，"


def test_the_oldest_chapters_give_up_their_detail_first():
    project = _book(15)
    whole = render_story_digest(project)
    assert all(f"第{number}章·题{number}：{project['chapters'][number - 1]['summary']}" in whole for number in range(1, 16))
    for chapter in project["chapters"]:
        chapter["summary"] *= 2
    assert next_digest(project, 9) is None and next_digest(project, 15) == (1, 10, False)
    store_digest(project, 1, 10, [f"短行{number}，宋九办的。" for number in range(1, 11)])
    assert chapter_lines(project, 1, 10)[4] == "短行5，宋九办的。" and next_digest(project, 15) == (11, 15, False)
    recap = render_story_digest(project)
    shown = [f"第{number}章·题{number}：短行{number}，宋九办的。" in recap for number in range(1, 16)]
    assert len(recap) <= 4000 and shown[0] and shown == sorted(shown, reverse=True) and not any(shown[9:]), "no more of them than needed"
    project["chapters"][3]["summary"] += "改过。"
    assert not chapter_lines(project, 1, 10) and next_digest(project, 15) == (1, 10, False)


def test_a_long_book_folds_its_oldest_arcs():
    project = _book(60)
    project["narrative"]["target_chapters"] = 60
    told = []
    while (wanted := next_digest(project, 60)) and len(told) < 20:
        start, end, whole = wanted
        code = f"{start}-{end}"
        lines = {"lines": [{"code": code, "text": f"要点{start}。"}]} if whole else {
            "lines": [{"code": str(number), "text": f"第{number}件事，" + "办完了，" * 18} for number in range(start, end + 1)]}
        checks = [[{"people": [], "wrong": []}]] * (1 if whole else -(-(end - start + 1) // 5))
        completion, *_ = _answering([lines], *checks)
        told.append((start, end, whole, asyncio.run(digest_arc(project, start, end, whole, completion))))
    folded = [(start, end) for start, end, whole, _message in told if whole]
    assert folded and folded == [(1, 10), (11, 15), (16, 25)][:len(folded)] and "第 1-10 章合成了一行" in told[len(told) - len(folded)][3]
    recap = render_story_digest(project)
    assert len(recap) <= 4000 and recap.startswith("第1-10章：要点1。") and arc_line(project, 1, 10) == "要点1。"
    assert "第60章·题60：" + project["chapters"][59]["summary"] in recap and "第40章·题40：第40件事，" in recap


def test_the_author_is_told_what_was_put_right():
    project = _book(15)
    project["chapters"][11]["summary"] = SOURCES["12"]
    lines = {"lines": [{"code": str(number), "text": WRONG if number == 12 else f"第{number}件事办完了。"} for number in range(11, 16)]}
    found = {"people": [SONG, _person("12.裴让之", "韩敬斋", SHOWN)], "wrong": [{"code": "12", "quote": SHOWN, "now": RIGHT}]}
    completion, *_ = _answering([lines], [found])
    message = asyncio.run(digest_arc(project, 11, 15, False, completion))
    assert "第 11-15 章的摘要各缩成了一行" in message and "和原文核对，改正了第 12 章" in message
    assert chapter_lines(project, 11, 15)[1] == RIGHT


# -- whom a summary means by 他 ------------------------------------------------

PAGE = "廖三夹走六册，扬了扬手里的欠据。钟四娘把绳收起来，盯着宋九：“三十一个，你把名字找给我。”他应了一声。"
UNNAMED = "廖三夹走六册、扬了扬欠据；钟四娘收绳，说“他要赖”，要他找出三十一个人的名字，她明早来取，其他人散了，他们没有拦。"
NAMED = UNNAMED.replace("要他找出", "要孟川找出").replace("，她明早", "，钟四娘明早")
WHOM = "盯着宋九：“三十一个，你把名字找给我。”"


def _unnamed() -> dict:
    project = _book()
    for number in (11, 13):
        project["chapters"][number - 1] |= {"content": PAGE, "summary": UNNAMED, "settlement": {"summary": UNNAMED}}
    project["chapters"][9]["summary"] = "第10件事，孟川办完了。" * 9
    return project


def _name(n: int, who: str, quote: str = WHOM) -> dict:
    return {"n": n, "quote": quote, "who": who}


def test_only_a_pronoun_that_stands_for_one_person_is_asked_for():
    assert [UNNAMED[place:place + 3] for place in pronouns(UNNAMED)] == ["他找出", "她明早"]
    assert not pronouns("其他人散了，他们没有拦，不关他人的事，廖三说“他要赖”。")
    assert "每个人都写名字，不写他、她" in MEMORY_STAGES[0].schema and "每个人都写名字，不写他、她" in CHAPTER_MEMORY_COMPACT_PROMPT


def test_the_page_says_whom_the_summary_means():
    """The task was the lead's; behind a sentence about the collector it read as his, and the short line gave it to him."""
    project = _unnamed()
    first = {"names": [_name(1, "廖三", "廖三被要求找出三十一个人"), _name(3, "宋九"), _name(4, "钟四娘")]}
    second = {"names": [_name(1, "宋九"), _name(2, "钟四娘"), _name(3, "孟川"), _name(4, "不明")]}
    completion, sent, refused = _answering([first, second])
    assert asyncio.run(name_people(project, [10, 11, 13], completion)) == [11, 13]
    assert "编号 1 的 quote 在第 11 章的【正文】里找不到" in refused[0] and "names 里漏了编号 2" in refused[0]
    assert project["chapters"][10]["summary"] == project["chapters"][10]["settlement"]["summary"] == NAMED, "the name the summaries use, not the one on the page"
    assert project["chapters"][12]["summary"] == NAMED.replace("，钟四娘明早", "，她明早"), "nobody guesses"
    messages, options = sent[0]
    asked = messages[1]["content"]
    assert messages[0]["content"] == NAMES_SYSTEM and options["think"] and "第10章" not in asked
    assert f"第11章【正文】\n{PAGE}\n第11章【摘要】\n" in asked and "要他〔1〕找出" in asked and "，她〔4〕明早" in asked and "“他要赖”" in asked


def test_somebody_nobody_knows_and_a_call_that_fails_leave_the_word_as_it_is():
    project = _unnamed()
    stranger = {"names": [_name(1, "王五"), _name(2, "他"), _name(3, "宋九"), _name(4, "钟四娘")]}
    assert asyncio.run(name_people(project, [11, 13], _answering([stranger, stranger])[0])) == [13]
    assert project["chapters"][10]["summary"] == UNNAMED
    assert asyncio.run(name_people(project, [11], _answering([asyncio.TimeoutError()])[0])) == []
    with pytest.raises(RuntimeError):
        asyncio.run(name_people(project, [11], _answering([RuntimeError("a fault of the program")])[0]))
    assert asyncio.run(name_people(project, [10], _answering()[0])) == [], "nothing to ask"


def test_a_chapter_is_shortened_from_a_summary_with_names():
    project = _unnamed()
    store_digest(project, 1, 10, [f"第{number}件事。" for number in range(1, 11)])
    names = {"names": [_name(1, "宋九"), _name(2, "钟四娘"), _name(3, "宋九"), _name(4, "钟四娘")]}
    lines = {"lines": [{"code": str(number), "text": f"第{number}件事办完了。"} for number in range(11, 16)]}
    completion, sent, _refused = _answering([names], [lines], [{"people": [], "wrong": []}])
    told = asyncio.run(digest_arc(project, 11, 15, False, completion))
    assert "第 11、13 章的摘要先把“他”换成了名字" in told and f"11. {NAMED}" in sent[1][0][1]["content"]
    assert chapter_lines(project, 11, 15), "written from the summaries as they now read"
