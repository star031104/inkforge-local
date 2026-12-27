"""Why the man in the way does it is heard from him once, and not only written on his card."""
from __future__ import annotations

import pytest

from app.planning.reader_tasks import reader_tasks, unplaced
from app.story.his_reason import HIS_REASON, his_reason, most_said, why_pairs

REASON = "程监院：钟楼裂了他先请人看过，又想照实报上去；可一报裂缝州里会收走修楼的木料，楼不修下回塌得更惨，他把裂缝写成旧痕"
STAGE = "程监院走上来。程监院翻册子。程监院把门关上。“规矩就是规矩。”"
IN_THE_WAY = ["程监院带两个杂役堵在楼梯口，不许他上楼。"]


def _book(pages: list[str], **extra) -> dict:
    return {
        "characters": [
            {"name": "顾平", "importance": "main"},
            {"name": "程监院", "importance": "supporting", "fears": "怕州里收走修楼的木料，怕楼在他任上塌。最怕有人翻出那三年前的裂缝。",
             "values": "先保楼，再保人。一报真数木料就断，楼不修下回塌得更惨。"},
        ],
        "chapters": [{"id": f"c{n}", "title": "", "content": text, "plan": {}, "route": {}} for n, text in enumerate([*pages, ""], start=1)],
        "planning": {"master": {"reasons": [REASON]}}, "memory": {}, **extra,
    }


def test_the_reader_who_has_only_heard_rules_from_him_is_to_hear_what_he_is_afraid_for():
    line = his_reason(_book([STAGE] * 4), 4, {}, IN_THE_WAY)
    assert line.startswith(f"{HIS_REASON}，程监院：") and "怕州里收走修楼的木料" in line and "楼不修下回塌得更惨" in line
    assert "三年前" not in line and "写成旧痕" not in line, "what he hides is not handed to anybody"


@pytest.mark.parametrize("change", [
    lambda book, way: (book, []),
    lambda book, way: (book, ["杂役照程监院令守着门。", "程监院留话谁也不许上楼。", "程监院差役立在阶下。"]),
    lambda book, way: (_book([STAGE] * 3), way),
    lambda book, way: (_book([STAGE] * 3 + [STAGE + "\n“报上去，修楼的木料州里就收走了。”程监院说。"]), way),
    lambda book, way: ({**book, "planning": {"master": {"reasons": []}}}, way),
], ids=["not there", "only by his order", "hardly known", "he has said it", "no reason of his own"])
def test_most_chapters_are_not_asked(change):
    book, way = change(_book([STAGE] * 4), IN_THE_WAY)
    assert his_reason(book, len(book["chapters"]) - 1, {}, way) == ""


def test_it_is_not_asked_for_again_and_again():
    book = _book([STAGE] * 9)
    line = his_reason(book, 4, {}, IN_THE_WAY)
    book["chapters"][4]["plan"]["owed"] = [line]
    assert not his_reason(book, 5, {}, IN_THE_WAY) and his_reason(book, 7, {}, IN_THE_WAY)
    for place in (5, 6):
        book["chapters"][place]["plan"]["owed"] = [line]
    assert not his_reason(book, 9, {}, IN_THE_WAY)


def test_the_chapter_he_owns_up_in_gets_the_whole_reason():
    book = _book([STAGE + "\n“修楼的木料一断，谁还来修。”程监院说。"] * 4)
    assert not his_reason(book, 4, {}, IN_THE_WAY)
    line = his_reason(book, 4, {"goal": "程监院当众认下裂缝早就有，交出钥匙。"})
    assert "他把裂缝写成旧痕" in line and "用他自己的话" in line


def test_what_the_route_has_him_say_is_asked_for_from_the_start():
    route = {"conflict": "程监院以修楼的木料会被收走压住追问，命人先封楼。"}
    assert his_reason(_book([STAGE]), 1, route)
    assert not his_reason(_book([STAGE]), 1, {"conflict": "程监院命人先封楼。"})


def test_the_task_belongs_to_the_scene_he_speaks_of_it_in():
    book = _book([STAGE] * 4)
    line = his_reason(book, 4, {}, IN_THE_WAY)
    scenes = [
        {"where": "院里", "obstacle": "门锁着", "choice": "他绕到后墙", "outcome": "进了院子"},
        {"where": "楼梯口", "obstacle": IN_THE_WAY[0], "choice": "他问裂缝几时有的", "outcome": "没能上楼"},
    ]
    plan = {"owed": [line], "scenes": scenes}
    assert line in unplaced(book, 4, plan)
    scenes[1]["outcome"] = "程监院说州里收走木料，这楼就没人修，话说完把门关上"
    assert line not in unplaced(book, 4, plan)
    book["chapters"][4]["plan"] = plan
    task = next(task for task in reader_tasks(book, 4, book["chapters"][4]) if task.text == line)
    assert task.told("“规矩是规矩。”\n“州里一收走木料，修楼的人就散了。”程监院说。") and not task.told("“规矩是规矩。”程监院说。")


def test_only_the_clauses_that_say_why_are_listened_for():
    words = why_pairs(REASON.partition("：")[2], ["程监院"])
    assert {"木料", "收走", "下回"} <= words and "看过" not in words
    assert most_said("木料\n\n一\n\n二\n\n三\n\n收走", words) == 1, "far apart is not together"
