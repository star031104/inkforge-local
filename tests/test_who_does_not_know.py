"""Nobody is told that he cannot know what he has held in his hands, and what is kept back stands once with those it is kept from."""
from __future__ import annotations

from app.story.continuity_state import injury_states
from app.story.epistemics import HIDDEN_LABEL, HIDDEN_SHOWN, UNHEARD_LABEL, kept_from_him, render_epistemic_context
from app.storage.schema.project import default_project

PEOPLE = {"沈砚": ["沈九"], "冯巡检": ["冯大人"], "阿满": [], "老周": []}
FIRST = "沈砚把半块木牌按在桌上。冯巡检接过去看，冯巡检看了牌上的字，冯大人又把牌推回来。“阿满呢？阿满怎么还不来？阿满！”沈砚没有答。"
SECRET = "沈砚把另一半账册藏进灶膛，没告诉任何人"


def _fact(text: str, **more) -> dict:
    return {"id": text[:6], "text": text, "importance": 4, "visibility": "private", "reader_known": True, "known_by": [], "source_chapter_id": "c1", **more}


def _book(*facts: dict, ledger: dict[str, str] | None = None) -> dict:
    book = default_project("p", "旧账", "2026-01-01T00:00:00Z")
    book["characters"] = [
        {"id": name, "name": name, "importance": "main" if name == "沈砚" else "supporting", "aliases": aliases, "active": True,
         "knowledge_ledger": [{"text": line, "chapter_number": 1}] if (line := (ledger or {}).get(name)) else []}
        for name, aliases in PEOPLE.items()
    ]
    book["chapters"] = [
        {"id": "c1", "title": "查账", "content": FIRST, "summary": "冯巡检来查账。"},
        {"id": "c2", "title": "旧册", "content": "", "summary": "", "plan": {"goal": "沈砚翻出账册和木牌，冯巡检、阿满、老周都在场"}},
    ]
    book["memory"]["facts"] = list(facts)
    return book


def _kept(book: dict, *names: str) -> str:
    return render_epistemic_context(book, 1, "沈砚翻出账册和木牌，冯巡检、阿满、老周都在场", set(names) or None)


def _who(name: str) -> dict:
    return {"name": name, "aliases": PEOPLE[name]}


def test_a_plain_memory_is_not_held_against_whoever_was_there():
    held = _fact("沈砚的半块木牌上刻着“库九”两个字")
    assert kept_from_him(_who("冯巡检"), held, FIRST) == "", "he had it in his hands"
    assert kept_from_him(_who("阿满"), held, FIRST) == UNHEARD_LABEL, "he was only called for"
    assert kept_from_him(_who("老周"), held, FIRST) == UNHEARD_LABEL
    assert kept_from_him(_who("老周"), _fact("沈砚对冯巡检说：木牌是老周给的"), FIRST) == "", "he has a part in it"


def test_what_was_kept_back_is_held_against_everybody():
    for text in (SECRET, "沈砚偷偷配了一把钥匙", "沈砚断定冯巡检没有凭据", "沈砚对阿满说：这事别往外说"):
        assert kept_from_him(_who("冯巡检"), _fact(text), FIRST) == HIDDEN_LABEL, text
    for text in ("沈砚当众说左手写的字不是他藏的", "老周记下这笔账，说日后不替沈砚瞒着"):
        assert kept_from_him(_who("冯巡检"), _fact(text), FIRST) == "", text
    assert kept_from_him(_who("冯巡检"), _fact("牌是冯巡检自己刻的", author_only=True), FIRST) == HIDDEN_LABEL


def test_a_secret_stands_once_with_the_names_of_those_who_do_not_know_it():
    text = _kept(_book(_fact(SECRET, known_by=["沈砚"]), _fact("沈砚的半块木牌上刻着“库九”两个字", known_by=["沈砚"])))
    assert text.count(f"- {SECRET}｜不知道的人：冯巡检、阿满、老周") == 1 and HIDDEN_LABEL not in text
    assert "两个字｜没有听说的人：阿满、老周" in text


def test_for_one_person_alone_it_stands_in_his_own_part():
    text = _kept(_book(_fact(SECRET, known_by=["沈砚"])), "阿满")
    # The point of view is always shown; without one there is nobody else.
    assert f"{HIDDEN_LABEL}：{SECRET}" in text and "不知道的人" not in text


def test_what_he_has_in_other_words_is_not_held_against_him():
    book = _book(_fact(SECRET, known_by=["沈砚"]), _fact("沈砚家里原来有三口人，前年搬来的"), ledger={"阿满": "另一半账册在沈砚家灶膛里"})
    text = _kept(book)
    assert f"- {SECRET}｜不知道的人：冯巡检、老周" in text


def test_no_more_than_a_few_and_the_secrets_first():
    trifles = [_fact(f"沈砚第{number}回翻账册，翻到木牌那一页") for number in range(9)]
    text = _kept(_book(*trifles, _fact(SECRET, known_by=["沈砚"])))
    assert text.count("｜不知道的人：") == 1 and text.count("｜没有听说的人：") == HIDDEN_SHOWN - 1
    assert text.index(SECRET + "｜") < text.index("｜没有听说的人：")


def _wound(chapter: int, state: str, name: str, who: str = "阿满", severity: str = "light") -> dict:
    return {"character": who, "injury": name, "state": state, "severity": severity, "chapter_number": chapter}


def test_a_hand_is_one_hand_and_a_new_wound_is_from_its_own_chapter():
    memory = {"injury_events": [
        _wound(3, "healing", "右手断伤", "沈砚", "medium"), _wound(6, "healing", "右手断伤（裹布）", "沈砚", "medium"),
        _wound(3, "healing", "膝盖磕破"), _wound(22, "fresh", "膝盖磕破"),
    ]}
    states = injury_states(memory, 25)
    assert {key: state["first_chapter"] for key, state in states.items()} == {"沈砚|右手断伤": 3, "阿满|膝盖磕破": 22}
    assert "阿满|膝盖磕破" in injury_states(memory, 8) and "阿满|膝盖磕破" not in injury_states(memory, 9), "a graze heals"
    assert "沈砚|右手断伤" in injury_states(memory, 21), "a broken hand does not, unless it is written"


def test_a_wound_still_bleeding_in_the_next_chapter_is_the_same_one():
    memory = {"injury_events": [_wound(3, "fresh", "刀伤", severity="severe"), _wound(4, "fresh", "刀伤", severity="severe")]}
    assert injury_states(memory, 5)["阿满|刀伤"]["first_chapter"] == 3
    healed = {"injury_events": [_wound(3, "fresh", "刀伤"), _wound(4, "healed", "刀伤"), _wound(5, "healing", "刀伤")]}
    assert injury_states(healed, 6)["阿满|刀伤"]["first_chapter"] == 5
