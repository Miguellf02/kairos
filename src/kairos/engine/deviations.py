"""Reglas de desviación. Puro, sin IO.

Cada regla tiene umbral, ventana, severidad y un mensaje plantilla. La entrada es un resumen de
los últimos días (`DeviationInputs`) que construye services/deviations.py; la salida es una lista
estructurada (`Deviation`) que consumen el dashboard, los emails y el redactor de la revisión.
Las cifras de los mensajes salen siempre de aquí, nunca de un LLM.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

Severity = Literal["info", "warn", "alert"]


@dataclass(frozen=True)
class DayInputs:
    day: date
    meals_logged: bool = False
    protein_g: float = 0.0
    protein_target_g: int | None = None
    runs_planned: int = 0  # carreras del plan ese día (ya cerrado)
    runs_missed: int = 0  # de ellas, no hechas
    slept_enough: bool | None = None  # ítem de sueño marcado (None = sin marcar)
    alcohol: bool = False  # alcohol registrado (ítem "0 alcohol" no cumplido o comida con alcohol)
    no_alcohol_period: bool = False  # el ítem "0 alcohol" está activo ese día


@dataclass(frozen=True)
class DeviationInputs:
    today: date
    days: list[DayInputs]  # días cerrados de la ventana, del más antiguo al más reciente
    loss_rates: list[float | None] = field(default_factory=list)  # kg/sem, la más reciente 1.ª


@dataclass(frozen=True)
class Deviation:
    rule: str
    severity: Severity
    message: str
    count: int  # cuántas veces se cumple la condición en la ventana
    window_days: int


@dataclass(frozen=True)
class Rule:
    id: str
    severity: Severity
    window_days: int
    threshold: float
    check: Callable[[DeviationInputs, Rule], Deviation | None]


PROTEIN_OK = 0.9  # mismo criterio que el ítem automático de proteína
LOSS_BAND = (0.2, 0.75)  # kg/semana: por debajo, estancado; por encima, demasiado rápido


def _window(inp: DeviationInputs, days: int) -> list[DayInputs]:
    return [d for d in inp.days if 0 < (inp.today - d.day).days <= days]


def _protein_low(inp: DeviationInputs, r: Rule) -> Deviation | None:
    days = [
        d
        for d in _window(inp, r.window_days)
        if d.meals_logged and d.protein_target_g and d.protein_g < d.protein_target_g * PROTEIN_OK
    ]
    if len(days) < r.threshold:
        return None
    return Deviation(
        r.id,
        r.severity,
        f"Proteína por debajo del objetivo {len(days)} de los últimos {r.window_days} días. "
        "Una ración de proteína más en la comida que menos te cueste.",
        len(days),
        r.window_days,
    )


def _loss_rate(inp: DeviationInputs, r: Rule) -> Deviation | None:
    n = int(r.threshold)
    rates = inp.loss_rates[:n]
    if len(rates) < n or any(x is None for x in rates):
        return None
    vals = [x for x in rates if x is not None]
    lo, hi = LOSS_BAND
    if all(x > hi for x in vals):
        return Deviation(
            r.id,
            r.severity,
            f"Bajando más de {str(hi).replace('.', ',')} kg/semana {n} semanas seguidas: "
            "el plan sube kcal para no perder músculo.",
            n,
            7 * n,
        )
    if all(x < lo for x in vals):
        return Deviation(
            r.id,
            "warn",
            f"Menos de {str(lo).replace('.', ',')} kg/semana {n} semanas seguidas: "
            "revisa que registras todo lo que comes antes de tocar el objetivo.",
            n,
            7 * n,
        )
    return None


def _runs_missed(inp: DeviationInputs, r: Rule) -> Deviation | None:
    missed = sum(d.runs_missed for d in _window(inp, r.window_days))
    if missed < r.threshold:
        return None
    return Deviation(
        r.id,
        r.severity,
        f"{missed} carreras perdidas en {r.window_days} días. No se compensan: la semana que "
        "viene, mismas sesiones y sin subir volumen.",
        missed,
        r.window_days,
    )


def _sleep_low(inp: DeviationInputs, r: Rule) -> Deviation | None:
    short = sum(1 for d in _window(inp, r.window_days) if d.slept_enough is False)
    if short < r.threshold:
        return None
    return Deviation(
        r.id,
        r.severity,
        f"Sueño por debajo del objetivo {short} de los últimos {r.window_days} días. "
        "Hoy, pantalla fuera 30 minutos antes.",
        short,
        r.window_days,
    )


def _alcohol(inp: DeviationInputs, r: Rule) -> Deviation | None:
    days = [d for d in _window(inp, r.window_days) if d.no_alcohol_period and d.alcohol]
    if len(days) < r.threshold:
        return None
    return Deviation(
        r.id,
        r.severity,
        f"Alcohol registrado {len(days)} día{'s' if len(days) != 1 else ''} de los últimos "
        f"{r.window_days} en periodo de 0 alcohol.",
        len(days),
        r.window_days,
    )


RULES: tuple[Rule, ...] = (
    Rule("protein_low", "warn", 7, 3, _protein_low),
    Rule("loss_rate", "alert", 14, 2, _loss_rate),
    Rule("runs_missed", "warn", 7, 2, _runs_missed),
    Rule("sleep_low", "warn", 7, 3, _sleep_low),
    Rule("alcohol", "info", 7, 1, _alcohol),
)

SEVERITY_ORDER: dict[Severity, int] = {"alert": 0, "warn": 1, "info": 2}


def evaluate(inp: DeviationInputs, rules: tuple[Rule, ...] = RULES) -> list[Deviation]:
    """Desviaciones activas, de la más grave a la más leve."""
    out = [dev for r in rules if (dev := r.check(inp, r)) is not None]
    return sorted(out, key=lambda d: SEVERITY_ORDER[d.severity])


__all__ = ["RULES", "DayInputs", "Deviation", "DeviationInputs", "Rule", "evaluate"]
