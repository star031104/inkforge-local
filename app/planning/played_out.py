"""What a chapter has just played is taken out of the routes behind it.

The routes of a volume are read through before the first line is written, and
after each chapter the next ones are asked whether the page still lets them
stand.  It did: nothing stands in the way of counting the same six books
again.  So the creditor counted them in one chapter, once more in the next with
the same words and the same outcome, and in the third a clerk recited the
result.  What is possible is not yet worth reading twice.

The program lays the scenes of the finished chapter beside the lines of the
next routes (``same_matter``), and a model with the page before it is asked
about what stands out, pair by pair: is it one matter, and if so, what is the
next step from where the page has left it?  The event of the beat goes along,
or the planner of that chapter would be shown the old one.  The route up next
is held against the chapters before that as well: it may have been changed, or
left alone, since they were read.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.core.text import bounded_excerpt
from app.llm.errors import recoverable_model_error
from app.llm.json_schemas import object_schema
from app.llm.structured_output import PLAN
from app.planning.conflicts import bare_line
from app.planning.route_validation import volume_beat
from app.planning.same_matter import NEAR, Played, played_in_routes
from app.planning.validation import _chinese_bigrams
from app.planning.whole_route import EVENT, MOST_LINES, line_name, route_lines
from app.story.cast import cast_names
from app.story.near_text import near_chapters, render_near

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

# For a model with room for one page only.
PAGE_CHARS = 6000
# A line says it in half a sentence now, or takes the next step from it; it may not turn into another line.
KEEPS_LINE = 0.25

_TEXT = {"type": "string"}
PLAYED_OUT_SCHEMA = object_schema({
    "pairs": {"type": "array", "items": object_schema({
        "n": {"type": "integer"}, "page": _TEXT, "why": _TEXT, "same": {"type": "boolean"},
        "lines": {"type": "array", "items": object_schema({"code": _TEXT, "rewrite": _TEXT}), "maxItems": MOST_LINES + 1},
    })},
})

PLAYED_OUT_SYSTEM = """你是长篇小说的责任编辑。一章刚刚写完。程序把写好的和后面几章的路线逐句比过，挑出几处：后面那一章要写的事，好像前面已经演过了。
读者隔一两章又看见同样的人、为同样的事、说差不多的话、得同样的结果，会觉得书停在原地。一条一条定：
1. 先在原文里找到演过的那一段，读完整：事情办到哪一步，结果是什么。
2. 后面那一章写的就是这件事，结果也还是那样，same 写 true。只是同样的人、同样的东西，办的是另一件事；或者那一章本来就从这个结果往前走了一步，same 写 false，lines 留空。
3. same 是 true 的，把那一章的每一栏从头读一遍，凡是写到这件事的都写出改好以后的全文，没有写到它的栏不写：
- 从原文里的那个结果往下走一步：换了条件，换了人来，多知道了一样，这一回成了或者断了，有人为它付了一样代价。这一步只用那一章已经有的人和东西，不添大事，也不抢更后面各章的事。
- 演过的只是一个念头、一句咽回去的话、一个手势，就从那几栏里拿掉，不再提它，只写他眼前做的事、眼前要问的话。
- 没有下一步可走，就在每一栏里缩成半句，只说它如今怎么样，把地方让给那一章的另一件事。
- 那一章末了欠多少、差多少、东西在谁手里，照原来写的；栏里写的别的事一个字不动。
- 新写的数目先从原文的结果算一遍：已经有几、这一回添几、还差几，加起来要对得上那一章末了的数。
- 章名后面写着那一章是哪一天，日期不动。限在那一天的事，到了那一天就有结果，不能再写成限到那天。
改完把那一章的几栏连起来读，只许有一种说法。
只返回严格 JSON：{"pairs":[{"n":1,"page":"原文里那一两句，逐字照抄","why":"40字以内","same":true,"lines":[{"code":"3.goal","rewrite":"这一栏改好以后的全文"}]}]}"""


def _lines(project: dict[str, Any], volume: dict[str, Any], number: int) -> list[tuple[str, str, str]]:
    """``(key, label, text)`` of all a later chapter is planned to be, the event of its beat first."""
    route = project["chapters"][number - 1].get("route")
    event = str(volume_beat(volume, number).get("event", "") or "").strip()
    return [*([(EVENT, line_name(EVENT), event)] if event else []), *route_lines(route if isinstance(route, dict) else {})]


def _pairs(project: dict[str, Any], volume: dict[str, Any], index: int, numbers: list[int]) -> list[Played]:
    """What the routes ``numbers`` still have of the chapter just written; the one up next also of the chapters before it."""
    pairs = played_in_routes(project, volume, index, numbers)
    for earlier in range(index - 1, max(-1, index - NEAR), -1):
        if numbers[0] == index + 2 and all(pair.chapter != numbers[0] for pair in pairs):
            pairs = [*played_in_routes(project, volume, earlier, numbers[:1]), *pairs]
    return pairs


def _pages(project: dict[str, Any], index: int, pairs: list[Played]) -> str:
    """The chapters the reader has just finished, and before them any other one that is spoken of."""
    near, chapters = near_chapters(project, index + 1), project["chapters"]
    older = [number for number in sorted({pair.seen_in for pair in pairs}) if number not in near]
    return "\n\n".join([
        *(f"第{number}章《{chapters[number - 1].get('title', '')}》\n{bounded_excerpt(str(chapters[number - 1].get('content', '') or ''), PAGE_CHARS)}" for number in older),
        *([render_near(project, index + 1)] if near else []),
    ])


def _asked(project: dict[str, Any], volume: dict[str, Any], pairs: list[Played]) -> str:
    def head(number: int) -> str:
        chapter = project["chapters"][number - 1]
        day = str(volume_beat(volume, number).get("date", "") or chapter.get("story_date", "") or "").strip()
        return f"第{number}章《{chapter.get('title', '')}》" + (f"（{day}）" if day else "")

    routes = "\n\n".join(
        "\n".join([head(number), *(f"[{number}.{key}] {label}：{text}" for key, label, text in _lines(project, volume, number))])
        for number in sorted({pair.chapter for pair in pairs})
    )
    doubts = "\n".join(
        f"{place}. 第{pair.chapter}章要写“{pair.planned}”；第{pair.seen_in}章的一场里已经有了“{pair.said}”"
        + ("" if pair.said == pair.outcome else f"，那一场的结果是“{pair.outcome}”")
        for place, pair in enumerate(pairs, start=1)
    )
    return f"【后面几章的路线】\n{routes}\n\n【要定的】\n{doubts}"


def _agreed(lines: list[tuple[str, str, str]], number: int, answer: Any, names: set[str]) -> dict[str, dict[str, str]]:
    """The rewritten lines that are still about the same things and bring in nobody new."""
    before = {key: text for key, _label, text in lines}
    known, fields = {name for name in names if any(name in text for text in before.values())}, {}
    for item in answer if isinstance(answer, list) else []:
        key = str(item.get("code", "") if isinstance(item, dict) else "").strip().strip("[]").removeprefix(f"{number}.")
        if key not in before:
            continue
        old, new = before[key], bare_line(item.get("rewrite"), line_name(key))
        words = _chinese_bigrams(old)
        if (
            new and new != old and len(new) <= max(60, int(len(old) * 1.4)) and len(words & _chinese_bigrams(new)) >= KEEPS_LINE * len(words)
            and not any(name in new for name in names - known)
        ):
            fields[key] = {"before": old, "after": new}
    return fields


async def routes_without_what_was_played(
    project: dict[str, Any], index: int, targets: list[int], volume: dict[str, Any],
    *, settings: dict[str, Any], completion: Completion,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """``(changes, routes that stay with the reason, what went wrong)`` for the ``targets`` behind chapter ``index + 1``.

    Nothing is asked where the program sees nothing played twice.
    """
    pairs = _pairs(project, volume, index, [number + 1 for number in targets])
    if not pairs:
        return [], [], ""
    try:
        result, _warnings = await completion(
            settings,
            [
                {"role": "system", "content": PLAYED_OUT_SYSTEM},
                {"role": "user", "content": f"【正文原文】\n{_pages(project, index, pairs)}\n\n{_asked(project, volume, pairs)}"},
            ],
            temperature=0.3, max_tokens=2400, timeout_seconds=240, workload="planning", schema=PLAYED_OUT_SCHEMA, think=PLAN,
        )
    except Exception as exc:  # noqa: BLE001 - the routes stand as they are
        if not recoverable_model_error(exc):
            raise
        return [], [], f"演过的事没有从后面的路线里划掉，沿用原路线：{exc}"
    answers = {item.get("n"): item for item in result.get("pairs") or [] if isinstance(item, dict)} if isinstance(result, dict) else {}
    names, changes, kept = cast_names(project), {}, []
    for place, pair in enumerate(pairs, start=1):
        answer = answers.get(place, {})
        why = " ".join(str(answer.get("why", "") or "").split())[:80]
        fields = _agreed(_lines(project, volume, pair.chapter), pair.chapter, answer.get("lines"), names) if answer.get("same") is True else {}
        if not fields:
            kept.append({"chapter": pair.chapter, "why": why or "没有人说得出下一步写什么"})
            continue
        change = changes.setdefault(pair.chapter, {
            "chapter": pair.chapter, "title": project["chapters"][pair.chapter - 1].get("title", ""),
            "reason": f"第{pair.seen_in}章已经演过：{pair.said[:60]}", "fields": {},
        })
        change["fields"] |= {key: values for key, values in fields.items() if key not in change["fields"]}
    return list(changes.values()), [item for item in kept if item["chapter"] not in changes], ""
