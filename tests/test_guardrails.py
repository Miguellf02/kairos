from datetime import date, timedelta

import pytest

from kairos.domain.types import DayTargets, PlanBundle, SessionPlan
from kairos.engine.calendar import phase_for, training_window, week_start
from kairos.engine.guardrails import (
    MAX_RUNS_PER_WEEK,
    check_session,
    check_week,
    enforce_plan,
)
from kairos.engine.nutrition import BodyStats, day_nutrition, nutrition_band, session_kcal
from kairos.engine.planner import PlannerContext, build_plan
from kairos.infra.models import SessionKind as K

SCHEDULE = [
    {"until": "2026-12-18", "start": "09:00", "end": "19:00"},
    {"from": "2026-12-21", "start": "10:00", "end": "19:30"},
]
STATS = BodyStats(weight_kg=78, height_cm=178, age=24)
MON = date(2026, 12, 7)


def s(
    d: date, kind: K, t: str = "07:00", minutes: int = 30, km: float | None = None
) -> SessionPlan:
    return SessionPlan(
        day=d, time=t, kind=kind, title=kind.value, duration_min=minutes, distance_km=km
    )


def enforce(bundle: PlanBundle, loss: float | None = None) -> tuple[PlanBundle, set[str]]:
    r = enforce_plan(bundle, schedule=SCHEDULE, stats=STATS, loss_rate=loss)
    return r.bundle, {v.code for v in r.violations}


def targets(days: list[date], kcal: int = 2200, prot: int = 150) -> list[DayTargets]:
    return [DayTargets(day=d, kcal_target=kcal, protein_target_g=prot) for d in days]


# ---------------------------------------------------------------- running: máx. 3/semana


def test_more_than_three_runs_are_dropped_keeping_long_run() -> None:
    week = [MON + timedelta(days=i) for i in range(7)]
    sessions = [s(week[i], K.run) for i in (0, 1, 2, 3)] + [s(week[6], K.long_run, "09:00", 60, 9)]
    fixed, codes = enforce(PlanBundle(sessions=sessions, days=targets(week)))
    runs = [x for x in fixed.sessions if x.is_run]
    assert "too_many_runs" in codes
    assert len(runs) == MAX_RUNS_PER_WEEK
    assert any(x.kind == K.long_run for x in runs)  # la tirada larga se conserva


def test_existing_sessions_count_towards_weekly_limit() -> None:
    # Lunes-miércoles ya fijados con 3 carreras: el replan del jueves no puede añadir otra.
    existing = [s(MON + timedelta(days=i), K.run) for i in range(3)]
    thu = MON + timedelta(days=3)
    r = enforce_plan(
        PlanBundle(sessions=[s(thu, K.run)], days=targets([thu])),
        schedule=SCHEDULE,
        stats=STATS,
        loss_rate=None,
        existing=existing,
    )
    assert not [x for x in r.bundle.sessions if x.is_run]


def test_full_week_needs_a_rest_day_and_max_sessions() -> None:
    week = [MON + timedelta(days=i) for i in range(7)]
    sessions = [s(d, K.strength) for d in week] + [s(d, K.strength, "07:45", 20) for d in week[:5]]
    fixed, codes = enforce(PlanBundle(sessions=sessions, days=targets(week)))
    assert {"no_rest_day", "too_many_sessions"} <= codes
    assert check_week(fixed.sessions, MON, complete=True) == []


# ---------------------------------------------------------------- horario y sueño


def test_training_window_depends_on_job() -> None:
    start, end = training_window(date(2026, 12, 22), SCHEDULE)  # nuevo trabajo a las 10:00
    assert (start.isoformat(), end.isoformat()) == ("07:00:00", "09:15:00")
    start, end = training_window(date(2026, 12, 10), SCHEDULE)  # trabajo actual a las 09:00
    assert (start.isoformat(), end.isoformat()) == ("07:00:00", "08:15:00")


def test_session_out_of_window_or_before_7_is_moved() -> None:
    d = date(2026, 12, 22)
    bad = [s(d, K.run, "06:15", 40)]
    assert {v.code for v in check_session(bad[0], SCHEDULE)} >= {"sleep", "window"}
    fixed, _ = enforce(PlanBundle(sessions=bad, days=targets([d])))
    assert fixed.sessions[0].time == "07:00"
    late = [s(d, K.strength, "08:45", 60)]  # acabaría a las 09:45 > 09:15
    fixed, codes = enforce(PlanBundle(sessions=late, days=targets([d])))
    assert "window" in codes and fixed.sessions[0].time == "07:00"


def test_long_run_must_be_on_weekend() -> None:
    v = check_session(s(MON, K.long_run, km=10, minutes=60), SCHEDULE)
    assert "long_run_weekday" in {x.code for x in v}


# ---------------------------------------------------------------- fases


def test_phases() -> None:
    assert phase_for(date(2026, 12, 15)).name == "base"
    p = phase_for(date(2027, 1, 4))
    assert (p.name, p.week) == ("marathon", 1)
    assert phase_for(date(2027, 4, 12)).name == "taper"
    assert phase_for(date(2027, 4, 25)).name == "race"


def test_base_phase_caps_run_duration_and_long_run_km() -> None:
    sun = MON + timedelta(days=6)
    b = PlanBundle(
        sessions=[
            s(MON + timedelta(days=1), K.run, minutes=60),
            s(sun, K.long_run, "09:00", 120, 18),
        ],
        days=targets([MON + timedelta(days=1), sun]),
    )
    fixed, codes = enforce(b)
    assert {"base_run_too_long", "base_long_too_long"} <= codes
    assert fixed.sessions[0].duration_min == 45
    assert fixed.sessions[1].distance_km == 14


# ---------------------------------------------------------------- nutrición


def test_hard_days_have_smaller_deficit() -> None:
    sun = MON + timedelta(days=6)
    rest = day_nutrition(STATS, [])
    long = day_nutrition(STATS, [s(sun, K.long_run, "09:00", 80, 12)])
    # 78 kg: el suelo TMB×1,1 limita el déficit de descanso a ~440 (guardrail activo)
    assert rest.deficit == 440 and "floor" in rest.flags
    assert 140 <= long.deficit <= 150 and long.kcal_target > rest.kcal_target + 500


def test_losing_too_fast_reduces_deficit() -> None:
    assert day_nutrition(STATS, [], recent_loss_rates=[0.9]).deficit == 300
    assert day_nutrition(STATS, [], recent_loss_rates=[0.9, 0.8]).deficit == 150


def test_kcal_and_protein_targets_are_clamped_to_band() -> None:
    d = MON + timedelta(days=5)  # sábado, descanso
    fixed, codes = enforce(PlanBundle(sessions=[], days=targets([d], kcal=1300, prot=220)))
    band = nutrition_band(STATS, [])
    assert {"kcal_band", "protein_band"} <= codes
    assert fixed.days[0].kcal_target == band.kcal_min
    assert fixed.days[0].protein_target_g == band.protein_max
    assert band.tdee - band.kcal_min <= 600 and band.kcal_max <= band.tdee


def test_protein_band_is_1_8_to_2_g_per_kg() -> None:
    band = nutrition_band(STATS, [])
    assert band.protein_min == 141 and band.protein_max == 156


def test_long_run_raises_kcal_target() -> None:
    sun = MON + timedelta(days=6)
    rest = nutrition_band(STATS, [])
    long = nutrition_band(STATS, [s(sun, K.long_run, "09:00", 80, 12)])
    assert long.kcal_default > rest.kcal_default + 500
    assert session_kcal(s(sun, K.run, minutes=30), 78) > 0


# ---------------------------------------------------------------- planificador determinista


@pytest.mark.parametrize(
    "monday",
    [
        date(2026, 11, 30),
        date(2026, 12, 14),
        date(2026, 12, 21),
        date(2027, 1, 4),
        date(2027, 2, 22),
        date(2027, 4, 12),
        date(2027, 4, 19),
    ],
)
def test_deterministic_plan_is_always_valid(monday: date) -> None:
    ctx = PlannerContext(stats=STATS, schedule=SCHEDULE)
    plan = build_plan(monday, 7, ctx)
    r = enforce_plan(plan, schedule=SCHEDULE, stats=STATS, loss_rate=None)
    assert r.violations == [], [v.message for v in r.violations]
    runs = [x for x in plan.sessions if x.is_run]
    assert len(runs) <= 3
    assert 6 <= len(plan.sessions) <= 10 or phase_for(monday).name in ("taper", "race")
    assert all(x.time for x in plan.sessions)
    assert week_start(monday) == monday


def test_base_long_run_progresses_to_12_14_km_by_end_of_december() -> None:
    ctx = PlannerContext(stats=STATS, schedule=SCHEDULE)
    first = build_plan(date(2026, 12, 6), 1, ctx).sessions[0]
    last = build_plan(date(2027, 1, 3), 1, ctx).sessions[0]
    assert first.distance_km == 8
    assert last.distance_km is not None and 12 <= last.distance_km <= 14


def test_deadline_sets_focus() -> None:
    ctx = PlannerContext(stats=STATS, schedule=SCHEDULE, deadlines=(("Cert", date(2026, 12, 18)),))
    fri = build_plan(date(2026, 12, 18), 1, ctx)
    assert "Cert" in fri.days[0].focus


def test_week_is_only_running_strength_and_mma() -> None:
    ctx = PlannerContext(stats=STATS, schedule=SCHEDULE)
    for monday in (date(2026, 12, 7), date(2027, 2, 1), date(2027, 4, 5), date(2027, 4, 26)):
        plan = build_plan(monday, 7, ctx)
        assert {x.kind for x in plan.sessions} <= {K.run, K.long_run, K.strength, K.mma}
        assert not any("sauna" in (x.title + x.description).lower() for x in plan.sessions)
    # Antes del trabajo nuevo (gym clásico): push / pull / legs.
    base = build_plan(date(2026, 12, 7), 7, ctx)
    titles = {x.title.split(":")[0] for x in base.sessions if x.kind == K.strength}
    assert titles == {"Push", "Pull", "Legs"}
    assert sum(x.is_run for x in base.sessions) == 3
    assert not any(x.kind == K.mma for x in base.sessions)


def _week(monday: date) -> list[SessionPlan]:
    return build_plan(monday, 7, PlannerContext(stats=STATS, schedule=SCHEDULE)).sessions


def test_mma_week_layout() -> None:
    """Desde el 21 dic: L/X/V MMA a las 08:00, 3 carreras, pierna ligera el jueves, sábado libre."""
    for monday in (date(2026, 12, 28), date(2027, 2, 1)):
        week = _week(monday)
        mma = [x for x in week if x.kind == K.mma]
        assert [x.day.weekday() for x in mma] == [0, 2, 4]
        assert all(x.time == "08:00" and x.intensity == "light" for x in mma)
        assert sum(x.is_run for x in week) == 3
        assert not any(x.day.weekday() == 5 for x in week)  # descanso real
        strength = [x for x in week if x.kind == K.strength]
        assert [(x.day.weekday(), x.intensity) for x in strength] == [(3, "light")]
        assert check_week(week, monday, complete=True) == []
        for x in week:
            assert check_session(x, SCHEDULE) == []


def test_mma_first_week_and_taper_are_capped() -> None:
    assert (
        sum(x.kind == K.mma for x in _week(date(2026, 12, 21))) == 2
    )  # primera semana del trabajo nuevo
    for monday in (date(2027, 4, 5), date(2027, 4, 12)):  # taper
        assert sum(x.kind == K.mma for x in _week(monday)) == 2
    assert sum(x.kind == K.mma for x in _week(date(2027, 4, 19))) == 1  # semana de carrera


def test_no_mma_the_day_before_a_hard_session_is_intense() -> None:
    for monday in (date(2027, 1, 4), date(2027, 3, 1)):
        week = _week(monday)
        hard_days = {x.day for x in week if x.intensity in ("quality", "long", "race")}
        for x in week:
            if x.kind == K.mma and x.day + timedelta(days=1) in hard_days:
                assert x.intensity == "light"


def test_mma_is_technique_only_and_capped_by_guardrails() -> None:
    mon = date(2027, 1, 11)
    war = s(mon, K.mma, "08:00", 60).model_copy(update={"intensity": "heavy"})
    assert "mma_technique" in {v.code for v in check_session(war, SCHEDULE)}
    fixed, codes = enforce(PlanBundle(sessions=[war], days=targets([mon])))
    assert "mma_technique" in codes and fixed.sessions[0].intensity == "light"
    four = [s(mon + timedelta(days=i), K.mma, "08:00", 60) for i in range(4)]
    fixed, codes = enforce(PlanBundle(sessions=four, days=targets([x.day for x in four])))
    assert "too_many_mma" in codes
    assert sum(x.kind == K.mma for x in fixed.sessions) == 3


def test_coach_extras_are_dropped() -> None:
    fri = date(2026, 12, 11)
    fixed, codes = enforce(
        PlanBundle(sessions=[s(fri, K.mobility, "07:45", 20), s(fri, K.other)], days=targets([fri]))
    )
    assert "kind_not_allowed" in codes
    assert fixed.sessions == []
