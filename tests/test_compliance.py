from datetime import date, timedelta

from kairos.engine.compliance import (
    DayCompliance,
    DayFacts,
    ItemDef,
    ItemStatus,
    auto_status,
    day_compliance,
    item_streak,
    streak,
)
from kairos.infra.models import ChecklistKind as K

D = date(2026, 12, 3)
ITEMS = [
    ItemDef(1, "Entreno", K.training),
    ItemDef(2, "Kcal", K.kcal),
    ItemDef(3, "Proteína", K.protein),
    ItemDef(4, "Creatina", K.manual),
    ItemDef(5, "Cert", K.manual, active_until=date(2026, 12, 18)),
]


def facts(**kw: object) -> DayFacts:
    base: dict[str, object] = {"day": D, "kcal_target": 2300, "protein_target_g": 150}
    base.update(kw)
    return DayFacts(**base)  # type: ignore[arg-type]


def test_training_rest_day_counts_as_done() -> None:
    assert auto_status(K.training, facts(planned_sessions=0), is_past=False) is True


def test_training_pending_today_failed_past() -> None:
    f = facts(planned_sessions=1)
    assert auto_status(K.training, f, is_past=False) is None
    assert auto_status(K.training, f, is_past=True) is False
    assert auto_status(K.training, facts(planned_sessions=1, workouts_logged=1), False) is True


def test_kcal_rules() -> None:
    assert auto_status(K.kcal, facts(), False) is None  # sin comidas
    assert auto_status(K.kcal, facts(meals_estimated=2, kcal=2250), False) is True
    assert auto_status(K.kcal, facts(meals_estimated=3, kcal=2500), False) is False  # pasado
    # A media jornada y por debajo: pendiente, no fallado. Al cerrar el día: fallado (extremo).
    assert auto_status(K.kcal, facts(meals_estimated=1, kcal=900), False) is None
    assert auto_status(K.kcal, facts(meals_estimated=1, kcal=900), True) is False


def test_protein_rules() -> None:
    assert auto_status(K.protein, facts(meals_estimated=2, protein_g=140), False) is True
    assert auto_status(K.protein, facts(meals_estimated=2, protein_g=100), False) is None
    assert auto_status(K.protein, facts(meals_estimated=2, protein_g=100), True) is False


def test_manual_overrides_auto_and_active_until() -> None:
    dc = day_compliance(D, ITEMS, {1: False, 4: True}, facts(planned_sessions=0), today=D)
    by = {i.item_id: i for i in dc.items}
    assert by[1].done is False and by[1].source == "manual"  # manual manda sobre auto
    assert by[4].done is True
    assert by[5].done is None
    later = day_compliance(date(2026, 12, 19), ITEMS, {}, facts(day=date(2026, 12, 19)), D)
    assert 5 not in {i.item_id for i in later.items}  # la cert ya no aplica


def test_ratio_and_done_day() -> None:
    dc = day_compliance(D, ITEMS[:4], {1: True, 2: True, 3: True, 4: True}, facts(), D)
    assert dc.ratio == 1 and dc.is_done_day
    dc = day_compliance(D, ITEMS[:4], {1: True}, facts(), D)
    assert dc.ratio == 0.25 and not dc.is_done_day
    assert [i.label for i in dc.pending] == ["Kcal", "Proteína", "Creatina"]


def _dc(d: date, done: bool) -> DayCompliance:
    return DayCompliance(d, [ItemStatus(1, "x", K.manual, done, "manual")])


def test_streak_counts_until_yesterday_if_today_not_done() -> None:
    days = {D - timedelta(days=i): _dc(D - timedelta(days=i), True) for i in range(1, 5)}
    days[D] = _dc(D, False)
    days[D - timedelta(days=5)] = _dc(D - timedelta(days=5), False)
    assert streak(days, D) == 4
    days[D] = _dc(D, True)
    assert streak(days, D) == 5
    assert item_streak(days, 1, D) == 5


def test_streak_zero_without_data() -> None:
    assert streak({}, D) == 0
