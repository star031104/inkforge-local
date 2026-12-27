"""The writer gets full cards for the people of the chapter's scenes; the others are only mentioned."""
from app.story.cast import fixed_marks, on_stage
from app.story.chapter_contract import render_contract
from app.story.memory_extraction import real_clashes
from app.storage.schema.project import default_project
from app.writing.context_builder import build_prompt
from app.writing.dialogue_rehearsal import rehearsal_cast


def _book():
    book = default_project("p", "潮信", "2026-01-01T00:00:00Z")
    people = (
        ("孟川", "main", ["宋九"], "潮房书手"), ("崔守拙", "supporting", [], "守台人"), ("豆子", "supporting", [], "挂灯的孩子"),
        ("钟四娘", "supporting", [], "宇字塘段长"), ("韩敬斋", "supporting", [], "塘务通判"),
    )
    book["characters"] = [
        {"id": name, "name": name, "importance": weight, "aliases": aliases, "role": role, "active": True,
         "state": f"{name}眼下的情形", "personality": f"{name}的脾气", "dialogue_examples": [f"{name}说的话"]}
        for name, weight, aliases, role in people
    ]
    book["current_focus"] = "钟四娘来府衙讨银子，韩敬斋推诿。"
    book["chapters"] = [{
        "id": "c1", "title": "鼓架后的线香", "content": "", "summary": "", "plan": {
            "goal": "宋九躲在鼓架后记潮", "must_avoid": ["不得让韩敬斋出场"], "may_defer": ["给钟四娘回话"],
            "scenes": [{"place": "台顶", "want": "宋九想记下潮时", "obstacle": "崔守拙就在几步外", "choice": "豆子蹲下挡灯", "outcome": "记下两个数"}],
        },
    }]
    return book


def test_only_people_of_the_scenes_count_as_on_stage():
    book = _book()
    assert on_stage(book, book["chapters"][0]) == {"孟川", "崔守拙", "豆子"}
    book["chapters"][0]["plan"].pop("scenes")
    assert on_stage(book, book["chapters"][0]) == set()


def test_people_off_stage_get_one_line_instead_of_a_card():
    book = _book()
    prompt = build_prompt(book, {"chapter_id": "c1", "mode": "instruction", "instruction": "写本章"})
    text = "\n".join(str(message["content"]) for message in prompt.messages)
    assert "豆子的脾气" in text and "豆子说的话" in text
    assert "钟四娘的脾气" not in text and "钟四娘说的话" not in text
    assert "- 钟四娘：宇字塘段长；现状：钟四娘眼下的情形" in text


def test_without_scenes_the_named_people_keep_their_cards():
    book = _book()
    book["chapters"][0]["plan"].pop("scenes")
    prompt = build_prompt(book, {"chapter_id": "c1", "mode": "instruction", "instruction": "写本章"})
    assert "钟四娘的脾气" in "\n".join(str(message["content"]) for message in prompt.messages)


def test_nobody_rehearses_a_scene_they_are_not_in():
    book = _book()
    assert [item["name"] for item in rehearsal_cast(book, book["chapters"][0])] == ["崔守拙", "孟川", "豆子"]


def test_whoever_faces_the_lead_is_heard_before_his_friends():
    """Chapter 6 was rehearsed with the lead, two friends and the woman they talked about; the official who questions him was the fifth card."""
    book = _book()
    book["characters"].append({"id": "x", "name": "邬书手", "importance": "supporting", "aliases": [], "active": True})
    book["chapters"][0]["plan"].update(pov_character="孟川（宋九）", conflict="韩敬斋逼他停测，豆子在外头等", scenes=[
        {"size": "过场", "starts": "孟川", "want": "宋九要听一回鼓", "obstacle": "崔守拙守在台口", "choice": "宋九改在台口听", "outcome": "崔守拙收下册子"},
        {"size": "普通", "starts": "邬书手", "want": "交清页", "obstacle": "邬书手翻到背面，看见他替崔守拙记的数", "choice": "不抢回", "outcome": "邬书手报给韩敬斋"},
        {"size": "重头戏", "starts": "韩敬斋", "want": "不让钟四娘被提", "obstacle": "韩敬斋拿钟四娘全家连坐相逼", "choice": "应下停测，不牵钟四娘", "outcome": "暂缓提钟四娘"},
    ])
    chosen = [item["name"] for item in rehearsal_cast(book, book["chapters"][0])]
    assert chosen == ["孟川", "韩敬斋", "邬书手", "崔守拙"], "钟四娘 is talked about, and 豆子 is in none of the scenes"
    book["chapters"][0]["plan"].pop("scenes")
    without = [item["name"] for item in rehearsal_cast(book, book["chapters"][0])]
    assert without[0] == "孟川" and {"豆子", "韩敬斋"} <= set(without), "a plan without scenes says no more than who is named"


def test_a_note_counts_only_with_the_words_that_clash():
    text = "他记到十五夜。 第二天又写“第十五夜”。"
    kept = "前面写“记到十五夜”，后面又写“第十五夜”，两处差一夜"
    assert real_clashes([kept, "周主事是否另有用意，需确认", "“记到十五夜”与计划里写的不同"], text) == [kept]


def test_what_is_on_a_body_for_good_is_checked_like_any_other_fact():
    book = _book()
    for item in book["characters"]:
        item["appearance"] = {
            "孟川": "右手两指缠着布，常穿旧青布衫", "崔守拙": "左眼盲，眼窝微陷；右手虎口有敲鼓磨出的厚茧；腰间挂一只旧铜漏",
            "韩敬斋": "右手虎口有修塘落下的旧疤",
        }.get(item["name"], "")
    chapter = book["chapters"][0]
    marks = fixed_marks(book, chapter)
    assert marks == ["崔守拙：左眼盲，右手虎口有敲鼓磨出的厚茧"]  # a bandage comes off, and 韩敬斋 is not here
    chapter["plan"].update(marks=marks, hard_facts=["台阶一共四十一级"])
    text = render_contract(chapter)
    assert "F1 台阶一共四十一级" in text and f"F2 {marks[0]}" in text and "不能换地方" in text
