"""Replanificación determinista al cerrar el día (servicio + motor)."""

from datetime import date, time, timedelta

from sqlmodel import Session, select

from kairos.domain.enums import SessionKind
from kairos.domain.types import Intensity, SessionPlan
from kairos.engine.replan import replan_missed
from kairos.infra.models import CheckEntry, ChecklistItem, ChecklistKind, PlanChange, SessionStatus
from kairos.services import ai, state
from kairos.services import plan as plan_svc
from tests.fakes import FakeLLMClient

THU = date(2026, 12, 3)  # jueves con rodaje en el plan base
FRI = THU + timedelta(days=1)
SUN = THU + timedelta(days=3)


def setup_week(session: Session) -> None:
    plan_svc.ensure_plan(session, date(2026, 11, 30), 14)


def test_missed_easy_run_moves_to_free_slot_with_reason(session: Session) -> None:
    setup_week(session)
    kcal_fri = state.day_plans_between(session, FRI, FRI)[FRI].kcal_target
    changes = plan_svc.close_day(session, THU)
    assert len(changes) == 1 and changes[0].to_day == FRI
    assert "viernes" in changes[0].reason
    thu = state.sessions_between(session, THU, THU)
    assert [s.status for s in thu] == [SessionStatus.skipped]
    fri = state.sessions_between(session, FRI, FRI)
    assert sorted(s.kind.value for s in fri) == ["run", "strength"]
    moved = next(s for s in fri if s.kind == SessionKind.run)
    assert moved.source == "replan"
    assert state.day_plans_between(session, FRI, FRI)[FRI].kcal_target >= kcal_fri
    assert session.exec(select(PlanChange)).all()


def test_training_checked_counts_as_done_and_is_not_moved(session: Session) -> None:
    setup_week(session)
    item = ChecklistItem(label="Entreno hecho", kind=ChecklistKind.training)
    session.add(item)
    session.commit()
    session.add(CheckEntry(day=THU, item_id=item.id or 0, done=True))
    session.commit()
    assert plan_svc.close_day(session, THU) == []
    assert [s.status for s in state.sessions_between(session, THU, THU)] == [SessionStatus.done]
    assert all(s.source != "replan" for s in state.sessions_between(session, FRI, FRI))


def test_missed_long_run_is_never_moved(session: Session) -> None:
    setup_week(session)
    changes = plan_svc.close_day(session, SUN)
    assert len(changes) == 1 and changes[0].to_day is None
    assert "larga no se recoloca" in changes[0].reason


def test_review_without_ai_reports_replan(session: Session, fake_llm: FakeLLMClient) -> None:
    fake_llm.available = False
    setup_week(session)
    review = ai.run_daily_review(session, THU)
    assert review.ai is False
    c = review.content
    assert c["summary"]
    assert c["replan_changes"] and "viernes" in c["replan_changes"][0]
    assert all(s.status == SessionStatus.skipped for s in state.sessions_between(session, THU, THU))


def test_regenerate_is_deterministic(session: Session) -> None:
    end = THU + timedelta(days=6)

    def snap() -> list[tuple[date, str, str, float | None]]:
        return [
            (s.day, s.time, s.title, s.distance_km)
            for s in state.sessions_between(session, THU, end)
        ]

    plan_svc.regenerate_plan(session, THU, 7)
    first = snap()
    plan_svc.regenerate_plan(session, THU, 7)
    assert first == snap() and first


# ----------------------------------------------------------------------------- motor puro

WIN = (time(7, 0), time(9, 30))
MON = date(2027, 1, 11)


def _s(
    d: date, kind: SessionKind, intensity: Intensity, minutes: int = 40, t: str = "07:00"
) -> SessionPlan:
    return SessionPlan(
        day=d,
        time=t,
        kind=kind,
        title=f"{intensity} {d}",
        duration_min=minutes,
        intensity=intensity,
    )


def _week() -> list[SessionPlan]:
    d = [MON + timedelta(days=i) for i in range(7)]
    return [
        _s(d[0], SessionKind.strength, "light"),
        _s(d[2], SessionKind.strength, "heavy"),
        _s(d[3], SessionKind.run, "easy"),
        _s(d[4], SessionKind.strength, "light"),
        _s(d[6], SessionKind.long_run, "long", 120),
    ]


def _win(_d: date) -> tuple[time, time]:
    return WIN


def test_moved_quality_never_next_to_hard_or_after_heavy_legs() -> None:
    tue = MON + timedelta(days=1)
    quality = _s(tue, SessionKind.run, "quality", 60)
    mv = replan_missed(quality, _week(), tue, _win)
    # X: pierna pesada; J: ya hay carrera; V: libre y el sábado (descanso) la separa de la larga.
    assert mv.to_day == MON + timedelta(days=4)
    week = [*_week(), _s(MON + timedelta(days=5), SessionKind.run, "quality")]
    # Si el sábado tuviera algo duro, el viernes ya no vale y se descarta.
    assert replan_missed(quality, week, tue, _win).to_day is None


def test_moved_easy_run_skips_saturday_and_run_days() -> None:
    tue = MON + timedelta(days=1)
    easy = _s(tue, SessionKind.run, "easy", 40)
    mv = replan_missed(easy, _week(), tue, _win)
    assert mv.to_day == MON + timedelta(days=2)
    assert mv.to_time is not None and mv.to_time >= "07:40"


def test_heavy_legs_never_lands_before_hard_day() -> None:
    wed = MON + timedelta(days=2)
    legs = _s(wed, SessionKind.strength, "heavy", 45)
    week = [s for s in _week() if s.intensity != "heavy"]
    mv = replan_missed(legs, week, wed, _win)
    assert mv.to_day != MON + timedelta(days=5)  # sábado, descanso
    assert mv.to_day != MON + timedelta(days=6)  # domingo, larga
    assert mv.to_day != MON + timedelta(days=4)  # viernes ya tiene fuerza


def test_never_moves_to_past_or_other_week() -> None:
    sun = MON + timedelta(days=6)
    easy = _s(MON + timedelta(days=4), SessionKind.run, "easy")
    mv = replan_missed(easy, _week(), sun, _win)
    assert mv.to_day is None


def test_no_slot_means_dropped_not_compensated() -> None:
    tue = MON + timedelta(days=1)
    easy = _s(tue, SessionKind.run, "easy", 200)  # no cabe en ninguna franja
    mv = replan_missed(easy, _week(), tue, _win)
    assert mv.to_day is None and "no se compensa" in mv.reason
