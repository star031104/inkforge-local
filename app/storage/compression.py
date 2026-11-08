"""Transparent compression for large JSON text kept in SQLite.

History rows (project revisions, frozen model contexts) are written once and
read rarely, yet each one is a full copy of a large JSON document.  They are
stored as zlib-compressed BLOBs carrying a short magic prefix; rows written
by older versions stay TEXT and keep reading unchanged, so no migration is
required and older databases open as before.
"""
from __future__ import annotations

import zlib
from typing import Any

MAGIC = b"IFZ1"
MIN_COMPRESS_BYTES = 2048


def pack_text(text: str) -> str | bytes:
    """Return ``text`` itself when small, otherwise a compressed BLOB."""
    raw = text.encode("utf-8")
    if len(raw) < MIN_COMPRESS_BYTES:
        return text
    packed = MAGIC + zlib.compress(raw, 6)
    return packed if len(packed) < len(raw) else text


def unpack_text(value: Any) -> str:
    """Inverse of :func:`pack_text`; accepts legacy TEXT values unchanged."""
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        data = bytes(value)
        if data.startswith(MAGIC):
            return zlib.decompress(data[len(MAGIC):]).decode("utf-8")
        return data.decode("utf-8")
    return "" if value is None else str(value)
