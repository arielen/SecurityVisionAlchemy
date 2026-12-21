from __future__ import annotations

import re
from datetime import datetime
from typing import Any

_TZ_SUFFIX_RE = re.compile(r"([+-]\d{2})(\d{2})$")


def normalize_datetime(value: Any) -> Any:
    """Normalize datetime values used by SecurityVision DateTimeOffset properties.

    Supports ``datetime`` objects and ISO strings, including offsets without a
    colon such as ``2026-01-01T00:00:00+0300``.
    """

    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        normalized = _TZ_SUFFIX_RE.sub(r"\1:\2", value.strip())
        return datetime.fromisoformat(normalized)
    raise TypeError(f"Expected datetime or ISO string, got {type(value).__name__}")
