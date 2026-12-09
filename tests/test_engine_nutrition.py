"""Motor: energía, peso y nutrición. Unitarios + propiedades (Hypothesis) de los guardrails."""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from datetime import date, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from kairos.engine.energy import (
    KCAL_PER_KG_TISSUE,
    BodyStats,
    adaptive_tdee,
    base_expenditure,
    bmr,
    session_kcal,
)
from kairos.engine.nutrition import DEFAULT_CONFIG as CFG
from kairos.engine.nutrition import day_nutrition, is_quality, kcal_floor, reference_weight
from kairos.engine.weight import ema, project, weekly_rates
from kairos.infra.models import SessionKind as K

D0 = date(2026, 12, 1)


@dataclass(frozen=True)
class Sess:
    kind: K
    title: str
    duration_min: int
    distance_km: float | None = None


EASY = Sess(K.run, "Rodaje suave 40'", 40, 6.0)
QUALITY = Sess(K.run, "Series 6x800 m, rec 2' trote", 50, 9.0)
LONG = Sess(K.long_run, "Tirada larga 18 km", 120, 18.0)
STRENGTH = Sess(K.strength, "Legs: pierna + core", 45)

# ----------------------------------------------------------------------------- energía


def test_bmr_mifflin_reference_values() -> None:
    assert bmr(BodyStats(80, 180, 30, "male")) == pytest.approx(1780)
    assert bmr(BodyStats(60, 165, 30, "female")) == pytest.approx(1320.25)


def test_session_kcal() -> None:
    assert session_kcal(K.run, 40, 6.0, 78) == pytest.approx(468)  # 1 kcal/kg/km
    assert session_kcal(K.run, 42, None, 78) == pytest.approx(468)  # 42' a 7:00/km = 6 km
    assert session_kcal(K.strength, 60, None, 80) == pytest.approx(320)  # (5-1) MET × 80 × 1 h


def _synthetic(
    days: int, true_tdee: float, intake: float, start_kg: float = 80.0
) -> tuple[dict[date, float], dict[date, float]]:
    kg_per_day = (intake - true_tdee) / KCAL_PER_KG_TISSUE
    intake_by_day = {D0 + timedelta(days=i): intake for i in range(days)}
    trend = {D0 + timedelta(days=i): start_kg + kg_per_day * i for i in range(days)}
    return intake_by_day, trend


def test_adaptive_tdee_needs_14_days() -> None:
    intake, trend = _synthetic(13, true_tdee=2600, intake=2100)
    theo = dict.fromkeys(intake, 2400.0)
    r = adaptive_tdee(intake, trend, theo)
    assert r.observed is None and r.correction == 0 and r.confidence == 0


def test_adaptive_tdee_learns_real_expenditure() -> None:
    intake, trend = _synthetic(42, true_tdee=2600, intake=2100)
    theo = dict.fromkeys(intake, 2400.0)
    r = adaptive_tdee(intake, trend, theo)
    assert r.observed == pytest.approx(2600, abs=5)
    assert r.confidence == pytest.approx(0.8)
    assert r.correction == pytest.approx(160, abs=5)  # 0,8 × (2600 − 2400)


def test_adaptive_correction_is_capped() -> None:
    intake, trend = _synthetic(60, true_tdee=4000, intake=2000)
    theo = dict.fromkeys(intake, 2000.0)
    assert adaptive_tdee(intake, trend, theo).correction <= 0.20 * 2000


# ----------------------------------------------------------------------------- peso


def test_ema_constant_and_gaps() -> None:
    t = ema([(D0, 80.0), (D0 + timedelta(days=3), 80.0)])
    assert set(t.values()) == {80.0} and len(t) == 4
    step = ema([(D0, 80.0), (D0 + timedelta(days=1), 70.0)], alpha=0.1)
    assert step[D0 + timedelta(days=1)] == pytest.approx(79.0)
    gap = ema([(D0, 80.0), (D0 + timedelta(days=2), 70.0)], alpha=0.1)
    assert gap[D0 + timedelta(days=2)] == pytest.approx(80 - 10 * (1 - 0.9**2))


@given(st.lists(st.floats(50, 120), min_size=1, max_size=40))
def test_ema_stays_within_observed_range(values: list[float]) -> None:
    t = ema([(D0 + timedelta(days=i), v) for i, v in enumerate(values)])
    assert min(values) - 1e-3 <= min(t.values()) and max(t.values()) <= max(values) + 1e-3


def test_weekly_rates_and_projection() -> None:
    entries = [(D0 + timedelta(days=i), 80 - 0.07 * i) for i in range(28)]  # 0,49 kg/semana
    trend = {d: kg for d, kg in entries}
    end = D0 + timedelta(days=27)
    assert weekly_rates(trend, end) == [pytest.approx(0.49), pytest.approx(0.49)]
    p = project(entries, end + timedelta(days=70), target_kg=70)
    assert p is not None
    assert p.rate_kg_week == pytest.approx(0.49)
    assert p.kg == pytest.approx(80 - 0.07 * 97, abs=0.1)
    assert p.low <= p.kg <= p.high
    assert p.reach_target_on == D0 + timedelta(days=143)  # 10 kg / 0,07


def test_projection_band_grows_with_horizon() -> None:
    entries = [
        (D0 + timedelta(days=i), 80 - 0.07 * i + (0.3 if i % 2 else -0.3)) for i in range(28)
    ]
    end = D0 + timedelta(days=27)
    near = project(entries, end + timedelta(days=7))
    far = project(entries, end + timedelta(days=90))
    assert near and far and (far.high - far.low) > (near.high - near.low)


# ----------------------------------------------------------------------------- nutrición


def test_quality_detection() -> None:
    assert is_quality(QUALITY) and not is_quality(EASY) and not is_quality(LONG)
    assert is_quality(Sess(K.run, "Tempo 25' continuo a ritmo umbral", 45))


def test_why_lines_are_templates() -> None:
    stats = BodyStats(90, 180, 30)
    assert day_nutrition(stats, [LONG]).why == "Hoy hay tirada larga: déficit reducido a 150 kcal."
    assert "calidad" in day_nutrition(stats, [QUALITY]).why
    two = day_nutrition(stats, [], recent_loss_rates=[0.9, 0.8])
    assert "subo kcal" in two.why and "too_fast_2w" in two.flags


def test_no_intake_input_means_no_compensation() -> None:
    params = set(inspect.signature(day_nutrition).parameters)
    assert not any("intake" in p or "eaten" in p or "consumed" in p for p in params)


stats_st = st.builds(
    BodyStats,
    weight_kg=st.floats(45, 150),
    height_cm=st.floats(150, 205),
    age=st.integers(18, 70),
    sex=st.sampled_from(["male", "female"]),
)
sessions_st = st.lists(st.sampled_from([EASY, QUALITY, LONG, STRENGTH]), max_size=3)
rates_st = st.lists(st.one_of(st.none(), st.floats(-1.5, 2.0)), max_size=3)
correction_st = st.floats(-500, 500)


@settings(max_examples=400, deadline=None)
@given(stats_st, sessions_st, rates_st, correction_st)
def test_guardrails_always_hold(
    stats: BodyStats, sessions: list[Sess], rates: list[float | None], correction: float
) -> None:
    n = day_nutrition(stats, sessions, tdee_correction=correction, recent_loss_rates=rates)
    tdee = (
        base_expenditure(stats)
        + sum(
            session_kcal(s.kind, s.duration_min, s.distance_km, stats.weight_kg) for s in sessions
        )
        + correction
    )
    # Suelo: nunca por debajo de TMB × 1,1 ni del suelo absoluto
    assert n.kcal_target >= bmr(stats) * 1.1
    assert n.kcal_target >= (1500 if stats.sex == "male" else 1200)
    assert n.kcal_target >= kcal_floor(stats)
    # Ritmo máximo: déficit planificado ≤ 600 kcal/día (< 0,75 kg/semana)
    assert tdee - n.kcal_target <= CFG.deficit_cap + 1e-6
    assert (tdee - n.kcal_target) * 7 / KCAL_PER_KG_TISSUE < CFG.max_loss_kg_week
    # Días duros: déficit reducido
    if any(s.kind == K.long_run for s in sessions):
        assert tdee - n.kcal_target <= CFG.long_run_deficit_cap + 1e-6
    if any(is_quality(s) for s in sessions):
        assert tdee - n.kcal_target <= CFG.quality_deficit_cap + 1e-6
    # Dos semanas demasiado rápido → déficit mínimo
    if len(rates) >= 2 and all(r is not None and r > 0.75 for r in rates[:2]):
        assert tdee - n.kcal_target <= CFG.too_fast_2w_deficit + 1e-6
    # Macros coherentes
    ref = reference_weight(stats)
    assert ref <= stats.weight_kg
    assert ref * 1.8 - 1e-6 <= n.protein_g <= ref * 2.0
    assert n.fat_min_g >= ref * 0.8
    assert 4 * n.protein_g + 9 * n.fat_min_g + 4 * n.carbs_g <= n.kcal_target + 4
    assert n.why and len(n.why) <= 120


@settings(max_examples=200, deadline=None)
@given(stats_st, sessions_st, st.sampled_from([EASY, QUALITY, LONG, STRENGTH]))
def test_more_training_never_means_less_food(
    stats: BodyStats, sessions: list[Sess], extra: Sess
) -> None:
    before = day_nutrition(stats, sessions).kcal_target
    after = day_nutrition(stats, [*sessions, extra]).kcal_target
    assert after >= before
