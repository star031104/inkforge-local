"""The last scene is told so that it ends on what the chapter is to close on."""
from app.planning.plan_review import picture_last

NAMES = ("孟川", "宋九", "韩敬斋", "裴让之", "钟四娘", "廖三")
SEAL = "裴让之的书童抱着封箱上马往北；书吏捧文书进府衙递上；韩敬斋解下的印留在闸桩石上，没人收。"


def _outcome(ending: str, outcome: str, names: tuple[str, ...] = NAMES) -> str:
    first = {"place": "潮房", "outcome": "他把册子合上。"}
    plan = {"ending_hook": ending, "scenes": [first, {"place": "闸口", "outcome": outcome}], "goal": "认数"}
    result = picture_last(plan, names)
    assert result["scenes"][0] == first and result["goal"] == "认数" and result["scenes"][-1]["place"] == "闸口"
    return result["scenes"][-1]["outcome"]


def test_nobody_is_led_away_after_the_picture_the_chapter_closes_on():
    """The seal nobody picked up was to be the end; the walk back came after it, and the chapter ended on 进去。"""
    told = _outcome(SEAL, "书童上马出闸往北，书吏回说文书已递堂前；韩敬斋印留石上没人收，孟川被押回潮房。")
    assert told == "书童上马出闸往北，书吏回说文书已递堂前；孟川被押回潮房；韩敬斋印留石上没人收。"


def test_the_sentence_the_chapter_closes_on_goes_to_the_end_as_a_whole():
    asked = "廖三把账册夹在腋下走了；钟四娘把麻绳一圈圈收回腰上，对宋九说：“官簿上三十一个人，你替我找出名字来。”"
    told = _outcome(asked, "钟四娘把麻绳一圈圈收回腰上，要他找出三十一个人的名字；廖三捆账夹腋下，向孟川扬左手欠据。")
    assert told == "廖三捆账夹腋下，向孟川扬左手欠据；钟四娘把麻绳一圈圈收回腰上，要他找出三十一个人的名字。"


def test_what_goes_on_about_the_same_man_stays_with_it():
    pressed = "裴让之伸手把旧簿翻回缺页处，指节压在纸茬上，没说话。"
    kept = "明抄进了韩敬斋袖里；裴让之把旧簿翻回缺页，指节压纸茬。"
    assert _outcome(pressed, kept) == kept


def test_an_outcome_that_ends_as_it_should_or_is_about_something_else_is_left_alone():
    for outcome in ("书童上马往北；韩敬斋印留石上没人收。", "孟川被押回潮房，廖三在门口等他。", "韩敬斋走了；孟川被押回潮房。", ""):
        assert _outcome(SEAL, outcome) == outcome
    plan = {"ending_hook": SEAL, "scenes": []}
    assert picture_last(plan, NAMES) is plan and picture_last({}, NAMES) == {}


def test_two_names_in_common_are_no_picture():
    outcome = "韩敬斋叫住裴让之；孟川被押回潮房。"
    assert _outcome("韩敬斋朝裴让之拱了拱手。", outcome) == outcome
