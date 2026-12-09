"""Emparejado de la comunidad: misma ciudad, umbral de densidad, bloqueos, orden estable."""

from datetime import date

from hypothesis import given
from hypothesis import strategies as st

from kairos.engine import community as eng

MADRID = eng.Goal("Maratón de primavera", date(2027, 4, 25), 42.195)


def card(pid: int, city: str = "Madrid", **kw: object) -> eng.CommunityCard:
    base: dict[str, object] = {
        "alias": f"p{pid}",
        "pace_band": 3,
        "slots": frozenset({"weekend_morning"}),
        "disciplines": frozenset({"carrera"}),
        "goal": MADRID,
    }
    base.update(kw)
    return eng.CommunityCard(profile_id=pid, city=city, **base)  # type: ignore[arg-type]


def crowd(n: int, city: str = "Madrid", start: int = 100) -> list[eng.CommunityCard]:
    return [card(start + i, city) for i in range(n)]


def test_pace_bands() -> None:
    assert eng.pace_band_label(eng.pace_band(260)) == "<4:30"
    assert eng.pace_band_label(eng.pace_band(300)) == "5:00-5:30"
    assert eng.pace_band_label(eng.pace_band(395)) == "6:30-7:00"
    assert eng.pace_band_label(eng.pace_band(900)) == ">7:00"


def test_below_threshold_shows_no_people() -> None:
    me = card(1)
    r = eng.find_matches(me, crowd(5))
    assert r.visible_in_city == 6
    assert not r.enough
    assert r.matches == ()


def test_same_race_ranks_first_with_reasons() -> None:
    me = card(1)
    other_race = card(
        2, goal=eng.Goal("Maratón de Valencia", date(2026, 12, 6), 42.195), pace_band=3
    )
    r = eng.find_matches(me, [other_race, *crowd(12)])
    assert r.enough
    assert len(r.matches) == eng.MAX_MATCHES
    top = r.matches[0]
    assert "preparáis la misma carrera (Maratón de primavera)" in top.reasons
    assert "los dos podéis el fin de semana por la mañana" in top.reasons


def test_other_cities_and_blocks_never_match() -> None:
    me = card(1, blocked=frozenset({100}))
    people = [*crowd(12), card(500, city="Barcelona"), card(501, blocked=frozenset({1}))]
    ids = {m.card.profile_id for m in eng.find_matches(me, people, limit=50).matches}
    assert 100 not in ids  # bloqueado por mí
    assert 501 not in ids  # me ha bloqueado
    assert 500 not in ids  # otra ciudad
    assert 1 not in ids  # yo


def test_nothing_in_common_is_not_a_match() -> None:
    me = card(1, goal=None, disciplines=frozenset({"carrera"}))
    other = card(2, goal=None, disciplines=frozenset({"natación"}))
    assert eng.score(me, other) is None


def test_contact_filter() -> None:
    for text in (
        "escríbeme a ana@mail.com",
        "mi móvil 612 345 678",
        "www.strava.com/x",
        "sígueme @corre_ana",
    ):
        assert eng.contains_contact(text), text
    for text in ("quedamos el sábado a las 9 en el Retiro?", "voy a 5:40 el km", "10 km suaves"):
        assert not eng.contains_contact(text), text
    assert not eng.contact_allowed(3, 2)
    assert eng.contact_allowed(3, 3)


cards = st.builds(
    lambda pid, city, band, slots, disc, blocked: card(
        pid,
        city,
        pace_band=band,
        slots=frozenset(slots),
        disciplines=frozenset(disc),
        goal=None,
        blocked=frozenset(blocked),
    ),
    st.integers(2, 60),
    st.sampled_from(["Madrid", "Sevilla"]),
    st.integers(0, 6),
    st.sets(st.sampled_from(eng.SLOTS)),
    st.sets(st.sampled_from(eng.DISCIPLINES), min_size=1),
    st.sets(st.integers(1, 60), max_size=3),
)


@given(
    st.lists(cards, max_size=40, unique_by=lambda c: c.profile_id),
    st.sampled_from(["Madrid", "Sevilla"]),
)
def test_matches_respect_privacy_rules(people: list[eng.CommunityCard], city: str) -> None:
    me = card(1, city, goal=None)
    r = eng.find_matches(me, people, threshold=3)
    assert len(r.matches) <= eng.MAX_MATCHES
    for m in r.matches:
        assert m.card.city == me.city
        assert m.card.profile_id != me.profile_id
        assert me.profile_id not in m.card.blocked
        assert m.card.profile_id not in me.blocked
    # Determinista: el orden no depende del orden de entrada.
    again = eng.find_matches(me, list(reversed(people)), threshold=3)
    assert [m.card.profile_id for m in again.matches] == [m.card.profile_id for m in r.matches]
