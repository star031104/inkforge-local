"""Gestures and silences the last chapters leaned on too hard.

Fatigue phrases are exact strings that repeat; this is the habit behind them.
A character with a hurt hand reaches for everything "with the left hand", and
every exchange stops at an unanswered question.  The writer gets a reminder
with the counts, and nothing here lowers a score.
"""
from __future__ import annotations

import re
from typing import Any

WINDOW = 3
GESTURES = (
    "左手", "右手", "手指", "食指", "中指", "指节", "指腹", "指尖", "掌心", "掌根", "手背", "手腕",
    "袖口", "袖子", "衣襟", "衣角", "喉结", "喉咙", "眉头", "眉毛", "目光", "眼皮", "嘴角", "嘴唇",
    "下巴", "后颈", "肩膀", "脊背", "胸口", "呼吸", "牙关", "额头",
)
SILENCES = (
    "没答", "没接", "没说话", "没作声", "没吭声", "没应", "没再说", "没再问", "没开口", "没抬头",
    "没有回答", "没有说话", "没看他", "没看她", "沉默",
)
GESTURE_DENSITY = 1.0
SILENCE_DENSITY = 1.4
MIN_COUNT = 8
MAX_WORDS = 4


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
    silences = sum(text.count(word) for word in SILENCES)
    return worn[:MAX_WORDS], silences if silences >= MIN_COUNT and silences / thousands >= SILENCE_DENSITY else 0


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
            f"最近几章用“没答话、没抬头、沉默”之类收住对话 {silences} 次。本章让人物把话说出来："
            "答偏、反问、岔开、讨价还价都行，只在真正要紧的一处留白。"
        )
    return "\n".join(lines)
