"""Gestures and silences the last chapters leaned on too hard.

Fatigue phrases are exact strings that repeat; this is the habit behind them.
A character with a hurt hand reaches for everything "with the left hand", and
every exchange stops at an unanswered question.  The writer gets a reminder
with the counts, and nothing here lowers a score.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from app.writing.measure import last_pages, short_of

WINDOW = 3
GESTURES = (
    "左手", "右手", "手指", "食指", "中指", "指节", "指腹", "指尖", "掌心", "掌根", "手背", "手腕",
    "袖口", "袖子", "衣襟", "衣角", "喉结", "喉咙", "眉头", "眉毛", "目光", "眼皮", "嘴角", "嘴唇",
    "下巴", "后颈", "肩膀", "脊背", "胸口", "呼吸", "牙关", "额头",
)
# A reaction told by what somebody does not do.
_SILENCE = re.compile(
    r"没有?(?:答|接|说话|作声|吭声|出声|应(?![该当有付对验])|搭[话腔]|再说|再问|开口|抬头|回头|看[他她]|动(?![静过用手笔筷]))"
    r"|没有回答|不(?:说话|作声|吭声)|沉默"
)
# 顿了一下, 看了一眼, 应了一声: nothing happens, and it stands between any two lines of speech.
_LIGHT = re.compile(r"[\u4e00-\u9fff]了(?:一下|两下|一眼|一声|一会儿|一息|片刻|一阵)")
_SPOKEN = re.compile(r"“[^”]*”|「[^」]*」")
GESTURE_DENSITY = 1.0
SILENCE_DENSITY = 1.6
LIGHT_DENSITY = 3.0
MIN_COUNT = 8
MAX_WORDS = 4
# So many in the scenes of one chapter, and the next one is told.
CHAPTER_SILENCES = 3
# 添了一行, 写完把窄条卷起, 笔尖在纸上落定: the last thing we see is somebody's entry.
_ENTRY = re.compile(
    r"(?:笔|炭条)[^。！？\n“”]{0,8}(?:落|划|写|添|点)|写完[^。！？\n“”]{0,6}(?:纸|册|簿|本|卷|条|单)|落(?:下)?[一两几半][^。！？\n“”]{0,2}(?:字|行|笔|句)"
    r"|(?:写|添|记|抄|填)(?:了|下|上|完|进)[^。！？\n“”]{0,8}(?:[一两几半]\s*(?:行|笔|句|个字)|纸|册|簿|本子|窄条)"
)
LAST_WORDS = 160
SAME_ENDS = 2


def worn_words(project: dict[str, Any], index: int) -> tuple[list[tuple[str, int]], int]:
    """``([(gesture, count)], silences)`` over the last chapters; empty and 0 when in measure."""
    texts = [
        str(item.get("content", "")) for item in project.get("chapters", [])[max(0, index - WINDOW):index]
        if isinstance(item, dict) and str(item.get("content", "")).strip()
    ]
    text = "".join(texts)
    thousands = len(re.sub(r"\s", "", text)) / 1000
    if thousands < 1:
        return [], 0
    counts = sorted(((text.count(word), word) for word in GESTURES), reverse=True)
    worn = [(word, count) for count, word in counts if count >= MIN_COUNT and count / thousands >= GESTURE_DENSITY]
    silences = len(_SILENCE.findall(text))
    return worn[:MAX_WORDS], silences if silences >= MIN_COUNT and silences / thousands >= SILENCE_DENSITY else 0


def light_touches(project: dict[str, Any], index: int) -> tuple[int, list[str]]:
    """``(count, the commonest ones)`` of the movements that only fill a pause; ``(0, [])`` when in measure."""
    text = "".join(
        _SPOKEN.sub("", str(item.get("content", ""))) for item in project.get("chapters", [])[max(0, index - WINDOW):index]
        if isinstance(item, dict)
    )
    found = _LIGHT.findall(text)
    if len(found) < MIN_COUNT or len(found) < LIGHT_DENSITY * len(re.sub(r"\s", "", text)) / 1000:
        return 0, []
    return len(found), [word for word, _count in Counter(found).most_common(3)]


def silences_in(text: str) -> int:
    """How often the text, outside what is said aloud, tells of somebody who does not answer or stir."""
    return len(_SILENCE.findall(_SPOKEN.sub("", text)))


def silences_so_far(written: str) -> str:
    """A word to the writer of a scene when the scenes before it have let enough questions drop.

    What the last chapters did is no help here: one chapter had ten people
    who did not look up, did not move and did not answer, and the chapter
    before it had been in measure.
    """
    count = silences_in(written)
    return (
        f"这一章前面几场里，已经有 {count} 处拿“没应声、没抬头、没动、没答”代替反应。这一场让人物把话说出来，把事做出来："
        "答偏、反问、岔开都行；非留白不可的，只留最要紧的一处。"
    ) if count >= CHAPTER_SILENCES else ""


def ends_on_an_entry(text: Any) -> bool:
    """Whether the page stops on somebody who writes something down."""
    return bool(_ENTRY.search(_SPOKEN.sub("", str(text or "").rstrip())[-LAST_WORDS:]))


def another_end(project: dict[str, Any], index: int, written: str, last: bool) -> str:
    """A word to the writer of a scene when the pages before it stopped on an entry in somebody's notebook.

    Four chapters running a guard wrote one line on his slip and sat down again.
    The first time it is a threat; by the third the reader has shut the book
    before the brush is wet.
    """
    chapters = project.get("chapters", [])[:index]
    noted = [number for number, chapter in enumerate(chapters, start=1) if isinstance(chapter, dict) and ends_on_an_entry(chapter.get("content"))]
    lately = [number for number in noted if number > index - WINDOW]
    if last and len(lately) >= SAME_ENDS:
        before = f"第{'、'.join(map(str, lately))}章都停在有人提笔写一行上"
    elif written and ends_on_an_entry(written):
        before = "上一场就停在有人提笔写一行上"
    else:
        return ""
    return (
        f"{before}，这一场的末了换一样：人往哪里去了，东西到了谁手里，一句没有说完的话，门外的动静，挑一样停住；"
        "除非章末结果写明了要动笔，末了一段里不提笔墨册子。"
    )


def worn_words_note(project: dict[str, Any], index: int) -> str:
    worn, silences = worn_words(project, index)
    lines = []
    if worn:
        lines.append(
            "最近几章写得太密的动作词：" + "、".join(f"“{word}”{count}次" for word, count in worn)
            + "。本章能不写就不写；旧伤、残疾这类固定特征，只在它让事情办不成或办得不一样时写一次，"
            "拿东西、走路、说话时不必交代用哪只手、碰到哪处衣裳。"
        )
    if silences:
        lines.append(
            f"最近几章用“没接话、没动、没抬头、沉默”之类代替反应 {silences} 次。本章让人物把话说出来，把事做出来："
            "答偏、反问、岔开、讨价还价都行，只在真正要紧的一处留白。"
        )
    count, common = light_touches(project, index)
    if count:
        lines.append(
            f"最近几章垫场的小动作写了 {count} 次，比如“{'”“'.join(common)}”。对话中间、段落收尾处的这类动作，本章能删就删；"
            "留下来的要让事情变样：东西换了地方、话被打断、别人看出了什么。"
        )
    return "\n".join([*lines, *short_of(last_pages(project, index, WINDOW), "最近几章")])
