"""Serialización del contexto para los prompts: secciones con título + JSON compacto."""

from __future__ import annotations

import json
from typing import Any


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def render(sections: dict[str, Any]) -> str:
    parts = []
    for title, value in sections.items():
        body = value if isinstance(value, str) else _dump(value)
        parts.append(f"## {title}\n{body}")
    return "\n\n".join(parts)


__all__ = ["render"]
