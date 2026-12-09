from datetime import date, timedelta

import pytest

from kairos.engine.weight import moving_average, weekly_rate
from kairos.engine.workouts import parse_workout
from kairos.infra.models import SessionKind as K

D0 = date(2026, 11, 1)


def test_moving_average_uses_last_7_calendar_days() -> None:
    entries = [(D0 + timedelta(days=i), 80.0 - i * 0.1) for i in range(10)]
    pts = moving_average(entries)
    assert pts[0].avg7 == 80.0
    assert pts[6].avg7 == pytest.approx(sum(80 - i * 0.1 for i in range(7)) / 7, abs=0.01)
    assert pts[9].avg7 == pytest.approx(sum(80 - i * 0.1 for i in range(3, 10)) / 7, abs=0.01)


def test_moving_average_tolerates_gaps() -> None:
    pts = moving_average([(D0, 80.0), (D0 + timedelta(days=10), 78.0)])
    assert pts[1].avg7 == 78.0


def test_weekly_rate() -> None:
    entries = [(D0 + timedelta(days=i), 80.0 - i * (0.5 / 7)) for i in range(21)]
    rate = weekly_rate(moving_average(entries))
    assert rate == pytest.approx(0.5, abs=0.05)
    assert weekly_rate(moving_average(entries[:3])) is None


@pytest.mark.parametrize(
    ("text", "kind", "minutes", "km"),
    [
        ("6 km suaves", K.run, None, 6.0),
        ("pecho, tríceps, hombro", K.strength, None, None),
        ("fuerza pierna 45 min", K.strength, 45, None),
        ("tirada larga 14km", K.long_run, None, 14.0),
        ("rodaje 30'", K.run, 30, None),
        ("movilidad y sauna", K.mobility, None, None),
        ("bici 1h", K.other, 60, None),
        ("12,5 km", K.long_run, None, 12.5),
    ],
)
def test_parse_workout(text: str, kind: K, minutes: int | None, km: float | None) -> None:
    p = parse_workout(text)
    assert (p.kind, p.duration_min, p.distance_km) == (kind, minutes, km)


def test_parse_mma_workouts() -> None:
    from kairos.domain.enums import SessionKind
    from kairos.engine.workouts import parse_workout

    for text in ("MMA 60'", "clase de BJJ", "grappling 1h", "Muay thai técnica", "Kickboxing"):
        assert parse_workout(text).kind == SessionKind.mma, text
    assert parse_workout("Rodaje 8 km").kind == SessionKind.run
