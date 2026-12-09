"""Guardrails del plan: reglas no negociables, validadas y FORZADAS en código.

Ningún plan (generado por el motor, replanificado o editado a mano) se guarda sin pasar por
`enforce_plan`. Es la última red: el generador ya cumple estas reglas por construcción.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from typing import Any

from kairos.domain.enums import SessionKind
from kairos.domain.types import DayTargets, PlanBundle, SessionPlan
from kairos.engine.calendar import (
    EARLIEST_SESSION,
    RACE_DATE,
    add_minutes,
    fmt_hhmm,
    parse_hhmm,
    phase_for,
    training_window,
    week_start,
)
from kairos.engine.nutrition import (
    DEFAULT_CONFIG,
    BodyStats,
    NutritionBand,
    NutritionConfig,
    nutrition_band,
)

Window = Callable[[date], tuple[time, time]]

ALLOWED_KINDS = frozenset(
    {SessionKind.run, SessionKind.long_run, SessionKind.strength, SessionKind.mma}
)
MAX_RUNS_PER_WEEK = 3
MAX_MMA_PER_WEEK = 3
MAX_MMA_PER_WEEK_TAPER = 2  # taper del maratón: solo técnica suave, como mucho 2
MMA_TECHNIQUE_UNTIL = RACE_DATE  # hasta el maratón, técnica sin guerra (sin sparring duro)
MIN_SESSIONS_PER_WEEK = 6
MAX_SESSIONS_PER_WEEK = 10
MIN_REST_DAYS_PER_WEEK = 1
BASE_EASY_RUN_MAX_MIN = 45
BASE_LONG_RUN_MAX_KM = 14
MARATHON_LONG_RUN_MAX_KM = 32


@dataclass(frozen=True)
class Violation:
    code: str
    message: str
    day: date | None = None


@dataclass
class EnforceResult:
    bundle: PlanBundle
    violations: list[Violation] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.violations)


def session_end(s: SessionPlan) -> time:
    return add_minutes(parse_hhmm(s.time), s.duration_min)


# ---------------------------------------------------------------------------- validación


def check_session(
    s: SessionPlan,
    schedule: list[dict[str, Any]],
    window: Window | None = None,
    general: bool = False,
) -> list[Violation]:
    """`general`: plan general (otra cuenta): sin las reglas de fase ni de MMA del plan a medida."""
    out: list[Violation] = []
    start = parse_hhmm(s.time)
    w_start, w_end = window(s.day) if window else training_window(s.day, schedule)
    if start < EARLIEST_SESSION:
        out.append(Violation("sleep", f"{s.title}: empieza antes de las 07:00", s.day))
    if start < w_start or session_end(s) > w_end:
        out.append(
            Violation(
                "window",
                f"{s.title} ({s.time}, {s.duration_min}') fuera de la franja "
                f"{fmt_hhmm(w_start)}-{fmt_hhmm(w_end)}",
                s.day,
            )
        )
    if s.kind == SessionKind.long_run and s.day.weekday() < 5 and s.intensity != "race":
        out.append(Violation("long_run_weekday", "La tirada larga va en fin de semana", s.day))
    if general:
        if s.is_run and (s.distance_km or 0) > MARATHON_LONG_RUN_MAX_KM and s.intensity != "race":
            out.append(Violation("long_too_long", f"Tirada de {s.distance_km} km", s.day))
        return out
    if s.kind == SessionKind.mma and s.day <= MMA_TECHNIQUE_UNTIL and s.intensity != "light":
        out.append(
            Violation("mma_technique", f"{s.title}: MMA solo técnica hasta el maratón", s.day)
        )
    phase = phase_for(s.day)
    if phase.name == "base":
        if s.kind == SessionKind.run and s.duration_min > BASE_EASY_RUN_MAX_MIN:
            out.append(
                Violation("base_run_too_long", f"Rodaje de {s.duration_min}' en fase base", s.day)
            )
        if s.kind == SessionKind.long_run and (s.distance_km or 0) > BASE_LONG_RUN_MAX_KM:
            out.append(
                Violation("base_long_too_long", f"Tirada de {s.distance_km} km en fase base", s.day)
            )
    elif s.is_run and (s.distance_km or 0) > MARATHON_LONG_RUN_MAX_KM and phase.name != "race":
        out.append(Violation("long_too_long", f"Tirada de {s.distance_km} km", s.day))
    return out


def check_week(
    sessions: list[SessionPlan], monday: date, complete: bool, general: bool = False
) -> list[Violation]:
    """Reglas semanales. `complete` = la lista cubre la semana entera (lunes-domingo)."""
    out: list[Violation] = []
    week = [s for s in sessions if week_start(s.day) == monday]
    runs = [s for s in week if s.is_run]
    if len(runs) > MAX_RUNS_PER_WEEK:
        out.append(Violation("too_many_runs", f"{len(runs)} carreras en la semana del {monday}"))
    mma = [s for s in week if s.kind == SessionKind.mma]
    if not general and len(mma) > max_mma(monday):
        out.append(Violation("too_many_mma", f"{len(mma)} clases de MMA en la semana del {monday}"))
    if len(week) > MAX_SESSIONS_PER_WEEK:
        out.append(
            Violation("too_many_sessions", f"{len(week)} sesiones en la semana del {monday}")
        )
    if complete:
        days_with = {s.day for s in week}
        if 7 - len(days_with) < MIN_REST_DAYS_PER_WEEK:
            out.append(Violation("no_rest_day", f"Sin día de descanso en la semana del {monday}"))
        race_week = phase_for(monday + timedelta(days=6)).name == "race"
        if (
            not general and len(week) < MIN_SESSIONS_PER_WEEK and not race_week
        ):  # semana de carrera: exenta
            out.append(
                Violation("too_few_sessions", f"{len(week)} sesiones en la semana del {monday}")
            )
    return out


def max_mma(monday: date) -> int:
    taper = phase_for(monday).name in ("taper", "race")
    return MAX_MMA_PER_WEEK_TAPER if taper else MAX_MMA_PER_WEEK


def check_targets(t: DayTargets, band: NutritionBand) -> list[Violation]:
    out: list[Violation] = []
    if not band.kcal_min <= t.kcal_target <= band.kcal_max:
        out.append(
            Violation(
                "kcal_band",
                f"{t.kcal_target} kcal fuera de [{band.kcal_min}, {band.kcal_max}]",
                t.day,
            )
        )
    if not band.protein_min <= t.protein_target_g <= band.protein_max:
        out.append(
            Violation(
                "protein_band",
                f"{t.protein_target_g} g fuera de [{band.protein_min}, {band.protein_max}]",
                t.day,
            )
        )
    return out


# ---------------------------------------------------------------------------- forzado

_DROP_PRIORITY = {  # qué se quita antes cuando sobra algo (extras primero)
    SessionKind.mobility: 0,
    SessionKind.other: 1,
    SessionKind.strength: 2,
    SessionKind.mma: 3,
    SessionKind.run: 4,
    SessionKind.long_run: 5,
}


def _fix_session(
    s: SessionPlan,
    schedule: list[dict[str, Any]],
    window: Window | None = None,
    general: bool = False,
) -> SessionPlan:
    w_start, w_end = window(s.day) if window else training_window(s.day, schedule)
    fixed = s
    if not general and s.kind == SessionKind.mma and s.day <= MMA_TECHNIQUE_UNTIL:
        fixed = fixed.model_copy(update={"intensity": "light"})
    phase = phase_for(s.day)
    if general:
        if s.is_run and (s.distance_km or 0) > MARATHON_LONG_RUN_MAX_KM and s.intensity != "race":
            fixed = fixed.model_copy(update={"distance_km": float(MARATHON_LONG_RUN_MAX_KM)})
    elif phase.name == "base":
        if s.kind == SessionKind.run and s.duration_min > BASE_EASY_RUN_MAX_MIN:
            fixed = fixed.model_copy(update={"duration_min": BASE_EASY_RUN_MAX_MIN})
        if s.kind == SessionKind.long_run and (s.distance_km or 0) > BASE_LONG_RUN_MAX_KM:
            fixed = fixed.model_copy(update={"distance_km": float(BASE_LONG_RUN_MAX_KM)})
    elif s.is_run and (s.distance_km or 0) > MARATHON_LONG_RUN_MAX_KM and phase.name != "race":
        fixed = fixed.model_copy(update={"distance_km": float(MARATHON_LONG_RUN_MAX_KM)})
    start = parse_hhmm(fixed.time)
    if start < w_start or session_end(fixed) > w_end:
        # Encaja la sesión al principio de la franja; si no cabe, recorta la duración.
        avail = (w_end.hour * 60 + w_end.minute) - (w_start.hour * 60 + w_start.minute)
        fixed = fixed.model_copy(
            update={
                "time": fmt_hhmm(w_start),
                "duration_min": max(10, min(fixed.duration_min, avail)),
            }
        )
    return fixed


def enforce_plan(
    bundle: PlanBundle,
    *,
    schedule: list[dict[str, Any]],
    stats: BodyStats,
    loss_rate: float | None,
    existing: list[SessionPlan] | None = None,
    tdee_correction: float = 0.0,
    recent_loss_rates: list[float | None] | None = None,
    window: Window | None = None,
    general: bool = False,
    nutrition_cfg: NutritionConfig = DEFAULT_CONFIG,
) -> EnforceResult:
    """Valida y corrige un plan. `existing` = sesiones ya fijadas en las mismas semanas pero
    fuera del rango del bundle (cuentan para los límites semanales y no se tocan)."""
    existing = existing or []
    violations: list[Violation] = []
    bundle_days = {t.day for t in bundle.days} | {s.day for s in bundle.sessions}

    # 1) Sesión a sesión: franja horaria, sueño, límites de la fase.
    sessions: list[SessionPlan] = []
    for s in bundle.sessions:
        if s.kind not in ALLOWED_KINDS:  # solo correr, fuerza y MMA
            violations.append(
                Violation("kind_not_allowed", f"{s.title}: solo correr, fuerza o MMA", s.day)
            )
            continue
        v = check_session(s, schedule, window, general)
        if v:
            violations.extend(v)
            s = _fix_session(s, schedule, window, general)
        sessions.append(s)

    # 2) Semana a semana: máx 3 carreras, máx 10 sesiones, ≥1 día de descanso.
    by_week: dict[date, list[SessionPlan]] = defaultdict(list)
    for s in sessions:
        by_week[week_start(s.day)].append(s)
    fixed_sessions: list[SessionPlan] = []
    for monday, week_sessions in sorted(by_week.items()):
        fixed_existing = [
            s for s in existing if week_start(s.day) == monday and s.day not in bundle_days
        ]
        week_sessions = sorted(week_sessions, key=lambda s: (s.day, s.time))
        complete = (
            len({*(s.day for s in fixed_existing), *bundle_days_in_week(bundle_days, monday)}) == 7
        )
        all_week = fixed_existing + week_sessions
        week_v = check_week(all_week, monday, complete, general)
        violations.extend(week_v)
        codes = {v.code for v in week_v}

        if "too_many_runs" in codes:
            excess = sum(1 for s in all_week if s.is_run) - MAX_RUNS_PER_WEEK
            # Se quitan primero los rodajes normales más tardíos; la tirada larga se conserva.
            easy = [s for s in week_sessions if s.kind == SessionKind.run]
            longs = [s for s in week_sessions if s.kind == SessionKind.long_run]
            removable = sorted(easy, key=lambda s: s.day, reverse=True) + longs
            for s in removable[: max(0, excess)]:
                week_sessions.remove(s)
        if "too_many_mma" in codes:
            excess = sum(1 for s in all_week if s.kind == SessionKind.mma) - max_mma(monday)
            mma = sorted(
                (s for s in week_sessions if s.kind == SessionKind.mma),
                key=lambda s: s.day,
                reverse=True,  # se quita primero la del viernes
            )
            for s in mma[: max(0, excess)]:
                week_sessions.remove(s)
        if "too_many_sessions" in codes:
            excess = len(fixed_existing) + len(week_sessions) - MAX_SESSIONS_PER_WEEK
            for s in sorted(week_sessions, key=lambda s: _DROP_PRIORITY[s.kind])[: max(0, excess)]:
                week_sessions.remove(s)
        if "no_rest_day" in codes:
            # Convierte en descanso el día del bundle con la carga más prescindible.
            candidates = sorted(
                {s.day for s in week_sessions},
                key=lambda d: (
                    max(_DROP_PRIORITY[s.kind] for s in week_sessions if s.day == d),
                    d.weekday() != 5,  # a igualdad, el sábado
                    d,  # y si no, el primero: el orden de un set no es estable entre procesos
                ),
            )
            if candidates:
                rest = candidates[0]
                week_sessions = [s for s in week_sessions if s.day != rest]
        fixed_sessions.extend(week_sessions)

    # 3) Nutrición: siempre dentro de la banda calculada por el sistema para ESE día, que no
    #    depende de lo que se comió ayer (prohibido compensar).
    days: list[DayTargets] = []
    for t in bundle.days:
        day_sessions = [s for s in fixed_sessions if s.day == t.day]
        band = nutrition_band(
            stats,
            day_sessions,
            loss_rate,
            tdee_correction=tdee_correction,
            recent_loss_rates=recent_loss_rates,
            cfg=nutrition_cfg,
        )
        tv = check_targets(t, band)
        if tv:
            violations.extend(tv)
            t = t.model_copy(
                update={
                    "kcal_target": min(max(t.kcal_target, band.kcal_min), band.kcal_max),
                    "protein_target_g": min(
                        max(t.protein_target_g, band.protein_min), band.protein_max
                    ),
                }
            )
        days.append(t)

    fixed_sessions.sort(key=lambda s: (s.day, s.time))
    return EnforceResult(
        PlanBundle(sessions=fixed_sessions, days=days, notes=bundle.notes), violations
    )


def bundle_days_in_week(days: set[date], monday: date) -> set[date]:
    return {d for d in days if week_start(d) == monday}
