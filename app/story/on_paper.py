"""What stands on a page stands there still when the page is unfolded again.

In the twelfth chapter the lead copies eleven torn lines and stops at the fourth: half a 陈, the rest is gone.  In the
nineteenth he reads them out, and the fourth says 吴二狗, every character of it, while 陈阿四 is the first.  The plan had
eleven lines, seven of them whole, and nothing about which.  The page itself was seven chapters away, and nobody who
planned, wrote or read the new chapter had it before him.

So whoever has to do with a paper again gets the sentences that tell what is written on it, and a line that is counted out,
第四行, is held against the same line of an earlier chapter.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable
from typing import Any

from app.story.cast import cast_names
from app.story.clauses import pairs
from app.story.evidence import split_draft_units
from app.story.matters import chapter_day

_NUMBER = "一二三四五六七八九十百零〇两\\d"
# 第四行, 第三页: one place of something written, and the same one whenever it is named again.
_PLACE = re.compile(rf"第[{_NUMBER}]+(?:行|页|条|栏|列|格|段|款|笔(?!钱|账|债))")
# 剩“十七”两个小字, 刻着“宇十七”, 半个“陈”字: words quoted off a thing, not said by anybody.
_OFF_IT = re.compile(
    r"(?:剩|余|是|写|刻|印|题|签|标|注|个|着|了|出|字|批|画|有)(?:的是|一行|[几两三]个字)?(?:“[^”\n]{1,16}”)+"
    r"|(?:“[^”\n]{1,16}”)+(?:[几两三四五六七八九十]个(?:小|大)?字|字样|字)"
)
_PAPER = re.compile(
    r"页|册|簿|名单|书信|来信|信[封纸笺]|封信|遗书|契|帖|券|碑|榜|清单|单子|票据|收据|字据|欠条|便条|纸条|字条|签|札|卷宗|案卷|档案|稿|剧本"
    r"|牌[子匾]?|匾|日记|照片|合同|笔记|图纸|地图|草图|标签|遗嘱|刻字|铭文|残[页片文卷]|药方|方子|处方|病历|化验单|报告|告示|布告|口供|供词"
    r"|[棋乐曲琴剑刀拳]谱|短信|邮件|留言|聊天记录"
)
_LITTLE = re.compile(r"[不了的地得着过我你他她它这那从把被在是有也就再来去上下里外一]")
_CLAUSES = re.compile(r"[。；！？\n]")
# So many telling pairs of characters that few chapters have, and so rare all together, and a line of the plan and an old
# passage speak of the same paper.
SAME_PAPER, FEW, ENOUGH = 3, 3, 7.0
CHAPTERS, SENTENCES, LONGEST = 2, 6, 80
# 吴二狗, 陈阿四家: what somebody reads aloud from one line; a longer one is told and not read.
LONGEST_LINE = 12
# “第十一行有，剔了。” does not say what stands there.
_TELLS_OF_IT = re.compile(r"(?:没?有|无|[全缺空在对错]|不对|也是|看不|认不|念|抄|划|改|漏|少|多|怎么|呢|[，。？！])")


def places(text: Any) -> set[str]:
    """第四行, 第三页: every place of something written that a text counts out."""
    return set(_PLACE.findall(str(text or "")))


def places_before(project: dict[str, Any], index: int) -> set[str]:
    return set().union(*(places(chapter.get("content")) for chapter in project.get("chapters", [])[:index]))


def read_off(sentence: str, place: str) -> str:
    """What is written in ``place``, as a sentence tells it: 陈 in 录到第四行……半个“陈”字; ``""`` when it does not say."""
    before, _, after = sentence.partition(place)
    after = _PLACE.split(after)[0]  # 第九行全，第十一行缺了半个字，前头一个“孙”: that is not the ninth
    aloud = re.sub(r"^[，：、 是写着]*(?:[那这]个)?", "", after)
    if before.count("“") > before.count("”") and not aloud.startswith("“"):
        said = "" if _TELLS_OF_IT.match(aloud) else aloud
    else:
        quoted = re.search(r"[“「]([^”」\n]+)", after)
        said = quoted[1] if quoted else ""
    said = re.split(r"[，。；！？…”」：]", said)[0].strip()
    return said if 0 < len(said) <= LONGEST_LINE else ""


def written_otherwise(texts: Iterable[str]) -> list[tuple[str, tuple[int, str, str], tuple[int, str, str]]]:
    """``(第四行, (chapter, what stands there, the sentence), the same in a later chapter)`` where the two have nothing in common."""
    found, known = [], {}
    for number, text in enumerate(texts, start=1):
        here: dict[str, tuple[int, str, str]] = {}
        for _unit, _start, sentence in split_draft_units(str(text or "")):
            for place in places(sentence):
                if said := read_off(sentence, place):
                    here.setdefault(place, (number, said, sentence.strip()))
        for place, row in here.items():
            before = known.setdefault(place, row)
            if before is not row and not set(before[1]) & set(row[1]):
                found.append((place, before, row))
    return found


def _reads(sentence: str) -> bool:
    return bool(_PLACE.search(sentence) or _OFF_IT.search(sentence))


def paper_lines(plan: Any) -> list[str]:
    """The lines of a chapter's plan that may speak of a paper."""
    plan = plan if isinstance(plan, dict) else {}
    scenes = [scene for scene in plan.get("scenes") or [] if isinstance(scene, dict)]
    return [
        str(line) for line in (
            plan.get("goal"), plan.get("turning_point"), *(plan.get("hard_facts") or []),
            *(scene.get(key) for scene in scenes for key in ("want", "choice", "outcome", "by")),
        ) if line
    ]


def as_it_was_written(project: dict[str, Any], index: int, lines: Iterable[Any], shown: Iterable[int] = ()) -> str:
    """What earlier chapters have written on the papers that ``lines`` speak of; ``shown`` chapters lie open already."""
    names, open_pages = sorted(cast_names(project), key=len, reverse=True), set(shown)
    texts = {
        number: text for number, chapter in enumerate(project.get("chapters", [])[:index], start=1) if (text := str(chapter.get("content", "") or ""))
    }
    asked: list[tuple[set[str], set[str]]] = []
    for clause in (part for line in lines for part in _CLAUSES.split(str(line or "")) if _PAPER.search(part)):
        heads = {found[0][-1] for found in _PAPER.finditer(clause)}
        for name in names:
            clause = clause.replace(name, "|")
        asked.append(({pair for pair in pairs(clause) if not _LITTLE.search(pair)}, heads))
    wanted = set().union(*(words for words, _heads in asked)) if texts else set()
    there = {number: {pair for pair in wanted if pair in text} for number, text in texts.items()}
    seen = Counter(pair for found in there.values() for pair in found)
    rare = {pair: math.log(1 + len(texts) / count) for pair, count in seen.items() if count <= max(FEW, len(texts) // 4)}
    units: dict[int, list[str]] = {}
    found: dict[int, dict[int, float]] = {}
    for words, heads in asked:
        best = (ENOUGH, 0, 0)
        for number in texts:
            own = [pair for pair in words & there[number] if pair in rare]
            if number in open_pages or len(own) < SAME_PAPER or sum(rare[pair] for pair in own) < ENOUGH:
                continue
            rows = units.setdefault(number, [sentence.strip() for _unit, _start, sentence in split_draft_units(texts[number])])
            if not any(map(_reads, rows)):
                continue  # it was mentioned there, and nobody read a word of it
            for place in range(len(rows)):
                passage = "".join(rows[place:place + 2])
                shared = [rare[pair] for pair in own if pair in passage]
                if len(shared) >= SAME_PAPER and any(head in passage for head in heads):
                    best = max(best, (sum(shared), number, place))
        if best[1]:
            here = found.setdefault(best[1], {})
            here[best[2]] = max(here.get(best[2], 0.0), best[0])
    parts = []
    for number in sorted(sorted(found, key=lambda chapter: -sum(found[chapter].values()))[:CHAPTERS]):
        rows = units[number]
        close = sorted(found[number], key=lambda place: -found[number][place])[:2]
        around = {place + step for place in close for step in (0, 1) if place + step < len(rows)}
        written = {place for place, sentence in enumerate(rows) if _reads(sentence)} - around
        kept = sorted([*sorted(around), *sorted(written, key=lambda place: min(abs(place - other) for other in close))][:SENTENCES])
        day = chapter_day(project, number - 1)
        said = "".join(
            ("" if not at or kept[at - 1] == place - 1 else "……") + rows[place][:LONGEST] for at, place in enumerate(kept)
        )
        parts.append(f"- {f'{day}那一章' if day else '前面'}写的：{said}")
    return "\n".join(parts)
