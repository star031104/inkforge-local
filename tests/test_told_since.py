"""What was so on the first morning and is not any more: secrets told, days gone by, papers laid on the table."""
from __future__ import annotations

from app.planning.opening import author_block
from app.story.authority_text import brief_card, character_card, goal_line, render_people
from app.story.epistemics import render_epistemic_context
from app.story.outlived import outlived
from app.story.retrieval import retrieve_memories
from app.story.told_since import rules_by_now, told_since
from app.writing.context_builder import _character_context

OLD = "七年前一场山火，他听见铃响得不对，想再听一遍才喊人，迟了一刻，师弟阿满没能跑出来。这件事他没跟任何人说过。"
RULE = "不写鬼神。\n七年前阿满的事，主角未对任何人说过。"
ASK = "顾平会说出阿满的事吗？"


def _book(told: bool = True) -> dict:
    fact = {
        "text": "顾平对沈四姑说：七年前铃响得不对想再听一遍，迟了一刻，阿满没跑出来", "active": True, "valid_from_chapter": 4,
        "source_chapter_id": "c4", "known_by": ["顾平", "沈四姑"], "visibility": "private",
    }
    old = {"text": "顾平七年前想再听一遍铃，迟了一刻，阿满没跑出来，此事未对人说。", "active": True, "valid_from_chapter": 1, "visibility": "private", "importance": 5}
    return {
        "book_rules": RULE, "production_spec": OLD, "settings": {},
        "characters": [
            {"name": "顾平", "importance": "main", "secrets": OLD, "goal": "守住钟楼", "goal_history": []},
            {"name": "沈四姑", "importance": "supporting", "secrets": "她看见了是谁锁的门，从不对人讲", "goal": ""},
        ],
        "chapters": [{"id": f"c{n}", "title": "", "content": "", "plan": {}, "story_date": date} for n, date in enumerate(
            ("永和三年三月初一", "永和三年三月初三", "永和三年三月初八", "永和三年三月初九", "永和三年三月十五", "永和三年三月十六", "永和三年三月十七"), start=1)],
        "memory": {
            "facts": [old, fact] if told else [old],
            "plot_threads": [{"title": ASK, "status": "closed" if told else "open", "closed_chapter_number": 4 if told else None}],
        },
        "planning": {
            "master": {"mystery_answers": [{"question": ASK, "truth": "顾平会说出阿满的事：七年前他想再听一遍铃，迟了一刻，阿满没跑出来。", "reveal_chapter": 4}]},
            "fixed_dates": [{"date": "三月十五", "event": "开钟与春祭大典"}],
        },
    }


def test_what_he_has_told_is_said_beside_the_rule_that_he_has_told_nobody():
    book = _book()
    assert rules_by_now(book, 4) == RULE, "the chapter he tells it in still has it before it"
    now = rules_by_now(book, 5)
    assert now.startswith(RULE) and "“七年前阿满的事，主角未对任何人说过”，第4章顾平已经对沈四姑说过" in now and "没有听见的人仍旧不知道" in now
    assert rules_by_now(_book(told=False), 7) == RULE


def test_a_sentence_that_only_points_back_is_read_with_the_one_before_it():
    row = told_since(_book(), 6, OLD)[0]
    assert (row.chapter, row.by, row.to) == (4, "顾平", "沈四姑")
    assert row.text.startswith("七年前一场山火") and row.text.endswith("这件事他没跟任何人说过。") and len(row.text) < 40


def test_the_words_of_a_claim_are_enough_where_the_book_asked_no_question():
    book = _book()
    book["planning"]["master"]["mystery_answers"] = []
    assert told_since(book, 6, OLD)[0].since == "第4章顾平已经对沈四姑说过"
    assert not told_since(book, 6, "她看见了是谁锁的门，从不对人讲"), "what somebody else told is not hers"


def test_cards_the_brief_and_old_memories_say_it_too():
    book = _book()
    people = render_people(book, "顾平和沈四姑", 6, 9000, secrets=True)
    assert people.count("第4章顾平已经对沈四姑说过") == 1
    assert "说过" not in character_card(book["characters"][0], 6, secrets=True).split("只有本人知道的事")[1].replace("任何人说过", ""), "without the book nothing is known"
    assert "已经对沈四姑说过" in brief_card(book["characters"][0], 6, secrets=True, project=book)
    assert "第4章顾平已经对沈四姑说过" in author_block(book, OLD, number=6) and "已经对沈四姑" not in author_block(book, OLD)
    assert "第4章顾平已经对沈四姑说过" in _character_context(book, "顾平", current_chapter_number=6, pov_name="顾平")
    hits = [hit.content for hit in retrieve_memories(book, "阿满 七年前", current_chapter_index=5)]
    assert any("此事未对人说。（第4章顾平已经对沈四姑说过）" in text for text in hits)


def test_a_goal_whose_day_is_over_says_so():
    book = _book()
    person = {"name": "周监院", "goal": "", "goal_history": [{"chapter_number": 4, "text": "把顾平调离钟楼，稳住春祭"}]}
    assert "已经过了" not in goal_line(person, 5, book), "the day itself is not over"
    assert "“稳住春祭”说的是三月十五，已经过了" in goal_line(person, 6, book)
    assert "已经过了" not in goal_line(person, 6)


def test_only_the_clause_with_a_day_in_it_is_over():
    book = _book()
    assert outlived(book, 3, "明晚自己上楼敲钟，把旧账查清", 2) == "（“明晚自己上楼敲钟”说的是三月初四，已经过了：现在要什么，照后来的结果写）"
    for lasting in ("连听十五日，记下差多少", "从三月初三起逐日上楼", "每晚替他数钟声", "查清三年前谁锁的门", "三月带人来对账"):
        assert not outlived(book, 7, lasting, 2), lasting
    assert "三月十五" in outlived(book, 6, "留下等十五日午时", 3) and not outlived(book, 5, "十五日前交出钥匙", 3)
    assert not outlived(book, 6, "", 2) and not outlived(book, 6, "明日交齐", 0)


def test_what_was_laid_on_the_table_is_hidden_from_nobody_who_sat_at_it():
    book = _book()
    names = ("周监院", "陈更夫")
    book["characters"] += [{"name": name, "importance": "supporting", "goal": ""} for name in names]
    book["memory"]["facts"] = [
        {"text": "顾平把写着钟点的草图掖进袖里，没有交给周监院。", "active": True, "visibility": "private", "importance": 5, "source_chapter_id": "c2", "known_by": []},
        {"text": "顾平在钟楼下当众摊开草图和旧账，报三月十五开钟早一刻。", "active": True, "visibility": "objective", "importance": 4, "source_chapter_id": "c4", "known_by": []},
    ]
    book["chapters"][3]["content"] = "周监院走近。周监院低头看草图。周监院没有说话。“陈更夫呢？陈更夫！陈更夫！”"
    text = render_epistemic_context(book, 5, "顾平、周监院、陈更夫说起草图")
    line = next(row for row in text.splitlines() if "掖进袖里" in row)
    assert "陈更夫" in line and "周监院" not in line.rpartition("：")[2], "called for three times is not there"
    before = render_epistemic_context(book, 3, "顾平、周监院、陈更夫说起草图")
    assert "周监院" in next(row for row in before.splitlines() if "掖进袖里" in row).rpartition("：")[2]
