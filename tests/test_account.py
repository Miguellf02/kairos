"""Onboarding y exportación de datos."""

from fastapi.testclient import TestClient

from tests.conftest import TODAY


def test_onboarding_needed_until_first_weight(authed: TestClient) -> None:
    s = authed.get("/api/onboarding").json()
    assert s["needed"] is True
    assert s["has_weight"] is False
    assert (
        authed.post("/api/weights", json={"kg": 78.4, "day": TODAY.isoformat()}).status_code == 200
    )
    s = authed.get("/api/onboarding").json()
    assert s == {"needed": False, "has_weight": True, "has_reference_race": False}


def test_export_contains_user_data_and_no_secrets(authed: TestClient) -> None:
    authed.post("/api/weights", json={"kg": 78.4, "day": TODAY.isoformat()})
    authed.post("/api/meals", json={"text": "café con leche", "day": TODAY.isoformat()})
    r = authed.get("/api/export")
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert data["weights"][0]["kg"] == 78.4
    assert data["meals"][0]["text"] == "café con leche"
    assert data["goals"] and data["checklist"] and data["profile"]
    text = r.text.lower()
    for secret in ("password", "hash", "agentrun", "email_log"):
        assert secret not in text


def test_export_requires_login(client: TestClient) -> None:
    assert client.get("/api/export").status_code == 401


def test_checklist_weight_is_editable(authed: TestClient) -> None:
    item = authed.get("/api/checklist").json()[0]
    body = {k: item[k] for k in ("label", "kind", "active", "active_until")} | {"weight": 4}
    assert authed.put(f"/api/checklist/{item['id']}", json=body).json()["weight"] == 4
