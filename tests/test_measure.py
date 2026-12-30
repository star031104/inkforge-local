"""What a page is made of, held against pages people have written."""
from __future__ import annotations

import pytest

from app.director.prose import scene_instruction
from app.writing.measure import HANDS_MOST, MIND_LEAST, hands_in, measure, short_of
from app.writing.worn_words import worn_words_note

# Written the way thirty chapters were: somebody lays a hand on something in every sentence, and nobody thinks.
BUSY = (
    "他把纸按在桌上。左手压住一角。“数目不对。”她把灯端过来，搁在桌沿。他抽出笔，捏了捏。“哪里不对？”她伸手摸了摸纸边。"
    "他把纸抬起来，又按下去。灯芯跳了一下。她把袖子拢住，递过一把尺。“量。”他接了，压在纸上。"
)
CALM = (
    "他想起头一年到铺子里来的光景，那时候连账本都不许他碰，如今掌柜的把钥匙交给了他，他心里反倒不踏实，觉得这份信任来得太容易，"
    "怕是后头还有什么话没有讲。“你在这里做了六年，我看着你从扫地做起，这些年铺子里进出多少银子，哪一笔不是你先看见的？这把钥匙不给你给谁。”"
    "他知道推辞没有用，可也不愿意就这样应下来，便说要回去想一想，明天一早再来回话。"
)


def test_the_whole_kind_is_counted_and_not_one_word_of_it():
    """左手 fell by two thirds once it was named, and 按、压、摸 rose by as much."""
    busy, calm = measure(BUSY * 6), measure(CALM * 6)
    assert busy.hands > 5 * HANDS_MOST and calm.hands == 0
    assert busy.mind == 0 and calm.mind > 3 * MIND_LEAST
    assert busy.sentence < 10 < 30 < calm.sentence
    assert busy.long == 0 and calm.long == 1
    assert [word for word, _count in busy.common][:2] == ["按", "压"]


@pytest.mark.parametrize("told", (
    "他按规矩推算了一遍，抵了三贯债。", "这是压低了价钱的缘故。", "他推辞不过。", "端午那天，云端里有光。", "“把纸按住！”", "他抽空去了一趟，搭话的是个孩子。",
))
def test_words_that_move_no_hand(told):
    assert hands_in(told) == 0


def test_whoever_goes_on_is_told_what_the_pages_before_are_short_of():
    lines = "\n".join(short_of(BUSY * 6, "这一章前面几场"))
    assert "手上的小动作每千字" in lines and "看不到人物心里在想什么" in lines and "读着一顿一顿的" in lines and "把话说全" in lines
    assert short_of(CALM * 6, "这一章前面几场") == []
    assert short_of(BUSY, "这一章前面几场") == [], "a few lines say nothing about a habit"
    assert short_of("He laid the paper on the table. " * 60, "最近几章") == []


def test_the_note_stands_in_the_brief_of_a_chapter_and_of_its_later_scenes():
    project = {"chapters": [{"content": BUSY * 3} for _number in range(3)] + [{"content": ""}]}
    assert "最近几章，读者几乎看不到人物心里在想什么" in worn_words_note(project, 3)
    scenes = [{"choice": f"他走第{number}步", "outcome": f"到了第{number}处"} for number in (1, 2)]
    assert "这一章前面几场，叙述里手上的小动作" in scene_instruction("写这一章。", scenes, 2, BUSY * 6)
    assert "手上的小动作" not in scene_instruction("写这一章。", scenes, 2, CALM * 6)


def test_no_brief_asks_for_a_movement_after_every_thought():
    """抽象判断后立刻用动作、物件落地 stood in every brief, and it was done: ten times as many hands as in a novel by a person."""
    from app.story.anchors import anchor_task
    from app.writing.antislop import REWRITE_SYSTEM
    from app.writing.context_builder import _craft_brief
    from app.writing.prompts import SYSTEM_PROMPT

    brief = _craft_brief({"chapters": [{"plan": {}}]}, 0)
    for text in (brief, SYSTEM_PROMPT, REWRITE_SYSTEM, anchor_task({"text": "他从前是教书的", "last_chapter": 2, "words": ["教书"]})):
        assert "立刻用动作" not in text and "一个动作、一样东西" not in text
    assert "直接讲出来" in brief and "一口气把话说全" in brief
