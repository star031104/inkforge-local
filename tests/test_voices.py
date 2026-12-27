"""Cards written one by one gave everybody the same curt voice; read together, each gets one of his own."""
from __future__ import annotations

import asyncio
from copy import deepcopy

from app.planning import prompts
from app.planning.voices import CURT, SHAPES, curt_ones, free_voices, set_voices, spoken
from app.writing import dialogue_rehearsal

CAST = [
    {"name": "孟川", "aliases": ["宋九"], "role": "书手", "personality": "先核数再开口", "voice": "话短，爱用数目和时辰。", "active": True},
    {"name": "崔守拙", "role": "守台人", "personality": "问三句答一句", "voice": "短句，常以“嗯”起头。", "active": True},
    {"name": "豆子", "role": "挂灯的孩子", "personality": "话多，见人先笑", "voice": "短句，孩子气。", "active": True},
    {"name": "裴让之", "role": "巡使", "personality": "客气，先问日子和天气", "voice": "句子短，爱用“劳烦”。", "active": True},
]
ANSWERS = {
    "孟川": ("算账", "先报数目再说事，一件一件往下排，问到自己头上就改口去核数。管人叫全名，开口常是“两件事”。",
           "两件事，头一件今日的数还没核，第二件你要的那一页不在我手里。", "你先说清是哪一天，隔着六日的两笔账，我不能混着答。", "三样东西，灯油一罐，香两支，酉时以前送到台下。"),
    "崔守拙": (CURT, "话短，一个字能答的不说两个，要紧的事只说半句，剩下的叫人自己看。管孩子叫小子，别人一概不叫。",
             "不成。", "风大了。", "去，把槌拿来。"),
    "豆子": ("话密", "一句赶一句，说到一半想起别的事就先说别的，绕一圈再回来，末了总要添一句“你可别告诉他”。",
           "这个我可不敢，上回我替阿六拿了一根绳，崔爷爷三天没跟我说话，后来绳还回去了，绳头还叫老鼠咬过，反正不成的。",
           "你问这个呀，哎你看那只船，帆上补了三块，昨日还是两块呢，准是又叫风撕了，你刚才说什么来着，我都忘了。",
           "九哥你快去把灯摘下来，我腿疼上不去，那只灯的钩子是歪的，要先往左边拧一下，不然要掉，上回就掉过一回。"),
    "裴让之": ("客气", "先问日子和天气，再把要办的事说成劳人大驾，不答应也不说不行，只说改日再请教。管谁都叫先生。",
            "今日这风倒是凉快。先生这件事我记下了，只是眼下箱子封了，改日再请教。", "说来惭愧，来的路上光顾着看海了。先生这茶是哪里的？", "天色不早，本不该再劳动先生，那几册簿子若是顺手，请先抬到车上。"),
}


def _answer(**changes: tuple) -> dict:
    given = {**ANSWERS, **changes}
    return {"people": [
        {"name": name, "shape": shape, "voice": voice, "refuse": refuse, "dodge": dodge, "order": order}
        for name, (shape, voice, refuse, dodge, order) in given.items()
    ]}


def _project(**extra) -> dict:
    return {"settings": {}, "production_spec": "崔守拙话很短。", "characters": deepcopy(CAST), "chapters": [], **extra}


def _run(project: dict, free: list[str], *answers: dict | Exception):
    asked, refused = [], []

    async def completion(_settings, messages, *, validate, **options):
        asked.append((messages, options))
        fault: Exception = AssertionError("no answer left")
        for answer in answers:
            if isinstance(answer, Exception):
                raise answer
            try:
                validate(answer)
                return answer, []
            except ValueError as exc:
                refused.append(str(exc))
                fault = exc
        raise fault

    cards, notes = asyncio.run(set_voices(project, free, completion))
    return {card["name"]: card for card in cards}, notes, asked, refused


EVERYBODY = [card["name"] for card in CAST]


def test_everybody_gets_a_way_of_talking_nobody_else_has():
    cards, notes, asked, refused = _run(_project(), EVERYBODY, _answer())
    assert not refused and [cards[name]["voice_shape"] for name in EVERYBODY] == ["算账", CURT, "话密", "客气"]
    assert cards["豆子"]["voice"] == ANSWERS["豆子"][1] and cards["豆子"]["dialogue_examples"][0] == f"“{ANSWERS['豆子'][2]}”"
    assert cards["豆子"]["personality"] == "话多，见人先笑" and "豆子 话密" in notes[0]
    messages, options = asked[0]
    assert "崔守拙话很短。" in messages[1]["content"] and "卡上原来写的说话方式：短句，孩子气。" in messages[1]["content"]
    assert "书里已经说过的话：" not in messages[1]["content"] and options["think"]
    assert all(f"- {name}：{shape.way}" in messages[0]["content"] for name, shape in SHAPES.items())


def test_a_voice_that_fits_everybody_or_does_not_sound_like_itself_goes_back():
    """短句，直来直去 was on nine cards of ten."""
    same = ("客气", *ANSWERS["豆子"][1:])
    curt = (ANSWERS["裴让之"][0], "句子短，先问日子天气再问事，爱用劳烦、请教，把疑处说成请教别人。", *ANSWERS["裴让之"][2:])
    unlike = ("话密", ANSWERS["豆子"][1], "不成。", "你看那船。", "九哥快去。")
    cards, _notes, _asked, refused = _run(_project(), EVERYBODY, _answer(豆子=same), _answer(裴让之=curt, 豆子=unlike), _answer())
    assert "豆子和裴让之都挑了“客气”" in refused[0]
    assert "裴让之的 voice 里“句子短”谁都用得上" in refused[1] and "豆子挑的是“话密”，三句话不像：三句平均要有 36 个字以上" in refused[1]
    assert cards["裴让之"]["voice"] == ANSWERS["裴让之"][1]


def test_what_is_right_is_kept_and_a_call_that_fails_changes_nothing():
    wrong = _answer(豆子=("话密", ANSWERS["豆子"][1], "不成。", "", "去。"))
    cards, notes, *_ = _run(_project(), EVERYBODY, wrong, wrong)
    assert cards["裴让之"]["voice_shape"] == "客气" and cards["豆子"] == CAST[2] and "豆子" not in notes[0]
    cards, notes, *_ = _run(_project(), EVERYBODY, asyncio.TimeoutError())
    assert list(cards.values()) == CAST and "照卡上的写" in notes[0]
    cards, notes, asked, _ = _run(_project(), EVERYBODY[:2], _answer())
    assert list(cards.values()) == CAST and not notes and not asked, "two people are told apart by who answers whom"


def test_a_line_of_the_author_stays_and_the_others_make_room_for_it():
    project = _project()
    project["characters"][3]["voice"] = "话里总带一个“请”字。"
    seeds = deepcopy(CAST)
    assert free_voices(project, seeds) == EVERYBODY[:3], "somebody has written another line on his card since"
    newcomer = {"name": "周三", "role": "书手", "voice": "短句，应声多。", "source": "auto", "active": True}
    brought = {"name": "老周", "role": "盐户", "voice": "短句。", "active": True}
    project["characters"] += [newcomer, brought]
    assert free_voices(project, seeds) == [*EVERYBODY[:3], "周三"] and free_voices(project, None) == [] == free_voices(project, [])
    _cards, _notes, asked, _refused = _run(project, EVERYBODY[:3], _answer())
    assert "已经定了，别的人让开】\n- 裴让之：话里总带一个“请”字。\n- 周三：短句，应声多。" in asked[0][0][1]["content"]
    different = [{**card, "voice": voice} for card, voice in zip(deepcopy(CAST), ("一条一条数着说。", "短句。", "说着说着就岔开。", "先问天气。"))]
    assert curt_ones(different) == ["崔守拙"] and free_voices(_project(characters=different), different) == [], "these can be told apart"


def test_in_a_book_under_way_the_new_voice_grows_out_of_the_old_one():
    told = "豆子把灯绳攥紧。“我数了，四十一级。”他说。\n“孟川哥。”豆子叫了一声孟川。\n“嗯。”崔守拙说。\n豆子蹲下：“今日换了灯芯，亮些。”"
    project = _project(chapters=[{"content": told}, {"content": ""}])
    assert spoken(project, CAST[2], ["孟川", "宋九", "崔守拙", "裴让之"]) == ["我数了，四十一级。", "今日换了灯芯，亮些。"]
    _cards, _notes, asked, _refused = _run(project, EVERYBODY, _answer())
    assert "脾气：话多，见人先笑\n  卡上原来写的说话方式：短句，孩子气。\n  书里已经说过的话：我数了，四十一级。／今日换了灯芯，亮些。" in asked[0][0][1]["content"]


def test_the_rehearsal_hears_how_somebody_sounds():
    cards, *_ = _run(_project(), EVERYBODY, _answer())
    project = _project(characters=list(cards.values()), chapters=[{"id": "c1", "content": "", "plan": {"goal": "孟川要崔守拙放他上台"}, "route": {}}])
    heard = []

    async def completion(_settings, messages, **_options):
        heard.append(messages[1]["content"])
        return {"intent": "拦住他", "lines": ["不成。"], "actions": []}, []

    asyncio.run(dialogue_rehearsal.rehearse_dialogue(project, 0, {}, completion))
    assert any("【你是】崔守拙" in text and "【声纹样本】\n- “不成。”\n- “风大了。”" in text for text in heard)


def test_the_prompt_names_no_book_and_every_way_of_talking_can_be_checked():
    text = prompts.DIRECTOR_VOICES_PROMPT + "".join(shape.way + shape.wants for shape in SHAPES.values())
    assert not [word for word in ("潮", "塘", "书手", "盐户", "宋九", "鼓", "绳结", "知府") if word in text]
    assert all(not shape.fits(["", "", ""]) or name == CURT for name, shape in SHAPES.items())
