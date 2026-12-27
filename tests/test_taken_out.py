"""What somebody had cut from a chapter is not asked for again by its plan, and does not come back in other words."""
from __future__ import annotations


from app.review.repair_list import GONE, Carried, kept_until_the_end
from app.story.chapter_contract import build_contract, contract_report, render_contract, unfinished_items
from app.story.taken_out import came_back, speaks_of, what_left
from tests.test_repair_list import CUTS, TEXT, Answers, _checked, _edit, _refine

MEMORY = "那年冬天的事忽然顶上来——门闩没有推到头，他想回去看一眼，火已经上了房梁，弟弟没有跑出来。"
BEFORE = f"账本摊在案上。\n\n掌柜数到第三遍。\n\n{MEMORY}\n\n他把算盘往前推了推，说少了两吊。"
AFTER = BEFORE.replace(MEMORY, "他没有说话。")
PAST = "眼前的事让他想起自己的旧事（那年冬天他忘了门闩，想回去看一眼，火已经上了房梁，弟弟没能跑出来）；一个念头就够"


def test_only_what_the_chapter_tells_nowhere_any_more_has_left_it():
    assert what_left([MEMORY], AFTER) == MEMORY
    twice = AFTER + "\n\n夜里他又看见那扇门：门闩没有推到头，他想回去看一眼，火已经上了房梁，弟弟没有跑出来。"
    assert not what_left([MEMORY], twice), "it stood there twice, and one telling went"


def test_the_same_matter_is_known_in_other_words():
    assert speaks_of(PAST, MEMORY)
    assert not speaks_of("掌柜数到第三遍，说账上少了两吊钱，要他当面赔出来", MEMORY)
    back = AFTER.replace("掌柜数到第三遍。", "掌柜数到第三遍。他记得火已经上了房梁，他想回去看一眼，弟弟没能跑出来。")
    assert came_back([MEMORY], AFTER, back).startswith("他记得火已经上了房梁")
    assert not came_back([MEMORY], AFTER, AFTER.replace("他没有说话。", "他把账本合上，没有说话。"))


def test_the_plan_does_not_ask_for_it_again():
    """The plan went on asking for the memory, the critic missed it, and it was put back in the middle of somebody else's accounts."""
    chapter = {"plan": {"goal": "掌柜要他当面把少掉的两吊钱赔出来", "past": PAST, "reminders": ["那年冬天的火：他想回去看一眼，火已经上了房梁"]}}
    missing = [{"id": "C1", "status": "done"}, {"id": "C2", "status": "missing"}]
    assert unfinished_items(contract_report(chapter, missing)) and build_contract(chapter)["remind"]

    chapter["taken_out"] = [MEMORY]
    assert not unfinished_items(contract_report(chapter, missing)) and not build_contract(chapter)["remind"]
    goal, past = (next(line for line in render_contract(chapter).splitlines() if line.startswith(number)) for number in ("C1", "C2"))
    assert "不要补" in past and "不要补" not in goal
    assert f"也不要换个地方补回来）：\n- {MEMORY}" in render_contract(chapter)
    left_out = [{"id": "C1", "status": "missing"}, {"id": "C2", "status": "missing"}]
    assert len(unfinished_items(contract_report(chapter, left_out))) == 1, "what nobody had cut is still wanted"


def test_an_entry_is_not_ticked_off_when_what_it_wanted_gone_stands_somewhere_else():
    cut = {"id": "r9", "source": "整卷回顾", "message": "删去这段心里的旧事", "now": GONE, "was": [MEMORY]}
    carried = Carried(AFTER, done=[cut])
    assert carried.taken_out == [MEMORY]
    assert kept_until_the_end(carried, AFTER).done == [cut]
    moved = AFTER.replace("账本摊在案上。", "账本摊在案上。他想起那年冬天，他想回去看一眼，火已经上了房梁，弟弟没能跑出来。")
    left = kept_until_the_end(carried, moved).left
    assert left[0]["id"] == "r9" and left[0]["why"].startswith("原处删了，后来的改动又在别处写了一遍：“他想起那年冬天")


def test_what_a_review_had_cut_is_kept_with_the_chapter(tmp_path):
    last = TEXT.split("\n\n")[-1]
    place = f"P{len(TEXT.split(chr(10) * 2))}-S1"
    readers = Answers([{"edits": [_edit(1, place, "")]}], [_checked((1, "做到了", GONE, ""))])
    chapter, entry, _said, read = _refine(tmp_path, readers, entry=CUTS)
    assert last not in chapter["content"] and (entry["status"], entry["note"]) == ("resolved", GONE)
    assert chapter["taken_out"] == [last] and last in read[0][1], "whoever judges the chapter is told"
    assert "asked_for" not in chapter

    readers = Answers([{"edits": [_edit(1, place, "")]}], [_checked((1, "做到了", GONE, ""))])
    (tmp_path / "again").mkdir()
    chapter, _entry, _said, _read = _refine(tmp_path / "again", readers, entry=CUTS, score=lambda draft: 95 if last in draft else 60)
    assert last in chapter["content"] and not chapter["taken_out"], "nothing was taken out of a chapter that stays as it was"
