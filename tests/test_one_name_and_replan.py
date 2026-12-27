"""The routes ahead follow the book, the lead keeps his name, and what is told of the past is read against the past."""
from __future__ import annotations

import asyncio

import pytest

import app.director.service as director_runtime
from app.api import container
from app.planning.carried import STILL_OWED
from app.planning.plan_facts import check_plan_facts, plan_facts_events
from app.planning.rolling_replan import rolling_replan
from app.planning.route_validation import _audit_route_checkpoint_prefix, route_issues
from app.planning.whole_route import WHOLE_ROUTE_SCHEMA, shown
from app.review.focused_critics import changed_callbacks
from app.storage.schema.project import ensure_project_defaults
from app.story.chapter_boundary import last_lines, opening_note
from app.story.core_facts import chapter_core_facts, core_facts, render_core_facts
from app.story.lead_names import former_name, identity_fact, keep_name, narrated_name, naming_line, other_names, strangers_line
from app.story.recalls import past_days, render_recalls
from app.writing.context_builder import build_prompt
from tests.test_round3_runtime_director import BODY, _install_fakes, _start, _three_chapter_project, store  # noqa: F401

ROUTES = (
    ("第十九份回执", "宋九用左手抄完第十九份回执，把潮簿缺页的事压在心里，向赵五要到了旧册的借条。",
     "赵五卡着借条不给，宋九只能拿自己的工钱去押。", "赵五收了工钱，却把借条写成了他欠下的账。", "借条背面露出半个朱印。"),
    ("塘上的绳结", "宋九到宇字塘头找钟四娘，用两担盐的水位换来她肯让他看绳结。",
     "盐户围着他骂官府的人，钟四娘只给他一炷香。", "钟四娘解下腰间的麻绳，一个结一个结数给他听。", "绳子最末一个结是新打的。"),
    ("望潮台的夜", "宋九夜里登上望潮台，和豆子轮流量水，记下头一组连续的刻度。",
     "崔守拙守着台门不放人，豆子在暗处看不清台阶。", "崔守拙把灯从台口移开，没有拦他。", "第三刻的水位比昨夜高出一指。"),
    ("巡使的名册", "裴让之把宋九叫进巡使院，叫他当面写出潮房这个月的出入。",
     "宋九右手写不了字，左手的字迹和旧册对不上。", "裴让之收走那页字，留下他的腰牌。", "腰牌背后刻着一个他不认得的号。"),
)


def _planned() -> dict:
    """Four sound routes, each with the line the program adds for what its beat still asks."""
    routes = [
        {"id": f"r{number}", "number": number, "title": title, "goal": goal, "conflict": conflict, "turning_point": turn,
         "ending_hook": hook, "must_avoid": ["不写大潮当天"],
         "must_keep": ["宋九只能用左手写字", "廖三六月三十来收账", "豆子夜里看不见", f"{STILL_OWED}宋九把工钱的去处告诉豆子"]}
        for number, (title, goal, conflict, turn, hook) in enumerate(ROUTES, 1)
    ]
    people = ("宋九", "钟四娘", "崔守拙", "赵五", "裴让之", "豆子", "廖三")
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "genre": "历史架空小说",
        "settings": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
        "characters": [{"id": name, "name": name, "role": "人物"} for name in people],
        "chapters": [
            {"id": f"c{route['number']}", "title": route["title"], "route": dict(route), "route_id": route["id"], "volume_id": "v1",
             "content": "已经写好的正文。" if route["number"] == 1 else ""}
            for route in routes
        ],
        "planning": {"volumes": [{
            "id": "v1", "number": 1, "title": "上", "chapter_start": 1, "chapter_end": 4, "goal": "宋九查清缺页", "conflict": "没有人肯说",
            "beats": [
                {"number": number, "date": f"定波七年五月初{day}", "event": ROUTES[number - 1][1], "turns": [], "duties": []}
                for number, day in enumerate("二三四五", 1)
            ],
            "chapters": routes,
        }]},
    })


# -- the routes ahead --------------------------------------------------------

def test_the_programs_own_line_does_not_make_a_route_unsound():
    project = _planned()
    volume = project["planning"]["volumes"][0]
    assert len(volume["chapters"][0]["must_keep"]) == 4
    assert route_issues(project, volume, volume["chapters"]) == [""] * 4
    assert _audit_route_checkpoint_prefix(project, volume, volume["chapters"]) == (4, ""), "a resumed run keeps the volume"
    crowded = [{**volume["chapters"][0], "must_keep": ["一件事", "二件事", "三件事", "四件事"]}, *volume["chapters"][1:]]
    issues = route_issues(project, volume, crowded)
    assert issues[0] and issues[1:] == [""] * 3, "a fault in one route does not hide the others"


FACT = "赵五收下宋九押出去的工钱，写了一张欠账的借条，借条上有一个号"


def _written() -> dict:
    """The same routes behind a first chapter that is told and booked."""
    project = _planned()
    project["chapters"][0]["summary"] = f"{FACT}。宋九到塘上找过钟四娘，看过她腰间的麻绳。"
    return project


NEEDED = [{"chapter": number, "page": "", "why": "", "verdict": "change", "lines": []} for number in range(2, 5)]


def _replan(changes: list[dict], project: dict | None = None, second=NEEDED, pages: list | None = None) -> tuple[dict, dict]:
    """The planner reports ``changes``; ``second`` is what the reader with the chapters before him answers."""
    async def completion(_settings, messages, *, schema=None, **_options):
        if schema is not WHOLE_ROUTE_SCHEMA:
            return {"conflicts": changes}, []
        if pages is not None:
            pages.append(messages[1]["content"])
        if isinstance(second, Exception):
            raise second
        return {"chapters": second}, []

    return asyncio.run(rolling_replan(project or _written(), 0, {}, completion, window=3))


def test_every_proposal_stands_or_falls_alone():
    seen = "宋九到塘上找过钟四娘，看过她腰间的麻绳"
    updated, report = _replan([
        {"code": "2.conflict", "quote": "盐户围着他骂官府的人", "fact": FACT, "rewrite": "盐户听说他押了工钱，围着他要一起算账，钟四娘只给他一炷香。"},
        {"code": "3.goal", "quote": ROUTES[2][1], "fact": seen, "rewrite": ROUTES[1][1]},
        {"code": "3.turning_point", "quote": ROUTES[2][3], "fact": seen, "rewrite": ROUTES[1][3]},
        {"code": "4.ending_hook", "quote": "刻着一个他不认得的号", "fact": FACT, "rewrite": "腰牌背后刻着借条上的那个号。"},
    ])
    assert [item["chapter"] for item in report["changes"]] == [2, 4]
    assert updated["chapters"][1]["route"]["conflict"].startswith("盐户听说")
    assert updated["chapters"][2]["route"]["goal"] == ROUTES[2][1]
    assert updated["planning"]["volumes"][0]["chapters"][3]["ending_hook"] == "腰牌背后刻着借条上的那个号。"
    assert len(report["warnings"]) == 1 and report["warnings"][0].startswith("第3章的路线调整没有通过校验，已保留原路线：")


def test_a_route_changes_only_where_the_written_text_no_longer_lets_it_stand():
    goal, turn = ROUTES[1][1], ROUTES[2][3]
    kept = {
        "没有这样一句正文": {"code": "2.goal", "quote": "两担盐的水位", "fact": "钟四娘已经把麻绳交给了巡使院", "rewrite": goal.replace("两担盐的水位", "巡使院的一句话")},
        "那一句说的是别的事": {"code": "2.goal", "quote": "两担盐的水位", "fact": FACT, "rewrite": goal.replace("两担盐的水位", "半夜的潮时")},
        "为顺口整行重写": {"code": "2.goal", "quote": "到宇字塘头", "fact": FACT, "rewrite": "宋九押掉工钱以后，拿着借条上的号上塘打听，想弄清楚是谁先欠下的账。"},
        "正文还没写到就删掉": {"code": "3.turning_point", "quote": "，没有拦他", "fact": FACT, "rewrite": turn.replace("，没有拦他", "")},
        "只说了改哪一行": {"code": "3.goal", "quote": "", "fact": FACT, "rewrite": "宋九拿着借条上的号上塘。"},
        "原来的字一个没错，只在前头添一趟差事": {"code": "2.goal", "quote": "宋九到宇字塘头", "fact": FACT, "rewrite": f"宋九先找赵五赎回借条，再{goal.removeprefix('宋九')}"},
    }
    for why, change in kept.items():
        updated, report = _replan([change])
        assert not report["changes"] and updated["chapters"][1]["route"]["goal"] == goal, why
        assert updated["chapters"][2]["route"]["turning_point"] == turn, why
    updated, report = _replan([{
        "code": "2.goal", "quote": "换来她肯让他看绳结", "fact": "宋九到塘上找过钟四娘，看过她腰间的麻绳",
        "rewrite": "宋九到宇字塘头找钟四娘，用两担盐的水位换来她把上回看过的麻绳解下来，一个结一个结说给他听。",
    }])
    assert updated["chapters"][1]["route"]["goal"] == "宋九到宇字塘头找钟四娘，用两担盐的水位换来她把上回看过的麻绳解下来，一个结一个结说给他听。"
    assert report["changes"][0]["reason"] == "正文：宋九到塘上找过钟四娘，看过她腰间的麻绳"


NOTE = "赵五托人告诉宋九，六月初六他在茶棚等着收借条上的钱"
PAGE = "赵五托人带话：“六月初六他在茶棚等，你不去，他就上塘找你。”宋九把话记下。"
MOVED = [
    {"code": "2.goal", "quote": "到宇字塘头找钟四娘", "fact": NOTE, "rewrite": ROUTES[1][1].replace("到宇字塘头找钟四娘", "在茶棚见赵五和钟四娘")},
    {"code": "2.conflict", "quote": "盐户围着他骂官府的人", "fact": NOTE, "rewrite": ROUTES[1][2].replace("盐户围着他骂官府的人", "赵五在茶棚围着他要钱")},
]


def _noted_short() -> dict:
    """The note of the first chapter kept half of what the messenger said."""
    project = _planned()
    project["settings"]["context_budget"] = 64000
    project["chapters"][0].update(summary=NOTE, content=PAGE)
    return project


def test_a_note_that_kept_half_a_sentence_moves_no_route():
    """六月三十他在赌坊等，人不到，他上门: the note had only the first half, and the route went to the gambling house."""
    pages: list[str] = []
    updated, report = _replan(MOVED, _noted_short(), [{
        "chapter": 2, "page": "你不去，他就上塘找你", "why": "等不到人就上塘来，在塘头见他照样走得通", "verdict": "keep", "lines": [],
    }], pages)
    assert PAGE in pages[0] and pages[0].index(PAGE) < pages[0].index("【后面几章的路线】")
    assert f"[2.must_keep.2] 必须写到2：廖三六月三十来收账\n" in pages[0] and f"理由是「{NOTE}」" in pages[0]
    assert "[3.goal]" not in pages[0], "only the routes somebody wants to change"
    assert not report["changes"] and updated["chapters"][1]["route"]["goal"] == ROUTES[1][1]
    assert report["kept"] == [{"chapter": 2, "why": "等不到人就上塘来，在塘头见他照样走得通"}]


def test_a_route_that_gives_way_moves_as_one_piece():
    """Goal and resistance were in the gambling house, and at the end he walked down the office stairs."""
    updated, report = _replan(MOVED, _noted_short(), [{"chapter": 2, "page": "", "why": "", "verdict": "change", "lines": [
        {"code": "2.ending_hook", "rewrite": "绳子最末一个结是新打的，她把它留在茶棚的桌上。"},
        {"code": "[2.must_keep.2]", "rewrite": "必须写到2：廖三六月三十到茶棚来收账"},
        {"code": "2.turning_point", "rewrite": "赵五忽然不要钱了，请他们两个喝茶，说起当年的事。"},
        {"code": "2.must_keep.9", "rewrite": "没有这一条"},
        {"code": "3.goal", "rewrite": "别的章"},
    ]}])
    route = updated["chapters"][1]["route"]
    assert "在茶棚见赵五" in route["goal"] and route["ending_hook"].endswith("她把它留在茶棚的桌上。")
    assert route["must_keep"][:3] == ["宋九只能用左手写字", "廖三六月三十到茶棚来收账", "豆子夜里看不见"]
    assert route["turning_point"] == ROUTES[1][3], "a line that has nothing left of the old one is another plan"
    assert updated["planning"]["volumes"][0]["chapters"][1]["must_keep"] == route["must_keep"]
    assert updated["chapters"][2]["route"]["goal"] == ROUTES[2][1]
    assert shown(report["changes"]) == "第2章（目标、阻力、章末、必须写到2）"


@pytest.mark.parametrize("second", [ValueError("没有答成"), [], [{"chapter": 3, "verdict": "change", "lines": []}]])
def test_without_an_answer_the_routes_stay(second):
    updated, report = _replan(MOVED, _noted_short(), second)
    assert not report["changes"] and updated["chapters"][1]["route"]["conflict"] == ROUTES[1][2]
    assert ("没有核对成" in "".join(report["warnings"])) is isinstance(second, Exception)


def test_the_planner_sees_the_routes_line_by_line():
    seen = []

    async def completion(_settings, messages, **_options):
        seen.extend(message["content"] for message in messages)
        return {"conflicts": []}, []

    updated, report = asyncio.run(rolling_replan(_written(), 0, {}, completion, window=3))
    assert not report["changes"] and updated["chapters"][1]["route"]["goal"] == ROUTES[1][1]
    assert "没有写到不等于没有" in seen[0] and "conflicts 就返回空数组" in seen[0]
    assert f"第2章《{ROUTES[1][0]}》\n[2.goal] 第2章目标：{ROUTES[1][1]}\n[2.conflict] 第2章阻力：{ROUTES[1][2]}" in seen[1]
    assert seen[1].index("【实际已经发生】") < seen[1].index("【后面几章的路线】") < seen[1].index("[4.ending_hook]")


# -- a planned visit ---------------------------------------------------------

VISIT = {
    "goal": "宋九当众逼赵五认下手印", "conflict": "廖三带人堵门，当众念出数目",
    "scenes": [
        {"when": "清晨", "place": "潮房门口", "want": "宋九想交差", "obstacle": "廖三当众念四十贯", "choice": "宋九不躲", "outcome": "廖三答应当众对手印"},
        {"when": "午后", "place": "潮房门口", "want": "宋九想留底", "obstacle": "廖三只说字据在手", "choice": "宋九应下期限", "outcome": "廖三收好借据离开"},
    ],
}


def _check(fact: str, rewrite: str) -> dict:
    project = _planned()
    project["chapters"][0]["memory"] = {"facts": [fact]}
    project["story_facts"] = []

    async def completion(_settings, messages, **_options):
        assert fact in messages[1]["content"]
        return {"conflicts": [
            {"code": code, "quote": quote, "fact": fact, "rewrite": rewrite.format(text)}
            for code, quote, text in (
                ("conflict", "廖三带人堵门，当众念出数目", "自己把数目念给众人听"),
                ("scene1.obstacle", "廖三当众念四十贯", "被围观的人起哄"),
                ("scene1.outcome", "廖三答应当众对手印", "把手印当众对过"),
                ("scene2.want", "宋九想留底", "想把抄件留在手里"),
            )
        ]}, []

    return asyncio.run(check_plan_facts(project, 1, VISIT, completion))


@pytest.fixture()
def settled(monkeypatch):
    """The facts of the chapter as the check shows them."""
    from app.planning import plan_facts

    facts = {"text": ""}
    monkeypatch.setattr(plan_facts, "render_settled", lambda *_a, **_k: facts["text"])
    return facts


@pytest.mark.parametrize(("fact", "rewrite", "stays"), [
    ("廖三说六月三十来收四十贯，字据在他手里", "宋九{}", True),       # his habit is no reason to stay away
    ("廖三昨夜被巡使押进牢里，还没有放出来", "宋九{}", False),       # this is one
    ("拿着四十贯字据来要账的是赵五", "赵五{}", False),               # somebody else in his place
])
def test_a_planned_visit_is_struck_only_with_a_reason(settled, fact, rewrite, stays):
    settled["text"] = fact
    plan = _check(fact, rewrite)
    assert ("廖三" in plan["conflict"]) is stays and ("廖三" in plan["scenes"][0]["outcome"]) is stays
    assert plan["review"]["facts_needed"] == (["廖三"] if stays else [])
    told = " ".join(message for message, _level in plan_facts_events(plan["review"], 2))
    assert ("让廖三从这一章里消失" in told) is stays
    # A line without him is corrected either way.
    assert plan["scenes"][1]["want"].endswith("想把抄件留在手里")


# -- what the draft says of earlier days ----------------------------------------

RECALLS = (
    "R1 [P2-S1] 原来那天翻他桌屉的就是赵五。\n  第3章原文：“孙贵蹲在他案前，桌屉拉出半截。”\n  第1章原文：“赵五把回执推过来。”\n"
    "R2 [P4-S2] 他想起崔守拙说过的话。\n  第2章原文：“崔守拙说，初十以后别来。”\n"
    "R3 [P5-S1] 前几天的风也这样大。\n  第1章讲过：起风"
)


def test_a_callback_that_names_the_wrong_person_is_a_finding():
    answer = {"recall_status": [
        {"id": "r1", "draft_says": "赵五翻的桌屉", "source_says": "孙贵蹲在案前，桌屉拉出半截", "status": "different"},
        {"id": "R2", "draft_says": "崔守拙说过话", "source_says": "崔守拙说初十以后别来", "status": "same"},
        {"id": "R3", "draft_says": "风大", "source_says": "没有写风", "status": "different"},
        {"id": "R9", "draft_says": "编出来的", "source_says": "没有这一条", "status": "different"},
        "乱写的一行",
    ]}
    found = changed_callbacks(answer, {"recalls": RECALLS})
    assert len(found) == 1, "R3 has no passage of prose it could contradict and R9 was never asked"
    assert found[0]["evidence_ids"] == ["P2-S1"] and found[0]["checker"] == "facts" and found[0]["severity"] == "medium"
    assert "赵五翻的桌屉" in found[0]["message"] and found[0]["authority_evidence"].startswith("第3章原文")
    assert changed_callbacks({}, {"recalls": RECALLS}) == [] == changed_callbacks(answer, {})


def test_a_day_the_book_has_told_of_counts_as_a_callback():
    project = _planned()
    for chapter, date in zip(project["chapters"], ("定波七年五月初二", "定波七年五月初六", "", "")):
        chapter["story_date"] = date
    project["chapters"][0]["content"] = "五月初二，赵五把第十九份回执推过来，叫宋九天黑以前抄完。"
    assert past_days(project, 1) == {"五月初二"}
    notes = render_recalls(project, 1, "宋九坐下磨墨。\n\n五月初二赵五推来的那份回执还压在砚台底下。\n\n他抬头看了看天。")
    assert notes.startswith("R1 [") and "第1章原文" in notes and "五月初二赵五推来" in notes


# -- how a chapter ends -------------------------------------------------------------

def test_the_writer_sees_how_the_last_chapters_ended():
    project = _planned()
    project["chapters"][0]["content"] = "他把纸折好。“六月三十。”赵五说。\n\n他起身关了窗，灯还亮着，一寸没挪。"
    project["chapters"][1]["content"] = "塘埂上没有人。“你查你的，我要我的数。”"
    assert last_lines(project, 2) == [(1, "他起身关了窗，灯还亮着，一寸没挪。"), (2, "“你查你的，我要我的数。”")]
    assert last_lines(project, 0) == [] and last_lines(project, 1, chars=5) == [(1, "一寸没挪。")]
    text = "\n".join(item["content"] for item in build_prompt(project, {"mode": "draft", "chapter_id": "c3"}).messages)
    assert "第1章「他起身关了窗，灯还亮着，一寸没挪。」；第2章「“你查你的，我要我的数。”」。这一章换一种停法" in text
    assert "章末结果写出来就停笔" in text and "人物心里：" in text


def test_chapters_do_not_all_begin_with_the_calendar():
    """Twelve chapters out of fifteen began 五月初十清早，……: the day has to be told, but not first."""
    def book(*openings):
        return {"chapters": [{"content": f"{line}\n\n他坐下磨墨。"} for line in [*openings, ""]]}

    dated = ("五月初十清早，宋九把最后一页回执抄完。", "封条是从中间撕开的，纸断成两截。", "天刚亮透，潮房里已经有墨味。")
    note = opening_note(book(*dated), 3)
    assert "都是先报日子、时辰再开场" in note and "第2章「封条是从中间撕开的" in note and "第一句不报日子" in note
    other = opening_note(book("“你敢照实抄？”", dated[0], dated[1]), 3)
    assert "先报日子" not in other and other.endswith("这一章换一种开法。")
    again = opening_note(book("“你敢照实抄？”", dated[1], dated[0]), 3)
    assert again.startswith("上一章是先报日子、时辰再开场") and "第一句不报日子" in again, "not twice in a row"
    assert opening_note(book(dated[0]), 1) == "", "one chapter makes no habit"
    for line in ("五月廿三辰时，宋九到闸口时", "第三天夜里，风停了", "十六日傍晚", "次日清晨", "清早，窗纸刚透白", "六月初二清早"):
        assert "都是先报日子" in opening_note(book(line, line), 2), line
    for line in ("孟川是被水声弄醒的。", "一滴水落下来。", "门闩抽到一半卡在槽里", "十个人站在塘上"):
        assert "都是先报日子" not in opening_note(book(line, line), 2), line


# -- a lead with two names --------------------------------------------------------

def _two_names(**extra) -> dict:
    return ensure_project_defaults({
        "id": "p", "title": "潮信", "premise": "水文观测员孟川醒来时成了潮房书手宋九，原来的宋九是被人推下望潮台的。",
        "settings": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
        "characters": [
            {"id": "a", "name": "孟川", "aliases": ["宋九", "潮房书手"], "role": "主角", "importance": "main"},
            {"id": "b", "name": "钟四娘", "aliases": ["四娘"], "role": "段长"},
        ],
        "chapters": [
            {"id": "c1", "title": "一", "content": "孟川把笔放下。孟川没有动。孟川看着赵五。“宋九，还不抄？”"},
            {"id": "c2", "title": "二", "content": ""},
        ],
        "planning": {"master": {"core_facts": [
            {"line": "大潮会早来一个时辰", "wrong": "官历是准的", "secret": False}, {"line": "宇字塘是人掘开的", "wrong": "潮水冲开的", "secret": False},
        ]}},
        **extra,
    })


def test_whoever_knew_the_former_man_knows_the_lead():
    project = _two_names()
    assert other_names(project) == ["宋九"] and former_name(project) == "宋九"
    facts = core_facts(project)
    assert [item["line"][:4] for item in facts] == ["大潮会早", identity_fact(project)["line"][:4], "宇字塘是"]
    assert "以前就认得宋九的人见了他都认得" in render_core_facts(project, 1)
    assert any("以前就认得宋九的人" in line for line in chapter_core_facts(project, "他在案前抄历。", 2))
    # An alias somebody took for himself, or a lead with one name, has no acquaintances to inherit.
    alias = _two_names(premise="孟川化名宋九进了潮房。")
    assert other_names(alias) == ["宋九"] and former_name(alias) == "" and identity_fact(alias) is None
    single = _two_names(characters=[{"id": "a", "name": "宋九", "role": "主角"}], premise="书手宋九在潮房抄了三年历。")
    assert identity_fact(single) is None and len(core_facts(single)) == 2
    # The card may carry the name of the man he has become; the strangers are strangers all the same.
    card = _two_names(characters=[{"id": "a", "name": "宋九", "role": "主角"}])
    assert "以前就认得宋九的人" in identity_fact(card)["line"] and "头一次见到的人" in strangers_line(card)


def test_the_narration_keeps_the_name_it_began_with():
    project = _two_names()
    assert narrated_name(project, 1) == "孟川" and "一直用“孟川”" in naming_line(project, 1)
    draft = "宋九推门进去。宋九的右手还肿着。“宋九，过来。”赵五说。原来的宋九是被推下来的。他叫宋九，册上也写着宋九。宋九没有应声。"
    text, other, places = keep_name(project, 1, draft)
    assert (other, places) == ("宋九", 3)
    assert text == (
        "孟川推门进去。孟川的右手还肿着。“宋九，过来。”赵五说。原来的宋九是被推下来的。他叫宋九，册上也写着宋九。孟川没有应声。"
    )
    assert keep_name(project, 1, text) == (text, "", 0)
    # The book goes on as it was told so far, whatever stands on the card.
    project["chapters"][0]["content"] = "宋九把笔放下。宋九没有动。宋九看着赵五。"
    assert narrated_name(project, 1) == "宋九" and keep_name(project, 1, draft) == (draft, "", 0)


def test_the_author_and_the_point_of_view_come_first():
    project = _two_names(narrative={"pov": "first"})
    assert naming_line(project, 1) == "" and keep_name(project, 1, "宋九来了。宋九坐下。宋九走了。")[1] == ""
    project = _two_names(premise="孟川醒来时成了书手宋九。叙述里一律叫他宋九。")
    assert naming_line(project, 1) == ""
    project = _two_names()
    project["chapters"][1]["plan"] = {"pov_character": "钟四娘"}
    assert naming_line(project, 1) == "", "to her he is 宋九"


def test_the_writer_is_told_the_name():
    project = _two_names()
    built = build_prompt(project, {"mode": "draft", "chapter_id": project["chapters"][1]["id"]})
    assert "叙述里怎么叫主角：一直用“孟川”" in built.messages[-1]["content"]


def test_every_scene_goes_on_with_his_name(monkeypatch, store):  # noqa: F811
    project = _three_chapter_project(store)
    project["genre"] = "都市悬疑"
    project["settings"].update(rolling_replan=False, dialogue_rehearsal="off", lookback_tools="off", scene_writing="always")
    project["premise"] = "许澄醒来时成了档案员周砚，原来的周砚已经死了。"
    project["characters"] = [{"id": "a", "name": "许澄", "aliases": ["周砚"], "role": "主角", "importance": "main"}]
    project = store.save(project["id"], project, reason="settings")
    prompts: list[str] = []

    async def structured(_settings, _messages, **_kwargs):
        return {"rewrites": []}, []

    _install_fakes(monkeypatch, lambda: "", structured)

    async def plan(_body):
        return {"goal": "拿到底册", "ending_hook": "证人留下", "scenes": [
            {"when": "清早", "place": "档案室", "want": "拿到底册", "obstacle": "柜子锁着", "choice": "撬锁", "outcome": "锁断了"},
            {"when": "午后", "place": "码头", "want": "找到证人", "obstacle": "船要开了", "choice": "跳上船", "outcome": "证人留下"},
        ]}

    async def stream(_settings, messages, *_args, **kwargs):
        prompts.append("\n".join(item["content"] for item in messages))
        # The first scene is told of him by his own name, all the others by the other one.
        yield BODY if len(prompts) == 1 else BODY.replace("许澄", "周砚") + "\n\n“周砚，你来了。”"
        kwargs["outcome"].observe({"choices": [{"finish_reason": "stop"}]})

    monkeypatch.setattr(container, "chapter_plan", plan)
    monkeypatch.setattr(director_runtime, "chat_stream", stream)
    task_id = _start(store, project)
    asyncio.run(container._run_auto_director(task_id))

    task = store.get_director_task(task_id)
    assert task["status"] == "completed", task.get("message")
    assert all("一直用“许澄”" in prompt for prompt in prompts)
    for chapter in store.get(project["id"])["chapters"]:
        assert "周砚" not in chapter["content"].replace("“周砚，你来了。”", "") and "许澄核对纸纹" in chapter["content"]
        assert "“周砚，你来了。”" in chapter["content"]
    assert any("叙述里把主角改叫成了“周砚”，已照前面各章改回 35 处" in item["message"] for item in task["events"])
