from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import TODAY


def test_stats_requires_login(client: TestClient) -> None:
    assert client.get("/api/stats").status_code == 401


def test_stats_empty_starts_today(authed: TestClient) -> None:
    r = authed.get("/api/stats?days=90")
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["kpis"]["since"] == TODAY.isoformat()
    assert s["kpis"]["days_tracked"] == 1
    assert s["kpis"]["weight_now"] is None
    assert len(s["weekday"]) == 7


def test_stats_counts_from_first_activity(authed: TestClient) -> None:
    authed.post("/api/weights", json={"kg": 78.4, "day": "2026-11-30"})
    authed.post("/api/weights", json={"kg": 77.9, "day": "2026-12-03"})
    authed.post("/api/workouts", json={"text": "6 km suaves en 35 min"})
    items = authed.get(f"/api/check/{TODAY}").json()["items"]
    creatina = next(i for i in items if i["label"] == "Creatina")
    authed.put(f"/api/check/{TODAY}/{creatina['item_id']}", json={"done": True})

    s = authed.get("/api/stats?days=30").json()
    k = s["kpis"]
    assert k["since"] == "2026-11-30"  # primer peso, no 30 días atrás
    assert k["days_tracked"] == 4
    assert k["weigh_ins"] == 2 and k["weight_now"] is not None
    assert k["workouts"] == 1 and k["runs"] == 1 and k["km"] == 6.0
    assert sum(w["days"] for w in s["weekly"]) == 4
    creat = next(i for i in s["items"] if i["label"] == "Creatina")
    assert creat["done"] >= 1
    assert s["best_week"] is not None


def test_system_endpoints(authed: TestClient, env: Path) -> None:
    assert authed.get("/api/system/deploy").json()["status"] == "unknown"
    assert authed.post("/api/system/update").json() == {"ok": True}
    assert (env / "deploy.request").exists()
    assert authed.post("/api/system/restart").json() == {"ok": True}
    assert (env / "restart.request").exists()


def test_system_requires_login(client: TestClient) -> None:
    assert client.post("/api/system/restart").status_code == 401
