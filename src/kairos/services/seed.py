"""Carga data/profile.yaml en la BD en el primer arranque (BD vacía)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import yaml
from sqlmodel import Session, select

from kairos.infra.log import get_logger
from kairos.infra.models import ChecklistItem, ChecklistKind, Goal, Horizon, Profile

log = get_logger(__name__)

DEFAULT_CHECKLIST: list[dict[str, Any]] = [
    {"label": "Entreno del plan hecho", "kind": "training"},
    {"label": "Kcal dentro del objetivo", "kind": "kcal"},
    {"label": "Proteína alcanzada", "kind": "protein"},
]


def infer_kind(label: str, kind: str | None) -> ChecklistKind:
    """Tipo explícito del YAML o, si es manual, sueño / alcohol según la etiqueta."""
    k = ChecklistKind(kind or "manual")
    low = label.lower()
    if k == ChecklistKind.manual and any(w in low for w in ("sueño", "sueno", "dormir")):
        return ChecklistKind.sleep
    if k == ChecklistKind.manual and "alcohol" in low:
        return ChecklistKind.alcohol
    return k


def _date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def _jsonable_schedule(schedule: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {k: (v.isoformat() if isinstance(v, date) else v) for k, v in block.items()}
        for block in schedule
    ]


def is_seeded(session: Session) -> bool:
    return session.exec(select(Profile)).first() is not None


def seed_from_yaml(session: Session, path: Path) -> bool:
    """Devuelve True si ha sembrado. No hace nada si ya hay perfil."""
    if is_seeded(session):
        return False
    data: dict[str, Any] = {}
    if path.exists():
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    else:
        log.warning("seed.profile_missing", path=path.name)

    p = data.get("profile", {}) or {}
    session.add(
        Profile(
            name=p.get("name", ""),
            birth_date=_date(p.get("birth_date")),
            sex=p.get("sex", "male"),
            height_cm=float(p.get("height_cm", 178)),
            city=p.get("city", ""),
            occupation=p.get("occupation", ""),
            start_weight_kg=float(p.get("start_weight_kg", 78)),
            target_weight_kg=float(p.get("target_weight_kg", 70)),
            target_date=_date(p.get("target_date")),
            training_stopped_since=_date(p.get("training_stopped_since")),
            notes=(p.get("notes") or "").strip(),
            work_schedule=_jsonable_schedule(p.get("work_schedule", []) or []),
            vision=(p.get("vision") or "").strip(),
            # El profile.yaml es el de la cuenta original: su plan a medida, salvo que diga otro.
            program=p.get("program", "maraton2027"),
            goal_type=p.get("goal_type", "race"),
            level=p.get("level", "regular"),
            race_name=p.get("race_name", "Maratón de primavera"),
            race_date=_date(p.get("race_date", "2027-04-25")),
            race_km=p.get("race_km", 42.195),
        )
    )

    goals = data.get("goals", {}) or {}
    n_goals = 0
    for horizon in Horizon:
        for pos, g in enumerate(goals.get(horizon.value, []) or []):
            session.add(
                Goal(
                    title=g["title"],
                    description=(g.get("description") or "").strip(),
                    horizon=horizon,
                    deadline=_date(g.get("deadline")),
                    metric_name=g.get("metric_name"),
                    metric_unit=g.get("metric_unit"),
                    metric_start=g.get("metric_start"),
                    metric_target=g.get("metric_target"),
                    metric_current=g.get("metric_current", g.get("metric_start")),
                    position=pos,
                )
            )
            n_goals += 1

    checklist = data.get("checklist") or DEFAULT_CHECKLIST
    for pos, item in enumerate(checklist):
        session.add(
            ChecklistItem(
                label=item["label"],
                kind=infer_kind(item["label"], item.get("kind")),
                position=pos,
                active_until=_date(item.get("active_until")),
                weight=item.get("weight"),
            )
        )
    session.commit()
    log.info("seed.done", goals=n_goals, checklist=len(checklist))
    return True
