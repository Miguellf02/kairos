from datetime import date

import pytest
from fastapi.testclient import TestClient

from kairos.infra.email import sender
from tests.conftest import TODAY
from tests.fakes import FakeLLMClient, food_ok


def test_health_is_public(client: TestClient) -> None:
    assert client.get("/api/health").json()["status"] == "ok"


def test_api_requires_login(client: TestClient) -> None:
    assert client.get("/api/dashboard").status_code == 401
    assert client.post("/api/auth/login", json={"password": "mal"}).status_code == 401
    assert client.get("/api/auth/me").json() == {"authenticated": False, "user": None}


def test_spa_fallback(client: TestClient) -> None:
    r = client.get("/check/2026-12-03")
    assert r.status_code == 200


def test_dashboard(authed: TestClient) -> None:
    d = authed.get("/api/dashboard").json()
    assert d["date"] == TODAY.isoformat()
    assert d["phase"]["name"] == "base"
    assert [g["title"] for g in d["goals"]["main"]] == ["Shred"]
    assert d["plan"]["kcal_target"] and d["plan"]["sessions"]
    assert len(d["week"]["days"]) == 7
    assert d["week"]["runs_planned"] <= 3


def test_check_one_tap_cycle(authed: TestClient) -> None:
    items = authed.get(f"/api/check/{TODAY}").json()["items"]
    creatina = next(i for i in items if i["label"] == "Creatina")
    url = f"/api/check/{TODAY}/{creatina['item_id']}"
    r = authed.put(url, json={"done": True}).json()
    assert next(i for i in r["items"] if i["label"] == "Creatina")["done"] is True
    r = authed.put(url, json={"done": None}).json()
    assert next(i for i in r["items"] if i["label"] == "Creatina")["done"] is None
    assert (
        authed.put(f"/api/check/2026-12-04/{creatina['item_id']}", json={"done": True}).status_code
        == 400
    )


def test_training_check_marks_sessions_done(authed: TestClient) -> None:
    assert authed.get("/api/dashboard").json()["plan"]["sessions"]
    items = authed.get(f"/api/check/{TODAY}").json()["items"]
    training = next(i for i in items if i["kind"] == "training")
    authed.put(f"/api/check/{TODAY}/{training['item_id']}", json={"done": True})
    sessions = authed.get("/api/dashboard").json()["plan"]["sessions"]
    assert sessions and all(s["status"] == "done" for s in sessions)


def test_checklist_crud(authed: TestClient) -> None:
    item = authed.post("/api/checklist", json={"label": "Meditar"}).json()
    assert item["kind"] == "manual"
    upd = authed.put(
        f"/api/checklist/{item['id']}", json={"label": "Meditar 10'", "active": False}
    ).json()
    assert upd["label"] == "Meditar 10'" and upd["active"] is False
    labels = [i["label"] for i in authed.get(f"/api/check/{TODAY}").json()["items"]]
    assert "Meditar 10'" not in labels  # inactivo
    assert authed.delete(f"/api/checklist/{item['id']}").status_code == 200


def test_known_meal_resolves_from_local_db_without_ai(
    authed: TestClient, fake_llm: FakeLLMClient
) -> None:
    meal = authed.post("/api/meals", json={"text": "bocata de pollo y una coca zero"}).json()
    assert meal["status"] == "estimated" and fake_llm.calls == []
    assert {i["source"] for i in meal["items"]} == {"db"}
    assert meal["kcal"] == 541  # 540 bocadillo de pollo + 1 refresco sin azúcar


def test_unknown_part_goes_to_ai_and_correction_is_learned(
    authed: TestClient, fake_llm: FakeLLMClient
) -> None:
    fake_llm.queue = [food_ok(300, 20)]
    text = "un plátano y un plato de quinoa con tofu"
    meal = authed.post("/api/meals", json={"text": text}).json()
    assert meal["status"] == "pending"
    [m] = authed.get("/api/meals").json()
    assert m["status"] == "estimated"
    assert [i["source"] for i in m["items"]] == ["db", "ai"]
    assert m["kcal"] == 405  # 105 de la BD + 300 de la IA
    prompt = fake_llm.calls[0]["prompt"]
    assert "quinoa" in prompt and "platano" not in prompt.lower()
    fixed = authed.put(f"/api/meals/{m['id']}", json={"kcal": 600, "protein_g": 40}).json()
    assert fixed["status"] == "corrected"
    assert authed.get("/api/dashboard").json()["intake"]["kcal"] == 600
    # La corrección pasa a ser un alimento personal: la próxima vez, sin IA.
    again = authed.post("/api/meals", json={"text": text}).json()
    assert again["status"] == "estimated" and again["kcal"] == 600
    assert again["items"][0]["source"] == "personal" and len(fake_llm.calls) == 1
    mine = authed.get("/api/foods", params={"personal": True}).json()
    assert [f["kcal"] for f in mine] == [600]


def test_meal_without_ai_is_marked_failed(authed: TestClient, fake_llm: FakeLLMClient) -> None:
    fake_llm.available = False
    authed.post("/api/meals", json={"text": "algo"})
    [m] = authed.get("/api/meals").json()
    assert m["status"] == "failed" and m["kcal"] is None
    assert authed.get("/api/ai/status").json()["available"] is False


def test_workout_marks_planned_session_done(authed: TestClient) -> None:
    w = authed.post("/api/workouts", json={"text": "rodaje 25 min suave"}).json()
    assert w["kind"] == "run"
    sessions = authed.get("/api/dashboard").json()["plan"]["sessions"]
    assert any(s["status"] == "done" for s in sessions)


def test_weights_and_trend(authed: TestClient) -> None:
    for i, kg in enumerate([78.4, 78.2, 78.0, 77.9, 77.7]):
        authed.post("/api/weights", json={"kg": kg, "day": f"2026-11-{14 + i * 3}"})
    authed.post("/api/weights", json={"kg": 77.5, "day": "2026-12-03"})
    authed.post("/api/weights", json={"kg": 77.6, "day": "2026-12-03"})  # upsert del mismo día
    w = authed.get("/api/weights?days=60").json()
    assert len(w["points"]) == 6 and w["points"][-1]["kg"] == 77.6
    assert w["rate_kg_week"] is not None and w["rate_kg_week"] > 0
    goal = authed.get("/api/goals").json()[0]
    assert goal["metric_current"] == w["current_avg7"]


def test_goals_crud(authed: TestClient) -> None:
    g = authed.post(
        "/api/goals", json={"title": "Inglés C1", "horizon": "long", "deadline": "2027-12-31"}
    ).json()
    assert g["horizon"] == "long"
    g2 = authed.put(f"/api/goals/{g['id']}", json={**g, "title": "Inglés C2"}).json()
    assert g2["title"] == "Inglés C2"
    authed.put(f"/api/goals/{g['id']}", json={**g2, "archived": True})
    assert all(x["id"] != g["id"] for x in authed.get("/api/goals").json())
    assert authed.delete(f"/api/goals/{g['id']}").status_code == 200


def test_plan_and_session_patch(authed: TestClient) -> None:
    days = authed.get("/api/plan?days=7").json()["days"]
    assert len(days) == 7 and all(d["kcal_target"] for d in days)
    s = next(x for d in days for x in d["sessions"])
    r = authed.patch(f"/api/plan/sessions/{s['id']}", json={"status": "skipped", "time": "07:15"})
    assert r.json()["status"] == "skipped" and r.json()["time"] == "07:15"


def test_profile_and_vision(authed: TestClient) -> None:
    p = authed.get("/api/profile").json()
    p["height_cm"] = 181
    assert authed.put("/api/profile", json=p).json()["height_cm"] == 181
    authed.put("/api/future/vision", json={"vision": "Zúrich 2028"})
    assert authed.get("/api/future").json()["vision"] == "Zúrich 2028"


def test_send_email_endpoint(authed: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []
    monkeypatch.setattr(sender, "send", lambda settings, email, to: sent.append(email.subject))
    r = authed.post("/api/emails/morning/send").json()
    assert r["ok"] and sent and sent[0].startswith("Hoy toca")


def test_send_email_without_smtp_fails_cleanly(authed: TestClient) -> None:
    r = authed.post("/api/emails/morning/send")
    assert r.status_code == 400 and "SMTP" in r.json()["detail"]


def test_strategist_without_ai_uses_template(authed: TestClient, fake_llm: FakeLLMClient) -> None:
    fake_llm.available = False
    r = authed.post("/api/agents/strategist/run")
    assert r.status_code == 200
    c = r.json()["content"]
    assert c["author"] == "template" and c["next_steps"] and c["facts"]["semana"]


def test_today_override_is_used(authed: TestClient) -> None:
    assert authed.get("/api/dashboard").json()["today"] == date(2026, 12, 3).isoformat()


def test_streaks_endpoint(authed: TestClient) -> None:
    items = authed.get("/api/check/2026-12-02").json()["items"]
    for day in ("2026-12-01", "2026-12-02"):
        for it in items:
            authed.put(f"/api/check/{day}/{it['item_id']}", json={"done": True})
    s = authed.get("/api/streaks").json()
    assert s["days"] == 2


def test_training_paces_follow_reference_race(authed: TestClient) -> None:
    t = authed.get("/api/training").json()
    assert t["reference"] is None and t["paces"]["vdot"] == 38.0
    assert t["week"]["volume_km"] > 0 and isinstance(t["changes"], list)
    p = authed.get("/api/profile").json()
    p |= {"ref_race_km": 21.0975, "ref_race_time_s": 6180, "ref_race_date": "2025-10-01"}
    assert authed.put("/api/profile", json=p).status_code == 200
    t = authed.get("/api/training").json()
    assert t["reference"]["time"] == "1:43:00"
    assert 38.0 < t["paces"]["vdot"] < 43.6  # con desentrenamiento por el parón
    assert t["paces"]["easy"].endswith("/km")


def test_dashboard_has_score_and_deviations(authed: TestClient) -> None:
    d = authed.get("/api/dashboard").json()
    assert isinstance(d["deviations"], list)
    assert 0 <= d["checklist"]["score"] <= 100
    foods = authed.get("/api/foods", params={"q": "lentejas"}).json()
    assert foods and foods[0]["name"].startswith("Lentejas")
