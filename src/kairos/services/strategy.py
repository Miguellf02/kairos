"""Strategist semanal (domingo): resumen de la semana calculado en código + reflexión del LLM.

Igual que la revisión diaria: el LLM recibe un JSON con los datos agregados y sus textos pasan por
ai.guard. Sin IA (o si falla la validación dos veces) se guarda la versión de plantilla.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlmodel import Session

from kairos.ai import agents, guard
from kairos.ai.client import LLMClient
from kairos.ai.runner import AgentFailed
from kairos.ai.schemas import GoalReview, StrategyOut
from kairos.domain.enums import SessionKind, SessionStatus
from kairos.engine.calendar import human_date, week_start
from kairos.infra.log import get_logger
from kairos.infra.models import StrategyReview
from kairos.services import deviations as deviations_svc
from kairos.services import state

log = get_logger(__name__)
RUN_KINDS = (SessionKind.run, SessionKind.long_run)


def _r1(x: float) -> float:
    return round(x, 1)


def week_facts(session: Session, today: date) -> dict[str, Any]:
    start = today - timedelta(days=6)
    comp = state.compliance_between(session, start, today, today + timedelta(days=1))
    scores = [c.score for c in comp.values() if c.total]
    sessions = state.sessions_between(session, start, today)
    workouts = state.workouts_between(session, start, today)
    km_done = sum(w.distance_km or 0 for w in workouts if w.kind in RUN_KINDS)
    km_plan = sum(s.distance_km or 0 for s in sessions if s.kind in RUN_KINDS)
    trend = state.weight_trend(session)
    in_week = sorted(d for d in trend if start <= d <= today)
    weight = (
        {
            "tendencia_inicio_kg": _r1(trend[in_week[0]]),
            "tendencia_fin_kg": _r1(trend[in_week[-1]]),
            "cambio_kg": _r1(trend[in_week[-1]] - trend[in_week[0]]),
        }
        if len(in_week) >= 2
        else None
    )
    plans = state.day_plans_between(session, start, today)
    logged = []
    for d in comp:
        kcal, protein, n, _ = state.intake(session, d)
        if n and d in plans:
            logged.append((kcal, protein, plans[d].kcal_target, plans[d].protein_target_g))
    food = (
        {
            "dias_registrados": len(logged),
            "kcal_media": round(sum(x[0] for x in logged) / len(logged)),
            "objetivo_kcal_medio": round(sum(x[2] for x in logged) / len(logged)),
            "proteina_media_g": round(sum(x[1] for x in logged) / len(logged)),
            "objetivo_proteina_medio_g": round(sum(x[3] for x in logged) / len(logged)),
        }
        if logged
        else None
    )
    profile = state.get_profile(session)
    goals = state.active_goals(session)
    prog = state.program(session, today)
    phase = prog.phase(today)
    to_race = prog.days_to_race(today)
    return {
        "semana": f"{human_date(start)} - {human_date(today)}",
        "nombre": profile.name,
        "puntuacion_media": round(sum(scores) / len(scores)) if scores else None,
        "dias_cumplidos": sum(1 for c in comp.values() if c.is_done_day),
        "sesiones": {
            "previstas": len(sessions),
            "hechas": sum(1 for s in sessions if s.status == SessionStatus.done),
        },
        "km_corridos": _r1(km_done),
        "km_previstos": _r1(km_plan),
        "peso": weight,
        "comida": food,
        "desviaciones": [d.message for d in deviations_svc.active(session, today + timedelta(1))],
        "carrera": {
            "nombre": prog.race_name,
            "fase": phase.label,
            "semanas_para_la_carrera": to_race // 7 if to_race is not None else None,
        },
        "objetivos": [
            {
                "titulo": g.title,
                "horizonte": g.horizon.value,
                "deadline": g.deadline.isoformat() if g.deadline else None,
                "dias_restantes": (g.deadline - today).days if g.deadline else None,
            }
            for g in goals
        ],
        "vision": (profile.vision or "")[:4000],
    }


def template(f: dict[str, Any]) -> StrategyOut:
    s = f["sesiones"]
    summary = [f"Semana {f['semana']}."]
    if f["puntuacion_media"] is not None:
        summary.append(
            f"Puntuación media {f['puntuacion_media']} y {f['dias_cumplidos']} días cumplidos."
        )
    summary.append(
        f"Sesiones: {s['hechas']} de {s['previstas']}; "
        f"{f['km_corridos']} km corridos de {f['km_previstos']} previstos."
    )
    if f["peso"]:
        p = f["peso"]
        summary.append(
            f"Tendencia de peso: de {p['tendencia_inicio_kg']} a {p['tendencia_fin_kg']} kg."
        )
    steps = f["desviaciones"][:3] or ["Repite la misma estructura la semana que viene."]
    goals = [
        GoalReview(
            goal=g["titulo"][:160],
            status="unknown",
            comment=(
                f"Quedan {g['dias_restantes']} días." if g["dias_restantes"] is not None else ""
            )
            or "Sin fecha: decide el siguiente paso concreto.",
        )
        for g in f["objetivos"][:12]
    ]
    return StrategyOut(
        summary=" ".join(summary)[:800], career=[], goals_review=goals, next_steps=steps
    )


def _texts(out: StrategyOut) -> list[str]:
    return [
        out.summary,
        *out.career,
        *(g.comment for g in out.goals_review),
        *out.next_steps,
        *out.risks,
        *out.questions,
    ]


def run(session: Session, today: date, client: LLMClient | None, timeout_s: int) -> StrategyReview:
    facts = week_facts(session, today)
    out, author, issues = template(facts), "template", []
    feedback = ""
    attempts = 2 if client is not None else 0
    for _ in range(attempts):
        assert client is not None
        try:
            cand = agents.run_strategist(client, session, facts, timeout_s, feedback=feedback)
        except AgentFailed as exc:
            log.info("strategy.ai_unavailable", error=str(exc)[:120])
            break
        issues = guard.problems(_texts(cand), facts)
        if not issues:
            out, author = cand, "ai"
            break
        feedback = "Tu texto anterior no vale: " + "; ".join(issues[:6])
    content = out.model_dump(mode="json") | {"facts": facts, "author": author}
    if issues and author == "template":
        content["rejected"] = issues[:10]
    review = StrategyReview(week_start=week_start(today), content=content)
    session.add(review)
    session.commit()
    session.refresh(review)
    return review


__all__ = ["run", "template", "week_facts"]
