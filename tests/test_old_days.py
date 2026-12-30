"""The lead remembers something else every time, and what he remembers stands on his card."""
from __future__ import annotations

import asyncio
import re

import pytest

from app.io.github_backup_layout import _character_files
from app.planning import prompts
from app.planning.old_days import ENOUGH, WANTED, run_out, stock_old_days
from app.planning.reader_tasks import reader_tasks
from app.story.anchors import (
    anchor_due,
    anchor_task,
    past_due,
    past_note,
    past_task,
    render_quiet_anchors,
    sides_given,
)
from app.story.old_days import EVERY_DAY, OLD_MATTER, Side, not_given, old_days, side_in
from app.review.tightening import _forgotten
from tests.test_plan_facts_and_second_look import _plan, _project

PAST = "六年前他晚报了二十分钟，老梁没能撤下来"
MUG = "从前：值班室窗台上那只搪瓷杯，杯口磕掉一块瓷，他总避着那一边喝（喝水的时候）"
STAIRS = "从前：上水尺的铁梯子第三级松了，他每回都跨过去（上台阶）"
COAT = "旧事：老梁把雨衣递给他，说你先记数，我去看看缆绳（下大雨）"
RADIO = "旧事：对讲机的红灯一直亮着，他后来看见红的小灯就要数一遍（夜里点灯）"


def _book(count: int = 9, *, before: str = "", told: dict[int, str] | None = None) -> dict:
    """A man from a tide station who woke up as somebody's clerk."""
    project = _project(count)
    project["production_spec"] = "孟川，海边潮位站的观测员。他醒来时成了潮房的书手宋九，欠赌坊四十贯。"
    project["characters"][0].update(
        name="孟川", role="主角", importance="main", aliases=["宋九"], secrets=PAST, before=before,
        description="孟川三十七岁，在海边潮位站干了十四年。他醒来时成了书手宋九，欠赌坊四十贯。",
    )
    project["planning"]["master"]["reader_anchors"] = [{"text": "他原在潮位站干了十四年", "words": ["潮位站"]}]
    for number, text in (told or {}).items():
        project["chapters"][number - 1]["content"] += text
    return project


def test_a_line_on_the_card_is_a_thing_and_when_it_comes_to_him():
    lead = {"before": f"{MUG}\n\n{COAT}。\n食堂的包子只在星期三有肉"}
    mug, coat, own = old_days(lead)
    assert mug == Side(EVERY_DAY, "值班室窗台上那只搪瓷杯，杯口磕掉一块瓷，他总避着那一边喝", "喝水") and mug.line == MUG.removesuffix("的时候）") + "）"
    assert coat.of == OLD_MATTER and coat.told == "这一回想起的是：老梁把雨衣递给他，说你先记数，我去看看缆绳（下大雨的时候）"
    assert Side(EVERY_DAY, "师傅敲两下铁勺", "听见铁勺碰锅沿时").told == "这一回想起的是：师傅敲两下铁勺（听见铁勺碰锅沿时）"
    # The author's own line needs no label and no occasion.
    assert own == Side(EVERY_DAY, "食堂的包子只在星期三有肉") and own.told.endswith("星期三有肉")
    assert old_days({}) == [] and side_in(lead, f"他想起从前，{coat.told}") == coat and side_in(lead, "老梁把雨衣递给他") is None


def test_each_chapter_that_has_to_come_back_to_it_gets_another_one():
    project = _book(before=f"{MUG}\n{STAIRS}", told={1: "他在潮位站干了十四年。", 5: "他想起潮位站。"})
    project["chapters"][8]["route"] = {"goal": "宋九跟着豆子上台阶挂灯"}
    due = anchor_due(project, 8)
    assert due["side"].what.startswith("上水尺的铁梯子"), "the one that is nearest to what the chapter is about"
    task = anchor_task(due)
    assert "这一回想起的是：上水尺的铁梯子第三级松了" in task and "他原在潮位站干了十四年：这一句读者早知道了" in task
    assert task in render_quiet_anchors(project, 8, due)
    project["chapters"][8]["plan"] = {"recall": task}
    assert not_given(project, 9, project["characters"][0], EVERY_DAY) == [old_days({"before": MUG})[0]]
    # The chapter that was given one has come back to it, though the words of the card stand nowhere in it.
    project["chapters"].append({"id": "c10", "title": "十", "content": "天黑了。" * 40})
    assert anchor_due(project, 9) is None
    # Before the reader knows of that life, a mug on a window-sill tells him nothing.
    assert "side" not in anchor_due(_book(before=MUG), 4)


def test_the_thing_that_weighs_on_him_comes_back_from_another_side():
    project = _book(before=f"{COAT}\n{RADIO}", told={1: "他想起老梁。"})
    due = past_due(project, 6)
    assert due["side"].of == OLD_MATTER
    note, task = past_note(project, 6), past_task(project, 6, {"pov_character": "宋九"})
    for text in (note, task):
        assert due["side"].what in text and PAST in text and "读者早知道了，不再说一遍" in text
    # Never told at all: then the reader has to have the matter itself first.
    assert past_due(_book(before=COAT), 3)["side"] is None and "这一回" not in past_task(_book(before=COAT), 3, {"pov_character": "宋九"})
    # With nothing left on the list it is told as before.
    bare = _book(told={1: "他想起老梁。"})
    assert "已经 5 章没有碰到" in past_note(bare, 6) and "这一回" not in past_task(bare, 6, {"pov_character": "宋九"})


def test_the_page_has_told_it_when_words_stand_there_that_are_its_own():
    project = _book(before=f"{MUG}\n{COAT}", told={1: "他想起老梁。他在潮位站干了十四年。"})
    plan = {**_plan(), "pov_character": "宋九", "recall": anchor_task(anchor_due(project, 6)), "past": past_task(project, 6, {"pov_character": "宋九"})}
    chapter = project["chapters"][6]
    chapter["plan"] = plan
    past, life = [task for task in reader_tasks(project, 6, chapter) if "想起" in task.text]
    assert "老梁把雨衣递给他" in past.text and "搪瓷杯" in life.text
    assert past.told("雨打在檐上，他想起那件雨衣，那人说你先记数。") and not past.told("六年前他晚了二十分钟，老梁没撤下来。")
    assert life.told("碗口磕掉一块瓷，他转过去，避着那一边喝。") and not life.told("他在潮位站干了十四年。")
    # An editor who only sees the matter in hand would strike it out.
    kept = [{"text": text, "words": []} for text in sides_given(project, chapter)]
    assert len(kept) == 2 and _forgotten("碗口磕掉一块瓷，他转过去，避着那一边喝。", "他喝了一口。", kept)
    assert sides_given(project, {"plan": {"recall": "四十贯的债"}}) == []


GOOD = [
    {"side": OLD_MATTER, "what": "老梁把雨衣递给他，说你先记数，我去看看缆绳", "when": "下大雨"},
    {"side": OLD_MATTER, "what": "对讲机的小红灯一直亮着，没有人再按过", "when": "夜里点灯"},
    {"side": EVERY_DAY, "what": "窗台上的搪瓷杯，杯口磕掉一块瓷，他避着那一边喝", "when": "端碗喝水的时候"},
    {"side": EVERY_DAY, "what": "食堂星期三的包子有肉，他总多拿一个揣在兜里", "when": "闻到蒸汽"},
    {"side": EVERY_DAY, "what": "上水尺的铁梯子第三级松了，他每回都跨过去", "when": "上台阶"},
    {"side": EVERY_DAY, "what": "记录本用棉线拴着铅笔头，他老去咬那根线", "when": "拿笔以前"},
]


def _run(project: dict, index: int, *answers: list | Exception) -> tuple[list[dict], list[str], list[str]]:
    asked: list[str] = []

    async def completion(_settings, messages, *, validate, **_options):
        fault = ""
        for answer in answers:
            asked.append(messages[-1]["content"] + fault)
            if isinstance(answer, Exception):
                raise answer
            try:
                validate({"sides": answer})
                return {"sides": answer}, []
            except ValueError as exc:
                fault = str(exc)
        raise ValueError(fault)

    cards, notes = asyncio.run(stock_old_days(project, index, completion))
    return cards, notes, asked


def test_the_stock_is_laid_in_once_and_again_when_it_is_used_up():
    project = _book(told={1: "他在潮位站干了十四年，一格一格填满读数。", 2: "他想起老梁。"})
    assert run_out(project, 0) == [], "the first chapter tells it in the words of the card"
    assert run_out(project, 1) == [OLD_MATTER, EVERY_DAY]
    cards, notes, asked = _run(project, 2, GOOD)
    lines = cards[0]["before"].splitlines()
    assert [line[:2] for line in lines] == [OLD_MATTER] * 2 + [EVERY_DAY] * 4 and lines[2].endswith("（端碗喝水）") and "6 件" in notes[0]
    assert "一格一格填满读数" in asked[0] and "旧事，4 件。卡片上只有这一句：六年前" in asked[0]
    project["characters"] = cards
    assert run_out(project, 2) == [] and _run(project, 2, GOOD)[2] == [], "nothing is asked while something is left"
    for number, side in enumerate(old_days(cards[0]), start=2):
        project["chapters"][number]["plan"] = {"past" if side.of == OLD_MATTER else "recall": side.told}
    assert run_out(project, 9) == [OLD_MATTER, EVERY_DAY]
    fresh = [
        {**row, "what": what} for row, what in zip(GOOD, (
            "老梁的饭盒搁在柜顶，后来一直没有人拿走", "值班表上那一格他用铅笔描过两遍", "宿舍的门要往上提一下才锁得住",
            "隔壁修船的老头天天放同一段戏", "他娘寄来的咸菜坛子，盖子是拿布条扎的", "冬天量水以前先把手揣进袖子里焐一焐",
        ))
    ]
    cards, _notes, asked = _run(project, 9, GOOD, fresh)
    assert "是同一件" in asked[1] and "已经备过的，不再写" in asked[0] and len(old_days(cards[0])) == 12
    # A man with neither a life before this one nor a matter on his mind has no need of it.
    plain = _project(5)
    assert run_out(plain, 3) == [] and _run(plain, 3, GOOD)[1:] == ([], [])


@pytest.mark.parametrize("row, why", [
    ({"side": "从前", "what": "他在海边的潮位站一共干了十四年，天天填读数", "when": "拿笔"}, ""),
    ({"side": "从前", "what": "六年前他晚报了二十分钟，老梁没能撤下来", "when": "下雨"}, ""),
    ({"side": "旧事", "what": "六年前他晚报了二十分钟，老梁没能撤下来的那天", "when": "下雨"}, "就是卡片上的那一句"),
    ({"side": "从前", "what": "站里养的那条黄狗，活到十七岁才死的", "when": "听见狗叫"}, "“十七岁”卡片和原文里都没有"),
    ({"side": "从前", "what": "豆子也爱坐在台阶上数过路的船", "when": "看见船"}, "写到了豆子"),
    ({"side": "本事", "what": "他会修站里那台老式的发电机，听声音就知道", "when": "听见响"}, "side 只能写"),
    ({"side": "从前", "what": "食堂", "when": "吃饭"}, "15 到 40 个字"),
    ({"side": "从前", "what": "他把窗台上那只搪瓷杯的缺口转过去喝，杯口磕掉一块瓷", "when": "喝水"}, "是同一件"),
])
def test_what_is_no_small_thing_of_his_goes_back(row, why):
    project = _book(before="从前：窗台上的搪瓷杯，杯口磕掉一块瓷，他避着那一边喝（喝水）")
    project["characters"].append({"name": "豆子", "role": "守台老人的孙子"})
    project["chapters"][1]["plan"] = {"recall": old_days(project["characters"][0])[0].told}
    short = [item for item in GOOD if "搪瓷杯" not in item["what"]]
    _cards, notes, asked = _run(project, 3, [row, *short[:3]], [*short, {**GOOD[2], "what": "冬天量水以前先把手揣进袖子里焐一焐"}])
    assert (why in asked[1]) if why else notes, asked[1][-300:]


def test_what_calls_it_up_has_to_happen_where_he_lives_now():
    project = _book(told={1: "他想起老梁。"})
    scene = {"want": "把灯收好", "obstacle": "风大", "choice": "先收灯", "outcome": "灯灭了"}
    project["chapters"][0]["plan"] = {"scenes": [{**scene, "place": "潮房案前"}, {**scene, "place": "望潮台台根"}]}
    project["chapters"][1]["plan"] = {"scenes": [{**scene, "place": "望潮台台根"}]}
    project["memory"]["item_events"] = [
        {"item": item, "state": "active", "holder": "孟川", "chapter_number": 1} for item in ("铜漏（值房）", "灯绳", "铜漏（台上）")
    ]
    _cards, _notes, asked = _run(project, 2, GOOD)
    assert "【他现在的日子】\n- 他进出的地方：望潮台台根、潮房案前\n- 他碰得到的东西：铜漏、灯绳\n" in asked[0]
    assert "他现在的日子】\n" not in _run(_book(told={1: "他想起老梁。"}), 2, GOOD)[2][0], "nothing has been noted yet"


def test_not_every_other_thing_he_remembers_is_something_to_eat():
    meals = [{"side": EVERY_DAY, "what": what, "when": "吃饭"} for what in (
        "食堂的鱼汤浮着葱花，他只舀上面那一勺", "他娘寄来的咸菜，罐口蒙一块纱布", "夜班分的馒头掰开来夹半块咸菜", "站长爱请人喝自己炒糊了的茶",
    )]
    cards, _notes, asked = _run(_book(told={1: "他想起老梁。"}), 2, [*GOOD[:1], *meals], [*GOOD[:2], *GOOD[4:], *meals])
    assert "又是吃的喝的，已经有 3 件了" not in asked[0] and "又是吃的喝的，已经有 3 件了" in asked[1]
    assert "炒糊了的茶" not in cards[0]["before"] and len(old_days(cards[0])) == 7


def test_a_call_that_fails_leaves_the_card_as_it_is():
    project = _book(told={1: "他想起老梁。"})
    cards, notes, _asked = _run(project, 2, ValueError("模型没有回答"))
    assert cards == project["characters"] and "照人物卡上的那一句写" in notes[0]
    # Fewer than asked for are better than none.
    cards, notes, _asked = _run(project, 2, GOOD[:3])
    assert len(old_days(cards[0])) == 3 and "3 件" in notes[0]


def test_the_prompt_names_no_book_and_the_card_goes_into_the_backup():
    text = prompts.DIRECTOR_OLD_DAYS_PROMPT
    assert not re.search("潮|塘|书手|盐|宋九|孟川|鼓|账|绳|知府|缸|搪瓷|调查|证据|证物|算法", text)
    assert set(WANTED) == set(ENOUGH) == {OLD_MATTER, EVERY_DAY} and all(kind in text for kind in WANTED)
    project = _book(before=MUG)
    assert any("从前的小事" in page.decode() for page in _character_files(project).values())
