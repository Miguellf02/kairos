"""Cuenta: estado del onboarding y exportación de todos tus datos."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlmodel import Session, SQLModel, col, func, select

from kairos import __version__
from kairos.api.auth import get_session, require_auth
from kairos.brand import BRAND
from kairos.infra.models import (
    CalendarEvent,
    CheckEntry,
    ChecklistItem,
    CommunityProfile,
    DailyReview,
    DayPlan,
    Food,
    Goal,
    Meal,
    PlanChange,
    PlannedSession,
    Profile,
    StrategyReview,
    WeightEntry,
    Workout,
)

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)], tags=["account"])

# Lo que es tuyo. Fuera: usuarios y contraseñas, registros de agentes y emails, caché de comida.
EXPORT_TABLES: dict[str, type[SQLModel]] = {
    "profile": Profile,
    "goals": Goal,
    "checklist": ChecklistItem,
    "checks": CheckEntry,
    "meals": Meal,
    "workouts": Workout,
    "weights": WeightEntry,
    "day_plans": DayPlan,
    "sessions": PlannedSession,
    "plan_changes": PlanChange,
    "events": CalendarEvent,
    "daily_reviews": DailyReview,
    "strategy_reviews": StrategyReview,
    "community_profile": CommunityProfile,
}


class OnboardingStatus(BaseModel):
    needed: bool
    has_weight: bool
    has_reference_race: bool


@router.get("/onboarding")
def onboarding(db: Session = Depends(get_session)) -> OnboardingStatus:
    """Hace falta onboarding mientras no haya ni un peso ni una comida: cuenta recién creada."""
    weights = db.exec(select(func.count()).select_from(WeightEntry)).one()
    meals = db.exec(select(func.count()).select_from(Meal)).one()
    profile = db.exec(select(Profile)).first()
    return OnboardingStatus(
        needed=weights == 0 and meals == 0,
        has_weight=weights > 0,
        has_reference_race=bool(profile and profile.ref_race_km),
    )


def export_data(db: Session) -> dict[str, Any]:
    out: dict[str, Any] = {
        "app": BRAND.name,
        "version": __version__,
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    for name, model in EXPORT_TABLES.items():
        rows = db.exec(select(model)).all()
        out[name] = [r.model_dump(mode="json") for r in rows]
    personal = db.exec(select(Food).where(col(Food.owner_id).is_not(None))).all()
    out["personal_foods"] = [f.model_dump(mode="json") for f in personal]
    return out


@router.get("/export")
def export(db: Session = Depends(get_session)) -> Response:
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    body = json.dumps(export_data(db), ensure_ascii=False, indent=1)
    return Response(
        body,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{BRAND.slug}-{stamp}.json"'},
    )
