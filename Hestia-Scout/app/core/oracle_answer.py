"""The JSON object of a model's answer, also inside words or a code fence."""
from __future__ import annotations

import json


def json_object(text: str) -> dict | None:
    start, end = str(text or "").find("{"), str(text or "").rfind("}")
    try:
        data = json.loads(text[start:end + 1]) if start >= 0 else None
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


__all__ = ["json_object"]
