"""People a reader can tell apart by ear.

Every card is written in a call of its own, and every one of them settled for
the same way of talking: 短句，直来直去 for the headwoman, 句子短 for the
inspector, 短句 for the child who, two lines above, never stops talking.
Seventeen chapters on, everybody spoke in clauses of five characters and only
the tag said who it was.  So the cards are read together once more, everybody
takes another way of talking out of a short list, and shows it in the same
three moments, where the program can see whether they really differ.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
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
_WORDS = re.compile(r"\W+")
_SAID = re.compile(r"“([^”]*)”")
# What fits every curt man tells nobody apart.
_CURT = re.compile(r"短句|话短|话不多|句子(?:很|偏|较)?短|短而|简短|言简意赅|少用虚词")
MOMENTS = ("refuse", "dodge", "order")
VOICE_CHARS = (20, 120)
SAMPLES, SAMPLE_CHARS = 5, 60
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


CURT = "惜字"
SHAPES = {
    CURT: Shape("能用一两个字、一个动作答的就不说整句；要紧的事也只说一半，剩下的让对方自己想", lambda lines: max(map(_length, lines)) <= 14, "每句不超过 14 个字"),
    "讲理": Shape("一句话有头有尾，先说缘故，再说要怎么办，把道理讲完才停，不怕长", _at_least(28), "三句平均要有 28 个字以上"),
    "话密": Shape("一句赶一句，说着说着岔到别的事上去，自己再绕回来", _at_least(36), "三句平均要有 36 个字以上"),
    "客气": Shape("先说两句不相干的，再把要办的事说成请人帮忙；不答应，也不直接说不行", _at_least(22), "三句平均要有 22 个字以上"),
    "算账": Shape("先报数目、次序、期限，再说事，一条一条排着说", _in_most(_NUMBER), "至少两句里要先报数目"),
    "顶嘴": Shape("拿对方刚说的话顶回去，爱反问，答应的事也说得像在埋怨", _in_most("[？?]"), "至少两句是反问"),
    "搬规矩": Shape("开口就是规矩、成例、上头怎么说，拿别人的话压人，不承认是自己的意思", _at_least(18), "三句平均要有 18 个字以上"),
    "打比方": Shape("拿自己手上的活计、身边的东西来比，不直接说", _at_least(18), "三句平均要有 18 个字以上"),
    "直肠子": Shape("想到什么说什么，高兴不高兴都在话里，说完才想起不该说", _at_least(12), "三句平均要有 12 个字以上"),
    "吞吐": Shape("一句话分几截说，说一截停一停，把说过的再改一改", _in_most("…"), "至少两句中间有停顿，用……"),
}
_TEXT = {"type": "string"}
VOICES_SCHEMA = object_schema({"people": {"type": "array", "items": object_schema({
    "name": _TEXT, "shape": _TEXT, "voice": _TEXT, **dict.fromkeys(MOMENTS, _TEXT),
})}})


def spoken(project: dict[str, Any], person: dict[str, Any], others: list[str]) -> list[str]:
    """Some of what somebody has said so far, from the paragraphs that name nobody else."""
    names = names_of(person)
    found = [
        "".join(said) for chapter in project.get("chapters", []) or []
        for part in str(chapter.get("content", "") or "").split("\n")
        if (said := _SAID.findall(part)) and any(name in (tag := _SAID.sub("", part)) for name in names) and not any(name in tag for name in others)
    ]
    found = [line for line in found if _length(line) >= 4]
    step = max(1, len(found) // SAMPLES)
    return [line[:SAMPLE_CHARS] for line in found[::step][:SAMPLES]]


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


def _taken(raw: Any, free: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """``({name: the new parts of his card}, what is wrong with the others)``."""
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
        if shape not in SHAPES:
            faults.append(f"{name}的 shape 要从说话样子里照抄一个名称")
        elif shape in used and len(free) <= len(SHAPES):
            faults.append(f"{used[shape]}和{name}都挑了“{shape}”，留一个，另一个换一种")
        elif not all(lines):
            faults.append(f"{name}的 refuse、dodge、order 三句都要写")
        elif not SHAPES[shape].fits(lines):
            faults.append(f"{name}挑的是“{shape}”，三句话不像：{SHAPES[shape].wants}")
        elif not VOICE_CHARS[0] <= len(voice) <= VOICE_CHARS[1]:
            faults.append(f"{name}的 voice 要写 40 到 70 字")
        elif shape != CURT and (curt := _CURT.search(voice)):
            faults.append(f"{name}的 voice 里“{curt[0]}”谁都用得上，写只有他才这样的")
        else:
            taken[name] = {"voice": voice, "voice_shape": shape, "dialogue_examples": [f"“{line}”" for line in lines]}
        used.setdefault(shape, name)
    return taken, faults


async def set_voices(project: dict[str, Any], free: list[str], completion: Completion) -> tuple[list[dict[str, Any]], list[str]]:
    """``(all cards, notes)`` with a way of talking of his own for everybody in ``free``; the others keep theirs.  Never stops planning."""
    cards, people = list(project.get("characters", []) or []), _people(project)
    own = [card for card in people if card["name"] in free][:len(SHAPES)]
    if len(own) < FEWEST:
        return cards, []
    rows = []
    for card in own:
        lines = spoken(project, card, [name for other in people if other is not card for name in names_of(other)])
        rows.append(
            f"- {card['name']}：{card.get('role', '')}。{card.get('description', '')}\n  脾气：{card.get('personality', '')}\n  卡上原来写的说话方式：{card.get('voice', '')}"
            + ("\n  书里已经说过的话：" + "／".join(lines) if lines else "")
        )
    kept = [f"- {card['name']}：{card['voice']}" for card in people if card not in own and card.get("voice")]
    taken: dict[str, dict[str, Any]] = {}

    def validate(result: dict[str, Any]) -> None:
        found, faults = _taken(result.get("people"), own)
        taken.update(found)
        if faults:
            raise ValueError("；".join(faults[:8]))

    try:
        await completion(
            project.get("settings", {}),
            [
                {"role": "system", "content": DIRECTOR_VOICES_PROMPT.format(shapes="\n".join(f"- {name}：{shape.way}" for name, shape in SHAPES.items()), curt=CURT)},
                {"role": "user", "content": "\n\n".join(part for part in (
                    author_block(project, project.get("production_spec", "") or project.get("premise", ""), 6000, 2000),
                    "【要定说话方式的人，头一个是主角】\n" + "\n".join(rows),
                    "【这几个人的说话方式已经定了，别的人让开】\n" + "\n".join(kept) if kept else "",
                ) if part)},
            ],
            temperature=0.6, max_tokens=500 + 320 * len(own), timeout_seconds=240, workload="planning",
            schema=VOICES_SCHEMA, validate=validate, think=PLAN,
        )
    except Exception as exc:  # noqa: BLE001 - a book can be written with the voices on the cards
        if not taken:
            return cards, [f"人物的说话方式没有重新定，照卡上的写：{str(exc)[:120]}"]
    fixed = [{**card, **taken.get(card["name"], {})} if card in own else card for card in cards]
    said = "；".join(f"{name} {parts['voice_shape']}" for name, parts in taken.items())
    return fixed, [f"人物卡是分头写的，说话都差不多，已经放在一起重新定过：{said}"] if taken else []
