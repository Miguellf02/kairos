"""Comunidad (docs/COMMUNITY.md): ficha opt-in, coincidencias, propuestas, mensajes,
bloqueos y denuncias. Toda la lógica en services/community.py."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from kairos.api.auth import current_user_id, get_session, require_auth
from kairos.api.routes import get_today
from kairos.engine import community as eng
from kairos.services import community as svc

router = APIRouter(
    prefix="/api/community", dependencies=[Depends(require_auth)], tags=["community"]
)


def _run[T](fn: Callable[[], T]) -> T:
    try:
        return fn()
    except svc.CommunityError as e:
        raise HTTPException(e.status, e.detail) from e


class ProfileBody(BaseModel):
    alias: str = Field(max_length=24)
    city: str
    slots: list[str] = []
    disciplines: list[str] = []
    goal_name: str | None = Field(default=None, max_length=80)
    goal_date: date | None = None
    goal_distance_km: float | None = Field(default=None, gt=0, le=300)
    visible: bool = True


class IntroBody(BaseModel):
    to_profile_id: int
    note: str = Field(default="", max_length=svc.NOTE_MAX_LEN)


class MessageBody(BaseModel):
    text: str = Field(max_length=eng.MESSAGE_MAX_LEN)


class ProfileRef(BaseModel):
    profile_id: int


class ReportBody(BaseModel):
    profile_id: int
    reason: str
    details: str = Field(default="", max_length=1000)


@router.get("")
def overview(
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
    today: date = Depends(get_today),
) -> dict[str, Any]:
    return {
        "profile": svc.profile_json(svc.my_profile(session, user_id)),
        "defaults": svc.defaults(session, today),
        "cities": list(eng.CITIES),
        "slots": [{"id": s, "label": eng.SLOT_LABEL[s]} for s in eng.SLOTS],
        "disciplines": list(eng.DISCIPLINES),
        "report_reasons": list(svc.REPORT_REASONS),
        "limits": {
            "min_profiles_per_city": eng.MIN_PROFILES_PER_CITY,
            "intros_per_week": eng.INTROS_PER_WEEK,
            "messages_before_contact": eng.SAFE_MESSAGES_BEFORE_CONTACT,
        },
    }


@router.put("/profile")
def save_profile(
    body: ProfileBody,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
    today: date = Depends(get_today),
) -> dict[str, Any] | None:
    data = svc.ProfileIn(**body.model_dump())
    return svc.profile_json(_run(lambda: svc.save_profile(session, user_id, data, today)))


@router.delete("/profile")
def leave(
    session: Session = Depends(get_session), user_id: int = Depends(current_user_id)
) -> dict[str, bool]:
    svc.leave(session, user_id)
    return {"ok": True}


@router.get("/matches")
def matches(
    session: Session = Depends(get_session), user_id: int = Depends(current_user_id)
) -> dict[str, Any]:
    return _run(lambda: svc.matches_json(session, user_id))


@router.get("/intros")
def intros(
    session: Session = Depends(get_session), user_id: int = Depends(current_user_id)
) -> dict[str, list[dict[str, Any]]]:
    return _run(lambda: svc.intros_json(session, user_id))


@router.post("/intros")
def send_intro(
    body: IntroBody,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> dict[str, Any]:
    intro = _run(lambda: svc.send_intro(session, user_id, body.to_profile_id, body.note))
    return {"id": intro.id, "status": intro.status}


def _intro_out(fn: Callable[[], Any]) -> dict[str, Any]:
    intro = _run(fn)
    return {"id": intro.id, "status": intro.status}


@router.post("/intros/{intro_id}/accept")
def accept(
    intro_id: int,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> dict[str, Any]:
    return _intro_out(lambda: svc.respond(session, user_id, intro_id, True))


@router.post("/intros/{intro_id}/decline")
def decline(
    intro_id: int,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> dict[str, Any]:
    return _intro_out(lambda: svc.respond(session, user_id, intro_id, False))


@router.post("/intros/{intro_id}/close")
def close(
    intro_id: int,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> dict[str, Any]:
    return _intro_out(lambda: svc.close(session, user_id, intro_id))


@router.get("/intros/{intro_id}/messages")
def list_messages(
    intro_id: int,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> list[dict[str, Any]]:
    return _run(lambda: svc.messages(session, user_id, intro_id))


@router.post("/intros/{intro_id}/messages")
def post_message(
    intro_id: int,
    body: MessageBody,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> dict[str, Any]:
    msg = _run(lambda: svc.post_message(session, user_id, intro_id, body.text))
    return {"id": msg.id, "mine": True, "text": msg.text, "created_at": msg.created_at.isoformat()}


@router.get("/blocks")
def blocks(
    session: Session = Depends(get_session), user_id: int = Depends(current_user_id)
) -> list[dict[str, Any]]:
    return _run(lambda: svc.blocks_json(session, user_id))


@router.post("/blocks")
def block(
    body: ProfileRef,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> dict[str, bool]:
    _run(lambda: svc.block(session, user_id, body.profile_id))
    return {"ok": True}


@router.delete("/blocks/{profile_id}")
def unblock(
    profile_id: int,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> dict[str, bool]:
    _run(lambda: svc.unblock(session, user_id, profile_id))
    return {"ok": True}


@router.post("/reports")
def report(
    body: ReportBody,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> dict[str, bool]:
    _run(lambda: svc.report(session, user_id, body.profile_id, body.reason, body.details))
    return {"ok": True}
