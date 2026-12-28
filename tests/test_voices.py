"""Cards written one by one gave everybody the same curt voice; read together, each gets one of his own."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.planning import prompts
from app.planning.voices import CURT, LIKENS, MUTE, SHAPES, WEARING, curt_ones, free_voices, offered, set_voices
from app.story.authority_text import character_card
from app.writing import dialogue_rehearsal

CAST = [
    {"name": "孟川", "aliases": ["宋九"], "role": "书手", "personality": "先核数再开口", "voice": "话短，爱用数目和时辰。", "active": True},
    {"name": "崔守拙", "role": "守台人", "personality": "问三句答一句", "voice": "短句，常以“嗯”起头。", "active": True},
    {"name": "豆子", "role": "挂灯的孩子", "personality": "话多，见人先笑", "voice": "短句，孩子气。", "active": True},
    {"name": "裴让之", "role": "巡使", "personality": "客气，先问日子和天气", "voice": "句子短，爱用“劳烦”。", "active": True},
]
ANSWERS = {
    "孟川": ("算账", "先报数目再说事，一件一件往下排，问到自己头上就改口去核数；逼急了反而慢下来，一个数一个数地顶回去。",
           "三样东西我只借得出一样，伞骨断了一根，你拿去也撑不开。", "两件事，先把门轴卸下来，再去寻半罐油。", "一样一样来，你问了四句，我先答头一句。"),
    "崔守拙": (CURT, "话短，一个字能答的不说两个，要紧的事只说半句，剩下的叫人自己看；逼急了就不出声，起身去做活。",
             "不成。", "去，把门闩上。", "随你。"),
    "豆子": ("话密", "一句赶一句，说到一半想起别的事就先说别的，绕一圈再回来；怕的事躲着讲；逼急了越说越快，自己把底漏出来。",
           "这个我可不敢，上回借出去一把伞，回来伞面少了一块，补伞的说要三天，三天里头天天下雨，反正不成的。",
           "你快去把饭端来，锅边上那碗是凉的别拿错了，要底下那碗，端的时候垫块布，不然烫手，上回就烫过一回。",
           "我没有拿，我就看了一眼，那一眼也不算看，是它自己掉下来的，掉下来我才捡的，捡了我就放回去了，真的放回去了。"),
    "裴让之": ("客气", "先问日子和天气，再把要办的事说成劳人大驾，不答应也不说不行，只推改日；逼急了更客气，句子也更长。",
            "今日这风倒是凉快。伞是有一把，只是前日许给了隔壁，改日再替你留意。", "说来惭愧，这扇门响了半夜，若是顺手，劳你先看一看门轴。", "你说得在理，是我想得不周全，只是今日实在晚了，明日一早再请教。"),
}


def _answer(**changes: tuple) -> dict:
    given = {**ANSWERS, **changes}
    return {"people": [
        {"name": name, "shape": shape, "voice": voice, "refuse": refuse, "order": order, "pressed": pressed}
        for name, (shape, voice, refuse, order, pressed) in given.items()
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
    assert "（“惜字”“讲理”“话密”）" in messages[0]["content"] and options["think"]
    assert all(f"- {name}：{shape.way}" in messages[0]["content"] for name, shape in SHAPES.items())


def test_a_voice_that_fits_everybody_or_does_not_sound_like_itself_goes_back():
    """短句，直来直去 was on nine cards of ten."""
    same = ("客气", *ANSWERS["豆子"][1:])
    curt = (ANSWERS["裴让之"][0], "句子短，先问日子天气再问事，把疑处说成请教别人，逼急了更客气。", *ANSWERS["裴让之"][2:])
    unlike = ("话密", ANSWERS["豆子"][1], "不成。", "你看那船。", "快去。")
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


@pytest.mark.parametrize("voice, why", [
    ("先报日子再报数，每回都用“记上了”收尾，不绕弯，逼急了只把期限再说一遍。", "记上了"),
    ("先报日子再报数，口头话是记上了，不绕弯，逼急了只把期限再说一遍。", "口头话"),
    ("先报日子再报数，管孩子叫小子，不绕弯，逼急了只把期限再说一遍。", "管孩子叫"),
])
def test_a_card_says_how_somebody_talks_and_not_with_which_words(voice, why):
    """今日初几 opened every scene the inspector had, once it stood on his card."""
    wrong = _answer(裴让之=("客气", voice, *ANSWERS["裴让之"][2:]))
    _cards, _notes, _asked, refused = _run(_project(), EVERYBODY, wrong, _answer())
    assert f"裴让之的 voice 里写了固定的话或者称呼（{why}）" in refused[0]


@pytest.mark.parametrize("line, why", [
    ("今日这风倒是凉快。那四十贯的事，改日再请教罢，眼下实在不得空。", "四十"),
    ("今日这风倒是凉快。宋九那里我去说，改日再请教罢，眼下实在不得空。", "宋九"),
    ("今日这风倒是凉快。夜里挂在台上的灯，改日再请教罢，眼下实在不得空。", "夜里挂在台"),
])
def test_a_sample_is_about_nothing_that_happens_in_the_book(line, why):
    """六十二户少一千八百六十文 was meant to show how she talks, and would have been believed."""
    shape, voice, _refuse, *others = ANSWERS["裴让之"]
    project = _project(production_spec="崔守拙话很短。宋九欠赌坊四十贯。豆子把灯在夜里挂在台上。")
    _cards, _notes, _asked, refused = _run(project, EVERYBODY, _answer(裴让之=(shape, voice, line, *others)), _answer())
    assert refused == [f"裴让之的三句话里有书里的“{why}”，换成跟这本书不相干的小事"]


def test_the_lead_does_not_wear_the_reader_out_unless_the_author_says_so():
    lines = [line * 2 for line in ANSWERS["豆子"][2:]]
    long = _answer(孟川=("讲理", ANSWERS["孟川"][1], *lines))
    _cards, _notes, _asked, refused = _run(_project(), EVERYBODY, long, _answer())
    assert "孟川是主角，读者要听他说一整本书，不用“讲理”，换一种" in refused[0] and "讲理" in WEARING
    cards, _notes, _asked, refused = _run(_project(production_spec="孟川说话一板一眼，总要把道理讲完。"), EVERYBODY, long)
    assert not refused and cards["孟川"]["voice_shape"] == "讲理"


def test_what_he_calls_the_others_stands_on_the_card_once():
    """The child who had said 崔爷爷 said 崔叔 as soon as no name was left in his samples."""
    answer = _answer()
    called = [("崔守拙", "“崔爷爷”"), ("宋九", "九哥"), ("豆子", "我"), ("老天爷", "天爷"), ("裴让之", "")]
    answer["people"][2]["calls"] = [{"who": who, "as": word} for who, word in called]
    cards, _notes, asked, refused = _run(_project(), EVERYBODY, answer)
    assert not refused and cards["豆子"]["voice"] == f"{ANSWERS['豆子'][1]}当面叫崔守拙“崔爷爷”，叫宋九“九哥”。"
    assert cards["裴让之"]["voice"] == ANSWERS["裴让之"][1], "nobody is made to call anybody anything"
    assert '"calls":[{"who":"","as":""}]' in asked[0][0][0]["content"]
    assert "叫宋九“九哥”" in character_card(cards["豆子"])


def test_a_man_who_keeps_the_rest_to_himself_does_not_stammer():
    shy = ("留半句", ANSWERS["孟川"][1], "伞……伞不能借，我要用。", "把院门关上，关严实……回来告我一声。", "你……你别催，我方才说了。")
    sound = ("留半句", ANSWERS["孟川"][1], "伞我自己要用，再说那根伞骨……你去问问东头。", "把院门关上，外头那个……算了，先去关门。", "你别催，这话我方才说过。")
    cards, _notes, _asked, refused = _run(_project(), EVERYBODY, _answer(孟川=shy), _answer(孟川=sound))
    assert "孟川挑的是“留半句”，三句话不像：至少两句停在半截" in refused[0] and cards["孟川"]["voice_shape"] == "留半句"


def test_the_rehearsal_hears_how_somebody_sounds():
    cards, *_ = _run(_project(), EVERYBODY, _answer())
    project = _project(characters=list(cards.values()), chapters=[{"id": "c1", "content": "", "plan": {"goal": "孟川要崔守拙放他上台"}, "route": {}}])
    heard = []

    async def completion(_settings, messages, **_options):
        heard.append(messages[1]["content"])
        return {"intent": "拦住他", "lines": ["不成。"], "actions": []}, []

    asyncio.run(dialogue_rehearsal.rehearse_dialogue(project, 0, {}, completion))
    assert any("【你是】崔守拙" in text and "【声纹样本】\n- “不成。”\n- “去，把门闩上。”" in text for text in heard)


def test_the_prompt_names_no_book_and_every_way_of_talking_can_be_checked():
    text = prompts.DIRECTOR_VOICES_PROMPT + "".join(shape.way + shape.wants for shape in SHAPES.values())
    assert not [word for word in ("潮", "塘", "书手", "盐户", "宋九", "鼓", "绳结", "知府") if word in text]
    assert all(not shape.fits(["", "", ""]) or name == CURT for name, shape in SHAPES.items())


@pytest.mark.parametrize(("wish", "likens"), [
    ("文风干净，少用比喻。对话要能分出是谁在说。", False), ("不要堆砌比喻和排比", False), ("避免华丽的修辞", False), ("比喻尽量少", False),
    ("比喻要贴着人物的营生来", True), ("文风朴素、具体", True), ("", True),
])
def test_nobody_talks_in_likenesses_in_a_book_that_is_to_have_few(wish, likens):
    """The lead of a book with 少用比喻 among its rules was to talk 打比方, and her card said 避用比喻 two lines above."""
    assert (LIKENS in offered(wish)) is likens and len(offered(wish)) == len(SHAPES) - (not likens)
    project = _project(book_rules=f"主角对外一直叫宋九\n{wish}")
    _cards, _notes, asked, _refused = _run(project, EVERYBODY, _answer())
    system, user = (message["content"] for message in asked[0][0])
    assert (f"- {LIKENS}：" in system) is likens and (f"【作者对文字的要求】\n{wish}" in user) is bool(wish) and "主角对外一直叫宋九" not in user
    chosen = _answer(裴让之=(LIKENS, *ANSWERS["裴让之"][1:]))
    _cards, _notes, _asked, refused = _run(project, EVERYBODY, chosen, _answer())
    assert bool(refused) is not likens and (likens or "裴让之的 shape 要从说话样子里照抄一个名称" in refused[0])


def test_who_has_no_voice_is_not_given_one():
    """An emperor who had lost his voice, the whole point of the book, was to 开口先顶回对方一句."""
    lines = ("你当这是什么地方，也敢来求我？", "还站着做什么，门修了没有？", "问完了没有，手都比酸了，你看懂了几个？")
    aloud = ("顶嘴", "平常开口先顶回对方一句，再反问，话硬，不把缘由说全；逼急了把两只手背到身后，谁也别想知道他要说什么。", *lines)
    silent = ("顶嘴", "两只手比得快，先把对方的意思挡回去，再反过来问，不开口也看得出在发火；逼急了把手背到身后，谁也别想知道他要说什么。", *lines)
    first, second = _answer(裴让之=aloud), _answer(裴让之=silent)
    for answer in (first, second):
        answer["people"][3] |= {"mute": True, "calls": [{"who": "宋九", "as": "九哥"}]}
    cards, _notes, _asked, refused = _run(_project(), EVERYBODY, first, second)
    assert "裴让之说不出话，voice 里却写了“开口”" in refused[0] and len(refused) == 1
    card = cards["裴让之"]
    assert card["voice"].startswith(MUTE) and "当面叫" not in card["voice"] and all(line.startswith("（比划、写字的意思，不是他说出口的）") for line in card["dialogue_examples"])
    assert not cards["豆子"]["voice"].startswith(MUTE) and "说不出话" in character_card(card)
