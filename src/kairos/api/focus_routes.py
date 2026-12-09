"""Foco: plan diario por bloques hacia una fecha (services/focus.py, engine/focus.py)."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlmodel import Session, select

from kairos.api.auth import get_session, require_auth
from kairos.api.routes import get_today
from kairos.infra.models import Focus, FocusBlock
from kairos.services import focus as focus_svc

router = APIRouter(prefix="/api/focus", dependencies=[Depends(require_auth)], tags=["focus"])


class DayRule(BaseModel):
    cap: int | None = Field(default=None, ge=0, le=900)
    note: str = Field(default="", max_length=200)


class FocusIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    target_label: str = Field(default="", max_length=60)
    target_date: date
    start: date
    end: date
    weekday_cap_min: int = Field(default=90, ge=0, le=900)
    weekend_cap_min: int = Field(default=240, ge=0, le=900)
    days: dict[date, DayRule] = Field(default_factory=dict)
    areas: list[str] = Field(default_factory=list, max_length=12)
    rules: str = Field(default="", max_length=4000)
    archived: bool = False

    @model_validator(mode="after")
    def _dates(self) -> FocusIn:
        if self.end < self.start:
            raise ValueError("El último día no puede ser antes del primero")
        if (self.end - self.start).days > 366:
            raise ValueError("Un foco dura como mucho un año")
        return self

    def row(self) -> dict[str, Any]:
        data = self.model_dump()
        data["days"] = {
            d.isoformat(): r.model_dump()
            for d, r in self.days.items()
            if r.cap is not None or r.note
        }
        data["areas"] = [a.strip() for a in self.areas if a.strip()]
        return data


class BlockIn(BaseModel):
    day: date
    minutes: int = Field(ge=5, le=900)
    title: str = Field(min_length=1, max_length=160)
    deliverable: str = Field(default="", max_length=1000)
    area: str = Field(default="", max_length=60)
    protected: bool = False
    status: Literal["pending", "done", "partial", "missed", "cut"] = "pending"


class OutcomeIn(BaseModel):
    outcome: Literal["done", "partial", "missed"]
    remaining_min: int | None = Field(default=None, ge=0, le=900)


def _focus(db: Session, focus_id: int) -> Focus:
    f = db.get(Focus, focus_id)
    if f is None:
        raise HTTPException(404, "Foco no encontrado")
    return f


def _block(db: Session, block_id: int) -> FocusBlock:
    b = db.get(FocusBlock, block_id)
    if b is None:
        raise HTTPException(404, "Bloque no encontrado")
    return b


@router.get("")
def get_current(
    db: Session = Depends(get_session), today: date = Depends(get_today)
) -> dict[str, Any] | None:
    f = focus_svc.current(db, today)
    return focus_svc.focus_json(db, f, today) if f else None


@router.get("/today")
def get_today_focus(
    day: date | None = None, db: Session = Depends(get_session), today: date = Depends(get_today)
) -> dict[str, Any] | None:
    return focus_svc.summary(db, day or today)


@router.post("")
def create_focus(
    body: FocusIn, db: Session = Depends(get_session), today: date = Depends(get_today)
) -> dict[str, Any]:
    f = Focus(**body.row())
    db.add(f)
    db.commit()
    db.refresh(f)
    return focus_svc.focus_json(db, f, today)


@router.put("/{focus_id}")
def update_focus(
    focus_id: int,
    body: FocusIn,
    db: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> dict[str, Any]:
    f = _focus(db, focus_id)
    for k, v in body.row().items():
        setattr(f, k, v)
    db.add(f)
    db.commit()
    db.refresh(f)
    return focus_svc.focus_json(db, f, today)


@router.delete("/{focus_id}")
def delete_focus(focus_id: int, db: Session = Depends(get_session)) -> dict[str, bool]:
    f = _focus(db, focus_id)
    for b in db.exec(select(FocusBlock).where(FocusBlock.focus_id == focus_id)):
        db.delete(b)
    db.delete(f)
    db.commit()
    return {"ok": True}


@router.post("/{focus_id}/blocks")
def add_block(focus_id: int, body: BlockIn, db: Session = Depends(get_session)) -> FocusBlock:
    _focus(db, focus_id)
    b = FocusBlock(focus_id=focus_id, **body.model_dump())
    db.add(b)
    db.commit()
    db.refresh(b)
    return b


@router.put("/blocks/{block_id}")
def update_block(block_id: int, body: BlockIn, db: Session = Depends(get_session)) -> FocusBlock:
    b = _block(db, block_id)
    for k, v in body.model_dump().items():
        setattr(b, k, v)
    db.add(b)
    db.commit()
    db.refresh(b)
    return b


@router.delete("/blocks/{block_id}")
def delete_block(block_id: int, db: Session = Depends(get_session)) -> dict[str, bool]:
    db.delete(_block(db, block_id))
    db.commit()
    return {"ok": True}


@router.post("/blocks/{block_id}/outcome")
def mark_block(
    block_id: int,
    body: OutcomeIn,
    db: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> dict[str, Any]:
    _block(db, block_id)
    try:
        changes = focus_svc.record(db, block_id, body.outcome, today, body.remaining_min)
    except focus_svc.FocusError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True, "changes": changes}
