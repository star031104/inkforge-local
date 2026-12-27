"""Of two drafts of a chapter the one with the stronger scenes is taken.

Asked about causes, choices and what the plan wants delivered, whoever compared two drafts of a chapter counted
mistakes: 时间线清楚, 重复, 前后矛盾.  Seven of twelve pairs of one book ended in a draw, and the length of the drafts
settled them.  So the day that book had been running towards for twenty-four chapters came in two sentences, 水头不高，
撞在石脚上闷响一声, and the draft with 塘面上除了水，没人 in it was thrown away.  A mistake is mended line by line
afterwards; that a scene weighs nothing is not.  So the drafts are laid side by side scene by scene, each pair both
ways round, and asked about is only what no correction brings in later.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from difflib import SequenceMatcher
from functools import partial
from typing import Any

from app.core.text import relabel_ab
from app.llm.json_schemas import object_schema
from app.llm.structured_output import CHECK
from app.llm.together import all_answers
from app.planning.awaited import awaited
from app.planning.price import main_scene
from app.planning.scenes import PASSING, normalize_scenes, scene_beat
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# The scene the chapter is there for, or the one the reader has waited for; the one it ends with; any other.
MOST, LAST, ANY = 3, 2, 1
SCENE_CHARS = 2600
QUOTE_CHARS, FEWEST_QUOTED = 40, 6
# How like the paragraph a scene was begun with another one has to be, to be that paragraph after its corrections.
BEGINS = 0.6

_TEXT = {"type": "string"}
_BOTH = object_schema({"A": _TEXT, "B": _TEXT}, ["A", "B"])
SCENE_PAIR_SCHEMA = object_schema(
    {
        "best": _BOTH, "weak": _BOTH, "why": _TEXT,
        "winner": {"type": "string", "enum": ["A", "B"]}, "by": {"type": "integer", "minimum": 1, "maximum": 3},
    },
    ["best", "weak", "why", "winner", "by"],
)

SCENE_PAIR_SYSTEM = f"""你是挑稿子的主编。同一场戏照同一个计划写了两份，只能留一份。留下的那份后面还有人逐条改错：日期、时刻、数目写错，漏了一句交代，一句话说了两遍，东西在谁手里、人站在哪里，这些都改得过来，这里一概不看。只看后面改不出来的：
1. 难不难：拦他的人把站得住的话说出口没有，最硬的一手使出来没有；他差点过不去，还是对方说一句、看一眼就让开了。
2. 重不重：这一场最要紧的那一下（写在下面）来的时候，看不看得见、听不听得见，有没有来势、有没有先后、有没有个头；还是一两句带过，或者自己说轻了。
3. 忘不忘得掉：有没有一个动作、一句话，看完还记得；各人说的话是不是各是各的。
先从两份里各抄一句最有分量的，再各抄一句最弱的，照原样抄，每句不超过 {QUOTE_CHARS} 字；抄完再比。写得长不算写得重，写得多不算优点。
只输出 JSON：{{"best":{{"A":"原句","B":"原句"}},"weak":{{"A":"原句","B":"原句"}},"why":"不超过 40 字","winner":"A 或 B","by":1}}
by 写差多少：1 差不多，2 看得出来，3 差得远。"""


def openings_of(scene: str) -> list[str]:
    """The first lines of a scene, by which it is found again in the finished draft."""
    return [line.strip()[:120] for line in scene.split("\n") if line.strip()][:3]


def _alike(lines: list[str], place: int, begun: list[str]) -> float:
    """How like the first lines of a scene the lines from ``place`` on are; one of them may have been put right since."""
    here = [line.strip()[:120] for line in lines[place:place + len(begun)]]
    return sum(SequenceMatcher(None, one, other, autojunk=False).ratio() for one, other in zip(here, begun)) / max(1, len(begun))


def split_scenes(text: str, openings: list[list[str]]) -> list[str]:
    """The draft cut where its scenes begin; ``[]`` when a beginning is not found any more."""
    lines, starts = [line for line in text.split("\n") if line.strip()], [0]
    for begun in openings[1:]:
        places = range(starts[-1] + 1, len(lines))
        best = max(places, key=lambda place: (_alike(lines, place, begun), -place), default=0)
        if not best or not begun or _alike(lines, best, begun) < BEGINS:
            return []
        starts.append(best)
    return ["\n\n".join(lines[start:end]) for start, end in zip(starts, [*starts[1:], len(lines)])] if openings else []


def what_matters(project: dict[str, Any], index: int, plan: dict[str, Any]) -> list[dict[str, Any]]:
    """For each scene of the plan ``{"beat", "moment", "weight"}``: what is weighed there, and how much it counts."""
    scenes, day = normalize_scenes(plan.get("scenes")), awaited(project, index, plan)
    main, rows = main_scene(scenes, plan), []
    for number, scene in enumerate(scenes, start=1):
        moments = [
            f"{day['date']}（{day['event']}）来的那一下" + (f"：{day['deed'].rstrip('。')}" if day["deed"] else "") if day.get("scene") == number else "",
            str(plan.get("turning_point") or "") if number == main else "",
            str(plan.get("ending_hook") or "") if number == len(scenes) else "",
        ]
        rows.append({
            "beat": scene_beat(scene), "moment": "；".join(moment for moment in moments if moment) or scene["outcome"],
            "weight": MOST if number in {main, day.get("scene")} else LAST if number == len(scenes) else 0.5 if PASSING in scene["size"] else ANY,
        })
    return rows


async def _one_pair(
    first: str, second: str, matter: dict[str, Any], settings: dict[str, Any], completion: Completion,
) -> dict[str, Any]:
    def validate(result: dict[str, Any]) -> None:
        if str(result.get("winner", "")).strip().upper()[:1] not in {"A", "B"}:
            raise ValueError("winner 要写 A 或 B")
        for key in ("best", "weak"):
            given = result.get(key) if isinstance(result.get(key), dict) else {}
            for label, text in (("A", first), ("B", second)):
                quote = str(given.get(label, "") or "").strip()
                # 孟川没答。 is as weak as a sentence gets, and stands there word for word.
                if not quote or quote not in text and (len(quote) < FEWEST_QUOTED or not verify_quote(text, quote).get("verified")):
                    raise ValueError(f"{key}.{label} 要照原样从{label}里抄一句，“{quote[:20]}”在{label}里找不到")

    result, _warnings = await completion(
        settings,
        [
            {"role": "system", "content": SCENE_PAIR_SYSTEM},
            {"role": "user", "content": (
                f"【这一场要写成的事】\n{matter['beat']}\n\n【这一场最要紧的那一下】\n{matter['moment']}\n\n"
                f"【A】\n{first[:SCENE_CHARS]}\n\n【B】\n{second[:SCENE_CHARS]}"
            )},
        ],
        temperature=0.1, max_tokens=500, timeout_seconds=240, workload="critic",
        schema=SCENE_PAIR_SCHEMA, validate=validate, think=CHECK,
    )
    try:
        by = max(1, min(3, int(result.get("by") or 1)))
    except (TypeError, ValueError):
        by = 1
    return {"first": str(result["winner"]).strip().upper()[:1] == "A", "by": by, "why": str(result.get("why", "") or "").strip()[:80], "best": result["best"]}


async def compare_scenes(
    left: list[str], right: list[str], matters: list[dict[str, Any]], settings: dict[str, Any], completion: Completion,
    *, names: tuple[str, str] = ("left", "right"),
) -> dict[str, Any]:
    """``{"winner", "points", "votes", "reasons", "errors"}``: every scene both ways round, and only what stays so counts.

    Of fifty-one scenes twenty-six went to whichever draft stood on top, and what was left of two votes that cancel, a 2
    against a 1, settled whole chapters.  A scene the two votes do not agree on is even.  ``winner`` is ``""`` when half
    the scenes have not been asked about both ways.
    """
    async def vote(place: int, swapped: bool) -> dict[str, Any]:
        first, second = (right[place], left[place]) if swapped else (left[place], right[place])
        try:
            found = await _one_pair(first, second, matters[place], settings, completion)
        except Exception as exc:  # noqa: BLE001 - the other votes still count
            return {"scene": place + 1, "error": str(exc)[:160]}
        return {
            "scene": place + 1, "left": found["first"] != swapped, "by": found["by"],
            "why": relabel_ab(found["why"], {"A": names[swapped], "B": names[not swapped]}),
            "best": {names[swapped]: found["best"]["A"], names[not swapped]: found["best"]["B"]},
        }

    votes = await all_answers(settings, [partial(vote, place, swapped) for place in range(len(matters)) for swapped in (False, True)])
    given = [item for item in votes if "error" not in item]
    both = {place: rows for place in range(1, len(matters) + 1) if len(rows := [item for item in given if item["scene"] == place]) == 2}
    for item in given:
        rows = both.get(item["scene"], [])
        agreed = len({row["left"] for row in rows}) == 1
        item["points"] = matters[item["scene"] - 1]["weight"] * item["by"] * (1 if item["left"] else -1) if agreed else 0
    points = sum(item["points"] for item in given)
    winner = "" if 2 * len(both) < len(matters) else "tie" if not points else "left" if points > 0 else "right"
    spoke = sorted((item for item in given if item["points"] * points > 0), key=lambda item: -abs(item["points"]))
    return {
        "winner": winner, "points": points, "votes": given, "errors": [item["error"] for item in votes if "error" in item],
        "reasons": list(dict.fromkeys(f"第 {item['scene']} 场，{item['why']}" for item in spoke if item["why"]))[:3] if points else [],
    }
