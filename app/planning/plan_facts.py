"""Check a chapter plan against what already happened, before any prose exists.

Routes are planned long before the chapters in front of them are written.
When one of those chapters hands over a key early or seals a letter into a
wall, the plan still asks for the old step.  The writer follows the plan, the
critics fail the chapter for it, and no revision can help.  One short call
compares the plan with the settled facts instead.  The model has to quote both
sides; a line is changed only when both quotes really exist.

The same reading settles the figures the chapter is going to state for the
first time.  A writer who needs an old entry of the tide table in the middle
of a sentence makes one up, five hours from where the book's own sum puts it.
"""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from copy import deepcopy
from functools import reduce
from typing import Any

from app.llm.json_schemas import object_schema
from app.llm.providers import is_local_endpoint
from app.llm.structured_output import CHECK
from app.planning.another_hour import against_the_hour, at_another_hour, elsewhen, moved_alone, stopped_at
from app.planning.conflicts import CONFLICT_SCHEMA, accepted_conflicts
from app.planning.hours import missed_hours
from app.planning.opening import author_block
from app.planning.scenes import scene_beat
from app.planning.rolling_replan import route_is_locked
from app.planning.same_matter import Kept, laid_out, left_out
from app.planning.validation import _chinese_bigrams
from app.story.authority_text import OWN_SECRETS, render_lore, render_settled
from app.story.cast import in_full, named_in
from app.story.clock import clock_slips
from app.story.continuity_state import out_of_date
from app.story.core_facts import authors_words
from app.story.day_count import YESTERDAY, correct_day_counts, day_names
from app.story.evidence import verify_quote
from app.story.chapter_contract import still_to_learn
from app.story.fact_slips import slip_lines
from app.story.matters import chapter_day, yesterday_line
from app.story.own_plan import names_in_wish, naming_chars
from app.story.scene_days import names_in_scenes

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

SINGLE_FIELDS = (
    ("goal", "目标"), ("conflict", "阻力"), ("turning_point", "转折"), ("ending_hook", "章末结果"),
    ("time_location", "时间地点"), ("opening_beat", "开场"), ("key_choice", "关键选择"),
    ("stake", "办不成会怎样"),
    ("emotional_turn", "态度变化"),
)
LIST_FIELDS = (
    ("hard_facts", "fact", "不能写错的事实"), ("must_keep", "keep", "必须保持"),
    ("must_avoid", "avoid", "不能发生"), ("knowledge_limits", "limit", "谁还不知道"),
)
SCENE_FIELDS = (
    ("when", "时候"), ("place", "地点"), ("want", "想要"), ("obstacle", "受阻"), ("choice", "选择"), ("outcome", "结果"),
    ("by", "凭什么知道"), ("cost", "代价"), ("tells", "让读者弄明白"),
)
# So many corrected lines without a person who stood in them take him out of the chapter.
TAKEN_OUT = 3
# So many characters in a row are what the route has asked for: 午时初刻私记.
ROUTE_RUN, _HAN = 6, re.compile(r"[\u3400-\u9fff]+")
MAX_FIGURES = 4
# With so many pairs of characters in common a line says what the title says.
TITLE_PAIRS = 3
LORE_CHARS = 2400
_TEXT = {"type": "string"}
PLAN_FACTS_SCHEMA = object_schema({
    **CONFLICT_SCHEMA["properties"],
    "figures": {"type": "array", "maxItems": MAX_FIGURES, "items": object_schema({"what": _TEXT, "value": _TEXT, "sum": _TEXT})},
}, ["conflicts"])
# 午时初刻, 四十贯, 三十一人, 2.4: something a sum can be done with.
_NUMBER = re.compile(r"[0-9]+|[零一二两三四五六七八九十百千万半廿]+(?=[\u4e00-\u9fff])|[子丑寅卯辰巳午未申酉戌亥](?:时|初|正)")
# What somebody has said, as the plan has it, without the stop at its end.  An hour or a sum between such marks is nobody's words.
_SPOKEN = re.compile(r"“([^“”]{6,}?)[。！？…]*”")
_HOUR_OR_SUM = re.compile(r"[零一二两三四五六七八九十百千万半廿初正月日年时刻更点子丑寅卯辰巳午未申酉戌亥贯文两人第个，、]")
WORDS_LEFT = 4
# What keeps somebody from coming at all; "随后离开" ends every visit and is none of it.
_KEPT_AWAY = re.compile(
    r"死|身亡|丧命|断气|咽气|下葬|出殡|昏迷|失踪|逃走|逃离|被抓|被捕|押[进在走到送往回]|关[进在]|下狱|收监|入狱|锁在"
    r"|出城|离城|出海|回乡|动身|启程|上路|调走|搬走|搬离|人不在|不在(?:家|城|场|此地|本地)|(?:还没|没有|尚未|未)回来?|才回"
)
# 午时初刻那页, 七月初十那夜: something the plan names by its hour, its day or its number.  An hour alone is not looked
# for: what the calendar says and what the water does are two of them, and both are right.
_GOES_BY = re.compile(r"[今昨前当第]?[零一二两三四五六七八九十百千万半廿初月日年时刻更子丑寅卯辰巳午未申酉戌亥0-9]{2,}那一?[页行条张本册块天夜日回次笔格栏]")
_SCENE_CODE = re.compile(r"scene(\d+)\.")
_CERTAIN = re.compile(r"明白|断定|认定|料定|意识到|认出|看出|看破|识破|确认|坐实|想通|醒悟|知道")
# These come from the chapter route, which the author may have locked.
ROUTE_FIELDS = ("goal", "conflict", "turning_point", "ending_hook", "must_keep", "must_avoid")

PLAN_FACTS_SYSTEM = """你是长篇小说的连续性编辑。输入是截至上一章已经写定的事实，和一章还没有动笔的计划。找出计划里和事实直接冲突的行，把那一行改到不冲突。
只查这几种冲突：
1. 东西：计划让人交出、取走、打开、归还或拿到一件东西，而事实写明它已经不在此人手里、在别的地方，或者要先做某件事才拿得到；要交出、凑齐的钱和数目，已有的加上本章得到的不够数（写明差的从谁那里来，或者改成交不齐时怎么办）。
2. 做过的事：计划把前面已经发生的事当作头一回再安排一遍（再交一次、再发现一次、再揭穿一次、再定一次期限）。
3. 底和设定：计划把“不能写反的底”写反了（谁早谁晚、谁对谁错、差多少、一个数字指的是什么人、哪一年的什么事），把早先一件事的数目、死伤、留下的东西当成眼下这件事的，让人物做设定写明做不到的事，或者改了设定里的身份、数字、物件的来历和含义。
4. 知情：计划让人物用上他还不知道的事，或者忘了他已经知道的事；人物在这一章断定了一件事，前文和这一章都没有写他凭什么（这时 fact 抄计划里离它最近、他确实看见或拿到的那一句；改成写明他当场看见、听见、摸到的哪一样，凭的东西不够就改成起了疑心）。“凭什么知道”那一行写的东西，照设定和前文，他在那个地方、那个时候看不见、听不见，或者它告诉不了他那个结果，也报（这时 fact 抄设定或前文里写那个地方、那样东西、那条规矩的一句；改成他在那里看得见、听得见、又告诉得了他的一样，或者谁当场告诉他）。
5. 时间：计划的日期、早晚、还剩几天、第几夜、活计办到哪一步，和“日子、期限和没办完的事”里程序算好的对不上，或者和上一章结束的时间接不上；两章之间已经到期的事，计划当作还没有到期，或者没有交代那天的结果；新定的期限落在后面两章之间没人写的日子；一件长短有定数的事（一支香、一趟路、一锅水），从开始到计划说它还没有完，隔得比它该有的长短还久；几场连着写的，后一场碰上的钟点和前一场接不上。本章日期以程序给的为准，不要改早也不要改晚；改了一场的钟点，跟着它走的几行一起改。
6. 提前：计划把“留给后面各章的事”里写明的事在本章就做掉了（提前找到、提前拿到、提前说破、提前摊牌，或者那一章要点的账、要算的数、要忍住不说的话，在本章已经点过、算过、忍过一回）。改成只露出一点苗头，或者换成不碰那件事的一步；在本章到了期、躲不开的，只用半句写它来了、没有成、改到哪天，要紧的过程留给那一章。这时 fact 抄那一章的安排。“程序看出来的”点了名的场次，逐场照这一条查。
7. 两场一样：后一场查到、说破、争定的，前一场的结果里已经有了。把后一场改成承接前一场结果的下一步：人物拿着已经知道的去做一件新的事，碰上新的阻力。这时 code 写后一场的编号，fact 抄前一场的原话。
8. 话没有下文：前一场讲定了“到时候怎样，就怎么办”，后一场里那个情况来了，计划却没有写谁照着做，也没有写为什么不照做。在后一场的结果里补上：谁照做了，或者谁、为了什么放过了。这时 code 写后一场结果的编号，fact 抄前一场讲定它的原话。
不算冲突：计划安排在本章当场发生的变化（交出、打开、说破、反悔、赶到，本人把自己一直瞒着的事说出来）；计划让某人在这一章露面、开口、找上门（他的脾气、习惯和约好的日子，不等于他在别的日子不能来；事实写明他死了、走了、被关着、来不了，才算冲突）；“让读者弄明白”写着的事在场的人还不知道（那是给读者看的，视角人物心里清楚就行）；事实里没有提到的事；坏了、丢了、用完了的只是那一件，计划里用的是同一类的另一件（事实写着后来又有别的在用，或者是随处都有、坏了就换的东西）；写法可以更好。拿不准就不报。
改写要求：
- 只改冲突的部分，保留这一行原来要达到的目的和长短；目的已经达成过时，改成承接已有结果的下一步。
- 改过的那一场仍然要有人挡着、有人选择、有新的结果，不能变成把前一场再说一遍。
- 事情没有错，只是排错了早晚（照设定那个时候做不成、看不见、还没有开始），改那一场的“时候”，事情照旧；还是同一天，跟着它走的几行一起改。
- 东西在别处时，写出怎样拿到它；拿不到就改用此人现在手里的东西。
- 同一处冲突出现在好几行时，每一行各报一条，改法保持一致。
- 只使用输入里已有的人物、地点和物件。
每条写：code（计划行前的编号，照抄）；quote（计划里冲突的原话，逐字照抄）；fact（事实里的原话，逐字照抄一句）；rewrite（改好的整行，不带编号和标签）。
没有冲突就返回空数组，最多 8 条。
再替写正文的人把数目定下来。先在计划里找出只说有数、没说是多少的地方：抄下、翻到、念出、报出、数出、比对、量得、开价、讲定。写手到了那里只能现编，编出来就和前面打架。照输入里已有的数目把它们推算好，写进 figures，最多 4 个：
- what 写是什么的数目，带上哪年哪天、谁的、哪里的，不超过30字；value 写定下来的数目，不超过15字，要写得出口（一个时刻、一笔钱、几个人），几份记录各有各的数就分开列；sum 写它从哪个已有的数目推出来，带上那个数目，不超过40字。
- 设定里说某件事比记载早、晚、多、少的，旧记录和实测的数都要落在那个范围里，年年略有出入。记载、报上去的数和实际的数本来就差着一截：拿这一边推那一边，先照输入写的早晚、多少把这一截加上或减去，写进 sum；不能把一边的数直接当成另一边的。
- 谁报出、谁写下的数，得是他那时候知道得了的：只有视角人物自己量过、推过的，不派给别人说。
- 前文或计划已经写明是多少的，离某天还有几天、两个数差多少这种一算就有的，不列。几条之间也要合得上，也要合常理。没有就返回空数组。
只输出 JSON：{"conflicts":[{"code":"","quote":"","fact":"","rewrite":""}],"figures":[{"what":"","value":"","sum":""}]}"""


def plan_rows(plan: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Every line of the plan as ``(code, label, text)``."""
    rows = [(key, label, str(plan.get(key, "") or "").strip()) for key, label in SINGLE_FIELDS]
    for number, scene in enumerate(plan.get("scenes") or [], start=1):
        if isinstance(scene, dict):
            rows += [
                (f"scene{number}.{key}", f"第{number}场{label}", str(scene.get(key, "") or "").strip())
                for key, label in SCENE_FIELDS
            ]
    for key, code, label in LIST_FIELDS:
        rows += [
            (f"{code}{number}", label, str(item).strip()) for number, item in enumerate(plan.get(key) or [], start=1)
        ]
    return [row for row in rows if row[2]]


def yesterday_rows(project: dict[str, Any], index: int, plan: dict[str, Any], rows: list[tuple[str, str, str]]) -> str:
    """The lines that say 昨夜, each kind under what it means there: a scene counts from its own day, the rest from the chapter's."""
    said = [code for code, _label, text in rows if YESTERDAY.search(text)]
    if index <= 0 or not said:
        return ""
    today, before, chapter = chapter_day(project, index), chapter_day(project, index - 1), f"第{index}章"
    days = names_in_scenes(plan, today, before, chapter)
    if not days:
        called = yesterday_line(project, index, plan)
        return f"{called}\n{''.join(f'[{code}]' for code in said)}" if called else ""
    places = {code: 1 if code == "opening_beat" else _scene_of(code) for code in said}
    parts = [(f"在{day}，", called, [code for code in said if places[code] in numbers]) for day, numbers, called in days]
    parts.append((f"照{today}说，", day_names(today, before, chapter, near=True), [code for code in said if not places[code]]))
    return "\n".join(f"{''.join(f'[{code}]' for code in codes)}：{where}{called}" for where, called, codes in parts if codes and called)


def _set_row(plan: dict[str, Any], code: str, text: str) -> None:
    if code.startswith("scene"):
        number, key = code.removeprefix("scene").split(".")
        plan["scenes"][int(number) - 1][key] = text
        return
    for key, prefix, _label in LIST_FIELDS:
        if code.startswith(prefix) and code[len(prefix):].isdigit():
            plan[key][int(code[len(prefix):]) - 1] = text
            return
    if code == "ending_hook" and plan.get("exit_state") == plan.get("ending_hook"):
        plan["exit_state"] = text
    plan[code] = text


def rewritten(plan: dict[str, Any], lines: dict[str, str]) -> dict[str, Any]:
    """The plan with these lines, by their codes, in place of its own."""
    fixed = deepcopy(plan)
    for code, text in lines.items():
        _set_row(fixed, code, text)
    if fixed.get("scenes"):
        fixed["scene_beats"] = [scene_beat(scene) for scene in fixed["scenes"]]
    return fixed


def names_in_full(project: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    """The planner's own lines with 韩 and 崔 written out as 韩敬斋 and 崔守拙; those of the route stay as they are."""
    full = {
        code: text for code, _label, before in plan_rows(plan) if not route_field(code) and (text := in_full(project, before)) != before
    }
    return rewritten(plan, full) if full else plan


def held_back(plan: dict[str, Any], kept: list[Kept]) -> dict[str, Any]:
    """The plan without what a later chapter is to bring out, where it stands beside something else; the rest is for the check to see."""
    lines = {
        code: (label, text) for code, label, before in plan_rows(plan) if not route_field(code) and (text := left_out(before, kept)) != before
    }

    def in_steps(own: Any) -> Any:
        if not isinstance(own, dict) or not own.get("steps"):
            return own
        return {**own, "steps": [{**step, **{key: left_out(step.get(key), kept) for key in ("does", "back")}} for step in own["steps"]]}

    rounds = [
        {
            **row, "moves": [{**move, **{key: left_out(move.get(key), kept) for key in ("does", "with")}} for move in row.get("moves") or []],
            **({"underway": in_steps(row["underway"])} if row.get("underway") else {}),
        }
        for row in plan.get("rounds") or [] if isinstance(row, dict)
    ]
    if rounds:
        plan = {**plan, "rounds": rounds}
    if plan.get("penalty"):
        plan = {**plan, "penalty": in_steps(plan["penalty"])}
    if not lines:
        return plan
    review = plan.get("review") if isinstance(plan.get("review"), dict) else {}
    return {
        **rewritten(plan, {code: text for code, (_label, text) in lines.items()}),
        "review": {**review, "held_back": [*(review.get("held_back") or []), *(label for label, _text in lines.values())]},
    }


def not_brought_out(before: dict[str, Any], checked: dict[str, Any], kept: list[Kept]) -> dict[str, Any]:
    """The checked plan, less the corrections that lay on the table what a later chapter is to bring out.

    从私记翻出推算页 did not agree with chapter 15, where the sheet goes into his sleeve; so he took it out of there, two days
    before the flood for which it had been kept.
    """
    review = checked.get("review") if isinstance(checked.get("review"), dict) else {}
    said = {code: text for code, _label, text in plan_rows(before)}
    early = [
        item for item in review.get("facts") or []
        if laid_out(item.get("after"), kept) and item.get("code") in said and not laid_out(said[item["code"]], kept)
    ]
    if not early:
        return checked
    return {
        **rewritten(checked, {item["code"]: said[item["code"]] for item in early}),
        "review": {
            **review, "facts": [item for item in review["facts"] if item not in early],
            "held_back": [*(review.get("held_back") or []), *(item["label"] for item in early)],
        },
    }


def _count_days(project: dict[str, Any], index: int, plan: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """The plan with every 只剩几天 worked out from the chapter's own day."""
    today = chapter_day(project, index)
    changed = [
        {"code": code, "label": label, "before": text, "after": right, "fact": f"本章是{today}，天数由程序算出"}
        for code, label, text in plan_rows(plan)
        if (right := correct_day_counts(text, today)) != text and not route_stands(project, index, code)
    ]
    return (rewritten(plan, {item["code"]: item["after"] for item in changed}) if changed else plan), changed


def route_field(code: str) -> str:
    """The route field a row belongs to, or ``""`` for the planner's own lines."""
    if code in ROUTE_FIELDS:
        return code
    return next(
        (key for key, prefix, _label in LIST_FIELDS
         if key in ROUTE_FIELDS and code.startswith(prefix) and code[len(prefix):].isdigit()),
        "",
    )


def route_stands(project: dict[str, Any], index: int, code: str) -> bool:
    """Whether a row comes from a route the author has locked or rewritten; where there is no route the planner made it up."""
    chapter = project["chapters"][index]
    return bool(route_field(code) and chapter.get("route")) and route_is_locked(project, chapter)


def _without_cause(project: dict[str, Any], conflicts: list[dict[str, str]]) -> dict[str, list[dict[str, str]]]:
    """``{person: corrections}`` that take somebody out of the chapter although nothing says he cannot come.

    A creditor who "comes on the day he names" was struck from the scene he
    was planned to stand in, line by line, and what stayed of the chapter told
    its first scene twice.  Somebody else put in his place, because the quoted
    fact names that one, is a correction like any other.
    """
    cast = [person for person in project.get("characters", []) or [] if isinstance(person, dict)]

    def replaced(item: dict[str, str]) -> bool:
        return any(
            named_in(other, item["fact"]) and named_in(other, item["after"]) and not named_in(other, item["before"]) for other in cast
        )

    taken: dict[str, list[dict[str, str]]] = {}
    for person in cast:
        lines = [item for item in conflicts if named_in(person, item["before"])]
        gone = [item for item in lines if not named_in(person, item["after"]) and not replaced(item)]
        if len(gone) >= TAKEN_OUT and not any(named_in(person, item["fact"]) and _KEPT_AWAY.search(item["fact"]) for item in gone):
            taken[str(person.get("name", ""))] = lines
    return taken


def _scene_of(code: str) -> int:
    found = _SCENE_CODE.match(code)
    return int(found[1]) if found else 0


def _repeated_scenes(result: Any, rows: list[tuple[str, str, str]]) -> list[dict[str, str]]:
    """Rewrites of a scene that has the result of an earlier one; what proves them stands in the plan itself."""
    found = []
    for number in sorted({_scene_of(code) for code, _label, _text in rows} - {0, 1}):
        before = "\n".join(text for code, _label, text in rows if 0 < _scene_of(code) < number)
        own = [row for row in rows if _scene_of(row[0]) == number]
        found += accepted_conflicts(result, own, before)
    return found


def _on_old_records(project: dict[str, Any], index: int, conflicts: list[dict[str, str]]) -> list[dict[str, str]]:
    """Corrections that rest on a record which holds no longer.

    One lamp fell down the steps of the tower, and another was hung up the same evening.  Six lines of the last plan were put
    right for the broken one, and the lamp the book was to close on hung nowhere.
    """
    lines = out_of_date(project, index)
    return [item for item in conflicts if any(verify_quote(line, item["fact"])["verified"] for line in lines)]


def _word_for_word(project: dict[str, Any], index: int, conflicts: list[dict[str, str]]) -> list[dict[str, str]]:
    """Corrections that alter what stands between quotation marks although a chapter before has it word for word.

    “报晚了，结我自己添” was what she had said.  The memory of that chapter had it in fewer words, and hers were put right by those.
    """
    pages = [str(chapter.get("content", "") or "") for chapter in project.get("chapters", [])[:index]]
    return [
        item for item in conflicts
        if any(
            words not in item["after"] and len(_HOUR_OR_SUM.sub("", words)) >= WORDS_LEFT and any(words in page for page in pages)
            for words in _SPOKEN.findall(item["before"])
        )
    ]


def _title_gone(title: str, item: dict[str, str]) -> bool:
    """Whether a correction takes out what the chapter is named for.

    白灯还亮在第四十一级 was to end with the lamp there, and the check hung it "on the bar at the top", the same place, or put
    it out; nothing was left of the title.  Of a hundred and thirty-eight real corrections one did so, and it was mistaken.
    """
    named = _chinese_bigrams(title) & _chinese_bigrams(item["before"])
    return len(named) >= TITLE_PAIRS and bool(naming_chars("".join(named)) - set(item["after"]))


def _groundless(result: Any, rows: list[tuple[str, str, str]]) -> list[dict[str, str]]:
    """Lines in which somebody is certain of what nothing shows him; what proves them stands in the plan itself.

    He feels half a tally in his coat and knows that he was pushed off the
    tower.  The reader sees no way from the one to the other.
    """
    return accepted_conflicts(result, [row for row in rows if _CERTAIN.search(row[2])], "\n".join(text for _code, _label, text in rows))


def _untaught(lesson: str, settled: str, conflicts: list[dict[str, str]]) -> list[dict[str, str]]:
    """Corrections that keep somebody silent about his own secret in the very chapter that lets the reader learn it.

    他一直瞒着 is no reason why he cannot say it now; the chapter was planned for that.
    """
    secrets = "\n".join(line for line in settled.splitlines() if OWN_SECRETS in line)

    def pairs(text: str) -> set[str]:
        words = re.sub(r"[^\u3400-\u9fff]", "", text)
        return {words[place:place + 2] for place in range(len(words) - 1)}

    return [
        item for item in conflicts
        if item["fact"] in secrets and (pairs(item["before"]) - pairs(item["after"])) & pairs(lesson) & pairs(item["fact"])
    ]


def settled_figures(result: Any, known: str) -> list[tuple[str, str]]:
    """``(是什么：数目, 怎么算的)`` for each figure whose sum starts from a number the book has and comes out right."""
    figures = result.get("figures") if isinstance(result, dict) else None
    found: dict[str, str] = {}
    for item in figures if isinstance(figures, list) else []:
        what, value, how = (str(item.get(key, "") or "").strip(" 。；，") for key in ("what", "value", "sum")) if isinstance(item, dict) else ("", "", "")
        if not (what and value and how) or len(what) > 60 or len(value) > 30 or len(how) > 90 or not _NUMBER.search(value):
            continue
        if value in what or not any(number in known for number in _NUMBER.findall(how)) or clock_slips(f"{value}，{how}"):
            continue
        found.setdefault(f"{what}：{value}", how)
    return list(found.items())[:MAX_FIGURES]


def _asked_here(project: dict[str, Any], index: int, conflicts: list[dict[str, str]], later: list[str]) -> list[dict[str, str]]:
    """Corrections that take out what the route of this very chapter asks for, because a later one has something like it.

    The keeper speaks up only when the page with the hour is laid before him; the chapter after next lays the whole
    record before the prefect.  So the page was taken from the chapter that needs it, in five lines at once.
    """
    route = project["chapters"][index].get("route")
    route = route if isinstance(route, dict) else {}
    own = _runs("。".join([str(route.get(key, "") or "") for key in (*ROUTE_FIELDS[:4], "reader_learns")] + [str(line) for line in route.get("must_keep") or []]))
    behind = "\n".join(later)
    lost = [(_runs(item["before"]) - _runs(item["after"])) & own for item in conflicts]
    stands = [place for place, item in enumerate(conflicts) if lost[place] and behind and verify_quote(behind, item["fact"])["verified"]]
    # What was changed for the same reason in the other lines, or taken out of them as well, belongs to it.
    reasons, gone = {conflicts[place]["fact"] for place in stands}, set().union(*(lost[place] for place in stands))
    return [item for place, item in enumerate(conflicts) if item["fact"] in reasons or lost[place] & gone]


def _runs(text: Any) -> set[str]:
    return {run[place:place + ROUTE_RUN] for run in _HAN.findall(str(text or "")) for place in range(len(run) - ROUTE_RUN + 1)}


def _renamed(plan: dict[str, Any], applied: list[dict[str, str]]) -> dict[str, tuple[str, dict[str, str]]]:
    """``{old: (new, the correction)}`` for a page, a line or a night that no scene of the corrected plan calls by its old hour any more."""
    staged = "\n".join(text for code, _label, text in plan_rows(plan) if _scene_of(code))
    names = {}
    for item in applied:
        old, new = (
            {name for name in _GOES_BY.findall(one) if name not in other}
            for one, other in ((item["before"], item["after"]), (item["after"], item["before"]))
        )
        if _scene_of(item["code"]) and len(old) == len(new) == 1 and (name := old.pop()) not in staged:
            names[name] = (new.pop(), item)
    return names


def _followed(project: dict[str, Any], index: int, plan: dict[str, Any], names: dict[str, tuple[str, dict[str, str]]]) -> list[dict[str, str]]:
    """The lines about the whole chapter that go on calling it what they called it, put right like the scenes.

    The page he shows her was corrected in both scenes that have it.  The
    conflict and the turning point went on naming the other one, and whoever
    writes the chapter is handed the two of them.
    """
    found = []
    for code, label, text in plan_rows(plan):
        held = [old for old in names if old in text]
        if held and not _scene_of(code) and not route_stands(project, index, code):
            after = reduce(lambda line, old: line.replace(old, names[old][0]), held, text)
            found.append({"code": code, "label": label, "before": text, "after": after, "fact": names[held[0]][1]["fact"], "quote": held[0]})
    return found


async def check_plan_facts(
    project: dict[str, Any], index: int, plan: dict[str, Any], completion: Completion,
    later: list[str] | None = None, early: list[str] | None = None, wish: str = "", moved: bool = False,
) -> dict[str, Any]:
    """The plan with contradicting lines corrected; ``plan["review"]`` says what changed.

    ``project`` is the chapter-local view, ``later`` what the volume keeps for
    the chapters after this one, and ``early`` the scenes that seem to spend
    some of it here.  Lines of a route the author locked, and what he has asked
    for by name in his ``wish`` for the chapter, are reported and left
    alone.  A plan whose scenes were ``moved`` to another hour is read once
    more.  ``plan["figures"]`` holds the numbers settled for this chapter
    before it is written, without how they were found: the inspector set his
    day by a difference only the lead had measured, because the sum stood
    behind it, and no critic objected to what the contract said.
    """
    plan, counted = _count_days(project, index, plan)
    rows = plan_rows(plan)
    review = dict(plan.get("review") or {})
    # What was put right before this check stays on record.
    counted = [*(review.get("facts") or []), *counted]
    listed = "\n".join(f"[{code}] {label}：{text}" for code, label, text in rows)
    slips = slip_lines(project, index, listed)
    lore = render_lore(project, listed, index, LORE_CHARS)
    hours = [*missed_hours(project, index, plan), *elsewhen(plan, lore)]
    if not rows or (index == 0 and not later and not slips and not hours):
        return {**plan, "review": {**review, "facts": counted}} if counted else plan
    settings = project.get("settings", {})
    author = author_block(project, project.get("production_spec", "") or project.get("premise", ""), 4000, 700, number=index + 1)
    settled = "\n".join(part for part in (author, render_settled(project, listed, index)) if part)
    if slips:
        settled += "\n【程序算出来的（计划里写错了，逐行改正）】\n" + "\n".join(slips)
    if hours:
        settled += "\n【钟点（程序照尺度表和设定算的）】\n" + "\n".join(hours)
    if called := yesterday_rows(project, index, plan, rows):
        settled += f"\n【说“昨天、昨夜、前夜”的几行（逐行看说的是哪一天的事；照程序算的日子叫错了的，改成对的叫法，叫对了的不动）】\n{called}"
    if later:
        settled += "\n【留给后面各章的事】\n" + "\n".join(later)
    # It repeats lines of the plan, which prove nothing against the plan.
    hint = "\n【程序看出来的（这几场写的像是后面那一章的事）】\n" + "\n".join(early) if early else ""
    lesson = "；".join(still_to_learn(project["chapters"][index].get("route"), plan))
    told = f"\n【读者到这一章末要弄明白（这一章里总要有人说到、做到）】\n{lesson}" if lesson else ""
    try:
        result, _warnings = await completion(
            settings,
            [
                {"role": "system", "content": PLAN_FACTS_SYSTEM},
                {"role": "user", "content": f"{settled}{hint}\n\n【第{index + 1}章的计划（还没有动笔）】\n{listed}{told}"},
            ],
            temperature=0.1, max_tokens=1800, timeout_seconds=180, workload="planning", schema=PLAN_FACTS_SCHEMA, think=CHECK,
        )
    except Exception as exc:  # noqa: BLE001 - an unchecked plan is still usable
        return {**plan, "review": {**review, "facts": counted, "facts_error": str(exc)[:160]}}
    conflicts = accepted_conflicts(result, rows, settled, author=authors_words(project))
    taken = {item["code"] for item in conflicts}
    conflicts += [item for item in _repeated_scenes(result, rows) if item["code"] not in taken]
    taken = {item["code"] for item in conflicts}
    conflicts += [item for item in _groundless(result, rows) if item["code"] not in taken]
    kept_silent = _untaught(lesson, settled, conflicts)
    conflicts = [item for item in conflicts if item not in kept_silent]
    old, spoken = _on_old_records(project, index, conflicts), _word_for_word(project, index, conflicts)
    conflicts = [item for item in conflicts if item not in old and item not in spoken]
    own = _asked_here(project, index, conflicts, later or [])
    conflicts = [item for item in conflicts if item not in own]
    needed = _without_cause(project, conflicts)
    conflicts = [item for item in conflicts if not any(item in lines for lines in needed.values())]
    title = str(project["chapters"][index].get("title", "") or "")
    rules, other_hours = f"{author}\n{lore}", {}
    late, alone = ([], []) if moved else (
        against_the_hour(plan, conflicts, rules), moved_alone(plan, conflicts, rules, stopped_at(project, index)),
    )
    if moved:
        # The scenes have just been laid at hours that go together; one of them put back would tear them apart again.
        conflicts = [item for item in conflicts if not item["code"].endswith(".when")]
    # What only the planner put there may give way; what the chapter is there for has its hour moved.
    if alone or any(route_field(item["code"]) or _title_gone(title, item) or names_in_wish(wish, item["before"], item["after"]) for item in late):
        late = [*late, *alone]
        other_hours = await at_another_hour(project, index, plan, rows, late, completion, settled, wish)
    if other_hours:
        conflicts = [item for item in conflicts if item["fact"] not in {other["fact"] for other in late}]
    kept = [item for item in conflicts if route_stands(project, index, item["code"])]
    # What was changed for the same reason in the other lines goes with it.
    named = {item["fact"] for item in conflicts if names_in_wish(wish, item["before"], item["after"])}
    wished = [item for item in conflicts if item not in kept and item["fact"] in named]
    named = {item["fact"] for item in conflicts if item not in kept and _title_gone(title, item)}
    titled = [item for item in conflicts if item not in kept and item not in wished and item["fact"] in named]
    applied = [item for item in conflicts if item not in kept and item not in wished and item not in titled]
    figures = settled_figures(result, f"{settled}\n{listed}")
    plan = rewritten(plan, {item["code"]: item["after"] for item in applied})
    if names := _renamed(plan, applied):
        followed = _followed(project, index, plan, names)
        plan, applied = rewritten(plan, {item["code"]: item["after"] for item in followed}), [*applied, *followed]
        things = [reduce(lambda line, old: line.replace(old, names[old][0]), names, str(line)) for line in plan.get("things") or []]
        plan = {**plan, "things": things} if things else plan
    now = {code: (label, text) for code, label, text in plan_rows(plan)}
    applied += [
        {"code": code, "label": now[code][0], "before": now[code][1], "after": line, "fact": late[0]["fact"], "quote": now[code][1]}
        for code, line in other_hours.items()
    ]
    before = review if moved else {}
    checked = {
        **rewritten(plan, other_hours), "figures": [line for line, _how in figures],
        "review": {
            **review, "facts": [*counted, *applied], "facts_needed": sorted({*(before.get("facts_needed") or []), *needed}),
            **{key: [*(before.get(key) or []), *(item for item in found if item not in (before.get(key) or []))] for key, found in (
                ("facts_locked", kept), ("facts_wished", wished), ("facts_title", titled), ("facts_own", [item["label"] for item in own]),
                ("facts_old", [item["label"] for item in old]), ("facts_spoken", [item["label"] for item in spoken]),
            )},
            "figures": [f"{line}（{how}）" for line, how in figures],
        },
    }
    return await check_plan_facts(project, index, checked, completion, later, early, wish, moved=True) if other_hours else checked


def route_changes(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Route fields this check rewrote, as ``{field: {"before", "after"}}``."""
    changes: dict[str, dict[str, Any]] = {}
    for item in (plan.get("review") or {}).get("facts", []):
        key = route_field(item["code"])
        if key in {"goal", "conflict", "turning_point", "ending_hook"}:
            changes[key] = {"before": changes.get(key, item)["before"], "after": item["after"]}
    return changes


def plan_facts_events(review: dict[str, Any], number: int) -> list[tuple[str, str]]:
    """What the check did to chapter ``number``, as ``(message, level)`` for the run log."""
    events = []
    applied, locked = review.get("facts") or [], review.get("facts_locked") or []

    def shown(items: list[dict[str, str]]) -> str:
        return "；".join(f"{item['label']}——依据“{item['fact'][:50]}”" for item in items[:2])

    if applied:
        events.append((f"第 {number} 章写前核对：计划有 {len(applied)} 处和前文对不上，已改正（{shown(applied)}）", "success"))
    if locked:
        events.append((
            f"第 {number} 章写前核对：你锁定的路线有 {len(locked)} 处和前文对不上，没有改动，请留意（{shown(locked)}）", "warning"
        ))
    if wished := review.get("facts_wished"):
        events.append((
            f"第 {number} 章写前核对：你点名要写的有 {len(wished)} 处和前文对不上，照你的意思没有改动，请留意（{shown(wished)}）", "warning"
        ))
    if titled := review.get("facts_title"):
        events.append((
            f"第 {number} 章写前核对：有 {len(titled)} 处改法会把本章标题里写的东西改没，已保留原计划，请留意（{shown(titled)}）", "warning"
        ))
    if review.get("facts_old"):
        events.append((
            f"第 {number} 章写前核对：有几处改法照的是物品账上过了时的一行（坏的是另一件，或者东西早已换了人拿着），已保留原计划（{'、'.join(review['facts_old'][:4])}）", "info"
        ))
    if review.get("facts_spoken"):
        events.append((f"第 {number} 章写前核对：计划里引的原话和前文一字不差，核对要改，没有照改（{'、'.join(review['facts_spoken'][:4])}）", "info"))
    if review.get("facts_needed"):
        events.append((
            f"第 {number} 章写前核对：有几处改法会让{'、'.join(review['facts_needed'])}从这一章里消失，前文没有写他来不了，已保留原计划", "info"
        ))
    if review.get("held_back"):
        events.append((f"第 {number} 章写前核对：有一样东西是后面的章才拿出来的，已从{'、'.join(review['held_back'][:4])}里拿掉", "info"))
    if review.get("facts_own"):
        events.append((
            f"第 {number} 章写前核对：有几处改法会把本章路线自己要写的让给后面的章（{'、'.join(review['facts_own'][:4])}），已保留原计划", "info"
        ))
    if review.get("figures"):
        events.append((f"第 {number} 章写前核对：要新写的数目先算好了（{'；'.join(review['figures'][:3])}）", "info"))
    if review.get("facts_error"):
        events.append((f"第 {number} 章写前核对没有完成，按原计划写：{review['facts_error']}", "warning"))
    return events
