"""Reglas de desviación y puntuación ponderada del día (motor puro)."""

from __future__ import annotations

from datetime import date, timedelta

from hypothesis import given
from hypothesis import strategies as st

from kairos.domain.enums import ChecklistKind
from kairos.engine.compliance import DayFacts, ItemDef, day_compliance
from kairos.engine.deviations import DayInputs, DeviationInputs, evaluate

TODAY = date(2026, 12, 20)


def days(n: int = 7, **kw: object) -> list[DayInputs]:
    return [DayInputs(day=TODAY - timedelta(days=i), **kw) for i in range(n, 0, -1)]  # type: ignore[arg-type]


def rules(inp: DeviationInputs) -> set[str]:
    return {d.rule for d in evaluate(inp)}


def test_no_data_no_deviations() -> None:
    assert evaluate(DeviationInputs(TODAY, [])) == []


def test_protein_low_needs_three_of_seven() -> None:
    def day(ago: int, protein: float) -> DayInputs:
        return DayInputs(
            TODAY - timedelta(days=ago), meals_logged=True, protein_g=protein, protein_target_g=150
        )

    two_low = [day(1, 100), day(2, 100), day(3, 150), day(4, 150)]
    assert "protein_low" not in rules(DeviationInputs(TODAY, two_low))
    three_low = [day(1, 100), day(3, 120), day(5, 134), day(6, 150)]
    dev = evaluate(DeviationInputs(TODAY, three_low))
    assert dev[0].rule == "protein_low" and dev[0].count == 3
    assert "3 de los últimos 7" in dev[0].message
    assert "protein_low" not in rules(DeviationInputs(TODAY, [day(1, 135)] * 3))  # 135 ≥ 90 %


def test_days_without_meals_do_not_count_as_low_protein() -> None:
    assert evaluate(DeviationInputs(TODAY, days(7, protein_target_g=150))) == []


def test_loss_rate_two_weeks() -> None:
    assert rules(DeviationInputs(TODAY, [], [0.9, 0.8])) == {"loss_rate"}
    assert rules(DeviationInputs(TODAY, [], [0.9, 0.5])) == set()
    assert rules(DeviationInputs(TODAY, [], [0.1, -0.2])) == {"loss_rate"}
    assert rules(DeviationInputs(TODAY, [], [0.9, None])) == set()


def test_runs_missed_and_sleep_and_alcohol() -> None:
    d = [
        DayInputs(TODAY - timedelta(days=1), runs_planned=1, runs_missed=1, slept_enough=False),
        DayInputs(TODAY - timedelta(days=3), runs_planned=1, runs_missed=1, slept_enough=False),
        DayInputs(TODAY - timedelta(days=4), slept_enough=False, alcohol=True),
        DayInputs(TODAY - timedelta(days=5), alcohol=True, no_alcohol_period=True),
        DayInputs(TODAY - timedelta(days=9), runs_missed=3),  # fuera de la ventana de 7
    ]
    out = evaluate(DeviationInputs(TODAY, d))
    assert {x.rule for x in out} == {"runs_missed", "sleep_low", "alcohol"}
    assert next(x for x in out if x.rule == "runs_missed").count == 2
    assert next(x for x in out if x.rule == "alcohol").count == 1  # solo cuenta en periodo


def test_sorted_by_severity() -> None:
    d = [DayInputs(TODAY - timedelta(days=1), alcohol=True, no_alcohol_period=True)]
    out = evaluate(DeviationInputs(TODAY, d, [1.0, 1.0]))
    assert [x.severity for x in out] == ["alert", "info"]


# ----------------------------------------------------------------------------- puntuación


ITEMS = [
    ItemDef(1, "Entreno", ChecklistKind.training),
    ItemDef(2, "Kcal", ChecklistKind.kcal),
    ItemDef(3, "Creatina", ChecklistKind.manual),
    ItemDef(4, "Sueño", ChecklistKind.sleep),
]


def test_score_is_weighted() -> None:
    facts = DayFacts(TODAY, planned_sessions=0)  # descanso: entreno cumplido (peso 3)
    dc = day_compliance(TODAY, ITEMS, {3: True}, facts, TODAY)
    # pesos 3 + 2 + 1 + 2 = 8; hechos 3 + 1 = 4 → 50
    assert dc.score == 50 and not dc.is_done_day
    dc = day_compliance(TODAY, ITEMS, {2: True, 3: True, 4: True}, facts, TODAY)
    assert dc.score == 100 and dc.is_done_day


def test_custom_weight_overrides_default() -> None:
    items = [ItemDef(1, "A", ChecklistKind.manual, weight=9), ItemDef(2, "B", ChecklistKind.manual)]
    assert day_compliance(TODAY, items, {1: True}, DayFacts(TODAY), TODAY).score == 90


@given(st.dictionaries(st.sampled_from([1, 2, 3, 4]), st.booleans()))
def test_score_bounds(manual: dict[int, bool]) -> None:
    dc = day_compliance(TODAY, ITEMS, manual, DayFacts(TODAY), TODAY)
    assert 0 <= dc.score <= 100
    assert dc.is_done_day == (dc.score >= 80)
