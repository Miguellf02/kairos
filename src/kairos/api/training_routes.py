"""Entreno: ritmos actuales, semana del plan y cambios automáticos. Todo sale del motor."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends
from sqlmodel import Session

from kairos.api.auth import get_session, require_auth
from kairos.api.routes import get_today
from kairos.engine import general as gen
from kairos.engine.calendar import week_start
from kairos.engine.paces import Paces, fmt_pace
from kairos.engine.training import build_training_plan
from kairos.services import plan as plan_svc
from kairos.services import state

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


def _hms(seconds: int) -> str:
    h, rest = divmod(seconds, 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}"


def paces_json(p: Paces) -> dict[str, Any]:
    return {
        "vdot": p.vdot,
        "easy": p.zone_txt("easy"),
        "marathon": fmt_pace(p.marathon),
        "threshold": p.zone_txt("threshold"),
        "interval": p.zone_txt("interval"),
        "predicted_marathon": _hms(p.predicted_marathon_s),
        "predicted_half": _hms(p.predicted_half_s),
    }


def general_week_json(prefs: gen.GeneralPrefs, paces: Any, monday: date) -> dict[str, Any]:
    sessions = gen.build_general(monday, monday + timedelta(days=6), prefs, paces)
    runs = [s for s in sessions if s.is_run]
    phase = gen.phase(prefs, monday)
    return {
        "monday": monday.isoformat(),
        "phase": phase.name,
        "number": phase.week,
        "volume_km": round(sum(s.distance_km or 0 for s in runs), 1),
        "long_km": max((s.distance_km or 0 for s in runs), default=0),
        "cutback": (gen.week_index(prefs, monday) + 1) % 4 == 0,
        "notes": [],
    }


@router.get("/training")
def get_training(
    db: Session = Depends(get_session), today: date = Depends(get_today)
) -> dict[str, Any]:
    profile = state.get_profile(db)
    ref = state.reference_race(db, profile)
    ctx = state.planner_context(db, today)
    monday = week_start(today)
    week_json: dict[str, Any] | None
    if ctx.general is not None:
        week_json = general_week_json(ctx.general, ctx.paces, monday)
    else:
        plan = build_training_plan(monday, monday + timedelta(days=6), ctx.paces, ctx.window)
        week = plan.week_of(today)
        week_json = (
            {
                "monday": week.monday.isoformat(),
                "phase": week.phase,
                "number": week.week,
                "volume_km": week.volume_km,
                "long_km": week.long_km,
                "cutback": week.cutback,
                "notes": list(week.notes),
            }
            if week
            else None
        )
    return {
        "program": "general" if ctx.general is not None else "custom",
        "paces": paces_json(ctx.paces),
        "reference": (
            {
                "distance_km": ref.distance_km,
                "time": _hms(ref.time_s),
                "date": ref.on.isoformat(),
                "resumed_on": ref.resumed_on.isoformat() if ref.resumed_on else None,
            }
            if ref
            else None
        ),
        "week": week_json,
        "changes": [
            {
                "day": c.day.isoformat(),
                "title": c.title,
                "to_day": c.to_day.isoformat() if c.to_day else None,
                "to_time": c.to_time,
                "reason": c.reason,
            }
            for c in plan_svc.plan_changes(db, today - timedelta(days=14))
        ],
    }
