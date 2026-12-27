"""What the next chapter still says the way this one did before it was corrected.

A chapter in the middle of a book is corrected with the two in front of it in
mind.  The one behind it was written after the old words: three days become
two, and the next morning goes on counting from three.  Whoever changes a line
in front of written pages has to look one chapter further.

One reader alone sees more than there is.  On the page in front a date had been
put to an hour, 八月十八; he took it for the day of the measuring, and asked for
the third and fourth of the sixth month to be written over with it.  Nobody
would have stopped the author who did as the list says, so what is found here
is judged a second time like the findings of an audit.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.review.focused_critics import CHECKER_SYSTEM, NEAR_CHECKER, NoAnswer, _ask_checkers
from app.review.page_reading import CHANGES_CHARS, _shown, _task_messages, changes
from app.review.second_look import second_look
from app.story.evidence import bind_evidence, number_draft, verify_quote

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]
CATEGORY = "前一章改过了"
MOST = 4

NEXT_TASK = """【本轮只负责：前一章改过以后，这一章还接不接得上】
上面编了号的是早就写好的第 {number} 章。它前面的第 {before} 章刚刚改过几处，别的字都没有动：
{changes}

把第 {number} 章从头读到尾，只找一种句子：它是照着原来的写法写的，照现在的写法读就对不上了。又提起那件事、接着那句话往下说、用到那个数、那一天、那样东西、那个人在哪里，都要对一对。
下面几种不算：
- 改动只是换了说法、删了重复的一句，意思没有变；
- 照原来的写法读也一样对不上，那是老毛病，这一回不管；
- 两种写法它都接得住。
severity 写 medium；message 写明前一章现在是怎样、这一句还是怎样；evidence_ids 写这一章里的那一句；authority_evidence 照抄前一章现在写的那一句；suggestion 写这一句怎么改动最小。最多{most}个，没有就返回空数组。"""


async def told_the_old_way(
    settings: dict[str, Any], old: str, new: str, following: str, *, number: int, completion: Completion,
) -> list[dict[str, Any]]:
    """Sentences of ``following``, the text of chapter ``number``, that rest on ``old`` and no longer fit ``new``.

    Nothing when the reader could not be asked: the chapter in front of it was
    corrected all the same.
    """
    made = changes(old, new)
    if not made or not following.strip():
        return []
    task = NEXT_TASK.format(
        number=number, before=number - 1, changes="\n".join(_shown(change) for change in made)[:CHANGES_CHARS], most=MOST,
    )
    [answer] = await _ask_checkers(
        {**settings, "_critic_budget": "next"}, [(NEAR_CHECKER, _task_messages(CHECKER_SYSTEM, number_draft(following), task))], completion,
    )
    if isinstance(answer, NoAnswer):
        return []
    found = [bind_evidence(following, item) for item in answer[0].get("issues", [])[:MOST] if isinstance(item, dict)]
    sound = [
        {**item, "checker": NEAR_CHECKER.key, "category": CATEGORY, "severity": "medium"} for item in found
        if item["evidence_verified"] and verify_quote(new, item.get("authority_evidence", ""), aside=True)["verified"]
    ]
    looked = await second_look(
        settings, [{**item, "issue_id": f"N{place}"} for place, item in enumerate(sound, start=1)], {"near": new}, number_draft(following),
        draft=following, system=CHECKER_SYSTEM, completion=completion,
    )
    return looked["kept"]
