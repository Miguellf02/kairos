"""Foco: reparto de lo no hecho sin pasar de los límites, recortes por prioridad, API y emails."""

from __future__ import annotations

import contextlib
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from kairos.engine.focus import Block, Limits, countdown, reschedule
from kairos.infra import db, scheduler
from kairos.infra.models import EmailLog, User
from kairos.services import focus as focus_svc
from kairos.services.emails.render import render_evening, render_morning
from tests.conftest import TODAY

THU = date(2026, 12, 10)
AREAS = ["TS+Nest", "Claude Code", "Next.js", "Negocio"]


def limits(**kw: object) -> Limits:
    base: dict[str, object] = {
        "start": THU,
        "end": THU + timedelta(days=10),
        "weekday_cap": 90,
        "weekend_cap": 240,
        "day_caps": {date(2026, 12, 17): 0, date(2026, 12, 20): 210},
        "areas": AREAS,
    }
    base.update(kw)
    return Limits(**base)  # type: ignore[arg-type]


def test_countdown_text() -> None:
    assert countdown(THU, date(2026, 12, 21), "Acme") == "Faltan 11 días para Acme."
    assert countdown(date(2026, 12, 20), date(2026, 12, 21), "Acme") == "Falta 1 día para Acme."
    assert countdown(date(2026, 12, 21), date(2026, 12, 21), "Acme") == "Hoy empieza Acme."


def test_missed_block_goes_to_first_day_with_room() -> None:
    blocks = [
        Block(1, THU, 75, "TS I", "TS+Nest", status="missed"),
        Block(2, THU + timedelta(days=1), 75, "TS II", "TS+Nest"),  # vie: 15 libres
        Block(3, THU + timedelta(days=2), 210, "Nest", "TS+Nest"),  # sáb: 30 libres
    ]
    day, cuts = reschedule(blocks, limits(), "TS I", 30, "TS+Nest", THU)
    assert day == THU + timedelta(days=2) and cuts == []


def test_never_on_a_zero_day_and_never_over_cap() -> None:
    lim = limits(start=date(2026, 12, 16), end=date(2026, 12, 18))
    blocks = [Block(1, date(2026, 12, 18), 75, "Bienvenida", "Negocio")]
    day, cuts = reschedule(blocks, lim, "Plugins", 15, "Claude Code", date(2026, 12, 16))
    assert day == date(2026, 12, 18) and cuts == []  # el 17 (0 min) se salta
    day, cuts = reschedule(blocks, lim, "Plugins", 16, "Claude Code", date(2026, 12, 16))
    assert day == date(2026, 12, 18)
    assert [c.title for c in cuts] == ["Bienvenida"]  # negocio se recorta antes


def test_cuts_lowest_priority_first_and_never_protected_or_more_important() -> None:
    d1, d2 = THU + timedelta(days=1), THU + timedelta(days=2)
    lim = limits(end=d2, day_caps={d2: 90})
    blocks = [
        Block(1, d1, 60, "CCAR-F", "Claude Code", protected=True),
        Block(2, d1, 30, "Harness", "Claude Code"),
        Block(3, d2, 60, "Next lista", "Next.js"),
        Block(4, d2, 30, "Pagina negocio", "Negocio"),
    ]
    day, cuts = reschedule(blocks, lim, "Tests DSCR", 30, "TS+Nest", THU)
    assert day == d2 and [c.title for c in cuts] == ["Pagina negocio"]
    assert blocks[3].status == "cut" and blocks[0].status == "pending"
    blocks.append(Block(5, d2, 30, "Tests DSCR", "TS+Nest"))
    # Algo de prioridad baja no puede echar a algo más importante: se recorta él mismo.
    day, cuts = reschedule(blocks, lim, "Otra pagina", 30, "Negocio", THU)
    assert day is None and cuts == []


def test_prefers_cutting_less_minutes_of_the_same_priority() -> None:
    d1, d2 = THU + timedelta(days=1), THU + timedelta(days=2)
    lim = limits(end=d2, day_caps={d1: 90, d2: 90})
    blocks = [
        Block(1, d1, 90, "Next grande", "Next.js"),
        Block(2, d2, 60, "TS", "TS+Nest"),
        Block(3, d2, 30, "Next corto", "Next.js"),
    ]
    day, cuts = reschedule(blocks, lim, "Nest", 30, "TS+Nest", THU)
    assert day == d2 and [c.title for c in cuts] == ["Next corto"]


FOCUS = {
    "title": "Entrada en un trabajo",
    "target_label": "el trabajo",
    "target_date": "2026-12-07",
    "start": "2026-12-01",
    "end": "2026-12-06",
    "weekday_cap_min": 60,
    "weekend_cap_min": 120,
    "days": {"2026-12-04": {"cap": 0, "note": "Examen. Nada más."}},
    "areas": ["Código", "Lectura"],
    "rules": "El código lo escribo yo.",
}


def make_focus(authed: TestClient) -> dict[str, Any]:
    r = authed.post("/api/focus", json=FOCUS)
    assert r.status_code == 200, r.text
    f = r.json()
    for day, mins, title, area in [
        ("2026-12-03", 60, "Tipos del dominio", "Código"),
        ("2026-12-05", 90, "Módulo", "Código"),
        ("2026-12-05", 30, "Leer docs", "Lectura"),
        ("2026-12-06", 60, "Tests", "Código"),
    ]:
        b = authed.post(
            f"/api/focus/{f['id']}/blocks",
            json={"day": day, "minutes": mins, "title": title, "area": area, "deliverable": "x"},
        )
        assert b.status_code == 200, b.text
    out: dict[str, Any] = authed.get("/api/focus").json()
    return out


def test_api_focus_calendar_and_outcomes(authed: TestClient) -> None:
    f = make_focus(authed)
    assert f["countdown"] == "Faltan 4 días para el trabajo."  # TODAY = 2026-12-03
    by_day = {d["date"]: d for d in f["calendar"]}
    assert by_day["2026-12-04"]["cap"] == 0 and by_day["2026-12-04"]["note"].startswith("Examen")
    today = authed.get("/api/focus/today").json()
    assert [b["title"] for b in today["blocks"]] == ["Tipos del dominio"]
    bid = today["blocks"][0]["id"]

    r = authed.post(f"/api/focus/blocks/{bid}/outcome", json={"outcome": "missed"})
    assert r.status_code == 200
    # El 4 no hay plan y el 5 está lleno (120): va al 6, donde caben 60 + 60.
    assert r.json()["changes"] == ["Tipos del dominio (60') pasa al 6"]
    assert (
        authed.post(f"/api/focus/blocks/{bid}/outcome", json={"outcome": "done"}).status_code == 409
    )
    cal = {d["date"]: d for d in authed.get("/api/focus").json()["calendar"]}
    assert cal["2026-12-06"]["used"] == 120
    moved = [b for b in cal["2026-12-06"]["blocks"] if b["moved_from"] == "2026-12-03"]
    assert len(moved) == 1 and moved[0]["status"] == "pending"


def test_api_partial_cuts_lower_priority(authed: TestClient) -> None:
    f = make_focus(authed)
    cal = {d["date"]: d for d in f["calendar"]}
    sat = next(b for b in cal["2026-12-05"]["blocks"] if b["title"] == "Módulo")
    # Marcado el día 5 desde el día 3 (día pasado o futuro da igual: va a días posteriores).
    r = authed.post(
        f"/api/focus/blocks/{sat['id']}/outcome", json={"outcome": "partial", "remaining_min": 60}
    )
    assert r.json()["changes"] == ["Módulo (lo que falta) (60') pasa al 6"]
    r = authed.post(
        f"/api/focus/blocks/{cal['2026-12-06']['blocks'][0]['id']}/outcome",
        json={"outcome": "missed"},
    )
    # Ya no hay días después del 6: no cabe, se recorta.
    assert r.json()["changes"] == ["Recortado: Tests (60')"]


def test_focus_is_private_per_account(authed: TestClient, session: Session) -> None:
    f = make_focus(authed)
    other = User(username="otro", name="Otro")
    session.add(other)
    session.commit()
    with Session(session.get_bind(), info={db.UID_KEY: other.id}) as s2:
        assert focus_svc.current(s2, TODAY) is None
    assert authed.get("/api/focus").json()["id"] == f["id"]


def test_emails_show_focus_with_links(authed: TestClient, session: Session) -> None:
    from kairos.services import ai

    make_focus(authed)
    email = render_morning(session, TODAY, "http://k.local")
    assert "Faltan 4 días para el trabajo." in email.text
    assert email.subject.startswith("Hoy toca: Tipos del dominio")
    review = ai.run_daily_review(session, TODAY, use_ai=False)
    evening = render_evening(session, review, "http://k.local")
    assert "¿HECHO?" in evening.text and "/foco/marcar/" in evening.html
    assert "/done" in evening.html and "/missed" in evening.html


def test_automations_api_and_dispatch(
    authed: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = authed.put(
        "/api/auth/automations",
        json={
            "morning_email": False,
            "morning_time": "06:45",
            "evening_email": True,
            "evening_time": "22:00",
        },
    )
    assert r.status_code == 200 and r.json()["automations"]["evening_time"] == "22:00"
    assert (
        authed.put(
            "/api/auth/automations",
            json={
                "morning_email": True,
                "morning_time": "25:00",
                "evening_email": True,
                "evening_time": "22:00",
            },
        ).status_code
        == 422
    )

    sent: list[str] = []
    from kairos.services.emails import jobs

    monkeypatch.setattr(jobs, "recipient", lambda s: "a@b.es")
    monkeypatch.setattr(jobs, "send_morning", lambda s, d: sent.append("morning"))

    def evening(s: Session, d: date) -> None:
        sent.append("evening")
        jobs.mark_done(s, "evening", d)

    monkeypatch.setattr(jobs, "send_evening", evening)
    session.expire_all()
    assert scheduler.dispatch(session, datetime(2026, 12, 3, 6, 45)) == []  # mañana apagada
    assert scheduler.dispatch(session, datetime(2026, 12, 3, 21, 30)) == []  # aún no
    assert scheduler.dispatch(session, datetime(2026, 12, 3, 22, 0)) == ["evening"]
    assert scheduler.dispatch(session, datetime(2026, 12, 3, 22, 1)) == []  # una vez al día
    assert scheduler.dispatch(session, datetime(2026, 12, 3, 23, 5)) == []
    assert sent == ["evening"]


def test_failed_send_is_not_retried_every_minute(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kairos.services.emails import jobs

    calls: list[int] = []

    def boom(s: Session, d: date) -> None:
        calls.append(1)
        raise RuntimeError("smtp")

    monkeypatch.setattr(jobs, "recipient", lambda s: "a@b.es")
    monkeypatch.setattr(jobs, "send_morning", boom)
    for minute in (30, 31, 32):
        with contextlib.suppress(RuntimeError):
            scheduler.dispatch(session, datetime(2026, 12, 3, 7, minute))
    assert calls == [1]
    logs = session.exec(select(EmailLog)).all()
    assert [(e.kind, e.ok) for e in logs] == [("morning", False)]


def test_close_day_runs_without_email(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from kairos.services import ai
    from kairos.services.emails import jobs

    ran: list[date] = []
    monkeypatch.setattr(jobs, "recipient", lambda s: "")
    monkeypatch.setattr(ai, "run_daily_review", lambda s, d: ran.append(d))
    assert scheduler.dispatch(session, datetime(2026, 12, 3, 21, 30)) == ["review"]
    assert scheduler.dispatch(session, datetime(2026, 12, 3, 21, 31)) == []
    assert ran == [date(2026, 12, 3)]
