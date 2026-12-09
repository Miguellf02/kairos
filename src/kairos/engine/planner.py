"""Planificador: junta el plan de entreno (engine.training), los objetivos nutricionales
(engine.nutrition) y el foco del día en un `PlanBundle`. Determinista, sin IA.

Todo plan pasa por `guardrails.enforce_plan` antes de guardarse.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time, timedelta
from typing import Any

from kairos.domain.enums import SessionKind
from kairos.domain.types import DayTargets, PlanBundle, SessionPlan
from kairos.engine import general as gen
from kairos.engine.calendar import MARATHON_PLAN_START, training_window
from kairos.engine.nutrition import (
    DEFAULT_CONFIG,
    BodyStats,
    DayNutrition,
    NutritionBand,
    NutritionConfig,
    day_nutrition,
    nutrition_band,
)
from kairos.engine.paces import Paces, paces_from_vdot
from kairos.engine.training import DEFAULT_TRAINING, TrainingConfig, build_training_plan

# Sin marca de referencia: VDOT 38 (≈ media maratón en 1:56), conservador a propósito.
DEFAULT_VDOT = 38.0
DEFAULT_PACES = paces_from_vdot(DEFAULT_VDOT)


def km_for(minutes: int, sec_per_km: int) -> float:
    """Km estimados de `minutes` a ese ritmo (redondeado a 0,5)."""
    return round(minutes * 60 / sec_per_km * 2) / 2


@dataclass(frozen=True)
class PlannerContext:
    stats: BodyStats
    schedule: list[dict[str, Any]]
    loss_rate: float | None = None
    deadlines: tuple[tuple[str, date], ...] = ()  # (título, fecha) de objetivos con deadline
    tdee_correction: float = 0.0  # corrección del TDEE adaptativo (energy.adaptive_tdee)
    recent_loss_rates: tuple[float | None, ...] = ()  # kg/semana, de la más reciente a la antigua
    paces: Paces = DEFAULT_PACES
    training: TrainingConfig = field(default=DEFAULT_TRAINING)
    # Plan general (cualquier cuenta salvo la del plan a medida): sus preferencias.
    general: gen.GeneralPrefs | None = None
    nutrition_cfg: NutritionConfig = DEFAULT_CONFIG

    def window(self, d: date) -> tuple[time, time]:
        if self.general is not None:
            return gen.window(self.general, d)
        return training_window(d, self.schedule)

    def nutrition(self, sessions: list[SessionPlan]) -> DayNutrition:
        return day_nutrition(
            self.stats,
            sessions,
            tdee_correction=self.tdee_correction,
            recent_loss_rates=list(self.recent_loss_rates) or [self.loss_rate],
            cfg=self.nutrition_cfg,
        )

    def band(self, sessions: list[SessionPlan]) -> NutritionBand:
        return nutrition_band(
            self.stats,
            sessions,
            self.loss_rate,
            tdee_correction=self.tdee_correction,
            recent_loss_rates=list(self.recent_loss_rates) or None,
            cfg=self.nutrition_cfg,
        )


def _deadline_near(d: date, ctx: PlannerContext, days: int = 3) -> tuple[str, date] | None:
    for title, dl in sorted(ctx.deadlines, key=lambda x: x[1]):
        if timedelta(0) <= dl - d <= timedelta(days=days):
            return title, dl
    return None


def sessions_for_range(start: date, days: int, ctx: PlannerContext) -> list[SessionPlan]:
    end = start + timedelta(days=days - 1)
    if ctx.general is not None:
        return gen.build_general(start, end, ctx.general, ctx.paces)
    plan = build_training_plan(start, end, ctx.paces, ctx.window, ctx.training)
    return plan.sessions_between(start, end)


def sessions_for_day(d: date, ctx: PlannerContext) -> list[SessionPlan]:
    return sessions_for_range(d, 1, ctx)


def focus_for_day(d: date, sessions: list[SessionPlan], ctx: PlannerContext) -> str:
    near = _deadline_near(d, ctx, days=10)
    if near:
        title, dl = near
        left = (dl - d).days
        when = "hoy" if left == 0 else f"en {left} día" + ("s" if left != 1 else "")
        return f"{title} ({when}): bloque de foco de 60' antes que nada más."
    if ctx.general is not None:
        return gen.focus(d, sessions, ctx.general)
    if any(s.intensity == "race" for s in sessions):
        return "Día de carrera: salida conservadora y a disfrutar lo entrenado."
    if any(s.kind == SessionKind.long_run for s in sessions):
        return "Tirada larga tranquila y comer bien después: hidratos + proteína."
    if any(s.intensity == "quality" for s in sessions):
        return "Calidad: calienta bien y respeta los ritmos; ni un segundo más rápido."
    if any(s.kind == SessionKind.run for s in sessions):
        return "Rodaje de verdad suave: lo que construye base es el volumen fácil."
    if any(s.kind == SessionKind.mma for s in sessions):
        return "MMA: técnica, sin guerra hasta el maratón. Si llegas reventado, versión mínima: solo técnica."
    if any(s.kind == SessionKind.strength for s in sessions):
        return (
            "Fuerza con técnica limpia y sin llegar al fallo: protege las rodillas para el maratón."
        )
    if d == MARATHON_PLAN_START - timedelta(days=1):
        return "Mañana empieza el plan de maratón de 16 semanas."
    return "Descanso real: paseo, sueño largo y proteína en cada comida."


def build_plan(start: date, days: int, ctx: PlannerContext) -> PlanBundle:
    all_sessions = sessions_for_range(start, days, ctx)
    targets: list[DayTargets] = []
    for i in range(days):
        d = start + timedelta(days=i)
        day_sessions = [s for s in all_sessions if s.day == d]
        n = ctx.nutrition(day_sessions)
        targets.append(
            DayTargets(
                day=d,
                kcal_target=n.kcal_target,
                protein_target_g=n.protein_g,
                focus=focus_for_day(d, day_sessions, ctx),
            )
        )
    return PlanBundle(sessions=all_sessions, days=targets, notes="Plan por reglas (motor)")


__all__ = [
    "DEFAULT_PACES",
    "PlannerContext",
    "build_plan",
    "focus_for_day",
    "km_for",
    "sessions_for_day",
    "sessions_for_range",
]
