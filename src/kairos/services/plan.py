"""Casos de uso del plan: generar, validar (guardrails), guardar y marcar sesiones."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlmodel import Session, col, select

from kairos.domain.types import PlanBundle
from kairos.engine.calendar import daterange, week_start
from kairos.engine.energy import DEFAULT_EASY_PACE_MIN_PER_KM
from kairos.engine.guardrails import EnforceResult, enforce_plan
from kairos.engine.planner import PlannerContext, build_plan, focus_for_day, km_for
from kairos.engine.replan import replan_missed
from kairos.engine.workouts import parse_workout, same_family
from kairos.infra.log import get_logger
from kairos.infra.models import (
    CheckEntry,
    ChecklistItem,
    ChecklistKind,
    DayPlan,
    PlanChange,
    PlannedSession,
    SessionStatus,
    Workout,
    utcnow,
)
from kairos.services import state

log = get_logger(__name__)

# Un generador recibe (session, inicio, nº de días) y devuelve un borrador de plan.


def deterministic_generator(session: Session, start: date, days: int) -> PlanBundle:
    return build_plan(start, days, state.planner_context(session, start))


def enforce(session: Session, bundle: PlanBundle) -> EnforceResult:
    days = sorted({t.day for t in bundle.days} | {s.day for s in bundle.sessions})
    if not days:
        return EnforceResult(bundle)
    lo, hi = week_start(days[0]), week_start(days[-1]) + timedelta(days=6)
    existing = [  # las sesiones saltadas no cuentan para los límites semanales
        state.to_plan(s)
        for s in state.sessions_between(session, lo, hi)
        if s.status != SessionStatus.skipped
    ]
    ctx = state.planner_context(session, days[0])
    return enforce_plan(
        bundle,
        schedule=ctx.schedule,
        stats=ctx.stats,
        loss_rate=ctx.loss_rate,
        existing=existing,
        tdee_correction=ctx.tdee_correction,
        recent_loss_rates=list(ctx.recent_loss_rates) or None,
        window=ctx.window,
        general=ctx.general is not None,
        nutrition_cfg=ctx.nutrition_cfg,
    )


def save_bundle(session: Session, bundle: PlanBundle, source: str) -> None:
    """Sustituye el plan de los días incluidos (las sesiones ya hechas se conservan)."""
    days = {t.day for t in bundle.days}
    for d in days:
        for old in session.exec(select(PlannedSession).where(PlannedSession.day == d)):
            if old.status == SessionStatus.planned:
                session.delete(old)
        for p in session.exec(select(DayPlan).where(DayPlan.day == d)):
            session.delete(p)
    session.flush()
    ctx = state.planner_context(session, min(days)) if days else None
    for t in bundle.days:
        assert ctx is not None
        n = ctx.nutrition([s for s in bundle.sessions if s.day == t.day])
        session.add(
            DayPlan(
                day=t.day,
                kcal_target=t.kcal_target,
                protein_target_g=t.protein_target_g,
                fat_min_g=n.fat_min_g,
                carbs_g=max(0, (t.kcal_target - 4 * t.protein_target_g - 9 * n.fat_min_g) // 4),
                why=n.why if t.kcal_target == n.kcal_target else "",
                focus=t.focus,
                source=source,
                updated_at=utcnow(),
            )
        )
    for s in bundle.sessions:
        if s.day in days:
            session.add(
                PlannedSession(
                    day=s.day,
                    time=s.time,
                    kind=s.kind,
                    title=s.title,
                    description=s.description,
                    duration_min=s.duration_min,
                    distance_km=s.distance_km,
                    intensity=s.intensity,
                    source=source,
                )
            )
    session.flush()
    for d in days:
        _sync_done_from_workouts(session, d)
    session.commit()


def _sync_done_from_workouts(session: Session, day: date) -> None:
    """Si ya hay entrenos registrados ese día, marca como hechas las sesiones equivalentes."""
    planned = [
        s for s in state.sessions_between(session, day, day) if s.status == SessionStatus.planned
    ]
    for w in state.workouts_between(session, day, day):
        for s in planned:
            if same_family(s.kind, w.kind):
                s.status = SessionStatus.done
                session.add(s)
                planned.remove(s)
                break


MANUAL = "manual"  # día editado a mano en el calendario: nada automático lo vuelve a tocar


def manual_days(session: Session, days: set[date]) -> set[date]:
    if not days:
        return set()
    q = select(DayPlan).where(col(DayPlan.day).in_(sorted(days)), DayPlan.source == MANUAL)
    return {p.day for p in session.exec(q)}


def without_manual_days(session: Session, bundle: PlanBundle) -> PlanBundle:
    """Quita del bundle los días que el usuario ha editado a mano (mandan sus cambios)."""
    manual = manual_days(session, {t.day for t in bundle.days} | {s.day for s in bundle.sessions})
    if not manual:
        return bundle
    return PlanBundle(
        sessions=[s for s in bundle.sessions if s.day not in manual],
        days=[t for t in bundle.days if t.day not in manual],
        notes=bundle.notes,
    )


def mark_manual(session: Session, day: date) -> DayPlan:
    """Marca el día como editado a mano y ajusta sus objetivos a las sesiones que quedan.

    Las kcal y la proteína las recalcula el motor con las sesiones que quedan ese día
    (más entreno = más comida, y al revés)."""
    if missing_days(session, day, 1):
        ensure_plan(session, day, 1)
    plan = session.exec(select(DayPlan).where(DayPlan.day == day)).one()
    ctx = state.planner_context(session, day)
    sessions = [
        state.to_plan(x)
        for x in state.sessions_between(session, day, day)
        if x.status != SessionStatus.skipped
    ]
    n = ctx.nutrition(sessions)  # el motor recalcula con las sesiones que quedan
    plan.kcal_target = n.kcal_target
    plan.protein_target_g = n.protein_g
    plan.fat_min_g = n.fat_min_g
    plan.carbs_g = n.carbs_g
    plan.why = n.why
    plan.source = MANUAL
    plan.updated_at = utcnow()
    session.add(plan)
    session.commit()
    session.refresh(plan)
    return plan


def with_run_distances(bundle: PlanBundle) -> PlanBundle:
    """Toda carrera lleva km: si una sesión (p. ej. editada a mano) no los trae, se estiman con
    el ritmo de rodaje por defecto."""
    sessions = [
        s
        if not s.is_run or s.distance_km
        else s.model_copy(
            update={"distance_km": km_for(s.duration_min, int(DEFAULT_EASY_PACE_MIN_PER_KM * 60))}
        )
        for s in bundle.sessions
    ]
    return PlanBundle(sessions=sessions, days=bundle.days, notes=bundle.notes)


def apply_plan(session: Session, bundle: PlanBundle, source: str) -> EnforceResult:
    bundle = with_run_distances(without_manual_days(session, bundle))
    result = enforce(session, bundle)
    if result.violations:
        log.info(
            "plan.guardrails_applied",
            source=source,
            codes=sorted({v.code for v in result.violations}),
        )
    save_bundle(session, result.bundle, source)
    return result


def missing_days(session: Session, start: date, days: int) -> list[date]:
    have = state.day_plans_between(session, start, start + timedelta(days=days - 1))
    return [d for d in daterange(start, days) if d not in have]


def ensure_plan(session: Session, start: date, days: int = 7) -> list[date]:
    """Rellena con el motor los días sin plan. No pisa un plan que ya exista."""
    missing = missing_days(session, start, days)
    if not missing:
        return []
    first, n = missing[0], (missing[-1] - missing[0]).days + 1
    bundle = deterministic_generator(session, first, n)
    keep = set(missing)
    bundle = PlanBundle(
        sessions=[s for s in bundle.sessions if s.day in keep],
        days=[t for t in bundle.days if t.day in keep],
        notes=bundle.notes,
    )
    apply_plan(session, bundle, ENGINE)
    return missing


ENGINE = "engine"
LEGACY_FALLBACK = "fallback"  # planes base de la v1 (mismo origen: reglas)


def regenerate_plan(session: Session, today: date, days: int = 7) -> dict[str, Any]:
    """Rehace el plan de [hoy, hoy+days) con el motor. Las sesiones hechas y los días editados a
    mano se conservan."""
    bundle = deterministic_generator(session, today, days)
    result = apply_plan(session, bundle, ENGINE)
    return {"source": ENGINE, "violations": [v.message for v in result.violations]}


def refresh_fallback_focus(session: Session, today: date) -> int:
    """Recalcula el foco de los días futuros generados por el motor (p. ej. tras apuntar un
    examen). Los días editados a mano no se tocan."""
    ctx = state.planner_context(session, today)
    plans = session.exec(
        select(DayPlan).where(
            DayPlan.day >= today, col(DayPlan.source).in_((ENGINE, LEGACY_FALLBACK))
        )
    ).all()
    changed = 0
    for p in plans:
        sessions = [state.to_plan(x) for x in state.sessions_between(session, p.day, p.day)]
        focus = focus_for_day(p.day, sessions, ctx)
        if focus != p.focus:
            p.focus = focus
            p.updated_at = utcnow()
            session.add(p)
            changed += 1
    session.commit()
    return changed


def log_workout(session: Session, day: date, text: str) -> Workout:
    parsed = parse_workout(text)
    w = Workout(
        day=day,
        text=text.strip(),
        kind=parsed.kind,
        duration_min=parsed.duration_min,
        distance_km=parsed.distance_km,
    )
    session.add(w)
    # Marca como hecha la primera sesión (planificada o ya dada por saltada) de la misma familia.
    for s in state.sessions_between(session, day, day):
        if s.status != SessionStatus.done and same_family(s.kind, parsed.kind):
            s.status = SessionStatus.done
            session.add(s)
            break
    session.commit()
    session.refresh(w)
    return w


def training_checked(session: Session, day: date) -> bool:
    """¿Hay una marca manual de «entreno hecho» para ese día?"""
    q = (
        select(CheckEntry)
        .join(ChecklistItem, col(ChecklistItem.id) == col(CheckEntry.item_id))
        .where(
            CheckEntry.day == day,
            col(CheckEntry.done).is_(True),
            ChecklistItem.kind == ChecklistKind.training,
        )
    )
    return session.exec(q).first() is not None


def mark_day_done(session: Session, day: date) -> int:
    """Da por hechas las sesiones pendientes o saltadas del día. Devuelve cuántas cambió."""
    n = 0
    for s in state.sessions_between(session, day, day):
        if s.status != SessionStatus.done:
            s.status = SessionStatus.done
            session.add(s)
            n += 1
    session.commit()
    return n


def close_day(session: Session, day: date) -> list[PlanChange]:
    """Cierra el día: lo que sigue 'planned' pasa a 'skipped' y el motor decide qué hacer con cada
    sesión perdida (engine.replan): moverla dentro de la semana o descartarla, con su motivo.

    La sesión saltada se queda como 'skipped' (cuenta en el historial); si se mueve, se crea una
    copia en el día nuevo con source='replan'. Los objetivos del día de destino se recalculan
    (más entreno = más comida; nunca menos)."""
    if training_checked(session, day):
        # Marcó «entreno hecho» en la checklist: lo que quedaba pendiente se da por hecho.
        mark_day_done(session, day)
        return []
    missed = [
        s for s in state.sessions_between(session, day, day) if s.status == SessionStatus.planned
    ]
    for s in missed:
        s.status = SessionStatus.skipped
        session.add(s)
    session.commit()
    if not missed:
        return []
    ctx = state.planner_context(session, day)
    monday = week_start(day)
    manual = manual_days(session, set(daterange(monday, 7)))
    changes: list[PlanChange] = []
    for s in missed:
        live = [
            state.to_plan(x)
            for x in state.sessions_between(session, monday, monday + timedelta(days=6))
            if x.status == SessionStatus.planned
        ]
        move = replan_missed(state.to_plan(s), live, day, ctx.window)
        to_day = move.to_day
        reason = move.reason
        if to_day is not None and to_day in manual:
            to_day, reason = (
                None,
                f"{s.title}: el hueco libre es un día editado a mano; se descarta.",
            )
        if to_day is not None and move.to_time is not None:
            session.add(
                PlannedSession(
                    day=to_day,
                    time=move.to_time,
                    kind=s.kind,
                    title=s.title,
                    description=s.description,
                    duration_min=s.duration_min,
                    distance_km=s.distance_km,
                    intensity=s.intensity,
                    source="replan",
                )
            )
            session.flush()
            _retarget(session, ctx, to_day)
        change = PlanChange(
            day=day,
            title=s.title,
            from_day=s.day,
            to_day=to_day,
            to_time=move.to_time if to_day else None,
            reason=reason,
        )
        session.add(change)
        changes.append(change)
    session.commit()
    log.info(
        "plan.replanned",
        moved=sum(1 for c in changes if c.to_day),
        dropped=sum(1 for c in changes if not c.to_day),
    )
    return changes


def _retarget(session: Session, ctx: PlannerContext, d: date) -> None:
    """Recalcula los objetivos de `d` con sus sesiones vivas; nunca baja las kcal previstas."""
    plan = session.exec(select(DayPlan).where(DayPlan.day == d)).first()
    if plan is None or plan.source == MANUAL:
        return
    sessions = [
        state.to_plan(x)
        for x in state.sessions_between(session, d, d)
        if x.status != SessionStatus.skipped
    ]
    n = ctx.nutrition(sessions)
    if n.kcal_target >= plan.kcal_target:
        plan.kcal_target, plan.carbs_g, plan.why = n.kcal_target, n.carbs_g, n.why
    plan.protein_target_g, plan.fat_min_g = n.protein_g, n.fat_min_g
    plan.updated_at = utcnow()
    session.add(plan)


def plan_changes(session: Session, since: date) -> list[PlanChange]:
    q = (
        select(PlanChange)
        .where(PlanChange.day >= since)
        .order_by(col(PlanChange.created_at).desc())
    )
    return list(session.exec(q))
