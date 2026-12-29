from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import Any


Validator = Callable[[dict[str, Any]], None]

_UNREADABLE = object()
_YES_OR_NO = {"true": True, "yes": True, "1": True, "是": True, "false": False, "no": False, "0": False, "否": False}


def _whole_number(value: Any) -> Any:
    if isinstance(value, str):
        found = re.findall(r"-?\d+(?:\.\d+)?", value)
        value = float(found[0]) if len(found) == 1 else None
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return _UNREADABLE
    return value if isinstance(value, int) else round(value)


def whole_number(value: Any, default: int = 0) -> int:
    """The number a field of a model's answer holds, or ``default`` where it holds none that can be read."""
    found = _whole_number(value)
    return default if found is _UNREADABLE else found


def _words(value: Any) -> Any:
    if isinstance(value, str):
        return value
    if value is None or isinstance(value, bool):
        return _UNREADABLE
    if isinstance(value, int | float):
        return str(value)
    parts = (_words(item) for item in (value.values() if isinstance(value, dict) else value))
    return "；".join(part for part in parts if part is not _UNREADABLE and part.strip()) or _UNREADABLE


def _yes_or_no(value: Any) -> Any:
    return value if isinstance(value, bool) else _YES_OR_NO.get(str(value).strip().lower(), _UNREADABLE)


def _alone(value: Any) -> Any:
    """What a list of one holds, where one thing was asked for."""
    return value[0] if isinstance(value, list) and len(value) == 1 else value


def into_shape(value: Any, schema: dict[str, Any]) -> Any:
    """``value`` with every field of the type ``schema`` names, as a server that decodes by the schema would give it.

    Most providers only promise some JSON.  One answer in a few hundred has a
    list where a number belongs, and every step of a book would have to think
    of that by itself.  What can be read in one way is brought over; what
    cannot is left out, so that the check of the caller finds it missing.
    """
    kind = schema.get("type")
    if kind == "object":
        value = _alone(value)
        if not isinstance(value, dict):
            return _UNREADABLE
        fields = schema.get("properties") or {}
        shaped = {key: into_shape(item, fields[key]) if key in fields else item for key, item in value.items()}
        return {key: item for key, item in shaped.items() if item is not _UNREADABLE}
    if kind == "array":
        items = schema.get("items") or {}
        if not isinstance(value, list):
            value = [] if value in (None, "") else [value]
        return [item for item in (into_shape(item, items) for item in value) if item is not _UNREADABLE]
    if kind == "string":
        return _words(value)
    if kind == "integer":
        return _whole_number(_alone(value))
    if kind == "boolean":
        return _yes_or_no(_alone(value))
    return value


def shape_of(example: Any) -> dict[str, Any]:
    """The schema an example implies: what a prompt shows the model of its answer is what the program reads."""
    if isinstance(example, dict):
        return {"type": "object", "properties": {key: shape_of(item) for key, item in example.items()}}
    if isinstance(example, list):
        return {"type": "array", "items": shape_of(example[0]) if example else {}}
    kinds = ((bool, "boolean"), (int, "integer"), (str, "string"))
    return next(({"type": name} for kind, name in kinds if isinstance(example, kind)), {})


def require_fields(*fields: str) -> Validator:
    """Build a validator for non-empty required object fields."""
    def validate(result: dict[str, Any]) -> None:
        missing = [
            field
            for field in fields
            if field not in result
            or result[field] is None
            or (isinstance(result[field], str) and not result[field].strip())
        ]
        if missing:
            raise ValueError(f"模型缺少必要字段：{', '.join(missing)}")

    return validate


def require_schema(
    *fields: str,
    list_fields: tuple[str, ...] = (),
    list_bounds: dict[str, tuple[int, int | None]] | None = None,
) -> Validator:
    """Build a validator for required fields and bounded list shapes."""
    base_validator = require_fields(*fields)
    bounds = list_bounds or {}

    def validate(result: dict[str, Any]) -> None:
        base_validator(result)
        for field in list_fields:
            if not isinstance(result.get(field), list):
                raise ValueError(f"字段 {field} 必须是数组")
        for field, (minimum, maximum) in bounds.items():
            value = result.get(field)
            if not isinstance(value, list):
                raise ValueError(f"字段 {field} 必须是数组")
            if len(value) < minimum or (
                maximum is not None and len(value) > maximum
            ):
                expected = (
                    str(minimum)
                    if maximum == minimum
                    else f"{minimum}-{maximum or '更多'}"
                )
                raise ValueError(
                    f"字段 {field} 应有 {expected} 项，实际 {len(value)} 项"
                )

    return validate
