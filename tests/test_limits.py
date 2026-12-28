"""What the author has fixed for good about somebody is still so on the last page: no answer may take it back."""
from __future__ import annotations

import asyncio
import json

import pytest

from app.planning.affair import design_affair
from app.planning.author_facts import author_units, deed_of, normalize_author_facts
from app.planning.comparisons import with_sentences
from app.planning.core_facts import settle_bible
from app.planning.limits import (
    ANOTHER, LIFTED, LOOK_SYSTEM, MEND_SYSTEM, STILL, SURE_SYSTEM, THE_DEED, UNTOUCHED, about, keep_limits, lifted, limit_rules, limits_of, limits_text,
)
from app.planning.opening import merge_book_rules, with_author_words
from app.planning.prompts import DIRECTOR_AFFAIR_PROMPT, DIRECTOR_ANSWERS_PROMPT, DIRECTOR_AUTHOR_FACTS_PROMPT, DIRECTOR_MASTER_BIBLE_PROMPT
from app.planning.volume_agree import agree_volumes, volume_rows
from app.planning.volume_checks import hold_notes

SEED = """【主角】现代手语翻译林听，三十一岁。三年前她把“再想想”翻成了“不同意”，老人走了。没有人追究，只有她自己知道是她翻错的。
【世界规矩】
1. 皇帝穆珩十五岁。半年前一场高热以后，他再也说不出话。
2. 知道他真的哑了的只有四个人。
3. 正月十五，皇帝要在太庙当着百官亲口念祭文。
4. 聋人和哑人被当成有罪在身，不许进太庙。
【主要人物】
林听：背上的伤还没有结痂。
拾儿：浣衣局的小宫女，十二岁，听不见，一直装作只是笨。
"""
UNITS = author_units(SEED)


def _number(words: str) -> int:
    return next(item["id"] for item in UNITS if words in item["text"])


SORTED = {
    "people": [
        {"name": "林听", "ids": [_number("手语翻译")], "hidden_ids": [_number("再想想"), _number("没有人追究")]},
        {"name": "穆珩", "aliases": ["皇帝"], "ids": [_number("十五岁"), _number("再也"), _number("四个人"), _number("念祭文")]},
        {"name": "拾儿", "ids": [_number("听不见")]},
    ],
    "rules": [], "mysteries": [{"question": "正月十五皇帝如何亲口念祭文？", "ids": [_number("念祭文")]}], "dates": [],
}
RULE = "穆珩：他再也说不出话。到全书最后一页都是这样，哪一章都不写穆珩出声说话。"
HERS = "拾儿：听不见。到全书最后一页都是这样，哪一章都不写拾儿听见声音。"


def _facts(*limits: dict) -> dict:
    return normalize_author_facts({**SORTED, "limits": list(limits)}, UNITS)


def test_what_is_so_for_good_is_picked_out_while_the_text_is_sorted():
    mute, deaf = {"who": "皇帝", "cannot": "出声说话", "ids": [_number("四个人"), _number("再也")]}, {"who": "拾儿", "cannot": "听见声音", "ids": [_number("听不见")]}
    facts = _facts(mute, deaf, {"who": "拾儿", "cannot": "进太庙", "ids": [_number("不许进")]}, {"who": "林听", "cannot": "", "ids": [_number("结痂")]}, {"who": "谁", "ids": [1]})
    assert limit_rules(facts) == [RULE, HERS], "a rule of the land may be broken, a wound heals"
    assert limit_rules(_facts()) == [RULE, HERS], "再也 needs nobody to say so, nor does 听不见 in the lines about somebody"
    assert limit_rules(_facts({**mute, "cannot": "说不出话"})) == [RULE, HERS], "what he cannot do is what he would have to do"
    assert '"limits"' in DIRECTOR_AUTHOR_FACTS_PROMPT and limit_rules({}) == []


def test_somebody_who_will_be_cured_or_only_plays_deaf_is_not_like_that_for_good():
    def rules(line: str, more: str = "") -> list[str]:
        units = author_units(f"【人物】\n石大山：猎户，四十岁。\n{line}\n{more}")
        people = [{"name": line[:2], "ids": [item["id"] for item in units if item["text"].startswith(line[:2])]}, {"name": "石大山", "ids": [1]}]
        return limit_rules(normalize_author_facts({"people": people, "rules": [], "mysteries": [], "dates": []}, units))

    assert rules("崔七：六十四岁，左眼瞎，敲了四十年鼓。") == ["崔七：左眼瞎。到全书最后一页都是这样，哪一章都不写崔七用左眼看见东西。"]
    for line in ("老李：装聋作哑混日子，谁问都不答。", "豆子：十一岁，一到天黑就看不见。", "小五：嗓子哑了三天，说话像拉锯。", "王婆：爱瞎说，十句里有九句当不得真。"):
        assert rules(line) == [], line
    assert rules("崔七：六十四岁，左眼瞎，敲了四十年鼓。", "全书写到第三年，她把他的眼睛治好了。") == []


@pytest.mark.parametrize(("said", "deed"), [
    ("他再也说不出话", "出声说话"), ("右耳听不见", "用右耳听见声音"), ("再也握不住笔", "握住笔"), ("右手断了两指，再也写不了字", "用右手写字"),
    ("再也回不去", "回去"), ("再也不能上场", "上场"), ("左腿没了，上不了山", "上山"), ("这病治不好", ""), ("再也说不出口那句话", "说出口那句话"),
])
def test_what_he_has_lost_is_one_deed_and_the_program_names_it(said, deed):
    assert deed_of(said) == deed


def test_only_she_herself_knows_asks_whom_she_will_tell():
    assert [item["question"] for item in _facts()["mysteries"]] == ["正月十五皇帝如何亲口念祭文？", "林听会说出一直没跟人说过的那件事吗？"]


def test_it_stands_among_the_rules_of_the_book_and_is_read_from_there():
    facts = _facts({"who": "穆珩", "cannot": "出声说话", "ids": [_number("再也")]})
    option = with_author_words({"characters": [], "book_rules": ["穆珩哑了，再也说不出话，不写他出声"]}, facts, {"seed": SEED, "preferences": "1. 不要鬼神"})
    assert option["book_rules"] == ["不要鬼神", RULE, HERS], "in the author's words, and not once more in the model's"
    limit, _hers = limits_of({"book_rules": "\n".join(option["book_rules"])})
    assert (limit.who, limit.text, limit.cannot) == ("穆珩", "他再也说不出话", "出声说话")
    own, = limits_of({"book_rules": "石大山：左腿没了，上不了山。到全书最后一页都是这样，哪一章都不写他上山"})
    assert (own.who, own.text, own.cannot) == ("石大山", "左腿没了，上不了山", "上山"), "the author may put one there himself"
    assert limits_of({"book_rules": "石大山：再也上不了山。到全书最后一页都是这样。"})[0].cannot == "上山", "and need not say what he would have to do"
    assert limits_of({"book_rules": "林听对外一直是阿蘅。"}) == [] == limits_of({}) and limits_text({}) == ""
    assert merge_book_rules("不要鬼神", ["手伤慢慢好"]).splitlines() == ["不要鬼神", "手伤慢慢好"]


PROJECT = {
    "settings": {}, "production_spec": SEED, "book_rules": RULE, "planning": {"volumes": []},
    "narrative": {"target_chapters": 16, "ending_direction": "林听不再替他说，百官头一次看见皇帝自己的话。"},
    "characters": [{"name": "林听", "aliases": ["阿蘅"], "role": "传话女官"}, {"name": "穆珩", "aliases": ["皇帝"], "role": "皇帝"}, {"name": "冯安", "role": "老太监"}],
    "memory": {"plot_threads": [{"title": "正月十五皇帝如何亲口念祭文？", "source": "author"}]},
}
CURED = "冯安换掉每天送的药，皇帝天天练，正月十五用气声把祭文逐句念完"
SIGNS = "正月十五穆珩当着百官用手比完祭文，林听站在他看得见的地方，一句一句念出来"
PAST = "半年前那场高热，太医开的药下得重，保住了穆珩的命，也坏了他的喉咙；冯安守在门外听见太医说这话，怕宗室拿这个要另立，对谁都只说陛下守孝不开金口，这半年就这么瞒了下来。"


def _affair(truth: str) -> dict:
    return {
        "past": PAST, "signs": [], "choice": "接着替他说，还是让所有人看见他自己怎么说", "dropped": [],
        "answers": [{"number": 1, "people": [{"name": "冯安", "identity": "老太监", "harm": False, "why": "", "fate": ""}], "truth": truth, "reveal": "太庙里当着百官"}],
    }


def _reader(asked: list, bad: str = "念完", told: str = "用气声把祭文逐句念完"):
    """Somebody who looks at every line, and says of those with ``bad`` in them that he can do it again."""
    def look(messages, validate):
        rows = [line.split(". ", 1) for line in messages[1]["content"].split("【规划里的几行】\n")[1].splitlines()]
        asked.append(messages[1]["content"])
        answer = {"rows": [{"n": int(number), "kept": LIFTED if bad in text else STILL if "祭文" in text else UNTOUCHED, "quote": told if told in text else bad} for number, text in rows]}
        validate(answer)
        return answer, []
    return look


def test_whoever_thinks_out_the_answers_is_told_and_asked_again_when_he_takes_it_back():
    looks, asks, left = [], [], [_affair(CURED), _affair(SIGNS)]
    look = _reader(looks)

    async def completion(_settings, messages, *, schema, validate, **options):
        if messages[0]["content"] == LOOK_SYSTEM:
            return look(messages, validate)
        if messages[0]["content"] == DIRECTOR_AFFAIR_PROMPT:
            asks.append(messages)
            validate(left[0])
            return left.pop(0), []
        raise ValueError("nobody answers")

    affair, notes = asyncio.run(design_affair(PROJECT, completion))
    assert affair["answers"][0]["truth"] == SIGNS and any("已经换了一套" in note and "他再也说不出话" in note for note in notes)
    user = asks[0][1]["content"]
    assert "1. 正月十五皇帝如何亲口念祭文？（作者写死的：穆珩：他再也说不出话。到那一天还是这样；他还做得到的，由他自己做）" in user
    assert "【作者写死的，到全书最后一页都算数】\n- 穆珩：他再也说不出话。" in user and "百官头一次看见皇帝自己的话" in user, "and how the first step meant it to end"
    assert json.loads(asks[1][2]["content"]) == _affair(CURED) and "“用气声把祭文逐句念完”" in asks[1][3]["content"]
    assert looks[0].startswith("【那一件】穆珩（行里也叫皇帝）自己出声说话。作者写的是“他再也说不出话”，到全书最后一页都是这样。") and len(looks) == 2


@pytest.mark.parametrize("again", [None, CURED])
def test_a_second_explanation_that_is_no_better_or_none_leaves_the_first_with_a_word_to_the_author(again):
    left, look = [_affair(CURED), *([_affair(again)] if again else [])], _reader([])

    async def completion(_settings, messages, *, schema, validate, **options):
        if messages[0]["content"] == LOOK_SYSTEM:
            return look(messages, validate)
        if messages[0]["content"] == DIRECTOR_AFFAIR_PROMPT and left:
            validate(left[0])
            return left.pop(0), []
        raise ValueError("nobody answers")

    affair, notes = asyncio.run(design_affair(PROJECT, completion))
    assert affair["answers"][0]["truth"] == CURED and any(note.startswith("请留意") and "用气声" in note for note in notes)


def test_without_such_a_rule_nobody_is_asked():
    async def completion(_settings, messages, **options):
        assert messages[0]["content"] not in (LOOK_SYSTEM, MEND_SYSTEM) and "作者写死的" not in messages[1]["content"]
        raise ValueError("nobody answers")

    free = {**PROJECT, "book_rules": "不要鬼神"}
    assert asyncio.run(design_affair(free, completion))[0] == {"cleared": {}} and asyncio.run(keep_limits(free, "", [("a", "", CURED)], completion)) == ([], [])
    assert about(PROJECT, "皇帝推开碗") and not about(PROJECT, "冯安推开碗")


BIBLE = {
    "ending_state": "正月十五，皇帝用气声把祭文逐句念完。太后搬去别宫。", "main_plot": "林听学手势。冯安换药。皇帝用气声把祭文逐句念完。", "stakes_ladder": ["念不出祭文，宗室另立"],
    "mystery_answers": [{"question": "正月十五皇帝如何亲口念祭文？", "truth": CURED, "reveal": "太庙里当着百官", "reveal_chapter": 14}],
}


def _plan_completion(mended: dict[str, str], asked: list):
    look = _reader(asked)

    async def completion(_settings, messages, *, schema, validate=None, **options):
        if messages[0]["content"] == LOOK_SYSTEM:
            return look(messages, validate)
        if messages[0]["content"] == MEND_SYSTEM:
            asked.append(messages[1]["content"])
            wanted = [line[1:line.index("]")] for line in messages[1]["content"].split("那几个字】\n")[1].splitlines()]
            answer = {"way": "他自己比，她一句一句念", "lines": [{"code": f"[{code}]", "text": mended[code]} for code in wanted]}
            validate(answer)
            return answer, []
        raise ValueError("nobody answers")
    return completion


def test_the_plan_is_laid_beside_it_line_by_line_and_the_lines_that_take_it_back_are_written_anew():
    asked: list = []
    mended = {"ending_state.1": "正月十五，皇帝用手比完祭文，林听一句一句说给百官听。", "main_plot.3": "皇帝用手比完祭文。", "answer1.truth": SIGNS}
    bible, notes = asyncio.run(settle_bible(PROJECT, BIBLE, _plan_completion(mended, asked)))
    assert bible["ending_state"] == mended["ending_state.1"] + "太后搬去别宫。" and bible["main_plot"].endswith("冯安换药。皇帝用手比完祭文。")
    assert bible["mystery_answers"][0]["truth"] == SIGNS and bible["mystery_answers"][0]["reveal_chapter"] == 14
    assert "[ending_state.1] “用气声把祭文逐句念完”" in asked[1] and "皇帝要在太庙当着百官亲口念祭文" in asked[1] and "[stakes_ladder.1] 念不出祭文，宗室另立" in asked[1]
    assert any("3 行" in note and "他自己比，她一句一句念" in note for note in notes)
    assert len(asked) == 3 and "太后搬去别宫" not in asked[2], "only what has been written anew is looked at once more"


def test_what_he_says_with_his_hands_is_no_speech():
    """The line in which everybody sees how he says it himself was struck out: whoever looks takes it for speech, asked once more he does not."""
    rows = [("1.goal.1", "", "正月十五，穆珩亲手把新简式比到百官眼前"), ("1.goal.2", "", CURED), ("1.goal.3", "", "冯安退下，太后不说话")]
    signs, breath = {"n": 1, "does": "用手比", "same": ANOTHER}, {"n": 2, "does": "用气声念", "same": THE_DEED}
    asked: list = []

    def found(sure: list[dict]) -> list[str]:
        async def completion(_settings, messages, *, schema, validate, **options):
            system, user = (item["content"] for item in messages)
            if system == LOOK_SYSTEM:
                validate({"rows": [{"n": 1, "kept": LIFTED, "quote": "亲手把新简式比到百官眼前"}, {"n": 2, "kept": LIFTED, "quote": "用气声把祭文逐句念完"}, {"n": 3, "kept": UNTOUCHED}]})
                return {}, []
            assert system == SURE_SYSTEM
            asked.append(user)
            try:
                validate({"items": sure})
            except ValueError as exc:
                asked.append(str(exc))
                raise
            return {}, []

        return [item.code for item in asyncio.run(lifted(PROJECT, rows, completion))]

    assert found([signs, breath]) == ["1.goal.2"]
    assert asked[0].startswith("【那一件】穆珩（行里也叫皇帝）自己出声说话。") and "1. “亲手把新简式比到百官眼前”（整行：正月十五，穆珩亲手" in asked[0]
    assert found([signs]) == ["1.goal.1", "1.goal.2"] and asked[-1].startswith("第 2 处没有答"), "without an answer what has been seen stands"


def test_the_lines_that_hang_on_the_same_way_go_with_it():
    """Two said he reads 用气声; that the medicine was to 让他能练气声 nobody had seen, and it stayed in the plan."""
    rows = [
        ("goal.1", "", CURED), ("goal.2", "", "太庙上皇帝用气声念完，百官都听见了"), ("goal.3", "", "林听和冯安换掉太后送来的养喉药，好叫他练出气声来"),
        ("goal.4", "", "太后逐句看过祭文底稿，叫人重抄"), ("goal.5", "", "拾儿在浣衣局搓衣"),
    ]
    asked: list = []

    async def completion(_settings, messages, *, schema, validate, **options):
        system, user = (item["content"] for item in messages)
        if system == LOOK_SYSTEM:
            listed = user.split("【规划里的几行】\n")[1].splitlines()
            validate({"rows": [{"n": number, "kept": LIFTED if quote else UNTOUCHED, "quote": quote} for number, line in enumerate(listed, start=1) for quote in [
                next((words for words in ("用气声把祭文逐句念完", "用气声念完") if words in line), "")
            ]]})
        elif system == SURE_SYSTEM:
            validate({"items": [{"n": number, "does": "念", "same": THE_DEED} for number in (1, 2)]})
        else:
            asked.append(user)
            validate({"way": "他自己比", "lines": [
                {"code": "goal.1", "text": SIGNS}, {"code": "goal.2", "text": "太庙上皇帝用手比完，百官都看见了"}, {"code": "goal.3", "text": "林听和他把新手势一个一个定下来"},
            ]})
        return {}, []

    changes, _notes = asyncio.run(keep_limits(PROJECT, SEED, rows, completion))
    also = asked[0].split("【别处也提到这个老办法的几行】")[1]
    assert "[goal.3] 林听和冯安换掉" in also and "goal.4" not in also and "goal.5" not in also, "祭文 and 逐句 are not what he was to speak with"
    assert [item["code"] for item in changes] == ["goal.1", "goal.2", "goal.3"]


def test_the_volumes_are_too_and_what_stays_wrong_is_said():
    volume = {"number": 1, "chapter_start": 1, "chapter_end": 16, "goal": CURED, "synopsis": "林听学手势。", "turning_points": ["正月初一，学会二十式。"]}
    asked: list = []
    volumes, notes = asyncio.run(agree_volumes({**PROJECT, "planning": {}}, {}, [volume], _plan_completion({"1.goal.1": SIGNS}, asked)))
    assert volumes[0]["goal"] == SIGNS and volumes[0]["synopsis"] == "林听学手势。" and any("已经重写" in note for note in notes)
    stubborn = {"1.goal.1": "皇帝练了半个月，正月十五把祭文念完"}
    changes, notes = asyncio.run(keep_limits(PROJECT, SEED, volume_rows([volume]), _plan_completion(stubborn, asked)))
    assert [item["after"] for item in changes] == [stubborn["1.goal.1"]] and any(note.startswith("请留意：规划里还有 1 行") for note in notes)


def test_a_line_somebody_has_been_given_twice_is_said_once():
    text = "冯安说起那一夜，话没说全。两人散了。"
    assert with_sentences("冯安说起那一夜。说到那碗药便停住。两人散了。", {1: "冯安说起那一夜；说到那碗药便停住"}) == "冯安说起那一夜；说到那碗药便停住。两人散了。"
    assert with_sentences("他把话咽回去；缘由先不揭。为什么瞒也不揭。", {2: "缘由先不揭，为什么瞒也不揭"}) == "他把话咽回去；缘由先不揭，为什么瞒也不揭。"
    assert with_sentences(text, {}) == text and with_sentences("下雨了。下雨了。", {1: "下雨了"}) == "下雨了。下雨了。", "a short one may well come twice"


def test_everybody_with_something_against_everybody_is_named():
    contract = ["留下三处把柄，双方互相钳制", "林听拿药渣反制", "冯安被林听拿住，也攥着她的短处"]
    note, = hold_notes(contract)
    assert "写了 5 处" in note and "把柄、钳制、反制" in note and hold_notes(contract[:1]) == [] == hold_notes([])


def test_the_prompts_say_what_an_answer_may_not_do():
    assert "作者写死的" in DIRECTOR_AFFAIR_PROMPT and "作者写死的" in DIRECTOR_ANSWERS_PROMPT and "到全书最后一页都是这样" in DIRECTOR_MASTER_BIBLE_PROMPT
    for prompt in (LOOK_SYSTEM, SURE_SYSTEM, MEND_SYSTEM, DIRECTOR_AFFAIR_PROMPT):
        assert not any(word in prompt for word in ("皇帝", "哑", "祭文", "气声", "手语", "药"))
