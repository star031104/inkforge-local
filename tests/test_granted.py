"""What one scene of a chapter has granted does not stand in the way in the next."""
from __future__ import annotations

import pytest

from app.planning.granted import granted_before
from app.planning.plan_review import GRANTED, REVIEW_SYSTEM, review_plan
from tests.test_standoff import MOVES, SCENES, SETTLED, _plan, _project, _settle

OPENED = "韩敬斋叫人开了牌账柜，当众取出旧牌账"


@pytest.mark.parametrize(("text", "results", "found"), [
    ("先录口供，牌账押后", [OPENED], ("牌账押后", 1, "韩敬斋叫人开了牌账柜")),
    ("牌账等查完再看", ["他换了衣裳", OPENED, "两个人出了门"], ("牌账等查完再看", 2, "韩敬斋叫人开了牌账柜")),
    ("牌账不给看", ["韩敬斋没有叫人开牌账柜"], ("", 0, "")),  # he did not
    ("牌账不给看", [OPENED, "邬书手把牌账扣下，锁了柜子"], ("", 0, "")),  # taken back in between
    ("牌账摊在案上", [OPENED], ("", 0, "")),  # nothing is held back
    ("韩敬斋不肯放人", [OPENED], ("", 0, "")),  # a name is no thing
    ("铺盖不让动", [OPENED], ("", 0, "")),
    ("牌账押后", [], ("", 0, "")),
])
def test_what_is_held_back_and_was_given(text, results, found):
    assert granted_before(text, results, ["韩敬斋", "邬书手"]) == found


def test_the_check_of_the_plan_and_the_moves_look_for_it():
    """命书吏开抄目柜取旧契 ended the first scene; in the second, 绳结旧契仍得压后, for three moves of six."""
    scenes = [SCENES[1] | {"outcome": OPENED}, SCENES[0] | {"obstacle": "韩敬斋要先录口供，牌账押后再看"}]
    plan = _plan(scenes)
    [finding] = [item for item in review_plan(_project(plan=plan), 0, plan, 3000) if item["kind"] == GRANTED]
    assert finding["message"] == "第 2 场受阻于“牌账押后再看”，第 1 场的结果已经是“韩敬斋叫人开了牌账柜”，不能再拿它来拦" and f"说“{GRANTED}”的" in REVIEW_SYSTEM
    held = [MOVES[0] | {"does": "说先录他的口供，牌账押后，别的不必问"}, *MOVES[1:]]
    row = SETTLED | {"scene": 2}
    settled, asked = _settle(_plan([scenes[0], SCENES[0]]), {"scenes": [row | {"moves": held}]}, {"scenes": [row]})
    assert "拿“牌账押后”来拦，第 1 场的结果已经是“韩敬斋叫人开了牌账柜”" in asked[0]["fault"] and settled["rounds"][0]["moves"] == MOVES
