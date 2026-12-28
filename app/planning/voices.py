"""People a reader can tell apart by ear.

Every card is written in a call of its own, and every one of them settled for
the same way of talking: 短句，直来直去 for the headwoman, 句子短 for the
inspector, 短句 for the child who, two lines above, never stops talking.
Seventeen chapters on, everybody spoke in clauses of five characters and only
the tag said who it was.  So the cards are read together once more, everybody
takes another way of talking out of a short list, and shows it in the same
three moments, where the program can see whether they really differ.

What is on a card comes back in every scene.  A word he is fond of, or a way
to begin, is said thirty times over; a sample line about the plot is taken for
something that happened.  So the card says how somebody talks and never with
which words, and the samples are about an umbrella or a door.  What he calls
the others does stand there, once for each of them: with no name left in the
samples, the child who had said 崔爷爷 called the old man 崔叔 the next day.

This is for a book nobody has read yet.  In one under way the pages before set
the tone, and people who changed it in chapter 18 would be somebody else.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from statistics import mean
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_VOICES_PROMPT
from app.story.cast import names_of

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

_NUMBER = re.compile(r"[零〇一二两三四五六七八九十百千万半\d]")
_FIGURE = re.compile(r"[零〇一二两三四五六七八九十百千万\d]{2,}")
_WORDS = re.compile(r"\W+")
# What fits every curt man tells nobody apart.
_CURT = re.compile(r"短句|话短|话不多|句子(?:很|偏|较)?短|短而|简短|言简意赅|少用虚词")
# Words he always says, and ways he always begins.
_ALWAYS = re.compile(r"[“「‘][^”」’]*|口头(?:禅|话)|起头|(?:常|总|爱)说|称呼|管.{0,6}叫")
# Whoever wrote about the lead's way of talking has settled it.
_TALKS = re.compile(r"说话|开口|话[多少短长]|寡言|健谈|口气|嘴[快碎硬]")
_STAMMER = re.compile(r"(\w)[，、…—]+\1")
# 文风干净，少用比喻 was among the author's wishes, and the lead was to talk in likenesses.
_FEW_LIKENESSES = re.compile(r"(?:少|不|别|忌|避免|慎|克制)[^，。；;！？\n]{0,6}(?:比喻|比方|修辞)|(?:比喻|比方|修辞)[^，。；;！？\n]{0,4}(?:少|不|别|克制|节制)")
_STYLE = re.compile(r"文风|文笔|语言|对话|对白|说话|口气|比喻|比方|修辞")
MOMENTS = ("refuse", "order", "pressed")
# What he calls the people he meets: so many of them, in so many characters.
CALLS, CALL_CHARS = 4, 6
VOICE_CHARS = (20, 120)
# So much of a line in the author's own words is no line about an umbrella.
BORROWED = 5
# With fewer people than this there is nobody to be mistaken for.
FEWEST = 3
# The mark on a card nobody but the program has written.
AUTOMATIC = "auto"


@dataclass(frozen=True)
class Shape:
    """A way of talking: how it is told to the model, and what its lines have to look like."""

    way: str
    fits: Callable[[list[str]], bool]
    wants: str


def _length(line: str) -> int:
    return len(_WORDS.sub("", line))


def _at_least(chars: int) -> Callable[[list[str]], bool]:
    return lambda lines: mean(map(_length, lines)) >= chars


def _in_most(pattern: str | re.Pattern[str]) -> Callable[[list[str]], bool]:
    return lambda lines: sum(bool(re.search(pattern, line)) for line in lines) >= 2


CURT, LIKENS = "惜字", "打比方"
# 顶嘴 was on the card of an emperor who had lost his voice: 开口先顶回对方一句.
MUTE = "说不出话，自己从不出声。"
_ALOUD = re.compile(r"(?<![不没未法再])(?:开口|出声)|嗓音|高声|低声|语速|语调")
# The lead talks on every page: the shortest and the longest ways wear the reader out.
WEARING = (CURT, "讲理", "话密")
SHAPES = {
    CURT: Shape("能用一两个字、一个动作答的就不说整句；要紧的事也只说一半，剩下的让对方自己想", lambda lines: max(map(_length, lines)) <= 14, "每句不超过 14 个字"),
    "讲理": Shape("一句话有头有尾，先说缘故，再说要怎么办，把道理讲完才停，不怕长", _at_least(28), "三句平均要有 28 个字以上"),
    "话密": Shape("一句赶一句，说着说着岔到别的事上去，自己再绕回来", _at_least(36), "三句平均要有 36 个字以上"),
    "客气": Shape("先说两句不相干的，再把要办的事说成请人帮忙；不答应，也不直接说不行", _at_least(22), "三句平均要有 22 个字以上"),
    "算账": Shape("先报数目、次序、期限，再说事，一条一条排着说；只给天天跟数目、货物打交道的人", _in_most(_NUMBER), "至少两句里要先报数目"),
    "顶嘴": Shape("拿对方刚说的话顶回去，爱反问，答应的事也说得像在埋怨", _in_most("[？?]"), "至少两句是反问"),
    "搬规矩": Shape("开口就是规矩、成例、上头怎么说，拿别人的话压人，不承认是自己的意思", _at_least(18), "三句平均要有 18 个字以上"),
    LIKENS: Shape("拿自己手上的活计、身边的东西来比，不直接说", _at_least(18), "三句平均要有 18 个字以上"),
    "较真": Shape("别人说得含糊，就停下来问清楚；哪个字用错了，当场改过来，不许混过去", _at_least(14), "三句平均要有 14 个字以上"),
    "打圆场": Shape("先顺着对方的话应下来，两头的难处都替人说到，再把自己的意思夹在中间递过去", _at_least(20), "三句平均要有 20 个字以上"),
    "探口风": Shape("自己知道的先不说，拿闲话去套，一句一句把对方往他要的话上引", _at_least(14), "三句平均要有 14 个字以上"),
    "说轻巧": Shape("越是要紧、难受的事越说得轻，拿自己打趣，把话岔过去", _at_least(12), "三句平均要有 12 个字以上"),
    "直肠子": Shape("想到什么说什么，高兴不高兴都在话里，说完才想起不该说", _at_least(12), "三句平均要有 12 个字以上"),
    # 你……你别催 is what became of 一句话分几截说: a man who keeps things to himself does not stammer.
    "留半句": Shape(
        "说到要紧处就停住，后半句咽回去，另说一件事；话说得顺，不结巴，也不把一个字说两遍",
        lambda lines: sum("…" in line for line in lines) >= 2 and not any(map(_STAMMER.search, lines)), "至少两句停在半截，用……收住，不写结巴",
    ),
}
_TEXT = {"type": "string"}
VOICES_SCHEMA = object_schema({"people": {"type": "array", "items": object_schema({
    "name": _TEXT, "shape": _TEXT, "mute": {"type": "boolean"}, "voice": _TEXT, "calls": {"type": "array", "items": object_schema({"who": _TEXT, "as": _TEXT})},
    **dict.fromkeys(MOMENTS, _TEXT),
})}})


def offered(wishes: str) -> dict[str, Shape]:
    """The ways of talking a book may have, by what its author wants of the prose."""
    return {name: shape for name, shape in SHAPES.items() if name != LIKENS or not _FEW_LIKENESSES.search(wishes)}


def _people(project: dict[str, Any]) -> list[dict[str, Any]]:
    return [card for card in project.get("characters", []) or [] if isinstance(card, dict) and names_of(card) and card.get("active", True)]


def curt_ones(people: list[dict[str, Any]]) -> list[str]:
    """Everybody whose card says of him what it says of all the others."""
    return [str(person["name"]) for person in people if _CURT.search(str(person.get("voice", "") or ""))]


def free_voices(project: dict[str, Any], seeds: Any) -> list[str]:
    """Whose way of talking may be settled anew: people whose cards the director wrote, when most of those cards say the same of them.

    A line the author has changed since is his, and so are the cards he brought along.
    """
    wrote = {str(card.get("name", "")): card.get("voice") for card in seeds or [] if isinstance(card, dict)}
    free = [
        card for card in _people(project)
        if card.get("source") == AUTOMATIC or card["name"] in wrote and card.get("voice") == wrote[card["name"]]
    ] if wrote else []
    return [str(card["name"]) for card in free] if len(free) >= FEWEST and 2 * len(curt_ones(free)) >= len(free) else []


def _borrowed(lines: list[str], text: str, names: Iterable[str]) -> str:
    """The first thing out of the book that a sample line is about, or an empty string."""
    for line in lines:
        if name := next((name for name in names if name in line), ""):
            return name
        if figure := next((found for found in _FIGURE.findall(line) if found in text), ""):
            return figure
        if part := next((line[at:at + BORROWED] for at in range(len(line) - BORROWED + 1) if line[at:at + BORROWED] in text), ""):
            return part
    return ""


def _left_open(text: str, lead: dict[str, Any]) -> bool:
    """Whether the author has not said how the lead talks."""
    return not any(
        _TALKS.search(sentence) and any(name in sentence for name in ("主角", *names_of(lead))) for sentence in re.split(r"[。！？\n]", text)
    )


def _calls(raw: Any, own: str, names: Iterable[str]) -> str:
    """当面叫崔守拙“崔爷爷”，叫宋九“九哥”。, or nothing."""
    said = {
        str(item.get("who", "")).strip(): _WORDS.sub("", str(item.get("as", "") or ""))
        for item in (raw if isinstance(raw, list) else []) if isinstance(item, dict)
    }
    known = [f"叫{who}“{word}”" for who, word in said.items() if who in names and who != own and 0 < len(word) <= CALL_CHARS]
    return f"当面{'，'.join(known[:CALLS])}。" if known else ""


def _taken(
    raw: Any, free: list[dict[str, Any]], text: str, names: Iterable[str], lead: str = "", shapes: dict[str, Shape] | None = None,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """``({name: the new parts of his card}, what is wrong with the others)``.

    ``text`` is what the author wrote, ``names`` are all the people of the book, ``lead`` is the one whose way of
    talking the author has left open.
    """
    shapes = shapes or SHAPES
    taken: dict[str, dict[str, Any]] = {}
    faults, used = [], {}
    given = {str(item.get("name", "")).strip(): item for item in raw if isinstance(item, dict)} if isinstance(raw, list) else {}
    for person in free:
        name, item = str(person["name"]), given.get(person["name"])
        if item is None:
            faults.append(f"people 里漏了{name}")
            continue
        shape, voice = str(item.get("shape", "")).strip(), str(item.get("voice", "") or "").strip()
        lines = [str(item.get(key, "") or "").strip().strip("“”\"") for key in MOMENTS]
        mute = item.get("mute") is True
        if shape not in shapes:
            faults.append(f"{name}的 shape 要从说话样子里照抄一个名称")
        elif shape in used and len(free) <= len(shapes):
            faults.append(f"{used[shape]}和{name}都挑了“{shape}”，留一个，另一个换一种")
        elif name == lead and shape in WEARING:
            faults.append(f"{name}是主角，读者要听他说一整本书，不用“{shape}”，换一种")
        elif not all(lines):
            faults.append(f"{name}的 {'、'.join(MOMENTS)} 三句都要写")
        elif not shapes[shape].fits(lines):
            faults.append(f"{name}挑的是“{shape}”，三句话不像：{shapes[shape].wants}")
        elif found := _borrowed(lines, text, names):
            faults.append(f"{name}的三句话里有书里的“{found}”，换成跟这本书不相干的小事")
        elif not VOICE_CHARS[0] <= len(voice) <= VOICE_CHARS[1]:
            faults.append(f"{name}的 voice 要写 40 到 70 字")
        elif shape != CURT and (curt := _CURT.search(voice)):
            faults.append(f"{name}的 voice 里“{curt[0]}”谁都用得上，写只有他才这样的")
        elif always := _ALWAYS.search(voice):
            faults.append(f"{name}的 voice 里写了固定的话或者称呼（{always[0].lstrip('“「‘')}），只写他怎么说，不写他说哪几个字")
        elif mute and (aloud := _ALOUD.search(voice)):
            faults.append(f"{name}说不出话，voice 里却写了“{aloud[0]}”：写他拿什么代替说话，怎么叫人明白")
        else:
            shown = [f"（比划、写字的意思，不是他说出口的）{line}" if mute else f"“{line}”" for line in lines]
            taken[name] = {
                "voice": (MUTE if mute else "") + voice.rstrip("。") + "。" + ("" if mute else _calls(item.get("calls"), name, names)),
                "voice_shape": shape, "dialogue_examples": shown,
            }
        used.setdefault(shape, name)
    return taken, faults


async def set_voices(project: dict[str, Any], free: list[str], completion: Completion) -> tuple[list[dict[str, Any]], list[str]]:
    """``(all cards, notes)`` with a way of talking of his own for everybody in ``free``; the others keep theirs.  Never stops planning."""
    cards, people = list(project.get("characters", []) or []), _people(project)
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    rules = str(project.get("book_rules", "") or "")
    shapes = offered(f"{author}\n{rules}")
    own = [card for card in people if card["name"] in free][:len(shapes)]
    if len(own) < FEWEST:
        return cards, []
    rows = [
        f"- {card['name']}：{card.get('role', '')}。{card.get('description', '')}\n  脾气：{card.get('personality', '')}\n  卡上原来写的说话方式：{card.get('voice', '')}"
        for card in own
    ]
    kept = [f"- {card['name']}：{card['voice']}" for card in people if card not in own and card.get("voice")]
    style = [line.strip() for line in rules.splitlines() if _STYLE.search(line)]
    lead = str(own[0]["name"]) if own[0] is people[0] and _left_open(author, own[0]) else ""
    names = [name for card in people for name in names_of(card) if len(name) > 1]
    taken: dict[str, dict[str, Any]] = {}

    def validate(result: dict[str, Any]) -> None:
        found, faults = _taken(result.get("people"), own, author, names, lead, shapes)
        taken.update(found)
        if faults:
            raise ValueError("；".join(faults[:8]))

    try:
        await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIRECTOR_VOICES_PROMPT.format(
                    shapes="\n".join(f"- {name}：{shape.way}" for name, shape in shapes.items()), wearing="".join(f"“{name}”" for name in WEARING), curt=CURT,
                )},
                {"role": "user", "content": "\n\n".join(part for part in (
                    author_block(project, author, 6000, 2000), "【作者对文字的要求】\n" + "\n".join(style) if style else "",
                    "【要定说话方式的人，头一个是主角】\n" + "\n".join(rows),
                    "【这几个人的说话方式已经定了，别的人让开】\n" + "\n".join(kept) if kept else "",
                ) if part)},
            ],
            temperature=0.6, max_tokens=500 + 380 * len(own), timeout_seconds=240, workload="planning",
            schema=VOICES_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception as exc:  # noqa: BLE001 - a book can be written with the voices on the cards
        if not taken:
            return cards, [f"人物的说话方式没有重新定，照卡上的写：{str(exc)[:120]}"]
    fixed = [{**card, **taken.get(card["name"], {})} if card in own else card for card in cards]
    said = "；".join(f"{name} {parts['voice_shape']}" for name, parts in taken.items())
    return fixed, [f"人物卡是分头写的，说话都差不多，已经放在一起重新定过：{said}"] if taken else []
