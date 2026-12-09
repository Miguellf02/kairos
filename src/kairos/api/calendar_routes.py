"""Calendario: vista por días y CRUD de eventos (recordatorios, exámenes, entregas, eventos)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlmodel import Session

from kairos.api.auth import get_session, require_auth
from kairos.api.routes import get_today
from kairos.infra.models import CalendarEvent, EventKind
from kairos.services import calendar as cal
from kairos.services import plan as plan_svc

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)], tags=["calendario"])


@router.get("/calendar")
def get_calendar(start: date, end: date, db: Session = Depends(get_session)) -> dict[str, Any]:
    if end < start:
        raise HTTPException(422, "end debe ser posterior a start")
    if (end - start).days + 1 > cal.MAX_RANGE_DAYS:
        raise HTTPException(422, f"Máximo {cal.MAX_RANGE_DAYS} días por consulta")
    return cal.build_calendar(db, start, end)


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    kind: EventKind = EventKind.reminder
    day: date
    end_day: date | None = None
    time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    notes: str = Field(default="", max_length=2000)
    done: bool = False

    @model_validator(mode="after")
    def _check_range(self) -> EventIn:
        if self.end_day is not None:
            if self.end_day < self.day:
                raise ValueError("La fecha de fin no puede ser anterior a la de inicio")
            if self.end_day == self.day:
                self.end_day = None
            elif (self.end_day - self.day) > timedelta(days=366):
                raise ValueError("Un evento no puede durar más de un año")
        return self


@router.get("/events")
def list_events(start: date, end: date, db: Session = Depends(get_session)) -> list[CalendarEvent]:
    return cal.events_between(db, start, end)


@router.post("/events")
def create_event(
    body: EventIn, db: Session = Depends(get_session), today: date = Depends(get_today)
) -> CalendarEvent:
    e = CalendarEvent(**body.model_dump())
    db.add(e)
    db.commit()
    db.refresh(e)
    _after_change(db, today, e)
    db.refresh(e)  # el recálculo del foco hace commit y expira `e`
    return e


def _after_change(db: Session, today: date, *events: CalendarEvent | EventIn) -> None:
    if any(e.kind in cal.DEADLINE_KINDS for e in events):
        plan_svc.refresh_fallback_focus(db, today)


def _get(db: Session, event_id: int) -> CalendarEvent:
    e = db.get(CalendarEvent, event_id)
    if e is None:
        raise HTTPException(404, "Evento no encontrado")
    return e


@router.put("/events/{event_id}")
def update_event(
    event_id: int,
    body: EventIn,
    db: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> CalendarEvent:
    e = _get(db, event_id)
    was_deadline = e.kind in cal.DEADLINE_KINDS
    for k, v in body.model_dump().items():
        setattr(e, k, v)
    db.add(e)
    db.commit()
    db.refresh(e)
    if was_deadline or e.kind in cal.DEADLINE_KINDS:
        plan_svc.refresh_fallback_focus(db, today)
    db.refresh(e)  # el recálculo del foco hace commit y expira `e`
    return e


@router.delete("/events/{event_id}")
def delete_event(
    event_id: int, db: Session = Depends(get_session), today: date = Depends(get_today)
) -> dict[str, bool]:
    e = _get(db, event_id)
    kind = e.kind
    db.delete(e)
    db.commit()
    if kind in cal.DEADLINE_KINDS:
        plan_svc.refresh_fallback_focus(db, today)
    return {"ok": True}
