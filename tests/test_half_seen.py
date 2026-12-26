"""A clue shows half of a thing, and a figure both sides say aloud is no secret."""
import asyncio

import pytest

from app.planning.beat_review import review_beats
from app.planning.beats import saved_beats, volume_duties
from app.planning.doubts import beat_rows, told_early
from app.planning.read_through import Reading, read_through
from app.planning.reveals import known_words, schedule_text, seen_too_soon, still_secret, with_reveals
from app.planning.volume_checks import volume_scope
from app.storage.schema.project import ensure_project_defaults
from app.story.core_facts import both_claimed, render_core_facts

AUTHOR = (
    "潮房的旧潮簿缺了三页，没人知道写了什么。韩敬斋是塘务通判，修塘不要命。"
    "官府报上去死了三十一人，盐户们说是一百一十八人。"
)
PAGES = {
    "question": "潮簿缺的三页写了什么？", "reveal": "韩敬斋交出匣子。", "reveal_chapter": 9,
    "truth": "缺三页写的是那天的实际潮时和死亡名册；韩敬斋抽走，锁在塘务房旧闸牌匣。",
}
DEAD = {
    "question": "定波四年决口真实死亡人数是多少？", "reveal": "名册对上绳结。", "reveal_chapter": 8,
    "truth": "宇字塘真实死亡一百一十八人；韩敬斋报三十一，钟四娘逐户点验，用绳结记下每条命。",
}
PEOPLE = ["韩敬斋", "钟四娘"]
WATCHED = "宋九送抄件到塘务房，撞见韩敬斋把旧簿页锁进旧闸牌匣，当场被赶了出来。"
HALF = "宋九送抄件到塘务房，韩敬斋一只手按着匣子不让他近前，当场把他赶了出来。"


def _project() -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "production_spec": AUTHOR,
        "settings": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
        "characters": [{"id": name, "name": name, "role": "人物", "description": ""} for name in ("宋九", *PEOPLE)],
        "planning": {
            "master": {
                "mystery_answers": [dict(PAGES), dict(DEAD)],
                "core_facts": [{"line": "官府报死三十一人，实死一百一十八人", "wrong": "报多了", "secret": True}],
            },
            "volumes": [
                {"id": f"v{number}", "number": number, "title": "卷", "chapter_start": first, "chapter_end": first + 4, "chapters": [], "beats": []}
                for number, first in ((1, 1), (2, 6))
            ],
        },
    })


KNOWN = known_words(_project())


def _beat(number: int, event: str, **extra) -> dict:
    return {
        "number": number, "date": f"五月初{'一二三四五六七八九'[number - 1]}", "scene": "塘务房门口", "event": event, "method": "", "gain": "",
        "reader_learns": "读者知道宋九是谁", "covers": [], "climax": False, **extra,
    }


# -- a clue shows half of it -------------------------------------------------

def test_whoever_watches_the_culprit_has_the_whole_answer():
    """宋九 saw 韩敬斋 lock the three missing pages away in chapter 10; the answer was due in chapter 28."""
    assert seen_too_soon(WATCHED, PAGES, PEOPLE, KNOWN) == "韩敬斋抽走，锁在塘务房旧闸牌匣"
    assert seen_too_soon(HALF, PAGES, PEOPLE, KNOWN) == "", "somebody guards a box: the reader wonders"
    assert seen_too_soon("宋九把盐包锁进塘务房旧闸牌匣旁的柜子。", PAGES, PEOPLE, KNOWN) == "", "nobody the answer names"
    hired = {**PAGES, "truth": "闸官冯七夜里撬开铜锁烧了账册。", "newcomers": [{"name": "冯七"}]}
    assert seen_too_soon("更夫看见冯七夜里撬开铜锁。", hired, [], set()) and not seen_too_soon("冯七照常开闸。", hired, [], set())


def test_a_sheet_that_lets_him_watch_it_is_asked_again():
    duties = [{"code": "M1", "kind": "M", "question": PAGES["question"], "truth": PAGES["truth"], "revealed": "", "text": ""}]

    def problems(*beats) -> list[str]:
        found = review_beats(list(beats), duties, span=(1, 5), final=False, known=KNOWN, people=PEOPLE)
        return [text for text in found if "谜底" in text]

    assert problems(_beat(1, HALF), _beat(2, "宋九去塘上看水。")) == []
    assert "第 2 章" in problems(_beat(1, HALF), _beat(2, WATCHED))[0]
    assert "第 1 章" in problems(_beat(1, HALF, reader_learns="韩敬斋把旧簿页锁进塘务房旧闸牌匣"))[0], "what the reader learns counts too"
    duties[0]["revealed"] = "yes"
    assert problems(_beat(1, HALF), _beat(2, WATCHED, covers=["M1"])) == [], "the chapter that is there to tell it"


def test_the_reader_of_a_plan_knows_what_has_to_wait():
    project = _project()
    beats = [_beat(1, HALF), _beat(2, WATCHED)]
    asked: list[str] = []

    async def reader(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        return {"checked": [{"number": 1, "real": True, "why": "谜底"}], "conflicts": [{
            "code": "2.event", "quote": "撞见韩敬斋把旧簿页锁进旧闸牌匣", "fact": "韩敬斋抽走，锁在塘务房旧闸牌匣",
            "rewrite": "宋九送抄件到塘务房，韩敬斋一只手按着匣子不让他近前，当场被赶了出来。",
        }], "traces": [], "pairs": []}, []

    reading = Reading(
        what="节拍表", rows=lambda rows: beat_rows(rows, {}), faults=lambda _rows: 0, secrets=still_secret(project, 1, 5),
    )
    fixed, _notes = asyncio.run(read_through(project, beats, reading, reader))
    first = next(text for text in asked if "程序找到的可疑处" in text)
    assert "第 9 章揭开：潮簿缺的三页写了什么？谜底：缺三页写的是" in first
    assert "1. [2.event] 第 9 章才揭开“潮簿缺的三页写了什么？”" in first, "a leak comes before every other doubt"
    assert fixed[1]["event"] == "宋九送抄件到塘务房，韩敬斋一只手按着匣子不让他近前，当场被赶了出来。" and fixed[0] == beats[0]
    # A note for the writer names the thing so that he keeps it back; the chapter that tells it may tell it.
    rows = [("2.keep1", "", WATCHED), ("2.avoid1", "", WATCHED), ("9.goal", "", WATCHED), ("3.goal", "", WATCHED)]
    assert [text[:8] for text in told_early(rows, reading.secrets, project)] == ["[3.goal]"]


# -- what both sides say aloud -----------------------------------------------

@pytest.mark.parametrize("author, truth, aloud", [
    (AUTHOR, DEAD["truth"], True), (AUTHOR, PAGES["truth"], False), ("官府报上去死了三十一人。", DEAD["truth"], False),
    ("他欠了四十贯，廖三说月底来收四十贯。", "一共欠了四十贯和一百一十八文", False), (AUTHOR, "真实死亡一百一十八人", False),
])
def test_a_figure_both_sides_say_aloud_is_no_secret(author, truth, aloud):
    assert both_claimed(author, truth) is aloud


def test_only_the_proof_of_it_is_kept_back():
    """钟四娘 was forbidden to say in twenty chapters what every household of hers knows."""
    project = _project()
    assert [item["question"] for item in still_secret(project, 1, 5)] == [PAGES["question"]]
    assert [item["reveal_chapter"] for item in still_secret(with_reveals(project, {PAGES["question"]: 7}), 6, 10)] == [7]
    answers = project["planning"]["master"]["mystery_answers"]
    pages, dead = sorted(schedule_text(answers, 1, 5, 10, author=AUTHOR).splitlines(), key=lambda line: "死亡人数" in line)
    assert "不得揭开" in pages and "不得揭开" not in dead and "当面说、当面争都可以" in dead
    scope = volume_scope(project, answers, {"chapter_start": 1, "chapter_end": 5}, 10, [])
    assert [item["question"] for item in scope.kept] == [PAGES["question"]]
    duties = volume_duties(project, project["planning"]["volumes"][0])
    said = next(item for item in duties if item.get("question") == DEAD["question"])
    assert "本卷不证实" in said["text"] and "拿不出证据" in said["text"]
    [row] = saved_beats([_beat(1, "钟四娘当面说死了一百一十八人。", covers=[said["code"]])], duties)
    assert row["duties"] == [f"谜团“{DEAD['question']}”：两边各说各的，当面说、当面争都可以，只是谁也拿不出证据"]
    assert "谁也拿不出证据" in render_core_facts(project, 2) and "读者和人物都不知道" not in render_core_facts(project, 2)


def test_what_he_will_choose_is_no_riddle_but_a_struggle():
    """孟川会说出老梁的事吗 had one clue in the first volume, 不揭开: nobody planned a word about it."""
    project = _project()
    asked = {"question": "孟川会说出老梁的事吗？", "truth": "孟川在决口的塘上把老梁的事说给钟四娘听。", "reveal": "", "reveal_chapter": 9}
    project["planning"]["master"]["mystery_answers"].append(asked)
    assert asked["question"] not in [item["question"] for item in still_secret(project, 1, 5)]
    assert seen_too_soon("宋九在决口的塘上把话说给钟四娘听。", asked, PEOPLE, KNOWN) == ""
    line = next(text for text in schedule_text([asked], 1, 5, 10).splitlines() if "老梁" in text)
    assert "本卷不写他怎么选" in line and "话到嘴边又咽回去" in line and "线索" not in line
    duties = volume_duties(project, project["planning"]["volumes"][0])
    duty = next(item for item in duties if item.get("question") == asked["question"])
    assert "话到嘴边又咽回去" in duty["text"] and "线索" not in duty["text"]
    [row] = saved_beats([_beat(1, "宋九差一点说出口。", covers=[duty["code"]])], duties)
    assert row["duties"][0].startswith("谜团“孟川会说出老梁的事吗？”：写他当场为这件事为难一回")
