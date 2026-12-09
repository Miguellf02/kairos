"""Lectura del estado del usuario desde la BD: perfil, peso, plan, cumplimiento."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from sqlmodel import Session, col, select

from kairos.domain.enums import SessionKind
from kairos.domain.types import SessionPlan
from kairos.engine.calendar import daterange
from kairos.engine.compliance import DayCompliance, DayFacts, ItemDef, day_compliance
from kairos.engine.energy import AdaptiveTDEE, adaptive_tdee, base_expenditure, session_kcal
from kairos.engine.nutrition import DEFAULT_CONFIG as DEFAULT_NUTRITION
from kairos.engine.nutrition import BodyStats, age_on, goal_config
from kairos.engine.paces import Paces, ReferenceRace, current_paces
from kairos.engine.planner import DEFAULT_PACES, PlannerContext
from kairos.engine.weight import WeightPoint, ema, moving_average, weekly_rate, weekly_rates
from kairos.infra.models import (
    CalendarEvent,
    CheckEntry,
    ChecklistItem,
    DayPlan,
    EventKind,
    Goal,
    Meal,
    MealStatus,
    PlannedSession,
    Profile,
    SessionStatus,
    WeightEntry,
    Workout,
)
from kairos.services.program import Program, program_of

INTENSITIES = ("easy", "quality", "long", "race", "heavy", "light")


def get_profile(session: Session) -> Profile:
    profile = session.exec(select(Profile)).first()
    if profile is None:
        profile = Profile()
        session.add(profile)
        session.commit()
        session.refresh(profile)
    return profile


def weight_points(session: Session, since: date | None = None) -> list[WeightPoint]:
    q = select(WeightEntry).order_by(col(WeightEntry.day))
    entries = [(w.day, w.kg) for w in session.exec(q)]
    points = moving_average(entries)
    return [p for p in points if since is None or p.day >= since]


def weight_trend(session: Session) -> dict[date, float]:
    """Tendencia EMA por día (engine.weight.ema)."""
    q = select(WeightEntry).order_by(col(WeightEntry.day))
    return ema([(w.day, w.kg) for w in session.exec(q)])


def current_weight(session: Session, profile: Profile) -> float:
    trend = weight_trend(session)
    return trend[max(trend)] if trend else profile.start_weight_kg


def loss_rate(session: Session) -> float | None:
    return weekly_rate(weight_points(session))


def recent_loss_rates(session: Session, on: date) -> list[float | None]:
    """Pérdida de las 2 últimas semanas completas sobre la tendencia (más reciente primero)."""
    trend = weight_trend(session)
    if not trend:
        return []
    end = min(max(trend), on)
    return weekly_rates(trend, end, weeks=2)


ADAPTIVE_WINDOW_DAYS = 42
LOGGED_DAY_MIN_MEALS = 2
LOGGED_DAY_MIN_KCAL = 1000  # menos que esto casi seguro es un día registrado a medias


def energy_balance(session: Session, on: date) -> AdaptiveTDEE:
    """TDEE adaptativo con los últimos 42 días antes de `on` (engine.energy.adaptive_tdee)."""
    start, end = on - timedelta(days=ADAPTIVE_WINDOW_DAYS), on - timedelta(days=1)
    stats = body_stats(session, on)
    meals = meals_between(session, start, end)
    per_day: dict[date, list[float]] = defaultdict(list)
    for m in meals:
        if m.kcal is not None:
            per_day[m.day].append(m.kcal)
    intake = {
        d: sum(v)
        for d, v in per_day.items()
        if len(v) >= LOGGED_DAY_MIN_MEALS and sum(v) >= LOGGED_DAY_MIN_KCAL
    }
    base = base_expenditure(stats)
    theoretical = {d: base for d in daterange(start, ADAPTIVE_WINDOW_DAYS)}
    for w in workouts_between(session, start, end):
        theoretical[w.day] += session_kcal(
            w.kind, w.duration_min or 45, w.distance_km, stats.weight_kg
        )
    return adaptive_tdee(intake, weight_trend(session), theoretical)


def body_stats(session: Session, on: date) -> BodyStats:
    profile = get_profile(session)
    return BodyStats(
        weight_kg=current_weight(session, profile),
        height_cm=profile.height_cm,
        age=age_on(profile.birth_date, on),
        sex=profile.sex,
    )


def planner_context(session: Session, on: date) -> PlannerContext:
    profile = get_profile(session)
    goals = session.exec(select(Goal).where(col(Goal.archived).is_(False))).all()
    deadlines = tuple((g.title, g.deadline) for g in goals if g.deadline and g.deadline >= on)
    # Exámenes y entregas del calendario también mandan en el foco del día.
    events = session.exec(
        select(CalendarEvent).where(
            col(CalendarEvent.kind).in_((EventKind.exam, EventKind.deadline)),
            col(CalendarEvent.done).is_(False),
            CalendarEvent.day >= on,
        )
    ).all()
    deadlines += tuple((e.title, e.day) for e in events)
    stats = body_stats(session, on)
    prog = program_of(profile, on)
    return PlannerContext(
        stats=stats,
        schedule=profile.work_schedule,
        loss_rate=loss_rate(session),
        deadlines=deadlines,
        tdee_correction=energy_balance(session, on).correction,
        recent_loss_rates=tuple(recent_loss_rates(session, on)),
        paces=paces_for(session, profile, on),
        general=prog.prefs,
        nutrition_cfg=(
            DEFAULT_NUTRITION
            if prog.custom
            else goal_config(profile.goal_type, stats.weight_kg, profile.target_weight_kg)
        ),
    )


def history_start(session: Session, on: date, days: int) -> date:
    """Inicio de la ventana de historial: nunca antes de que la cuenta empezara su plan (si no,
    las rachas contarían días en los que la cuenta no existía)."""
    start = on - timedelta(days=days)
    plan_start = get_profile(session).plan_start
    return max(start, plan_start) if plan_start and plan_start <= on else start


def program(session: Session, on: date) -> Program:
    return program_of(get_profile(session), on)


def reference_race(session: Session, profile: Profile) -> ReferenceRace | None:
    """Marca de referencia del perfil; el parón termina en la primera carrera registrada después."""
    if not (profile.ref_race_km and profile.ref_race_time_s and profile.ref_race_date):
        return None
    first_run = session.exec(
        select(Workout)
        .where(
            Workout.day > profile.ref_race_date,
            col(Workout.kind).in_((SessionKind.run, SessionKind.long_run)),
        )
        .order_by(col(Workout.day))
    ).first()
    return ReferenceRace(
        distance_km=profile.ref_race_km,
        time_s=profile.ref_race_time_s,
        on=profile.ref_race_date,
        resumed_on=first_run.day if first_run else None,
    )


def paces_for(session: Session, profile: Profile, on: date) -> Paces:
    ref = reference_race(session, profile)
    return current_paces(ref, on) if ref else DEFAULT_PACES


def active_goals(session: Session) -> list[Goal]:
    q = (
        select(Goal)
        .where(col(Goal.archived).is_(False))
        .order_by(col(Goal.horizon), col(Goal.position))
    )
    return list(session.exec(q))


def sessions_between(session: Session, start: date, end: date) -> list[PlannedSession]:
    q = (
        select(PlannedSession)
        .where(PlannedSession.day >= start, PlannedSession.day <= end)
        .order_by(col(PlannedSession.day), col(PlannedSession.time))
    )
    return list(session.exec(q))


def to_plan(s: PlannedSession) -> SessionPlan:
    return SessionPlan(
        day=s.day,
        time=s.time,
        kind=s.kind,
        title=s.title,
        description=s.description,
        duration_min=s.duration_min,
        distance_km=s.distance_km,
        intensity=s.intensity if s.intensity in INTENSITIES else None,
    )


def day_plans_between(session: Session, start: date, end: date) -> dict[date, DayPlan]:
    q = select(DayPlan).where(DayPlan.day >= start, DayPlan.day <= end)
    return {p.day: p for p in session.exec(q)}


def checklist_items(session: Session, include_inactive: bool = False) -> list[ChecklistItem]:
    q = select(ChecklistItem).order_by(col(ChecklistItem.position), col(ChecklistItem.id))
    if not include_inactive:
        q = q.where(col(ChecklistItem.active).is_(True))
    return list(session.exec(q))


def meals_between(session: Session, start: date, end: date) -> list[Meal]:
    q = (
        select(Meal)
        .where(Meal.day >= start, Meal.day <= end)
        .order_by(col(Meal.day), col(Meal.created_at))
    )
    return list(session.exec(q))


def workouts_between(session: Session, start: date, end: date) -> list[Workout]:
    q = (
        select(Workout)
        .where(Workout.day >= start, Workout.day <= end)
        .order_by(col(Workout.day), col(Workout.created_at))
    )
    return list(session.exec(q))


def is_counted(m: Meal) -> bool:
    return m.status in (MealStatus.estimated, MealStatus.corrected) and m.kcal is not None


def compliance_between(
    session: Session, start: date, end: date, today: date
) -> dict[date, DayCompliance]:
    items = [
        ItemDef(i.id or 0, i.label, i.kind, i.active_until, i.weight)
        for i in checklist_items(session)
    ]
    entries = session.exec(select(CheckEntry).where(CheckEntry.day >= start, CheckEntry.day <= end))
    manual: dict[date, dict[int, bool]] = defaultdict(dict)
    for e in entries:
        manual[e.day][e.item_id] = e.done

    plans = day_plans_between(session, start, end)
    sess_by_day: dict[date, list[PlannedSession]] = defaultdict(list)
    for s in sessions_between(session, start, end):
        sess_by_day[s.day].append(s)
    meals_by_day: dict[date, list[Meal]] = defaultdict(list)
    for m in meals_between(session, start, end):
        meals_by_day[m.day].append(m)
    wk_by_day: dict[date, int] = defaultdict(int)
    for w in workouts_between(session, start, end):
        wk_by_day[w.day] += 1

    out: dict[date, DayCompliance] = {}
    for d in daterange(start, (end - start).days + 1):
        counted = [m for m in meals_by_day[d] if is_counted(m)]
        plan = plans.get(d)
        facts = DayFacts(
            day=d,
            planned_sessions=len(sess_by_day[d]),
            done_sessions=sum(1 for s in sess_by_day[d] if s.status == SessionStatus.done),
            workouts_logged=wk_by_day[d],
            meals_estimated=len(counted),
            kcal=sum(m.kcal or 0 for m in counted),
            protein_g=sum(m.protein_g or 0 for m in counted),
            kcal_target=plan.kcal_target if plan else None,
            protein_target_g=plan.protein_target_g if plan else None,
        )
        out[d] = day_compliance(d, items, manual[d], facts, today)
    return out


def intake(session: Session, day: date) -> tuple[float, float, int, int]:
    """(kcal, proteína, comidas contadas, comidas pendientes) del día."""
    meals = meals_between(session, day, day)
    counted = [m for m in meals if is_counted(m)]
    pending = sum(1 for m in meals if m.status == MealStatus.pending)
    return (
        sum(m.kcal or 0 for m in counted),
        sum(m.protein_g or 0 for m in counted),
        len(counted),
        pending,
    )


def last_days(today: date, n: int) -> tuple[date, date]:
    return today - timedelta(days=n - 1), today
