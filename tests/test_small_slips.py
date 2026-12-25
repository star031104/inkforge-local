"""Small slips the program can prove: a date nobody writes, a line told twice, a word that only looks like the past."""
import pytest

from app.review.focused_critics import CHECKERS
from app.review.local_quality import local_quality_check, told_twice
from app.story.calendar import proper_days
from app.writing.prompts import SYSTEM_PROMPT


@pytest.mark.parametrize("wrong, right", [
    ("五月初十二，天还没亮。", "五月十二，天还没亮。"),
    ("定在六月初十九日交册", "定在六月十九日交册"),
    ("写着“七月初十五”。", "写着“七月初十五”。"),
    ("八月初十八未时", "八月十八未时"),
])
def test_only_the_first_ten_days_carry_chu(wrong, right):
    assert proper_days(wrong) == right


@pytest.mark.parametrize("text", [
    "五月初十，二更鼓响。", "五月初十二更时分，他才回来。", "五月初十一早就出门", "五月初二", "腊月初十五更起身",
])
def test_the_tenth_and_its_watches_stay(text):
    assert proper_days(text) == text


FILLER = "\n\n".join(
    f"{place}的水已经退下去，{name}把绳子一圈一圈盘好，搁在{thing}旁边，谁也没有先开口。"
    for place, name, thing in (("闸口", "老许", "石墩"), ("堤脚", "阿顺", "木桩"), ("渡头", "何婶", "鱼篓"), ("河湾", "小满", "灯架"))
)


def test_a_line_told_twice_is_reported_with_both_places():
    draft = f"他说：“册子放在我这儿，等你把那两户的数对上了再来取。”\n\n{FILLER}\n\n“册子放在我这儿，等你把两户的数对上了，再来取。”"
    (first, second), = told_twice(draft)
    assert draft[first["start"]:].startswith("他说：“册子放在我这儿") and second["start"] > first["start"]
    report = local_quality_check(draft, "", 200)
    found = [item for item in report["issues"] if item["category"] == "同一句写了两遍"]
    assert len(found) == 1 and found[0]["severity"] == "medium" and len(found[0]["evidence"]) == 2


def test_short_lines_and_different_lines_may_stand():
    assert told_twice(f"他没有说话。\n\n{FILLER}\n\n他没有说话。") == []


def test_this_morning_is_not_a_story_from_the_past():
    report = local_quality_check(f"“今早在库房门口，我看见他了。”{FILLER}", "", 200)
    assert "疑似新增往事" not in {item["category"] for item in report["issues"]}


def test_things_have_a_weight_for_the_writer_and_for_the_critic():
    assert "拿不拿得动" in SYSTEM_PROMPT and "不再从头算" in SYSTEM_PROMPT
    world = next(item for item in CHECKERS if item.key == "world")
    assert "拿不拿得动" in world.focus
