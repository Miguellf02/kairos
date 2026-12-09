"""Orquestación de los agentes + respaldos deterministas cuando no hay IA."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlmodel import Session, select

from kairos.ai.client import LLMClient, get_client
from kairos.engine.calendar import week_start
from kairos.infra.db import session_scope
from kairos.infra.log import get_logger
from kairos.infra.models import (
    DailyReview,
    Meal,
    MealStatus,
    StrategyReview,
    utcnow,
)
from kairos.infra.settings import get_settings
from kairos.services import deviations as deviations_svc
from kairos.services import foods, state
from kairos.services import plan as plan_svc
from kairos.services import review as review_svc
from kairos.services import strategy as strategy_svc

log = get_logger(__name__)


def client() -> LLMClient:
    return get_client(get_settings())


def ai_available() -> tuple[bool, str]:
    return client().status()


# =========================================================================== comida


def estimate_meal(meal_id: int, uid: int) -> None:
    """Se ejecuta en segundo plano tras crear una comida que la BD local no resolvió del todo.
    BD para lo reconocido, LLM para el resto (services/foods.py). Nunca lanza."""
    settings = get_settings()
    with session_scope(uid=uid) as session:
        meal = session.get(Meal, meal_id)
        if meal is None or meal.status == MealStatus.corrected:
            return
        if foods.resolve_local(session, meal):
            return
        foods.resolve_with_ai(session, meal, client(), settings.llm_timeout_s)


# =========================================================================== plan
# El plan lo genera el motor (engine.training + engine.nutrition): ver services/plan.py.


def regenerate_plan(session: Session, today: date, days: int = 7) -> dict[str, Any]:
    """Compatibilidad: rehace el plan desde hoy con el motor (ya no interviene la IA)."""
    return plan_svc.regenerate_plan(session, today, days)


# =========================================================================== revisión diaria


def run_daily_review(session: Session, day: date, use_ai: bool = True) -> DailyReview:
    """Revisión del día (21:30). Los datos los calcula el motor (services/review.py); el LLM,
    si está disponible, solo los redacta y su texto se valida. Sin IA: plantilla."""
    settings = get_settings()
    tomorrow = day + timedelta(days=1)
    plan_svc.ensure_plan(session, week_start(day), 14)
    comp = state.compliance_between(session, day, day, tomorrow)[day]
    # El día se cierra antes de revisar: lo no hecho queda 'skipped' (si luego registras el
    # entreno, se marca como hecho igualmente) y lo perdido se recoloca por reglas.
    changes = plan_svc.close_day(session, day)
    devs = deviations_svc.active(session, tomorrow)  # ventana que termina en `day`
    facts = review_svc.day_facts(session, day, comp, devs, changes)
    if use_ai and ai_available()[0]:
        lines, author, issues = review_svc.write_lines(
            client(), session, facts, settings.llm_timeout_s
        )
    else:
        lines, author, issues = review_svc.template_lines(facts), "template", []
    m = facts["manana"]
    content: dict[str, Any] = {
        "facts": facts,
        "lines": lines,
        "author": author,
        # Claves que ya consumen la UI y los emails:
        "summary": " ".join(lines[:2]),
        "done": facts["hecho"],
        "missed": facts["sin_hacer"],
        "pending": facts["sin_marcar"],
        "score": facts["puntuacion"],
        "ratio": round(comp.ratio, 3),
        "deviations": facts["desviaciones"],
        "improvements": facts["ajustes"],
        "action": facts["accion"],
        "tomorrow": "; ".join(m["sesiones"]) or "Descanso real",
        "focus_tomorrow": m["foco"],
        "replan_changes": facts["cambios_plan"],
        "active_deviations": deviations_svc.to_json(devs),
    }
    if issues:
        content["rejected"] = issues[:10]
    review = session.exec(select(DailyReview).where(DailyReview.day == day)).first()
    if review is None:
        review = DailyReview(day=day)
    review.content = content
    review.ai = author == "ai"
    review.created_at = utcnow()
    session.add(review)
    session.commit()
    session.refresh(review)
    return review


# =========================================================================== Strategist


def run_strategy(session: Session, today: date, use_ai: bool = True) -> StrategyReview:
    settings = get_settings()
    llm = client() if use_ai and ai_available()[0] else None
    return strategy_svc.run(session, today, llm, settings.llm_timeout_s)
