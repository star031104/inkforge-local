from __future__ import annotations

import re

from typing import Any


def bounded_excerpt(value: Any, limit: int) -> str:
    """Keep representative beginning, middle, and ending text within a limit."""
    text = str(value or "")
    if len(text) <= limit:
        return text
    third = max(1, (limit - 80) // 3)
    middle_start = max(0, len(text) // 2 - third // 2)
    return (
        text[:third]
        + "\n[…内容过长，保留中段代表片段…]\n"
        + text[middle_start : middle_start + third]
        + "\n[…内容过长，保留结尾…]\n"
        + text[-third:]
    )


def where_changed(before: str, after: str, size: int = 36) -> str:
    """“…”改成“…”, both from just before the first character in which they differ.

    Two long lines cut off after the same words read the same, and told the author nothing of what had been put right.
    """
    first = next((place for place, (one, other) in enumerate(zip(before, after)) if one != other), min(len(before), len(after)))
    start = max(0, first - 8) if max(len(before), len(after)) > size else 0
    return "改成".join(f"“{'…' if start else ''}{text[start:start + size]}”" for text in (before, after))


def relabel_ab(text: str, names: dict[str, str]) -> str:
    """Replace a judge's anonymous "A/B"(稿) labels with the real candidate names."""
    return re.sub(
        r"(?:候选|方案)?(?<![A-Za-z])([AB])(?![A-Za-z])(?:稿|版)?",
        lambda match: names.get(match.group(1), match.group(0)),
        str(text or ""),
    )
