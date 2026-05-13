"""Row hashing utilities for fast equality detection."""

from __future__ import annotations

import datetime
import decimal
import hashlib
from typing import Any

_SENTINEL_NULL = b"\x00NULL\x00"
_SENTINEL_SEP  = b"\x01"
_T_BOOL        = b"\x02"
_T_INT         = b"\x03"
_T_FLOAT       = b"\x04"
_T_DECIMAL     = b"\x05"
_T_BYTES       = b"\x06"
_T_DATETIME    = b"\x07"
_T_DATE        = b"\x08"
_T_TIMEDELTA   = b"\x09"
_T_STR         = b"\x0a"


def hash_row(values: tuple | list, algorithm: str = "md5") -> str:
    """Return a hex digest for the given row values."""
    h = hashlib.new(algorithm)
    for v in values:
        h.update(_encode_value(v))
        h.update(_SENTINEL_SEP)
    return h.hexdigest()


def _encode_value(v: Any) -> bytes:
    if v is None:
        return _SENTINEL_NULL
    if isinstance(v, bool):
        return _T_BOOL + (b"1" if v else b"0")
    if isinstance(v, int):
        return _T_INT + str(v).encode()
    if isinstance(v, float):
        return _T_FLOAT + format(v, ".17g").encode()
    if isinstance(v, decimal.Decimal):
        return _T_DECIMAL + format(v.normalize(), "f").encode()
    if isinstance(v, (bytes, bytearray)):
        return _T_BYTES + bytes(v)
    if isinstance(v, datetime.datetime):
        return _T_DATETIME + v.isoformat().rstrip("0").rstrip(".").encode()
    if isinstance(v, datetime.date):
        return _T_DATE + v.isoformat().encode()
    if isinstance(v, datetime.timedelta):
        return _T_TIMEDELTA + str(v.total_seconds()).encode()
    return _T_STR + str(v).encode("utf-8")


def build_row_index(rows: list[tuple], pk_indices: list[int],
                    value_indices: list[int], algorithm: str = "md5") -> dict[tuple, str]:
    index: dict[tuple, str] = {}
    for row in rows:
        pk_key = tuple(row[i] for i in pk_indices)
        index[pk_key] = hash_row([row[i] for i in value_indices], algorithm)
    return index


def extract_row_dict(row: tuple, column_names: list[str]) -> dict[str, Any]:
    return dict(zip(column_names, row))
