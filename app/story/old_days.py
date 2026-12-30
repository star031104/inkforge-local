"""What the lead carries with him from before the first page, one small thing at a time.

His card has a sentence for it, and whenever a chapter was to remind the reader
of the man he used to be, that sentence was what the writer got.  So he read his
gauge for fourteen years in chapters 1, 8, 12 and 16, a day's readings filled in
box by box each time, and came twenty minutes too late in 1, 6, 11 and 13, in
nearly the same words.  The reader was reminded, and stopped believing that
there had been a life: nobody who has had one remembers it as a sentence.

The card keeps a list now, 从前的小事, a line for each thing: the mug on the
sill, the man on the night shift who always said the same.  Each has the kind of
moment that calls it up.  A chapter that is due gets the next one that no
chapter was given, the one nearest to what it is about.  The author can read
the list, strike a line out, or write his own.
"""
from __future__ import annotations

import re
from typing import Any, NamedTuple

# The matter that weighs on him, and the days when nothing was the matter.
OLD_MATTER, EVERY_DAY = "旧事", "从前"
FIELD = "before"
# Stands in the plan of a chapter that was given one, and says so to the ones after it.
THIS_TIME = "这一回想起的是"
_LINE = re.compile(rf"(?:({OLD_MATTER}|{EVERY_DAY})[:：])?\s*(.+?)(?:[（(]([^（）()]+)[）)])?[。；;]?")


class Side(NamedTuple):
    """One thing he remembers: which of the two it belongs to, what it is, and when it comes to him."""

    of: str
    what: str
    when: str = ""

    @property
    def line(self) -> str:
        """The way it stands on the card."""
        return f"{self.of}：{self.what}" + (f"（{self.when}）" if self.when else "")

    @property
    def told(self) -> str:
        """The way a planner and a writer get it."""
        when = self.when if self.when.endswith("时") else f"{self.when}的时候"
        return f"{THIS_TIME}：{self.what}" + (f"（{when}）" if self.when else "")


def old_days(lead: dict[str, Any]) -> list[Side]:
    """The list on a card; a line without a label is of the ordinary days."""
    rows = (_LINE.fullmatch(line.strip()) for line in str(lead.get(FIELD, "") or "").splitlines())
    return [Side(row[1] or EVERY_DAY, row[2].strip(), (row[3] or "").removesuffix("的时候").strip()) for row in rows if row]


def given_in(chapter: dict[str, Any], key: str) -> bool:
    """Whether the plan of a chapter had one of them in the task ``key``."""
    plan = chapter.get("plan")
    return isinstance(plan, dict) and THIS_TIME in str(plan.get(key, "") or "")


def side_in(lead: dict[str, Any], task: Any) -> Side | None:
    """The one a task of a chapter was given."""
    text = str(task or "")
    return next((side for side in old_days(lead) if THIS_TIME in text and side.what in text), None)


def not_given(project: dict[str, Any], index: int, lead: dict[str, Any], of: str) -> list[Side]:
    """Those of one kind that no chapter before ``index + 1`` was given."""
    asked = "\n".join(
        str(plan.get(key, "") or "") for chapter in project.get("chapters", [])[:index]
        if isinstance(plan := chapter.get("plan"), dict) for key in ("past", "recall")
    )
    return [side for side in old_days(lead) if side.of == of and side.what not in asked]
