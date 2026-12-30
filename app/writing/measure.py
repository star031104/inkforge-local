"""What a page is made of, next to pages that people have written.

A list of worn words is always a step behind.  Told that 左手 and 袖口 had been
written too often, the model wrote them a third as often as before, and 按、压、
摸、抽 rose by as much: the same small movements in other words.  And no list
shows what is not there.  In ten chapters of thirty, the one the whole book ran
towards among them, the reader is never told once what the lead thinks.

So whole kinds are counted, and held against two novels of the nineteen-thirties:

    of a thousand characters told       骆驼祥子   啼笑因缘续集   thirty chapters of ours
    small movements of the hands               2              4                        26
    words for what somebody thinks            14             10                         1
    characters to a sentence                  25             19                        15
    speeches of thirty characters            16%            31%                        5%

Nobody has to write like Lao She.  But ten times as many hands and a tenth of the
thoughts is no matter of taste, and it had been asked for: 抽象判断后立刻用动作、
物件落地 stood in every brief.  Nothing here lowers a score; whoever writes the next
scene is told what the ones before it are short of.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from statistics import mean
from typing import Any, NamedTuple

_SPOKEN = re.compile(r"“[^”\n]*”?|「[^」\n]*」?|『[^』\n]*』?|\"[^\"\n]*\"?")
_OTHER = re.compile(r"[^\u3400-\u9fff]+")
_ENDS = re.compile(r"[。！？!?…\n]+")
# 按规矩, 抵债, 推算 and 抽空 move no hand.
_NO_HAND = re.compile(
    r"按(?:[照理说例时期月日年规律察钮键劳天]|部就班|兵不动)|压(?:[力根低迫抑价数倒轴])|推(?:[算辞测断迟荐托行进广理说敲崇销举磨]|己及人)"
    r"|抵(?:[债达押赖制抗挡消触罪命账作]|得上|不过|[了掉]?[一二两三四五六七八九十百千半几数])|抽(?:[空签屉象搐泣查烟奖样丁]|冷子)|端(?:[午正详倪庄]|茶送客)|[一两尖末顶上下极开争云]端"
    r"|搭(?:[话腔档理救配讪])|扣(?:[押子除留]|人心弦)|夹(?:[层子克杂袄道])|敲(?:[诈定门鼓锣钟更]|竹杠)|拍(?:[照摄卖戏板]|电影|马屁)"
    r"|扶(?:[手持梯养])|递[增减]|抹[布黑煞零]|摸[索底清]|拨[款人给银]|搁[浅置]|抬[头价举杠眼]|摊[子派牌贩]|拉扯|扯[谎淡皮]|掐[指算]"
)
_HAND = re.compile(r"[按压抬搁摸捏攥掖夹扶端递拍敲摊抹蹭掐抵搭拢拽扯扣拨揉拎抽推]")
_MIND = re.compile(
    r"想(?![来必象像念])|觉得|觉着|感到|知道|晓得|明白|怕(?!是)|盼|后悔|疑心|以为|记得|忘[了不记]|舍不得|恨|愁|巴不得|宁[可愿]|打算|但愿"
    r"|心[里中想]|琢磨|寻思|担[心忧]|希望|情愿|愿意|不甘|惦记|庆幸|惭愧|委屈|犹豫|拿不定|何必|难道|究竟|莫非|兴许|也许|大概"
)
# What people write, of a thousand characters: the reader of a report is told what these were taken from.
HUMAN = {"hands": (2, 4), "mind": (10, 14), "sentence": (19, 25), "long": (16, 31)}
MODELS = "《骆驼祥子》和《啼笑因缘续集》"
# Three times what the busier of the two has, and a third of what the more silent one tells.
HANDS_MOST, MIND_LEAST = 10.0, 3.0
SENTENCE_LEAST, LONG_SPEECH, LONG_LEAST = 17.0, 30, 0.08
# Fewer characters than this say nothing about a habit, and fewer speeches.
FEWEST_CHARS, FEWEST_SPEECHES = 400, 12
SHOWN = 4
# 他把香摸出来，捏在手里: two of them in a sentence, or one in a sentence that has room for nothing else.
BUSY, CROWDED, BUSIEST = 2, 18, 8


class Measure(NamedTuple):
    chars: int
    hands: float
    common: list[tuple[str, int]]
    mind: float
    sentence: float
    speeches: int
    long: float


def _size(text: str) -> int:
    return len(_OTHER.sub("", text))


def measure(text: str) -> Measure:
    """The page in numbers: what is told by itself, and what is said aloud by itself."""
    told, speeches = _SPOKEN.sub("。", text), [size for speech in _SPOKEN.findall(text) if (size := _size(speech))]
    chars = _size(told)
    hands = Counter(_HAND.findall(_NO_HAND.sub("〇", told)))
    sentences = [size for part in _ENDS.split(told) if (size := _size(part))]
    per = 1000 / max(1, chars)
    return Measure(
        chars, sum(hands.values()) * per, hands.most_common(SHOWN), len(_MIND.findall(told)) * per,
        mean(sentences) if sentences else 0.0, len(speeches), sum(size >= LONG_SPEECH for size in speeches) / max(1, len(speeches)),
    )


def hands_in(sentence: str) -> int:
    """How many small movements of the hands a sentence tells of, outside what is said aloud."""
    return len(_HAND.findall(_NO_HAND.sub("〇", _SPOKEN.sub("。", sentence))))


def busiest(sentences: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """Of ``(number, sentence)`` those that tell of little but hands, the fullest of them, in the order of the page."""
    found = []
    for number, (unit, sentence) in enumerate(sentences):
        told = _SPOKEN.sub("", sentence)
        if (hands := hands_in(sentence)) and told.strip() == sentence.strip() and (hands >= BUSY or _size(told) <= CROWDED):
            found.append((-hands / max(CROWDED // 2, _size(told)), number, unit, sentence))
    return [(unit, sentence) for _full, _number, unit, sentence in sorted(sorted(found)[:BUSIEST], key=lambda row: row[1])]


def short_of(text: str, what: str) -> list[str]:
    """What the pages ``what`` names have too much of, or lack, each as a word to whoever goes on with them."""
    page, lines = measure(text), []
    if page.chars < FEWEST_CHARS:
        return lines
    if page.hands >= HANDS_MOST:
        most = "、".join(f"“{word}”" for word, _count in page.common)
        lines.append(
            f"{what}，叙述里手上的小动作每千字 {page.hands:.0f} 处，{most}最多，人写的小说只有 {HUMAN['hands'][0]} 到 {HUMAN['hands'][1]} 处。"
            "往下写，手怎么放、东西怎么挪，不改变局面的一处也不写。"
        )
    if page.mind < MIND_LEAST:
        lines.append(
            f"{what}，读者几乎看不到人物心里在想什么。往下写，把他怎么想的直接说出来：怕什么，图什么，拿什么跟什么比，怎么会拿定这个主意；"
            "照他自己的口气连着写几句，不用动作代替。"
        )
    if page.sentence < SENTENCE_LEAST:
        lines.append(f"{what}，叙述平均一句只有 {page.sentence:.0f} 个字，读着一顿一顿的。往下写，连着的几件事、一件事的来由，放进一个长一点的句子里说完，长短掺着用。")
    if page.speeches >= FEWEST_SPEECHES and page.long < LONG_LEAST:
        lines.append(f"{what}，人人说话都只有短短一句。往下写，轮到有人解释、求人、争辩、说自己的事，让他一口气把话说全，三五句连着说。")
    return lines


def last_pages(project: dict[str, Any], index: int, chapters: int) -> str:
    """The text of so many chapters before chapter ``index + 1``."""
    return "\n".join(
        str(item.get("content", "") or "") for item in project.get("chapters", [])[max(0, index - chapters):index] if isinstance(item, dict)
    )
