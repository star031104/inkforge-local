"""A correction does not go round the room and say of everybody that he kept quiet."""
import asyncio

import pytest

from app.review.bystanders import quieter
from app.review.chapter_edits import EDIT_SYSTEM, edit_findings
from app.story.chapter_contract import AT_LENGTH
from app.writing.worn_words import silences_in, silences_so_far

DRAFT = "差役把匣子放上案，退到一边。\n\n孟川走到堂心，跪下。\n\n书吏念了一遍判词。\n\n两名塘丁把他拖出去。"
MISSING = {"message": "转折部分完成，缺的是“走到堂心”，请在正文里写出来", "suggestion": "", "authority": ""}


def _quiet(text: str, *, draft: str = DRAFT, old: str = "孟川走到堂心，跪下。", finding: dict = MISSING) -> str:
    [edit] = quieter(draft, [finding], [{"n": [1], "from": "P2-S1", "to": "P2-S1", "text": text}], [old])
    return edit["text"]


def test_of_all_who_kept_quiet_one_is_left():
    round_the_hall = (
        "孟川走到堂心，屈膝落到砖上。书吏垂眼看着判词纸，没有催；阶下钟四娘两手垂在身侧，没有出声；知府把数珠转了一转，也没接话。"
        "案边裴让之垂着手，没有开口。堂上静着。砖是凉的。"
    )
    assert _quiet(round_the_hall) == "孟川走到堂心，屈膝落到砖上。书吏垂眼看着判词纸，没有催。砖是凉的。"


@pytest.mark.parametrize("text", [
    "孟川走到堂心。知府没有答，把折子推了回来。",
    "孟川走到堂心。“没有人应？”知府没有抬头，“那就录。”钟四娘没有出声。",
    "孟川走到堂心。书吏没有催。这话不能当众说，他怕牵出豆子，没有应。",
])
def test_a_silence_that_is_an_answer_stays(text):
    """Something is done after it, something is said around it, or he has his reason for it."""
    assert _quiet(text) == text


def test_a_chapter_that_has_had_its_silences_gets_no_more():
    draft = DRAFT + "\n\n钟四娘没有出声。\n\n知府没接话。\n\n韩敬斋没有应。"
    assert silences_in(draft) == 3
    assert _quiet("孟川走到堂心，跪下。书吏没有催。", draft=draft) == "孟川走到堂心，跪下。"
    assert _quiet("钟四娘没有应声。", draft=draft) == "钟四娘没有应声。", "a change that would come to nothing is left as it is"


def test_what_stood_there_and_what_was_asked_for_may_stay():
    was = "孟川走到堂心，跪下。书吏没有催。"
    assert _quiet("孟川走到堂心，屈膝跪下。书吏没有催。钟四娘没有出声。", old=was) == "孟川走到堂心，屈膝跪下。书吏没有催。钟四娘没有出声。"
    asked = {"message": "正文没有写到“知府捻着数珠没有接话”"}
    text = "孟川跪下。书吏没有催。知府捻着数珠没有接话。"
    assert _quiet(text, finding=asked) == text


def test_all_the_changes_of_one_answer_share_what_is_left():
    draft = DRAFT + "\n\n钟四娘没有出声。\n\n知府没接话。"
    edits = [
        {"n": [1], "from": "P2-S1", "to": "P2-S1", "text": "孟川跪下。书吏没有催。"},
        {"n": [1], "from": "P3-S1", "to": "P3-S1", "text": "书吏念判词。堂上没人开口。"},
        "不是对象",
    ]
    first, second, third = quieter(draft, [MISSING], edits, ["孟川走到堂心，跪下。", "书吏念了一遍判词。", ""])
    assert (first["text"], second["text"], third) == ("孟川跪下。书吏没有催。", "书吏念判词。", "不是对象")


def test_the_editor_is_not_sent_round_the_room_and_the_program_looks_all_the_same():
    assert "谁没有应" not in AT_LENGTH + EDIT_SYSTEM and "最要紧的那一个" in AT_LENGTH and "旁的人没有事做就不写到他" in EDIT_SYSTEM

    async def completion(_settings, _messages, *, validate, **_kwargs):
        answer = {"places": [], "left": [], "edits": [{
            "n": [1], "from": "P2-S1", "to": "P2-S1",
            "text": "孟川在衣摆上蹭了蹭手，走到堂心跪下。书吏没有催；钟四娘没有出声；知府也没接话。",
        }]}
        validate(answer)
        return answer, []

    finding = {
        "severity": "medium", "category": "还没写到位", "ids": [], "message": "缺的是“在衣摆上蹭了蹭手”，请在正文里写出来",
        "suggestion": "", "authority": "", "confirmed": "",
    }
    result = asyncio.run(edit_findings("章", DRAFT, [finding], settings={}, completion=completion))
    assert "孟川在衣摆上蹭了蹭手，走到堂心跪下。书吏没有催。\n\n书吏念了一遍判词。" in result.draft


def test_not_opening_ones_mouth_counts_as_a_silence_too():
    written = "钟四娘没有开口。知府没有出声。“没有应的？”裴让之没有接话。药没有应验，也没有动静。"
    assert silences_in(written) == 3 and "已经有 3 处" in silences_so_far(written)
