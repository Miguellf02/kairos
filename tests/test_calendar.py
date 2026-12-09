from datetime import date
from typing import Any

from fastapi.testclient import TestClient
from sqlmodel import Session

from kairos.infra.models import CalendarEvent, EventKind
from kairos.services import state
from kairos.services.emails.render import render_morning
from tests.conftest import TODAY
from tests.fakes import FakeLLMClient


def _days(authed: TestClient, start: str, end: str) -> dict[str, dict[str, Any]]:
    r = authed.get(f"/api/calendar?start={start}&end={end}")
    assert r.status_code == 200, r.text
    return {d["date"]: d for d in r.json()["days"]}


def test_event_crud_and_calendar_view(authed: TestClient) -> None:
    exam = authed.post(
        "/api/events",
        json={"title": "Examen Cálculo", "kind": "exam", "day": "2026-12-15", "time": "10:00"},
    ).json()
    trip = authed.post(
        "/api/events",
        json={"title": "Viaje", "kind": "event", "day": "2026-12-19", "end_day": "2026-12-21"},
    ).json()

    days = _days(authed, "2026-11-30", "2027-01-10")
    assert [e["title"] for e in days["2026-12-15"]["events"]] == ["Examen Cálculo"]
    # Un evento de varios días aparece en cada uno de ellos, y no fuera.
    assert all(days[d]["events"] for d in ("2026-12-19", "2026-12-20", "2026-12-21"))
    assert not days["2026-12-22"]["events"]
    # Deadline del objetivo "Cert" del perfil de test.
    assert days["2026-12-18"]["goals"][0]["title"] == "Cert"
    # Entrenos: guardados en lo ya planificado y previstos (sin guardar) más allá.
    assert days["2026-12-06"]["sessions"]
    assert days["2027-01-10"]["sessions"][0]["preview"] is True
    assert days["2027-01-04"]["key"] == "Empieza el plan de maratón"

    # Un evento que empezó antes del rango también sale.
    assert _days(authed, "2026-12-20", "2026-12-20")["2026-12-20"]["events"][0]["id"] == trip["id"]

    upd = authed.put(f"/api/events/{exam['id']}", json={**exam, "done": True}).json()
    assert upd["done"] is True
    assert authed.delete(f"/api/events/{exam['id']}").json() == {"ok": True}
    assert authed.delete(f"/api/events/{exam['id']}").status_code == 404


def test_calendar_does_not_persist_preview_plans(authed: TestClient, session: Session) -> None:
    _days(authed, "2027-02-01", "2027-02-28")
    assert state.day_plans_between(session, date(2027, 2, 1), date(2027, 2, 28)) == {}


def test_event_validation(authed: TestClient) -> None:
    bad_range = {"title": "X", "day": "2026-12-10", "end_day": "2026-12-09"}
    assert authed.post("/api/events", json=bad_range).status_code == 422
    assert (
        authed.post(
            "/api/events", json={"title": "X", "day": "2026-12-10", "time": "25:00"}
        ).status_code
        == 422
    )
    assert authed.get("/api/calendar?start=2026-12-01&end=2027-03-01").status_code == 422
    assert authed.get("/api/calendar?start=2026-12-10&end=2026-12-01").status_code == 422


def test_dashboard_agenda(authed: TestClient) -> None:
    authed.post(
        "/api/events", json={"title": "Llamar al médico", "day": TODAY.isoformat(), "time": "09:30"}
    )
    authed.post(
        "/api/events", json={"title": "Entrega TFG", "kind": "deadline", "day": "2026-12-10"}
    )
    agenda = authed.get("/api/dashboard").json()["agenda"]
    assert [e["title"] for e in agenda["today"]] == ["Llamar al médico"]
    assert [e["title"] for e in agenda["upcoming"]] == ["Entrega TFG"]


def test_exams_drive_daily_focus_and_morning_email(session: Session) -> None:
    session.add(CalendarEvent(title="Examen Redes", kind=EventKind.exam, day=date(2026, 12, 9)))
    session.add(CalendarEvent(title="Comprar dorsal", day=TODAY, time="18:00"))
    session.commit()
    ctx = state.planner_context(session, TODAY)
    assert ("Examen Redes", date(2026, 12, 9)) in ctx.deadlines

    email = render_morning(session, TODAY, "http://kairos.local")
    assert "18:00 · Recordatorio: Comprar dorsal" in email.text
    assert "Examen: Examen Redes (en 6 días)" in email.text
    assert "Comprar dorsal" in email.html


def test_new_exam_updates_focus_of_planned_days(authed: TestClient) -> None:
    def focus(d: str) -> str:
        days = authed.get("/api/plan?days=14").json()["days"]
        return str(next(x for x in days if x["date"] == d)["focus"])

    assert "Redes" not in focus("2026-12-07")
    ev = authed.post(
        "/api/events", json={"title": "Examen Redes", "kind": "exam", "day": "2026-12-09"}
    ).json()
    assert "Examen Redes" in focus("2026-12-07")
    authed.delete(f"/api/events/{ev['id']}")
    assert "Redes" not in focus("2026-12-07")


# ---------------------------------------------------------------- editar el plan desde el calendario


def _plan_day(authed: TestClient, d: str) -> dict[str, Any]:
    days = authed.get(f"/api/plan?start={d}&days=1").json()["days"]
    return dict(days[0])


def test_move_session_marks_both_days_manual_and_retargets(authed: TestClient) -> None:
    mon = _plan_day(authed, "2026-12-07")
    legs = mon["sessions"][0]
    r = authed.patch(
        f"/api/plan/sessions/{legs['id']}", json={"day": "2026-12-12", "time": "10:00"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["day"] == "2026-12-12"

    mon, sat = _plan_day(authed, "2026-12-07"), _plan_day(authed, "2026-12-12")
    assert mon["sessions"] == [] and sat["sessions"][0]["title"] == legs["title"]
    assert mon["source"] == sat["source"] == "manual"
    assert sat["kcal_target"] > mon["kcal_target"]  # más entreno, más comida


def test_status_only_does_not_mark_manual(authed: TestClient) -> None:
    thu = _plan_day(authed, TODAY.isoformat())
    authed.patch(f"/api/plan/sessions/{thu['sessions'][0]['id']}", json={"status": "done"})
    assert _plan_day(authed, TODAY.isoformat())["source"] != "manual"


def test_manual_days_survive_regeneration(authed: TestClient, fake_llm: FakeLLMClient) -> None:
    fri = _plan_day(authed, "2026-12-04")
    authed.patch(
        f"/api/plan/sessions/{fri['sessions'][0]['id']}",
        json={"title": "Pull pesado", "time": "07:15"},
    )
    authed.post("/api/plan/regenerate", json={"days": 7})
    fri = _plan_day(authed, "2026-12-04")
    assert [s["title"] for s in fri["sessions"]] == ["Pull pesado"]
    assert fri["source"] == "manual"


def test_create_and_delete_session(authed: TestClient) -> None:
    body = {
        "day": "2026-12-05",
        "time": "10:00",
        "kind": "run",
        "title": "Rodaje con amigos",
        "duration_min": 40,
        "distance_km": 6,
    }
    s = authed.post("/api/plan/sessions", json=body).json()
    assert s["source"] == "manual"
    assert [x["title"] for x in _plan_day(authed, "2026-12-05")["sessions"]] == [
        "Rodaje con amigos"
    ]
    assert authed.post("/api/plan/sessions", json={**body, "kind": "mobility"}).status_code == 422
    assert authed.delete(f"/api/plan/sessions/{s['id']}").json() == {"ok": True}
    assert _plan_day(authed, "2026-12-05")["sessions"] == []


def test_preview_day_can_be_materialized(authed: TestClient) -> None:
    sessions = authed.post("/api/plan/ensure", json={"day": "2027-02-02"}).json()
    assert sessions and sessions[0]["id"]
    days = _days(authed, "2027-02-02", "2027-02-02")
    assert days["2027-02-02"]["sessions"][0]["preview"] is False


def test_goal_deadline_can_move_or_go(authed: TestClient) -> None:
    goal = next(g for g in authed.get("/api/goals").json() if g["title"] == "Cert")
    authed.put(f"/api/goals/{goal['id']}", json={**goal, "deadline": "2026-12-22"})
    days = _days(authed, "2026-12-18", "2026-12-22")
    assert not days["2026-12-18"]["goals"] and days["2026-12-22"]["goals"]
    authed.put(f"/api/goals/{goal['id']}", json={**goal, "deadline": None})
    assert not any(d["goals"] for d in _days(authed, "2026-12-01", "2026-12-31").values())
