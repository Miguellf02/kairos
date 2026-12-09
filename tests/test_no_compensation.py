"""Guardrail de servicio: un exceso hoy nunca baja las kcal de mañana."""

from __future__ import annotations

from datetime import timedelta

from sqlmodel import Session

from kairos.infra.models import Meal, MealStatus
from kairos.services import plan as plan_svc
from kairos.services import state
from tests.conftest import TODAY


def _targets(session: Session) -> dict[object, tuple[int, int]]:
    plans = state.day_plans_between(session, TODAY + timedelta(days=1), TODAY + timedelta(days=7))
    return {d: (p.kcal_target, p.protein_target_g) for d, p in plans.items()}


def test_overeating_today_does_not_lower_tomorrow(session: Session) -> None:
    plan_svc.regenerate_plan(session, TODAY, days=8)
    before = _targets(session)
    session.add(
        Meal(day=TODAY, text="Atracón", kcal=5200, protein_g=90, status=MealStatus.corrected)
    )
    session.commit()
    plan_svc.regenerate_plan(session, TODAY, days=8)
    assert _targets(session) == before
