"""What is ready for somebody who comes himself is given to him, or it is said why not.

She had sent word: the whole page to the old gate, or there is nothing to talk
about.  It was written out that night and lay under the inkstone.  Then she
came herself, asked for it, was told where it lay, and went home without it;
neither of them, nor the plan, had a word to say about that.
"""
from __future__ import annotations

import re
from typing import Any

from app.planning.scenes import scene_beat
from app.planning.validation import _chinese_bigrams
from app.story.cast import card_names, person_meant
from app.story.matters import open_matters

# 不把药方交给外人 is a promise of another kind.
_GIVES = re.compile(r"(?:^|[，。；])[^，。；不没别]*(?:送|交|归还|还给|退还|递|带[来去给到]|拿[来给去])")
# 送到旧闸口: where to, and no part of the thing.
_WHERE_TO = re.compile(r"(?:送|交|带|拿|递)(?:到|往|去|至)([^，。；]{1,12})")
_READY = re.compile(r"已[^，。；]{0,10}[清好齐成完妥]")
_NOT_YET = re.compile(r"[未没][^，。；]{0,4}[送交给还递]")
_GIVEN = re.compile(r"拿走|拿去|带走|接过|接了|收下|收走|收进|收好|收了|交到|交给|递给|递过|塞进|塞给|取走|揣进|掖进|给了|还了|还清")
_PUT_OFF = re.compile(
    r"[不没](?:给|拿|要|收|接|带)|(?:给|送|交|带|拿|递)不[成了出到去走]|[没不无]法|没能|先(?:不|留|放|压|搁)|改[到日由]|等[^，。；]{0,10}再|怕|不敢|不肯|约[好定]"
    r"|[约定][^，。；没未]{0,12}(?:送|交|给|取|拿|带)"
    # 塘丁守门不成，十三他送.
    r"|(?:[明后次隔][日天]|过[一两几二三][日天]|下回|回头|(?<![一二三四五六七八九])(?:初[一二三四五六七八九十]|十[一二三四五六七八九]|廿[一二三四五六七八九]?|[二三]十)日?)"
    r"[^，。；]{0,6}(?:送|交|给|取|拿|递)"
)


def still_to_hand_over(project: dict[str, Any], index: int, scenes: list[dict[str, str]]) -> str:
    """The thing that lies ready for somebody who is there in one of ``scenes``, when none of them says what becomes of it."""
    names = card_names(project)

    def there(scene: dict[str, str], person: str) -> bool:
        beat = scene_beat(scene).casefold()
        return any(alias in beat for alias, name in names.items() if name == person)

    for item in open_matters(project, index, limit=99):
        what, progress = str(item.get("what") or ""), str(item.get("progress") or "")
        who, to = (person_meant(names, str(item.get(key) or "")) for key in ("who", "to"))
        if who == to or {who, to} - set(names.values()) or not (_GIVES.search(what) and _READY.search(progress) and _NOT_YET.search(progress)):
            continue
        meeting = next((number for number, scene in enumerate(scenes, start=1) if there(scene, who) and there(scene, to)), 0)
        thing = _chinese_bigrams(what) & _chinese_bigrams(progress) - set().union(*map(_chinese_bigrams, _WHERE_TO.findall(what)))
        if not meeting or not thing:
            continue
        # What is said of it, with what follows: 他答已誊清、未送。塘丁坐门槛拦着，改到八月十五由老周送去。
        fields = [re.split(r"[。；]", str(scene.get(key) or "")) for scene in scenes for key in ("choice", "outcome", "cost")]
        spoken = [
            part for parts in fields for place, part in enumerate(parts)
            if any(thing & _chinese_bigrams(near) for near in parts[max(0, place - 1):place + 1])
        ]
        if not any(_GIVEN.search(part) or _PUT_OFF.search(part) for part in spoken):
            return f"第 {meeting} 场里{to}就站在{who}面前，{to}一直等着的这件事还没有办：{what}（{progress}）。计划里没有写当场给了没有，不给又是为什么"
    return ""
