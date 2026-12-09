"""Validación de los JSON de los agentes con un LLMClient falso (nunca se llama a Claude)."""

from datetime import date
from typing import Any

import pytest
from sqlmodel import Session, select

from kairos.ai.agents import estimate_food
from kairos.ai.client import ClaudeCodeCLIClient, extract_json
from kairos.ai.runner import AgentFailed, run_agent
from kairos.ai.schemas import FoodEstimate, ReviewText, StrategyOut
from kairos.infra.models import AgentRun, Meal
from tests.fakes import FakeLLMClient, food_ok


def runs(session: Session) -> list[AgentRun]:
    return list(session.exec(select(AgentRun)))


def test_valid_json_first_try(session: Session, fake_llm: FakeLLMClient) -> None:
    fake_llm.queue = [food_ok(600, 40)]
    meal = Meal(day=date(2026, 12, 3), text="bocata de pollo")
    est = estimate_food(fake_llm, session, meal.text, timeout_s=10)
    assert (est.kcal, est.protein_g) == (600, 40)
    [run] = runs(session)
    assert run.ok and run.attempts == 1 and run.agent == "FoodEstimator"
    assert run.output and run.output["kcal"] == 600
    assert "bocata de pollo" in fake_llm.calls[0]["prompt"]
    assert fake_llm.calls[0]["schema"]["title"] == "FoodEstimate"


def test_invalid_json_is_retried_once_with_the_error(
    session: Session, fake_llm: FakeLLMClient
) -> None:
    bad = food_ok() | {"kcal": 9999}  # el total no cuadra con la suma de items
    fake_llm.queue = [bad, food_ok()]
    est = estimate_food(fake_llm, session, "x", timeout_s=10)
    assert est.kcal == 550
    [run] = runs(session)
    assert run.ok and run.attempts == 2
    assert "no era válida" in fake_llm.calls[1]["prompt"]


def test_gives_up_after_two_invalid_answers(session: Session, fake_llm: FakeLLMClient) -> None:
    fake_llm.queue = [{"foo": 1}, None]
    with pytest.raises(AgentFailed):
        estimate_food(fake_llm, session, "x", timeout_s=10)
    [run] = runs(session)
    assert not run.ok and run.attempts == 2 and run.error


def test_unavailable_is_not_retried(session: Session) -> None:
    fake = FakeLLMClient(available=False)
    with pytest.raises(AgentFailed) as exc:
        estimate_food(fake, session, "x", timeout_s=10)
    assert exc.value.unavailable
    assert len(fake.calls) == 1
    assert runs(session)[0].ok is False


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (ReviewText, {"lines": ["a", "b", "c", "d"]}),
        (
            StrategyOut,
            {
                "summary": "s",
                "career": [],
                "goals_review": [{"goal": "g", "status": "on_track", "comment": "c"}],
                "next_steps": ["x"],
            },
        ),
    ],
)
def test_agent_schemas_accept_valid_payloads(
    session: Session, fake_llm: FakeLLMClient, model: Any, payload: dict[str, Any]
) -> None:
    fake_llm.queue = [payload]
    out = run_agent(
        name="T",
        client=fake_llm,
        session=session,
        system="s",
        prompt="p",
        output=model,
        input_summary="t",
        timeout_s=5,
    )
    assert isinstance(out, model)


@pytest.mark.parametrize(
    "payload", [{"lines": ["a", "b", "c"]}, {"lines": ["x"] * 9}, {"lines": ["a", "b", "c", ""]}]
)
def test_writer_requires_4_to_8_nonempty_lines(
    session: Session, fake_llm: FakeLLMClient, payload: dict[str, Any]
) -> None:
    fake_llm.queue = [payload, payload]
    with pytest.raises(AgentFailed):
        run_agent(
            name="T",
            client=fake_llm,
            session=session,
            system="s",
            prompt="p",
            output=ReviewText,
            input_summary="t",
            timeout_s=5,
        )


def test_food_schema_rejects_mismatched_totals() -> None:
    with pytest.raises(ValueError, match="no cuadra"):
        FoodEstimate.model_validate(food_ok() | {"protein_g": 90})


def test_extract_json_handles_fences() -> None:
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json("bla") is None


def test_cli_client_strips_api_key_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "tok")
    env = ClaudeCodeCLIClient._env()
    assert "ANTHROPIC_API_KEY" not in env and "CLAUDE_CODE_OAUTH_TOKEN" not in env
