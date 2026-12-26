"""People a plan locks up who are back at their work a few chapters later.

A clerk is put under guard in chapter twenty-two and bars the gate with his
own hands in chapter twenty-seven.  Taken one by one both chapters are fine,
so the program remembers who was held where and asks the reader of the plan.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

_HOLD = "看住|看押|关押|收押|收监|下狱|锁拿|锁下|锁住|锁在|锁进|锁走|关进|关在|关起|拘押|拘在|软禁|禁足|绑住|绑在|捆住|捆在|扣押"
_FREED = re.compile("放了|放出|放走|放回|放他|放她|放人|释放|获释|保出|保释|开释|逃出|逃走|逃脱|脱身|挣脱|松绑|出狱|免罪|复职|撤了看守|撤去看守")
# What was only threatened, feared or ruled out did not happen.
_NOT_SO = re.compile("要[把将]|想[把将]|会被|要被|怕被|险些|差点|扬言|威胁|若|如果|要是|否则|不然|没有?被|未被|不曾|不许|不能|不得")
# Confessing, kneeling and being sentenced is what a prisoner does.
_AS_PRISONER = re.compile("认.{0,4}罪|杖|刺配|起解|画押|招认|招供|供出|供认|认下|认罪|认了|跪|求饶|喊冤|咬定|受审|受刑|判|押|狱|牢|枷|镣|囚")
_CLAUSE = re.compile(r"[^，。；：！？,;:!?\n]+")


def _held(clause: str, name: str) -> bool:
    own = re.escape(name)
    return not _NOT_SO.search(clause) and bool(re.search(
        rf"{own}(?!的).{{0,8}}被.{{0,12}}?(?:{_HOLD})|(?:{_HOLD})[了着]?{own}|[把将]{own}.{{0,8}}(?:{_HOLD})", clause,
    ))


def _acts(clause: str, name: str) -> bool:
    return bool(re.match(rf"\s*{re.escape(name)}(?!的|被).", clause)) and "被" not in clause and not _AS_PRISONER.search(clause)


def out_of_custody(chapters: dict[int, str], people: Iterable[Iterable[str]], limit: int = 3) -> list[str]:
    """Doubts about everybody who is held in one chapter and goes about freely in a later one.

    ``people`` are the names of one person each; a release in between, or a
    later chapter that keeps the person locked up, is no doubt.
    """
    doubts: list[str] = []
    for names in people:
        since: tuple[int, str] | None = None
        for number, text in sorted(chapters.items()):
            own = [(clause.strip(), name) for clause in _CLAUSE.findall(text) for name in names if name in clause]
            if any(_FREED.search(clause) for clause, _name in own):
                since = None
            act = next((clause for clause, name in own if _acts(clause, name)), "")
            if since and act:
                doubts.append(
                    f"第{since[0]}章写着“{since[1][:30]}”，第{number}章又写“{act[:30]}”：人还被看着、关着，怎么又照常走动、管事？"
                    "要么写明中间怎么放出来的，要么把其中一处改掉"
                )
                break
            held = next((clause for clause, name in own if _held(clause, name)), "")
            if held and not since:
                since = number, held
    return doubts[:limit]
