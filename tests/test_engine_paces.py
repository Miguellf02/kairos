"""Ritmos (VDOT de Daniels) y desentrenamiento."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kairos.engine.paces import (
    HALF_M,
    MARATHON_M,
    ReferenceRace,
    current_paces,
    detraining_factor,
    paces_from_vdot,
    predict_time_s,
    riegel_time_s,
    vdot,
)

HALF_143 = 1 * 3600 + 43 * 60


def test_vdot_matches_daniels_tables() -> None:
    # Tablas de Daniels: media en 1:43:00 ≈ VDOT 43-44; 10k en 50:03 ≈ VDOT 40; maratón 3:10:49 ≈ 50
    assert vdot(HALF_M, HALF_143) == pytest.approx(43.6, abs=0.15)
    assert vdot(10_000, 50 * 60 + 3) == pytest.approx(40.0, abs=0.3)
    assert vdot(MARATHON_M, 3 * 3600 + 10 * 60 + 49) == pytest.approx(50.0, abs=0.3)


def test_prediction_roundtrip() -> None:
    v = vdot(HALF_M, HALF_143)
    assert predict_time_s(v, HALF_M) == pytest.approx(HALF_143, abs=2)
    mar = predict_time_s(v, MARATHON_M)
    assert 3 * 3600 + 30 * 60 < mar < 3 * 3600 + 40 * 60  # Daniels: ~3:35 para VDOT 43,6
    riegel = riegel_time_s(HALF_143, HALF_M, MARATHON_M)
    assert abs(riegel - mar) < 6 * 60  # Riegel no se aleja mucho


@given(v=st.floats(30, 70))
def test_zones_are_ordered(v: float) -> None:
    p = paces_from_vdot(v)
    assert p.easy[0] < p.easy[1]  # (rápido, lento)
    assert p.interval[1] < p.threshold[0] <= p.threshold[1]
    assert p.threshold[0] < p.marathon < p.easy[0]  # en élite, el ritmo maratón roza el umbral


@given(a=st.floats(30, 69), d=st.floats(0.1, 5))
def test_faster_runner_faster_paces(a: float, d: float) -> None:
    slow, fast = paces_from_vdot(a), paces_from_vdot(a + d)
    assert fast.marathon <= slow.marathon and fast.easy[1] <= slow.easy[1]


def test_detraining() -> None:
    assert detraining_factor(0) == 1 and detraining_factor(1) == 1
    assert detraining_factor(3) == pytest.approx(1 - 2 * 0.0125)
    assert detraining_factor(100) == pytest.approx(0.88)


def test_break_ends_when_running_resumes() -> None:
    on = date(2025, 10, 1)
    resumed = on + timedelta(weeks=9)
    ref = ReferenceRace(21.0975, HALF_143, on, resumed)
    a = current_paces(ref, resumed + timedelta(days=1))
    b = current_paces(ref, resumed + timedelta(weeks=20))
    assert a == b  # volver a correr no devuelve la forma de golpe ni la sigue restando
    assert a.vdot == pytest.approx(43.6 * (1 - 8 * 0.0125), abs=0.15)
    still_off = current_paces(ReferenceRace(21.0975, HALF_143, on), on + timedelta(weeks=30))
    assert still_off.vdot == pytest.approx(43.6 * 0.88, abs=0.15)
