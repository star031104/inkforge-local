"""What a chapter says twice is struck out: only old words, and only where a blind reader prefers it."""
from __future__ import annotations

import asyncio

import pytest

from app.review.tightening import CHOICE_SCHEMA, CUTS_SCHEMA, NAMED_SCHEMA, tighten

DRAFT = (
    "门口站着一个人。他伸手拦住。“你不能进去。”他是怕丢了差事。\n\n"
    "“我找掌柜。”林舟说。三年前他也站在这里，雪下了一夜，没有人开门，天亮的时候他冻坏了两根脚趾。那人让开了。\n\n"
    "屋里没有点灯。林舟摸到桌沿，坐下来等。外面有人走过去，又走回来。窗纸上的影子停了一停，咳了一声，没有进来。\n\n"
    "他想起三年前，他站在门外，雪下了一夜，没有人开门，天亮的时候他冻坏了两根脚趾。隔壁有人在劈柴，一下，停一会儿，又一下。\n\n"
    + "".join(f"柜上第{number}只抽屉关着，铜环磨得发亮，他伸手拉了拉，没有拉开，又去看下一只。\n\n" for number in "一二三四五六七八九")
    + "掌柜从后面出来，把信放在桌上。“拿走吧。”"
)
TWICE = {"from": "P4-S1", "to": "P4-S1", "why": "P2-S3 讲过", "text": "他想起三年前。"}
TOLD = {"from": "P1-S3", "to": "P1-S3", "why": "动作已经看明白", "text": "“你不能进去。”"}


def _asked(cuts, choices, named=None):
    """``named`` is what the editor answers when he is asked once more for what the program still finds told again."""
    seen = []

    async def completion(_settings, messages, *, schema=None, validate=None, **options):
        if schema is NAMED_SCHEMA and named is None:
            return {"cuts": []}, []
        seen.append({"user": messages[-1]["content"], "think": options.get("think")})
        if schema in (CUTS_SCHEMA, NAMED_SCHEMA):
            answer = cuts if schema is CUTS_SCHEMA else named
            for number in range(2):
                result = {"cuts": answer(number) if callable(answer) else answer}
                try:
                    validate(result)
                    break
                except ValueError as exc:
                    seen[-1].setdefault("refused", []).append(str(exc))
            return result, []
        assert schema is CHOICE_SCHEMA
        return choices(messages[-1]["content"]), []

    return completion, seen


def _shorter(text: str) -> dict:
    """Prefers the shorter wording of every place, wherever it stands."""
    places = []
    for number, block in enumerate(text.split(" 处】\nA：\n")[1:], start=1):
        first, _, second = block.split("\n\n【第 ")[0].split("\n\n（这一章别处还写着")[0].partition("\n\nB：\n")
        places.append({"n": number, "lost": "没有", "seam": "通", "better": "A" if len(first) < len(second) else "B"})
    return {"places": places}


def _cut(cuts, choices=_shorter, named=None, **options):
    completion, seen = _asked(cuts, choices, named)
    return asyncio.run(tighten("第一章", DRAFT, settings={}, completion=completion, **options)), seen


def test_what_is_told_twice_and_what_is_explained_goes():
    better, seen = _cut([TWICE, TOLD])
    assert "他想起三年前。隔壁有人在劈柴" in better.draft and "怕丢了差事" not in better.draft
    assert better.draft.count("冻坏了两根脚趾") == 1 and "“你不能进去。”\n\n“我找掌柜。”" in better.draft
    assert [row["why"] for row in better.kept] == ["动作已经看明白", "P2-S3 讲过"]
    assert len(seen) == 3 and all(call["think"] for call in seen)


def test_nothing_may_be_put_in():
    """He scratched the sum he must hide into the mud before the whole village."""
    invented = {**TWICE, "text": "他想起三年前，伸手在桌面的灰上写了一个数，给窗外的人看。"}
    better, seen = _cut(lambda number: [invented, TOLD])
    assert "添了原来没有的话" in seen[0]["refused"][0] and "灰上写了一个数" not in better.draft
    assert len(better.kept) == 1 and "怕丢了差事" not in better.draft


def test_a_seam_may_have_a_word_more():
    better, _seen = _cut([{**TWICE, "text": "他又想起三年前那一夜。"}])
    assert "他又想起三年前那一夜。隔壁" in better.draft


def test_a_whole_paragraph_leaves_no_hole():
    better, _seen = _cut([{"from": "P3-S3", "to": "P3-S4", "why": "没有事", "text": ""}])
    assert "坐下来等。\n\n他想起三年前" in better.draft and "\n\n\n" not in better.draft


def test_whoever_always_names_the_first_changes_nothing():
    first = [{"n": number, "lost": "没有", "seam": "通", "better": "A"} for number in (1, 2)]
    better, _seen = _cut([TWICE, TOLD], lambda _text: {"places": first})
    assert better.draft == DRAFT and not better.changed and len(better.refused) == 2


def test_one_cut_may_stay_while_the_other_is_taken_back():
    def choices(text):
        answer = _shorter(text)
        answer["places"][0] = {"n": 1, "lost": "他怕什么，别处没有写", "seam": "通", "better": "一样"}
        return answer

    better, _seen = _cut([TWICE, TOLD], choices)
    assert "怕丢了差事" in better.draft and better.draft.count("冻坏了两根脚趾") == 1
    assert better.refused[0]["against"] == "他怕什么，别处没有写"


def test_a_cut_that_leaves_the_next_sentence_hanging_is_taken_back():
    """孟川往上走 was struck out, and then the boy who sat on the stairs stood at the top."""
    def choices(text):
        answer = _shorter(text)
        answer["places"][1]["seam"] = "断：“隔壁”是谁的隔壁不清楚"
        return answer

    better, _seen = _cut([TWICE, TOLD], choices)
    assert "怕丢了差事" not in better.draft and better.draft.count("冻坏了两根脚趾") == 2
    assert better.refused[0]["against"].startswith("断：")


@pytest.mark.parametrize(("seam", "stays"), [
    ("通", False), ("读得通。", False), ("他推开门，坐下，通。", False), ("人还在桌边，前后通", False), ("通，“隔壁”指邻家", False), ("", False),
    ("不通，“隔壁”没有来处", True), ("“隔壁”没有来处，读不通", True), ("“他”成了韩通判", True), ("断在“隔壁”", True),
])
def test_a_verdict_may_come_after_its_reason(seam, stays):
    """Once the second reader wrote 孟川没辩，接看六册，通, and all six cuts of the chapter were sent back for it."""
    def choices(text):
        answer = _shorter(text)
        for place in answer["places"]:
            place["seam"] = seam
        return answer

    better, _seen = _cut([TWICE, TOLD], choices)
    assert (better.draft == DRAFT) is stays and len(better.kept) == (0 if stays else 2)


def test_the_second_reader_reads_across_the_seam():
    """He was shown the words that went, and never what then stood next to each other."""
    _better, seen = _cut([TWICE, {"from": "P3-S4", "to": "P3-S4", "why": "没有事", "text": ""}])
    shown = seen[1]["user"]
    assert "窗纸上的影子停了一停，咳了一声，没有进来。\n\n他想起三年前。隔壁有人在劈柴" in shown
    assert "外面有人走过去，又走回来。\n\n他想起三年前，他站在门外" in shown, "nothing is left between the two"


MIND = [
    {"text": "三年前那一夜，他在门外站到天亮", "words": ["三年前", "脚趾"]},
    {"text": "开市那天，全镇的人都会到柜上来取信，掌柜也在", "words": []},
]


@pytest.mark.parametrize(("left", "stays"), [("", True), ("他想起雪下了一夜。", True), ("他想起三年前。", False)])
def test_what_the_whole_book_has_to_remember_is_not_struck_out(left, stays):
    """It had been said thirty paragraphs up, and that is all the reader of one chapter can know."""
    better, seen = _cut([{**TWICE, "text": left}, TOLD], mind=MIND)
    assert (better.draft.count("冻坏了两根脚趾") == 2) is stays and "怕丢了差事" not in better.draft
    assert "- 三年前那一夜，他在门外站到天亮\n- 开市那天" in seen[0]["user"] and "refused" not in seen[0]


def test_whoever_will_stand_in_the_way_of_the_danger_is_not_struck_out():
    """八月十八天字塘祭潮 was left, and 三千民夫和满城百姓都上塘 was gone."""
    crowd = DRAFT.replace("隔壁有人在劈柴", "开市那天，全镇的人都会到柜上来取信。隔壁有人在劈柴")
    row = {"from": "P4-S2", "to": "P4-S2", "why": "讲过", "text": "开市那天。"}

    def cut(**options):
        completion, _seen = _asked([row], _shorter)
        return asyncio.run(tighten("第一章", crowd, settings={}, completion=completion, **options)).draft

    assert "全镇的人" not in cut() and "全镇的人都会到柜上来取信" in cut(mind=MIND)


def test_a_short_chapter_is_not_cut_below_its_length():
    size = len("".join(DRAFT.split()))
    better, seen = _cut([TWICE, TOLD], least=size - 9)
    assert len(better.kept) == 1 and "怕丢了差事" not in better.draft and better.draft.count("冻坏了两根脚趾") == 2
    better, seen = _cut([TWICE], least=size)
    assert better.draft == DRAFT and len(seen) == 1


def test_a_line_said_twice_goes_from_a_short_chapter_too():
    """末行误差两刻。他在末行落“误差两刻”: struck out rightly, and left, because the chapter had come out short."""
    size = len("".join(DRAFT.split()))
    passed = {"from": "P3-S3", "to": "P3-S3", "why": "P1-S1 写过", "text": ""}
    better, _seen = _cut([TOLD, passed], least=2 * size)
    assert "外面有人走过去" not in better.draft and "怕丢了差事" in better.draft, "one of them has room, and that is not the first one"
    better, _seen = _cut([TOLD, passed])
    assert [row["old"] for row in better.kept] == ["“你不能进去。”他是怕丢了差事。", "外面有人走过去，又走回来。"]


def test_a_chapter_with_nothing_to_strike_out_is_left_alone():
    better, seen = _cut([])
    assert better.draft == DRAFT and len(seen) == 1


def test_the_same_side_never_holds_all_the_short_ones():
    _better, seen = _cut([TWICE, TOLD], lambda _text: {"places": []})
    assert len(seen) == 3
    for call in seen[1:]:
        places = [block.split("\n\n【第 ")[0].partition("\n\nB：\n") for block in call["user"].split(" 处】\nA：\n")[1:]]
        assert sorted("A" if len(first) < len(second) else "B" for first, _between, second in places) == ["A", "B"]


# The same night, told on two pages that lie further apart, and nothing else that comes back.
OPENING, _between, LATER = DRAFT[:DRAFT.index("柜上第一只")].partition("他想起三年前")
OTHER = (
    OPENING
    + "柜上的抽屉都关着，铜环磨得发亮。最下面一只没有锁，里面是半截蜡烛、一把断了齿的木梳和几枚生锈的钉子。\n\n"
    "他把蜡烛点上。墙上挂着一幅画，画里的船没有帆。画框后面塞着一张纸，抽出来看，是去年的水牌，写着谁家欠了几斗米。\n\n"
    "楼上有脚步，走得很慢，到楼梯口就不动了。他吹灭蜡烛，把纸塞回原来的地方，重新坐好。\n\n"
    "他想起三年前" + LATER + "掌柜从后面出来，把信放在桌上。“拿走吧。”"
)
THERE = {**TWICE, "from": "P7-S1", "to": "P7-S1"}
HERE = {"n": 1, "from": "P2-S2", "to": "P2-S2", "why": "P7-S1 接着眼前的事", "text": "三年前他也站在这里。"}


def _again(cuts, named, choices=_shorter, draft=OTHER, **options):
    completion, seen = _asked(cuts, choices, named)
    return asyncio.run(tighten("第一章", draft, settings={}, completion=completion, **options)), seen


def test_what_is_still_told_twice_is_asked_for_once_more():
    """He had taken the memory out of the wrong place; that was the end of it, and it stayed on both pages."""
    def choices(text):
        # What is left of the second telling hangs in the air, the first can go.
        answer = _shorter(text)
        if "他想起三年前。隔壁有人在劈柴" in text:
            answer["places"][0]["seam"] = "断：他为什么想起来不清楚"
        return answer

    better, seen = _again([THERE], [HERE], choices)
    assert "三年前他也站在这里。那人让开了。" in better.draft and better.draft.count("冻坏了两根脚趾") == 1
    assert [row["why"] for row in better.kept] == ["P7-S1 接着眼前的事"] and len(better.refused) == 1
    first, first_choice, _turned, second, second_choice, _turned = (call["user"] for call in seen)
    assert "1. 同一个意思说了两回：P2-S2“三年前他也站在这里" in first and "没有采用" not in first
    assert "1. 同一个意思说了两回：P2-S2“三年前他也站在这里" in second
    assert (
        "【没有采用的删法】\n- “他想起三年前，他站在门外，雪下了一夜，没有人开门，天亮的时候他冻坏了两根脚趾。”删到剩“他想起三年前。”：断：他为什么" in second
    )
    # Whoever chooses is told where else it is said: what he would lose there he has here.
    assert "（这一章别处还写着：“三年前他也站在这里，雪下了一夜" in first_choice
    assert "（这一章别处还写着：“他想起三年前，他站在门外，雪下了一夜" in second_choice


def test_he_has_to_say_something_about_each_of_them():
    stays = {"n": 1, "from": "", "to": "", "why": "头一回说伤，第二回说为什么来", "text": ""}
    better, seen = _again([], lambda number: [stays] if number else [])
    assert seen[1]["refused"] == ["【程序数出来的】第 1 样还没有定"] and better.draft == OTHER and len(seen) == 2


def test_the_second_time_nothing_else_is_touched():
    lamp = {"n": 1, "from": "P5-S1", "to": "P5-S2", "why": "空镜头", "text": ""}
    better, seen = _again([], lambda number: [HERE, lamp])
    assert seen[1]["refused"] == ["P5-S1～P5-S2：这里没有程序点名的话，不要动"]
    assert "他把蜡烛点上。墙上挂着一幅画" in better.draft and [row["new"] for row in better.kept] == ["三年前他也站在这里。"]


def test_the_memory_of_the_whole_book_keeps_a_word_there_too():
    better, seen = _again([], lambda number: [HERE if number else {**HERE, "text": ""}], mind=MIND)
    assert "至少留一个提头" in seen[1]["refused"][0] and "三年前他也站在这里。那人让开了。" in better.draft


def test_a_chapter_that_says_nothing_twice_is_read_once():
    once = OTHER.replace("他想起三年前，他站在门外，雪下了一夜，没有人开门，天亮的时候他冻坏了两根脚趾。", "")
    better, seen = _again([], [HERE], draft=once)
    assert better.draft == once and len(seen) == 1
