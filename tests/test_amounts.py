"""Sums a plan pays out have to come from somewhere, and a day that passed between two chapters needs a word."""
from app.planning.amounts import amounts, unearned
from app.planning.read_through import program_doubts, route_rows
from app.story.matters import render_matters

PLAN = {
    1: "廖三拍出借据，四十贯六月三十到期。", 5: "宋九当掉旧匣子，得十七贯。",
    10: "十七贯锁在木屉里，还差二十三贯。", 15: "宋九在门口还清四十贯，廖三撕了借据。",
}


def test_what_is_missing_is_no_income():
    assert amounts("手里十七贯，还差二十三贯，欠了三两银") == [(17, "贯", "十七贯")]


def test_a_sum_that_was_never_earned_is_asked_about():
    [doubt] = unearned(PLAN)
    assert "第 15 章写到还清、凑齐四十贯" in doubt and "第5章十七贯" in doubt
    [doubt] = unearned({**PLAN, 9: "廖三问他凑齐四十贯没有。"})  # talk about it is no payment, the reader sees both
    assert "第 9、15 章写到" in doubt
    assert not unearned({**PLAN, 12: "塘房补发核账的工钱，二十三贯当面点清。"})
    assert not unearned({1: "他还清四十贯，转身出了城。"})  # nothing before the first chapter to add up
    rows = route_rows([{"number": number, "goal": text} for number, text in PLAN.items()])
    assert any("凑齐四十贯" in item for item in program_doubts(rows, {}, [], set()))


def test_a_deadline_nobody_wrote_about_is_pointed_out():
    project = {"chapters": [{}, {}], "memory": {"matters": [{
        "code": "K1", "what": "三日内核清绳结来历", "due": "定波七年六月十一", "status": "open",
        "date": "定波七年六月初八", "chapter_number": 1, "set_chapter": 1,
    }]}}
    assert "那天的结果正文还没有交代" in render_matters(project, 1, "定波七年六月廿四")
    assert "没有交代" not in render_matters(project, 1, "定波七年六月初九")
    project["memory"]["matters"][0]["date"] = "定波七年六月十二"  # written about since
    line = render_matters(project, 1, "定波七年六月廿四")
    assert "已经过期 13 天" in line and "没有交代" not in line
