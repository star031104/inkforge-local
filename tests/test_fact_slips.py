"""Offices and clock times that a program can check without a model."""
from __future__ import annotations

import asyncio
import json

from app.planning.opening import author_block
from app.planning.plan_facts import check_plan_facts
from app.planning.volume_checks import volume_scope
from app.review.editorial_policy import accepted_contradictions
from app.story.clock import clock_notes, clock_slips, clock_steps, clock_times, shifted_notes
from app.story.evidence import stable_audit_result
from app.story.fact_slips import check_fact_slips, office_slips


def _project(**extra):
    return {
        "characters": [
            {"name": "宋九", "role": "潮房书手", "aliases": ["九哥"], "active": True},
            {"name": "韩敬斋", "role": "塘务通判，五十一岁", "aliases": ["韩通判"], "active": True},
            {"name": "老周", "role": "更夫", "aliases": [], "active": True},
        ],
        "chapters": [{"id": f"c{number}", "content": "", "plan": {}, "route": {}} for number in range(1, 6)],
        "memory": {}, "planning": {"volumes": []}, "settings": {"base_url": "https://api.example.com"}, **extra,
    }


def test_a_known_person_keeps_the_office_of_the_card():
    draft = "差役递上条子。“韩主事说，旧簿先扣着。”宋书手没接话。韩通判的印就盖在末尾，韩大人的字他认得。"
    issues = check_fact_slips(_project(), 3, draft)
    assert [item["category"] for item in issues] == ["称谓走样"]
    assert "韩主事" in issues[0]["message"] and "韩通判" in issues[0]["suggestion"]
    assert issues[0]["evidence"] == ["“韩主事说，旧簿先扣着。”"]


def test_a_new_office_and_a_stranger_are_no_slips():
    promoted = _project(memory={"timeline": [{"event": "韩敬斋升任知府", "chapter_number": 2}]})
    assert not office_slips(promoted, "韩知府进了门。", "韩敬斋升任知府")
    assert not check_fact_slips(promoted, 3, "韩知府进了门。")
    # 老周 has no surname that could be paired with an office, 李 is nobody of the cast.
    assert not check_fact_slips(_project(), 3, "周围的老书手都不说话，李主事在门外等着。")
    # A slip that was stored as a fact does not excuse the next one.
    stored = _project(memory={"facts": [{"text": "旧簿被韩主事扣在衙门"}]})
    assert check_fact_slips(stored, 3, "韩主事还扣着旧簿。")


def test_two_people_of_one_surname_share_their_offices():
    project = _project()
    project["characters"].append({"name": "韩四", "role": "县衙主事", "aliases": []})
    assert not check_fact_slips(project, 3, "韩主事和韩通判站在一处。")


def test_the_hours_between_all_the_times_of_a_finding_are_counted():
    """未时初 to 未时七刻 is seven quarters, said two readers, and the stick may have burnt slowly.  It burnt until 酉时."""
    steps = clock_steps("香在未时初刻点上，一支只燃四刻，未时七刻的鼓响过，酉时初刻还差两指才烧到头。")
    assert len(steps) == 3 and "未时初刻" in steps[0] and "未时七刻" in steps[0]
    assert "未时七刻" in steps[1] and "酉时初刻" in steps[1] and "未时初刻" in steps[2] and "酉时初刻" in steps[2]
    assert "九刻" in steps[1], "from the drum to the lamps it would have burnt twice over"
    assert len(clock_steps("午时初刻到，未时三刻才敲鼓。")) == 1
    assert clock_steps("未时三刻敲了鼓。") == [] == clock_steps("“未时三刻”，又是未时三刻。") == clock_steps("")
    assert clock_steps("子时、寅时、辰时、午时、申时、戌时都有人看着。") == [], "a list of all the watches of a day compares nothing"


def test_the_distance_may_be_that_of_the_hour_measured_just_before():
    """差十一刻 was right, and the program had it changed into 差六刻: the calendar's hour for another day stood in between."""
    page = "他看了一眼，在窄纸上写：巳时两刻。历上那一行，十八日未时三刻，今日午时五刻，差{}。自身误差两刻。"
    assert clock_slips(page.format("十一刻")) == [] and clock_slips(page.format("六刻")) == []
    assert clock_slips(page.format("三刻"))[0]["fact"] == "未时三刻到午时五刻相差六刻", "it is that of no two of them"
    project = _project()
    alone = "历上那一行，十八日未时三刻，今日午时五刻，差十一刻。"
    assert [item["category"] for item in check_fact_slips(project, 3, alone)] == ["时刻算错"]
    project["chapters"][3]["plan"] = {"hard_facts": ["八月十六涨潮巳时两刻；官历写子时五刻、午时五刻，差十一刻"]}
    assert check_fact_slips(project, 3, alone) == [], "it has been worked out for this chapter beforehand"
    assert check_fact_slips(project, 3, alone.replace("十一刻", "三刻")), "and this has not"


def test_a_wrong_distance_between_two_hours_is_named():
    found = clock_slips("他写的是“辰时末刻与未时三刻差一个时辰有余”。")
    assert [item["right"] for item in found] == ["约两个半时辰"]
    assert not clock_slips("官历写未时三刻。潮头午时三刻就到，早了一个时辰。")
    assert not clock_slips("辰时三刻出门，走了半个时辰，未时三刻才到。")
    # A third time in the sentence leaves open which two are meant.
    assert not clock_slips("头年是未正二刻，次年是未正，可今日卯初就有潮，卯初离未时三刻，隔了足足四个多时辰。")
    # The distance is not the one between the two times of the sentence before.
    assert not clock_slips("卯时三刻涨，辰时二刻平。官颁是卯时初、辰时正。差了一个时辰上下。")
    assert not clock_slips("官历写卯时初。鼓在卯时三刻敲的，比昨日早了一个时辰。")
    assert clock_slips("官历写卯时初，鼓在卯时三刻敲。两者差了一个时辰。")[0]["right"] == "三刻"
    # What a day adds is not how far the two times are apart.
    assert not clock_slips("亥时初，水尺二尺，由五月初三戌时二刻，按潮每日迟约三刻推两日")
    assert not clock_slips("初三是戌时二刻，初五是亥时初，一天迟三刻。")
    assert clock_slips("官历写卯时初。鼓在卯时三刻敲的，晚了两个时辰。")[0]["right"] == "三刻"
    assert clock_notes("辰时末刻封册", "八月十八未时三刻大潮") == ["辰时末刻比未时三刻早约两个半时辰"]


def test_a_distance_from_a_time_that_is_not_on_the_page_is_no_slip():
    """Reported at four, come at six, five quarters before the calendar: the book was told to put a right five back to two."""
    for right in (
        "我报酉时四刻前后，你六十二户撤滩，潮在酉时六刻漫过石槛，晚我报的两刻，比官历早五刻。",
        "我报酉时四刻，潮在酉时六刻，比官历早五刻。", "他报的是酉时四刻。潮酉时六刻才到，比历上写的还早五刻。",
    ):
        assert clock_slips(right) == [], right
    for wrong in ("官历写未时三刻，潮午时初刻就到，比官历早八刻。", "他报酉时四刻。潮在酉时六刻到，比他报的晚五刻。", "酉时四刻报的，酉时六刻才到，晚了五刻。"):
        assert clock_slips(wrong), wrong


def test_a_length_is_read_to_its_last_quarter():
    """早十一刻 was taken for 一刻, and the program told the plan that the book's own figure was wrong."""
    for right in (
        "未时三刻，午时初刻，差十一刻。", "未时三刻，午时初刻，差一个时辰零三刻。", "未时三刻，午时初刻，差一个多时辰。",
        "午时初刻，午时三刻，差两三刻。", "申时六刻，卯时初刻，差四十六刻。", "申时六刻，卯时初刻，差五个时辰零六刻。",
    ):
        assert clock_slips(right) == [], right
    for wrong, right in (
        ("未时三刻，午时初刻，差二十一刻。", "十一刻（一个时辰零三刻）"), ("午时初刻，未时三刻，差两个时辰零三刻。", "十一刻（一个时辰零三刻）"),
        ("申时六刻，卯时初刻，差六十六刻。", "五个时辰零六刻"), ("午时初刻，午时两刻，差了十二刻。", "两刻"),
    ):
        assert [item["right"] for item in clock_slips(wrong)] == [right], wrong
    assert clock_notes("午时初刻", "未时三刻") == ["午时初刻比未时三刻早十一刻（一个时辰零三刻）"]


def test_one_length_said_twice_comes_to_the_same():
    """Told 十一刻（约一个半时辰）, the hero reckoned 差十一刻，一个半时辰 beside a table that says 一个时辰零三刻."""
    for wrong in ("差十一刻，一个半时辰。", "早来一个半时辰（十一刻），谁也没说。", "记的是十一刻，也就是一个半时辰。"):
        assert [(item["said"], item["fact"]) for item in clock_slips(wrong)] == [("一个半时辰", "十一刻合一个时辰零三刻")], wrong
    for right in (
        "差十一刻，合一个时辰零三刻。", "差十一刻，约一个半时辰。", "四十六刻（约六个时辰）。", "早了一个多时辰（十一刻）。", "差八刻，一个时辰。", "差四刻，半个时辰。",
        "一昼夜十二时辰，九十六刻。", "等了两刻，半个时辰，一个时辰。", "差两刻，一个时辰以后再来。", "他走了三刻，一个时辰的路才走一半。",
    ):
        assert clock_slips(right) == [], right
    issue, = check_fact_slips(_project(), 3, "差十一刻，一个半时辰。")
    assert "十一刻合一个时辰零三刻，正文写成“一个半时辰”" in issue["message"] and "差数改成一个时辰零三刻，" in issue["suggestion"]


def test_everyday_words_are_not_read_as_hours():
    assert not clock_times("孩子正要出门，中午初次见面，弟子正在扫地。")
    assert [item[0].text for item in clock_times("卯初，他到了；未正二刻才涨潮。")] == ["卯初", "未正二刻"]


def test_the_planner_gets_the_shifted_hour_ready_made():
    seed = "官颁潮历写着大潮未时三刻到。孟川推出来，真正的大潮会早来一个多时辰。"
    assert shifted_notes(seed) == ["比未时三刻早一个时辰是午时三刻，早两个时辰是巳时三刻"]
    assert "早一个时辰是午时三刻" in author_block(_project(), seed)
    assert "换算" not in author_block(_project(), "一个人走进雨里。")


def test_planned_lines_with_a_wrong_sum_are_asked_for_again():
    scope = volume_scope(_project(), [], {"chapter_start": 1, "chapter_end": 5}, 5, [])
    notes = scope.notes(["宋九推出辰时末刻，与未时三刻差一个时辰，官府不信。"])
    assert len(notes) == 1 and "约两个半时辰" in notes[0]


def test_a_plan_with_a_wrong_office_is_corrected_before_writing():
    seen = []

    async def completion(_settings, messages, **_options):
        seen.append(messages[1]["content"])
        return {"conflicts": [{
            "code": "goal", "quote": "向韩主事讨回旧簿", "fact": "韩敬斋的官职是通判，称呼是“韩通判”",
            "rewrite": "宋九到衙门向韩通判讨回旧簿",
        }]}, []

    plan = {"goal": "宋九到衙门向韩主事讨回旧簿", "conflict": "衙门不给", "turning_point": "", "ending_hook": ""}
    fixed = asyncio.run(check_plan_facts(_project(), 0, plan, completion))
    assert "程序算出来的" in seen[0]
    assert fixed["goal"] == "宋九到衙门向韩通判讨回旧簿"
    assert json.dumps(fixed["review"]["facts"], ensure_ascii=False).count("韩敬斋") == 1


def test_a_passed_chapter_still_gets_its_slips_corrected():
    draft = "韩主事把旧簿扣下了。" + "潮水一层层退下去。" * 20
    local = {"score": 92, "verdict": "pass", "issues": check_fact_slips(_project(), 3, draft)}
    audit = stable_audit_result(draft, {"score": 95, "verdict": "pass", "issues": [], "critic_mode": "focused"}, local)
    assert audit["verdict"] == "pass"
    assert [item["category"] for item in accepted_contradictions(audit)] == ["称谓走样"]
