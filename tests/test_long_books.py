"""A book of a hundred chapters and more: the memory is looked through once, not once for everybody and every line.

What is picked must not change by it, so the quick ways are held against the plain ones.
"""
from __future__ import annotations

import random
from collections import Counter
from types import SimpleNamespace

from app.review.manuscript_quality import (
    LEARNED_MAX_LEN, LEARNED_MIN_LEN, _in_planning, _repeated_runs,
)
from app.storage.project_store import ProjectStore
from app.story import epistemics, knowledge, memory
from app.story.epistemics import SAME_THING, _said_there, claims_made, render_epistemic_context
from app.story.knowledge import canonical_name, name_book, relevant_facts
from app.story.memory import lexical_similarity, relevance, terms
from app.story.retrieval import REPEAT_COST, _alike, _next

WORDS = "灯塔渡口铜漏旧册竹片潮声石阶盐仓木牌灶砖书手闸门雨棚鼓声纸页绳结账目印信"


def _line(rng: random.Random, size: int) -> str:
    return "".join(rng.choice(WORDS) for _ in range(size))


def test_a_line_that_says_the_same_is_found_without_going_through_all_of_them():
    rng = random.Random(7)
    worth = {word: rng.uniform(0.2, 6.0) for word in terms(WORDS)}.get
    for _ in range(200):
        own = [set(rng.sample(sorted(terms(WORDS)), rng.randint(1, 12))) for _line_no in range(rng.randint(0, 30))]
        asked = set(rng.sample(sorted(terms(WORDS)), rng.randint(1, 14)))
        whole = sum(worth(word) for word in asked)
        shares = [sum(worth(word) for word in asked & line) for line in own]
        if any(abs(share - SAME_THING * whole) < 1e-9 for share in shares):
            continue
        assert _said_there(own, worth)(asked) is any(share >= SAME_THING * whole for share in shares)
    assert _said_there([{"灯塔"}], worth)(set()) is False


def test_the_next_memory_is_the_one_a_full_comparison_would_pick():
    rng = random.Random(11)
    for _ in range(200):
        queue = [
            SimpleNamespace(words=terms(_line(rng, rng.randint(1, 9))), hit=SimpleNamespace(score=rng.choice([0.2, 0.5, 0.5, 0.9, 1.1])))
            for _item in range(rng.randint(1, 25))
        ]
        chosen = [SimpleNamespace(words=terms(_line(rng, 8))) for _item in range(rng.randint(0, 6))]
        close = [max((_alike(item.words, other.words) for other in chosen), default=0.0) for item in queue]
        place = max(range(len(queue)), key=lambda index: queue[index].hit.score - REPEAT_COST * close[index])
        item, near = _next(queue, chosen)
        assert item is queue[place] and near == close[place]


def test_worn_phrases_are_counted_as_if_every_stretch_had_been():
    rng = random.Random(3)
    phrases = [_line(rng, size) for size in (4, 5, 7, 9, 12)]
    pages = [
        [_line(rng, 6) + rng.choice(phrases) + _line(rng, 5) for _run in range(8)] for _page in range(9)
    ]
    totals, documents = Counter(), Counter()
    for runs in pages:
        local = Counter(
            run[index : index + size] for run in runs for size in range(LEARNED_MIN_LEN, LEARNED_MAX_LEN + 1)
            for index in range(len(run) - size + 1)
        )
        totals.update(local)
        documents.update(local.keys())
    plain = {phrase: (totals[phrase], count) for phrase, count in documents.items() if count >= 3 and totals[phrase] >= 4}
    assert plain and _repeated_runs(pages, 3) == plain

    planning = "渡口的旧册，" + phrases[2] + "。灯塔、铜漏"
    half = {
        phrase for phrase in plain
        if any(phrase[index : index + size] in planning for size in range(max(3, (len(phrase) + 1) // 2), len(phrase) + 1)
               for index in range(len(phrase) - size + 1))
    }
    assert half and half != set(plain) and _in_planning(plain, planning) == half


def test_what_two_lines_share_does_not_depend_on_who_takes_them_apart():
    left, right = "左手抄完旧册，压在灶砖底下", "旧册压在灶砖底下，左手抄的"
    both = len(terms(left) & terms(right)) / len(terms(left) | terms(right))
    assert lexical_similarity(left, right) == both == lexical_similarity(left, right, terms)
    assert lexical_similarity("", right) == 0.0 == lexical_similarity("？！", "。。")
    assert relevance(left, right) == relevance(terms(left), right) > 0


def test_names_are_looked_up_once_for_all_the_facts(monkeypatch):
    project = {
        "characters": [{"name": "许澄", "aliases": ["阿澄"]}],
        "knowledge": {"entities": [], "facts": [
            {"id": f"f{number}", "status": "confirmed", "subject": "阿澄" if number % 2 else "渡口", "predicate": "记下", "object": f"第{number}页"}
            for number in range(60)
        ]},
    }
    assert name_book(project)(" 阿澄 ") == canonical_name(project, "阿澄") == "许澄" and canonical_name(project, "") == ""
    built = []
    original = knowledge._entity_index
    monkeypatch.setattr(knowledge, "_entity_index", lambda told: built.append(1) or original(told))
    assert {fact["subject"] for fact in relevant_facts(project, ["许澄"], "许澄翻册子", limit=30)} == {"阿澄"}
    assert len(built) == 1


def test_a_long_memory_is_taken_apart_once_for_the_whole_cast(monkeypatch):
    rng = random.Random(5)
    people = ["许澄", "沈砚", "陆川", "阿圆", "老秦"]
    facts = [
        {"id": f"f{number}", "text": f"{rng.choice(people)}{_line(rng, 14)}。", "active": True, "visibility": "private", "importance": 5,
         "chapter_id": "c1", "known_by": [rng.choice(people)]}
        for number in range(300)
    ]
    project = {
        "chapters": [{"id": "c1", "content": "灯亮着。", "plan": {}}, {"id": "c2", "content": "", "plan": {}}],
        "characters": [{"name": name, "active": True} for name in people], "memory": {"facts": facts}, "narrative": {},
    }
    taken_apart = Counter()
    original = memory.terms

    def counted(text):
        taken_apart.update([text])
        return original(text)

    monkeypatch.setattr(memory, "terms", counted)
    monkeypatch.setattr(epistemics, "terms", counted)
    shown = render_epistemic_context(project, 1, "许澄去渡口找旧册", set(people))
    assert "许澄" in shown and "沈砚" in shown
    assert max(taken_apart[fact["text"]] for fact in facts) < len(people), "however many people are asked about it"


def test_who_told_whom_is_read_the_same_the_second_time():
    book = {"facts": [{"text": "许澄对沈砚说：渡口那夜灯是灭的。", "valid_from_chapter": 3}, {"text": "许澄翻过旧册。", "valid_from_chapter": 4}]}
    first = claims_made(book, {"name": "许澄"})
    assert first == [(3, "许澄对沈砚说：渡口那夜灯是灭的。", "沈砚", "渡口那夜灯是灭的。")] == claims_made(book, {"name": "许澄"})
    assert claims_made(book, {"name": "许澄"}, 3) == [] == claims_made(book, {"name": "沈砚"})


def test_the_shelf_says_whether_a_book_is_there_and_keeps_its_key_out_of_the_file(tmp_path):
    store = ProjectStore(tmp_path / "long.db")
    project = store.create("夜渡")
    assert store.has(project["id"]) and not store.has("nobody") and not store.has("")
    project["settings"]["api_key"] = "sk-only-here"
    saved = store.save(project["id"], project, reason="settings")
    assert saved["settings"]["api_key"] == "sk-only-here" == project["settings"]["api_key"] == store.get(project["id"])["settings"]["api_key"]
    assert b"sk-only-here" not in (tmp_path / "long.db").read_bytes()
