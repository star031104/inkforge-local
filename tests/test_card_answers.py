"""Cards and volumes read once more next to the answers they were written without."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from app.director import master
from app.planning.answers import telltale_things, with_fates
from app.planning.card_answers import NOT_CHECKED, card_rows, settle_card_answers
from app.planning.volume_agree import agree_volumes, volume_rows

SPEC = "裴让之是司潮监派来的巡使，没人知道他是来查错的，还是来毁证据的。韩敬斋是塘务通判，清廉。宋九衣服夹层里有半块潮牌，另外半块在谁手里，就是谁约他上的望潮台。"
CAST = [
    {"id": "1", "name": "孟川", "aliases": ["宋九"], "importance": "main", "knowledge": "在潮位站干了十四年", "learns_later": ["谁推的他：崔守拙后来说"]},
    {
        "id": "2", "name": "韩敬斋", "description": "塘务通判，五十一岁。那年的潮簿缺页在他手中；修塘不要命。", "secrets": "签字改过死亡人数",
        "learns_later": ["是谁推的宋九：崔守拙讲出后才知", "半块潮牌的来历：后来查知"],
    },
    {"id": "3", "name": "裴让之", "description": "巡使，三十三岁", "learns_later": ["潮簿缺了三页：收旧簿时查实"]},
]
ANSWERS = [
    {"question": "是谁把宋九推下望潮台？", "truth": "周怀安三年前撕下潮簿三页，怕宋九揭出，趁韩敬斋约宋九问话时把他推下。", "reveal_chapter": 18,
     "newcomers": [{"name": "周怀安", "identity": "潮房书手"}]},
    {"question": "另外半块潮牌在谁手里？", "truth": "在韩敬斋手里，他用这块潮牌约宋九上望潮台问旧簿缺页的事。", "reveal_chapter": 17,
     "reveal": "宋九在他案头的牌匣里看见，两半对上"},
    {"question": "裴让之是来查错还是毁证据？", "truth": "来查错，奉司潮监密令。", "reveal_chapter": 14},
]
PROJECT = {"settings": {}, "production_spec": SPEC, "characters": CAST, "world_entries": [], "planning": {}, "chapters": []}
NEW = {
    "name": "周怀安", "role": "潮房书手，宋九的同僚", "description": "四十来岁，在潮房抄了十几年官历。", "appearance": "袖口总有墨，走路贴着墙",
    "personality": "见人先笑", "voice": "句尾爱带个“罢了”", "goal": "保住差事", "hard_limits": "不当面顶撞上官", "relationships": "和宋九同屋抄历",
    "secrets": "撕过三页旧潮簿，推过宋九", "knowledge": "旧潮簿归他收着；宋九翻过那一本",
}


BARE = {"conflicts": [], "own": [], "newcomers": []}


def _agree(*answers, project=PROJECT, again=BARE, signs=(), **bible):
    """``answers`` are the tries of the first reading, ``again`` is what the second one brings."""
    asked: list[str] = []

    async def completion(_settings, messages, *, validate, **_options):
        asked.append(messages[-1]["content"])
        if len(asked) > 1:
            return again, []
        for number, answer in enumerate(answers, start=1):
            try:
                validate(answer)
                return answer, []
            except ValueError:
                if number == len(answers):
                    raise
        raise AssertionError

    return *asyncio.run(settle_card_answers(project, {"mystery_answers": ANSWERS, "signs": list(signs), **bible}, completion)), asked


def test_the_cards_follow_the_answers():
    code = next(code for code, _label, text in card_rows(CAST) if "缺页在他手中" in text)
    changed, notes, asked = _agree({
        "conflicts": [{
            "code": code, "quote": "那年的潮簿缺页在他手中", "fact": "周怀安三年前撕下潮簿三页", "rewrite": "那年的潮簿缺页他一直在找，不知道在谁手里；",
        }],
        "own": [
            {"name": "韩敬斋", "number": 2, "knows": "他用半块潮牌约宋九上过望潮台"}, {"name": "裴让之", "number": 3, "knows": "自己奉密令来查错"},
            {"name": "宋九", "number": 1, "knows": "是周怀安把他推下去的"}, {"name": "没有这个人", "number": 1, "knows": "是周怀安把他推下去的"},
        ],
        "newcomers": [NEW, {**NEW, "name": "路人"}],
    })
    assert "- 周怀安：潮房书手" in asked[0] and f"[{code}] 韩敬斋 来历：那年的潮簿缺页在他手中；" in asked[0]
    assert len(asked) == 2 and "不知道在谁手里" in asked[1] and "周怀安：潮房书手" not in asked[1], "what was changed is read once more, a card made is not"
    assert list(changed) == ["characters"], "the world book had nothing to change"
    lead, judge, envoy, culprit = changed["characters"]
    assert judge["description"] == "塘务通判，五十一岁。那年的潮簿缺页他一直在找，不知道在谁手里；修塘不要命。"
    assert judge["secrets"] == "签字改过死亡人数；他用半块潮牌约宋九上过望潮台"
    assert judge["learns_later"] == ["是谁推的宋九：崔守拙讲出后才知", "半块潮牌的来历：后来查知"], "who did the pushing he still has to learn"
    assert envoy["secrets"] == "自己奉密令来查错"
    assert lead == CAST[0], "the lead has everything still to find out"
    assert (culprit["name"], culprit["importance"], culprit["active"], culprit["secrets"]) == ("周怀安", "supporting", True, NEW["secrets"])
    assert culprit["knowledge"] == NEW["knowledge"], "he knows from the first day what he has handled himself"
    assert "周怀安（潮房书手，宋九的同僚）有了人物卡" in notes[0]


def test_what_it_has_left_on_him_is_a_habit_others_see():
    """The reader may see that something is wrong with the man long before he hears what."""
    habit = "每月十五叫人往潮房送一包药，问起来只说是衙里的例"
    own = {"name": "韩敬斋", "number": 2, "knows": "他用半块潮牌约宋九上过望潮台", "shows": habit}
    lead = {"name": "宋九", "number": 1, "knows": "是周怀安把他推下去的", "shows": "见了台阶就停一停"}
    changed, notes, asked = _agree(
        {**BARE, "newcomers": [NEW], "own": [own, lead]}, signs=[f"韩敬斋{habit}"],
        again={**BARE, "own": [{**own, "shows": "夜里绕开望潮台走"}], "conflicts": []},
    )
    assert f"【和谜底一起想好的细节】\n- 韩敬斋{habit}" in asked[0]
    assert changed["characters"][1]["mannerisms"] == habit, "one habit, whatever the second reading adds"
    assert "mannerisms" not in changed["characters"][0] and f"韩敬斋平日里看得见的样子：{habit}" in notes[0]
    assert "【和谜底一起想好的细节】" not in _agree(BARE)[2][0]


def test_his_habit_does_not_show_what_he_is_to_be_known_by():
    """每过宇字塘便停步，抬手摸一摸腰间那半块牌: whoever holds the other half has done it, and the first chapter showed him with it."""
    own = {"name": "韩敬斋", "number": 2, "knows": "他用半块潮牌约宋九上过望潮台", "shows": "每过宇字塘便停步，抬手摸一摸腰间那半块牌"}
    changed, _notes, asked = _agree({**BARE, "newcomers": [NEW], "own": [own]})
    assert changed["characters"][1]["mannerisms"] == "每过宇字塘便停步"
    nothing_left, _notes, _asked = _agree({**BARE, "newcomers": [NEW], "own": [{**own, "shows": "夜里总摸出那半块牌来看"}]})
    assert "mannerisms" not in nothing_left["characters"][1]
    assert telltale_things(SPEC) == ["半块"] and telltale_things("那把断刀在谁身上，谁就是当晚的人。") == []
    assert telltale_things("那把断刀在谁身上，就是谁开的门。") == ["断刀"]


def test_who_did_it_carries_his_reasons_and_hears_nothing_new_about_his_own_deed():
    """He tore the pages out, and his card had him find one day that pages are missing; why he did it stood nowhere."""
    cast = [CAST[0], {**CAST[1], "learns_later": ["潮簿缺了三页：查旧簿发现", "裴让之来收旧潮簿：衙里人说"]}, CAST[2]]
    tore = {"name": "韩敬斋", "number": 1, "knows": "那三页潮簿是他撕下来收着的"}
    why = "停了修塘的银子，八段塘都要垮；他先求过上官缓报，没有人应"
    mended = {"code": "2.description.2", "quote": "那年的潮簿缺页在他手中", "fact": "周怀安三年前撕下潮簿三页", "rewrite": "那年的潮簿归他管"}
    first = {"conflicts": [mended], "newcomers": [NEW], "own": [tore], "already": ["[2.later.1]", "1.later.1", "9.later.1"]}
    changed, notes, asked = _agree(
        first, project={**PROJECT, "characters": cast},
        again={**BARE, "own": [{**tore, "knows": "他三年前亲手撕了宋九写的三页纸，藏在家里"}]}, past="定波四年八月十七，宇字塘决口。", reasons=[f"韩敬斋：{why}"],
    )
    assert "【书开始以前的事】\n定波四年八月十七，宇字塘决口。" in asked[0] and f"- 做这件事的人的缘故：韩敬斋：{why}" in asked[0]
    assert "[2.later.1] 韩敬斋 后来才知道：潮簿缺了三页：查旧簿发现" in asked[0] and "2.later.2" not in asked[1], "one line is left to him"
    assert "1.later" not in asked[0]
    lead, judge, _envoy, _culprit = changed["characters"]
    assert judge["learns_later"] == ["裴让之来收旧潮簿：衙里人说"] and "韩敬斋早就知道，不用后来再听说：潮簿缺了三页" in "".join(notes)
    assert judge["secrets"] == "他的缘故：停了修塘的银子，八段塘都要垮，他先求过上官缓报，没有人应；签字改过死亡人数；那三页潮簿是他撕下来收着的", (
        "why he did it comes first, and the second reading does not have him confess again"
    )
    assert lead == CAST[0], "the lead has everything still to find out"


def test_a_card_holds_on_the_first_morning():
    """What he will hide a month later, and what he was to learn from others though he had written it down himself."""
    judge = {
        **CAST[1], "secrets": "后来应下替宋九瞒着，没告诉旁人；签字把一百一十八人改成了三十一人", "knowledge": "管六十二户盐户；宇字塘官报死三十一人",
        "learns_later": ["盐户说宇字塘死了一百一十八人：后来听盐户说", "六十二户里有两户被闸上借走：后来问出来"],
    }
    changed, _notes, _asked = _agree({**BARE, "newcomers": [NEW]}, project={**PROJECT, "characters": [CAST[0], judge]})
    fixed = changed["characters"][1]
    assert fixed["secrets"] == "签字把一百一十八人改成了三十一人"
    assert fixed["learns_later"] == ["六十二户里有两户被闸上借走：后来问出来"], "the same figure in another matter is news to him"


def test_a_missing_card_is_asked_for_once_more_and_nothing_stops_the_book():
    assert [item["name"] for item in _agree(BARE, {**BARE, "newcomers": [NEW]})[0]["characters"]][-1] == "周怀安"
    assert _agree(BARE, BARE)[:2] == ({}, [])
    # 谜底未载其相貌: a card that only says that nothing is known is no card.
    blank = {**NEW, "appearance": "谜底未载其相貌", "voice": "书中没有写，说话不详"}
    assert _agree({**BARE, "newcomers": [blank]}, {**BARE, "newcomers": [blank]})[0] == {}
    half = {**NEW, "voice": "谜底未载；句尾爱带个“罢了”。"}
    assert _agree({**BARE, "newcomers": [half]})[0]["characters"][-1]["voice"] == "句尾爱带个“罢了”。"

    async def broken(*_args, **_options):
        raise RuntimeError("524")

    changed, notes = asyncio.run(settle_card_answers(PROJECT, {"mystery_answers": ANSWERS}, broken))
    assert changed == {} and "照原来的继续" in notes[0] and notes[0].startswith(NOT_CHECKED)
    # Something else about a card is put right on the way: that is no check, 已经和谜底对过：人物卡没有和谜底核对.
    asleep = {**PROJECT, "characters": [{**PROJECT["characters"][0], "state": "一早醒来，后来才答应去守闸"}, *PROJECT["characters"][1:]]}
    _changed, notes = asyncio.run(settle_card_answers(asleep, {"mystery_answers": ANSWERS}, broken))
    assert notes and all("已经和谜底对过" not in note or NOT_CHECKED not in note for note in notes) and notes[-1].startswith(NOT_CHECKED)
    assert asyncio.run(settle_card_answers(PROJECT, {"mystery_answers": []}, broken)) == ({}, [])


def test_the_world_book_and_a_card_say_the_same():
    """The keeper of the tower never writes a tide down, and the world book had him write down every one."""
    keeper = {"id": "4", "name": "崔守拙", "description": "守台人，六十四岁。每日潮时只记在脑子里，不落纸。", "secrets": "他看见了是谁推的宋九。他亲眼看见是谁推的宋九，一直没说。"}
    tower = {"title": "望潮台", "content": "台有四十一级。守台人逐日记下实际潮时。", "source": "", "enabled": True}
    given = {"title": "报潮", "content": "白天敲鼓，夜里挂灯。", "source": "author", "enabled": True}
    project = {**PROJECT, "characters": [*CAST, keeper], "world_entries": [given, tower]}
    first = {"code": "5.content.2", "quote": "逐日记下实际潮时", "fact": "每日潮时只记在脑子里，不落纸", "rewrite": "守台人敲鼓挂灯报潮，潮时只记在心里。"}
    other = {"code": "4.secrets.1", "quote": "他看见了是谁推的宋九", "fact": "他看见了是谁推的宋九", "rewrite": "他什么也没看见。"}
    changed, notes, asked = _agree({**BARE, "conflicts": [first, other], "newcomers": [NEW]}, project=project)
    assert "[5.content.2] 世界书《望潮台》：守台人逐日记下实际潮时。" in asked[0] and "世界书《报潮》" not in asked[0]
    assert changed["world_entries"] == [given, {**tower, "content": "台有四十一级。守台人敲鼓挂灯报潮，潮时只记在心里。"}]
    assert "世界书《望潮台》和谜底对不上" in notes[0]
    assert changed["characters"][3]["secrets"] == "他亲眼看见是谁推的宋九，一直没说。", "a line is no proof against itself, and one thing is said once"
    assert tower["content"].endswith("逐日记下实际潮时。"), "the project handed in is not touched"


VOLUMES = [
    {
        "chapter_start": 1, "chapter_end": 15, "goal": "卷末宋九量满十五天；裴让之表明巡使身份。", "synopsis": "宋九量潮。", "must_avoid": ["不得提前揭开另外半块潮牌在谁手里"],
        "character_arcs": ["崔守拙仍闭口不言推人者，但已告诉宋九，另外半块潮牌在韩敬斋手里。"], "ending_state": "崔守拙仍闭口不言；裴让之已走。",
    },
    {"chapter_start": 16, "chapter_end": 30, "goal": "大潮早到，人都撤下来。", "synopsis": "宋九敲鼓。", "ending_state": "塘塌了。"},
]


def test_volumes_are_read_together_before_the_first_beat():
    leak = {
        "code": "1.character_arcs.1", "quote": "但已告诉宋九，另外半块潮牌在韩敬斋手里", "fact": "第 17 章才揭开：另外半块潮牌在谁手里？",
        "rewrite": "崔守拙仍闭口不言推人者，只叫宋九别把夹层里那半块牌子给人看。",
    }
    itself = {"code": "2.goal.1", "quote": "人都撤下来", "fact": "大潮早到，人都撤下来", "rewrite": "大潮早到，人撤了一半。"}
    asked: list[str] = []
    answers = iter([{"conflicts": [leak, itself]}, {"conflicts": []}])

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return next(answers), []

    volumes, notes = asyncio.run(agree_volumes(PROJECT, {"mystery_answers": ANSWERS}, VOLUMES, completion))
    assert "怎样揭开：宋九在他案头的牌匣里看见，两半对上" in asked[0], "where and how it comes out is part of the plan"
    assert "第 17 章才揭开：另外半块潮牌在谁手里？答案：在韩敬斋手里" in asked[0] and "第1卷是第 1-15 章；第2卷是第 16-30 章" in asked[0]
    assert "- 韩敬斋｜瞒着：签字改过死亡人数" in asked[0]
    assert "不得提前揭开" not in asked[0], "what a volume forbids is no statement"
    assert volumes[0]["character_arcs"] == [leak["rewrite"]] and volumes[0]["must_avoid"] == VOLUMES[0]["must_avoid"]
    assert volumes[1] == VOLUMES[1], "a line is no proof against itself"
    assert len(asked) == 2 and "只叫宋九别把夹层里那半块牌子给人看" in asked[1] and "有 1 处漏了底" in notes[0]
    assert VOLUMES[0]["character_arcs"][0].endswith("在韩敬斋手里。"), "the plan handed in is not touched"


def test_what_the_reading_moves_to_another_day_stands_among_that_day():
    """崔守拙开口 went from 八月十七夜 to 七月下旬 and stood behind 八月十五; the list of answers left 第24章 in the story."""
    volume = {
        "title": "午时大潮", "chapter_count": 30, "time_span": "定波七年七月初一至定波七年八月二十",
        "turning_points": ["七月初，裴让之出示抄件。", "孟川当场交出实测。", "八月十五，廖三上门。", "八月十七夜，崔守拙交出半块牌。", "八月十八，大潮早到。"],
    }
    moved = {
        "code": "1.turning_points.4", "quote": "八月十七夜，崔守拙交出半块牌", "fact": "第 17 章才揭开：另外半块潮牌在谁手里？",
        "rewrite": "七月下旬，崔守拙交出半块牌，周怀安已在第17章被扣问。",
    }

    async def completion(_settings, _messages, **_options):
        return {"conflicts": [moved]}, []

    [fixed], _notes = asyncio.run(agree_volumes(PROJECT, {"mystery_answers": ANSWERS}, [volume], completion))
    assert fixed["turning_points"] == [
        "七月初，裴让之出示抄件。", "孟川当场交出实测。", "七月下旬，崔守拙交出半块牌，周怀安已被扣问。", "八月十五，廖三上门。", "八月十八，大潮早到。",
    ]


def test_a_chapter_number_taken_out_leaves_no_loose_comma():
    volume = {"chapter_count": 30, "time_span": "定波七年七月初一至八月二十", "turning_points": ["七月中，钟四娘带盐户作证。"]}
    late = {
        "code": "1.turning_points.1", "quote": "七月中，钟四娘带盐户作证", "fact": "第 17 章才揭开：另外半块潮牌在谁手里？",
        "rewrite": "到第24章，钟四娘带盐户当众作证。",
    }

    async def completion(_settings, _messages, **_options):
        return {"conflicts": [late]}, []

    [fixed], _notes = asyncio.run(agree_volumes(PROJECT, {"mystery_answers": ANSWERS}, [volume], completion))
    assert fixed["turning_points"] == ["钟四娘带盐户当众作证。"]


def test_a_long_book_is_read_a_few_volumes_at_a_time():
    asked: list[str] = []
    many = [{"chapter_start": 10 * n + 1, "chapter_end": 10 * n + 10, "goal": f"第{n + 1}件事做成。"} for n in range(6)]

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        code = "6.goal.1" if len(asked) == 2 else "none"
        return {"conflicts": [{"code": code, "quote": "第6件事做成", "fact": "第5件事做成", "rewrite": "第6件事只做成一半。"}]}, []

    volumes, _notes = asyncio.run(agree_volumes(PROJECT, {"mystery_answers": []}, many, completion))
    assert [code for code, _label, _text in volume_rows(many)][:2] == ["1.goal.1", "2.goal.1"]
    assert "[4.goal.1]" in asked[0] and "[5.goal.1]" not in asked[0]
    assert "[3.goal.1]" not in asked[1] and "[4.goal.1]" in asked[1] and "[6.goal.1]" in asked[1]
    assert volumes[5]["goal"] == "第6件事只做成一半。" and volumes[4] == many[4]

    async def broken(*_args, **_options):
        raise RuntimeError("524")

    same, notes = asyncio.run(agree_volumes(PROJECT, {"mystery_answers": []}, many, broken))
    assert same == many and "没有连起来核对" in notes[0]


def test_the_volumes_are_read_as_the_director_hands_them_over():
    """Before the plan is saved a volume knows only how many chapters it has: the reading was skipped without a word."""
    asked: list[str] = []
    fresh = [
        {"chapter_count": 15, "goal": "还清四十贯。", "time_span": "定波七年五月初三至六月三十。"},
        {"chapter_count": 15, "goal": "敲鼓示警。", "time_span": "定波七年七月初一至八月二十。"},
    ]
    wrong = {"code": "1.goal.1", "quote": "还清四十贯", "fact": "定波七年五月初三至六月三十，前后 57 天", "rewrite": "先还上十贯，余下的廖三肯等。"}

    async def completion(_settings, messages, **_options):
        asked.append(messages[-1]["content"])
        return {"conflicts": [wrong] if len(asked) == 1 else []}, []

    volumes, notes = asyncio.run(agree_volumes(PROJECT, {"mystery_answers": ANSWERS}, fresh, completion))
    assert "（第1卷是第 1-15 章，定波七年五月初三至六月三十，前后 57 天；第2卷是第 16-30 章，定波七年七月初一至八月二十，前后 49 天）" in asked[0]
    assert "第 18 章（大约七月初八）才揭开" in asked[0] and len(asked) == 2, "volumes count in days"
    assert "【前面几遍已经改过的" not in asked[0] and "目标“还清四十贯。”改成了“先还上十贯，余下的廖三肯等。”，因为：" in asked[1]
    assert volumes[0]["goal"] == "先还上十贯，余下的廖三肯等。" and "chapter_start" not in volumes[0] and "1 处" in notes[0]
    assert "不知道每一卷有几章" in asyncio.run(agree_volumes(PROJECT, {}, [{"goal": "还清四十贯。"}], completion))[1][0]


def test_a_culprit_of_two_answers_is_punished_once():
    fates = [(["周怀安"], "周怀安被革去书手，杖后刺配。"), (["周怀安"], "周怀安交出藏页，革去书手，杖后刺配。"), (["冯七"], "")]
    assert with_fates("大潮早到。宋九留在潮房。", fates) == "大潮早到。周怀安交出藏页，革去书手，杖后刺配。冯七为自己做过的事受到追究。宋九留在潮房。"


def test_the_director_reads_cards_before_the_volumes_and_volumes_before_the_plan(monkeypatch):
    order: list[str] = []
    saved = {"project": {
        "id": "p", "settings": {}, "narrative": {"target_chapters": 4, "ending_direction": "韩敬斋的弟弟被拿问"}, "production_spec": "有人推了宋九",
        "characters": CAST, "planning": {}, "chapters": [],
    }}

    def step(name, answer):
        async def run(*args):
            order.append(name)
            return answer(*args), []
        return run

    def keep(_id, project, reason):
        saved["project"] = project
        return project

    async def heard(_project, bible, volumes):
        order.append("questions")
        return bible, volumes, []

    ctx = SimpleNamespace(
        store=SimpleNamespace(get=lambda _id: saved["project"], save=keep), director_question_plan=heard,
        director_affair=step("affair", lambda _project: {"past": "旧事", "answers": ANSWERS, "silence": "塘工见水比鼓早，只当敲鼓的打了瞌睡，从来没有人报上去。"}),
        director_master_bible=step("bible", lambda _project, _instruction, affair: {"mystery_answers": affair["answers"]}),
        director_card_answers=step("cards", lambda project, bible: {
            "characters": [*project["characters"], {"id": "4", "name": bible["mystery_answers"][0]["newcomers"][0]["name"]}],
        }),
        director_voices=step("voices", lambda project, free: [{**card, "voice": f"{len(free)} 个人里的一个"} for card in project["characters"]]),
        director_scales=step("table", lambda _project: {"title": "尺度", "source": "scales", "content": "短工一天：八十文"}),
        director_master_contract=step("contract", lambda project, *_args: {"title": "、".join(item["name"] for item in project["characters"])}),
        director_master_volume_core=step("core", lambda *_args: {"goal": "量满十五天", "synopsis": "漏了底"}),
        director_master_volume_details=step("details", lambda *_args: {}),
        director_agree_volumes=step("volumes", lambda _project, _bible, volumes, _fresh: [{**volume, "synopsis": "没有漏底"} for volume in volumes]),
        _save_director_task=lambda task, *_args: task, _director_event=lambda *_args: None, _director_full_outline=lambda volumes: volumes[0]["synopsis"],
        register=lambda *functions: found.update({function.__name__: function for function in functions}),
        **dict.fromkeys(("director_plan_chapter_route", "director_read_routes", "director_volume_beats", "_record_planning_debt")),
    )
    found: dict = {}
    for name in ("validate_director_volume_expansion", "validate_master_result"):
        monkeypatch.setattr(master, name, lambda *_args: None)
    monkeypatch.setattr(master, "normalize_master_plan", lambda raw, _target: {
        "master": {"full_outline": raw["full_outline"], "ending_state": "周怀安刺配"}, "volumes": raw["volumes"],
    })
    master.install(ctx)
    for card in CAST:
        card["voice"] = "短句，不解释。"
    seeds = [{"name": card["name"], "voice": card["voice"]} for card in CAST]
    task = asyncio.run(found["_run_master_phase"]({"project_id": "p", "seed_character_cards": seeds}, {"preferred_volume_count": 1}))
    assert order == ["table", "affair", "bible", "cards", "voices", "contract", "core", "details", "questions", "volumes"], "whoever plans a debt knows what a day's work brings"
    assert [item["content"][:8] for item in saved["project"]["world_entries"]] == ["短工一天：八十文", "塘工见水比鼓早，"], "every chapter knows why nobody speaks of it"
    assert [item["name"] for item in saved["project"]["characters"]] == ["孟川", "韩敬斋", "裴让之", "周怀安"]
    assert saved["project"]["planning"]["volumes"][0]["synopsis"] == saved["project"]["outline"] == "没有漏底"
    assert task["cards_agreed"] and task["volumes_agreed"] and task["plan_heard"] and task["phase"] == "volumes"
    assert saved["project"]["narrative"] == {"target_chapters": 4, "ending_direction": "周怀安刺配"}, "what the first step guessed is gone"
    order.clear()
    saved["project"].update(planning={}, characters=CAST, chapters=[{"content": "雨停了。"}])
    asyncio.run(found["_run_master_phase"]({"project_id": "p", "seed_character_cards": seeds}, {"preferred_volume_count": 1}))
    assert "contract" in order and "voices" not in order, "the reader has heard them already"
