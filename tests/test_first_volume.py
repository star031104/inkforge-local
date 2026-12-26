"""What a short book may not put off until its second volume."""
import pytest

from app.planning.author_facts import author_units, normalize_author_facts
from app.planning.first_volume import owed_notes, owed_text
from app.planning.long_work import long_works, needed_work
from app.story.daily import daily_line

SEED = "孟川拿旧潮簿一推，大潮会早来一个多时辰。他没有仪器，必须连续实测至少十五天才敢说准，起初误差有半个时辰。"
PROJECT = {"production_spec": SEED, "characters": [
    {"name": "孟川", "aliases": ["宋九"], "role": "书手", "importance": "main"},
    {"name": "韩敬斋", "aliases": ["韩通判"], "role": "塘务通判"},
    {"name": "廖三", "role": "赌坊收账的"},
    {"name": "老乔", "role": "卖油果的", "importance": "minor"},
    {"name": "旧相识", "role": "已经不写了", "active": False},
]}
BIBLE = {"reasons": ["韩敬斋：怕停了修塘银子"]}


@pytest.mark.parametrize("sentence, done", [
    ("他必须连续实测至少十五天才敢说准", "实测"), ("必须接连守满十夜才能换岗", "守"), ("要连着二十天抄经才能出门", "抄经"),
    ("必须一连十二天在井口打水，才肯开仓", "在井口打水"), ("敌军围城，连守三十天", ""), ("他连着三天没合眼才睡下", ""),
])
def test_work_that_is_the_only_way_to_what_he_wants_is_found_with_what_is_done(sentence, done):
    assert [found for found, _sentence in needed_work(sentence)] == ([done] if done else [])


def test_the_first_volume_of_a_short_book_is_told_what_it_owes():
    first = owed_text(PROJECT, BIBLE, 0, 2)
    assert "必须连续实测至少十五天才敢说准" in first and "韩敬斋（塘务通判）这一卷就为他自己要保的东西先动手" in first
    assert "韩敬斋（塘务通判）、廖三（赌坊收账的）" in first and "老乔" not in first and "旧相识" not in first and "孟川（" not in first
    assert "不写成现在才开始" in owed_text(PROJECT, BIBLE, 1, 2)
    assert owed_text(PROJECT, BIBLE, 0, 1) == owed_text(PROJECT, BIBLE, 0, 9) == "", "one volume holds everything, a long book has room"
    assert owed_text({"premise": "两个人在车站遇见。"}, {}, 0, 2) == ""


def test_a_first_volume_that_puts_everything_off_is_asked_again():
    """不得开始连续十五日实测 stood in the first volume, and 韩敬斋 not once in fifteen chapters."""
    said = ["五月初八，宋九翻旧簿，发现缺了三页。", "六月三十，廖三上门收账。"]
    forbidden = ["不得让宋九当众说出大潮提前，不得开始连续十五日实测；不得公布实测结果。"]
    notes = owed_notes(PROJECT, BIBLE, 0, 2, said, forbidden=forbidden, where="turning_points", everybody=True)
    assert len(notes) == 3 and "没有写主角动手做这件事" in notes[0] and "“不得开始连续十五日实测”" in notes[1] and "公布" not in notes[1]
    assert "韩敬斋（塘务通判）" in notes[2] and "廖三" not in notes[2]
    said.append("五月十五，韩通判来潮房催册子，宋九夜里开始实测。")
    assert owed_notes(PROJECT, BIBLE, 0, 2, said, where="turning_points", everybody=True) == []
    assert owed_notes(PROJECT, BIBLE, 1, 2, [], where="x") == owed_notes(PROJECT, BIBLE, 0, 5, [], where="x") == []
    only_doer = owed_notes(PROJECT, BIBLE, 0, 2, ["宋九开始实测"], where="goal")
    assert len(only_doer) == 1 and "韩敬斋" in only_doer[0] and "廖三" not in only_doer[0], "the contract owes the one who stands against him"


def test_such_work_begins_in_the_first_volume_whatever_the_second_one_counts():
    volumes = [{"goal": "保住书手的差事"}, {"goal": "连续十五日实测，把误差收窄"}]
    assert long_works(volumes, 0, SEED) and not long_works(volumes, 1, SEED)
    siege = "敌军围城，城里连守三十天。"
    volumes = [{"goal": "备粮"}, {"goal": "守城三十天"}]
    assert not long_works(volumes, 0, siege) and long_works(volumes, 1, siege), "a siege comes when it comes"


def test_what_he_never_told_anybody_is_a_question_of_the_book():
    seed = (
        "主角孟川，在潮位站干了十四年。六年前他晚报了二十分钟，同事老梁没能撤下来。"
        "这件事他一直藏在心里头，没跟任何人说过。官历写着大潮未时到，他推出来的大潮会早来一个多时辰。"
    )
    units = author_units(seed)
    people = [
        {"name": "孟川", "aliases": [], "on_stage": True, "ids": [1], "hidden_ids": [2, 3]},
        {"name": "老梁", "aliases": [], "on_stage": False, "ids": [2], "hidden_ids": []},
    ]
    asked = [{"question": "大潮真会早来吗？", "ids": [4]}]
    found = normalize_author_facts({"people": people, "mysteries": asked}, units)["mysteries"]
    assert found[1:] == [{"question": "孟川会说出老梁的事吗？", "ids": [2, 3]}]
    asked.append({"question": "老梁是怎么死的，孟川会告诉谁？", "ids": [2]})
    assert len(normalize_author_facts({"people": people, "mysteries": asked}, units)["mysteries"]) == 2, "it is asked already"
    people[0]["hidden_ids"], people[0]["ids"], people[1]["ids"] = [], [1, 3], []
    found = normalize_author_facts({"people": people[:1], "mysteries": asked[:1]}, units)["mysteries"]
    assert found[1]["question"] == "孟川会说出一直没跟人说过的那件事吗？"
    open_book = [{**people[0], "ids": [1]}]
    assert len(normalize_author_facts({"people": open_book, "mysteries": asked[:1]}, units)["mysteries"]) == 1


def test_what_comes_every_day_has_no_day_in_its_name():
    """五月初三　八月十八大潮实际到来时刻：寅时六刻 told every chapter of a tide that was not due for months."""
    row = {"kind": "时刻", "what": "八月十八大潮实际到来时刻", "day": "八月十八", "value": "午时一刻", "step": "3刻", "times": "2"}
    assert daily_line(row)[0].startswith("大潮实际到来时刻：八月十八在午时一刻，每天往后推三刻")
    assert daily_line({**row, "what": "涨潮时刻"})[0].startswith("涨潮时刻：")
    assert daily_line({**row, "what": "八月十八"})[0].startswith("八月十八："), "nothing would be left of it"
