"""`uv run kairos eval food`: el pipeline de comida completo (BD local → IA para el resto).

Para cada caso: emparejado local; si queda algo sin reconocer, el LLM estima solo esa parte.
Informe: acierto (kcal dentro del rango), cuántas comidas resuelve la BD sin IA, llamadas al LLM,
tiempo y coste (lo que informa `claude -p`; con la suscripción es orientativo).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import yaml
from sqlmodel import col, select

from kairos.ai.agents import estimate_food
from kairos.ai.runner import AgentFailed
from kairos.infra.db import session_scope
from kairos.infra.models import DEFAULT_USER_ID, AgentRun
from kairos.infra.settings import get_settings
from kairos.services import foods
from kairos.services.ai import ai_available, client

CASES = Path(__file__).with_name("food_cases.yaml")
PASS_THRESHOLD = 0.8  # el eval "pasa" con ≥ 80 % de aciertos


@dataclass
class CaseResult:
    text: str
    lo: float
    hi: float
    kcal: float | None
    source: str  # db | mixto | ia | error
    seconds: float
    error: str | None = None

    @property
    def hit(self) -> bool:
        return self.kcal is not None and self.lo <= self.kcal <= self.hi


def load_cases() -> list[tuple[str, float, float]]:
    data = yaml.safe_load(CASES.read_text(encoding="utf-8"))
    return [(c["text"], float(c["kcal"][0]), float(c["kcal"][1])) for c in data]


def _run_case(text: str, lo: float, hi: float, use_ai: bool) -> CaseResult:
    t0 = time.monotonic()
    with session_scope(uid=DEFAULT_USER_ID) as session:
        parsed = foods.parse_local(session, text)
        if parsed.complete:
            return CaseResult(text, lo, hi, parsed.kcal, "db", time.monotonic() - t0)
        if not use_ai:
            return CaseResult(text, lo, hi, None, "error", 0.0, "sin IA")
        rest = ", ".join(parsed.unmatched) if parsed.items else text
        try:
            est = estimate_food(
                client(),
                session,
                rest,
                get_settings().llm_timeout_s,
                calibrate=False,
                full_text=text,
                counted=[f"{i.food.name} ({i.quantity})" for i in parsed.items],
            )
        except AgentFailed as exc:
            return CaseResult(text, lo, hi, None, "error", time.monotonic() - t0, str(exc)[:80])
        source = "mixto" if parsed.items else "ia"
        return CaseResult(text, lo, hi, parsed.kcal + est.kcal, source, time.monotonic() - t0)


def run_food_eval(verbose: bool = False) -> bool:
    use_ai, detail = ai_available()
    if not use_ai:
        print(f"IA no disponible ({detail}): solo se evalúa la BD local.")
    cases = load_cases()
    print(f"Comida · {len(cases)} casos · modelo {get_settings().claude_model}\n")
    started = datetime.now(UTC)
    t0 = time.monotonic()
    results = [_run_case(*c, use_ai=use_ai) for c in cases]
    for r in results:
        mark = "OK " if r.hit else ("ERR" if r.error else "MAL")
        est = f"{r.kcal:>6.0f} kcal" if r.kcal is not None else (r.error or "")
        print(f"[{mark}] {r.source:<5} {r.text[:56]:<56} {est:>12}  rango {r.lo:.0f}-{r.hi:.0f}")
    hits = sum(r.hit for r in results)
    local = sum(r.source == "db" for r in results)
    with session_scope(uid=DEFAULT_USER_ID) as session:
        runs = list(
            session.exec(
                select(AgentRun).where(
                    AgentRun.agent == "FoodEstimator", col(AgentRun.started_at) >= started
                )
            )
        )
    cost = sum(r.cost_usd or 0 for r in runs)
    ai_s = sum(r.duration_ms for r in runs) / 1000
    print(
        f"\nAcierto {hits}/{len(results)} ({hits / len(results):.0%}) · resueltas sin IA "
        f"{local}/{len(results)} · llamadas al LLM {len(runs)} ({ai_s:.0f} s) · "
        f"coste {cost:.3f} USD · total {time.monotonic() - t0:.0f} s"
    )
    if verbose:
        print("Umbral para pasar:", f"{PASS_THRESHOLD:.0%}")
    return hits / len(results) >= PASS_THRESHOLD
