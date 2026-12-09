"""Ejecución común de agentes: llamada al LLM, validación Pydantic, 1 reintento y agent_runs."""

from __future__ import annotations

import time
from threading import BoundedSemaphore
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlmodel import Session

from kairos.ai.client import LLMClient, LLMError, LLMUnavailable
from kairos.infra.log import get_logger
from kairos.infra.models import AgentRun, utcnow

log = get_logger(__name__)

MAX_ATTEMPTS = 2  # 1 intento + 1 reintento si el JSON no valida
_concurrency = BoundedSemaphore(2)  # como mucho 2 `claude -p` a la vez


class AgentFailed(Exception):
    def __init__(self, agent: str, message: str, unavailable: bool = False) -> None:
        super().__init__(f"{agent}: {message}")
        self.agent = agent
        self.unavailable = unavailable


def _schema_for(model: type[BaseModel]) -> dict[str, Any]:
    return model.model_json_schema()


def run_agent[T: BaseModel](
    *,
    name: str,
    client: LLMClient,
    session: Session,
    system: str,
    prompt: str,
    output: type[T],
    input_summary: str,
    timeout_s: int,
) -> T:
    """Ejecuta un agente y devuelve su salida validada. Registra SIEMPRE un AgentRun."""
    run = AgentRun(agent=name, started_at=utcnow(), input_summary=input_summary[:500])
    t0 = time.monotonic()
    current_prompt = prompt
    last_error = ""
    unavailable = False
    try:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            run.attempts = attempt
            try:
                with _concurrency:
                    resp = client.complete_json(
                        system=system,
                        prompt=current_prompt,
                        schema=_schema_for(output),
                        timeout_s=timeout_s,
                    )
            except LLMUnavailable as exc:
                last_error, unavailable = str(exc), True
                break
            except LLMError as exc:  # timeout o error del modelo: no se reintenta
                last_error = str(exc)
                break
            cost = resp.meta.get("total_cost_usd")
            if isinstance(cost, int | float):
                run.cost_usd = (run.cost_usd or 0.0) + float(cost)
            if resp.data is None:
                last_error = "la respuesta no contiene JSON"
            else:
                try:
                    result = output.model_validate(resp.data)
                except ValidationError as exc:
                    last_error = f"JSON no válido: {exc.error_count()} errores: " + "; ".join(
                        f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:6]
                    )
                    run.output = resp.data
                else:
                    run.ok = True
                    run.output = result.model_dump(mode="json")
                    run.error = None
                    return result
            log.warning("agent.invalid_output", agent=name, attempt=attempt)
            current_prompt = (
                f"{prompt}\n\nATENCIÓN: tu respuesta anterior no era válida ({last_error}). "
                "Corrige exactamente eso y responde SOLO con el JSON conforme al esquema."
            )
        run.error = last_error
        raise AgentFailed(name, last_error, unavailable=unavailable)
    finally:
        run.duration_ms = int((time.monotonic() - t0) * 1000)
        session.add(run)
        session.commit()
        log.info("agent.run", agent=name, ok=run.ok, attempts=run.attempts, ms=run.duration_ms)
