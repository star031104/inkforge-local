"""Dates, distances, deadlines and unfinished work are counted by the program."""
from __future__ import annotations

import asyncio

import pytest

from app.planning.plan_facts import check_plan_facts
from app.storage.schema.project import ensure_project_defaults
from app.story.calendar import days_outside, exact_day, find_dates, later_day, leading_date, names_day, parse_story_dates
from app.story.clock import clock_notes, clock_orders
from app.story.day_count import correct_day_counts, day_names, day_slips, day_table, han_number, read_number
from app.story.deadlines import countdown_doubts, deadlines_set
from app.story.fact_slips import check_fact_slips
from app.story.matters import apply_matter_updates, heard_since, matter_states, open_matters, render_matters, render_reckoning, unsaid
from app.story.memory_extraction import MEMORY_STAGES, build_stage_inputs, extract_staged_memory
from app.story.recalls import recall_sentences, render_recalls


def _chapter(number: int, date: str = "", content: str = "", **extra) -> dict:
    return {"id": f"c{number}", "title": f"第{number}章", "story_date": date, "content": content, **extra}


def _project(chapters: list[dict], **extra) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "chapters": chapters,
        "characters": [
            {"id": "a", "name": "宋九", "role": "潮房书手", "description": "二十三岁。"},
            {"id": "b", "name": "钟四娘", "role": "段长", "description": "不识字。"},
        ],
        "planning": {"fixed_dates": [{"date": "定波七年八月十八", "event": "大潮"}, {"date": "六月三十", "event": "赌债到期"}]},
        **extra,
    })


# -- calendar ---------------------------------------------------------------

def test_dates_are_found_with_their_place_and_counted_on():
    text = "六月三十只剩三十一天，八月初他还要去塘上"
    found = [(date.month, date.day, date.exact, text[start:end]) for date, start, end in find_dates(text)]
    assert found == [(6, 30, True, "六月三十"), (8, 3, False, "八月初")]
    assert leading_date("八月初，崔守拙开口说出实情") == "八月初"
    assert leading_date("他写明是定波四年八月十七决的口") == "", "a date in the middle does not date the line"
    assert later_day("定波七年七月廿六", 3) == "七月廿九" and later_day("五月廿六", 5) == "六月初一"
    assert later_day("2031-05-30", 2) == "2031-06-02" and later_day("5月30日", 1) == "6月1日"
    assert later_day("五月中旬", 3) == "" and later_day("无日期", 3) == ""
    assert later_day("冬月廿九", 3) == "腊月初二" and later_day("十一月廿九", 3) == "十二月初二"


@pytest.mark.parametrize("text, day, written", [
    ("六月三十一早，他堵在门口", 30, "六月三十"), ("五月初十一大早就到了", 10, "五月初十"), ("六月三十一夜没合眼", 30, "六月三十"),
    ("五月三十一日上午", 31, "五月三十一日"), ("六月二十一早", 21, "六月二十一"), ("五月十一早", 11, "五月十一"),
])
def test_the_morning_after_the_day_is_not_part_of_its_number(text, day, written):
    (found, start, end), = find_dates(text)
    assert (found.day, text[start:end]) == (day, written)


def test_a_period_has_a_first_and_a_last_day():
    assert days_outside("定波七年七月二十", "八月初") == -11 and days_outside("八月初五", "八月初") == 0
    assert days_outside("八月十三", "八月初") == 3 and days_outside("不明", "八月初") is None
    assert exact_day("定波七年五月中旬", 15) == "定波七年五月十五" and exact_day("2031年5月", 9) == "2031年5月9日"


# -- distances in a sentence -------------------------------------------------

@pytest.mark.parametrize("value, word", [(9, "九"), (10, "十"), (22, "二十二"), (31, "三十一"), (105, "一百零五"), (118, "一百一十八")])
def test_numbers_are_written_and_read_back(value, word):
    assert han_number(value) == word and read_number(word) == value


def test_a_wrong_distance_to_a_named_day_is_found_and_corrected():
    today = "定波七年六月初八"
    wrong = day_slips("他算了算，六月三十只剩三十一天，钱还没有着落。", today)
    assert [(item["said"], item["right"], item["day"]) for item in wrong] == [("三十一天", "二十二天", "六月三十")]
    assert correct_day_counts("六月三十只剩三十一天，他慌了", today) == "六月三十只剩二十二天，他慌了"
    assert correct_day_counts("离八月十八，只有十天了", today) == "离八月十八，只有七十天了"
    for fine in (
        "六月三十只剩二十二天。", "离八月十八还有七十来天。", "六月三十前十天要交册。", "六月三十剩下的三天他不敢想。",
        "他等了三十一天。", "六月初一已经过了七天。",
    ):
        assert day_slips(fine, today) == [], fine
    assert day_slips("六月三十只剩三十一天。", "六月中") == [], "without an exact day nothing is counted"
    for start in ("今日五月初三，还有五十七天。", "眼下五月初三，还剩五十七天。", "已是五月初三，只剩五十七天。", "五月初三，还有五十七天。"):
        assert day_slips(start, "定波七年五月初三") == [], "the count starts on that day"
    assert day_slips("离五月初三还有五十七天。", "定波七年五月初三"), "but a distance to today is wrong"
    assert correct_day_counts("离五月初三还有五十七天", "定波七年五月初三") == "离五月初三还有五十七天", "nobody writes 零天"


def test_a_distance_between_two_named_days_is_no_distance_from_today() -> None:
    today = "定波七年五月初三"
    line = "官历载八月十八大潮未时三刻到；六月三十廖三收四十贯，距五月初三57天。"
    assert day_slips(line, today) == [] and correct_day_counts(line, today) == line
    assert correct_day_counts("六月三十收账，距五月初三三十天。", today) == "六月三十收账，距五月初三五十七天。"
    assert day_slips("六月三十收账，距五月初三五十七天。", "定波七年六月初八") == []
    assert day_slips("六月初一说定，六月三十只剩五十天。", "定波七年六月初八"), "true from neither day"


def test_how_long_a_thing_lasts_is_no_distance_from_today() -> None:
    """连测到五月廿八满十五日 is counted from the day it began; ten days in, the program made 满五日 of it."""
    today = "定波七年五月廿三"
    for line in ("连测到五月廿八满十五日。", "他要一直守到五月廿八，共十五天。", "这活做到五月廿八是十五天。"):
        assert day_slips(line, today) == [] and correct_day_counts(line, today) == line
    for wrong in ("到五月廿八还有十五天。", "到五月廿八只剩十五天了。", "离五月廿八十五天。"):
        assert [item["right"] for item in day_slips(wrong, today)] == ["五天"], wrong


def test_the_table_lists_named_days_from_today():
    table = day_table("定波七年六月初八", ["六月三十要还钱", "六月初三他抄完了四月"], [("八月十八", "大潮")])
    assert table.splitlines() == [
        "今天是定波七年六月初八。", "- 八月十八（大潮）：还有 70 天", "- 六月三十：还有 22 天", "- 六月初三：5 天前",
    ]


def test_two_clock_times_are_put_in_order():
    assert clock_notes("辰时末刻封册", "八月十八未时三刻大潮") == ["辰时末刻比未时三刻早约两个半时辰"]
    assert clock_orders("鼓是卯时三刻敲的，历上写卯时。差了一刻。") == ["卯时三刻比卯时晚约三刻"]
    assert clock_orders("他卯时起身，辰时出门。") == [], "nothing is compared here"


# -- deadlines in a plan -----------------------------------------------------

def test_a_countdown_must_fit_a_deadline_set_before():
    rows = [
        (25, "定波七年七月廿六", "韩敬斋限他三日内补全来历"),
        (26, "定波七年七月廿九", "补注来历的期限也只剩两天"),
        (27, "定波七年八月初一", "离大潮只剩十七天"),
    ]
    assert [(item.number, item.due) for item in deadlines_set(rows)] == [(25, "七月廿九")]
    doubts = countdown_doubts(rows, [("八月十八", "大潮")])
    assert len(doubts) == 1 and doubts[0].startswith("第26章") and "七月廿九到期" in doubts[0]
    fine = [rows[0], (26, "定波七年七月廿七", "期限只剩两天")]
    assert countdown_doubts(fine) == []
    assert "前面没有定过期限" in countdown_doubts([(3, "五月初六", "只剩四天了")])[0]


# -- unfinished work ---------------------------------------------------------

def _settle(memory: dict, chapter: dict, number: int, *matters: dict) -> list[str]:
    content = chapter["content"]
    return apply_matter_updates(memory, chapter, number, {"matters": list(matters)}, lambda quote: (str(quote), str(quote) in content))


def test_matters_keep_their_code_their_day_and_their_progress():
    memory: dict = {}
    first = _chapter(5, "定波七年六月十五", "韩敬斋说四日后验簿搬册。官靴人第三夜又来。四月抄完了。")
    assert _settle(
        memory, first, 5,
        {"what": "搬走十七册旧簿", "who": "宋九", "to": "韩敬斋", "days": 4, "progress": "一册没动", "evidence": "四日后验簿搬册"},
        {"what": "官靴人夜夜来塘上", "count": "3", "evidence": "官靴人第三夜又来"},
        {"what": "抄四月的旧簿", "progress": "四月抄完", "status": "done", "evidence": "四月抄完了"},
        {"what": "没有依据的事", "evidence": "正文里没有这句"},
    ) == ["“没有依据的事”的期限或进度缺少可核验正文证据，未写入"]
    states = matter_states(memory)
    assert states["K1"]["due"] == "六月十九" and states["K3"]["status"] == "done"

    later = _chapter(6, "定波七年六月廿五", "十六册已经捆好，只等船。")
    _settle(memory, later, 6, {"id": "K1", "what": "", "progress": "捆好十六册", "evidence": "十六册已经捆好"})
    assert _settle(memory, later, 6, {"id": "K1", "progress": "捆好十六册", "evidence": "十六册已经捆好"}) == []
    assert len([item for item in memory["matters"] if item["chapter_number"] == 6]) == 1, "settling again replaces"
    kept = matter_states(memory)["K1"]
    assert kept["what"] == "搬走十七册旧簿" and kept["due"] == "六月十九" and kept["set_chapter"] == 5

    project = _project([_chapter(number) for number in range(1, 5)] + [first, later, _chapter(7, "定波七年六月廿六")], memory=memory)
    lines = render_matters(project, 6, "定波七年六月廿六")
    assert "搬走十七册旧簿（第5章，定波七年六月十五定下；宋九来办，韩敬斋在等）；六月十九到期，已经过期 7 天，那天怎么样前面已经写过；到第6章：捆好十六册" in lines
    assert "数到第 3，照每天都算，今天是第 14" in lines and "抄四月的旧簿" not in lines
    assert "已经过期" not in render_matters(project, 5, "定波七年六月十五"), "chapter 6 does not see its own result"
    assert open_matters(project, 25) and all(item.get("due") for item in open_matters(project, 25)), "quiet ones drop out"


def test_a_day_agreed_on_chapters_ago_comes_back_when_it_is_near_and_is_asked_about_when_it_is_gone():
    """当众验牌, set in one chapter for a day four chapters later, had been pushed off the list by a dozen newer things."""
    box = {
        "code": "K1", "what": "当众验木匣", "who": "程监院", "to": "顾平", "due": "八月十三", "progress": "木匣仍由顾平收着", "status": "open",
        "date": "定波七年八月初七", "chapter_number": 2, "set_chapter": 2, "set_date": "定波七年八月初七",
    }
    newer = [
        {"code": f"K{number}", "what": f"第{number}桩零碎差事", "status": "open", "date": "定波七年八月十一", "chapter_number": 4}
        for number in range(2, 16)
    ]
    days = ("初五", "初七", "初九", "十一", "十二", "十四", "十五", "十六", "十七", "十八")
    project = _project([_chapter(number, f"定波七年八月{day}") for number, day in enumerate(days, start=1)], memory={"matters": [box, *newer]})

    assert open_matters(project, 4)[0]["code"] == "K1", "it falls due tomorrow"
    assert "K1" not in {item["code"] for item in open_matters({**project, "memory": {"matters": [{**box, "due": "九月初一"}, *newer]}}, 4)}
    for index in (5, 6):
        assert open_matters(project, index)[0]["code"] == "K1"
        assert "当众验木匣" in render_matters(project, index, f"定波七年八月{days[index]}").split("本章要带一句")[0]
        assert [line.partition("：")[0] for line in unsaid(project, index, {"顾平"})] == ["当众验木匣"], "nobody has said what came of it"
    assert not unsaid(project, 9, {"顾平"}), "so long after its day nobody waits for a word about it"
    assert "K1" not in {item["code"] for item in open_matters(project, 9)}


def test_what_the_chapters_since_say_of_it_is_handed_over_with_the_question():
    """A plan made up an outcome, 牌上旧水痕与私记合, for a plate the reader had seen held against its slip a day later."""
    chapters = [_chapter(number, f"定波七年八月{day}", summary=text) for number, day, text in (
        (1, "初七", "主管定下初九当众验宇十七木匣的封条。"), (2, "初九", "顾平守着门，没有出去"),
        (3, "初十", "顾平把宇十七木匣的封条对上旧签，缺口正合；掌柜锁柜走了。顾平去看水"), (4, "十一", "主管取出宇十七木匣，只记待查"), (5, "十二", "")
    )]
    box = {
        "code": "K1", "what": "初九当众验宇十七木匣", "who": "主管", "to": "顾平", "due": "八月初九", "progress": "", "status": "open",
        "date": "定波七年八月初七", "chapter_number": 1, "set_chapter": 1, "set_date": "定波七年八月初七",
    }
    project = _project(chapters, memory={"matters": [box]})
    [line] = unsaid(project, 4, {"顾平"})
    assert line.endswith("那天以后前文里和它有关的：第3章，顾平把宇十七木匣的封条对上旧签，缺口正合；第4章，主管取出宇十七木匣，只记待查。写的结果要和这些合得上")
    assert "第3章，顾平把宇十七木匣的封条对上旧签" in render_matters(project, 4, "定波七年八月十二")
    assert "那天以后前文里" not in unsaid(project, 2, {"顾平"})[0], "nobody has said a word of it yet"
    assert heard_since(project, 1, box) == ""


def _stretch(**extra) -> dict:
    return {
        "code": "K4", "what": "每天涨潮时上台听鼓，连测十五日", "who": "孟川", "to": "崔守拙", "due": "定波七年五月廿八", "status": "open",
        "progress": "已测一回", "date": "定波七年五月十三", "chapter_number": 1, "set_chapter": 1, "set_date": "定波七年五月十三", "count": 0, **extra,
    }


def test_daily_work_whose_last_day_is_past_and_told_is_over():
    """64 days late, said every plan, and one chapter told the reader of a stretch gone wrong that nobody had heard of."""
    days = ["定波七年五月十三", "定波七年五月十八", "定波七年六月初二", "定波七年八月初二"]
    project = _project([_chapter(number, day) for number, day in enumerate(days, start=1)], memory={"matters": [_stretch()]})
    assert "连测十五日" in render_matters(project, 1, days[1]), "its days are not over yet"
    assert "那天的结果正文还没有交代" in render_matters(project, 2, days[2]), "the fifteenth day came, and no page has said what it brought"
    project["memory"]["matters"].append(_stretch(date=days[2], chapter_number=3, progress="十五天测满，记在册子里"))
    assert "连测十五日" not in render_matters(project, 3, days[3]) and "连测十五日" not in render_matters(project, 3, days[3], codes=True)
    assert unsaid(project, 3, {"孟川"}) == []
    # A debt is no work for every day: it is late until somebody has paid.
    project["memory"]["matters"] = [_stretch(code="K5", what="还廖三四十贯", date=days[2], chapter_number=3, progress="没有还，利钱照加")]
    assert "已经过期 64 天，那天怎么样前面已经写过；到第3章：没有还，利钱照加" in render_matters(project, 3, days[3])


def test_a_key_that_nobody_spoke_of_again_is_not_owed_for_ever():
    """Twelve chapters after 酉时前还钥匙 a plan was told to say what had come of it, and made up that he had it still."""
    days = [f"定波七年七月{day}" for day in ("二十", "廿二", "廿三", "廿五", "廿六", "廿九")]
    key = _stretch(code="K9", what="值房钥匙限酉时前还给邬书手", due="定波七年七月二十酉时", date=days[0], set_date=days[0], progress="")
    project = _project([_chapter(number, day) for number, day in enumerate(days, start=1)], memory={"matters": [key]})
    for index in (1, 3):
        assert "本章要带一句" in render_matters(project, index, days[index]), "the chapters that come next still say what became of it"
    late = render_matters(project, 5, days[5])
    assert "已经过期 9 天，正文一直没有再说起：这一章用不着它就不提" in late and "本章要带一句" not in late
    project["memory"]["matters"] = [key | {"what": "还廖三四十贯"}]
    assert "本章要带一句" in render_matters(project, 5, days[5]), "forty strings of cash are not forgotten by anybody"


def test_whoever_settles_a_chapter_sees_every_open_matter():
    """What never stood on the list of twelve was never closed: five pages were owed long after all of them were handed in."""
    matters = [{"code": f"K{number}", "what": f"第{number}件差事", "status": "open", "chapter_number": number, "set_chapter": number} for number in range(1, 9)]
    matters += [{**item, "code": f"K{number + 8}", "what": f"另一件事{number}"} for number, item in enumerate(matters, start=1)]
    project = _project([_chapter(number) for number in range(1, 10)], memory={"matters": matters})
    assert len(render_matters(project, 8, "").split("\n")) == 12
    assert len(render_matters(project, 8, "", codes=True).split("\n")) == 16


def test_one_debt_is_not_entered_twice():
    """还四十贯 for the collector and 还赌坊四十贯 for the house stood side by side in every plan, both due on the last of June."""
    memory: dict = {}
    first, later = _chapter(1, "定波七年五月初三", "六月三十，四十贯。"), _chapter(4, "定波七年五月初九", "赌坊那四十贯，六月三十。先抄十册，再搬十册。")
    _settle(memory, first, 1, {"what": "还廖三的四十贯", "to": "廖三", "due": "六月三十", "evidence": "六月三十，四十贯"})
    _settle(
        memory, later, 4,
        {"what": "欠赌坊四十贯，要还清", "to": "赌坊", "due": "六月三十", "progress": "借据押着", "evidence": "赌坊那四十贯"},
        {"what": "把旧簿搬进后库", "due": "六月三十", "evidence": "再搬十册"}, {"what": "抄十册旧簿", "evidence": "先抄十册"}, {"what": "搬十册旧簿", "evidence": "再搬十册"},
    )
    states = matter_states(memory)
    assert [states[code]["what"] for code in states] == ["欠赌坊四十贯，要还清", "把旧簿搬进后库", "抄十册旧簿", "搬十册旧簿"]
    assert states["K1"]["set_chapter"] == 1 and states["K1"]["progress"] == "借据押着", "the old one goes on"


def test_who_waits_is_named_once_and_nobody_waits_for_himself():
    memory: dict = {}
    chapter = _chapter(3, "定波七年六月初一", "他答应去问陶料的事。他自己也想查清那块牌。")
    _settle(memory, chapter, 3,
            {"what": "问陶料何时拨", "who": "孟川来办", "to": "钟四娘在等", "evidence": "他答应去问陶料的事"},
            {"what": "查清那块牌", "who": "孟川", "to": "孟川在等", "evidence": "他自己也想查清那块牌"})
    lines = render_matters(_project([chapter, chapter, chapter, _chapter(4, "定波七年六月初二")], memory=memory), 3, "定波七年六月初二")
    assert "定下；孟川来办，钟四娘在等）" in lines and "查清那块牌（第3章，定波七年六月初一定下；孟川来办）" in lines


def test_only_nights_and_days_count_on_by_themselves():
    memory: dict = {}
    chapter = _chapter(7, "定波七年五月十二", "这十七册，今日入箱上锁。八月缺三页，签上写明。他守到第三夜。")
    assert _settle(
        memory, chapter, 7,
        {"what": "旧簿封箱上锁", "count": 17, "progress": "十七册已经入箱", "evidence": "这十七册，今日入箱上锁"},
        {"what": "旧簿缺了三页", "count": 3, "evidence": "八月缺三页"},
        {"what": "在台上守夜", "count": 3, "evidence": "他守到第三夜"},
        {"id": "K9", "status": "same"},
    ) == []
    assert [item["count"] for item in memory["matters"]] == [0, 0, 3]
    memory["matters"][0]["count"] = 17  # written by an earlier version
    project = _project([_chapter(number) for number in range(1, 7)] + [chapter, _chapter(8, "定波七年五月廿二")], memory=memory)
    lines = render_matters(project, 7, "定波七年五月廿二").splitlines()
    assert ["照每天都算" in line for line in lines] == ["守夜" in line for line in lines]
    assert "今天是第 13" in next(line for line in lines if "守夜" in line)


@pytest.mark.parametrize(("what", "progress", "today", "said"), [
    # 初六做到两夜，初九：初六、初七、初八三夜没有交代。
    ("每夜翻墙到墙根测三组水位", "已测两夜六组", "定波七年五月初九", "中间这几夜做没做，正文没有交代：这一章用不着它就不必提，要用就写明是照做了，最多做到第 5 夜"),
    ("天天去码头问船", "还没有消息", "定波七年五月初九", "中间这几天做没做，正文没有交代：这一章用不着它就不必提，要用就写明是照做了，还是断了"),
    # 有个头的事，读者等着看做到哪里。
    ("每夜测水位，要够十五夜", "还差十三夜", "定波七年五月初九", "本章要带一句，是照做了，还是断了"),
    # 昨天才写过，今天不必再提。
    ("每夜翻墙到墙根测三组水位", "已测两夜六组", "定波七年五月初七", ""),
    # 不是每天都要做的事。
    ("把十七册旧簿搬走", "搬了两天，搬完九册", "定波七年五月初九", ""),
])
def test_work_of_every_night_asks_what_became_of_the_nights_nobody_wrote(what, progress, today, said):
    memory: dict = {}
    chapter = _chapter(3, "定波七年五月初六", "两夜偷测，六组数。")
    assert _settle(memory, chapter, 3, {"what": what, "progress": progress, "count": 0, "evidence": "两夜偷测，六组数"}) == []
    line = render_matters(_project([_chapter(1), _chapter(2), chapter, _chapter(4, today)], memory=memory), 3, today)
    assert said in line and ("正文没有交代" in line) == bool(said)


def test_a_job_without_an_end_is_no_debt_to_the_reader():
    """In every chapter a clerk counted his fair copies aloud, from 第二十一张 to 第四十一张: he had been asked for it each time."""
    row = {
        "code": "K1", "who": "宋九", "to": "邬书手", "due": "", "progress": "交到第三十一张", "count": 0, "status": "open", "set_chapter": 3,
        "set_date": "定波七年五月十三", "date": "定波七年六月十三", "chapter_number": 7, "source_chapter_id": "c7", "evidence": "原句",
    }
    chapters = [_chapter(number) for number in range(1, 8)] + [_chapter(8, "定波七年六月廿三")]
    for what, owed in (("每天照官历抄清页交上", 0), ("每天照官历抄清页，连抄六十天", 1), ("每夜数一遍台阶", 0)):
        for count in (0, 7):
            day = {"count": count, "progress": "做到第七天"} if count else {}
            project = _project(chapters, memory={"matters": [{**row, "what": what, **day}]})
            asked = unsaid(project, 7, {"宋九"})
            assert len(asked) == owed and "上一次写到" not in "".join(asked), (what, count)
            line = render_matters(project, 7, "定波七年六月廿三")
            assert ("本章要带一句" in line) == bool(owed) and ("今天是第 17" in line) == bool(count), "whoever does mention it has the number"


@pytest.mark.parametrize(("what", "due", "today", "day", "told"), [
    # 十三定下，十四动手，廿八满十五天。
    ("每天下台看水，连测十五日", "定波七年五月廿八", "定波七年五月廿三", "一共 15 天，今天是第 10 天", "今天就是第 10 天"),
    # 定下的当天就动手，廿七满十五天。
    ("每天下台看水，一共十五天", "定波七年五月廿七", "定波七年五月廿三", "一共 15 天，今天是第 11 天", "今天就是第 11 天"),
    # 日子和天数对不上：不替它数。
    ("每天下台看水，连测十五日", "定波七年六月初八", "定波七年五月廿三", "", ""),
])
def test_a_stretch_with_a_number_and_an_end_says_which_day_of_it_this_is(what, due, today, day, told):
    """Left to count by themselves, the plan had 连测十五日, 第十一回 and 还差五日 in one chapter."""
    memory = {"matters": [{
        "code": "K1", "what": what, "who": "宋九", "to": "", "due": due, "progress": "连测十五日的话没对谁说", "count": 0, "status": "open",
        "set_chapter": 3, "set_date": "定波七年五月十三", "date": "定波七年五月十三", "chapter_number": 3, "source_chapter_id": "c3", "evidence": "原句",
    }]}
    project = _project([_chapter(1), _chapter(2), _chapter(3, "定波七年五月十三", "一"), _chapter(4, today)], memory=memory)
    line = render_matters(project, 3, today)
    asked = unsaid(project, 3, {"宋九"})
    assert day in line and ("一共" in line.partition("）；")[2]) == bool(day)
    assert told in line and "最多做到" not in line, "what there is to be in the end has not been done yet"
    assert len(asked) == 1 and day in asked[0] and "中间几天照做了还是断了" in asked[0]
    # 五月十三那晚已经听过一回：第十一回，还差五天，两个数各有各的数法。
    both = "做完今天还差 5 天（从定下的第二天数起；定下那天要是也做过一回，连它数今天是第 11 回，两种数法不要混在一句里）"
    assert (both in line and both in asked[0]) == day.endswith("第 10 天") and ("做完今天还差 4 天" in line) == day.endswith("第 11 天")


def test_every_old_matter_is_answered_for_and_none_pushes_out_a_new_one():
    stage = next(item for item in MEMORY_STAGES if item.name == "matters")
    old = [{"id": f"K{number}", "status": "same"} for number in range(1, 9)]
    changed = [{"id": f"K{number}", "status": "done", "evidence": "原句"} for number in range(9, 13)]
    new = [{"id": "", "what": f"第{number}件新事"} for number in range(7)]

    async def completion(*_args, **_options):
        return {"matters": [*old, *new, *changed]}, []

    result = asyncio.run(extract_staged_memory({}, "S", {}, completion=completion, only=["matters"]))
    assert [item["id"] for item in result["matters"]] == ["K9", "K10", "K11", "K12", "", "", "", "", ""]
    assert '"status":"same"' in stage.schema.format(**stage.caps)


@pytest.mark.parametrize(("today", "before", "said"), [
    ("定波七年八月十四", "定波七年八月十二", "“昨天”“昨夜”说的是八月十三；上一章（第4章，定波七年八月十二）是前天，那天夜里叫“前夜”。"),
    ("定波七年六月初三", "定波七年五月廿三", "“昨天”“昨夜”说的是六月初二；上一章（第4章，定波七年五月廿三）已经过去 10 天，那一章的事不说“昨天”“昨夜”。"),
    ("定波七年八月初一", "定波七年七月廿九", "“昨天”“昨夜”说的是上个月最后一天；上一章（第4章，定波七年七月廿九）是前天，那天夜里叫“前夜”。"),
    ("定波七年八月十三", "定波七年八月十二", ""), ("定波七年八月十二", "定波七年八月十二", ""), ("八月初", "五月初三", ""), ("定波七年八月十二", "", ""),
])
def test_yesterday_is_not_always_the_last_chapter(today, before, said):
    assert day_names(today, before, "第4章") == said


def test_whoever_checks_the_plan_is_shown_where_it_says_yesterday():
    """The last chapter ended on the twelfth, this one is on the fourteenth, and the guard asked who had been talking in the room 昨夜."""
    project = _project([
        _chapter(1, "定波七年八月十二", "天黑以后，塘丁隔着门问屋里谁在说话。" * 20), _chapter(2, "定波七年八月十四", "", route={"goal": "取签"}, plan={}),
    ], settings={"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"})
    plan = {"goal": "取签", "opening_beat": "塘丁拦在门口，问昨夜屋里谁说话", "must_keep": ["昨日廖三来取过册子"], "stake": "取不到签", "scenes": []}
    seen = []

    async def reader(_settings, messages, **_options):
        seen.append(messages[-1]["content"])
        return {"conflicts": [{
            "code": "opening_beat", "quote": "昨夜屋里谁说话", "fact": "是前天，那天夜里叫“前夜”", "rewrite": "塘丁拦在门口，问前夜屋里谁说话",
        }]}, []

    checked = asyncio.run(check_plan_facts(project, 1, plan, reader))
    assert "【说“昨天、昨夜、前夜”的几行" in seen[0] and "\n[opening_beat][keep1]\n" in seen[0] + "\n"
    assert checked["opening_beat"] == "塘丁拦在门口，问前夜屋里谁说话" and checked["must_keep"] == ["昨日廖三来取过册子"]
    assert "“昨天”“昨夜”说的是八月十三" in render_reckoning(project, 1, "")
    project["chapters"][0]["story_date"] = "定波七年八月十三"
    asyncio.run(check_plan_facts(project, 1, plan, reader))
    assert "【说“昨天、昨夜、前夜”的几行" not in seen[1] and "说的是" not in render_reckoning(project, 1, "")


def test_the_reckoning_reaches_the_extractor_and_every_reader():
    memory = {"matters": [{
        "code": "K1", "what": "还廖三四十贯", "who": "宋九", "to": "廖三", "due": "六月三十", "progress": "还了六贯", "count": 0,
        "status": "open", "set_chapter": 1, "set_date": "定波七年五月初三", "date": "定波七年五月初三", "chapter_number": 1,
        "source_chapter_id": "c1", "evidence": "原句",
    }]}
    project = _project([_chapter(1, "定波七年五月初三", "一"), _chapter(2, "定波七年六月初八", "二")], memory=memory)
    text = render_reckoning(project, 1, "五月廿五定下的日子")
    assert "今天是定波七年六月初八。" in text and "六月三十（赌债到期）：还有 22 天" in text
    assert "第1章）：35 天前" in text and "还廖三四十贯" in text and "六月三十到期，还有 22 天" in text
    _shared, blocks = build_stage_inputs(project, 1, "正文")
    assert "[K1]" in blocks["matters"] and "matters" in [stage.name for stage in MEMORY_STAGES]


def test_prose_and_plan_get_the_right_number_of_days():
    project = _project([
        _chapter(1, "定波七年六月初七", "宋九抄完四月的簿子。" * 30),
        _chapter(2, "定波七年六月初八", "", route={"goal": "凑钱"}, plan={}),
    ], settings={"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"})
    draft = "宋九数了数，六月三十只剩三十一天。" + "他把钱袋收好。" * 20
    issues = check_fact_slips(project, 1, draft)
    assert any("天数算错" in str(item.get("category")) and "二十二天" in item["message"] for item in issues), issues

    async def silent(*_args, **_options):
        return {"conflicts": []}, []

    plan = {"goal": "凑钱", "hard_facts": ["六月三十只剩三十一天"], "scenes": []}
    checked = asyncio.run(check_plan_facts(project, 1, plan, silent))
    assert checked["hard_facts"] == ["六月三十只剩二十二天"]
    assert "天数由程序算出" in checked["review"]["facts"][0]["fact"]


# -- callbacks ---------------------------------------------------------------

def test_a_callback_is_shown_next_to_the_closest_earlier_text():
    earlier = "钟四娘坐在塘埂上，把绳子摊在膝上，一个结一个结地数。她问他图什么。" + "风从塘上吹过来。" * 10
    draft = "上回在塘埂上，我问你八月十八大潮哪天来，你没答。宋九没有说话。昨夜那盏灯是谁挂上去的，他还记得？"
    names = {"宋九", "钟四娘"}
    assert [text[:4] for _unit, text in recall_sentences(draft, names)][0] == "上回在塘"
    text = render_recalls(_project([_chapter(1, content=earlier), _chapter(2)]), 1, draft)
    assert "上回在塘埂上，我问你八月十八大潮哪天来" in text and "第1章原文：" in text
    assert render_recalls(_project([_chapter(1)]), 0, draft) == ""
    assert parse_story_dates("八月十八")[0].exact


def test_a_day_is_spoken_of_by_its_place_in_the_month():
    thirteenth, sixth = parse_story_dates("八月十三")[0], parse_story_dates("七月廿六")[0]
    assert all(names_day(text, thirteenth) for text in ("定波七年八月十三，验牌", "十三日验牌", "十三那天没验成", "十三夜里"))
    assert not any(names_day(text, thirteenth) for text in ("九月十三日", "二十三日", "十三个人", "十三刻", "十四日验牌", ""))
    assert names_day("廿六夜那卷纸", sixth) and names_day("二十六日清早", sixth) and names_day("初五交的", parse_story_dates("八月初五")[0])
