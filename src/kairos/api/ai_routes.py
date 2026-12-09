"""Endpoints de IA, agentes y emails."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from kairos.api.auth import get_session, require_auth
from kairos.api.routes import get_today
from kairos.infra.db import session_uid
from kairos.infra.models import DailyReview, Meal, MealStatus, StrategyReview
from kairos.infra.settings import Settings, get_settings
from kairos.services import ai
from kairos.services import plan as plan_svc

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


@router.get("/ai/status")
def ai_status(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    ok, detail = ai.ai_available()
    from kairos.infra.scheduler import jobs_status

    return {
        "enabled": settings.llm_enabled,
        "available": ok,
        "detail": detail,
        "provider": ai.client().name,
        "smtp_configured": settings.smtp_configured,
        "scheduler": jobs_status(),
    }


@router.post("/meals/{meal_id}/estimate")
def reestimate_meal(meal_id: int, db: Session = Depends(get_session)) -> Meal:
    meal = db.get(Meal, meal_id)
    if meal is None:
        raise HTTPException(404, "Comida no encontrada")
    meal.status = MealStatus.pending
    db.add(meal)
    db.commit()
    ai.estimate_meal(meal_id, session_uid(db))
    db.refresh(meal)
    return meal


class RegenerateIn(BaseModel):
    days: int = Field(default=7, ge=1, le=14)


@router.post("/plan/regenerate")
def regenerate(
    body: RegenerateIn, db: Session = Depends(get_session), today: date = Depends(get_today)
) -> dict[str, Any]:
    return plan_svc.regenerate_plan(db, today, body.days)


@router.post("/reviews/{day}/run")
def run_review(day: date, db: Session = Depends(get_session)) -> DailyReview:
    return ai.run_daily_review(db, day)


@router.post("/agents/strategist/run")
def run_strategist(
    db: Session = Depends(get_session), today: date = Depends(get_today)
) -> StrategyReview:
    # Sin IA devuelve la versión de plantilla (content.author = "template").
    return ai.run_strategy(db, today)


@router.post("/emails/{kind}/send")
def send_email_now(
    kind: Literal["morning", "evening"],
    db: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> dict[str, Any]:
    from kairos.services.emails.jobs import send_evening, send_morning

    fn = send_morning if kind == "morning" else send_evening
    try:
        return fn(db, today, force=True)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc
