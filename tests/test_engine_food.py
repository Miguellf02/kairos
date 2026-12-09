"""Emparejado de comida contra la BD local (sin IO: la semilla se lee del CSV)."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kairos.engine.food import FoodRef, MealParse, build_index, cache_key, normalize, parse
from kairos.services.foods import seed_rows


def _refs() -> list[FoodRef]:
    return [
        FoodRef(
            id=i,
            name=r["name"],
            aliases=tuple(a for a in r["aliases"].split(";") if a),
            portion=r["portion"],
            portion_g=float(r["portion_g"]) if r["portion_g"] else None,
            kcal=float(r["kcal"]),
            protein_g=float(r["protein_g"]),
            category=r["category"],
            source=r["source"],
        )
        for i, r in enumerate(seed_rows(), start=1)
    ]


INDEX = build_index(_refs())


def p(text: str) -> MealParse:
    return parse(text, INDEX)


def names(mp: MealParse) -> list[tuple[str, float]]:
    return [(i.food.name, i.factor) for i in mp.items]


def test_seed_has_enough_foods_and_no_duplicate_aliases() -> None:
    refs = _refs()
    assert len(refs) >= 150
    seen: dict[tuple[str, ...], str] = {}
    for a in INDEX:
        assert seen.setdefault(a.toks, a.food.name) == a.food.name, a.toks
    for r in refs:
        assert r.kcal >= 0 and r.protein_g >= 0
        assert r.protein_g * 4 <= r.kcal + 5, (
            r.name
        )  # la proteína no puede dar más kcal que el total


def test_normalize() -> None:
    assert normalize("Café con LECHE, 200g de Pollo.") == "cafe con leche , 200 g de pollo"
    assert cache_key("Dos tostadas") == cache_key("dos  tostada")


def test_longest_alias_wins() -> None:
    assert names(p("café con leche")) == [("Café con leche", 1)]
    assert names(p("un café y un vaso de leche")) == [
        ("Café solo", 1),
        ("Leche semidesnatada", 1),
    ]


def test_quantities() -> None:
    assert names(p("media barra de pan")) == [("Barra de pan", 0.5)]
    assert names(p("2 tostadas con tomate y aceite")) == [("Tostada con tomate y aceite", 2)]
    assert names(p("200 g de pollo")) == [("Pechuga de pollo a la plancha", 1.33)]
    assert names(p("un par de huevos fritos")) == [("Huevo frito", 2)]
    assert names(p("2 cucharadas de aceite")) == [("Aceite de oliva", 2)]
    assert names(p("1,5 platos de lentejas")) == [("Lentejas con chorizo", 1.5)]


def test_sin_negates() -> None:
    assert names(p("café sin azúcar")) == [("Café solo", 1)]


def test_typo_goes_to_fuzzy_and_unknown_to_unmatched() -> None:
    mp = p("una ensaimadda y un plato de quinoa con tofu")
    assert mp.items[0].food.name == "Ensaimada" and mp.items[0].fuzzy
    assert mp.unmatched == ["quinoa"] or "quinoa" in " ".join(mp.unmatched)
    assert not mp.complete


def test_user_example_from_v1() -> None:
    text = (
        "hoy he comido una pierna de cordero completa, media barra de pan, 2 pitas, "
        "1 ensañada con 2 cucharadas de aceite y unas galletas"
    )
    mp = p(text)
    assert mp.complete, mp.unmatched
    assert names(mp) == [
        ("Pierna de cordero asada", 1),
        ("Barra de pan", 0.5),
        ("Pan de pita", 2),
        ("Ensaimada", 1),
        ("Aceite de oliva", 2),
        ("Galletas María", 1),
    ]


def test_personal_food_beats_common_on_same_text() -> None:
    mine = FoodRef(999, "mi bocata", ("bocadillo de pollo",), "x", None, 700, 40, "p", "personal")
    mp = parse("bocadillo de pollo", build_index([*_refs(), mine]))
    assert mp.items[0].food.id == 999 and mp.confidence == 0.95


@pytest.mark.parametrize(
    ("text", "lo", "hi"),
    [
        ("un pincho de tortilla de patatas", 200, 380),
        ("plato de lentejas con chorizo", 450, 800),
        ("bocadillo de calamares", 450, 800),
        ("una caña y una ración de patatas bravas", 550, 950),
        ("2 tostadas con tomate y aceite y un café con leche", 300, 600),
        ("6 croquetas de jamón", 350, 650),
        ("una pizza margarita mediana entera", 700, 1150),
        ("yogur griego natural con un puñado de nueces", 200, 400),
        ("cocido madrileño completo (sopa, garbanzos y carnes)", 800, 1500),
        (
            "menú del día: macarrones con tomate, filete de ternera con patatas fritas y flan",
            1100,
            1800,
        ),
    ],
)
def test_reference_meals_land_in_range(text: str, lo: int, hi: int) -> None:
    mp = p(text)
    assert mp.complete, mp.unmatched
    assert lo <= mp.kcal <= hi, (names(mp), mp.kcal)


@given(st.text(max_size=200))
def test_parse_never_crashes_and_totals_add_up(text: str) -> None:
    mp = p(text)
    assert mp.kcal == sum(i.kcal for i in mp.items)
    assert 0 <= mp.confidence <= 1


def test_count_in_same_unit_as_portion_is_not_multiplied() -> None:
    assert names(p("8 piezas de sushi")) == [("Sushi", 1)]
    assert names(p("16 piezas de sushi")) == [("Sushi", 2)]
    assert names(p("12 nuggets")) == [("Nuggets de pollo", 2)]
    assert names(p("dos huevos revueltos")) == [("Huevos revueltos", 1)]
    assert names(p("2 tortillas francesas")) == [("Tortilla francesa", 2)]
    assert names(p("unas galletas")) == [("Galletas María", 1)]
    assert names(p("10 galletas")) == [("Galletas María", 2)]


def test_no_double_count_in_burger_menu() -> None:
    assert names(p("una hamburguesa con patatas fritas y una cerveza")) == [
        ("Menú de hamburguesa", 1),
        ("Caña de cerveza", 1),
    ]


def test_grams_without_reference_weight_count_as_one_portion() -> None:
    from kairos.engine.food import FoodRef, _factor, _Qty

    food = FoodRef(1, "guiso de mi madre", (), "1 plato", None, 500, 30, "plato", "personal")
    assert _factor(_Qty(200, 0, grams=True), food, ()) == 1.0
    with_grams = FoodRef(2, "arroz", (), "1 plato", 250, 350, 7, "plato", "bedca")
    assert _factor(_Qty(500, 0, grams=True), with_grams, ()) == 2.0
