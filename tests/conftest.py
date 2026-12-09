from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from kairos.ai import client as llm_client
from kairos.api.app import bootstrap, create_app
from kairos.api.routes import get_today
from kairos.infra import db
from kairos.infra import settings as config
from tests.fakes import FakeLLMClient

PASSWORD = "test-password"
TODAY = date(2026, 12, 3)  # jueves, fase base

PROFILE = """
profile:
  name: Test
  birth_date: 2002-02-01
  height_cm: 178
  start_weight_kg: 78
  target_weight_kg: 70
  work_schedule:
    - until: 2026-12-18
      start: "09:00"
      end: "19:00"
    - from: 2026-12-21
      start: "10:00"
      end: "19:30"
goals:
  main:
    - title: Shred
      deadline: 2027-04-25
      metric_name: Peso
      metric_unit: kg
      metric_start: 78
      metric_target: 70
  short:
    - title: Cert
      deadline: 2026-12-18
checklist:
  - label: Entreno
    kind: training
  - label: Kcal
    kind: kcal
  - label: Proteína
    kind: protein
  - label: Creatina
  - label: Estudio cert
    active_until: 2026-12-18
"""


@pytest.fixture
def fake_llm() -> Iterator[FakeLLMClient]:
    fake = FakeLLMClient()
    llm_client.set_client(fake)
    yield fake
    llm_client.set_client(None)


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_llm: FakeLLMClient) -> Iterator[Path]:
    (tmp_path / "profile.yaml").write_text(PROFILE, encoding="utf-8")
    monkeypatch.setenv("KAIROS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("KAIROS_DB_FILE", "test.db")
    monkeypatch.setenv("KAIROS_PASSWORD", PASSWORD)
    monkeypatch.setenv("KAIROS_SESSION_SECRET", "s" * 32)
    monkeypatch.setenv("KAIROS_SCHEDULER_ENABLED", "false")
    monkeypatch.setenv("KAIROS_SMTP_USER", "")
    monkeypatch.setenv("KAIROS_SMTP_PASSWORD", "")
    # Aislados del .env de producción (HTTPS de Tailscale): el TestClient va por http.
    monkeypatch.setenv("KAIROS_COOKIE_SECURE", "false")
    monkeypatch.setenv("KAIROS_BASE_URL", "http://localhost:8000")
    config.get_settings.cache_clear()
    db.get_engine.cache_clear()
    yield tmp_path
    db.get_engine().dispose()
    config.get_settings.cache_clear()
    db.get_engine.cache_clear()


@pytest.fixture
def session(env: Path) -> Iterator[Session]:
    bootstrap(config.get_settings())
    with Session(db.get_engine(), info={db.UID_KEY: 1}) as s:
        yield s


@pytest.fixture
def client(env: Path) -> Iterator[TestClient]:
    app = create_app(start_scheduler=False)
    app.dependency_overrides[get_today] = lambda: TODAY
    with TestClient(app) as c:
        yield c


@pytest.fixture
def authed(client: TestClient) -> TestClient:
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    return client
