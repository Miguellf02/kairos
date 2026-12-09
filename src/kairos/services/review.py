"""Revisión del día (21:30): los datos salen del motor; el LLM, si está, solo los redacta.

1. `day_facts`: JSON con todo lo que cuenta (puntuación, hecho / sin hacer, comida frente al
   objetivo, desviaciones, cambios del plan, 1-3 ajustes, UNA acción y el plan de mañana).
2. `template_lines`: el texto sin IA, a partir de esos datos.
3. `write_lines`: el redactor (LLM) convierte los datos en 4-8 líneas en el tono del usuario. Su
   salida pasa por ai.guard: si mete una cifra que no está en los datos, una palabra prohibida o
   un emoji, se le pide una vez que lo corrija y, si vuelve a fallar, se usa la plantilla.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlmodel import Session

from kairos.ai import agents, guard
from kairos.ai.client import LLMClient
from kairos.ai.runner import AgentFailed
from kairos.domain.enums import SessionStatus
from kairos.engine.calendar import human_date
from kairos.engine.compliance import DayCompliance
from kairos.engine.deviations import Deviation
from kairos.infra.log import get_logger
from kairos.infra.models import PlanChange
from kairos.services import state

log = get_logger(__name__)

KCAL_OVER = 100  # mismo margen que el ítem automático de kcal
KCAL_UNDER = 0.85
PROTEIN_OK = 0.9


def _adjustments(
    comp: DayCompliance,
    intake: dict[str, Any] | None,
    tomorrow: dict[str, Any],
    devs: list[Deviation],
    changes: list[PlanChange],
) -> list[str]:
    """1-3 ajustes concretos, por orden de importancia. Nunca proponen compensar."""
    out: list[str] = []
    if intake and intake["kcal"] > intake["objetivo_kcal"] + KCAL_OVER:
        out.append(
            f"Mañana el objetivo sigue en {tomorrow['kcal']} kcal: no se compensa comiendo menos."
        )
    elif intake and intake["kcal"] < intake["objetivo_kcal"] * KCAL_UNDER:
        out.append("Registra todo lo que comes: hoy faltan datos o te has quedado corto.")
    if intake and intake["proteina_g"] < intake["objetivo_proteina_g"] * PROTEIN_OK:
        out.append("Proteína en cada comida de mañana, empezando por el desayuno.")
    if intake is None:
        out.append("Mañana registra al menos las comidas principales.")
    for c in changes:
        out.append(c.reason)
    has_protein = any(x.startswith("Proteína") for x in out)
    out += [d.message for d in devs if not (d.rule == "protein_low" and has_protein)]
    return list(dict.fromkeys(out))[:3]


def _action(comp: DayCompliance, tomorrow: dict[str, Any]) -> str:
    if comp.pending:
        return "Marca ahora lo que falta en la checklist."
    if tomorrow["sesiones"]:
        first = tomorrow["sesiones"][0]
        return f"Deja preparado esta noche lo de mañana: {first}."
    return "Mañana es descanso: aprovecha para dormir más."


def day_facts(
    session: Session,
    day: date,
    comp: DayCompliance,
    devs: list[Deviation],
    changes: list[PlanChange],
) -> dict[str, Any]:
    tomorrow = day + timedelta(days=1)
    plan = state.day_plans_between(session, day, day).get(day)
    kcal, protein, n_meals, _ = state.intake(session, day)
    intake = (
        {
            "kcal": round(kcal),
            "objetivo_kcal": plan.kcal_target,
            "proteina_g": round(protein),
            "objetivo_proteina_g": plan.protein_target_g,
            "comidas": n_meals,
        }
        if plan and n_meals
        else None
    )
    t_plan = state.day_plans_between(session, tomorrow, tomorrow).get(tomorrow)
    t_sessions = state.sessions_between(session, tomorrow, tomorrow)
    tomorrow_facts: dict[str, Any] = {
        "fecha": human_date(tomorrow),
        "sesiones": [
            f"{s.time} {s.title}" for s in t_sessions if s.status != SessionStatus.skipped
        ],
        "kcal": t_plan.kcal_target if t_plan else None,
        "proteina_g": t_plan.protein_target_g if t_plan else None,
        "foco": t_plan.focus if t_plan else "",
    }
    sessions = state.sessions_between(session, day, day)
    return {
        "fecha": human_date(day),
        "puntuacion": comp.score,
        "puntuacion_sobre": 100,
        "hecho": [i.label for i in comp.items if i.done is True],
        "sin_hacer": [i.label for i in comp.items if i.done is False],
        "sin_marcar": [i.label for i in comp.items if i.done is None],
        "comida": intake,
        "entreno": [{"sesion": f"{s.time} {s.title}", "estado": s.status.value} for s in sessions],
        "desviaciones": [d.message for d in devs],
        "cambios_plan": [c.reason for c in changes],
        "ajustes": _adjustments(comp, intake, tomorrow_facts, devs, changes),
        "accion": _action(comp, tomorrow_facts),
        "manana": tomorrow_facts,
    }


def template_lines(f: dict[str, Any]) -> list[str]:
    lines = [f"{f['fecha']}: puntuación {f['puntuacion']} de 100."]
    if f["hecho"]:
        lines.append("Hecho: " + ", ".join(f["hecho"]) + ".")
    if f["sin_hacer"]:
        lines.append("Sin hacer: " + ", ".join(f["sin_hacer"]) + ".")
    c = f["comida"]
    if c:
        lines.append(
            f"Comida: {c['kcal']} de {c['objetivo_kcal']} kcal y "
            f"{c['proteina_g']} de {c['objetivo_proteina_g']} g de proteína."
        )
    else:
        lines.append("Hoy no hay comidas registradas.")
    lines += f["ajustes"][:2]
    m = f["manana"]
    plan = "; ".join(m["sesiones"]) if m["sesiones"] else "descanso"
    tail = f" Objetivo: {m['kcal']} kcal y {m['proteina_g']} g de proteína." if m["kcal"] else ""
    lines.append(f"Mañana: {plan}.{tail}")
    lines.append(f["accion"])
    return lines[:8]


def write_lines(
    client: LLMClient, session: Session, facts: dict[str, Any], timeout_s: int
) -> tuple[list[str], str, list[str]]:
    """(líneas, autor, problemas). autor = 'ai' o 'template'."""
    feedback = ""
    issues: list[str] = []
    for _ in range(2):
        try:
            out = agents.write_review(client, session, facts, timeout_s, feedback=feedback)
        except AgentFailed as exc:
            log.info("review.writer_unavailable", error=str(exc)[:120])
            return template_lines(facts), "template", issues
        issues = guard.problems(out.lines, facts)
        if not issues:
            return out.lines, "ai", []
        log.warning("review.writer_rejected", issues=issues[:5])
        feedback = "Tu texto anterior no vale: " + "; ".join(issues[:6])
    return template_lines(facts), "template", issues


__all__ = ["day_facts", "template_lines", "write_lines"]
