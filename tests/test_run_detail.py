"""Las carreras del plan llevan km, ritmo y una descripción útil."""

from __future__ import annotations

from datetime import date

from kairos.domain.types import PlanBundle, SessionPlan
from kairos.engine.planner import PlannerContext, build_plan, km_for
from kairos.infra.models import SessionKind
from kairos.services.plan import with_run_distances
from tests.test_guardrails import SCHEDULE, STATS


def test_km_for_rounds_to_half() -> None:
    assert km_for(25, 435) == 3.5
    assert km_for(40, 410) == 6.0


def test_every_planned_run_has_distance_and_pace() -> None:
    ctx = PlannerContext(stats=STATS, schedule=SCHEDULE)
    for start in (date(2026, 12, 7), date(2027, 1, 11)):
        bundle = build_plan(start, 14, ctx)
        runs = [s for s in bundle.sessions if s.is_run]
        assert runs
        for s in runs:
            assert s.distance_km and s.distance_km > 0
            assert (
                "/km" in s.description
                or "Maratón" in s.title
                or "Series" in s.title
                or ":" in s.title
            )


def test_missing_distance_is_filled() -> None:
    s = SessionPlan(
        day=date(2026, 12, 8), time="07:00", kind=SessionKind.run, title="Rodaje", duration_min=30
    )
    out = with_run_distances(PlanBundle(sessions=[s]))
    assert out.sessions[0].distance_km == 4.5  # 30' a 7:00/km
