"""KPIs y series para la página Stats: peso, cumplimiento, entrenos y nutrición.

Todo se calcula desde el primer día con actividad real (check, comida, peso o entreno), para que los
días anteriores al primer registro no cuenten como incumplidos.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlmodel import Session, col, func, select

from kairos.engine.calendar import week_start
from kairos.engine.compliance import DayCompliance, streak
from kairos.infra.models import (
    CheckEntry,
    Meal,
    MealStatus,
    PlannedSession,
    SessionKind,
    SessionStatus,
    WeightEntry,
    Workout,
)
from kairos.services import state

RUN_KINDS = (SessionKind.run, SessionKind.long_run)
MIN_DAYS_FOR_RANKED_WEEK = 3


def first_activity(session: Session) -> date | None:
    firsts = [
        session.exec(select(func.min(m.day))).one()
        for m in (CheckEntry, Meal, WeightEntry, Workout)
    ]
    days = [d for d in firsts if d is not None]
    return min(days) if days else None


def _best_streak(days: dict[date, DayCompliance]) -> int:
    best = run = 0
    for d in sorted(days):
        run = run + 1 if days[d].is_done_day else 0
        best = max(best, run)
    return best


def _pct(n: float, d: float) -> float | None:
    return round(n / d, 3) if d else None


def build_stats(session: Session, today: date, days: int) -> dict[str, Any]:
    first = first_activity(session) or today
    start = max(today - timedelta(days=days - 1), first)
    comp = state.compliance_between(session, start, today, today)
    plans = state.day_plans_between(session, start, today)
    prog = state.program(session, today)

    meals_by_day: dict[date, list[Meal]] = defaultdict(list)
    for m in state.meals_between(session, start, today):
        if m.status in (MealStatus.estimated, MealStatus.corrected) and m.kcal is not None:
            meals_by_day[m.day].append(m)
    workouts = state.workouts_between(session, start, today)
    sessions = [
        s
        for s in session.exec(
            select(PlannedSession)
            .where(PlannedSession.day >= start, PlannedSession.day <= today)
            .order_by(col(PlannedSession.day))
        )
    ]
    profile = state.get_profile(session)
    weights = state.weight_points(session)
    weights_in = [p for p in weights if p.day >= start]

    # ------------------------------------------------------------------ diario
    daily: list[dict[str, Any]] = []
    for d in sorted(comp):
        meals = meals_by_day.get(d, [])
        plan = plans.get(d)
        daily.append(
            {
                "date": d.isoformat(),
                "ratio": round(comp[d].score / 100, 3),
                "done_day": comp[d].is_done_day,
                "kcal": round(sum(m.kcal or 0 for m in meals)) if meals else None,
                "protein_g": round(sum(m.protein_g or 0 for m in meals)) if meals else None,
                "kcal_target": plan.kcal_target if plan else None,
                "protein_target_g": plan.protein_target_g if plan else None,
            }
        )

    # ------------------------------------------------------------------ semanal
    by_week: dict[date, dict[str, Any]] = {}

    def wk(d: date) -> dict[str, Any]:
        ws = week_start(d)
        if ws not in by_week:
            by_week[ws] = {
                "week_start": ws.isoformat(),
                "days": 0,
                "ratio_sum": 0.0,
                "perfect_days": 0,
                "sessions_planned": 0,
                "sessions_done": 0,
                "runs": 0,
                "strength": 0,
                "mma": 0,
                "other": 0,
                "km": 0.0,
            }
        return by_week[ws]

    for d, c in comp.items():
        w = wk(d)
        w["days"] += 1
        w["ratio_sum"] += c.score / 100
        w["perfect_days"] += int(c.is_done_day)
    for s in sessions:
        w = wk(s.day)
        w["sessions_planned"] += 1
        w["sessions_done"] += int(s.status == SessionStatus.done)
    for x in workouts:
        w = wk(x.day)
        key = (
            "runs"
            if x.kind in RUN_KINDS
            else "strength"
            if x.kind == SessionKind.strength
            else "mma"
            if x.kind == SessionKind.mma
            else "other"
        )
        w[key] += 1
        w["km"] += x.distance_km or 0
    weekly = []
    for ws in sorted(by_week):
        w = by_week[ws]
        end = ws + timedelta(days=6)
        wpts = [p.avg7 for p in weights if p.day <= end]
        weekly.append(
            {
                **{k: v for k, v in w.items() if k != "ratio_sum"},
                "compliance": round(w["ratio_sum"] / w["days"], 3) if w["days"] else 0.0,
                "km": round(w["km"], 1),
                "weight_avg7": round(wpts[-1], 1) if wpts else None,
            }
        )
    ranked = [w for w in weekly if w["days"] >= MIN_DAYS_FOR_RANKED_WEEK] or weekly
    best_week = max(ranked, key=lambda w: w["compliance"]) if ranked else None
    worst_week = min(ranked, key=lambda w: w["compliance"]) if len(ranked) > 1 else None

    # ------------------------------------------------------------------ checklist por ítem
    item_acc: dict[int, dict[str, Any]] = {}
    for c in comp.values():
        for it in c.items:
            if it.done is None:
                continue
            acc = item_acc.setdefault(it.item_id, {"label": it.label, "done": 0, "total": 0})
            acc["total"] += 1
            acc["done"] += int(bool(it.done))
    items = sorted(
        ({**v, "rate": round(v["done"] / v["total"], 3)} for v in item_acc.values()),
        key=lambda v: v["rate"],
        reverse=True,
    )

    # ------------------------------------------------------------------ por día de la semana
    wd_sum = [0.0] * 7
    wd_n = [0] * 7
    for d, c in comp.items():
        wd_sum[d.weekday()] += c.score / 100
        wd_n[d.weekday()] += 1
    weekday = [
        {
            "weekday": i,
            "compliance": round(wd_sum[i] / wd_n[i], 3) if wd_n[i] else None,
            "days": wd_n[i],
        }
        for i in range(7)
    ]

    # ------------------------------------------------------------------ KPIs
    nut_days = [r for r in daily if r["kcal"] is not None]
    protein_hit = sum(
        1 for r in nut_days if r["protein_target_g"] and r["protein_g"] >= r["protein_target_g"]
    )
    kcal_ok = sum(
        1
        for r in nut_days
        if r["kcal_target"] and abs(r["kcal"] - r["kcal_target"]) <= 0.1 * r["kcal_target"]
    )
    s_planned = len(sessions)
    s_done = sum(1 for s in sessions if s.status == SessionStatus.done)
    now_kg = weights[-1].avg7 if weights else None
    first_kg = weights_in[0].avg7 if weights_in else None
    kpis = {
        "days_tracked": len(comp),
        "since": start.isoformat(),
        "weight_now": round(now_kg, 1) if now_kg is not None else None,
        "weight_start": profile.start_weight_kg,
        "weight_target": profile.target_weight_kg,
        "weight_change_total": round(now_kg - profile.start_weight_kg, 1)
        if now_kg is not None
        else None,
        "weight_change_range": round(now_kg - first_kg, 1)
        if now_kg is not None and first_kg is not None
        else None,
        "weight_to_target": round(now_kg - profile.target_weight_kg, 1)
        if now_kg is not None
        else None,
        "weight_rate_kg_week": state.loss_rate(session),
        "weigh_ins": len(weights_in),
        "compliance_avg": _pct(sum(c.score / 100 for c in comp.values()), len(comp)),
        "perfect_days": sum(1 for c in comp.values() if c.is_done_day),
        "streak": streak(comp, today),
        "best_streak": _best_streak(comp),
        "sessions_planned": s_planned,
        "sessions_done": s_done,
        "adherence": _pct(s_done, s_planned),
        "workouts": len(workouts),
        "runs": sum(1 for x in workouts if x.kind in RUN_KINDS),
        "strength": sum(1 for x in workouts if x.kind == SessionKind.strength),
        "mma": sum(1 for x in workouts if x.kind == SessionKind.mma),
        "km": round(sum(x.distance_km or 0 for x in workouts), 1),
        "minutes": sum(x.duration_min or 0 for x in workouts),
        "nutrition_days": len(nut_days),
        "kcal_avg": round(sum(r["kcal"] for r in nut_days) / len(nut_days)) if nut_days else None,
        "protein_avg": round(sum(r["protein_g"] for r in nut_days) / len(nut_days))
        if nut_days
        else None,
        "protein_hit_rate": _pct(protein_hit, len(nut_days)),
        "kcal_in_range_rate": _pct(kcal_ok, len(nut_days)),
        "days_to_race": prog.days_to_race(today),
        "race_date": prog.race_date.isoformat() if prog.race_date else None,
    }

    return {
        "today": today.isoformat(),
        "range_days": days,
        "kpis": kpis,
        "weight": {
            "points": [{"date": p.day.isoformat(), "kg": p.kg, "avg7": p.avg7} for p in weights_in],
            "target_kg": profile.target_weight_kg,
        },
        "daily": daily,
        "weekly": weekly,
        "best_week": best_week,
        "worst_week": worst_week,
        "items": items,
        "weekday": weekday,
    }
