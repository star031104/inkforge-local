"""Whoever stands in the way comes back twice before he gives way, and what it costs him is lost on the spot."""
from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from app.director.prose import scene_instruction
from app.planning.service import build_planning_handlers
from app.planning.plan_review import improve_plan, review_plan
from app.planning.price import LEDGER, main_note, only_written_down
from app.planning.reader_tasks import scene_lengths
from app.planning.scenes import normalize_scenes
from app.planning.standoff import (
    BY_ANOTHER, COURSES, HEARD_SYSTEM, IN_PUBLIC, IN_PUBLIC_COURSE, KNOWN_SYSTEM, KNOWS, NEW_TO_HIM, QUIET, STANDOFF_SYSTEM, TELLS, TURNED_IN_PUBLIC, WHO_DECIDES, argued_in, contested, course_for, own_moves,
    _his_alone, _not_yet, _sent_by, _without_cause, rounds_note, settle_rounds, turned_by,
)
from app.storage.schema.project import ensure_project_defaults
from app.story.cast import card_names
from app.story.chapter_contract import render_contract
from app.writing.dialogue_rehearsal import rehearse_dialogue
from app.writing.requests import ChapterActionRequest


def _scene(place: str, size: str, cost: str = "", **extra) -> dict:
    return {
        "when": "巳时", "place": place, "want": "把半块旧牌留在自己手里", "obstacle": "韩敬斋带两名塘丁来收牌", "choice": f"在{place}攥住牌不放",
        "outcome": f"韩敬斋在{place}改口先寄他处", "by": "", "starts": "韩敬斋", "cost": cost, "size": size, "tells": "", **extra,
    }


SCENES = [_scene("值房", "重头戏", "铺盖翻散，藏牌的事当众说破"), _scene("案前", "普通", "出屋一步跟一步"), _scene("后檐", "过场", "塘丁把他出屋记在纸上")]
MOVES = [
    {"who": "韩敬斋", "does": "要他把牌交出来，说牌账三年没有销", "with": "塘务厅管着牌账"},
    {"who": "孟川", "does": "把牌塞进衣里，用左手压住，说不知道有牌账", "with": "左手还能使力"},
    {"who": "韩敬斋", "does": "不听他的，叫塘丁把铺盖抖开一样一样翻", "with": "两名塘丁"},
    {"who": "裴让之", "does": "翻开登记簿，指出这块牌已经在复核的册子里", "with": "登记簿"},
    {"who": "韩敬斋", "does": "说写了待核不等于收存，问邬书手丢了东西算在谁头上", "with": "邬书手怕担干系"},
    {"who": "孟川", "does": "认下夹层里藏过东西，牌还攥着不放", "with": "铺盖已经翻散"},
]
UNSAID = [{"kind": "心里的数", "who": "孟川", "before": "韩敬斋", "what": "他夜里在后檐量过潮，量到的是丑时七刻"}]
SETTLED = {"scene": 1, "course": "亮得晚", "blocks": "韩敬斋", "unsaid": UNSAID, "moves": MOVES, "undone": "这块牌已经在复核的册子里", "yields": "门外看的人越来越多，他不愿在祭典以前闹到知府跟前去"}
FREE = {"blocks": "没有人", "unsaid": [], "moves": [], "yields": ""}


def _plan(scenes: list[dict] = SCENES, **extra) -> dict:
    return {"goal": "保住半块牌", "key_choice": "在值房攥住牌不放", "turning_point": "韩敬斋改口", "scenes": normalize_scenes(scenes), **extra}


def _project(*earlier: dict, plan: dict | None = None) -> dict:
    return ensure_project_defaults({
        "title": "旧牌", "premise": "书手孟川藏着半块旧牌，牌账三年没有销，知府要在祭典以前核清。他夜里量过潮，是丑时七刻。", "settings": {"target_words": 3000},
        "characters": [{"name": "孟川", "importance": "main"}, {"name": "韩敬斋"}, {"name": "裴让之"}, {"name": "邬书手"}],
        "chapters": [*earlier, {"id": "now", "title": "收牌", "content": "", "plan": plan or {}}],
    })


def _answering(*answers: dict, told: tuple[int, ...] = (), known: tuple[dict, ...] = ()):
    """A model that gives these answers one after the other, and is asked again when one does not hold.

    Whoever listens in ``told`` could tell from the first exchange, and nothing from a later one; what he has
    ``known`` before is asked for only where he has seen or heard anything.
    """
    asked, left = [], list(answers)

    async def completion(_settings, messages, *, validate=None, **options):
        if messages[0]["content"] == KNOWN_SYSTEM:
            asked.append({"messages": messages, "known": True, **options})
            validate(answer := {"items": list(known)})
            return answer, []
        if messages[0]["content"] == HEARD_SYSTEM:
            tells = () if any(call.get("pairs") for call in asked) else told
            pairs = messages[1]["content"].count("在场的：")
            asked.append({"messages": messages, "pairs": pairs, **options})
            answer = {"pairs": [{"n": number, "hears": "", "verdict": TELLS if number in tells else QUIET} for number in range(1, pairs + 1)]}
            validate(answer)
            return answer, []
        while left:
            asked.append({"messages": messages, **options})
            try:
                validate(answer := left.pop(0))
                return answer, []
            except ValueError as exc:
                asked[-1]["fault"] = str(exc)
        raise ValueError(asked[-1]["fault"])

    return completion, asked


def _settle(plan: dict, *answers: dict, told: tuple[int, ...] = ()) -> tuple[dict, list[dict]]:
    completion, asked = _answering(*answers, told=told)
    project = _project(plan=plan)
    return asyncio.run(settle_rounds(project, 0, plan, completion)), asked


def _with(place: int, **change) -> dict:
    """The exchange with one of its moves another one."""
    return {"moves": [move | change if number == place else move for number, move in enumerate(MOVES, start=1)]}


def test_nobody_tears_a_paper_over_a_question():
    """The clerk asks what right he has, and he tears off the blank corner: what for?"""
    def after(does: str, then: str = "撕下空白的一角，把残签交给巡使", who: str = "孟川") -> list[str]:
        return _without_cause([{"who": "书吏", "does": does, "with": ""}, {"who": who, "does": then, "with": ""}], "书吏")

    [fault] = after("问他一个书手凭什么翻牌账")
    assert fault.startswith("第 2 手里的“撕”没有来由，第 1 手书吏只是说话")
    assert after("一把攥住签角往回夺") == [] and after("伸手把签往柜里抽") == []
    assert after("问他凭什么", "把签递给巡使") == [] and after("问他凭什么", "当场把签撕了", "书吏") == [], "whoever stands in the way may begin it"


def test_whoever_has_the_say_stands_in_the_way_and_not_his_clerk():
    """知府命先录判词的吩咐 was all the clerk went by, and the judge, who was to say 功不抵罪, had not a word."""
    scene = normalize_scenes([_scene("堂上", "重头戏", "牌归了官", want="韩敬斋要先收牌，孟川要留牌", obstacle="邬书手拦着不给看牌账")])[0]
    sent = {"blocks": "邬书手", "moves": [{"who": "邬书手", "does": "说先收牌，别的往后放", "with": "牌账、韩敬斋先收牌的吩咐"}, MOVES[1]]}
    assert _sent_by(sent, scene) == "韩敬斋"
    assert _sent_by(sent, scene | {"want": "孟川要留牌", "obstacle": "邬书手照韩敬斋的吩咐拦着不给看牌账", "outcome": "牌先寄他处"}) == "", "he is not there, only his word is"
    assert _sent_by(sent | {"blocks": "韩敬斋"}, scene) == "" and _sent_by(sent | {"moves": [sent["moves"][0] | {"with": "牌账"}]}, scene) == ""
    clerk = [move | {"who": "邬书手", "with": "韩敬斋先收牌的吩咐"} if move["who"] == "韩敬斋" else move for move in MOVES]
    plan = _plan([SCENES[0] | {"obstacle": "邬书手拦着不给看牌账", "want": "韩敬斋要先收牌，孟川要留牌"}, *SCENES[1:]], turning_point="")
    settled, asked = _settle(plan, {"scenes": [SETTLED | {"blocks": "邬书手", "moves": clerk}]}, {"scenes": [SETTLED]})
    assert "韩敬斋就在场，邬书手是照韩敬斋的话拦的：blocks 写韩敬斋" in asked[0]["fault"] and settled["rounds"] == [SETTLED]


def test_the_main_scene_is_worked_out_and_no_other_in_its_stead():
    assert contested(_plan()) == [1]
    assert contested(_plan([SCENES[2], SCENES[1], SCENES[0]])) == [3]
    talk = [SCENES[1], SCENES[0] | {"obstacle": ""}]
    assert contested(_plan(talk)) == [], "nothing is in the way where the chapter matters, and the man at the door gets no six moves for it"
    assert contested(_plan([scene | {"size": ""} for scene in SCENES])) == [3], "without sizes it is a scene that costs something, where somebody stands"
    assert contested(_plan(debate={"topic": "牌归谁管"})) == [1], "without a word of what the other side has to say it is a quarrel like any other"
    bare = [{key: value for key, value in scene.items() if key not in {"starts", "cost", "size"}} for scene in SCENES]
    assert contested(_plan(bare)) == [], "a plan from before these fields is the author's own"


def test_the_exchange_is_kept_with_the_plan():
    plan, asked = _settle(_plan(), {"scenes": [SETTLED, {**SETTLED, "scene": 2}]})
    assert plan["rounds"] == [SETTLED], "one of them, or no scene of the chapter is the main one"
    system, user = (message["content"] for message in asked[0]["messages"])
    assert system == STANDOFF_SYSTEM and user.endswith("【要排的】第 1 场，正好 6 手")
    assert "第 3 场：" in user and "牌账三年没有销" in user and "结果" in user
    nobody, asked = _settle(_plan(), {"scenes": [{"scene": 1, **FREE}]})
    assert nobody["rounds"] == [] and not nobody.get("warnings") and not asked[0].get("fault"), "it is only hard, and nobody's doing"


@pytest.mark.parametrize("change, fault", [
    ({"moves": MOVES[:4]}, "正好 6 手"),
    ({"moves": [MOVES[0], *MOVES[:5]]}, "韩敬斋在第 1、2、4、6 手"),
    (_with(5, does="又说牌账三年没有销，要他把牌交出来"), "前面那一手又来一遍"),
    (_with(3, does="把他的名字记进册子，报给知府"), "以后的事"),
    (_with(5, does="限他三天以内拿出十七贯钱来赎这块牌"), "数目不要自己添"),
    (_with(2, does="说自己只在后檐量过潮，丑时七刻到的水"), "不能当着韩敬斋说的说出了口"),
    ({"yields": "累了"}, "yields"),
])
def test_an_exchange_that_is_none_goes_back(change, fault):
    plan, asked = _settle(_plan([SCENES[0], SCENES[2]]), {"scenes": [SETTLED | change]}, {"scenes": [SETTLED]})
    assert fault in asked[0]["fault"] and "还差第 1 场" in asked[0]["fault"]
    assert plan["rounds"] == [SETTLED]


ASKED = {
    "when": "巳时", "place": "值房", "want": "叫韩敬斋缓两天", "obstacle": "韩敬斋按着登记簿问，牌账三年没有销，凭什么由他留着",
    "choice": "把登记簿翻到待核那一页指给他看", "outcome": "韩敬斋不认，也不走", "by": "", "starts": "韩敬斋", "cost": "", "size": "普通", "tells": "",
}


def test_what_the_scene_before_has_played_is_not_played_again():
    """She asked by what right he moved sixty-two households, and he showed her the page; one scene later both of them did so again."""
    plan = _plan([ASKED, SCENES[0]])
    again = SETTLED | {"scene": 2} | {"moves": [
        MOVES[0] | {"does": "韩敬斋按着登记簿，说牌账三年没有销，问凭什么由他留着"}, MOVES[1] | {"does": "把登记簿翻到待核那一页，指给韩敬斋看"}, *MOVES[2:],
    ]}
    settled, asked = _settle(plan, {"scenes": [again]}, {"scenes": [SETTLED | {"scene": 2}]})
    assert asked[0]["fault"].count("第 1 场已经演过了") == 2 and settled["rounds"] == [SETTLED | {"scene": 2}]
    kept, _asked = _settle(plan, {"scenes": [again]}, {"scenes": [again]})
    assert kept["rounds"] == [again], "better than no exchange at all"
    first, asked = _settle(_plan([SCENES[0], ASKED]), {"scenes": [SETTLED | {"moves": again["moves"]}]})
    assert "fault" not in asked[0] and first["rounds"], "what a later scene has is not over yet"


def test_the_exchange_goes_on_from_where_the_same_two_were_left():
    _settled, asked = _settle(_plan([ASKED, SCENES[0]]), {"scenes": [SETTLED | {"scene": 2}]})
    user = asked[0]["messages"][1]["content"]
    assert "【第 2 场从哪里接起】第 1 场停在：韩敬斋不认，也不走。韩敬斋那一场里就在" in user
    alone = ASKED | {"obstacle": "天黑，看不清字", "outcome": "他摸到了夹层"}
    ordered = alone | {"obstacle": "塘丁照韩敬斋的吩咐坐在门槛上，记他出屋一步"}  # the order is his, he himself is at home
    for scenes in ([alone, SCENES[0]], [ordered, SCENES[0]], [SCENES[0], ASKED]):
        _settled, asked = _settle(_plan(scenes), {"scenes": [SETTLED | {"scene": scenes.index(SCENES[0]) + 1}]})
        assert f"【第 {scenes.index(SCENES[0]) + 1} 场从哪里接起】" not in asked[0]["messages"][1]["content"]


def test_a_blemish_is_asked_about_once_and_costs_no_scene():
    """The whole exchange of a chapter was thrown away because one line of it was three characters too long."""
    long = SETTLED | _with(1, does="站在门槛里面" * 20)
    plan, asked = _settle(_plan([SCENES[0], SCENES[2]]), {"scenes": [long | {"yields": "累了"}]}, {"scenes": [long]})
    assert len(asked) >= 2 and "要写 15 到 45 个字" in asked[1]["fault"] and plan["rounds"][0]["yields"] == SETTLED["yields"], "the better of the two"
    made_up = SETTLED | _with(5, does="限他三天以内拿出十七贯钱来赎这块牌")
    assert "rounds" not in _settle(_plan([SCENES[0], SCENES[2]]), {"scenes": [made_up]}, {"scenes": [made_up]})[0]


def test_he_may_keep_it_back_in_so_many_words():
    held = SETTLED | _with(2, does="没说自己量到丑时七刻，只把牌压在衣里")
    plan, _asked = _settle(_plan(), {"scenes": [held]})
    assert plan["rounds"] == [held]
    loose = SETTLED | {"unsaid": [{"who": "", "before": "韩敬斋", "what": "他量过潮，知道早晚"}, {"who": "孟川", "before": "", "what": "潮"}, "量潮"]}
    plan, asked = _settle(_plan(), {"scenes": [loose]})
    assert plan["rounds"] == [SETTLED | {"unsaid": []}], "a line that does not say who, or what, is no line"
    assert len(asked) == 1, "nothing is kept back, so nobody has to listen"


def test_one_thing_to_a_line_and_none_he_was_there_for():
    def kept(*rows: dict, facts: tuple[dict, ...] = (), **extra) -> list[tuple[str, str]]:
        completion, _asked = _answering({"scenes": [SETTLED | {"unsaid": [*UNSAID, *rows]}]})
        project = _project(plan=_plan(**extra))
        project["memory"]["facts"] = list(facts)
        plan = asyncio.run(settle_rounds(project, 0, _plan(**extra), completion))
        return [(row["who"], row["what"]) for row in plan["rounds"][0]["unsaid"][1:]]

    own = {"kind": "背着人做的事", "who": "孟川", "before": "当着韩敬斋"}
    trade = own | {"what": "他替人抄过册子，一页三文；抄来的钱还藏在砖缝里"}
    more = own | {"what": "他夜里翻过墙"}
    assert kept(trade, more) == [("孟川", "他替人抄过册子，一页三文"), ("孟川", "抄来的钱还藏在砖缝里")], "two of a kind, and no third"
    assert kept(own | {"what": "他没有交出册子，还打算接着记"}) == [("孟川", "他没有交出册子"), ("孟川", "还打算接着记")]
    assert kept(own | {"what": "他记了一本，还在记"}) == [("孟川", "他记了一本，还在记")], "half of it would say nothing"
    wall = {"text": "孟川当着韩敬斋认了夜里翻过墙", "tags": ["孟川", "韩敬斋"], "valid_from_chapter": 0}
    assert kept(more, facts=(wall,)) == []


def test_the_writer_does_not_learn_here_what_the_book_tells_later():
    """The magistrate's man had the other half of the plate all along; it is found out four chapters on."""
    knots = {"kind": "心里的数", "who": "邬书手", "before": "韩敬斋", "what": "绳上打了一百一十八个结，每个结是一条命"}
    plate = {"kind": "手里的东西", "who": "韩敬斋", "before": "当着孟川", "what": "另外半块牌一直收在他手里"}
    answer = {"scenes": [SETTLED | {"unsaid": [plate, *UNSAID, knots]}]}
    completion, _asked = _answering(answer, answer, answer)
    project = _project(plan=_plan())

    def owners(**extra) -> list[str]:
        return [row["who"] for row in asyncio.run(settle_rounds(project, 0, _plan(**extra), completion))["rounds"][0]["unsaid"]]

    assert owners() == ["孟川"]
    project["memory"]["facts"] = [{"text": "邬书手把绳子摊开给孟川看，一个结一条命，一百一十八个结", "tags": [], "valid_from_chapter": 0}]
    assert owners() == ["孟川", "邬书手"], "he knows of it, and may see how it is kept back"
    assert owners(pov_character="韩敬斋") == ["韩敬斋"], "it is his chapter"


def test_whom_the_chapter_has_him_tell_he_keeps_nothing_from():
    """In the chapter in which he says at last who he is, the list forbade him to say it."""
    who_he_is = {"kind": "身份来历", "who": "孟川", "before": "韩敬斋", "what": "他不是原来的书手，是从别处来的孟川"}
    answer = {"scenes": [SETTLED | {"unsaid": [who_he_is, *UNSAID, who_he_is | {"kind": "手里的东西", "before": "邬书手"}]}]}
    assert len(_settle(_plan(), answer)[0]["rounds"][0]["unsaid"]) == 3
    told = _plan(turning_point="孟川对韩敬斋说明他不是原来的书手，是从别处来的孟川")
    plan, _asked = _settle(told, answer)
    assert [(row["before"], row["kind"]) for row in plan["rounds"][0]["unsaid"]] == [("韩敬斋", "心里的数"), ("邬书手", "手里的东西")], "the others at the door still may not hear it"
    completion, _asked = _answering(answer)
    project = _project(plan=_plan())
    project["chapters"][0]["route"] = {"must_keep": [told["turning_point"]]}
    assert len(asyncio.run(settle_rounds(project, 0, _plan(), completion))["rounds"][0]["unsaid"]) == 2


def test_somebody_who_knows_nothing_listens_to_every_move():
    better = SETTLED | _with(2, does="把牌塞进衣里，说夜里睡不着，出去透了口气")
    evading = better | {"unsaid": [UNSAID[0] | {"kind": "手里的东西", "what": "他衣里还有一张纸条"}]}
    plan, asked = _settle(_plan(), {"scenes": [SETTLED]}, {"scenes": [evading]}, told=(1,))
    assert plan["rounds"] == [better], "the moves may change, and not what has to be kept back"
    assert asked[1]["pairs"] == 2, "his own two moves, and not what the others say"
    heard = asked[1]["messages"][1]["content"]
    assert f"【1】孟川这一手：{MOVES[1]['does']}\n在场的：韩敬斋｜不能让他知道的：{UNSAID[0]['what']}" in heard and MOVES[3]["does"] not in heard
    again = asked[2]["messages"][1]["content"]
    assert again.startswith(asked[0]["messages"][1]["content"]) and f"第 2 手“{MOVES[1]['does']}”：韩敬斋一听就知道" in again
    assert again.endswith(f"照抄：\n- 孟川当着韩敬斋：{UNSAID[0]['what']}")
    assert len(asked) == 3, "the second one stands"
    plan, asked = _settle(_plan(), {"scenes": [SETTLED]}, {"scenes": []}, told=(1,))
    assert plan["rounds"] == [SETTLED] and not plan.get("warnings"), "nothing better came of it"


PAPER = {"kind": "手里的东西", "who": "孟川", "before": "韩敬斋", "what": "他衣里还有一张纸条"}
SAW = "孟川当众摊开自己记的窄纸，一回一回念出和官历差多少"


def _long_known(unsaid: list[dict], *known: dict, told: tuple[int, ...] = ()) -> tuple[dict, list[dict]]:
    """The exchange when 韩敬斋 was there as the lead read out his figures, and 裴让之 has only heard of his hand."""
    again = SETTLED | {"unsaid": []} | _with(2, does="把牌塞进衣里，说夜里睡不着，出去透了口气")
    completion, asked = _answering({"scenes": [SETTLED | {"unsaid": unsaid}]}, {"scenes": [again]}, told=told, known=known)
    project = _project(plan=_plan())
    project["characters"][1]["knowledge_ledger"] = [
        {"text": "孟川右手两指不能握笔", "chapter_number": 0, "certainty": "confirmed"}, {"text": "孟川替人抄过账", "certainty": "suspected"},
    ]
    project["characters"][2]["knowledge_ledger"] = [{"text": "孟川的字换了左手写", "chapter_number": 0, "certainty": "confirmed"}]
    project["memory"]["facts"] = [
        {"text": SAW, "tags": ["孟川", "韩敬斋"], "valid_from_chapter": 0}, {"text": "邬书手管着值房的钥匙", "valid_from_chapter": 0},
        {"text": "韩敬斋后来拿走了这张纸", "valid_from_chapter": 4}, {"text": "孟川对裴让之说：韩敬斋锁了那卷纸", "valid_from_chapter": 0},
    ]
    return asyncio.run(settle_rounds(project, 0, _plan(), completion))["rounds"][0], asked


def _question(asked: list[dict]) -> str:
    return "".join(call["messages"][1]["content"] for call in asked if call.get("known"))


def test_what_he_has_known_for_chapters_is_not_kept_from_him():
    """She had come to the gate three times to see whether his figures were right, and was not to learn that he measures."""
    both, first, second = [*UNSAID, PAPER], {"n": 1, "from": SAW, "verdict": KNOWS}, {"n": 2, "from": "", "verdict": NEW_TO_HIM}
    row, asked = _long_known(both, first, second)
    assert row["unsaid"] == [PAPER] and row["moves"] == MOVES
    question = _question(asked)
    assert question.startswith(f"【1】孟川瞒着韩敬斋的：{UNSAID[0]['what']}\n和韩敬斋有关的事：\n") and SAW in question and "不能握笔" in question
    assert "钥匙" not in question and "替人抄过账" not in question and "拿走了" not in question and "锁了那卷纸" not in question
    assert _long_known(both, first | {"from": "孟川告诉他每天夜里量潮"}, second | {"verdict": KNOWS})[0]["unsaid"] == both, "nothing he saw says so"
    assert _long_known(both, first)[0]["unsaid"] == both, "one of them was not answered"
    row, asked = _long_known(both, first, second, told=(1, 2))
    again = asked[-1]["messages"][1]["content"]
    assert row["unsaid"] == [PAPER] and "一听就知道“他衣里还有一张纸条”" in again and UNSAID[0]["what"] not in again.partition("【漏了底的】")[2]


def test_of_several_who_listen_it_is_kept_from_those_who_do_not_know():
    """The one who had seen him measure stood in the doorway beside two who had not."""
    crowd = [UNSAID[0] | {"before": "韩敬斋、裴让之，闸官"}]
    first, second = {"n": 1, "from": SAW, "verdict": KNOWS}, {"n": 2, "from": "", "verdict": NEW_TO_HIM}
    row, asked = _long_known(crowd, first, second, told=(1,))
    question = _question(asked)
    assert "【2】孟川瞒着裴让之的：" in question and "换了左手写" in question.partition("【2】")[2] and "【3】" not in question, "of the third the book has nothing"
    assert row["unsaid"] == [UNSAID[0] | {"before": "裴让之、闸官"}]
    assert "：裴让之、闸官一听就知道" in asked[-1]["messages"][1]["content"]
    assert _long_known([UNSAID[0] | {"before": "韩敬斋"}], first)[0]["unsaid"] == [], "nobody is left who does not know"


@pytest.mark.parametrize("what", ["他今早丑时仍去台根点香量潮", "他还打算接着量夜里的潮"])
def test_what_he_did_this_morning_no_earlier_chapter_can_have_told(what):
    row, asked = _long_known([UNSAID[0] | {"what": what}], {"n": 1, "from": SAW, "verdict": KNOWS})
    assert row["unsaid"] == [UNSAID[0] | {"what": what}] and not _question(asked)


def test_the_quarrels_of_a_book_do_not_all_take_the_same_course():
    def chapters(*courses: str) -> dict:
        return _project(*({"id": str(place), "content": "写成的正文。", "plan": _plan(rounds=[SETTLED | {"course": course}] if course else [])} for place, course in enumerate(courses)))

    def course(*courses: str, scenes: list[dict] = SCENES[:1]) -> str:
        project = chapters(*courses)
        return course_for(project, len(courses), scenes)

    first, second, third, _helped = COURSES
    crowded = [SCENES[0] | {"outcome": "裴让之翻开登记簿，孟川保住了牌"}]
    assert [course(), course(first), course(first, second), course(first, second, third)] == [first, second, third, first]
    assert course(first, second, third, scenes=crowded) == BY_ANOTHER, "somebody else is there to help him"
    assert course(first, second, third, scenes=[*crowded, SCENES[1]]) == first, "it might be the other scene that is taken"
    assert course(second, first, "", first, scenes=crowded) == third
    plan, asked = _settle(_plan(), {"scenes": [SETTLED]})
    helped = SETTLED | {"course": BY_ANOTHER}
    project = chapters(first, second, third)
    project["chapters"][-1]["plan"] = there = _plan([SCENES[0] | {"outcome": "裴让之翻开登记簿，孟川保住了牌"}, SCENES[2]])
    completion, calls = _answering({"scenes": [helped | _with(4, who="一名书手")]}, {"scenes": [helped]})
    assert asyncio.run(settle_rounds(project, 3, there, completion))["rounds"] == [helped]
    assert "有名有姓" in calls[0]["fault"], "a clerk without a name runs no risk"
    assert "【走法】\n" + "\n".join(f"第 {place} 手，{line}。" for place, line in enumerate(COURSES[first], start=1)) in asked[0]["messages"][1]["content"]
    assert plan["rounds"][0]["course"] == first and all(len(moves) == len(MOVES) for moves in COURSES.values())


DEBATE = {
    "topic": "半块旧牌收回塘务厅，还是留给巡使复核", "venue_and_judge": "值房门口，巡使裴让之定", "stakes": "牌一收走，三年的账再也对不上",
    "opponent_strongest_arguments": [
        "牌账三年没有销，牌是塘务厅的东西，按账就该收回", "孟川说不出牌从哪里得来，私藏公物", "祭典以前核不清，知府怪罪下来，满厅的人一起担",
    ],
    "protagonist_arguments": "登记簿上写着待核", "protagonist_weak_points": "牌的来路他说不圆", "opponent_counterattack": "待核不等于收存", "outcome_and_cost": "牌先寄他处",
}
ARGUED = [
    {"who": "韩敬斋", "does": "说牌账三年没有销，东西是塘务厅的，叫塘丁收走", "with": "牌账"},
    {"who": "孟川", "does": "请巡使先看登记簿上待核那一行", "with": "登记簿"},
    {"who": "邬书手", "does": "说孟川说不出牌从哪里得来，这叫私藏公物", "with": "孟川答不上来路"},
    {"who": "孟川", "does": "认下来路说不圆，叫众人自己看牌上的缺口", "with": "牌上的缺口"},
    {"who": "韩敬斋", "does": "说祭典以前核不清，知府怪罪下来满厅的人一起担", "with": "知府的期限"},
    {"who": "孟川", "does": "说担不起就算在他一个人头上，把铺盖抖开给人看", "with": "铺盖"},
]
BEFORE_ALL = {"scene": 1, "course": IN_PUBLIC, "blocks": "韩敬斋、邬书手", "unsaid": [], "moves": ARGUED, "yields": "裴让之亲眼看见缺口和簿上画的对得上，才肯留牌"}


TURNED = [_scene("值房", "重头戏", "藏牌的事当众说破", outcome="裴让之翻开登记簿，韩敬斋改口先寄他处"), *SCENES[1:]]
BY_HIM = "裴让之翻开登记簿，把那一行指给韩敬斋看，说这块牌已经入册；韩敬斋改口"


@pytest.mark.parametrize(("turning", "found"), [
    (BY_HIM, {"who": "裴让之", "does": "翻开登记簿，把那一行指给韩敬斋看，说这块牌已经入册"}),
    ("裴让之翻开登记簿，指给韩敬斋看；韩伸手按了按纸，改口说自己认", {"who": "裴让之", "does": "翻开登记簿，指给韩敬斋看"}),  # 韩 is another one
    ("裴让之看见登记簿上那一行，才断定这块牌已经入册", {}),  # he is won over, and does nothing
    ("韩敬斋按住登记簿，改口先寄他处", {}),  # he stands in the way
    ("孟川翻开登记簿，指出这块牌已经入册", {}),  # the one we follow
    ("邬书手翻开登记簿，指出这块牌已经入册", {}),  # he is not there
    ("", {}),
])
def test_what_a_third_one_does_and_the_chapter_turns_on_is_looked_up(turning, found):
    plan = _plan(TURNED, turning_point=turning)
    assert turned_by(_project(plan=plan), plan, plan["scenes"], 1) == found


def test_he_gives_in_once_and_that_is_when_the_last_move_is_over():
    """改口叫停，认数 stood in the fourth move, and in the fifth he asked who would answer for the silver."""
    names = card_names(_project())
    moves = [
        {"who": "韩敬斋", "does": "逼他当众认数，不交牌就不放行", "with": ""},
        {"who": "孟川", "does": "孟川看着韩敬斋，松口说牌在自己手里，韩敬斋没有让步", "with": ""},
        {"who": "韩敬斋", "does": "收了笑，改口要他把铺盖也打开", "with": ""},
        {"who": "裴让之", "does": "把那一行指给韩敬斋看；韩敬斋按了按纸，改口叫停，认数", "with": ""},
        {"who": "韩敬斋", "does": "认了数，又问祭典核不清，谁来担", "with": ""},
        {"who": "孟川", "does": "说算在他一个人头上，韩敬斋松了口", "with": ""},
    ]
    left = [move["does"] for move in _not_yet(moves, "韩敬斋", names)]
    assert left == [
        moves[0]["does"], moves[1]["does"], moves[2]["does"], "把那一行指给韩敬斋看；韩敬斋按了按纸", "又问祭典核不清，谁来担", moves[5]["does"],
    ]
    assert _not_yet([{"who": "韩敬斋", "does": "改口认数", "with": ""}, moves[1]], "韩敬斋", names)[0]["does"] == "改口认数", "nothing would be left of it"
    given = [*MOVES[:3], {**MOVES[3], "does": f"{MOVES[3]['does']}，韩敬斋改口叫停"}, *MOVES[4:]]
    settled, _asked = _settle(_plan(), {"scenes": [{**SETTLED, "moves": given}]})
    assert settled["rounds"][0]["moves"] == MOVES


def test_the_fourth_move_is_his_by_whom_the_chapter_turns():
    """裴让之 lays the stub on the post and 韩敬斋 gives in: nobody had laid it down in the six moves."""
    without = [*MOVES[:3], {"who": "孟川", "does": "把铺盖一样一样叠回去，说牌不在这里", "with": "铺盖"}, *MOVES[4:]]
    settled, asked = _settle(_plan(TURNED, turning_point=BY_HIM), {"scenes": [{**SETTLED, "moves": without}]}, {"scenes": [SETTLED]})
    question = asked[0]["messages"][1]["content"]
    assert "【转折】这一章翻过来，靠的是裴让之：翻开登记簿" in question and COURSES[BY_ANOTHER][3] in question
    assert settled["rounds"][0]["course"] == BY_ANOTHER and settled["rounds"][0]["moves"][3]["who"] == "裴让之"
    assert len([call for call in asked if not call.get("pairs") and not call.get("known")]) == 2  # the first answer went back


def test_what_is_argued_before_somebody_who_decides_has_its_moves_as_well():
    plan = _plan(debate=DEBATE)
    assert contested(plan) == [1] == [argued_in(plan, plan["scenes"])] and argued_in(_plan(), SCENES) == 0
    talked = _plan([SCENES[1], SCENES[0] | {"obstacle": "韩敬斋说牌账三年没有销，按账就该收回，私藏公物，满厅的人一起担"}, SCENES[2]], debate=DEBATE)
    assert contested(talked) == [2]
    settled, asked = _settle(plan, {"scenes": [BEFORE_ALL]})
    assert settled["rounds"] == [BEFORE_ALL], "two of them against him, one after the other"
    user = asked[0]["messages"][1]["content"]
    assert "【这一场是当众争，两边的理由】\n辩题：半块旧牌" in user and "对手最强论点3：祭典以前核不清" in user and "主角软肋：牌的来路他说不圆" in user
    assert f"第 1 手，{IN_PUBLIC_COURSE[0]}。" in user and user.endswith("【要排的】第 1 场，正好 6 手") and len(IN_PUBLIC_COURSE) == len(MOVES)
    note = rounds_note(settled, 1)
    assert f"到这里做主的人才定下来：{BEFORE_ALL['yields']}" in note and "才停手：" not in note


def test_in_public_too_the_fourth_move_is_his_by_whom_the_chapter_turns():
    plan = _plan(TURNED, turning_point=BY_HIM, debate=DEBATE)
    his = [*ARGUED[:3], {"who": "裴让之", "does": "翻开登记簿，把待核那一行指给韩敬斋看", "with": "登记簿"}, *ARGUED[4:]]
    settled, asked = _settle(plan, {"scenes": [BEFORE_ALL]}, {"scenes": [BEFORE_ALL | {"moves": his}]})
    user = asked[0]["messages"][1]["content"]
    assert f"第 4 手，{TURNED_IN_PUBLIC}。" in user and IN_PUBLIC_COURSE[3] not in user and "【转折】这一章翻过来，靠的是裴让之" in user
    assert "没有哪一手写它：第 4 手就该是它，who 写裴让之" in asked[0]["fault"] and settled["rounds"][0]["moves"] == his
    kept, _asked = _settle(plan, {"scenes": [BEFORE_ALL]}, {"scenes": [BEFORE_ALL]})
    assert kept["rounds"] == [BEFORE_ALL], "asked for once more, it does not cost the scene its exchange"


def test_what_the_one_who_decides_orders_is_no_part_of_the_last_move():
    ends = "，铺盖抖开给人看；韩敬斋合上牌账，叫塘丁退下"
    settled, asked = _settle(_plan(debate=DEBATE), {"scenes": [BEFORE_ALL | {"moves": [*ARGUED[:5], ARGUED[5] | {"does": "说担不起就算在他一个人头上" + ends}]}]})
    moves = settled["rounds"][0]["moves"]
    assert len(asked) == 1 and moves[5]["does"] == "说担不起就算在他一个人头上，铺盖抖开给人看" and moves[:5] == ARGUED[:5]
    note = rounds_note(settled, 1)
    assert "叫塘丁退下" not in note and "先写众人看见、听见，再写他开口" in note and "再写他开口" not in rounds_note(_plan(rounds=[SETTLED]), 1)
    alone = _his_alone([{"who": "孟川", "does": "认下；韩敬斋合上牌账，叫塘丁退下", "with": ""}], "韩敬斋")
    assert alone[0]["does"].endswith("叫塘丁退下"), "with nothing left of his own it stays as it is"


def test_the_hardest_thing_there_is_to_say_against_him_is_somebodys_move():
    quiet = BEFORE_ALL | {"moves": [ARGUED[2] | {"does": "叫塘丁把门堵住，谁也不许出去", "with": "两名塘丁"} if number == 2 else move for number, move in enumerate(ARGUED)]}
    settled, asked = _settle(_plan(debate=DEBATE), {"scenes": [quiet]}, {"scenes": [BEFORE_ALL]})
    assert "对手最强论点“孟川说不出牌从哪里得来，私藏公物”没有哪一手说出来" in asked[0]["fault"] and settled["rounds"] == [BEFORE_ALL]
    settled, _asked = _settle(_plan(debate=DEBATE), {"scenes": [quiet]}, {"scenes": []})
    assert settled["rounds"] == [quiet], "an exchange with one argument short is better than none"


def test_the_plan_is_written_as_it_is_when_nothing_holds():
    before = _plan()
    plan, _asked = _settle(deepcopy(before), {"scenes": []})
    assert "rounds" not in plan and plan["scenes"] == before["scenes"] and "没有排成" in plan["warnings"][-1]


def test_the_writer_gets_the_moves_of_his_scene_and_no_other():
    plan = _plan(rounds=[SETTLED])
    note = scene_instruction("写下去。", plan["scenes"], 1, plan=plan)
    places = [note.index(move["does"]) for move in MOVES]
    assert places == sorted(places) and SETTLED["yields"] in note and "凭：登记簿" in note
    assert "至少再拦一次" not in note and "重头戏" in note, "the general advice gives way to what has been worked out"
    assert "孟川当着韩敬斋不能说出口：他夜里在后檐量过潮" in note
    assert "说不得" not in rounds_note(_plan(rounds=[SETTLED | {"unsaid": []}]), 1)
    assert rounds_note(plan, 2) == "" and MOVES[0]["does"] not in scene_instruction("写下去。", plan["scenes"], 2, plan=plan)
    assert "至少再拦一次" in main_note(plan["scenes"], _plan(), 1)


def test_whoever_reads_the_chapter_against_its_contract_knows_what_may_not_be_said():
    contract = render_contract({"plan": _plan(rounds=[SETTLED])})
    assert "什么话不能当着谁说" in contract and "孟川当着韩敬斋不能说出口：他夜里在后檐量过潮，量到的是丑时七刻" in contract
    assert "什么话不能当着谁说" not in render_contract({"plan": _plan()})


def test_an_exchange_gets_the_room_it_needs():
    plan = _plan(rounds=[{**SETTLED, "scene": 2}])
    project = _project(plan=plan)

    def lengths(staged: dict) -> list[int]:
        return scene_lengths(project, 0, {**project["chapters"][0], "plan": staged}, staged["scenes"], 3000)

    assert lengths(plan)[1] > lengths(_plan())[1] and lengths(plan)[0] >= lengths(plan)[1]


def test_everybody_rehearses_his_own_moves():
    plan = _plan(rounds=[SETTLED])
    assert own_moves(plan, ["韩敬斋"]) == [MOVES[0]["does"], MOVES[2]["does"], MOVES[4]["does"]]
    heard = {}

    async def completion(_settings, messages, **_options):
        user = messages[1]["content"]
        heard[user.split("【你是】")[1][:3]] = user
        return {"intent": "收牌", "lines": ["牌拿来。"], "actions": [], "withholds": ""}, []

    project = _project(plan=plan)
    asyncio.run(rehearse_dialogue(project, 0, {}, completion))
    assert MOVES[2]["does"] in heard["韩敬斋"] and MOVES[3]["does"] not in heard["韩敬斋"]
    assert MOVES[3]["does"] in heard["裴让之"], "nobody named him in the scenes, and he has a move of his own"
    assert "丑时七刻" not in heard["韩敬斋"] + heard["裴让之"], "what is kept from them they are not told"
    assert "邬书手" not in heard, "he is only spoken to"


def test_an_entry_in_a_book_is_not_what_it_costs():
    assert only_written_down("差役在纸卷上记下他的名字") and only_written_down("牌号报往塘务厅，登记入册")
    assert not only_written_down("记下他的名字，叫塘丁把门从外头闩上")
    assert not only_written_down("鞋掉在泥里")
    assert not only_written_down("自己是谁交到了她手里，她记住了"), "she has it in her head, and he has lost it"

    def chapter(*costs: str) -> dict:
        return {"id": "".join(costs), "content": "写成的正文。", "plan": _plan([_scene("闸口", "普通", cost) for cost in costs])}

    noted = [chapter("差役记下他夜里出门", "鞋掉在泥里"), chapter("牌号登记入册", "名字报给塘务厅"), chapter("塘丁记下他翻墙", "丢了钥匙")]
    now = _plan([_scene("值房", "重头戏", "韩敬斋在册页上写下他的名字"), SCENES[1]])

    def found(chapters: list[dict], plan: dict) -> list[str]:
        return [item["message"] for item in review_plan(_project(*chapters, plan=plan), len(chapters), plan, 3000) if item["kind"] == LEDGER]

    (message,) = found(noted, now)
    assert message.startswith("第 1 场是重头戏") and "6 场里有 4 场" in message and "1.cost" in message
    assert not found(noted, _plan()), "in the main scene something is gone on the spot"
    assert not found(noted[:2], now), "three times is no habit yet"
    assert not found([*noted, *(chapter("手里的灯被夺走", "误了午时那一潮") for _ in range(4))], now), "it is long ago"


def test_what_is_taken_from_him_today_he_does_not_need_tomorrow():
    noted = [
        {"id": f"c{number}", "content": "写成的正文。", "plan": _plan([_scene("闸口", "普通", cost) for cost in costs])}
        for number, costs in enumerate([("差役记下他夜里出门", "名字报给塘务厅"), ("牌号登记入册", "塘丁记下他翻墙")])
    ]
    now = _plan([_scene("值房", "重头戏", "韩敬斋在册页上写下他的名字"), SCENES[1]])
    project = _project(*noted, plan=now)
    project["chapters"] += [{"id": "next", "title": "验牌", "content": "", "route": {"goal": "他拿半块牌去对签"}}]
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[1]["content"])
        return {"changes": []}, []

    asyncio.run(improve_plan(project, 2, now, 3000, completion))
    assert "【后面两章要办的事，那里还要用的东西不能在这一章丢掉】\n- 第4章：他拿半块牌去对签" in asked[0]
    unpaid = _plan([_scene("值房", "重头戏"), _scene("案前", "普通")])
    asyncio.run(improve_plan(project, 2, unpaid, 3000, completion))
    assert "后面两章要办的事" not in asked[1], "only where something is to be taken from him"


def test_the_planner_works_it_out_unless_the_author_says_no():
    route = {"goal": "保住半块牌", "conflict": "韩敬斋带人来收牌", "turning_point": "韩敬斋改口", "ending_hook": "塘丁坐上门槛"}
    asked = []

    async def completion(_settings, messages, **_options):
        asked.append(messages[0]["content"])
        if messages[0]["content"] in {STANDOFF_SYSTEM, HEARD_SYSTEM}:
            answer = {"scenes": [SETTLED], "pairs": [{"n": 1, "verdict": QUIET}, {"n": 2, "verdict": QUIET}]}
            _options["validate"](answer)
            return answer, []
        return {**_plan(), "conflict": "韩敬斋来收牌", "must_keep": [], "must_avoid": [], "ending_hook": "塘丁坐上门槛"}, []

    project = _project(plan={})
    project["chapters"][0]["route"] = route
    handlers = build_planning_handlers(
        find_chapter_callback=lambda book, _id: (0, book["chapters"][0]), indexed_retrieval_callback=lambda *_args: [],
        structured_completion_callback=completion,
    )

    def planned(**config) -> dict:
        config = {"plan_review": False, "plan_facts": False, **config}
        return asyncio.run(handlers.chapter_plan(ChapterActionRequest(project=deepcopy(project), chapter_id="now", instruction="", config=config)))

    assert planned()["rounds"] == [SETTLED]
    assert "rounds" not in planned(standoffs=False) and asked.count(STANDOFF_SYSTEM) == 1


# -- what he has no answer to --------------------------------------------------

def _undone(**change) -> tuple[dict, str]:
    """The exchange that stands in the end, and what was said against the first answer."""
    plan, asked = _settle(_plan([SCENES[0], SCENES[2]]), {"scenes": [SETTLED | change]}, {"scenes": [SETTLED]})
    return plan["rounds"][0], asked[0].get("fault", "")


def test_he_gives_in_before_one_thing_he_has_no_answer_to():
    """He waved one thing after the other away for five moves, and after the sixth he said 我认; the reader had not seen what broke him."""
    kept, fault = _undone()
    assert not fault and kept["undone"] == SETTLED["undone"]
    for change, wrong in (
        ({"undone": "无"}, "计划的结果里他让了步（“改口”），undone 没有写"),
        ({"undone": ""}, "undone 没有写"),
        ({"undone": "知府在门外听见了这句话"}, "不在双数的哪一手里"),
        ({"undone": "牌账三年没有销"}, "不在双数的哪一手里"),
        ({"yields": "他怕事情闹大，门外的人越来越多，祭典就在眼前，知府又要来问，牌也已经登记"}, "yields 里凑了好几条缘故"),
    ):
        kept, fault = _undone(**change)
        assert wrong in fault and kept["undone"] == SETTLED["undone"], change
    # What he has called worthless before cannot be what strikes him dumb.
    waved = [*MOVES[:2], MOVES[2] | {"does": "说登记簿上写着这块牌在复核的册子里也不算数，叫塘丁翻铺盖"}, *MOVES[3:]]
    assert "第 3 手里韩敬斋已经说过不算数了" in _undone(moves=waved)[1]


def test_who_does_not_give_in_needs_no_such_thing():
    held = SCENES[0] | {"outcome": "牌被韩敬斋收走，孟川空着手出来"}
    row = {key: value for key, value in SETTLED.items() if key != "undone"}
    plan, asked = _settle(_plan([held, SCENES[2]]), {"scenes": [row | {"undone": "无"}]})
    assert plan["rounds"] == [row] and not asked[0].get("fault")
    assert "回不" not in rounds_note(plan, 1) and "问住" not in rounds_note(plan, 1)


def test_the_writer_gives_that_moment_a_passage_of_its_own():
    note = rounds_note(_plan(rounds=[SETTLED]), 1)
    assert "把韩敬斋问住的只有一样：“这块牌已经在复核的册子里”" in note and "这一刻单独写足一小段" in note
    assert "把做主的人问住的只有一样" in rounds_note(_plan(rounds=[BEFORE_ALL | {"undone": "潮已经漫过石脚"}]), 1)
    assert "undone 写做主的人亲眼看见、亲耳听见的哪一样" in WHO_DECIDES
