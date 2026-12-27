"""What somebody says of where he comes from is kept, and he has to say it the same way again."""
import asyncio

from app.review.memory_settlement import _apply_director_memory
from app.story.authority_text import render_people, render_settled
from app.story.epistemics import CLAIMS_LABEL, claim_heard_by, claims_of, render_epistemic_context
from app.story.memory_extraction import MEMORY_STAGES, extract_staged_memory
from app.storage.schema.project import default_project
from app.writing.context_builder import build_prompt

TEXT = "沈砚把册子推回去。“我是今年春上才进的账房，”他说，“前年的账不经我手。”冯巡检看了他一眼，没有再问。"
SAID = "沈砚对冯巡检说：他今年春上才进账房，前年的账不经手"


def _book() -> dict:
    book = default_project("p", "旧账", "2026-01-01T00:00:00Z")
    book["characters"] = [
        {"id": name, "name": name, "importance": weight, "aliases": aliases, "role": role, "active": True}
        for name, weight, aliases, role in (
            ("沈砚", "main", ["沈九"], "账房先生"), ("冯巡检", "supporting", [], "巡检"), ("阿满", "supporting", [], "挑夫"),
        )
    ]
    book["chapters"] = [
        {"id": "c1", "title": "查账", "content": TEXT, "summary": "冯巡检来查账。"},
        {"id": "c2", "title": "旧册", "content": "", "summary": "",
         "plan": {"goal": "沈砚翻出前年的账册，冯巡检和阿满都在场"}},
    ]
    return book


def _settled() -> dict:
    book = _book()
    _apply_director_memory(book, book["chapters"][0], {
        "summary": "冯巡检来查账。", "story_so_far": "冯巡检来查账。",
        "facts": [{"text": SAID, "tags": ["沈砚", "冯巡检"], "importance": 4, "visibility": "private",
                   "evidence": "我是今年春上才进的账房"}],
    })
    return book


def test_the_facts_stage_asks_for_what_people_say_of_themselves():
    asked = []

    async def fake(settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return {"facts": [{"text": SAID}]}, []

    stage = tuple(item for item in MEMORY_STAGES if item.name == "facts")
    result = asyncio.run(extract_staged_memory({}, "S", {}, completion=fake, stages=stage))
    assert result["facts"][0]["text"] == SAID and "真话谎话都要记" in asked[0] and "谁对谁说：" in asked[0]


def test_only_a_sentence_somebody_said_to_somebody_counts():
    cast = _book()["characters"]
    assert claim_heard_by(cast, SAID) == ["沈砚", "冯巡检"]
    assert claim_heard_by(cast, "沈九跟冯巡检和阿满说过：他不识字") == ["沈砚", "冯巡检", "阿满"]
    for text in ("沈砚对冯巡检很客气，说：账在柜里", "冯巡检收走了前年的账册", ""):
        assert claim_heard_by(cast, text) == []
    assert claim_heard_by(None, SAID) == []


def test_whoever_said_it_or_heard_it_knows_it_and_nobody_else():
    book = _settled()
    assert book["memory"]["facts"][0]["known_by"] == ["沈砚", "冯巡检"]
    shown = render_epistemic_context(book, 1, "沈砚翻出前年的账册，冯巡检和阿满都在场")
    blocks = {name: shown.split(f"【{name}】")[1].split("【")[0] for name in ("沈砚", "冯巡检", "阿满")}
    assert f"可作为行动依据：{SAID}" in blocks["沈砚"] and f"可作为行动依据：{SAID}" in blocks["冯巡检"]
    assert SAID not in blocks["阿满"] and f"- {SAID}｜没有听说的人：阿满" in shown


def test_the_words_stand_on_the_card_of_whoever_said_them():
    book = _settled()
    line = f"{CLAIMS_LABEL}：{SAID}（第1章）"
    cards = render_people(book, book["chapters"][1]["plan"]["goal"], 2, 9000)
    assert line in cards.split("【冯巡检】")[0] and cards.count(line) == 1
    assert line in render_settled(book, "沈砚翻出前年的账册", 1)
    prompt = build_prompt(book, {"chapter_id": "c2", "mode": "instruction", "instruction": "写本章"})
    assert line in "\n".join(str(message["content"]) for message in prompt.messages)
    assert claims_of(book["memory"], book["characters"][0], 1) == [], "the chapter it was said in does not quote itself"


def test_of_many_the_ones_about_this_chapter_come_first():
    memory = {"facts": [{"text": f"沈砚对阿满说：第{number}件旧事他没有碰过", "valid_from_chapter": number} for number in range(1, 12)]}
    memory["facts"][2]["text"] = "沈砚对阿满说：前年的账册是他烧掉的"
    memory["facts"].append({"text": "沈砚对阿满说：他从没来过这里", "valid_from_chapter": 12, "active": False})
    kept = claims_of(memory, {"name": "沈砚"}, 20, "前年的账册少了一本")
    assert len(kept) == 5 and "沈砚对阿满说：前年的账册是他烧掉的（第3章）" in kept and "（第11章）" in kept[-1]
