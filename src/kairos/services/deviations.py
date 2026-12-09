"""Construye la entrada de engine.deviations a partir de la BD."""

from __future__ import annotations

from datetime import date, timedelta

from sqlmodel import Session

from kairos.domain.enums import ChecklistKind, SessionKind, SessionStatus
from kairos.engine.deviations import DayInputs, Deviation, DeviationInputs, evaluate
from kairos.services import state

WINDOW_DAYS = 14
RUN_KINDS = (SessionKind.run, SessionKind.long_run)


def _meal_has_alcohol(items: list[dict[str, object]]) -> bool:
    return any(i.get("category") == "alcohol" for i in items)


def inputs(session: Session, today: date) -> DeviationInputs:
    start, end = today - timedelta(days=WINDOW_DAYS), today - timedelta(days=1)
    comp = state.compliance_between(session, start, end, today)
    plans = state.day_plans_between(session, start, end)
    sessions = state.sessions_between(session, start, end)
    meals = state.meals_between(session, start, end)
    run_days = {w.day for w in state.workouts_between(session, start, end) if w.kind in RUN_KINDS}
    alcohol_items = [i for i in state.checklist_items(session) if i.kind == ChecklistKind.alcohol]
    days: list[DayInputs] = []
    d = start
    while d <= end:
        counted = [m for m in meals if m.day == d and state.is_counted(m)]
        runs = [s for s in sessions if s.day == d and s.kind in RUN_KINDS]
        missed = [
            s
            for s in runs
            if s.status == SessionStatus.skipped
            or (s.status == SessionStatus.planned and d not in run_days)
        ]
        items = {i.kind: i for i in comp[d].items} if d in comp else {}
        sleep = items.get(ChecklistKind.sleep)
        alcohol_item = items.get(ChecklistKind.alcohol)
        plan = plans.get(d)
        days.append(
            DayInputs(
                day=d,
                meals_logged=bool(counted),
                protein_g=sum(m.protein_g or 0 for m in counted),
                protein_target_g=plan.protein_target_g if plan else None,
                runs_planned=len(runs),
                runs_missed=len(missed),
                slept_enough=sleep.done if sleep else None,
                alcohol=(alcohol_item is not None and alcohol_item.done is False)
                or any(_meal_has_alcohol(m.items) for m in counted),
                no_alcohol_period=any(
                    i.active and (i.active_until is None or d <= i.active_until)
                    for i in alcohol_items
                ),
            )
        )
        d += timedelta(days=1)
    return DeviationInputs(today, days, state.recent_loss_rates(session, today))


def active(session: Session, today: date) -> list[Deviation]:
    return evaluate(inputs(session, today))


def to_json(devs: list[Deviation]) -> list[dict[str, object]]:
    return [
        {"rule": d.rule, "severity": d.severity, "message": d.message, "count": d.count}
        for d in devs
    ]


__all__ = ["active", "inputs", "to_json"]
