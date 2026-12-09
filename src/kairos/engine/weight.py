"""Tendencia del peso. Funciones puras, sin IO.

- Media móvil de 7 días (`moving_average`): la de la v1; se mantiene para el gráfico.
- Tendencia EMA (`ema`): media móvil exponencial con α por día (por defecto 0,1, como "The Hacker's
  Diet" de J. Walker). Con huecos entre pesadas, α efectivo = 1 − (1 − α)^días.
- Ritmo semanal (`weekly_rate`): regresión lineal sobre las pesadas crudas de las últimas 3 semanas.
- Ritmos por semana (`weekly_rates`): cambio de la EMA en semanas consecutivas, para la regla
  "2 semanas seguidas demasiado rápido".
- Proyección (`project`): recta de la regresión hasta la fecha objetivo, con banda del 95 %
  (error estándar de la pendiente × días + dispersión residual).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

DEFAULT_ALPHA = 0.1


@dataclass(frozen=True)
class WeightPoint:
    day: date
    kg: float
    avg7: float


def moving_average(entries: list[tuple[date, float]], window_days: int = 7) -> list[WeightPoint]:
    """Media de las mediciones de los últimos `window_days` días naturales (incluido el día)."""
    ordered = sorted(entries)
    out: list[WeightPoint] = []
    for d, kg in ordered:
        lo = d - timedelta(days=window_days - 1)
        window = [w for dd, w in ordered if lo <= dd <= d]
        out.append(WeightPoint(d, kg, round(sum(window) / len(window), 2)))
    return out


def ema(entries: list[tuple[date, float]], alpha: float = DEFAULT_ALPHA) -> dict[date, float]:
    """Tendencia EMA por día de calendario, desde la primera pesada hasta la última.

    Los días sin pesada heredan la tendencia del anterior (la EMA no cambia sin dato nuevo).
    """
    if not 0 < alpha <= 1:
        raise ValueError("alpha debe estar en (0, 1]")
    ordered = sorted(entries)
    if not ordered:
        return {}
    out: dict[date, float] = {}
    trend = ordered[0][1]
    prev = ordered[0][0]
    out[prev] = round(trend, 3)
    for d, kg in ordered[1:]:
        gap = max(1, (d - prev).days)  # pesada repetida el mismo día: cuenta como un día
        for i in range(1, gap):
            out[prev + timedelta(days=i)] = round(trend, 3)
        a = 1 - (1 - alpha) ** gap
        trend = trend + a * (kg - trend)
        out[d] = round(trend, 3)
        prev = d
    return out


def _regression(points: list[tuple[float, float]]) -> tuple[float, float, float, float] | None:
    """(pendiente, intercepto, error estándar de la pendiente, desviación residual)."""
    n = len(points)
    if n < 3:
        return None
    mx = sum(x for x, _ in points) / n
    my = sum(y for _, y in points) / n
    sxx = sum((x - mx) ** 2 for x, _ in points)
    if sxx == 0:
        return None
    slope = sum((x - mx) * (y - my) for x, y in points) / sxx
    intercept = my - slope * mx
    resid = [y - (intercept + slope * x) for x, y in points]
    s2 = sum(r * r for r in resid) / (n - 2)
    return slope, intercept, math.sqrt(s2 / sxx), math.sqrt(s2)


def weekly_rate(points: list[WeightPoint], lookback_days: int = 21) -> float | None:
    """Pérdida en kg/semana (positivo = bajando) por regresión sobre las pesadas crudas.

    None si no hay datos suficientes (al menos 4 mediciones en 10+ días).
    """
    if not points:
        return None
    end = points[-1].day
    recent = [p for p in points if (end - p.day).days <= lookback_days]
    if len(recent) < 4 or (recent[-1].day - recent[0].day).days < 10:
        return None
    reg = _regression([((p.day - recent[0].day).days, p.kg) for p in recent])
    if reg is None:
        return None
    return round(-reg[0] * 7, 2)


def weekly_rates(trend: dict[date, float], end: date, weeks: int = 2) -> list[float | None]:
    """Pérdida (kg/semana, positivo = bajando) de cada una de las últimas `weeks` semanas,
    de la más reciente a la más antigua, medida sobre la tendencia EMA."""
    out: list[float | None] = []
    for w in range(weeks):
        hi = end - timedelta(days=7 * w)
        lo = hi - timedelta(days=7)
        out.append(round(trend[lo] - trend[hi], 2) if lo in trend and hi in trend else None)
    return out


@dataclass(frozen=True)
class Projection:
    day: date
    kg: float
    low: float  # banda del 95 %
    high: float
    rate_kg_week: float  # positivo = bajando
    reach_target_on: date | None  # cuándo se llegaría al objetivo a este ritmo


def project(
    entries: list[tuple[date, float]],
    on: date,
    target_kg: float | None = None,
    lookback_days: int = 28,
) -> Projection | None:
    """Proyección lineal del peso a la fecha `on`, con banda de incertidumbre."""
    ordered = sorted(entries)
    if not ordered:
        return None
    end = ordered[-1][0]
    recent = [(d, kg) for d, kg in ordered if (end - d).days <= lookback_days]
    if len(recent) < 4 or (recent[-1][0] - recent[0][0]).days < 10:
        return None
    x0 = recent[0][0]
    reg = _regression([((d - x0).days, kg) for d, kg in recent])
    if reg is None:
        return None
    slope, intercept, se_slope, resid_sd = reg
    kg = intercept + slope * (on - x0).days
    horizon = max(0, (on - end).days)
    half = 1.96 * math.sqrt((se_slope * horizon) ** 2 + resid_sd**2)
    reach: date | None = None
    if target_kg is not None and slope != 0:
        days_to = (target_kg - intercept) / slope
        if days_to >= (end - x0).days:
            reach = x0 + timedelta(days=math.ceil(days_to))
    return Projection(
        day=on,
        kg=round(kg, 1),
        low=round(kg - half, 1),
        high=round(kg + half, 1),
        rate_kg_week=round(-slope * 7, 2),
        reach_target_on=reach,
    )


__all__ = [
    "DEFAULT_ALPHA",
    "Projection",
    "WeightPoint",
    "ema",
    "moving_average",
    "project",
    "weekly_rate",
    "weekly_rates",
]
