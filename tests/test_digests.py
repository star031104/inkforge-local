"""The digest of an arc is held against its chapters; that of a volume is picked from its arcs."""
from __future__ import annotations

import asyncio

import pytest

from app.director import digests
from app.director.digests import write_digest
from app.storage.schema.project import ensure_project_defaults
from app.story.story_digest import store_digest

TAKEN = "裴让之先问日子天气再看旧簿，韩敬斋随后到，抽走明抄，命交塘务厅、不许再推潮时；裴让之把旧簿翻回缺页，没说话。"
WRONG = "裴让之抽走明抄交塘务厅、不许再推潮时，韩敬斋命交塘务厅。"
RIGHT = "韩敬斋抽走明抄，命交塘务厅、不许再推潮时，裴让之没说话。"
BEFORE = "宋九翻定波四年旧簿，认下欠页，换来值房钥匙，限酉时前还；"


def _book(count: int = 15) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "书",
        "characters": [{"name": "孟川", "aliases": ["宋九"]}, {"name": "韩敬斋"}, {"name": "裴让之"}],
        "chapters": [
            {"id": f"c{number}", "title": f"章{number}", "content": "正文。" * 30, "summary": TAKEN if number == 12 else f"第{number}件事办完了。"}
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
                if options.get("validate"):
                    options["validate"](answer)
            except ValueError as exc:
                refused.append(str(exc))
                fault = exc
            else:
                return answer, []
        raise fault

    return completion, sent, refused


def _people(**by) -> list[dict]:
    rows = {"1.宋九": "宋九", "2.裴让之": "裴让之", "2.韩敬斋": "韩敬斋"} | {code.replace("_", "."): name for code, name in by.items()}
    return [{"code": code, "did": "抽走明抄", "quote": "韩敬斋随后到，抽走明抄", "by": name} for code, name in rows.items()]


def test_what_one_man_did_does_not_stay_under_the_name_of_another():
    """The inspector had come to keep the page safe; the digest had him take it away."""
    seen = {"people": _people(**{"2_裴让之": "韩敬斋"}), "wrong": []}
    mended = {**seen, "wrong": [{"n": 2, "quote": "韩敬斋随后到，抽走明抄，命交塘务厅", "now": RIGHT}]}
    completion, sent, refused = _answering([{"digest": BEFORE + WRONG}], [{"people": seen["people"][:2], "wrong": []}, seen, mended])
    text, corrected = asyncio.run(write_digest(_book(), 11, 15, completion))
    assert (text, corrected) == (BEFORE + RIGHT, 1)
    messages, options = sent[1]
    assert f"2. {WRONG}\n   （2.韩敬斋；2.裴让之）" in messages[1]["content"] and TAKEN in messages[1]["content"]
    assert "1.宋九" in messages[1]["content"], "by the name that stands there" and options["think"]
    assert refused[0] == "people 里漏了：2.韩敬斋" or refused[0] == "people 里漏了：2.裴让之"
    assert "第 2 句说是裴让之做的“抽走明抄”，by 却写着韩敬斋" in refused[1]


@pytest.mark.parametrize("wrong", [
    {"n": 2, "quote": "韩敬斋把明抄烧成了灰", "now": RIGHT},
    {"n": 2, "quote": "韩敬斋随后到，抽走明抄", "now": "众人散去，天色已晚，潮水退到了石槛外头。"},
    {"n": 2, "quote": "韩敬斋随后到，抽走明抄", "now": RIGHT * 4},
    {"n": 9, "quote": "韩敬斋随后到，抽走明抄", "now": RIGHT},
    {"n": 2, "quote": "韩敬斋随后到，抽走明抄", "now": ""},
])
def test_a_sentence_of_the_digest_is_changed_only_for_words_of_the_summaries(wrong):
    completion, _sent, _refused = _answering([{"digest": BEFORE + WRONG}], [{"people": _people(), "wrong": [wrong]}])
    assert asyncio.run(write_digest(_book(), 11, 15, completion)) == (BEFORE + WRONG, 0)


def test_the_digest_stands_when_nobody_can_check_it_and_the_last_answer_counts():
    completion, *_ = _answering([{"digest": BEFORE + WRONG}], [asyncio.TimeoutError()])
    assert asyncio.run(write_digest(_book(), 11, 15, completion)) == (BEFORE + WRONG, 0)
    # Refused twice for what it left out: what it did correct is not lost.
    half = {"people": _people()[1:], "wrong": [{"n": 2, "quote": "韩敬斋随后到，抽走明抄", "now": RIGHT}]}
    completion, *_ = _answering([{"digest": BEFORE + WRONG}], [half, half])
    assert asyncio.run(write_digest(_book(), 11, 15, completion)) == (BEFORE + RIGHT, 1)
    completion, *_ = _answering([{"digest": BEFORE + WRONG}], [RuntimeError("a fault of the program")])
    with pytest.raises(RuntimeError):
        asyncio.run(write_digest(_book(), 11, 15, completion))


def test_a_volume_keeps_whole_sentences_of_every_arc_the_most_important_first(monkeypatch):
    """Copied into one paragraph, fifteen chapters were cut off in the middle of the thirteenth."""
    project = _book()
    project["planning"]["volumes"] = [{"chapter_start": 1, "chapter_end": 15}]
    first = "".join(f"第{number}件旧事是孟川办的；" for number in range(1, 9))
    second = "".join(f"第{number}件新事是孟川办的。" for number in range(1, 5))
    store_digest(project, 1, 10, first)
    store_digest(project, 11, 15, second)
    completion, sent, _refused = _answering()
    whole, _corrected = asyncio.run(write_digest(project, 1, 15, completion))
    assert whole == first[:-1] + "。" + second and not sent, "nobody is asked while there is room"
    monkeypatch.setattr(digests, "VOLUME_CHARS", 48)
    completion, sent, _refused = _answering([{"keep": [8, 3, 99, 1, 3, "x", 2, 12, 11, 4]}])
    text, corrected = asyncio.run(write_digest(project, 1, 15, completion))
    assert text == "第1件旧事是孟川办的；第3件旧事是孟川办的；第8件旧事是孟川办的。第4件新事是孟川办的。" and not corrected
    assert "12. 第4件新事是孟川办的。" in sent[0][0][1]["content"] and "第3件事办完了" not in sent[0][0][1]["content"]
    completion, *_ = _answering([{"keep": []}])
    with pytest.raises(ValueError):
        asyncio.run(write_digest(project, 1, 15, completion))


def test_an_arc_told_at_length_loses_sentences_and_never_half_of_one(monkeypatch):
    monkeypatch.setattr(digests, "ARC_CHARS", 50)
    long = "".join(f"第{number}件事，孟川说“知道了。记下。”便走；" for number in range(1, 6))
    people = {"people": [{"code": f"{number}.孟川", "did": "说", "quote": "", "by": "孟川"} for number in range(1, 6)], "wrong": []}
    completion, sent, _refused = _answering([{"digest": long}], [people], [{"keep": [5, 2, 1]}])
    text, _corrected = asyncio.run(write_digest(_book(), 11, 15, completion))
    assert text == "第2件事，孟川说“知道了。记下。”便走；第5件事，孟川说“知道了。记下。”便走。" and len(sent) == 3
    completion, *_ = _answering([{"digest": long}], [people], [{"keep": []}])
    text, _corrected = asyncio.run(write_digest(_book(), 11, 15, completion))
    assert text == long[:-1] + "。", "too long is better than none"
