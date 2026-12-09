"""Objetivos nutricionales del día: kcal, proteína, grasa mínima y carbohidratos. Puro, sin IO.

Cómo se calcula (ver docs/ENGINE.md):

1. TDEE del día = gasto base (TMB × 1,35) + gasto de las sesiones del día + corrección adaptativa
   (`energy.adaptive_tdee`).
2. Déficit para el ritmo objetivo: 0,45 kg/semana × 7700 / 7 ≈ 495 kcal/día, con tope de 600.
   Si se baja demasiado lento, NO se aprieta el déficit: lo corrige el TDEE adaptativo, que
   aprende el gasto real (así nunca se llega a extremos).
3. Guardrails duros (tests de propiedades en tests/test_engine_nutrition.py):
   - ritmo máximo 0,75 kg/semana: el déficit nunca supera 600 kcal (≈ 0,55 kg/semana);
   - kcal objetivo ≥ max(TMB × 1,1, suelo absoluto configurable);
   - tirada larga → déficit ≤ 150; sesión de calidad → déficit ≤ 200;
   - nunca se compensa un exceso: el cálculo no recibe la ingesta de ningún día;
   - si las 2 últimas semanas se bajó más de 0,75 kg/semana, el déficit baja a 150 (sube kcal) y
     se comunica; si fue solo la última, a 300.
4. Macros sobre el peso de referencia (el real, con tope en IMC 27): proteína 1,9 g/kg (banda
   1,8-2,0), grasa ≥ 0,8 g/kg, carbohidratos = el resto (más
   altos en días de carrera porque el TDEE es mayor y el déficit menor).
5. "Por qué" en una línea, por plantilla (nunca por LLM).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from kairos.domain.enums import SessionKind
from kairos.domain.types import SessionPlan
from kairos.engine.energy import (
    KCAL_PER_KG_TISSUE,
    BodyStats,
    age_on,
    base_expenditure,
    bmr,
)
from kairos.engine.energy import session_kcal as _session_kcal

QUALITY_KEYWORDS = ("series", "tempo", "umbral", "fartlek", "ritmo maratón", "x1 km", "x800")


@dataclass(frozen=True)
class NutritionConfig:
    target_loss_kg_week: float = 0.45
    max_loss_kg_week: float = 0.75
    deficit_cap: int = 600
    quality_deficit_cap: int = 200
    long_run_deficit_cap: int = 150
    too_fast_1w_deficit: int = 300
    too_fast_2w_deficit: int = 150
    kcal_floor_male: int = 1500
    kcal_floor_female: int = 1200
    bmr_floor_factor: float = 1.1
    protein_g_per_kg: tuple[float, float] = (1.8, 2.0)
    protein_default_g_per_kg: float = 1.9
    fat_min_g_per_kg: float = 0.8
    band_kcal: int = 100  # margen permitido alrededor del objetivo (planes editados a mano)
    reference_bmi_cap: float = 27.0  # proteína y grasa se calculan sobre el peso de referencia


DEFAULT_CONFIG = NutritionConfig()
MAINTAIN = NutritionConfig(target_loss_kg_week=0.0)
MILD_LOSS = NutritionConfig(target_loss_kg_week=0.3)
LEAN_GAIN = NutritionConfig(target_loss_kg_week=-0.25)  # ≈ +275 kcal/día


def goal_config(goal: str, weight_kg: float, target_kg: float | None) -> NutritionConfig:
    """Objetivo del plan general → ritmo de peso. Perder grasa: el de siempre (0,45 kg/semana);
    ganar músculo: superávit ligero; el resto, mantener (o bajar suave si su peso objetivo está
    más de 1 kg por debajo)."""
    if goal == "fat_loss":
        return DEFAULT_CONFIG
    if goal == "muscle":
        return LEAN_GAIN
    if target_kg is not None and target_kg < weight_kg - 1:
        return MILD_LOSS
    return MAINTAIN


class SessionLike(Protocol):
    @property
    def kind(self) -> SessionKind: ...
    @property
    def title(self) -> str: ...
    @property
    def duration_min(self) -> int: ...
    @property
    def distance_km(self) -> float | None: ...


def is_quality(s: SessionLike) -> bool:
    """Sesión de calidad: la marcada así por el plan o, si no lleva intensidad (planes antiguos o
    editados a mano), una carrera con series, tempo, fartlek o ritmo maratón en el título."""
    intensity = getattr(s, "intensity", None)
    if intensity is not None:
        return bool(intensity == "quality")
    if s.kind != SessionKind.run:
        return False
    title = s.title.lower()
    return any(k in title for k in QUALITY_KEYWORDS)


def session_kcal(s: SessionLike, weight_kg: float) -> float:
    return _session_kcal(s.kind, s.duration_min, s.distance_km, weight_kg)


def reference_weight(stats: BodyStats, cfg: NutritionConfig = DEFAULT_CONFIG) -> float:
    """Peso para las raciones de proteína y grasa: el real, con tope en el peso de IMC 27.

    Con mucha grasa corporal, g/kg sobre el peso total infla la proteína sin sentido
    (y deja sin hueco a los carbohidratos)."""
    h = stats.height_cm / 100
    return min(stats.weight_kg, cfg.reference_bmi_cap * h * h)


def kcal_floor(stats: BodyStats, cfg: NutritionConfig = DEFAULT_CONFIG) -> int:
    absolute = cfg.kcal_floor_male if stats.sex == "male" else cfg.kcal_floor_female
    return _ceil(max(absolute, bmr(stats) * cfg.bmr_floor_factor), 10)


@dataclass(frozen=True)
class DayNutrition:
    tdee: int
    training_kcal: int
    deficit: int
    kcal_target: int
    protein_g: int
    fat_min_g: int
    carbs_g: int
    why: str
    kcal_min: int
    kcal_max: int
    protein_min: int
    protein_max: int
    flags: frozenset[str] = field(default_factory=frozenset)


def _round(value: float, step: int) -> int:
    return int(round(value / step) * step)


def _ceil(value: float, step: int) -> int:
    return int(math.ceil(value / step) * step)


def day_nutrition(
    stats: BodyStats,
    sessions: Sequence[SessionLike],
    *,
    tdee_correction: float = 0.0,
    recent_loss_rates: list[float | None] | None = None,
    cfg: NutritionConfig = DEFAULT_CONFIG,
) -> DayNutrition:
    """Objetivos del día. `recent_loss_rates`: kg/semana bajados, de la semana más reciente a la
    más antigua (positivo = bajando). No recibe ninguna ingesta: no puede compensar excesos."""
    rates = recent_loss_rates or []
    training = sum(session_kcal(s, stats.weight_kg) for s in sessions)
    tdee = base_expenditure(stats) + training + tdee_correction
    flags: set[str] = set()

    deficit = min(cfg.deficit_cap, _round(cfg.target_loss_kg_week * KCAL_PER_KG_TISSUE / 7, 5))
    reason = "base"
    too_fast = [r is not None and r > cfg.max_loss_kg_week for r in rates[:2]]
    if len(too_fast) == 2 and all(too_fast):
        deficit = min(deficit, cfg.too_fast_2w_deficit)
        flags.add("too_fast_2w")
        reason = "too_fast_2w"
    elif too_fast and too_fast[0]:
        deficit = min(deficit, cfg.too_fast_1w_deficit)
        flags.add("too_fast_1w")
        reason = "too_fast_1w"

    has_long = any(s.kind == SessionKind.long_run for s in sessions)
    has_quality = any(is_quality(s) for s in sessions)
    if has_long and deficit > cfg.long_run_deficit_cap:
        deficit = cfg.long_run_deficit_cap
        flags.add("long_run")
        reason = "long_run"
    elif has_quality and deficit > cfg.quality_deficit_cap:
        deficit = cfg.quality_deficit_cap
        flags.add("quality")
        reason = "quality"

    floor = kcal_floor(stats, cfg)
    target = _ceil(tdee - deficit, 10)  # redondeo hacia arriba: el déficit nunca supera el tope
    if target < floor:
        target = floor
        flags.add("floor")
        reason = "floor"
    deficit = max(0, round(tdee - target))

    ref = reference_weight(stats, cfg)
    p_min = math.ceil(ref * cfg.protein_g_per_kg[0])
    p_max = math.floor(ref * cfg.protein_g_per_kg[1])
    protein = min(max(_round(ref * cfg.protein_default_g_per_kg, 5), p_min), p_max)
    fat_min = math.ceil(ref * cfg.fat_min_g_per_kg)
    carbs = max(0, int((target - protein * 4 - fat_min * 9) / 4))

    return DayNutrition(
        tdee=_round(tdee, 10),
        training_kcal=round(training),
        deficit=deficit,
        kcal_target=target,
        protein_g=protein,
        fat_min_g=fat_min,
        carbs_g=carbs,
        why=_why(reason, deficit, sessions, rates, floor, cfg),
        kcal_min=max(floor, target - cfg.band_kcal),
        kcal_max=target + cfg.band_kcal,
        protein_min=p_min,
        protein_max=p_max,
        flags=frozenset(flags),
    )


def _fmt(n: float) -> str:
    return f"{n:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _why(
    reason: str,
    deficit: int,
    sessions: Sequence[SessionLike],
    rates: list[float | None],
    floor: int,
    cfg: NutritionConfig,
) -> str:
    deficit = _round(deficit, 10)
    if cfg.target_loss_kg_week <= 0 and reason in ("base", "floor"):
        if cfg.target_loss_kg_week < 0:
            surplus = _round(-cfg.target_loss_kg_week * KCAL_PER_KG_TISSUE / 7, 10)
            return f"Superávit ligero (~{surplus} kcal) para ganar músculo."
        return "Mantenimiento: comer lo que gastas hoy."
    if reason == "long_run":
        return f"Hoy hay tirada larga: déficit reducido a {deficit} kcal."
    if reason == "quality":
        return f"Hoy hay sesión de calidad: déficit reducido a {deficit} kcal."
    if reason == "too_fast_2w":
        return (
            f"Dos semanas bajando más de {_fmt(cfg.max_loss_kg_week)} kg/semana: "
            f"subo kcal y dejo el déficit en {deficit}."
        )
    if reason == "too_fast_1w":
        r = rates[0] or 0.0
        return f"La última semana bajaste {_fmt(r)} kg: déficit moderado de {deficit} kcal."
    if reason == "floor":
        return f"Objetivo en el mínimo seguro ({floor} kcal): no se baja de ahí."
    if sessions:
        kinds = {s.kind for s in sessions}
        what = (
            "carrera"
            if kinds & {SessionKind.run, SessionKind.long_run}
            else "MMA"
            if SessionKind.mma in kinds
            else "fuerza"
            if SessionKind.strength in kinds
            else "entreno"
        )
        return f"Día de {what}: déficit de {deficit} kcal sobre el gasto del día."
    return (
        f"Descanso: déficit de {deficit} kcal para bajar ~{_fmt(cfg.target_loss_kg_week)} "
        "kg/semana."
    )


# --------------------------------------------------------------------------- compatibilidad v1


@dataclass(frozen=True)
class NutritionBand:
    """Vista v1 de los objetivos (la usan guardrails/planner/servicios)."""

    tdee: int
    kcal_min: int
    kcal_max: int
    kcal_default: int
    protein_min: int
    protein_max: int
    protein_default: int


def nutrition_band(
    stats: BodyStats,
    sessions: list[SessionPlan],
    loss_rate_kg_week: float | None = None,
    *,
    tdee_correction: float = 0.0,
    recent_loss_rates: list[float | None] | None = None,
    cfg: NutritionConfig = DEFAULT_CONFIG,
) -> NutritionBand:
    rates = recent_loss_rates if recent_loss_rates is not None else [loss_rate_kg_week]
    n = day_nutrition(
        stats, list(sessions), tdee_correction=tdee_correction, recent_loss_rates=rates, cfg=cfg
    )
    return NutritionBand(
        tdee=n.tdee,
        kcal_min=n.kcal_min,
        kcal_max=n.kcal_max,
        kcal_default=n.kcal_target,
        protein_min=n.protein_min,
        protein_max=n.protein_max,
        protein_default=n.protein_g,
    )


__all__ = [
    "DEFAULT_CONFIG",
    "BodyStats",
    "DayNutrition",
    "NutritionBand",
    "NutritionConfig",
    "age_on",
    "bmr",
    "day_nutrition",
    "is_quality",
    "kcal_floor",
    "nutrition_band",
    "session_kcal",
]
