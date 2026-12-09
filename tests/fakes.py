"""LLMClient falso para tests: nunca llama a Claude."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from kairos.ai.client import LLMResponse, LLMUnavailable

Responder = Callable[[str, str, dict[str, Any]], dict[str, Any] | None]


class FakeLLMClient:
    name = "fake"

    def __init__(self, responder: Responder | None = None, available: bool = True) -> None:
        self.responder = responder
        self.available = available
        self.calls: list[dict[str, Any]] = []
        self.queue: list[dict[str, Any] | None] = []

    def status(self) -> tuple[bool, str]:
        return (True, "fake") if self.available else (False, "fake no disponible")

    def complete_json(
        self, *, system: str, prompt: str, schema: dict[str, Any], timeout_s: int
    ) -> LLMResponse:
        self.calls.append({"system": system, "prompt": prompt, "schema": schema})
        if not self.available:
            raise LLMUnavailable("fake no disponible")
        if self.queue:
            data = self.queue.pop(0)
        elif self.responder is not None:
            data = self.responder(system, prompt, schema)
        else:
            data = None
        return LLMResponse(data=data, text="", duration_ms=1)


def food_ok(kcal: float = 550, protein: float = 35) -> dict[str, Any]:
    return {
        "items": [{"name": "bocata de pollo", "quantity": "1", "kcal": kcal, "protein_g": protein}],
        "kcal": kcal,
        "protein_g": protein,
        "confidence": 0.8,
        "notes": "",
    }
