"""Calendario: junta en una vista por días los eventos del usuario, los entrenos del plan, los
deadlines de los objetivos y las fechas clave del maratón."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import or_
from sqlmodel import Session, col, select

from kairos.engine.planner import sessions_for_day
from kairos.infra.models import CalendarEvent, EventKind, Goal
from kairos.services import state

MAX_RANGE_DAYS = 62  # un mes visible con las semanas de los bordes


# Lo que cuenta como "fecha límite" para el planificador y el foco del día.
DEADLINE_KINDS = (EventKind.exam, EventKind.deadline)


def events_between(session: Session, start: date, end: date) -> list[CalendarEvent]:
    """Eventos que tocan algún día de [start, end] (los de varios días incluidos)."""
    q = (
        select(CalendarEvent)
        .where(
            CalendarEvent.day <= end,
            or_(
                col(CalendarEvent.day) >= start,
                col(CalendarEvent.end_day).is_not(None) & (col(CalendarEvent.end_day) >= start),
            ),
        )
        .order_by(col(CalendarEvent.day), col(CalendarEvent.time))
    )
    return list(session.exec(q))


def covers(e: CalendarEvent, d: date) -> bool:
    return e.day <= d <= (e.end_day or e.day)


def event_json(e: CalendarEvent) -> dict[str, Any]:
    return e.model_dump(mode="json")


def _sort_key(e: CalendarEvent) -> tuple[int, str]:
    return (0 if e.time is None else 1, e.time or "")


def build_calendar(session: Session, start: date, end: date) -> dict[str, Any]:
    events = events_between(session, start, end)
    sessions = state.sessions_between(session, start, end)
    planned_days = set(state.day_plans_between(session, start, end))
    goals = session.exec(
        select(Goal).where(
            col(Goal.archived).is_(False),
            col(Goal.deadline).is_not(None),
            col(Goal.deadline) >= start,
            col(Goal.deadline) <= end,
        )
    ).all()
    ctx = (
        state.planner_context(session, start)
        if len(planned_days) < (end - start).days + 1
        else None
    )

    prog = state.program(session, start)
    key_dates = prog.key_dates()
    days = []
    d = start
    while d <= end:
        if d in planned_days:
            day_sessions = [
                {
                    "id": s.id,
                    "time": s.time,
                    "kind": s.kind.value,
                    "title": s.title,
                    "description": s.description,
                    "duration_min": s.duration_min,
                    "distance_km": s.distance_km,
                    "status": s.status.value,
                    "preview": False,
                }
                for s in sessions
                if s.day == d
            ]
        else:
            # Sin plan guardado todavía: se enseña lo que generaría el planificador (no se guarda).
            assert ctx is not None
            day_sessions = [
                {
                    "id": None,
                    "time": s.time,
                    "kind": s.kind.value,
                    "title": s.title,
                    "description": s.description,
                    "duration_min": s.duration_min,
                    "distance_km": s.distance_km,
                    "status": "planned",
                    "preview": True,
                }
                for s in sessions_for_day(d, ctx)
            ]
        days.append(
            {
                "date": d.isoformat(),
                "phase": prog.phase(d).label,
                "sessions": day_sessions,
                "events": [
                    event_json(e)
                    for e in sorted((e for e in events if covers(e, d)), key=_sort_key)
                ],
                "goals": [{"id": g.id, "title": g.title} for g in goals if g.deadline == d],
                "key": key_dates.get(d),
            }
        )
        d += timedelta(days=1)
    return {"start": start.isoformat(), "end": end.isoformat(), "days": days}


def upcoming_deadlines(session: Session, start: date, days: int) -> list[CalendarEvent]:
    """Exámenes y entregas pendientes en los próximos `days` días (desde `start` inclusive)."""
    q = (
        select(CalendarEvent)
        .where(
            col(CalendarEvent.kind).in_(DEADLINE_KINDS),
            col(CalendarEvent.done).is_(False),
            CalendarEvent.day >= start,
            CalendarEvent.day <= start + timedelta(days=days),
        )
        .order_by(col(CalendarEvent.day), col(CalendarEvent.time))
    )
    return list(session.exec(q))


def events_on(session: Session, d: date) -> list[CalendarEvent]:
    return sorted(events_between(session, d, d), key=_sort_key)
