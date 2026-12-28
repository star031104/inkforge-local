"""What was put right is told so that somebody can see it."""
from app.core.text import where_changed


def test_two_long_lines_are_shown_from_where_they_part():
    """Both had been cut off after thirty-six characters that were the same."""
    same = "腊月初八，林听在帘边传话，太后叫她坐近一点，问她昨夜皇帝睡得好不好，她照着手势"
    before, after = f"{same}说了“安”字", f"{same}说了“不安”两个字"
    shown = where_changed(before, after)
    assert "安”字" in shown and "不安”两个字" in shown and shown.startswith("“…") and same[:20] not in shown
    assert where_changed("初八传话", "初九传话") == "“初八传话”改成“初九传话”"
    longer = where_changed(same, f"{same}说了一个字")
    assert longer.endswith("说了一个字”") and longer.count("…") == 2
