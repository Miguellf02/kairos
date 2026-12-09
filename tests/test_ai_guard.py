"""El LLM no puede introducir cifras, palabras prohibidas ni emojis (ai/guard.py) y todo tiene
fallback de plantilla (services/review.py, services/strategy.py)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from hypothesis import given
from hypothesis import strategies as st
from sqlmodel import Session

from kairos.ai import guard
from kairos.services import ai, review, state
from kairos.services import plan as plan_svc
from tests.fakes import FakeLLMClient

THU = date(2026, 12, 3)


# ----------------------------------------------------------------------------- guard puro


def test_number_forms_are_equivalent() -> None:
    allowed = guard.allowed_numbers({"kcal": 2150, "t": "07:45", "km": 1.5, "d": "2026-12-03"})
    assert guard.invented_numbers("2.150 kcal a las 7:45, 1,5 km, el 3", allowed) == []
    assert guard.invented_numbers("2.200 kcal o un 15 %", allowed) == ["2.200", "15"]


def test_banned_words_and_emojis() -> None:
    assert guard.banned_words("Esto desbloquea tu potencial y eleva tu viaje") == [
        "desbloquea",
        "eleva",
        "viaje",
    ]
    assert guard.banned_words("Hoy toca rodaje suave y pierna") == []
    assert guard.banned_words("Tu Mejor Versión, impulsado por IA") == [
        "impulsado por ia",
        "tu mejor version",
    ]
    assert guard.emojis("Bien hecho ✨ 💪") == ["✨", "💪"]
    assert guard.problems(["Todo en orden."], {}) == []


@given(st.dictionaries(st.text(max_size=8), st.integers(0, 5000), max_size=6))
def test_numbers_from_facts_are_always_allowed(facts: dict[str, int]) -> None:
    text = " ".join(str(v) for v in facts.values())
    assert guard.invented_numbers(text, guard.allowed_numbers(facts)) == []


# ----------------------------------------------------------------------------- redactor


def _facts(session: Session) -> dict[str, Any]:
    plan_svc.ensure_plan(session, date(2026, 11, 30), 14)
    comp = state.compliance_between(session, THU, THU, THU + timedelta(days=1))[THU]
    return review.day_facts(session, THU, comp, [], [])


def test_template_never_invents(session: Session) -> None:
    f = _facts(session)
    lines = review.template_lines(f)
    assert 4 <= len(lines) <= 8
    assert guard.problems(lines, f) == []


def test_writer_valid_text_is_used(session: Session, fake_llm: FakeLLMClient) -> None:
    f = _facts(session)
    good = [
        f"Hoy, puntuación {f['puntuacion']} de 100.",
        "Te queda marcar lo pendiente.",
        f["accion"],
        "Mañana: " + "; ".join(f["manana"]["sesiones"]) + ".",
    ]
    fake_llm.queue = [{"lines": good}]
    lines, author, issues = review.write_lines(fake_llm, session, f, 5)
    assert (lines, author, issues) == (good, "ai", [])


def test_writer_invented_number_gets_one_retry_then_template(
    session: Session, fake_llm: FakeLLMClient
) -> None:
    f = _facts(session)
    bad = {"lines": ["Has comido 3.217 kcal.", "b", "c", "d"]}
    fake_llm.queue = [bad, bad]
    lines, author, issues = review.write_lines(fake_llm, session, f, 5)
    assert author == "template" and lines == review.template_lines(f)
    assert any("3.217" in i for i in issues)
    assert len(fake_llm.calls) == 2 and "CORRIGE ESTO" in fake_llm.calls[1]["prompt"]


def test_writer_fixed_on_retry(session: Session, fake_llm: FakeLLMClient) -> None:
    f = _facts(session)
    ok = {"lines": ["Día tranquilo.", "Sin cambios en el plan.", f["accion"], "A dormir."]}
    fake_llm.queue = [{"lines": ["Esto desbloquea todo", "b", "c", "d"]}, ok]
    lines, author, _ = review.write_lines(fake_llm, session, f, 5)
    assert author == "ai" and lines == ok["lines"]


def test_review_never_shows_numbers_not_in_facts(session: Session, fake_llm: FakeLLMClient) -> None:
    plan_svc.ensure_plan(session, date(2026, 11, 30), 14)
    fake_llm.queue = [{"lines": ["Vas un 12 % mejor.", "b", "c", "d"]}] * 2
    content = ai.run_daily_review(session, THU).content
    shown = [*content["lines"], content["summary"], *content["improvements"], content["action"]]
    assert guard.problems(shown, content["facts"]) == []
    assert content["author"] == "template" and "rejected" in content


def test_review_without_llm_is_complete(session: Session, fake_llm: FakeLLMClient) -> None:
    fake_llm.available = False
    plan_svc.ensure_plan(session, date(2026, 11, 30), 14)
    review_row = ai.run_daily_review(session, THU)
    c = review_row.content
    assert review_row.ai is False and c["author"] == "template"
    assert c["lines"] and c["action"] and c["tomorrow"] and fake_llm.calls == []


# ----------------------------------------------------------------------------- Strategist


def test_strategist_invented_numbers_fall_back(session: Session, fake_llm: FakeLLMClient) -> None:
    out = {
        "summary": "Has mejorado un 37 % esta semana.",
        "career": [],
        "goals_review": [],
        "next_steps": ["Sigue así."],
    }
    fake_llm.queue = [out, out]
    c = ai.run_strategy(session, THU).content
    assert c["author"] == "template" and "37" in " ".join(c["rejected"])
    assert guard.problems([c["summary"], *c["next_steps"]], c["facts"]) == []


def test_strategist_valid_output_is_kept(session: Session, fake_llm: FakeLLMClient) -> None:
    fake_llm.queue = [
        {
            "summary": "Semana de arranque: lo importante es la constancia.",
            "career": ["Publica una nota técnica corta."],
            "goals_review": [],
            "next_steps": ["Reserva el domingo por la tarde para planificar."],
            "questions": ["¿Qué te ha costado más esta semana?"],
        }
    ]
    c = ai.run_strategy(session, THU).content
    assert c["author"] == "ai" and c["career"]


def test_writer_eval_templates_pass_guard() -> None:
    from kairos.ai.evals.writer import load_cases

    for c in load_cases():
        assert guard.problems(review.template_lines(c["facts"]), c["facts"]) == [], c["name"]
