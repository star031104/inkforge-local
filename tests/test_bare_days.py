"""初十, said right after 七月初三、初七, is no day of this month."""
from app.story.bare_days import days_of_another_month, render_other_days

TODAY = "定波七年八月十二"
REMINDED = "“七月初三、初七，你拿水痕对过，比官历早。初十我到旧闸口当面报数，你验过水痕才让撤滩。”"


def _days(text, today=TODAY):
    return [(row["word"], row["day"]) for row in days_of_another_month(text, today)]


def test_a_day_goes_on_from_the_last_date_named():
    assert _days(REMINDED) == [("初七", "七月初七"), ("初十", "七月初十")]


def test_the_critic_is_told_which_day_and_which_chapter():
    note = render_other_days(f"他翻开册子。\n\n{REMINDED}", TODAY, [("定波七年七月初十", 10), ("定波七年八月初十", 22)])
    assert note.startswith("【程序认过的日子，不是正文】")
    assert "P2-S2 的“初十”接着“七月初三”往下说，是七月初十（第10章那一天），不是八月初十" in note and "第22章" not in note


def test_days_of_this_month_are_not_worth_a_word():
    assert _days("初十，补测出门。初七那一页摊在门槛上。") == []
    # 廿九 and then 初三: the month after it, which is this one.
    assert _days("“七月廿九两张您收了，往后一天一张，到初三，三张齐了。”", "定波七年八月初四") == []
    # Two days before the thirteenth of the seventh, in the seventh.
    assert _days("七月十三，离初十闸官赶来问话已过三天。", "定波七年七月十三") == []


def test_another_year_is_another_month():
    note = render_other_days("“定波四年八月十六在、十八在，十七连三页被撕走。”", TODAY)
    assert "是定波四年八月十八，不是今年八月十八" in note


def test_what_is_no_day_is_left_alone():
    assert _days("七月初三，他初一更才睡，大年初一也没回过家，欠着三十、四十个人的工钱。") == []


def test_without_a_date_of_its_own_nothing_is_said():
    assert render_other_days(REMINDED, "") == "" and render_other_days("", TODAY) == ""
