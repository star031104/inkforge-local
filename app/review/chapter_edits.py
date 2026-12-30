"""Correct confirmed findings with the whole chapter in view.

Rewriting every quoted sentence in a call of its own mended the sentence and
broke the chapter.  The lamp turned red in one paragraph was turned red again
in the next scene; a cut through the middle of a line of dialogue made the
model write the other half as well, so it stood there twice; and what the
critics had not quoted, a repeated figure or a thought about the wrong drum,
stayed wrong.  Here one call reads all findings and the numbered chapter,
looks for every place a finding touches and answers with a short list of
replacements.  The program puts them in, so a sentence nobody had to touch
cannot change.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.review.bystanders import quieter
from app.review.moved import moved
from app.review.page_reading import PROOF
from app.review.stumps import stump_note, stumps
from app.story.chapter_boundary import opens_on
from app.story.chapter_contract import unfinished_items
from app.story.evidence import number_draft, split_draft_units, told_before
from app.story.fact_slips import SLIPS
from app.story.told_often import CIRCLING
from app.writing.prose import PAIRS, SPEECH, _sanitize_generated_prose, closes_first, opens_twice, quote_style, same_quotes

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# More serious findings than this and mending leaves little of the text: the chapter is written again.
MAX_FINDINGS = 12
MAX_SHARE = 0.5
# This many characters of an untouched neighbour inside a replacement mean it was written twice.
ECHO = 12
ECHO_WINDOW = 400
CONTRACT_CHARS = 2400
# As much of a speech as this has to be the same, or what came back for it is no speech any more.
SAME_SPEECH = 0.5
_WEIGHT = {"high": "重", "medium": "中", "low": "轻"}
# What is missing is put in at one place; the others the model lists are no mistakes.
UNWRITTEN = "还没写到位"
_ID = re.compile(r"P(\d+)\s*-\s*S(\d+)", re.IGNORECASE)
_MARKER = re.compile(r"[\[【]?P\d+\s*-\s*S\d+[\]】]?", re.IGNORECASE)
_SPACE = re.compile(r"\s+")
_BREAKS = re.compile(r"[ \t　]*\n(?:[ \t　]*\n)*")
_WORDS = re.compile(r"\W+")
_CLAUSES = re.compile(r"[，。；！？\n]+")
_HAN = re.compile(r"[\u3400-\u9fff]+")
# 自己, 没有, 这一: words that any two sentences may have in common.
_PLAIN = re.compile(r"[的了着过是在有不没也还就都又再这那他她它我你己]")
# So many characters in one run are taken from a page and not found again by chance.
COPIED = 7
# What somebody said back then may have to be quoted to the letter; how he bent down to say it may not.  Shorter runs
# than this are a name and what everybody does: 裴让之从袖里取出.
REPLAYED = 10
_SPOKEN = re.compile(r"[“「『][^”」』]*[”」』]?")
# 孟川无来源, 视角无从得知: the finding is that he cannot know it.
_NO_WAY_TO_KNOW = re.compile(
    r"(?:无|没有)(?:来源|渠道|途径)|无从(?:得?知|知[道晓]|得来)|知情边界|限知|越界|(?:不该|不应|不可能|不会|还不能|还不该)(?:已经)?(?:得?知|知[道晓])|未公开|是[^，。；]{1,8}的秘密"
)
_SENTENCES = re.compile(r"[^。！？!?\n]*[。！？!?]*[”」』]?\n*")

_TEXT = {"type": "string"}
_IDS = {"type": "array", "items": _TEXT}
EDITS_SCHEMA = object_schema({
    "places": {"type": "array", "items": object_schema({"n": {"type": "integer"}, "ids": _IDS}, ["n", "ids"])},
    "edits": {"type": "array", "items": object_schema(
        {"n": {"type": "array", "items": {"type": "integer"}}, "from": _TEXT, "to": _TEXT, "text": _TEXT},
        ["n", "from", "to", "text"],
    )},
    "left": {"type": "array", "items": object_schema({"n": {"type": "integer"}, "why": _TEXT}, ["n", "why"])},
}, ["edits"])

# How a replacement is written down, for whoever changes a chapter.
EDITS_FORMAT = """每处改动写成 edits 里的一条。from 和 to 是要换掉的第一句和最后一句的编号，只换一句就写同一个编号；text 是换上去的完整文字。
- text 只写换掉的这几句。前后没有换的句子已经在正文里，不要再写一遍。
- 一段话被编成好几句时，要连同引号整段换掉，引号必须成对。
- 要另起一段，就在 text 里换行；整句删去，就把 text 写成空字符串。
- 各条的编号不得重叠，按正文先后排列。
places 写每个问题在全章里的全部位置；每个标着“重”“中”的问题都要在 edits 里有改动，确实不该改的写进 left 并说明原因，不超过30字。
只返回 JSON：{"places":[{"n":1,"ids":["P3-S2","P9-S1"]}],"edits":[{"n":[1],"from":"P3-S2","to":"P3-S2","text":"换上去的文字"}],"left":[{"n":2,"why":"原因"}]}"""

EDIT_SYSTEM = """你是中文长篇小说的定稿编辑。输入是编了号的一章正文，和审校已经确认的问题。让这些问题从全章里消失，其余文字一个字都不动。
做法：
1. 先通读全章，把每个问题出现的每一处都找出来。审校给的编号只是例子：同一个错还会出现在后面的复述、念头、对话、记下的数目里，也会出现在东西的样子和去向里。
2. 一处改了，后面受它牵连的句子一起改。东西换了样子，人换了位置，某句话没有说过，后文就不能再照原来的写。改完把每一处和它前后各三句连起来读一遍：后一句的回答、动作还接不接得上改过的话，接不上的一起改。
3. 用最少的改动。能换几个字就不重写整句，能删一句就不补一段。
4. 给了“以此为准”的，正文和它不合的说法一律照它改正，写得像本来就是这样，不解释，不补来历。写着“复判认定”的，只改它认定的那一处和受它牵连的句子；问题里说的别处是头一个人猜的，本来写对的不要跟着改。
5. 同一个错出在几处，要说明白的那句话只在头一处说一次，别处只把数目、名字、说法换对；几处写上同一句解释，读者会觉得是补丁。
6. 说正文缺了什么的，找最自然的一处补进去，一两句，写成动作、说话或看得见的东西，不写成交代。写明是“这一章的大事”的，不是一两句的事：补在它本来该发生的那一处，写 150 到 400 字，轮到哪一个写哪一个，用资料里有的名字和数目；在场的人里只写应得最要紧的那一个，他说了什么、伸手做了什么，旁的人没有事做就不写到他；原来一句话带过去的那一句换掉，前后的话改得接上。任务的原话是写给你看的纲要，不搬进正文，更不塞进人物嘴里：换成他这个人在那时候会说的话。补进去的事，要让人站在原来的地方、用那一会儿工夫就办得到：离得远看不清小东西，背对着看不见身后，话没说完来不及做完一件大事。要补人物明白、断定一件事的，写出他当场看见、摸到、听见的是哪一样，读者看得出他怎样想到这里；凭的东西不够，就写他起了疑心，不写成断定。要补一个人是谁、做什么的，借旁人叫他的一声、他手里的家什、认得他的人看他的一眼带出来，不让他自己站出来报姓名、报来历。
7. 这一章要做到的事不能改没；换到另一场，开头交代的时辰、地方也不能改没，写错了就换成对的；人物说话的方式、叙述视角、原来的节奏都保持；不添新人物、新情节、新设定。
8. 标着“轻”的问题，如果改起来要牵动好几处，就不改。
""" + EDITS_FORMAT


@dataclass
class ChapterEdit:
    draft: str
    changed: int = 0
    left: list[str] = field(default_factory=list)
    # The replacements as they were put in, ``was`` with them, and why a point was left, by its number.
    rows: list[dict[str, Any]] = field(default_factory=list)
    reasons: dict[int, str] = field(default_factory=dict)
    # Changes that had nothing to do with any finding; they were not put in.
    idle: int = 0


def edit_event(edit: ChapterEdit) -> str:
    """What was done, for the run log."""
    return f"对照全章改了 {edit.changed} 处，其余文字没有动" + (
        f"；有 {len(edit.left)} 条意见没有照改（{'；'.join(edit.left[:2])}）" if edit.left else ""
    ) + (f"；顺手改的 {edit.idle} 处和这些问题不相干，没有采用" if edit.idle else "")


def _severity(item: dict[str, Any]) -> str:
    return str(item.get("severity", "")).lower()


def _rows(audit: dict[str, Any]) -> list[tuple[bool, dict[str, Any]]]:
    """``(found by the program, finding)`` for everything an audit reports."""
    local = audit.get("local_checks")
    return [
        (own, item)
        for own, listed in ((True, local.get("issues") if isinstance(local, dict) else None), (False, audit.get("issues")))
        for item in (listed if isinstance(listed, list) else []) if isinstance(item, dict)
    ]


def _worth_mending(own: bool, item: dict[str, Any]) -> bool:
    """Confirmed findings of weight, and small ones that point at a sentence."""
    if str(item.get("category", "")) == "长度" or item.get("self_cleared"):
        return False
    if _severity(item) in {"high", "medium"}:
        return own or bool(item.get("evidence_verified"))
    # Small remarks of the program are about habits, not about one sentence.
    return bool(
        item.get("source") == SLIPS or _circles(item)
        or (not own and item.get("evidence_verified") and not item.get("needs_review"))
    )


def _circles(item: dict[str, Any]) -> bool:
    """A chapter that reports the same things over and over.  It costs hardly a point, but it wants mending."""
    return item.get("category") == CIRCLING


def needs_new_text(audit: dict[str, Any]) -> bool:
    """Whether so much is wrong that mending would leave little of the chapter.

    What the proof-readers found is one sentence each, however many there are.
    """
    return sum(
        _worth_mending(own, item) and _severity(item) != "low" and not str(item.get("category", "")).startswith(PROOF)
        for own, item in _rows(audit)
    ) > MAX_FINDINGS


def places_of(draft: str, units: list[tuple[str, int, str]], item: dict[str, Any]) -> list[str]:
    """Ids of the sentences a finding quotes."""
    known = {unit_id for unit_id, _start, _sentence in units}
    found: list[str] = []
    evidence = item.get("evidence")
    for entry in evidence if isinstance(evidence, list) else []:
        entry = entry if isinstance(entry, dict) else {"quote": entry}
        ids = [f"P{int(a)}-S{int(b)}" for a, b in _ID.findall(str(entry.get("id", "")))]
        if ids and all(unit_id in known for unit_id in ids):
            found += ids
            continue
        quote = str(entry.get("quote", "") or "").strip()
        start = entry.get("start") if isinstance(entry.get("start"), int) else -1
        if start < 0 or not draft.startswith(quote[:12], start):
            start = draft.find(quote) if quote else -1
        if start >= 0:
            found += [unit_id for unit_id, begin, sentence in units if begin <= start < begin + len(sentence)]
    if str(item.get("category", "")) == "标点未闭合":
        found += [
            unit_id for unit_id, begin, _sentence in units
            if unit_id.endswith("-S1") and _uneven(_paragraphs_around(draft, begin, begin))
        ]
    return list(dict.fromkeys(found))[:8]


def _beyond_him(item: dict[str, Any]) -> bool:
    """Whether the finding is that somebody knows what he cannot know: what stands as its authority is the secret itself.

    韩敬斋的修塘银子就断 was a thought the lead had no way to.  Under 以此为准 the editor was shown what 韩敬斋 believes, and
    wrote it down word for word where the thought had been.
    """
    return bool(_NO_WAY_TO_KNOW.search("，".join(
        str(item.get(key, "") or "") for key in ("message", "suggestion", "reason", "second_look_note")
    )))


def _told_in(authority: str, earlier: Sequence[str]) -> int:
    """The number of the earlier chapter whose telling this is, 0 when it comes from a card, the plan or a list."""
    pieces = [run for run in _HAN.findall(_SPOKEN.sub(" ", authority)) if len(run) >= 5]
    whole = sum(map(len, pieces))
    if whole < COPIED:
        return 0
    return next((
        number for number in range(len(earlier), 0, -1)
        if 2 * sum(len(run) for run in pieces if run in earlier[number - 1]) > whole
    ), 0)


def findings_to_mend(draft: str, audit: dict[str, Any], earlier: Sequence[str] = ()) -> list[dict[str, Any]]:
    """What the editor is asked to change, the heaviest first; ``earlier`` is the text of the chapters before."""
    units = split_draft_units(draft)
    found = [
        {
            "severity": "medium" if _circles(item) or _severity(item) not in _WEIGHT else _severity(item),
            "category": str(item.get("category") or "问题"), "message": str(item.get("message", "")).strip(),
            "suggestion": str(item.get("suggestion", "") or "").strip(),
            "authority": str(item.get("authority_evidence", "") or "").strip(), "again": told_before(item), "beyond": _beyond_him(item),
            "confirmed": str(item.get("second_look_note", "") or "").strip(),
            "was": str(item.get("was", "") or ""), "was_wrong": str(item.get("was_wrong", "") or ""),
            "ids": places_of(draft, units, item),
        }
        for own, item in _rows(audit) if _worth_mending(own, item)
    ]
    found += [
        {"severity": "medium", "category": UNWRITTEN, "message": line, "suggestion": "", "authority": "", "ids": []}
        for line in unfinished_items(audit.get("contract_report"))
    ]
    found.sort(key=lambda row: list(_WEIGHT).index(row["severity"]))
    for row in found[:MAX_FINDINGS]:
        if row["authority"] and not (row.get("again") or row.get("beyond")) and (page := _told_in(row["authority"], earlier)):
            row.update(page=page, told=_SPOKEN.sub("", earlier[page - 1]))
    return found[:MAX_FINDINGS]


def _describe(number: int, row: dict[str, Any]) -> str:
    return "\n".join(part for part in (
        f"{number}.（{_WEIGHT[row['severity']]}）[{row['category']}] {row['message']}",
        f"   复判认定：{row['confirmed']}" if row.get("confirmed") else "",
        # Under 以此为准 the editor wrote the very sentence down that the reader was not to have twice.
        (f"   读者已经读过的原话（这一处要写得和它不一样，不把它的字句搬过来）：{row['authority'][:240]}" if row.get("again")
         else f"   他还不知道的就是这一件（只给你看，好认得出是哪一处；正文里不写出来，也不换一种说法写出来，多半删掉那半句就行）：{row['authority'][:240]}"
         if row.get("beyond") else
         # Two names were read out in the wrong order; the man who had leaned over the slate eight chapters ago leaned over it again.
         f"   以此为准（第{row['page']}章写过，读者看过了：只拿来对次序、名字、数目、谁做的、东西在哪，不把那时候的动作和话搬过来再演一遍）："
         f"{row['authority'][:240]}" if row.get("page")
         else f"   以此为准：{row['authority'][:240]}") if row["authority"] else "",
        f"   审校指出的位置：{'、'.join(row['ids'])}" if row["ids"] else "",
        f"   建议：{row['suggestion'][:200]}" if row["suggestion"] else "",
        "   后面的章已经写定：\n" + "\n".join(f"     {line}" for line in row["later"]) if row.get("later") else "",
        f"   上一次照这一条改的没有用上，正文还是原来的：{row['short']}。这一次一步改到位，把这个避开" if row.get("short") else "",
        f"   上一次这一条没有动，说的是：{row['refused']}。" + (
            f"可是它引的“{row['standing'][:40]}”就在这一章里" if row.get("standing") else "提要求的人看过了"
        ) + "，还是要改；真的一个字都不该动，把缘故说到这一句上" if row.get("refused") else "",
        f"   这一处上一轮刚改过，原来写的是“{row['was']}”"
        + (f"，当时的毛病是：{row['was_wrong']}" if row["was_wrong"] else "")
        + "。改回去，那个毛病就又回来了。两头一起看，换一种两边都对得上的写法，牵连到的别处一起改。" if row.get("was") else "",
    ) if part)


def edit_messages(
    title: str, draft: str, findings: list[dict[str, Any]], contract: str = "", spoiled: list[str] | None = None,
    *, system: str = EDIT_SYSTEM, heading: str = "要改掉的问题",
) -> list[dict[str, str]]:
    asked = "\n".join(_describe(number, row) for number, row in enumerate(findings, start=1))
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(part for part in (
            f"【章节】{title}",
            f"【{heading}】\n{asked}",
            f"【这一章要做到的事，不能改没】\n{contract.strip()[:CONTRACT_CHARS]}" if contract.strip() else "",
            "【上一次照同样的问题改过一版，没有采用，因为改完是这样。这次不要再犯】\n- " + "\n- ".join(spoiled) if spoiled else "",
            f"【正文（方括号里是编号，不属于正文）】\n{number_draft(draft)}",
        ) if part)},
    ]


def _compact(text: str) -> str:
    return _SPACE.sub("", text)


def _overlap(left: str, right: str) -> int:
    """How many characters the end of ``left`` and the start of ``right`` share."""
    return next((size for size in range(min(len(left), len(right)), 3, -1) if left.endswith(right[:size])), 0)


def _without_echo(text: str, before: str, after: str) -> str:
    """``text`` without a copy of what already stands right before or after it."""
    packed = _compact(text)
    head = _overlap(_compact(before[-ECHO_WINDOW:]), packed)
    tail = _overlap(packed, _compact(after[:ECHO_WINDOW]))
    if not head and not tail or head + tail >= len(packed):
        return text
    places = [index for index, char in enumerate(text) if not char.isspace()]
    return text[places[head] if head else 0: places[len(packed) - tail - 1] + 1 if tail else len(text)]


def _repeats(text: str, neighbour: str) -> bool:
    """Whether most of a neighbouring sentence stands in ``text`` word for word."""
    left, right = _WORDS.sub("", text), _WORDS.sub("", neighbour)
    if len(right) < 6:
        return False
    shared = SequenceMatcher(None, left, right, autojunk=False).find_longest_match().size
    return shared >= len(right) * 0.8 or shared >= max(ECHO, len(right) * 0.6)


def _uneven(text: str) -> bool:
    """Whether a paragraph has half a pair of marks, closes one before any is opened, or begins a speech within a speech."""
    return any(
        paragraph.count(opening) != paragraph.count(closing) or closes_first(paragraph, opening, closing) or opens_twice(paragraph, opening, closing)
        for paragraph in text.split("\n") for opening, closing in PAIRS
    )


def _speech_kept(old: str, new: str, opening: str, closing: str) -> str:
    """The new wording of a speech in its marks, when they were left out on both sides.

    “石槛上头，闸柱脚。” was the answer to a question, 石槛下头，闸柱脚。 came
    back for it, and nobody said it any more.  With as many marks opened as
    closed there was nothing to notice.
    """
    if opening in new or closing in new or (old.count(opening), old.count(closing)) != (1, 1):
        return new
    head, _mark, rest = old.partition(opening)
    speech, _mark, tail = rest.partition(closing)
    said = new[len(head): len(new) - len(tail)]
    if not new.startswith(head) or not new.endswith(tail) or SequenceMatcher(None, speech, said, autojunk=False).ratio() < SAME_SPEECH:
        return new
    return f"{head}{opening}{said}{closing}{tail}"


def _speaking_after(text: str, opening: str, closing: str, inside: bool) -> bool | None:
    """Whether somebody is still speaking at the end of ``text``; ``None`` when a mark stands where it cannot."""
    for sign in text:
        if sign in (opening, closing):
            if inside == (sign == opening):
                return None
            inside = sign == opening
    return inside


def _open_as_before(old: str, new: str, before: str = "") -> str:
    """The new wording with a speech begun or ended where the old one had it; ``before`` is the paragraph up to there.

    崔爷爷，那晚你在台上。 was changed, and the speech went on in the next
    sentence; it came back with a quotation mark behind it, and a foot that had
    been a pair of hands stayed one because of that.  五册，核两册。 came from
    the middle of a speech and went back as a whole one, 下月照旧。“五册, with as
    many marks opened as closed.
    """
    opening, closing = next((pair for text in (old, new) for pair in SPEECH if pair[0] in text or pair[1] in text), SPEECH[0])
    new = _speech_kept(old, new, opening, closing)
    inside = _speaking_after(before, opening, closing, False)
    after = None if inside is None else _speaking_after(old, opening, closing, inside)
    if after is None:
        return new  # it was out of order before
    heads = [new]
    if old.startswith(opening) != new.startswith(opening):
        heads.append(new[1:] if new.startswith(opening) else f"{opening}{new}")
    ways = [*heads, *((way[:-1] if way.endswith(closing) else f"{way}{closing}") for way in heads if old.endswith(closing) != way.endswith(closing))]
    return next((way for way in ways if _speaking_after(way, opening, closing, inside) == after), new)


def _paragraphs_around(text: str, start: int, end: int) -> str:
    first = text.rfind("\n", 0, start) + 1
    last = text.find("\n", end)
    return text[first: last if last >= 0 else len(text)]


def _splice(draft: str, rows: list[dict[str, Any]]) -> tuple[str, list[tuple[int, int]]]:
    """The draft with every row put in, and where each of them now stands."""
    pieces, placed, position, length = [], [], 0, 0
    for row in rows:
        kept = draft[position:row["start"]]
        pieces += [kept, row["text"]]
        length += len(kept)
        placed.append((length, length + len(row["text"])))
        length += len(row["text"])
        position = row["end"]
    return "".join([*pieces, draft[position:]]), placed


def _read_edit(
    raw: Any, units: list[tuple[str, int, str]], order: dict[str, int]
) -> tuple[dict[str, Any] | None, str]:
    """One edit as a span of the draft, or what is wrong with it."""
    if not isinstance(raw, dict):
        return None, "edits 里有一条不是对象"
    ends = [_ID.search(str(raw.get(key) or raw.get("from") or "")) for key in ("from", "to")]
    named = [f"P{int(match[1])}-S{int(match[2])}" for match in ends if match]
    if len(named) != 2 or any(unit_id not in order for unit_id in named):
        return None, f"编号“{raw.get('from', '')}～{raw.get('to', '')}”在正文里不存在"
    first, last = sorted(order[unit_id] for unit_id in named)
    text, _notes = _sanitize_generated_prose(_MARKER.sub("", str(raw.get("text", "") or "")))
    given = raw.get("n") if isinstance(raw.get("n"), list) else [raw.get("n")]
    numbers = [int(value) for value in given if str(value).isdigit()]
    name = units[first][0] + (f"～{units[last][0]}" if last != first else "")
    if not numbers:
        # Nobody had found fault with 昨日交到第四十张; it came back as 上一次写到定波七年六月十三，第三十一张.
        return None, f"{name} 的改动没有写是为哪一条问题改的：在 n 里写上编号；哪一条都不是，就不要动这一句"
    return {
        "first": first, "last": last, "text": text, "n": numbers, "name": name,
        "start": units[first][1], "end": units[last][1] + len(units[last][2]),
    }, ""


def apply_edits(draft: str, edits: list[Any]) -> tuple[str, list[dict[str, Any]], list[str]]:
    """``(new draft, edits put in, problems)``; an edit with a problem is left out."""
    units = split_draft_units(draft)
    order = {unit_id: position for position, (unit_id, _start, _sentence) in enumerate(units)}
    gap = "\n\n" if re.search(r"\n[ \t　]*\n", draft) else "\n"
    read = [_read_edit(raw, units, order) for raw in edits]
    problems = [problem for _row, problem in read if problem]
    rows: list[dict[str, Any]] = []
    for row in sorted((row for row, _problem in read if row), key=lambda item: item["first"]):
        if rows and row["first"] <= rows[-1]["last"]:
            problems.append(f"{rows[-1]['name']} 和 {row['name']} 两条换的是同样的句子，合成一条")
            continue
        rows.append(row)
    replaced = {position for row in rows for position in range(row["first"], row["last"] + 1)}
    kept: list[dict[str, Any]] = []
    marks = quote_style(draft)
    for row in rows:
        old = draft[row["start"]:row["end"]]
        if all(found.count("\n") > 1 for found in _BREAKS.findall(old)):
            # A new paragraph stands as far from its neighbours as the others do.
            row["text"] = _BREAKS.sub(gap, row["text"])
        spoken = _open_as_before(old, same_quotes(row["text"], marks), draft[draft.rfind("\n", 0, row["start"]) + 1:row["start"]])
        row["text"] = _without_echo(spoken, draft[:row["start"]], draft[row["end"]:])
        if kept and kept[-1]["last"] + 1 == row["first"]:
            row["text"] = _without_echo(row["text"], kept[-1]["text"], "")
        echoed = next((
            units[position][0] for position in (row["first"] - 1, row["last"] + 1)
            if 0 <= position < len(units) and position not in replaced
            and _repeats(row["text"], units[position][2]) and not _repeats(old, units[position][2])
        ), "")
        if echoed:
            problems.append(f"{row['name']} 的 text 把没有换的 {echoed} 又写了一遍，删掉这一句，或者把它也算进 from、to")
        elif row["text"] != old:
            kept.append(row)
    rows = kept
    while rows:
        text, placed = _splice(draft, rows)
        broken = next((
            row for row, (start, end) in zip(rows, placed)
            if _uneven(_paragraphs_around(text, start, end)) and not _uneven(_paragraphs_around(draft, row["start"], row["end"]))
        ), None)
        if broken is None:
            break
        problems.append(f"{broken['name']} 改完以后这一段的引号不成对，要连同引号整段换掉")
        rows = [row for row in rows if row is not broken]
    rows, halves = _whole_moves(draft, rows, [row for row, _problem in read if row and all(row is not used for used in rows)])
    problems += halves
    text, _placed = _splice(draft, rows)
    if not rows:
        return draft, [], problems
    if sum(row["end"] - row["start"] for row in rows) > MAX_SHARE * len(draft):
        return draft, [], [*problems, "换掉的文字超过了全章的一半，只改和问题有关的句子"]
    # A paragraph that was taken out leaves its empty lines behind.
    return re.sub(rf"[ \t　]*\n(?:[ \t　]*\n){{{len(gap)},}}", gap, text).strip(), rows, problems


def _whole_moves(draft: str, rows: list[dict[str, Any]], refused: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """``rows`` without those that are one end of a move whose other end was refused, and a word on each."""
    def pair(row: dict[str, Any]) -> tuple[str, str]:
        return draft[row["start"]:row["end"]], row["text"]

    problems: list[str] = []
    waiting = list(refused)
    while waiting:
        other = waiting.pop()
        for row in list(rows):
            taken, put = moved(pair(row), pair(other)), moved(pair(other), pair(row))
            # The sentence that lost its new place may have found another one.
            if taken and any(moved(pair(row), pair(third)) for third in rows if third is not row):
                continue
            if taken or put:
                problems.append(f"{row['name']} 和 {other['name']} 是把“{(taken or put)[:24]}”从一处挪到另一处，两处要一起改；{other['name']} 没有改成，{row['name']} 也先不动")
                rows = [kept for kept in rows if kept is not row]
                waiting.append(row)
    return rows, problems


def _lost_hour(draft: str, row: dict[str, Any]) -> str:
    """The hour a scene began on, when the words put in do not say one any more.

    巳时前 did not agree with another place and was cut, so the chapter went
    from the tower to the office without a word.
    """
    began = opens_on(draft[row["start"]:row["end"]]) if row["name"].partition("～")[0].endswith("-S1") else ""
    return began if row["text"].strip() and not any(map(opens_on, _CLAUSES.split(row["text"]))) else ""


def _listed_places(result: dict[str, Any], number: int) -> list[str]:
    """Where the model itself saw finding ``number``."""
    places = result.get("places")
    return [
        f"P{int(a)}-S{int(b)}"
        for item in (places if isinstance(places, list) else []) if isinstance(item, dict) and item.get("n") == number
        for a, b in _ID.findall(" ".join(str(unit_id) for unit_id in (item.get("ids") or [])))
    ]


def _words(text: str) -> set[str]:
    pairs = (run[place:place + 2] for run in _HAN.findall(text) for place in range(len(run) - 1))
    return {pair for pair in pairs if not _PLAIN.search(pair)}


def _exchanged(old: str, new: str) -> set[str]:
    """The words that went and the words that came; of a single letter, with its neighbours."""
    found: set[str] = set()
    for tag, start, end, begin, stop in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        for text, first, last in ((old, start, end), (new, begin, stop)) if tag != "equal" else ():
            found |= _words(text[first:last]) or _words(text[max(0, first - 1):last + 1])
    return found


def _run_of(source: str, text: str) -> str:
    """The longest run of characters the two share."""
    match = SequenceMatcher(None, source, text, autojunk=False).find_longest_match()
    return source[match.a:match.a + match.size]


def _to_the_point(
    draft: str, findings: list[dict[str, Any]], edits: list[Any], places: dict[int, list[str]], *, last: bool = False,
) -> tuple[list[Any], list[str], int]:
    """``(edits that mend what was found, what is wrong with others, how many mend nothing)``.

    核出来，晚了一刻多 was nobody's mistake.  The editor had the plan before him,
    where it says 二十分钟, and changed that too, and the last words of the
    chapter back into the plan's.  Told to say which finding he had done it for,
    he wrote the number of one about a page that is turned twice.  So the
    program looks: is it where that finding is, or do the words he changed come
    up in it, or in what else was changed for it?  ``places`` are those he
    listed before anybody asked.  After the ``last`` try a scene told over again
    is taken: the mistake it was written for is put right in it.
    """
    units = split_draft_units(draft)
    order = {unit_id: position for position, (unit_id, _start, _sentence) in enumerate(units)}
    paragraph = [unit_id.partition("-")[0] for unit_id, _start, _sentence in units]
    rows = [_read_edit({**raw, "n": raw.get("n") or [0]} if isinstance(raw, dict) else raw, units, order)[0] for raw in edits]
    changed = [_exchanged(draft[row["start"]:row["end"]], row["text"]) if row else set() for row in rows]

    def there(row: dict[str, Any], number: int) -> bool:
        spots = [order[unit_id] for unit_id in (*findings[number - 1]["ids"], *places.get(number, [])) if unit_id in order]
        return not spots or any(
            row["first"] <= spot <= row["last"]
            or (row["first"] - 1 <= spot <= row["last"] + 1 and paragraph[spot] == paragraph[row["first"]]) for spot in spots
        )

    def about(row: dict[str, Any], words: set[str], number: int) -> bool:
        finding = findings[number - 1]
        said = _words("，".join(str(finding.get(key) or "") for key in ("message", "suggestion", "authority", "confirmed", "was")))
        return bool(words & said) or any(
            other is not row and number in other["n"] and there(other, number) and words & theirs
            for other, theirs in zip(rows, changed, strict=True) if other
        )

    usable: list[Any] = []
    wrong: list[str] = []
    for raw, row, words in zip(edits, rows, changed, strict=True):
        if row is None or row["text"] == draft[row["start"]:row["end"]]:
            usable.append(raw)
            continue
        named = [number for number in row["n"] if 0 < number <= len(findings)]
        meant = [number for number in named or range(1, len(findings) + 1) if (there(row, number) and named) or about(row, words, number)]
        if not meant:
            continue
        old = draft[row["start"]:row["end"]]
        copied = next((
            (number, run) for number in meant if (findings[number - 1].get("again") or findings[number - 1].get("beyond"))
            and len(run := _run_of(findings[number - 1]["authority"], row["text"])) >= COPIED
            and len(run) > len(_run_of(findings[number - 1]["authority"], old))
        ), None)
        if copied and findings[copied[0] - 1].get("beyond"):
            # The rest of it is what was asked for: 韩敬斋就压不住旧案。
            secret = findings[copied[0] - 1]["authority"]
            left = "".join(sentence for sentence in _SENTENCES.findall(row["text"]) if len(_run_of(secret, sentence)) < COPIED)
            if left.strip():
                usable.append({**raw, "n": meant, "text": left.rstrip("\n")})
                continue
        if copied:
            wrong.append(
                f"第 {copied[0]} 条说的是他还不知道这件事，{row['name']} 却把它写了出来（“{copied[1][:24]}”）：这一件不写，删掉那半句"
                if findings[copied[0] - 1].get("beyond") else
                f"第 {copied[0]} 条说的是读者已经读过，{row['name']} 却把那一句里的“{copied[1][:24]}”搬了过来：换一种写法，或者删掉"
            )
            continue
        anew = _SPOKEN.sub("", row["text"])
        replayed = next((
            (findings[number - 1]["page"], run, number) for number in meant if not last and findings[number - 1].get("page")
            and len(run := _run_of(findings[number - 1]["told"], anew)) >= REPLAYED
            and len(run) > len(_run_of(findings[number - 1]["told"], _SPOKEN.sub("", old)))
        ), None)
        if replayed:
            wrong.append(
                f"第 {replayed[2]} 条只要照第{replayed[0]}章把错的那一点改对，{row['name']} 却把那一章的“{replayed[1][:24]}”又演了一遍："
                "读者看过了，去掉这些动作，只换次序、名字、数目这样的字"
            )
            continue
        usable.append({**raw, "n": meant})
    return usable, wrong, len(edits) - len(usable) - len(wrong)


async def edit_chapter(
    title: str,
    draft: str,
    audit: dict[str, Any],
    *,
    settings: dict[str, Any],
    completion: Completion,
    contract: str = "",
    spoiled: list[str] | None = None,
    earlier: Sequence[str] = (),
) -> ChapterEdit:
    """The draft with its confirmed findings corrected; unchanged when that did not work."""
    return await edit_findings(
        title, draft, findings_to_mend(draft, audit, earlier), settings=settings, completion=completion, contract=contract, spoiled=spoiled,
    )


async def edit_findings(
    title: str,
    draft: str,
    findings: list[dict[str, Any]],
    *,
    settings: dict[str, Any],
    completion: Completion,
    contract: str = "",
    spoiled: list[str] | None = None,
    system: str = EDIT_SYSTEM,
    heading: str = "要改掉的问题",
    may_leave: bool = False,
) -> ChapterEdit:
    """The draft changed for ``findings``, rows as ``findings_to_mend`` writes them.

    An answer with a broken edit is asked for once more; after that the sound
    edits are used, those of the first answer that fell out of the second
    included, and the next audit says what is still wrong.  With ``may_leave``
    an answer that changes nothing and gives its reason for each of them will do.
    """
    if not findings:
        return ChapterEdit(draft)
    outcome: list[ChapterEdit] = []
    sound: list[dict[str, Any]] = []
    seen: dict[int, list[str]] = {}
    tries = 0
    units = split_draft_units(draft)
    ids = [unit_id for unit_id, _start, _sentence in units]
    order = {unit_id: position for position, unit_id in enumerate(ids)}
    paragraph = {position: unit_id.partition("-")[0] for unit_id, position in order.items()}

    def answered(applied: list[dict[str, Any]]) -> tuple[set[int], set[int]]:
        """The findings these edits are for, and the sentences they change."""
        return {number for row in applied for number in row["n"]}, {place for row in applied for place in range(row["first"], row["last"] + 1)}

    def beside(unit_id: str, number: int, applied: list[dict[str, Any]]) -> bool:
        """Whether the sentence next to it, in one paragraph, was changed for the same finding.

        五根竹片并着。五根都在。 is right again when the second becomes
        五根都在，另外四根藏在墙根.
        """
        place = order.get(unit_id, -9)
        return any(
            number in row["n"] and row["first"] - 1 <= place <= row["last"] + 1 and paragraph[place] == paragraph[row["first"]]
            for row in applied
        ) if place >= 0 else False

    def standing(raw: Any) -> str:
        """What this edit takes the place of."""
        row, _problem = _read_edit(raw, units, order)
        return draft[row["start"]:row["end"]] if row else ""

    def validate(result: dict[str, Any]) -> None:
        nonlocal tries, sound
        tries += 1
        if not isinstance(result.get("edits"), list):
            raise ValueError("字段 edits 必须是数组")
        # A reader's own remarks are checked against every change that was made for them, by whoever carries them out.
        given, beside_it, idle = (result["edits"], [], 0) if may_leave else _to_the_point(draft, findings, result["edits"], seen or {
            number: _listed_places(result, number) for number in range(1, len(findings) + 1)
        }, last=tries > 1)
        if tries == 1:
            seen.update({number: _listed_places(result, number) for number in range(1, len(findings) + 1)})
        given = quieter(draft, findings, given, [standing(raw) for raw in given])
        text, applied, problems = apply_edits(draft, given)
        problems = [*beside_it, *problems]
        reasons = {
            item.get("n"): str(item.get("why", "") or "").strip()[:60]
            for item in (result.get("left") if isinstance(result.get("left"), list) else []) if isinstance(item, dict)
        }
        done, touched = answered(applied)
        lost = [row for row in sound if not {*row["n"]} & {*done, *reasons} and not touched & {*range(row["first"], row["last"] + 1)}]
        if lost:
            text, applied, problems = apply_edits(draft, [*given, *lost])
            problems = [*beside_it, *problems]
            done, touched = answered(applied)
        sound = [{"n": row["n"], "from": ids[row["first"]], "to": ids[row["last"]], "first": row["first"], "last": row["last"], "text": row["text"]} for row in applied]
        for number, row in enumerate(findings, start=1):
            if row["severity"] == "low" or number in reasons:
                continue
            missed = [] if row["category"] == UNWRITTEN else [
                unit_id for unit_id in _listed_places(result, number)
                if order.get(unit_id, -1) not in touched and not beside(unit_id, number, applied)
            ]
            if number not in done:
                problems.append(f"第 {number} 条问题既没有改动，也没有写进 left")
            elif missed:
                problems.append(f"第 {number} 条问题在 {'、'.join(missed[:4])} 也有，这几处没有改")
        problems += [
            f"{row['name']} 开头的“{when}”是告诉读者换到了什么时候的，写错了就换成对的时辰，不能删掉"
            for row in applied if (when := _lost_hour(draft, row))
        ]
        problems += map(stump_note, stumps(draft, text))
        kept = {
            number: why for number, why in reasons.items()
            if isinstance(number, int) and 0 < number <= len(findings) and number not in done and why
        }
        nothing_to_do = may_leave and len(kept) == len(findings)
        if applied or nothing_to_do:
            outcome.append(ChapterEdit(
                text, len(applied), [f"{findings[number - 1]['message'][:40]}：{why}" for number, why in kept.items()],
                [{**row, "was": draft[found["start"]:found["end"]]} for row, found in zip(sound, applied)], kept, idle,
            ))
        if not (applied or nothing_to_do) or (problems and tries == 1):
            raise ValueError("；".join(problems[:4]) or "没有一条能用的改动")

    try:
        await completion(
            settings, edit_messages(title, draft, findings, contract, spoiled, system=system, heading=heading),
            temperature=0.2, max_tokens=min(6000, 1500 + len(draft) // 2), timeout_seconds=240,
            validate=validate, schema=EDITS_SCHEMA, workload="revision", think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - the caller can still write the chapter again
        if not recoverable_model_error(exc):
            raise
    return outcome[-1] if outcome else ChapterEdit(draft)
