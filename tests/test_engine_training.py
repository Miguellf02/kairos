"""Generador de plan de entreno: propiedades (Hypothesis) + golden test del plan completo.

Golden: `tests/golden/plan_vdot38.json`. Para regenerarlo tras un cambio intencionado:
    UPDATE_GOLDEN=1 uv run pytest tests/test_engine_training.py
y revisar el diff en el PR.
"""

from __future__ import annotations

import json
import os
from datetime import date, time, timedelta
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from kairos.domain.enums import SessionKind
from kairos.domain.types import HARD, SessionPlan
from kairos.engine.calendar import BASE_PHASE_START, RACE_DATE
from kairos.engine.paces import paces_from_vdot
from kairos.engine.training import (
    DEFAULT_TRAINING,
    TrainingPlan,
    build_training_plan,
    long_runs,
    marathon_volumes,
)

GOLDEN = Path(__file__).parent / "golden" / "plan_vdot38.json"
END = RACE_DATE + timedelta(days=14)


def _window(start: time, minutes: int):  # type: ignore[no-untyped-def]
    end_min = start.hour * 60 + start.minute + minutes

    def w(_d: date) -> tuple[time, time]:
        return start, time(end_min // 60, end_min % 60)

    return w


def _plan(v: float = 38.0, start: time = time(7, 0), minutes: int = 120) -> TrainingPlan:
    return build_training_plan(BASE_PHASE_START, END, paces_from_vdot(v), _window(start, minutes))


def _is_run(s: SessionPlan) -> bool:
    return s.kind in (SessionKind.run, SessionKind.long_run)


def _check_invariants(plan: TrainingPlan) -> None:
    by_day: dict[date, list[SessionPlan]] = {}
    for w in plan.weeks:
        runs = [s for s in w.sessions if _is_run(s)]
        assert len(runs) <= 3, w.monday
        days = {s.day for s in w.sessions}
        assert len(days) <= 6, f"{w.monday}: sin día de descanso"
        assert all(s.day.weekday() != 5 for s in w.sessions), "el sábado es descanso"
        if w.phase in ("base", "marathon"):
            assert 6 <= len(w.sessions) <= 10, w.monday
        for s in w.sessions:
            by_day.setdefault(s.day, []).append(s)
            assert s.duration_min > 0
            if _is_run(s) and s.intensity != "race":
                assert s.distance_km and s.distance_km > 0
        if w.long_km:
            assert w.long_km <= DEFAULT_TRAINING.long_cap_km
    for d, ss in by_day.items():
        nxt = by_day.get(d + timedelta(days=1), [])
        assert sum(1 for s in ss if _is_run(s)) <= 1, d
        if any(s.intensity in HARD for s in ss):
            assert not any(s.intensity in HARD for s in nxt), f"{d}: dos días duros seguidos"
        if any(s.intensity == "heavy" for s in ss):
            assert not any(s.intensity in HARD for s in nxt), f"{d}: pierna antes de día duro"


def test_full_plan_invariants_default() -> None:
    _check_invariants(_plan())


@settings(max_examples=40, deadline=None)
@given(
    v=st.floats(30, 65),
    start_min=st.integers(6 * 60, 8 * 60),
    minutes=st.integers(60, 180),
)
def test_full_plan_invariants_any_runner(v: float, start_min: int, minutes: int) -> None:
    _check_invariants(_plan(v, time(start_min // 60, start_min % 60), minutes))


@given(start=st.floats(10, 40))
def test_volume_progression(start: float) -> None:
    cfg = DEFAULT_TRAINING
    vols = marathon_volumes(start, cfg)
    assert len(vols) == cfg.plan_weeks
    last_build = start
    for i, v in enumerate(vols[: cfg.peak_week], start=1):
        if i in cfg.cutback_weeks:
            assert v < last_build
            continue
        assert v <= last_build * (1 + cfg.max_weekly_increase) + 0.5, (i, v, last_build)
        last_build = v
    peak = max(vols)
    assert all(v < peak for v in vols[cfg.peak_week :])  # taper
    assert vols[-2] < vols[-3]
    assert peak <= cfg.peak_weekly_km


@given(start=st.floats(15, 40))
def test_long_runs_bounded(start: float) -> None:
    cfg = DEFAULT_TRAINING
    vols = marathon_volumes(start, cfg)
    longs = long_runs(vols, cfg.base_long_km[-1], cfg)
    for v, lr in zip(vols, longs, strict=True):
        assert lr <= cfg.long_cap_km
        assert lr <= max(cfg.base_long_km[-1], v * 0.5) + 0.5
    for i in range(1, len(longs)):
        # tras una descarga se vuelve al nivel previo; nunca más de +2,5 km sobre el máximo
        assert longs[i] - max(longs[:i]) <= cfg.long_step_km + 1e-9


def test_race_day_is_marathon() -> None:
    race = [s for s in _plan().sessions_between(RACE_DATE, RACE_DATE)]
    assert len(race) == 1 and race[0].intensity == "race"


def test_deterministic() -> None:
    assert _plan() == _plan()


def _serialize(plan: TrainingPlan) -> list[dict[str, object]]:
    return [
        {
            "monday": w.monday.isoformat(),
            "phase": w.phase,
            "week": w.week,
            "volume_km": w.volume_km,
            "long_km": w.long_km,
            "sessions": [
                f"{s.day.isoformat()} {s.time} {s.kind.value}/{s.intensity} "
                f"{s.duration_min}' {s.distance_km or ''} | {s.title}"
                for s in w.sessions
            ],
        }
        for w in plan.weeks
    ]


def test_golden_plan() -> None:
    got = _serialize(_plan())
    if os.environ.get("UPDATE_GOLDEN") or not GOLDEN.exists():
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(json.dumps(got, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    assert got == json.loads(GOLDEN.read_text(encoding="utf-8"))
