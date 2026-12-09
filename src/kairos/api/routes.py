"""Routers de la API (todos requieren sesión)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from kairos.api.auth import get_session, require_auth
from kairos.engine.calendar import today_local, week_start
from kairos.engine.compliance import DayCompliance, item_streak, streak
from kairos.engine.energy import AdaptiveTDEE
from kairos.engine.weight import project
from kairos.infra.db import session_uid
from kairos.infra.models import (
    AgentRun,
    CheckEntry,
    ChecklistItem,
    ChecklistKind,
    DailyReview,
    Food,
    Goal,
    Horizon,
    Meal,
    MealStatus,
    PlannedSession,
    Profile,
    SessionKind,
    SessionStatus,
    StrategyReview,
    WeightEntry,
    Workout,
    utcnow,
)
from kairos.infra.settings import Settings, get_settings
from kairos.services import calendar as cal
from kairos.services import deviations as deviations_svc
from kairos.services import foods as foods_svc
from kairos.services import plan as plan_svc
from kairos.services import state

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])

DbSession = Session


def get_today(settings: Settings = Depends(get_settings)) -> date:
    return today_local(settings.tz)


# ---------------------------------------------------------------------------- serialización


def compliance_json(dc: DayCompliance) -> dict[str, Any]:
    return {
        "date": dc.day.isoformat(),
        "done": dc.done,
        "total": dc.total,
        "ratio": round(dc.ratio, 3),
        "score": dc.score,
        "is_done_day": dc.is_done_day,
        "items": [
            {
                "item_id": i.item_id,
                "label": i.label,
                "kind": i.kind.value,
                "done": i.done,
                "source": i.source,
                "weight": i.weight,
            }
            for i in dc.items
        ],
    }


def session_json(s: PlannedSession) -> dict[str, Any]:
    return s.model_dump(mode="json")


# ---------------------------------------------------------------------------- dashboard


@router.get("/dashboard")
def dashboard(
    day: date | None = None,
    db: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> dict[str, Any]:
    d = day or today
    plan_svc.ensure_plan(db, week_start(d), 14)
    goals = state.active_goals(db)
    plan = state.day_plans_between(db, d, d).get(d)
    kcal, protein, n_meals, pending = state.intake(db, d)
    monday = week_start(d)
    week = state.compliance_between(db, monday, monday + timedelta(days=6), today)
    hist = state.compliance_between(db, state.history_start(db, d, 60), d, today)
    week_sessions = state.sessions_between(db, monday, monday + timedelta(days=6))
    points = state.weight_points(db, since=d - timedelta(days=90))
    profile = state.get_profile(db)
    prog = state.program(db, d)
    phase = prog.phase(d)
    nxt = d + timedelta(days=1)
    next_plan = state.day_plans_between(db, nxt, nxt).get(nxt)
    return {
        "next": {
            "date": nxt.isoformat(),
            "sessions": [session_json(s) for s in state.sessions_between(db, nxt, nxt)],
            "kcal_target": next_plan.kcal_target if next_plan else None,
            "protein_target_g": next_plan.protein_target_g if next_plan else None,
            "focus": next_plan.focus if next_plan else "",
        },
        "date": d.isoformat(),
        "today": today.isoformat(),
        "phase": {"name": phase.name, "label": phase.label, "week": phase.week},
        "days_to_race": prog.days_to_race(d),
        "race": {"name": prog.race_name, "date": prog.race_date.isoformat()}
        if prog.race_date
        else None,
        "program": "custom" if prog.custom else "general",
        "goals": {
            h.value: [g.model_dump(mode="json") for g in goals if g.horizon == h] for h in Horizon
        },
        "plan": {
            "sessions": [session_json(s) for s in state.sessions_between(db, d, d)],
            "kcal_target": plan.kcal_target if plan else None,
            "protein_target_g": plan.protein_target_g if plan else None,
            "fat_min_g": plan.fat_min_g if plan else None,
            "carbs_g": plan.carbs_g if plan else None,
            "why": plan.why if plan else "",
            "focus": plan.focus if plan else "",
            "source": plan.source if plan else None,
        },
        "energy": energy_json(state.energy_balance(db, d)),
        "intake": {
            "kcal": round(kcal),
            "protein_g": round(protein),
            "meals": n_meals,
            "pending": pending,
        },
        "checklist": compliance_json(hist[d]),
        "week": {
            "days": [
                {
                    **compliance_json(c),
                    "sessions_planned": sum(1 for s in week_sessions if s.day == dd),
                    "sessions_done": sum(
                        1 for s in week_sessions if s.day == dd and s.status == SessionStatus.done
                    ),
                }
                for dd, c in sorted(week.items())
            ],
            "runs_planned": sum(1 for s in week_sessions if s.kind in ("run", "long_run")),
            "sessions_planned": len(week_sessions),
            "sessions_done": sum(1 for s in week_sessions if s.status == SessionStatus.done),
        },
        "agenda": {
            "today": [cal.event_json(e) for e in cal.events_on(db, d)],
            "upcoming": [
                cal.event_json(e) for e in cal.upcoming_deadlines(db, d + timedelta(days=1), 14)
            ],
        },
        "streak": streak(hist, d),
        "deviations": deviations_svc.to_json(deviations_svc.active(db, today)),
        "workouts": [w.model_dump(mode="json") for w in state.workouts_between(db, d, d)],
        "weight": weight_json(db, points, profile),
    }


def weight_json(db: Session, points: list[Any], profile: Profile) -> dict[str, Any]:
    trend = state.weight_trend(db)
    entries = [(p.day, p.kg) for p in state.weight_points(db)]
    proj = (
        project(entries, profile.target_date, profile.target_weight_kg)
        if profile.target_date
        else None
    )
    return {
        "points": [
            {"date": p.day.isoformat(), "kg": p.kg, "avg7": p.avg7, "trend": trend.get(p.day)}
            for p in points
        ],
        "current_avg7": points[-1].avg7 if points else None,
        "current_trend": round(trend[max(trend)], 1) if trend else None,
        "rate_kg_week": state.loss_rate(db),
        "start_kg": profile.start_weight_kg,
        "target_kg": profile.target_weight_kg,
        "target_date": profile.target_date.isoformat() if profile.target_date else None,
        "projection": (
            {
                "date": proj.day.isoformat(),
                "kg": proj.kg,
                "low": proj.low,
                "high": proj.high,
                "reach_target_on": proj.reach_target_on.isoformat()
                if proj.reach_target_on
                else None,
            }
            if proj
            else None
        ),
    }


def energy_json(e: AdaptiveTDEE) -> dict[str, Any]:
    return {
        "tdee_observed": e.observed,
        "tdee_theoretical": e.theoretical,
        "correction": e.correction,
        "confidence": e.confidence,
        "days": e.days,
    }


# ---------------------------------------------------------------------------- checklist / check


class ChecklistItemIn(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    kind: ChecklistKind = ChecklistKind.manual
    active: bool = True
    active_until: date | None = None
    weight: float | None = Field(default=None, ge=0, le=10)  # None = el del tipo


@router.get("/checklist")
def list_checklist(db: Session = Depends(get_session)) -> list[ChecklistItem]:
    return state.checklist_items(db, include_inactive=True)


@router.post("/checklist")
def create_checklist_item(
    body: ChecklistItemIn, db: Session = Depends(get_session)
) -> ChecklistItem:
    pos = len(state.checklist_items(db, include_inactive=True))
    item = ChecklistItem(**body.model_dump(), position=pos)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.put("/checklist/{item_id}")
def update_checklist_item(
    item_id: int, body: ChecklistItemIn, db: Session = Depends(get_session)
) -> ChecklistItem:
    item = db.get(ChecklistItem, item_id)
    if item is None:
        raise HTTPException(404, "Ítem no encontrado")
    for k, v in body.model_dump().items():
        setattr(item, k, v)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.delete("/checklist/{item_id}")
def delete_checklist_item(item_id: int, db: Session = Depends(get_session)) -> dict[str, bool]:
    item = db.get(ChecklistItem, item_id)
    if item is None:
        raise HTTPException(404, "Ítem no encontrado")
    for e in db.exec(select(CheckEntry).where(CheckEntry.item_id == item_id)):
        db.delete(e)
    db.delete(item)
    db.commit()
    return {"ok": True}


class ReorderIn(BaseModel):
    ids: list[int]


@router.post("/checklist/reorder")
def reorder_checklist(body: ReorderIn, db: Session = Depends(get_session)) -> dict[str, bool]:
    for pos, item_id in enumerate(body.ids):
        item = db.get(ChecklistItem, item_id)
        if item:
            item.position = pos
            db.add(item)
    db.commit()
    return {"ok": True}


@router.get("/check/{day}")
def get_check(
    day: date, db: Session = Depends(get_session), today: date = Depends(get_today)
) -> dict[str, Any]:
    return compliance_json(state.compliance_between(db, day, day, today)[day])


class CheckIn(BaseModel):
    done: bool | None  # None = quitar la marca manual (vuelve a auto/pendiente)


@router.put("/check/{day}/{item_id}")
def set_check(
    day: date,
    item_id: int,
    body: CheckIn,
    db: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> dict[str, Any]:
    if day > today:
        raise HTTPException(400, "No se puede marcar un día futuro")
    item = db.get(ChecklistItem, item_id)
    if item is None:
        raise HTTPException(404, "Ítem no encontrado")
    entry = db.exec(
        select(CheckEntry).where(CheckEntry.day == day, CheckEntry.item_id == item_id)
    ).first()
    if body.done is None:
        if entry:
            db.delete(entry)
    elif entry:
        entry.done = body.done
        entry.updated_at = utcnow()
        db.add(entry)
    else:
        db.add(CheckEntry(day=day, item_id=item_id, done=body.done))
    db.commit()
    if item.kind == ChecklistKind.training and body.done:
        # «Entreno hecho» marca también las sesiones del día: si no, el cierre de las 20:30 las
        # daría por perdidas y las movería.
        plan_svc.mark_day_done(db, day)
    return compliance_json(state.compliance_between(db, day, day, today)[day])


@router.get("/streaks")
def streaks(db: Session = Depends(get_session), today: date = Depends(get_today)) -> dict[str, Any]:
    hist = state.compliance_between(db, state.history_start(db, today, 90), today, today)
    return {
        "days": streak(hist, today),
        "items": {
            str(i.id): item_streak(hist, i.id or 0, today) for i in state.checklist_items(db)
        },
    }


# ---------------------------------------------------------------------------- comidas


class MealIn(BaseModel):
    text: str = Field(min_length=2, max_length=500)
    day: date | None = None


class MealCorrection(BaseModel):
    kcal: float = Field(ge=0, le=5000)
    protein_g: float = Field(ge=0, le=400)


@router.get("/meals")
def list_meals(
    day: date | None = None, db: Session = Depends(get_session), today: date = Depends(get_today)
) -> list[Meal]:
    d = day or today
    return state.meals_between(db, d, d)


@router.post("/meals")
def create_meal(
    body: MealIn,
    background: BackgroundTasks,
    db: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> Meal:
    meal = Meal(day=body.day or today, text=body.text.strip(), status=MealStatus.pending)
    db.add(meal)
    db.commit()
    db.refresh(meal)
    # Determinista primero: caché o BD local, al momento. Lo que no reconozca lo estima la IA
    # en segundo plano; la UI hace polling mientras esté "pending".
    if not foods_svc.resolve_local(db, meal):
        from kairos.services.ai import estimate_meal

        background.add_task(estimate_meal, meal.id or 0, session_uid(db))
    db.refresh(meal)
    return meal


@router.put("/meals/{meal_id}")
def correct_meal(meal_id: int, body: MealCorrection, db: Session = Depends(get_session)) -> Meal:
    meal = db.get(Meal, meal_id)
    if meal is None:
        raise HTTPException(404, "Comida no encontrada")
    meal.kcal, meal.protein_g = body.kcal, body.protein_g
    meal.status = MealStatus.corrected
    db.add(meal)
    db.commit()
    foods_svc.learn_correction(db, meal)  # la próxima vez, ese texto sale de la BD
    db.refresh(meal)
    return meal


@router.get("/foods")
def list_foods(
    q: str = "", personal: bool = False, db: Session = Depends(get_session)
) -> list[dict[str, Any]]:
    rows = foods_svc.search(db, q, limit=50 if personal else 20)
    return [foods_svc.food_json(f) for f in rows if f.owner_id is not None or not personal]


@router.delete("/foods/{food_id}")
def delete_food(food_id: int, db: Session = Depends(get_session)) -> dict[str, bool]:
    food = db.get(Food, food_id)
    if food is None or food.owner_id is None:
        raise HTTPException(404, "Alimento personal no encontrado")
    db.delete(food)
    db.commit()
    return {"ok": True}


@router.delete("/meals/{meal_id}")
def delete_meal(meal_id: int, db: Session = Depends(get_session)) -> dict[str, bool]:
    meal = db.get(Meal, meal_id)
    if meal is None:
        raise HTTPException(404, "Comida no encontrada")
    db.delete(meal)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------- entrenos


class WorkoutIn(BaseModel):
    text: str = Field(min_length=2, max_length=300)
    day: date | None = None


@router.get("/workouts")
def list_workouts(
    days: int = Query(14, ge=1, le=365),
    db: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> list[Workout]:
    return list(reversed(state.workouts_between(db, today - timedelta(days=days - 1), today)))


@router.post("/workouts")
def create_workout(
    body: WorkoutIn, db: Session = Depends(get_session), today: date = Depends(get_today)
) -> Workout:
    return plan_svc.log_workout(db, body.day or today, body.text)


@router.delete("/workouts/{workout_id}")
def delete_workout(workout_id: int, db: Session = Depends(get_session)) -> dict[str, bool]:
    w = db.get(Workout, workout_id)
    if w is None:
        raise HTTPException(404, "Entreno no encontrado")
    db.delete(w)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------- peso


class WeightIn(BaseModel):
    kg: float = Field(ge=30, le=250)
    day: date | None = None


@router.get("/weights")
def list_weights(
    days: int = Query(120, ge=7, le=1000),
    db: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> dict[str, Any]:
    points = state.weight_points(db, since=today - timedelta(days=days))
    return weight_json(db, points, state.get_profile(db))


@router.post("/weights")
def upsert_weight(
    body: WeightIn, db: Session = Depends(get_session), today: date = Depends(get_today)
) -> WeightEntry:
    d = body.day or today
    entry = db.exec(select(WeightEntry).where(WeightEntry.day == d)).first()
    if entry:
        entry.kg = body.kg
    else:
        entry = WeightEntry(day=d, kg=body.kg)
    db.add(entry)
    # La métrica del objetivo de peso se actualiza sola con la media de 7 días.
    db.commit()
    points = state.weight_points(db)
    for g in db.exec(select(Goal).where(Goal.metric_unit == "kg")):
        g.metric_current = points[-1].avg7 if points else body.kg
        db.add(g)
    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/weights/{day}")
def delete_weight(day: date, db: Session = Depends(get_session)) -> dict[str, bool]:
    entry = db.exec(select(WeightEntry).where(WeightEntry.day == day)).first()
    if entry is None:
        raise HTTPException(404, "No hay peso ese día")
    db.delete(entry)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------- objetivos


class GoalIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    horizon: Horizon = Horizon.main
    deadline: date | None = None
    metric_name: str | None = None
    metric_unit: str | None = None
    metric_start: float | None = None
    metric_target: float | None = None
    metric_current: float | None = None
    position: int | None = None
    archived: bool = False


@router.get("/goals")
def list_goals(include_archived: bool = False, db: Session = Depends(get_session)) -> list[Goal]:
    q = select(Goal).order_by(col(Goal.horizon), col(Goal.position), col(Goal.id))
    if not include_archived:
        q = q.where(col(Goal.archived).is_(False))
    return list(db.exec(q))


@router.post("/goals")
def create_goal(body: GoalIn, db: Session = Depends(get_session)) -> Goal:
    data = body.model_dump()
    if data["position"] is None:
        data["position"] = len(db.exec(select(Goal).where(Goal.horizon == body.horizon)).all())
    goal = Goal(**data)
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return goal


@router.put("/goals/{goal_id}")
def update_goal(
    goal_id: int,
    body: GoalIn,
    db: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> Goal:
    goal = db.get(Goal, goal_id)
    if goal is None:
        raise HTTPException(404, "Objetivo no encontrado")
    for k, v in body.model_dump(exclude_none=False).items():
        if k == "position" and v is None:
            continue
        setattr(goal, k, v)
    db.add(goal)
    db.commit()
    plan_svc.refresh_fallback_focus(db, today)
    db.refresh(goal)
    return goal


@router.delete("/goals/{goal_id}")
def delete_goal(
    goal_id: int, db: Session = Depends(get_session), today: date = Depends(get_today)
) -> dict[str, bool]:
    goal = db.get(Goal, goal_id)
    if goal is None:
        raise HTTPException(404, "Objetivo no encontrado")
    db.delete(goal)
    db.commit()
    plan_svc.refresh_fallback_focus(db, today)
    return {"ok": True}


# ---------------------------------------------------------------------------- plan


@router.get("/plan")
def get_plan(
    start: date | None = None,
    days: int = Query(7, ge=1, le=28),
    db: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> dict[str, Any]:
    s = start or today
    end = s + timedelta(days=days - 1)
    plan_svc.ensure_plan(db, s, days)
    plans = state.day_plans_between(db, s, end)
    sessions = state.sessions_between(db, s, end)
    prog = state.program(db, s)
    return {
        "days": [
            {
                "date": d.isoformat(),
                "phase": prog.phase(d).label,
                "kcal_target": plans[d].kcal_target if d in plans else None,
                "protein_target_g": plans[d].protein_target_g if d in plans else None,
                "focus": plans[d].focus if d in plans else "",
                "source": plans[d].source if d in plans else None,
                "sessions": [session_json(x) for x in sessions if x.day == d],
            }
            for d in (s + timedelta(days=i) for i in range(days))
        ]
    }


HHMM_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"
# En el calendario solo se planifica correr, fuerza y MMA.
EditableKind = Literal[SessionKind.run, SessionKind.long_run, SessionKind.strength, SessionKind.mma]


class SessionPatch(BaseModel):
    status: SessionStatus | None = None
    time: str | None = Field(default=None, pattern=HHMM_PATTERN)
    day: date | None = None
    kind: EditableKind | None = None
    title: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    duration_min: int | None = Field(default=None, ge=10, le=360)
    distance_km: float | None = Field(default=None, ge=0, le=50)


def _get_session_or_404(db: Session, session_id: int) -> PlannedSession:
    s = db.get(PlannedSession, session_id)
    if s is None:
        raise HTTPException(404, "Sesión no encontrada")
    return s


@router.patch("/plan/sessions/{session_id}")
def patch_session(
    session_id: int, body: SessionPatch, db: Session = Depends(get_session)
) -> PlannedSession:
    s = _get_session_or_404(db, session_id)
    changes = body.model_dump(exclude_unset=True)
    old_day = s.day
    if changes.get("day") and changes["day"] != old_day:
        # Primero el plan del día destino: generarlo después borraría la sesión movida.
        plan_svc.ensure_plan(db, changes["day"], 1)
        db.refresh(s)
    for k, v in changes.items():
        if k == "distance_km" or v is not None:
            setattr(s, k, v)
    db.add(s)
    db.commit()
    # Cambiar solo el estado (hecho / saltado) no es editar el plan.
    if set(changes) - {"status"}:
        for d in {old_day, s.day}:
            plan_svc.mark_manual(db, d)
    db.refresh(s)
    return s


class SessionCreate(BaseModel):
    day: date
    time: str = Field(pattern=HHMM_PATTERN)
    kind: EditableKind
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    duration_min: int = Field(ge=10, le=360)
    distance_km: float | None = Field(default=None, ge=0, le=50)


@router.post("/plan/sessions")
def create_session(body: SessionCreate, db: Session = Depends(get_session)) -> PlannedSession:
    plan_svc.ensure_plan(db, body.day, 1)
    s = PlannedSession(**body.model_dump(), source=plan_svc.MANUAL)
    db.add(s)
    db.commit()
    plan_svc.mark_manual(db, body.day)
    db.refresh(s)
    return s


@router.delete("/plan/sessions/{session_id}")
def delete_session(session_id: int, db: Session = Depends(get_session)) -> dict[str, bool]:
    s = _get_session_or_404(db, session_id)
    day = s.day
    db.delete(s)
    db.commit()
    plan_svc.mark_manual(db, day)
    return {"ok": True}


class EnsureIn(BaseModel):
    day: date


@router.post("/plan/ensure")
def ensure_day(body: EnsureIn, db: Session = Depends(get_session)) -> list[dict[str, Any]]:
    """Guarda el plan de un día que solo se veía como previsto (para poder editarlo)."""
    plan_svc.ensure_plan(db, body.day, 1)
    return [session_json(x) for x in state.sessions_between(db, body.day, body.day)]


# ---------------------------------------------------------------------------- perfil / futuro


class ProfileIn(BaseModel):
    """Parcial: solo cambia lo que llega (cada tarjeta de Ajustes manda lo suyo)."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    birth_date: date | None = None
    sex: Literal["male", "female"] | None = None
    height_cm: float | None = Field(default=None, ge=120, le=230)
    city: str | None = None
    occupation: str | None = None
    start_weight_kg: float | None = Field(default=None, ge=30, le=250)
    target_weight_kg: float | None = Field(default=None, ge=30, le=250)
    target_date: date | None = None
    notes: str | None = Field(default=None, max_length=4000)
    work_schedule: list[dict[str, Any]] | None = None
    # Marca de referencia para los ritmos (VDOT). Sin ella, VDOT 38 conservador.
    ref_race_km: float | None = Field(default=None, ge=1, le=100)
    ref_race_time_s: int | None = Field(default=None, ge=180, le=86_400)
    ref_race_date: date | None = None
    # Plan general (cuentas nuevas). El programa en sí no se elige desde aquí.
    goal_type: Literal["fat_loss", "muscle", "fitness", "race"] | None = None
    days_per_week: int | None = Field(default=None, ge=2, le=6)
    activities: list[Literal["run", "strength"]] | None = Field(default=None, min_length=1)
    level: Literal["new", "regular"] | None = None
    train_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    race_name: str | None = Field(default=None, max_length=80)
    race_date: date | None = None
    race_km: float | None = Field(default=None, ge=1, le=50)


NOT_NULL = frozenset(
    {
        "name",
        "sex",
        "height_cm",
        "city",
        "occupation",
        "start_weight_kg",
        "target_weight_kg",
        "notes",
        "work_schedule",
        "goal_type",
        "days_per_week",
        "activities",
        "level",
        "train_time",
    }
)

PLAN_KEYS = (
    "ref_race_km",
    "ref_race_time_s",
    "ref_race_date",
    "goal_type",
    "days_per_week",
    "activities",
    "level",
    "train_time",
    "race_name",
    "race_date",
    "race_km",
    "target_weight_kg",
)


@router.get("/profile")
def get_profile(db: Session = Depends(get_session)) -> Profile:
    return state.get_profile(db)


@router.put("/profile")
def update_profile(
    body: ProfileIn, db: Session = Depends(get_session), today: date = Depends(get_today)
) -> Profile:
    profile = state.get_profile(db)
    before = tuple(getattr(profile, k) for k in PLAN_KEYS)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is None and k in NOT_NULL:
            continue  # obligatorios en el perfil: None = no cambiar
        setattr(profile, k, v)
    if profile.race_name is None:
        profile.race_name = ""
    profile.updated_at = utcnow()
    db.add(profile)
    db.commit()
    db.refresh(profile)
    if tuple(getattr(profile, k) for k in PLAN_KEYS) != before:
        # Ritmos o preferencias nuevas: rehace lo que queda de plan (respeta lo hecho y lo
        # editado a mano).
        plan_svc.regenerate_plan(db, today, 14)
    return profile


class VisionIn(BaseModel):
    vision: str = Field(max_length=10000)


@router.get("/future")
def get_future(db: Session = Depends(get_session)) -> dict[str, Any]:
    profile = state.get_profile(db)
    reviews = db.exec(
        select(StrategyReview).order_by(col(StrategyReview.created_at).desc()).limit(8)
    )
    return {
        "vision": profile.vision,
        "reviews": [r.model_dump(mode="json") for r in reviews],
        "goals": [
            g.model_dump(mode="json") for g in state.active_goals(db) if g.horizon == Horizon.long
        ],
    }


@router.put("/future/vision")
def set_vision(body: VisionIn, db: Session = Depends(get_session)) -> dict[str, str]:
    profile = state.get_profile(db)
    profile.vision = body.vision
    profile.updated_at = utcnow()
    db.add(profile)
    db.commit()
    return {"vision": profile.vision}


# ---------------------------------------------------------------------------- revisiones / agentes


@router.get("/reviews/{day}")
def get_review(day: date, db: Session = Depends(get_session)) -> DailyReview | None:
    return db.exec(select(DailyReview).where(DailyReview.day == day)).first()


@router.get("/agents/runs")
def list_runs(
    limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_session)
) -> list[AgentRun]:
    return list(db.exec(select(AgentRun).order_by(col(AgentRun.started_at).desc()).limit(limit)))
