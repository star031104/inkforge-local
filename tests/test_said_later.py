"""An earlier chapter is put right so that it agrees with what later chapters have already said of the same thing."""
from __future__ import annotations

import asyncio

from app.llm.completion import ModelOutputTruncatedError
from app.review.repair_list import ASKED_SYSTEM, CHECK_SYSTEM, FITS_SYSTEM, carry_out
from app.review.said_later import CLASH, FINE, LATER_SYSTEM, against_what_follows, said_later

ENTRY = {
    "id": "r1", "source": "整卷回顾", "category": "整卷回顾·伏笔", "severity": "high",
    "message": "第1章约好“九月十三当众开匣”，第2章直接跳到十四，没有交代开匣为何没办成",
    "suggestion": "在小满进门前加一句交代为何没办成，如掌柜没有来、钥匙找不到",
}
PAGE = "十四日清早，小满推门进了铺子。\n\n“匣子还在柜上。”老周说。\n\n小满把伞靠在门边，坐了下来。"
SLIP = "伙计从袖里摸出纸条，念：“九月十三，掌柜来开匣，老周按住匣盖，说衙门没有人在场，当众开不得。”"


def _book() -> dict:
    return {"chapters": [
        {"id": "1", "content": "“九月十三，当众开匣。”掌柜说。"},
        {"id": "2", "content": PAGE},
        {"id": "3", "content": "天又下起雨来，街上没有人。\n\n小满把伞收了，在铺子里坐到天黑。\n\n掌柜在柜后头打算盘。"},
        {"id": "4", "content": f"雨停了。\n\n{SLIP}\n\n小满没有说话。\n\n老周把茶端上来，又端了下去。"},
        {"id": "5", "content": ""},
    ]}


def test_the_lines_behind_that_speak_of_the_same_thing_are_found():
    assert said_later(_book(), 1, ENTRY) == [f"第4章：{SLIP}"]
    assert said_later(_book(), 3, ENTRY) == [] == said_later(_book(), 4, ENTRY), "nothing is written behind it"
    assert said_later(_book(), 1, {"message": "这一段说话太长，压到两个来回", "suggestion": ""}) == []


def _carry(texts: list[str], verdicts: list[tuple[str, str]], later: list[str]):
    asked, held, left, judged = [], [], list(texts), list(verdicts)

    async def completion(_settings, messages, *, validate=None, **_options):
        system, user = (message["content"] for message in messages)
        if system == ASKED_SYSTEM:
            asked.append(user)
            answer = {"edits": [{"n": [1], "from": "P1-S1", "to": "P1-S1", "text": left.pop(0)}]}
        elif system == CHECK_SYSTEM:
            answer = {"checked": [{"n": 1, "now": "昨日匣子没开成", "verdict": "做到了", "why": ""}]}
        elif system == FITS_SYSTEM:
            answer = {"places": [{"n": 1, "around": "通", "again": "没有", "agree": "合", "what": ""}]}
        elif system == LATER_SYSTEM:
            held.append(user)
            verdict, what = judged.pop(0)
            answer = {"checked": [{"n": 1, "here": "掌柜没来", "there": "掌柜来了", "verdict": verdict, "what": what}]}
        else:
            return {"threads": [], "issues": []}, []
        try:
            validate(answer)
        except ValueError as exc:
            raise ModelOutputTruncatedError(str(exc)) from exc
        return answer, []

    carried = asyncio.run(carry_out("匣", PAGE, [{**ENTRY, "later": later}], settings={}, completion=completion))
    return carried, asked, held


WRONG, RIGHT = "十四日清早，小满推门进了铺子。昨日匣子没开成，掌柜没来。", "十四日清早，小满推门进了铺子。昨日匣子没开成，掌柜来了，老周不让。"


def test_what_is_written_agrees_with_them_or_is_written_anew():
    """The review had said 如掌柜没有来, and three chapters on he had come."""
    later = said_later(_book(), 1, ENTRY)
    carried, asked, held = _carry([WRONG, RIGHT], [(CLASH, "掌柜来没来"), (FINE, "")], later)
    assert "后面的章已经写定：" in asked[0] and SLIP in asked[0] and SLIP in held[0] and WRONG in held[0]
    assert "和第4章已经写定的对不上：掌柜来没来" in asked[1]
    assert RIGHT in carried.draft and WRONG not in carried.draft and [item["id"] for item in carried.done] == ["r1"]


def test_what_cannot_be_brought_to_agree_leaves_the_chapter_as_it_was():
    carried, _asked, _held = _carry([WRONG, WRONG], [(CLASH, "掌柜来没来")] * 2, said_later(_book(), 1, ENTRY))
    assert carried.draft == PAGE and "和第4章已经写定的对不上" in carried.left[0]["why"]


def test_nobody_is_asked_where_nothing_behind_speaks_of_it():
    carried, asked, held = _carry([WRONG], [], [])
    assert WRONG in carried.draft and not held and "后面的章已经写定" not in asked[0].split("【正文")[0].split("建议")[-1]

    async def never(*_args, **_options):
        raise AssertionError("there is nothing to hold it against")

    assert asyncio.run(against_what_follows([(1, WRONG), (2, "")], {2: [SLIP]}, "", {}, never)) == {}
