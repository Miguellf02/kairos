"""Cabeceras de seguridad, CSRF, límite de intentos de login y /health."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from kairos.api import auth


@pytest.fixture(autouse=True)
def _reset_login_failures() -> Iterator[None]:
    auth._failures.clear()
    yield
    auth._failures.clear()


def test_security_headers_on_api_and_spa(client: TestClient) -> None:
    for path in ("/api/health", "/"):
        h = client.get(path).headers
        assert "frame-ancestors 'none'" in h["content-security-policy"]
        assert "script-src 'self'" in h["content-security-policy"]
        assert h["x-content-type-options"] == "nosniff"
        assert h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "strict-origin-when-cross-origin"


def test_cross_site_writes_are_blocked(authed: TestClient) -> None:
    body = {"kg": 78.0}
    r = authed.post("/api/weights", json=body, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
    r = authed.post("/api/weights", json=body, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    # Mismo origen (navegador) y sin cabeceras (CLI, curl): pasan.
    assert authed.post(
        "/api/weights", json=body, headers={"Sec-Fetch-Site": "same-origin"}
    ).is_success
    assert authed.post(
        "/api/weights", json=body, headers={"Origin": "http://testserver"}
    ).is_success
    assert authed.post("/api/weights", json=body).is_success


def test_cross_site_reads_are_not_blocked(authed: TestClient) -> None:
    r = authed.get("/api/dashboard", headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 200


def test_login_rate_limit(client: TestClient) -> None:
    codes = [client.post("/api/auth/login", json={"password": "mal"}).status_code for _ in range(6)]
    assert codes[:5] == [401] * 5
    assert codes[5] == 429


def test_health_reports_db_llm_scheduler(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["db"] == {"ok": True}
    assert set(body["llm"]) == {"enabled", "available", "detail"}
    assert body["scheduler"]["running"] is False  # los tests arrancan sin scheduler


def test_responses_are_compressed(authed: TestClient) -> None:
    r = authed.get("/api/dashboard", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200
    assert r.headers.get("content-encoding") == "gzip"
    assert r.json()  # el cliente descomprime: el contenido es el mismo
