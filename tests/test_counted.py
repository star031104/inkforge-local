"""What somebody goes through one by one, and that nobody goes through it again the chapter after."""
from __future__ import annotations

import pytest

from app.planning.counted import counts, gone_through, lately, one_by_one, told_once
from app.planning.underway import underway
from tests.test_standoff import MOVES, SCENES, SETTLED, _plan
from tests.test_underway import ROLL, _told


@pytest.mark.parametrize(("deed", "many", "one"), [
    ("把一百一十八结念到闸桩", "一百一十八结", "结"),
    (ROLL, "四十二户", "户"),
    ("当着众人念完二十七个名字", "二十七个名", "名"),
    ("要解开三十六道锁", "", ""),  # 解 is one of the words, 解开 is what is done to a single one
    ("解完三十六道锁", "三十六道", "道"),
    ("挨家走遍六十二户", "六十二户", "户"),
    ("当堂把罪认在自己身上，不牵六十二户", "", ""),  # nobody is drawn in
    ("别数那十二盏灯", "", ""),
    ("摊开一百一十八结的麻绳让众人看见", "", ""),
    ("找到宇十七牌的收存签，核对另半块牌下落", "", ""),  # a name with a number in it
    ("把三十六贯还清", "", ""),
    ("数出三十六贯", "", ""),
    ("把潮簿送到第四十一级", "", ""),
    ("叫三千民夫下塘", "", ""),
    ("数清三千民夫", "", ""),
    ("把十二封信藏好", "", ""),  # 藏 is one movement
])
def test_only_what_the_sentence_has_somebody_go_through(deed, many, one):
    assert one_by_one(deed) == (many, one)


def _book(read: str, before: str = "他睡了一天。") -> dict:
    return {"chapters": [{"content": before}, {"content": read}, {"content": "", "plan": {}}, {"content": "", "plan": {}}]}


READ = "\n".join(("“第一户，柳家。”", "“第二户，陆家。”", "“第三户，何家。”", "一户一户往下念。", "念到第四十二户，他把册子合上。"))


def test_what_was_gone_through_to_the_end_lately():
    assert lately(_book(READ), 2, "四十二户") == 2 and lately(_book(READ), 3, "四十二户") == 2
    assert lately(_book("他翻过一页。", READ), 3, "四十二户") == 0, "two chapters later it can bear to be heard again"
    assert lately(_book(READ.replace("念到第四十二户", "念到第九户，塘丁夺了册子")), 2, "四十二户") == 0, "broken off, and so it may go on"
    assert lately(_book("四十二户的欠数，他一页翻过去。念到第四十二户，天亮了。"), 2, "四十二户") == 0, "in one sentence"
    assert lately(_book(READ), 0, "四十二户") == 0 and lately(_book(READ), 2, "柳家") == 0


def test_the_plan_that_takes_it_up_again_is_told():
    plan = {"must_avoid": ["不写韩敬斋认罪"], "goal": "册子交上堂", "scenes": [SCENES[0] | {"outcome": "差役把四十二户的欠数重数一遍"}]}
    told = told_once(_book(READ), 2, plan)
    assert told["must_avoid"][1:] == plan["must_avoid"]
    assert told["must_avoid"][0].startswith("第2章刚把四十二户一个一个过了一遍") and "一句话带过" in told["must_avoid"][0]
    assert told_once(_book(READ), 2, told) == told, "planned a second time it is not told twice"
    assert told_once(_book(READ), 2, {**plan, "scenes": []}) == {**plan, "scenes": []} and plan["must_avoid"] == ["不写韩敬斋认罪"]


def test_it_is_not_given_steps_a_second_time():
    book, plan = _told(), _plan([SCENES[0] | {"want": f"邬书手要{ROLL}"}, *SCENES[1:]], rounds=[SETTLED | {"moves": MOVES}])
    assert underway(book, 1, plan)["deed"] == ROLL, "the kitchen heard four of them"
    book["chapters"][0]["content"] = READ
    assert underway(book, 1, plan) == {}


@pytest.mark.parametrize(("text", "there"), [
    ("交绳重数并核旧契", True), ("把名单从头点一遍", True), ("当众点数", True), ("差役数到第三结", True), ("从第一户往下念", True), ("照册子逐户问过去", True),
    ("把册子数完，合上", True), ("当场点头", False), ("再点一盏灯，照着看", True), ("再点灯照着看", False), ("当众数落他", False), ("把数目写在纸边", False),
    ("从第一次见面说起", False), ("拆开三年前按过手印的封签", False),
])
def test_somebody_counts_whether_or_not_the_number_stands_there(text, there):
    assert counts(text) == there


def test_what_is_left_of_a_deed_that_only_counts_again_is_nothing():
    """交绳重数并核旧契, the morning after: the knots were counted from the first to the last once more, in five steps."""
    def beside(want: str, read: str = READ) -> str:
        book = _told()
        book["chapters"][0]["content"] = read
        scene = SCENES[0] | {"want": f"邬书手要{want}", "outcome": "四十二户的欠数对上了"}
        return underway(book, 1, _plan([scene, *SCENES[1:]], rounds=[SETTLED | {"moves": MOVES}])).get("deed", "")

    assert beside("交册重数并核旧契") == "" and beside("交册重数，当众拆开三年前按过手印的封签") == "当众拆开三年前按过手印的封签"
    assert beside("交册重数并核旧契", "他睡了一天。") == "交册重数并核旧契", "nobody has heard them yet"
    book = _told()
    book["chapters"][0]["content"] = READ
    assert gone_through(book, 1, _plan([SCENES[0] | {"outcome": "四十二户的欠数对上了"}])) == {"四十二户": 1}
