"""A plan may not let somebody walk about who was locked up a few chapters before."""
from __future__ import annotations

from app.planning.custody import out_of_custody
from app.planning.read_through import program_doubts, route_rows

PEOPLE = [["孟川", "宋九"], ["严四维"], ["钟四娘"]]


def test_a_prisoner_at_work_again_is_a_doubt():
    chapters = {
        22: "崔守拙说出推人的是严四维。严四维被差役看住，却咬定是宋九自己失足",
        23: "宋九夜里去驿馆，看见抄本按日期排着",
        27: "潮头扑到天字塘。钟四娘带人抢闸，严四维却以潮牌不全为由拒开闸门",
    }
    (doubt,) = out_of_custody(chapters, PEOPLE)
    assert "第22章写着“严四维被差役看住”，第27章又写“严四维却以潮牌不全为由拒开闸门”" in doubt
    assert not out_of_custody({**chapters, 25: "韩敬斋把严四维放了，叫他照旧管闸"}, PEOPLE), "let go in between"
    assert not out_of_custody({**chapters, 27: "严四维画押认下推人的事，判了刺配"}, PEOPLE), "what a prisoner does"


def test_only_who_is_really_held_counts():
    free = {2: "严四维照常当差"}
    for text in (
        "韩敬斋扬言要把严四维关进牢里", "严四维没有被锁拿", "严四维的旧册被锁在柜里", "严四维锁住闸门", "差役若看住严四维就好了",
    ):
        assert not out_of_custody({1: text, **free}, PEOPLE), text
    for text in ("差役锁拿严四维", "韩敬斋把严四维关进值房", "严四维当夜被关押"):
        assert out_of_custody({1: text, **free}, PEOPLE), text
    assert out_of_custody({1: "宋九被锁在值房", 2: "孟川上台量水"}, PEOPLE), "two names of one person"


def test_the_reader_of_the_plan_is_asked_about_it():
    def route(number: int, goal: str) -> dict:
        return {"number": number, "title": f"第{number}日", "goal": goal, "conflict": "", "turning_point": "", "ending_hook": ""}

    project = {
        "characters": [{"name": "宋九"}],
        "planning": {"master": {"mystery_answers": [{"newcomers": [{"name": "严四维", "identity": "闸房书吏"}]}]}},
    }
    rows = route_rows([route(1, "严四维被差役看住"), route(2, "严四维守着闸门验牌")])
    assert any("第2章又写“严四维守着闸门验牌”" in doubt for doubt in program_doubts(rows, {}, [], set(), project))
