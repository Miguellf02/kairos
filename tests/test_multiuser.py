"""Cuentas: login con usuario, invitaciones, contraseñas y aislamiento total entre cuentas."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from kairos.api import auth
from kairos.domain.enums import SessionKind
from kairos.domain.types import PlanBundle, SessionPlan
from kairos.engine import general as gen
from kairos.engine.guardrails import enforce_plan
from kairos.engine.nutrition import BodyStats
from kairos.engine.planner import DEFAULT_PACES
from kairos.infra import db
from kairos.infra.models import Meal, User
from tests.conftest import PASSWORD, TODAY

GUEST_PW = "invitado-secreto-1"


@pytest.fixture(autouse=True)
def _no_rate_limit() -> Iterator[None]:
    auth._failures.clear()
    yield
    auth._failures.clear()


def _invite(owner: TestClient) -> str:
    r = owner.post("/api/admin/invites")
    assert r.status_code == 200, r.text
    url = r.json()["url"]
    assert "/invitacion/" in url
    return str(url.rsplit("/", 1)[1])


@pytest.fixture
def guest(authed: TestClient) -> Iterator[TestClient]:
    token = _invite(authed)
    with TestClient(authed.app) as c:
        r = c.post(
            "/api/auth/register",
            json={"token": token, "username": "Invitado", "password": GUEST_PW, "name": "Invitado"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["username"] == "invitado"
        yield c


def _owner_data(owner: TestClient) -> dict[str, int]:
    day = TODAY.isoformat()
    meal = owner.post("/api/meals", json={"text": "2 huevos", "day": day}).json()
    owner.post("/api/weights", json={"kg": 77.4, "day": day})
    goal = owner.post("/api/goals", json={"title": "Secreto del admin", "horizon": "main"}).json()
    item = owner.get("/api/checklist").json()[0]
    sess = owner.get("/api/dashboard").json()["plan"]["sessions"]
    event = owner.post("/api/events", json={"title": "Médico", "day": day}).json()
    owner.put("/api/future/vision", json={"vision": "Mi visión privada"})
    return {
        "meal": meal["id"],
        "goal": goal["id"],
        "item": item["id"],
        "session": sess[0]["id"] if sess else 0,
        "event": event["id"],
    }


# ------------------------------------------------------------------------------ login


def test_login_with_username_and_legacy_password_only(client: TestClient) -> None:
    r = client.post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
    assert r.status_code == 200
    me = client.get("/api/auth/me").json()
    assert me["authenticated"] and me["user"]["username"] == "admin" and me["user"]["is_admin"]
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200


def test_wrong_password_or_unknown_user(client: TestClient) -> None:
    bad = {"username": "admin", "password": "nope"}
    assert client.post("/api/auth/login", json=bad).status_code == 401
    ghost = {"username": "nadie", "password": PASSWORD}
    assert client.post("/api/auth/login", json=ghost).status_code == 401


def test_rate_limit_per_user(client: TestClient) -> None:
    for _ in range(auth.MAX_FAILURES_PER_MIN):
        client.post("/api/auth/login", json={"username": "admin", "password": "x"})
    blocked = client.post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
    assert blocked.status_code == 429


# ------------------------------------------------------------------------------ invitaciones


def test_invite_is_single_use(authed: TestClient) -> None:
    token = _invite(authed)
    with TestClient(authed.app) as c:
        assert c.get(f"/api/auth/invite/{token}").json() == {"valid": True}
        body = {"token": token, "username": "ana", "password": "12345678"}
        assert c.post("/api/auth/register", json=body).status_code == 200
        assert c.get(f"/api/auth/invite/{token}").json() == {"valid": False}
    with TestClient(authed.app) as c2:
        body = {"token": token, "username": "otra", "password": "12345678"}
        assert c2.post("/api/auth/register", json=body).status_code == 400


def test_register_validation(authed: TestClient) -> None:
    token = _invite(authed)
    with TestClient(authed.app) as c:
        short = {"token": token, "username": "ana", "password": "corta"}
        assert c.post("/api/auth/register", json=short).status_code == 400
        taken = {"token": token, "username": "admin", "password": "12345678"}
        assert c.post("/api/auth/register", json=taken).status_code == 400
        bad = {"token": token, "username": "a b", "password": "12345678"}
        assert c.post("/api/auth/register", json=bad).status_code == 400
        fake = {"token": "inventado", "username": "ana", "password": "12345678"}
        assert c.post("/api/auth/register", json=fake).status_code == 400


def test_only_admin_manages_invites_and_server(guest: TestClient) -> None:
    assert guest.post("/api/admin/invites").status_code == 403
    assert guest.get("/api/admin/users").status_code == 403
    assert guest.post("/api/system/restart").status_code == 403


def test_admin_lists_accounts_without_data(authed: TestClient, guest: TestClient) -> None:
    users = authed.get("/api/admin/users").json()["users"]
    assert [u["username"] for u in users] == ["admin", "invitado"]
    assert set(users[0]) == {"id", "username", "name", "is_admin", "created_at", "last_login_at"}


# ------------------------------------------------------------------------------ aislamiento


def test_new_account_starts_empty(authed: TestClient, guest: TestClient) -> None:
    _owner_data(authed)
    assert guest.get("/api/onboarding").json()["needed"] is True
    dash = guest.get("/api/dashboard").json()
    assert all(v == [] for v in dash["goals"].values())
    assert dash["intake"]["meals"] == 0
    assert dash["weight"]["points"] == []
    assert dash["days_to_race"] is None and dash["program"] == "general"
    assert guest.get("/api/meals", params={"day": TODAY.isoformat()}).json() == []
    assert guest.get("/api/weights").json()["points"] == []
    assert guest.get("/api/goals").json() == []
    assert guest.get("/api/future").json()["vision"] == ""
    assert guest.get("/api/profile").json()["name"] == "Invitado"
    labels = [i["label"] for i in guest.get("/api/checklist").json()]
    assert labels == ["Entreno del plan hecho", "Kcal dentro del objetivo", "Proteína alcanzada"]
    span = {"start": TODAY.isoformat(), "end": TODAY.isoformat()}
    events = guest.get("/api/events", params=span).json()
    assert authed.get("/api/events", params=span).json()
    assert all(e["title"] != "Médico" for e in events)
    export = guest.get("/api/export").json()
    assert export["goals"] == [] and export["meals"] == [] and export["weights"] == []
    assert "Secreto del admin" not in str(export) and "Mi visión privada" not in str(export)


def test_cannot_touch_other_accounts_rows(authed: TestClient, guest: TestClient) -> None:
    ids = _owner_data(authed)
    goal = {"title": "Hackeado", "horizon": "main"}
    assert guest.put(f"/api/goals/{ids['goal']}", json=goal).status_code == 404
    assert guest.delete(f"/api/goals/{ids['goal']}").status_code == 404
    assert guest.delete(f"/api/meals/{ids['meal']}").status_code == 404
    fix = {"kcal": 1, "protein_g": 1}
    assert guest.put(f"/api/meals/{ids['meal']}", json=fix).status_code == 404
    day = TODAY.isoformat()
    assert guest.put(f"/api/check/{day}/{ids['item']}", json={"done": True}).status_code == 404
    assert guest.delete(f"/api/checklist/{ids['item']}").status_code == 404
    assert guest.delete(f"/api/events/{ids['event']}").status_code == 404
    if ids["session"]:
        r = guest.patch(f"/api/plan/sessions/{ids['session']}", json={"status": "done"})
        assert r.status_code == 404
    # Lo del admin sigue intacto.
    goals = [g["title"] for g in authed.get("/api/goals").json()]
    assert "Secreto del admin" in goals
    assert authed.get("/api/meals", params={"day": day}).json()[0]["id"] == ids["meal"]


def test_guest_writes_stay_his(authed: TestClient, guest: TestClient) -> None:
    before = authed.get("/api/dashboard").json()
    day = TODAY.isoformat()
    guest.post("/api/meals", json={"text": "pizza entera", "day": day})
    guest.post("/api/weights", json={"kg": 90, "day": day})
    guest.post("/api/goals", json={"title": "Meta del invitado", "horizon": "main"})
    after = authed.get("/api/dashboard").json()
    assert after["intake"] == before["intake"]
    assert after["weight"]["points"] == before["weight"]["points"]
    assert all(g["title"] != "Meta del invitado" for g in authed.get("/api/goals").json())
    assert [g["title"] for g in guest.get("/api/goals").json()] == ["Meta del invitado"]


def test_session_without_user_fails_closed(session: Session) -> None:
    with Session(db.get_engine()) as raw, pytest.raises(db.TenantError):
        raw.exec(select(Meal)).all()
    with Session(db.get_engine()) as raw:  # tablas de cuentas: sí
        assert raw.exec(select(User)).first() is not None


def test_bound_session_cannot_write_into_other_user(session: Session) -> None:
    session.add(Meal(user_id=999, day=TODAY, text="x"))
    session.commit()
    rows = session.exec(select(Meal)).all()
    assert rows and all(m.user_id == 1 for m in rows)


# ------------------------------------------------------------------------------ contraseña


def test_password_change_logs_out_other_sessions(guest: TestClient) -> None:
    with TestClient(guest.app) as other:
        login = {"username": "invitado", "password": GUEST_PW}
        assert other.post("/api/auth/login", json=login).status_code == 200
        wrong = {"current": "mala-1234", "new": "nueva-clave-9"}
        assert guest.post("/api/auth/password", json=wrong).status_code == 400
        body = {"current": GUEST_PW, "new": "nueva-clave-9"}
        assert guest.post("/api/auth/password", json=body).status_code == 200
        assert guest.get("/api/dashboard").status_code == 200  # esta sigue
        assert other.get("/api/dashboard").status_code == 401  # la otra no
        new_login = {"username": "invitado", "password": "nueva-clave-9"}
        assert other.post("/api/auth/login", json=new_login).status_code == 200


# ------------------------------------------------------------------------------ plan general


def test_preferences_shape_the_general_plan(guest: TestClient) -> None:
    profile = guest.get("/api/profile").json()
    race_day = TODAY + timedelta(weeks=10)
    race_day += timedelta(days=6 - race_day.weekday())  # domingo
    profile.update(
        height_cm=180,
        start_weight_kg=80,
        target_weight_kg=80,
        goal_type="race",
        days_per_week=4,
        activities=["run", "strength"],
        level="regular",
        train_time="19:00",
        race_name="10K de mi barrio",
        race_date=race_day.isoformat(),
        race_km=10,
    )
    assert guest.put("/api/profile", json=profile).status_code == 200
    dash = guest.get("/api/dashboard").json()
    assert dash["race"]["name"] == "10K de mi barrio"
    assert dash["days_to_race"] == (race_day - TODAY).days
    assert "10K de mi barrio" in dash["phase"]["label"]
    # El plan empieza el día del alta (fecha real): se mira la semana siguiente.
    signup = date.today()
    nxt = signup - timedelta(days=signup.weekday()) + timedelta(days=7)
    plan = guest.get("/api/plan", params={"start": nxt.isoformat(), "days": 7}).json()
    kinds = [s["kind"] for d in plan["days"] for s in d["sessions"]]
    assert kinds and "mma" not in kinds
    assert all(s["time"] in ("19:00", "09:30") for d in plan["days"] for s in d["sessions"])


def _week_sessions(prefs: gen.GeneralPrefs, monday: date) -> list[SessionPlan]:
    return gen.build_general(monday, monday + timedelta(days=6), prefs, DEFAULT_PACES)


@pytest.mark.parametrize("days", [2, 3, 4, 5, 6])
@pytest.mark.parametrize("acts", [(True, True), (True, False), (False, True)])
def test_general_weeks_respect_guardrails(days: int, acts: tuple[bool, bool]) -> None:
    monday = date(2027, 1, 4)
    prefs = gen.GeneralPrefs(start=monday, days=days, run=acts[0], strength=acts[1])
    for w in range(12):
        week = _week_sessions(prefs, monday + timedelta(weeks=w))
        assert len(week) == days
        assert sum(1 for s in week if s.is_run) <= gen.MAX_RUNS
        assert all(s.day.weekday() >= 5 for s in week if s.kind == SessionKind.long_run)
        if not acts[0]:
            assert all(s.kind == SessionKind.strength for s in week)
        res = enforce_plan(
            gen_bundle(week),
            schedule=[],
            stats=BodyStats(80, 180, 30, "male"),
            loss_rate=None,
            window=lambda d: gen.window(prefs, d),
            general=True,
        )
        assert not [v for v in res.violations if v.code not in ("kcal_band", "protein_band")]


def gen_bundle(sessions: list[SessionPlan]) -> PlanBundle:
    return PlanBundle(sessions=sessions, days=[], notes="")


def test_race_week_has_race_and_rest_around_it() -> None:
    start = date(2027, 1, 4)
    race = date(2027, 3, 14)  # domingo
    prefs = gen.GeneralPrefs(start=start, days=5, race_date=race, race_km=21.1, level="regular")
    week = _week_sessions(prefs, race - timedelta(days=6))
    assert [s.intensity for s in week if s.day == race] == ["race"]
    assert not [s for s in week if race - timedelta(days=2) <= s.day < race]
    assert gen.phase(prefs, race - timedelta(days=10)).name == "taper"
    assert gen.phase(prefs, race + timedelta(days=3)).name == "recovery"


def test_muscle_goal_eats_more_than_fat_loss() -> None:
    from kairos.engine.nutrition import day_nutrition, goal_config

    stats = BodyStats(75, 178, 25, "male")
    gain = day_nutrition(stats, [], cfg=goal_config("muscle", 75, 80)).kcal_target
    keep = day_nutrition(stats, [], cfg=goal_config("fitness", 75, 75)).kcal_target
    loss = day_nutrition(stats, [], cfg=goal_config("fat_loss", 75, 70)).kcal_target
    assert gain > keep > loss
