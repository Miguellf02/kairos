"""Energía: metabolismo basal, gasto por sesión y TDEE adaptativo. Funciones puras, sin IO.

Fórmulas y fuentes
------------------
- TMB (tasa metabólica basal), Mifflin-St Jeor (1990):
  hombre: 10·kg + 6,25·cm − 5·edad + 5;  mujer: 10·kg + 6,25·cm − 5·edad − 161.
- Gasto base sin entrenos = TMB × factor de estilo de vida. Trabajo de oficina + vida diaria
  activa (andar por Madrid): 1,35 (entre "sedentario" 1,2 y "ligeramente activo" 1,375 de la
  escala FAO/OMS). Configurable.
- Carrera: ~1 kcal por kg y km (Margaria et al. 1963; el coste neto por km apenas depende del
  ritmo). Si no hay km, se estiman con un ritmo suave de 7:00/km.
- Fuerza y otras: MET neto × kg × horas, con MET del Compendium of Physical Activities
  (Ainsworth 2011): fuerza 5,0; movilidad 2,5; otras 4,0. Se resta 1 MET (el reposo ya está en la
  TMB) para no contarlo dos veces.
- TDEE adaptativo: con ≥14 días con ingesta registrada, TDEE observado =
  ingesta media − Δpeso_tendencia × 7700 / días (7700 kcal ≈ 1 kg de tejido; Hall 2008 da
  ~7000-7700 según composición). La corrección observada − teórica se aplica con un peso que crece
  con los días de datos (0,8·(n−13)/29: casi 0 a los 14 días, 0,8 a los 42) y se limita a ±20 % del teórico.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from kairos.domain.enums import SessionKind

KCAL_PER_KG_TISSUE = 7700
LIFESTYLE_FACTOR = 1.35
RUN_KCAL_PER_KG_KM = 1.0
DEFAULT_EASY_PACE_MIN_PER_KM = 7.0
MET = {
    SessionKind.strength: 5.0,
    SessionKind.mma: 5.3,  # Compendium: artes marciales a ritmo lento (técnica, sin sparring)
    SessionKind.mobility: 2.5,
    SessionKind.other: 4.0,
}
ADAPTIVE_MIN_DAYS = 14
ADAPTIVE_FULL_DAYS = 42
ADAPTIVE_MAX_WEIGHT = 0.8
ADAPTIVE_MAX_CORRECTION = 0.20


@dataclass(frozen=True)
class BodyStats:
    weight_kg: float
    height_cm: float
    age: int
    sex: str = "male"


def age_on(birth: date | None, on: date, default: int = 30) -> int:
    if birth is None:
        return default
    years = on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))
    return max(14, years)


def bmr(stats: BodyStats) -> float:
    """TMB (Mifflin-St Jeor), kcal/día."""
    base = 10 * stats.weight_kg + 6.25 * stats.height_cm - 5 * stats.age
    return base + (5 if stats.sex == "male" else -161)


def base_expenditure(stats: BodyStats, lifestyle_factor: float = LIFESTYLE_FACTOR) -> float:
    """Gasto de un día sin entreno."""
    return bmr(stats) * lifestyle_factor


def session_kcal(
    kind: SessionKind, duration_min: int, distance_km: float | None, weight_kg: float
) -> float:
    """Gasto neto de una sesión (por encima del reposo)."""
    if kind in (SessionKind.run, SessionKind.long_run):
        km = distance_km if distance_km else duration_min / DEFAULT_EASY_PACE_MIN_PER_KM
        return RUN_KCAL_PER_KG_KM * weight_kg * km
    met = MET.get(kind, MET[SessionKind.other])
    return (met - 1.0) * weight_kg * duration_min / 60


@dataclass(frozen=True)
class AdaptiveTDEE:
    observed: float | None  # TDEE medio observado en la ventana (None si no hay datos)
    theoretical: float  # TDEE teórico medio en la misma ventana
    correction: float  # kcal/día a sumar al teórico de cada día
    confidence: float  # 0-1: peso de lo observado
    days: int  # días con ingesta usados


def adaptive_tdee(
    intake_by_day: dict[date, float],
    trend_by_day: dict[date, float],
    theoretical_by_day: dict[date, float],
) -> AdaptiveTDEE:
    """Corrige el TDEE teórico con el observado (ingesta registrada y tendencia de peso).

    - `intake_by_day`: kcal registradas en los días que el usuario registró comidas.
    - `trend_by_day`: peso de tendencia (EMA) por día.
    - `theoretical_by_day`: TDEE teórico de cada día (base + sesiones hechas).
    Solo cuentan los días con ingesta y tendencia. Hacen falta ≥14 días y ≥14 días de calendario
    entre la primera y la última tendencia usada.
    """
    days = sorted(d for d in intake_by_day if d in trend_by_day and d in theoretical_by_day)
    theo_avg = (
        sum(theoretical_by_day[d] for d in days) / len(days)
        if days
        else (
            sum(theoretical_by_day.values()) / len(theoretical_by_day)
            if theoretical_by_day
            else 0.0
        )
    )
    if len(days) < ADAPTIVE_MIN_DAYS:
        return AdaptiveTDEE(None, theo_avg, 0.0, 0.0, len(days))
    span = (days[-1] - days[0]).days
    if span < ADAPTIVE_MIN_DAYS - 1:
        return AdaptiveTDEE(None, theo_avg, 0.0, 0.0, len(days))
    intake_avg = sum(intake_by_day[d] for d in days) / len(days)
    delta_kg = trend_by_day[days[-1]] - trend_by_day[days[0]]
    observed = intake_avg - delta_kg * KCAL_PER_KG_TISSUE / span
    weight = min(
        ADAPTIVE_MAX_WEIGHT,
        ADAPTIVE_MAX_WEIGHT
        * (len(days) - ADAPTIVE_MIN_DAYS + 1)
        / (ADAPTIVE_FULL_DAYS - ADAPTIVE_MIN_DAYS + 1),
    )
    limit = ADAPTIVE_MAX_CORRECTION * theo_avg
    correction = max(-limit, min(limit, (observed - theo_avg) * weight))
    return AdaptiveTDEE(
        round(observed), round(theo_avg), round(correction), round(weight, 2), len(days)
    )


__all__ = [
    "ADAPTIVE_MIN_DAYS",
    "KCAL_PER_KG_TISSUE",
    "AdaptiveTDEE",
    "BodyStats",
    "adaptive_tdee",
    "age_on",
    "base_expenditure",
    "bmr",
    "session_kcal",
]
