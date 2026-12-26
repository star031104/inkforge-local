"""Read all volumes once, next to the author's text and to the day each answer may come out.

Every field of a volume is written by a call that sees its own field best.
The witness "still keeps silent" in one line and has told everything two lines
above; the half of the tally nobody may ask about before chapter seventeen
lies in its owner's hands in the summary of chapter one to fifteen; an envoy
who came with drums and banners "reveals that he is an envoy".  Each chapter
is built on these lines, so they are read together before the first beat, and
a line is changed only when both sides of the contradiction can be quoted.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.llm.structured_output import CHECK
from app.planning.comparisons import SENTENCES
from app.planning.conflicts import CONFLICT_SCHEMA, accepted_conflicts
from app.planning.opening import author_block
from app.planning.prompts import DIRECTOR_VOLUMES_CHECK_PROMPT
from app.planning.reveals import reveal_chapter
from app.story.evidence import verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

TEXTS = {
    "goal": "目标", "conflict": "冲突", "synopsis": "梗概", "ending_state": "卷末", "bridge_to_next": "接下一卷",
    "irreversible_change": "回不去的变化", "character_choice": "选择", "new_story_question": "新问题",
}
LISTS = {"turning_points": "转折", "character_arcs": "人物变化", "subplots": "支线", "must_keep": "必须守住"}
# Volumes read in one call; more of them would no longer be read line by line.
AT_ONCE, ROUNDS = 4, 2


def volume_rows(volumes: list[dict[str, Any]], first: int = 1) -> list[tuple[str, str, str]]:
    """The volumes line by line as ``(code, label, text)``; what they forbid is no statement."""
    rows = []
    for number, volume in enumerate(volumes, start=first):
        for key, label in TEXTS.items():
            for place, part in enumerate(SENTENCES.findall(str(volume.get(key, "") or "")), start=1):
                if part.strip():
                    rows.append((f"{number}.{key}.{place}", f"第{number}卷{label}", part.strip()))
        for key, label in LISTS.items():
            for place, item in enumerate(volume.get(key) or [], start=1):
                if str(item).strip():
                    rows.append((f"{number}.{key}.{place}", f"第{number}卷{label}", str(item).strip()))
    return rows


def _rewritten(volumes: list[dict[str, Any]], changes: list[dict[str, str]]) -> list[dict[str, Any]]:
    fixed = [{**volume} for volume in volumes]
    for change in changes:
        number, key, place = change["code"].split(".")
        volume, at, after = fixed[int(number) - 1], int(place) - 1, change["after"]
        if key in LISTS:
            volume[key] = [after if index == at else item for index, item in enumerate(volume[key])]
            continue
        pieces = SENTENCES.findall(str(volume[key]))
        end = pieces[at].strip()[-1:]
        pieces[at] = after if after[-1:] in "。！？；" else after + (end if end in "。！？；" else "")
        volume[key] = "".join(pieces)
    return fixed


def _schedule(answers: Any, total: int) -> str:
    return "\n".join(
        f"- 第 {reveal_chapter(item, total)} 章才揭开：{item['question']}答案：{item['truth']}"
        for item in answers or [] if isinstance(item, dict) and item.get("question") and item.get("truth")
    )


async def agree_volumes(
    project: dict[str, Any], bible: dict[str, Any], volumes: list[dict[str, Any]], completion: Completion
) -> tuple[list[dict[str, Any]], list[str]]:
    """``(volumes, notes)`` with the lines rewritten that give an answer away or contradict each other.  Never stops planning."""
    total = max((int(volume.get("chapter_end", 0) or 0) for volume in volumes), default=0)
    if not volumes or not total:
        return volumes, []
    schedule = _schedule(bible.get("mystery_answers"), total)
    settled = "\n\n".join(part for part in (
        author_block(project, project.get("production_spec", "") or project.get("premise", ""), 9000, 2600),
        f"【作者规则】\n{project['book_rules']}" if project.get("book_rules") else "",
        f"【谜底，和各在第几章揭开】\n{schedule}" if schedule else "",
    ) if part)
    changed: list[dict[str, str]] = []
    notes: list[str] = []
    for start in range(0, len(volumes), AT_ONCE):
        for _round in range(ROUNDS):
            # The volume before the first one read is there to join on to.
            shown = range(max(0, start - 1), min(len(volumes), start + AT_ONCE))
            rows = volume_rows([volumes[index] for index in shown], shown[0] + 1)
            spans = "、".join(f"第{index + 1}卷是第 {volumes[index].get('chapter_start')}-{volumes[index].get('chapter_end')} 章" for index in shown)
            listed = "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows)
            try:
                result, _warnings = await completion(
                    project.get("settings", {}),
                    [
                        {"role": "system", "content": DIRECTOR_VOLUMES_CHECK_PROMPT},
                        {"role": "user", "content": f"{settled}\n\n【分卷规划】（{spans}）\n{listed}"},
                    ],
                    temperature=0.1, max_tokens=2400, timeout_seconds=240, workload="planning", schema=CONFLICT_SCHEMA, think=CHECK,
                )
            except Exception as exc:  # noqa: BLE001 - the beats are read against the author once more
                notes.append(f"分卷规划没有连起来核对：{str(exc)[:120]}")
                break
            found = [
                item for item in accepted_conflicts(result, rows, f"{settled}\n{listed}")
                # A line is no proof against itself.
                if not verify_quote(item["before"], item["fact"], 0.9)["verified"]
            ]
            if not found:
                break
            volumes = _rewritten(volumes, found)
            changed += found
    if changed:
        notes.insert(0, f"分卷规划有 {len(changed)} 处漏了底或自相矛盾，已改正：" + "；".join(
            f"{item['label']}“{item['before'][:36]}”改成“{item['after'][:36]}”" for item in changed[:4]
        ))
    return volumes, notes
