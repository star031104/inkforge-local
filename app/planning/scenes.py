"""The scenes of a chapter plan: their fields, their one-line form, and how many fit."""
from __future__ import annotations

from typing import Any

from app.llm.json_schemas import object_schema

# What happens in a scene; then by what somebody there knows what he finds out, who sets it going, what it costs,
# how much room it gets, and what the reader understands after it.
STAGED_KEYS = ("when", "place", "want", "obstacle", "choice", "outcome")
SCENE_KEYS = (*STAGED_KEYS, "by", "starts", "cost", "size", "tells")
MAIN, ORDINARY, PASSING = "重头戏", "普通", "过场"
MAX_SCENES = 6
# Three scenes to 2600 characters, each with a want, an obstacle, a choice, a price and something to understand: the plan was a
# third as long as the chapter, and the chapter read like one.  So many characters let a scene breathe, and with so many it is tight.
ROOMY, CHARS_PER_SCENE = 1400, 1000
SCENE_SCHEMA = object_schema({key: {"type": "string"} for key in SCENE_KEYS}, ["choice", "outcome"])


def normalize_scenes(value: Any) -> list[dict[str, str]]:
    """Complete scenes only: a scene without a choice or an outcome says nothing."""
    scenes = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        scene = {key: str(item.get(key, "") or "").strip()[:160] for key in SCENE_KEYS}
        if scene["choice"] and scene["outcome"]:
            scenes.append(scene)
    return scenes[:MAX_SCENES + 2]


def scene_beat(scene: dict[str, str]) -> str:
    parts = [
        f"想要{scene['want']}" if scene.get("want") else "",
        f"受阻于{scene['obstacle']}" if scene.get("obstacle") else "",
        f"选择：{scene.get('choice', '')}",
        f"结果：{scene.get('outcome', '')}",
        f"他凭什么知道：{scene['by']}" if scene.get("by") else "",
        f"代价：{scene['cost']}" if scene.get("cost") else "",
        f"让读者弄明白：{scene['tells']}" if scene.get("tells") else "",
    ]
    text = "；".join(part for part in parts if part)
    where = "，".join(part for part in (scene.get("when"), scene.get("place")) if part)
    return f"{where}——{text}" if where else text


def staged_text(scene: dict[str, Any]) -> str:
    """What happens in a scene and who is in it; what the reader learns there may be about anybody."""
    return " ".join(str(scene.get(key, "") or "") for key in STAGED_KEYS)


def scene_capacity(target_words: int) -> int:
    """How many scenes fit without turning each into a summary."""
    return max(2, min(MAX_SCENES, round(target_words / CHARS_PER_SCENE)))


def room_note(target_words: int) -> str:
    """For whoever plans the chapter: how long it will be, and how many scenes that is."""
    usual, most = max(2, min(MAX_SCENES, round(target_words / ROOMY))), scene_capacity(target_words)
    more = f"，最多 {most} 场，多出来的只能是过场" if most > usual else ""
    return f"约 {target_words} 字：写 {usual} 场{more}。一场里只有一件事分出结果，来由、心思、说话都要有地方写；装不下的写进 may_defer"


def one_more(plan: dict[str, Any], number: int, scene: dict[str, str]) -> dict[str, Any]:
    """The plan with ``scene`` behind the one of this number; whatever names a later scene names it by its new number."""
    def moved(row: Any) -> Any:
        return {**row, "scene": row["scene"] + 1} if isinstance(row, dict) and isinstance(row.get("scene"), int) and row["scene"] > number else row

    scenes = normalize_scenes(plan.get("scenes"))
    scenes = [*scenes[:number], {key: str(scene.get(key, "") or "") for key in SCENE_KEYS}, *scenes[number:]]
    plan = {**plan, "scenes": scenes, "scene_beats": list(map(scene_beat, scenes))}
    plan |= {key: moved(plan[key]) for key in ("arrival", "found", "penalty") if key in plan}
    plan |= {key: list(map(moved, plan[key])) for key in ("confided", "rounds") if isinstance(plan.get(key), list)}
    if isinstance(plan.get("answer_scene"), int) and plan["answer_scene"] > number:
        plan["answer_scene"] += 1
    return plan
