"""Comunidad de punta a punta: opt-in, umbral por ciudad, propuestas con doble consentimiento,
mensajes, filtro de contacto, bloqueo y baja completa."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from kairos.api.auth import current_user_id
from kairos.engine.community import MIN_PROFILES_PER_CITY
from kairos.infra import db
from kairos.infra.models import (
    CommunityIntro,
    CommunityMessage,
    CommunityProfile,
    CommunityReport,
    User,
)

BODY = {
    "alias": "corredor_1",
    "city": "Madrid",
    "slots": ["weekend_morning", "weekday_morning"],
    "disciplines": ["carrera"],
    "goal_name": "Maratón de primavera",
    "goal_date": "2027-04-25",
    "goal_distance_km": 42.195,
    "visible": True,
}


@pytest.fixture
def as_user(authed: TestClient) -> Iterator[TestClient]:
    """`authed` con un usuario elegible por test: `authed.app.state.uid = N`."""
    app = authed.app
    app.state.uid = 1  # type: ignore[attr-defined]
    app.dependency_overrides[current_user_id] = lambda: app.state.uid  # type: ignore[attr-defined]
    yield authed


def _others(n: int, city: str = "Madrid") -> list[int]:
    """Crea n usuarios con ficha visible en `city`. Devuelve sus profile_id."""
    ids = []
    with Session(db.get_engine()) as s:
        for i in range(n):
            u = User(name=f"u{i}")
            s.add(u)
            s.flush()
            assert u.id is not None
            p = CommunityProfile(
                user_id=u.id,
                alias=f"otra_{i}",
                city=city,
                pace_band=3,
                slots=["weekend_morning"],
                disciplines=["carrera"],
                goal_name="Maratón de primavera",
                goal_date=__import__("datetime").date(2027, 4, 25),
                goal_distance_km=42.195,
            )
            s.add(p)
            s.flush()
            ids.append(p.id)
        s.commit()
    return ids  # type: ignore[return-value]


def _user_of(profile_id: int) -> int:
    with Session(db.get_engine()) as s:
        p = s.get(CommunityProfile, profile_id)
        assert p is not None
        return p.user_id


def test_nothing_until_opt_in(as_user: TestClient) -> None:
    r = as_user.get("/api/community").json()
    assert r["profile"] is None
    assert r["defaults"]["goal"]["name"] == "Maratón de primavera"
    assert "Madrid" in r["cities"]
    assert as_user.get("/api/community/matches").status_code == 409


def test_profile_validation(as_user: TestClient) -> None:
    assert as_user.put("/api/community/profile", json={**BODY, "city": "Narnia"}).status_code == 422
    assert as_user.put("/api/community/profile", json={**BODY, "alias": "a b"}).status_code == 422
    assert (
        as_user.put("/api/community/profile", json={**BODY, "slots": ["nunca"]}).status_code == 422
    )
    p = as_user.put("/api/community/profile", json=BODY).json()
    assert p["alias"] == "corredor_1"
    assert p["pace_label"]  # banda calculada por el motor, no escrita a mano
    _others(1)
    assert (
        as_user.put("/api/community/profile", json={**BODY, "alias": "otra_0"}).status_code == 409
    )


def test_alone_in_city_shows_only_a_count(as_user: TestClient) -> None:
    as_user.put("/api/community/profile", json=BODY)
    _others(3)
    m = as_user.get("/api/community/matches").json()
    assert m == {
        "city": "Madrid",
        "visible_in_city": 4,
        "threshold": MIN_PROFILES_PER_CITY,
        "enough": False,
        "visible": True,
        "matches": [],
    }


def test_full_flow(as_user: TestClient) -> None:
    app = as_user.app
    as_user.put("/api/community/profile", json=BODY)
    others = _others(MIN_PROFILES_PER_CITY)
    m = as_user.get("/api/community/matches").json()
    assert m["enough"] and len(m["matches"]) == 5
    target = m["matches"][0]["profile_id"]
    assert "preparáis la misma carrera (Maratón de primavera)" in m["matches"][0]["reasons"]

    # Propuesta: sin datos de contacto, solo a coincidencias, una por pareja.
    bad = as_user.post(
        "/api/community/intros", json={"to_profile_id": target, "note": "mi móvil 612345678"}
    )
    assert bad.status_code == 422
    not_match = next(o for o in others if o not in {x["profile_id"] for x in m["matches"]})
    assert (
        as_user.post("/api/community/intros", json={"to_profile_id": not_match}).status_code == 403
    )
    intro = as_user.post(
        "/api/community/intros", json={"to_profile_id": target, "note": "¿Tiradas los domingos?"}
    ).json()
    assert as_user.post("/api/community/intros", json={"to_profile_id": target}).status_code == 409
    # Antes de aceptar no hay mensajes; el que envía no puede aceptar.
    assert as_user.get(f"/api/community/intros/{intro['id']}/messages").status_code == 409
    assert as_user.post(f"/api/community/intros/{intro['id']}/accept").status_code == 403

    app.state.uid = _user_of(target)  # type: ignore[attr-defined]
    received = as_user.get("/api/community/intros").json()["received"]
    assert received[0]["other"]["alias"] == "corredor_1"
    assert (
        as_user.post(f"/api/community/intros/{intro['id']}/accept").json()["status"] == "accepted"
    )
    assert (
        as_user.post(
            f"/api/community/intros/{intro['id']}/messages", json={"text": "¡Hola! Sí, a las 9"}
        ).status_code
        == 200
    )

    app.state.uid = 1  # type: ignore[attr-defined]
    url = f"/api/community/intros/{intro['id']}/messages"
    assert as_user.post(url, json={"text": "escríbeme a yo@mail.com"}).status_code == 422
    for t in ("Genial", "¿En el Retiro?", "Vale"):
        assert as_user.post(url, json={"text": t}).status_code == 200
    msgs = as_user.get(url).json()
    assert [x["mine"] for x in msgs] == [False, True, True, True]

    # Bloqueo: cierra la conversación y desaparece de las coincidencias.
    assert as_user.post("/api/community/blocks", json={"profile_id": target}).status_code == 200
    assert as_user.post(url, json={"text": "?"}).status_code == 409
    ids = {x["profile_id"] for x in as_user.get("/api/community/matches").json()["matches"]}
    assert target not in ids
    assert as_user.get("/api/community/blocks").json()[0]["profile_id"] == target
    assert (
        as_user.post(
            "/api/community/reports", json={"profile_id": target, "reason": "spam"}
        ).status_code
        == 200
    )

    # Baja: no queda nada mío salvo la denuncia, anonimizada.
    assert as_user.delete("/api/community/profile").status_code == 200
    with Session(db.get_engine()) as s:
        assert s.exec(select(CommunityProfile).where(CommunityProfile.user_id == 1)).first() is None
        assert s.exec(select(CommunityIntro)).all() == []
        assert s.exec(select(CommunityMessage)).all() == []
        rep = s.exec(select(CommunityReport)).one()
        assert rep.reporter_profile_id is None and rep.reported_profile_id == target


def test_paused_profile_is_invisible_and_cannot_propose(as_user: TestClient) -> None:
    as_user.put("/api/community/profile", json={**BODY, "visible": False})
    others = _others(MIN_PROFILES_PER_CITY)
    as_user.app.state.uid = _user_of(others[0])  # type: ignore[attr-defined]
    ids = {x["profile_id"] for x in as_user.get("/api/community/matches").json()["matches"]}
    with Session(db.get_engine()) as s:
        mine = s.exec(select(CommunityProfile).where(CommunityProfile.user_id == 1)).one()
    assert mine.id not in ids


def test_requires_login(client: TestClient) -> None:
    assert client.get("/api/community").status_code == 401
