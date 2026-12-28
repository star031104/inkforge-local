"""What the author's rules punish has consequences in the plan, and what only four people know is not told to a whole court."""
from __future__ import annotations

import asyncio

from app.planning.chapter_questions import question_chapters
from app.planning.doubts import beat_rows, program_doubts, route_rows
from app.planning.opening import create_opening_steps
from app.planning.own_questions import out_of_nowhere
from app.planning.read_through import Reading
from app.planning.rule_breaks import BREAK_SYSTEM, MOST_BREAKS, SHOWN_SYSTEM, TOLD_SYSTEM, rule_questions, rules_to_keep, told_to_all

ROD = "传话说错一个字叫“错诏”，挨板子；故意说错叫“矫诏”，斩。"
FOUR = "知道他真的哑了的只有四个人：皇帝自己、太后、老太监冯安、阿蘅。"
HERSELF = "林听对外一直是阿蘅。她是谁，全书最多让一个人知道。"
CLOUD = {"base_url": "https://api.example.test/v1", "api_key": "k", "model": "m"}


def _entry(content: str, category: str = "制度", **more) -> dict:
    return {"title": content[:6], "content": content, "category": category, "source": "author", "canon": "hard", **more}


PROJECT = {
    "settings": CLOUD, "book_rules": f"文风干净，少用比喻。\n{HERSELF}\n传话说错一个字叫错诏，挨板子；故意说错叫矫诏，斩。这条罚则必须严格照用。",
    "world_entries": [_entry(ROD), _entry(FOUR, "历史"), _entry("原来的阿蘅三天前刚挨过二十板子。", "历史"), _entry("太后听政六年。", "历史")],
    "characters": [
        {"name": "林听", "aliases": ["阿蘅"]}, {"name": "穆珩", "aliases": ["皇帝"]}, {"name": "周太后", "aliases": ["太后"]}, {"name": "冯安"},
        {"name": "顾延之", "aliases": ["首辅"]}, {"name": "贺川"},
    ],
}


def _beat(number: int, event: str, **more) -> dict:
    return {"number": number, "date": f"永宁七年正月初{'一二三四五六七八九'[number - 1]}", "scene": "殿上", "event": event, "gain": "", "reader_learns": "", "covers": [], **more}


SHEET = [
    _beat(1, "林听请穆珩重比，拖过第一回"),
    _beat(2, "林听当众把“留”改回“驳”，认下前后不一，三人都不愿当场闹大"),
    _beat(3, "冯安在阶下当着百官说出那夜锁殿，皇帝烧哑，他瞒了半年"),
    _beat(4, "贺川收回玉佩", reader_learns="知道皇帝真哑的仍只有四人"),
]


def _look(rules: dict[str, list[dict]], asked: list | None = None):
    """Somebody who answers for each rule what is given for it, and for every other chapter nothing."""
    async def completion(_settings, messages, *, schema, validate, **_options):
        system, user = (item["content"] for item in messages)
        rule = user.split("【作者立的】")[1].split("\n")[0]
        if asked is not None:
            asked.append((system, rule))
        given = {row["n"]: row for row in next((rows for words, rows in rules.items() if words in rule), [])}
        count = len(user.split("【逐章安排】\n")[1].splitlines())
        answer = {"rows": [given.get(number, {"n": number}) for number in range(1, count + 1)]}
        validate(answer)
        return answer, []
    return completion


ADMITS = {"n": 2, "deed": "认下前后不一", "who": "林听", "seen": "周太后、顾延之", "price": ""}
TELLS = {"n": 3, "told": "当着百官说出那夜锁殿，皇帝烧哑", "who": "百官、顾延之、太后"}


def _questions(rules: dict[str, list[dict]], sheet=None, **more) -> list[dict]:
    return asyncio.run(rule_questions(PROJECT, sheet or SHEET, _look(rules), **more))


def test_what_somebody_could_break_is_picked_out_in_the_authors_words():
    rules = rules_to_keep(PROJECT)
    assert [(rule.text, rule.alone) for rule in rules] == [(ROD, False), (FOUR, True), (HERSELF, True)], "once each, and not what has been"
    assert rules_to_keep({"book_rules": "不要鬼神", "world_entries": [_entry(ROD, enabled=False)]}) == [] == rules_to_keep({})
    old = {"world_entries": [_entry("擅入禁地者废去修为，逐出山门。", source="")]}
    assert [rule.text for rule in rules_to_keep(old)] == ["擅入禁地者废去修为，逐出山门。"], "a book whose rules a model has written has rules too"


def test_a_deed_the_rules_punish_asks_who_could_have_done_it_and_why_he_did_not():
    asked: list = []
    question, = asyncio.run(rule_questions(PROJECT, SHEET, _look({"错诏": [ADMITS]}, asked)))
    assert [system for system, _rule in asked] == [BREAK_SYSTEM, TOLD_SYSTEM, TOLD_SYSTEM]
    assert question["code"] == question["within"] == "2.event" and question["quote"] == "认下前后不一"
    assert question["ask"].startswith("第2章林听“认下前后不一”，周太后、顾延之当场看见了。作者立的规矩是“传话说错一个字叫“错诏”，挨板子")
    told = ADMITS | {"price": "三人都不愿当场闹大"}
    assert _questions({"错诏": [told]}) == [], "why nobody touched her stands there"
    assert len(_questions({"错诏": [ADMITS | {"price": "顾延之念她年幼"}]})) == 1, "in no chapter, so nobody has said it"
    for quiet in ({"seen": "没有人"}, {"seen": ""}, {"deed": "当众传错了一句"}, {"deed": ""}):
        assert _questions({"错诏": [ADMITS | quiet]}) == [], quiet
    assert _questions({"错诏": [ADMITS]}, kept=frozenset({2})) == [], "it is written"


def test_a_reason_for_letting_her_off_may_be_too_light():
    """She owns up before the first minister that she has changed the emperor's word: 三人都不愿当场闹大 was taken for what it cost her."""
    spared = ADMITS | {"spared": "三人都不愿当场闹大"}
    question, = _questions({"错诏": [spared]})
    assert "放过林听的缘故只有“三人都不愿当场闹大”" in question["ask"] and "够重的，settled 照抄" in question["why"]
    assert _questions({"错诏": [spared | {"price": "认下前后不一"}]}) == [], "and it has cost her something"
    assert len(_questions({"错诏": [spared | {"spared": "顾延之念她年幼"}]})) == 1 and "能照这一条办的人是谁" in _questions({"错诏": [spared | {"spared": "顾延之念她年幼"}]})[0]["ask"]
    unanswered = {"n": 4, "deed": "收回玉佩", "who": "贺川", "seen": "顾延之"}
    assert [question["code"] for question in _questions({"错诏": [spared, unanswered]})] == ["4.event", "2.event"], "first what nobody has answered for"


def test_a_deed_is_called_by_the_name_the_author_has_for_it():
    """挪这一字就是错诏, the plan says of a word changed on purpose: twenty strokes for what the author has people die for."""
    sheet = [SHEET[0], _beat(2, "林听在帘边把“驳”改说成“留”，挪这一字就是错诏，太后看在眼里"), *SHEET[2:]]
    changed = {"n": 2, "deed": "把“驳”改说成“留”", "who": "林听", "seen": "周太后"}
    question, = _questions({"错诏": [changed]}, sheet)
    assert "这一章把它叫“错诏”，照作者的话，它到底算“错诏”还是“矫诏”？" in question["ask"]
    assert "到底算" not in _questions({"错诏": [ADMITS]})[0]["ask"], "nobody has called it anything"


def test_one_thing_that_comes_out_is_asked_about_once():
    """What the old servant told the court was asked about for the four who know it, and for who the girl really is."""
    other = TELLS | {"told": "那夜锁殿，皇帝烧哑，他瞒了半年"}
    question, = _questions({"真的哑了": [TELLS], "她是谁": [other | {"who": "顾延之"}, {"n": 1, "told": "请穆珩重比", "who": "贺川"}]})
    assert "作者写的是“知道他真的哑了的只有四个人" in question["ask"]
    both = _questions({"真的哑了": [TELLS], "她是谁": [{"n": 4, "told": "收回玉佩", "who": "贺川、顾延之"}]})
    assert [question["code"] for question in both] == ["3.event", "4.event"], "two things are two questions"


def test_what_only_four_know_is_not_told_to_everybody():
    question, = _questions({"真的哑了": [TELLS]})
    assert question["code"] == "3.event" and "百官、顾延之都听见了、看见了" in question["ask"] and "太后都" not in question["ask"]
    assert _questions({"真的哑了": [TELLS | {"who": "太后、冯安"}]}) == [] == _questions({"真的哑了": [TELLS | {"who": ""}]}), "they know"


def test_one_may_learn_who_she_is_and_not_two():
    one, other = {"n": 1, "told": "请穆珩重比", "who": "皇帝"}, {"n": 4, "told": "收回玉佩", "who": "贺川、穆珩"}
    assert _questions({"她是谁": [one]}) == []
    question, = _questions({"她是谁": [one, other]})
    assert question["code"] == "4.event" and "，贺川都听见了" in question["ask"], "he who has known it since the first chapter does not learn it again"


def test_nobody_looks_where_nobody_answers_and_a_few_questions_are_enough():
    async def silent(*_args, **_options):
        raise ValueError("nobody answers")

    assert asyncio.run(rule_questions(PROJECT, SHEET, silent)) == [] == asyncio.run(rule_questions(PROJECT, [], silent))
    local = {**PROJECT, "settings": {**CLOUD, "base_url": "http://127.0.0.1:11434/v1"}}
    assert asyncio.run(rule_questions(local, SHEET, _look({"错诏": [ADMITS]}))) == []
    many = {**PROJECT, "world_entries": [_entry(f"{name}的人按律流放。") for name in ("偷盐", "渡河", "卖马", "烧山", "开矿")]}
    every = {name: [ADMITS] for name in ("偷盐", "渡河", "卖马", "烧山", "开矿")}
    assert len(asyncio.run(rule_questions(many, SHEET, _look(every)))) == MOST_BREAKS


def test_it_is_put_to_the_author_and_stands_in_that_chapter_afterwards():
    first = _questions({"错诏": [ADMITS]})
    asked, better = [], "林听当众把“留”改回“驳”，认下前后不一；顾延之要按错诏拿人，太后怕帘边换人，叫记二十板，孝期满了再打"
    turns = [
        {"questions": []},
        {"answers": [{"number": 1, "settled": "", "answer": "太后按下来，记着。", "edits": [{"code": "2.event", "quote": SHEET[1]["event"], "rewrite": better}]}]},
        {"questions": []},
    ]

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return (turns.pop(0) if turns else {"questions": []}), []

    reading = Reading(what="第 1 卷的节拍表", rows=lambda rows: beat_rows(rows, {}), faults=lambda _rows: 0)
    items, notes = asyncio.run(question_chapters(PROJECT, [dict(item) for item in SHEET], reading, completion, first))
    assert items[1]["event"] == better and "作者立的规矩是" in asked[1] and any("写进第 1 卷的节拍表 1 处" in note for note in notes)
    assert sum("【听众的追问】" in text and "作者立的规矩是" in text.split("【听众的追问】")[1] for text in asked) == 1, "asked once"


def test_what_saves_everybody_has_been_seen_before():
    sheet = [_beat(1, "冯安讲代传规矩"), _beat(2, "皇帝比祭文", climax=True), _beat(3, "顾延之翻出《大朔礼典·守孝仪注》一条，宗室无话")]
    question = out_of_nowhere(sheet, 2, [])
    assert question["code"] == "3.event" and "within" not in question and "翻出“《大朔礼典·守孝仪注》”" in question["ask"], "it is planted in a chapter before"
    assert out_of_nowhere(sheet, 0, []) is None and out_of_nowhere(sheet[:2], 2, []) is None
    assert out_of_nowhere(sheet, 2, ["礼官晒书，守孝仪注缺了封皮"]) is None and out_of_nowhere(sheet, 2, [], "太庙里供着一部《大朔礼典》。") is None
    letter = [_beat(1, "太后收着先帝手谕不肯给人看"), _beat(2, "太后取出先帝手谕，百官跪下")]
    assert out_of_nowhere(letter, 2, []) is None and out_of_nowhere(letter[1:], 2, [])["code"] == "2.event"


def test_tomorrow_is_no_day_that_is_still_today():
    routes = [
        {"number": 1, "story_date": "永宁六年腊月二十", "title": "接档", "goal": "接下旧档", "ending_hook": "他回身说，明日辰时带着这箱档去对档"},
        {"number": 2, "story_date": "永宁六年腊月二十", "title": "对档", "goal": "到旧档房对档", "ending_hook": "明白了是谁改的"},
    ]

    def doubts(day: str) -> list[str]:
        rows = [routes[0], {**routes[1], "story_date": day}]
        return [line for line in program_doubts(route_rows(rows), {item["number"]: item["story_date"] for item in rows}, [], set()) if "同一天" in line]

    found, = doubts("永宁六年腊月二十")
    assert found.startswith("[1.ending_hook] 说的是“明日辰时”，第2章写的还是永宁六年腊月二十") and doubts("永宁六年腊月廿一") == [] == doubts("")


def test_the_two_questions_name_nobody_from_a_book():
    for prompt in (BREAK_SYSTEM, TOLD_SYSTEM):
        assert not any(word in prompt for word in ("皇帝", "哑", "诏", "手语", "潮", "太后", "祭")) and "不替它想理由" in BREAK_SYSTEM


OFFICE = "皇帝守孝期间临朝，传话女官立于帘边，听皇帝手势后向殿上诸臣出声转述，不得改字。"
CURTAIN = "皇帝守孝期间临朝，传话女官立于帘边代说。殿上只闻女官之声，都当是守孝的旧礼。"
SHOWN = {"n": 2, "told": "听皇帝手势后向殿上诸臣出声转述", "who": "殿上诸臣"}


def _reader(rows: list[dict]):
    async def completion(_settings, messages, *, validate, **_options):
        assert messages[0]["content"] == SHOWN_SYSTEM and FOUR in messages[1]["content"]
        count = len(messages[1]["content"].split("【补的设定】\n")[1].splitlines())
        validate(answer := {"rows": [next((row for row in rows if row["n"] == number), {"n": number}) for number in range(1, count + 1)]})
        return answer, []
    return completion


def test_what_only_four_know_is_no_office_of_the_court():
    def told(*rows: dict, own: tuple[dict, ...] = (_entry(ROD), _entry(FOUR, "历史"))) -> list[str]:
        return asyncio.run(told_to_all({"settings": CLOUD}, list(own), [{"content": CURTAIN}, {"content": OFFICE}], _reader(list(rows))))

    assert len(told(SHOWN)) == 1 and "殿上诸臣" in told(SHOWN)[0] and FOUR[:20] in told(SHOWN)[0]
    assert told() == []
    assert told({**SHOWN, "who": "太后、冯安"}) == []  # they are among the four
    assert told({**SHOWN, "told": "殿上诸臣都看见皇帝比手势"}) == []  # nobody wrote that
    assert told(SHOWN, own=(_entry(ROD),)) == []  # nothing in this book is known to a few


def test_an_entry_that_gives_it_away_is_written_once_more():
    asked: list[list[dict]] = []

    async def completion(settings, messages, *, validate=None, **options):
        if messages[0]["content"] == SHOWN_SYSTEM:
            return await _reader([{**SHOWN, "n": 1}])(settings, messages, validate=validate, **options)
        asked.append(messages)
        entry = {"title": "帘边传话", "category": "制度", "keys": ["帘边", "传话"], "content": OFFICE if len(asked) == 1 else CURTAIN, "canon": "hard"}
        validate(answer := {"world_entries": [entry]})
        return answer, []

    facts = {"units": [{"id": 1, "text": ROD}, {"id": 2, "text": FOUR}], "rules": [
        {"title": "错诏矫诏", "category": "制度", "keys": ["错诏"], "ids": [1]}, {"title": "谁知道", "category": "历史", "keys": ["哑"], "ids": [2]},
    ]}
    steps = create_opening_steps(completion)
    made, notes = asyncio.run(steps.seed_world({"settings": CLOUD}, {"seed": ROD + FOUR}, {"title": "替声"}, [{"name": "冯安"}], facts))
    assert f"【其中只有这几个人知道的】\n- {FOUR}" in asked[0][1]["content"] and ROD in asked[0][1]["content"]
    assert len(asked) == 2 and "听皇帝手势后向殿上诸臣出声转述" in asked[1][-1]["content"]
    assert made["world_entries"][-1]["content"] == CURTAIN and any("已经重写" in note for note in notes)
