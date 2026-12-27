"""What one chapter hands to the next: the season, what is known, what was meant to be done at once."""
from __future__ import annotations

import asyncio

from app.planning.author_facts import drop_conflicts
from app.planning.reader_tasks import known_before, reader_tasks
from app.planning.service import build_planning_handlers
from app.review.chapter_edits import apply_edits
from app.story.chapter_boundary import closing_note, counted_again, left_hanging, penned_again, without_count
from app.story.chapter_contract import render_contract
from app.story.fact_slips import check_fact_slips
from app.story.matters import render_reckoning
from app.story.season import season_line, season_slips
from app.writing.context_builder import build_prompt
from app.writing.prose import quote_style, same_quotes, without_seam
from app.writing.requests import ChapterActionRequest
from tests.test_plan_facts_and_second_look import _plan, _project

PAST = "孟川六年前想再核一遍读数，晚报二十分钟，同事老梁没能撤下来"
TOLD_ONCE = (
    "窗外鼓停了。\n\n再往下是更沉的一层：六年前他也这样站在观测井边，读数不对，他想再核一遍才报，二十分钟，老梁没能撤下来。"
    "他怕的从来不是错，是开口的时机。"
)


# -- the time of year ---------------------------------------------------------

def test_the_month_says_what_the_weather_is_like():
    assert season_line({}, "定波七年五月初三").startswith("时令：五月，仲夏，天热。") and "冻红的脸" in season_line({}, "五月初三")
    assert "蝉声" in season_line({}, "腊月初八") and "蝉声" in season_line({}, "2031年1月3日")
    # The same number is another month in the old calendar.
    assert "不冷不热" in season_line({}, "2031年5月3日") and season_line({}, "八月十八").endswith("草木照这个写。")
    assert season_line({}, "第三天") == "" == season_line({"premise": "雪山上终年积雪"}, "五月初三")


def test_frost_in_june_is_found_and_a_winter_coat_in_a_chest_is_not():
    cold = "门被推开，进来的人脸冻得发红，嘴里呼出白气：“你还坐得住。”"
    assert [item["said"] for item in season_slips({}, cold + "茶盏里冒着白气。", "五月初三")] == ["冻得"]
    for fine in (
        "箱底压着一件青布棉袍。", "去年腊月塘上结了冰，他冻得直哆嗦。", "他的手像冻僵了一样。", "门闩冻得住谁。", "盐霜浮在泥面上。",
    ):
        assert season_slips({}, fine, "五月初三") == [], fine
    assert season_slips({}, "他穿着棉袍进来。", "六月初一") and season_slips({}, cold, "十月初三") == []
    assert season_slips({}, "窗外蝉声一阵紧过一阵。", "腊月初八") and season_slips({}, cold, "") == []


def test_the_season_reaches_planner_writer_and_critic():
    project = _project(3)
    project["chapters"][3]["story_date"] = "定波七年五月初九"
    assert render_reckoning(project, 3).startswith("时令：五月，仲夏")
    issue, = [item for item in check_fact_slips(project, 3, "他冻得直搓手，嘴里呼出白气。") if item["category"] == "时令不对"]
    assert issue["severity"] == "medium" and issue["evidence"] == ["他冻得直搓手，嘴里呼出白气。"] and "五月，仲夏" in issue["message"]


# -- one kind of marks ----------------------------------------------------------

def test_a_scene_in_other_marks_is_turned_to_those_of_the_book():
    text = "“你去。”\n「从这儿到这儿。」他说，「水走这条线。」\n「他说『不行』，我信。」\n“好。”\n“他说‘好’。”\n“走。”"
    assert same_quotes(text) == (
        "“你去。”\n“从这儿到这儿。”他说，“水走这条线。”\n“他说‘不行’，我信。”\n“好。”\n“他说‘好’。”\n“走。”"
    )
    assert same_quotes("“他说「不」就走。”他笑。“好。”") == "“他说‘不’就走。”他笑。“好。”"
    assert same_quotes("「一」\n“二”\n「三」") == "「一」\n「二」\n「三」" and quote_style("没人说话。") == ""
    # A book in 「」 stays one, whatever a single scene does.
    assert same_quotes("“你去。”“我不去。”", "「") == "「你去。」「我不去。」" and same_quotes("他叫‘老周’。", "「") == "他叫‘老周’。"


def test_a_correction_comes_in_the_marks_of_the_chapter():
    draft = "他抬头。\n“你去。”\n“我不去。”他说。"
    text, applied, problems = apply_edits(draft, [{"n": [1], "from": "P2-S1", "to": "P2-S1", "text": "「你先去。」"}])
    assert applied and not problems and "“你先去。”" in text and "「" not in text


def test_the_next_scene_does_not_take_the_last_step_again():
    last = "孟川没争。他把手上的泥在裤腿上蹭了蹭，退到塘埂上。"
    assert without_seam(last, "孟川退到塘埂上，没走远。塌方处还在掉土。") == "孟川没走远。塌方处还在掉土。"
    for other in ("孟川抬起头，看见天黑了。", "“退到塘埂上，快。”", "他从塘埂上下来，去找钟四娘。"):
        assert without_seam(last, other) == other


# -- what the reader knows already -------------------------------------------------

def test_what_an_earlier_chapter_told_is_not_taught_again():
    project = _project(3)
    lesson = f"{PAST}；此事他没跟任何人说过；宇字塘六十二户盐户出工。"
    assert known_before(project, 3, lesson) == []
    project["chapters"][0]["content"] = TOLD_ONCE
    assert known_before(project, 3, lesson) == [(PAST, 1)]
    chapter = project["chapters"][3]
    chapter |= {"route": {"reader_learns": lesson}, "plan": {"known_before": [PAST]}}
    assert [task.text for task in reader_tasks(project, 3, chapter)] == ["此事他没跟任何人说过", "宇字塘六十二户盐户出工"]
    text = render_contract(chapter)
    assert "不用旁白再讲一遍" in text, "what an ending means is a note to the writer, not a line to be written"
    assert "读者要知道：此事他没跟任何人说过；宇字塘六十二户盐户出工" in text and "老梁" not in text
    # The words of one lesson spread over a whole chapter are no lesson.
    project["chapters"][0]["content"] = "六年前的事他不想。\n\n他再核一遍读数。\n\n门外有人晚报了时辰。\n\n二十分钟后老梁没来。"
    assert known_before(project, 3, lesson) == []


def test_a_lesson_is_known_only_with_whoever_it_names():
    """另半块宇十七牌是废闸闸官半牌，收存人韩敬斋 was 已经知道 four chapters early: without the name three letters were left, too few to look for."""
    project, lesson = _project(3), "那半块旧牌是废闸的牌子，收存人韩敬斋"
    project["characters"].append({"name": "韩敬斋", "aliases": ["韩通判"]})
    project["chapters"][0]["content"] = "“那半块旧牌，是废闸的牌子。”塘丁说，“牌账挂在值房。”"
    assert known_before(project, 3, lesson) == []
    project["chapters"][1]["content"] = "塘丁压低了声音。\n\n“那半块旧牌是废闸的牌子，收存的人是韩通判。”"
    assert known_before(project, 3, lesson) == [(lesson, 2)], "under any of his names"
    # The lead is 他 in the narration, and is not asked for by name.
    assert known_before(project, 3, "孟川六年前想再核一遍读数，晚报二十分钟") == []
    project["chapters"][2]["content"] = TOLD_ONCE
    assert known_before(project, 3, "孟川六年前想再核一遍读数，晚报二十分钟") == [("孟川六年前想再核一遍读数，晚报二十分钟", 3)]


def test_a_chapter_that_is_not_written_yet_has_told_nothing():
    """Whoever plans chapter four by hand before chapter three is written got an error."""
    project = _project(3)
    project["chapters"][0]["content"], project["chapters"][1]["content"] = "", TOLD_ONCE
    assert known_before(project, 3, PAST) == [(PAST, 2)]


# -- how a chapter closes ------------------------------------------------------------

def _closing(*endings: str, days: tuple[str, ...] = ("五月初七", "五月初九", "五月十二", "五月十五")) -> dict:
    project = _project(3)
    for place, ending in enumerate(endings):
        project["chapters"][place]["content"] = f"孟川坐下。\n\n{ending}"
    for chapter, day in zip(project["chapters"], days, strict=True):
        chapter["story_date"] = f"定波七年{day}"
    return project


def test_what_had_to_be_done_at_once_is_not_forgotten_for_three_days():
    project = _closing("他睡下。", "门关上了。", "闸官姓什么，他得赶在那张单子递到韩通判案前问清。")
    line = left_hanging(project, 3)
    assert line.startswith("上一章停在「闸官姓什么，他得赶在那张单子递到韩通判案前问清。」：到今天已经过了3天") and "赶没赶上" in line
    assert left_hanging(project, 1) == "", "nothing was to be done at once"
    project["chapters"][3]["story_date"] = "定波七年五月十三"
    assert left_hanging(project, 3) == "", "the next morning needs no word about the time between"


def test_chapters_do_not_all_close_on_the_same_sums():
    project = _closing(
        "六月三十，四十贯，五十三天。差事丢了，债还不上。", "他把门推上。", "四十贯，六月三十，还有四十八天。袖里七张纸角，值不了半文。",
    )
    again = counted_again(project, 3)
    assert set(again) == {"六月三十", "四十贯", "还剩几天"} and "前几章末尾都在盘账" in closing_note(project, 3)
    assert counted_again(project, 2) == [] and closing_note(project, 2) == ""
    planned = "钟四娘没道谢，孟川只带回几行渗水记录；望潮台仍上不得，四十贯六月三十的期限也在数日子。"
    assert without_count(planned, again) == "钟四娘没道谢，孟川只带回几行渗水记录；望潮台仍上不得。"
    assert without_count("四十贯只剩四十天。", again) == "四十贯只剩四十天。", "a chapter that ends on nothing else keeps it"
    # The day before, the count is the story.
    near = _closing("六月三十就在眼前。", "六月三十，躲不过去。", "六月三十到了。", days=("六月廿六", "六月廿七", "六月廿八", "六月廿九"))
    assert "六月三十" not in counted_again(near, 3)


def test_chapters_do_not_all_close_on_somebody_s_pen():
    project = _closing("塘丁在窄条上添了一行，抬起头。", "豆子吹了一声口哨。", "他左手蘸墨，歪歪地写。")
    assert penned_again(project, 3) == [1, 3] and "第1、3章末了都有人动笔" in closing_note(project, 3)
    assert penned_again(project, 2) == [] and closing_note(project, 2) == "", "once is no habit"
    long_ago = _closing("他写下时辰。" + "门外的人散了。" * 20, "他写下时辰。", "豆子吹了一声口哨。")
    assert penned_again(long_ago, 3) == [], "what counts is what the chapter stops on"


def test_the_plan_takes_all_of_it_up():
    project = _closing(
        TOLD_ONCE + "六月三十，四十贯，五十三天。", "他把门推上。", "四十贯，六月三十，还有四十八天。闸官姓什么，他得赶在单子递上去之前问清。",
    )
    project["chapters"][3]["route"] |= {"reader_learns": f"{PAST}；闸官姓邱。", "ending_hook": "闸官的姓问到了；四十贯六月三十还剩四十五天。"}
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(str(messages[-1]["content"]))
        return _plan(chapter_type="setup"), []

    handlers = build_planning_handlers(
        find_chapter_callback=lambda _book, _id: (3, _book["chapters"][3]),
        indexed_retrieval_callback=lambda *_args: [], structured_completion_callback=completion,
    )
    plan = asyncio.run(handlers.chapter_plan(ChapterActionRequest(
        project=project, chapter_id="next", instruction="", config={"plan_review": False, "plan_facts": False},
    )))
    assert f"{PAST}（第1章讲过）" in asked[0] and "时令：五月，仲夏" in asked[0]
    assert "上一章停在「闸官姓什么" in asked[0] and "前几章末尾都在盘账" in asked[0]
    assert plan["known_before"] == [PAST] and plan["owed"][0].startswith("上一章停在") and plan["ending_hook"] == "闸官的姓问到了。"
    project["chapters"][3]["plan"] = plan
    text = "\n".join(message["content"] for message in build_prompt(project, {
        "project": project, "chapter_id": "next", "mode": "instruction", "instruction": "", "target_words": 1500,
    }).messages)
    assert "前几章末尾都在盘账" in text and "还没有交代：上一章停在" in text and "读者要知道：闸官姓邱" in text


# -- the settings of the book ----------------------------------------------------------

def test_a_part_of_something_is_no_unknown_figure():
    author = "夹层里有半块木牌。另外半块在谁手里，就是谁约他上的台。"
    entry = "木牌一剖两半，另一半在谁手里，就是谁约他上的望潮台。"
    assert drop_conflicts(entry, author) == entry
    # What hangs on a clause that goes, goes with it.
    assert drop_conflicts("塘长三百丈，所以要六十人看。塘上有灯。", "塘上夜里挂灯。") == "塘上有灯。"
