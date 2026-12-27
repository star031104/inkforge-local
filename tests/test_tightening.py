"""What a chapter says twice is struck out: only old words, and only where a blind reader prefers it."""
from __future__ import annotations

import asyncio

import pytest

from app.review.tightening import CHOICE_SCHEMA, CUTS_SCHEMA, tighten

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


def _asked(cuts, choices):
    seen = []

    async def completion(_settings, messages, *, schema=None, validate=None, **options):
        seen.append({"user": messages[-1]["content"], "think": options.get("think")})
        if schema is CUTS_SCHEMA:
            for number in range(2):
                result = {"cuts": cuts(number) if callable(cuts) else cuts}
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
        first, _, second = block.split("\n\n【第 ")[0].partition("\n\nB：\n")
        places.append({"n": number, "lost": "没有", "seam": "通", "better": "A" if len(first) < len(second) else "B"})
    return {"places": places}


def _cut(cuts, choices=_shorter, **options):
    completion, seen = _asked(cuts, choices)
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
    better, seen = _cut([TWICE, TOLD], least=size)
    assert better.draft == DRAFT and len(seen) == 1


def test_a_chapter_with_nothing_to_strike_out_is_left_alone():
    better, seen = _cut([])
    assert better.draft == DRAFT and len(seen) == 1


def test_the_same_side_never_holds_all_the_short_ones():
    _better, seen = _cut([TWICE, TOLD], lambda _text: {"places": []})
    assert len(seen) == 3
    for call in seen[1:]:
        places = [block.split("\n\n【第 ")[0].partition("\n\nB：\n") for block in call["user"].split(" 处】\nA：\n")[1:]]
        assert sorted("A" if len(first) < len(second) else "B" for first, _between, second in places) == ["A", "B"]
