"""Tipos de dominio compartidos por el planificador, los guardrails y los agentes."""

from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from kairos.domain.enums import SessionKind

# easy/quality/long/race = carreras; heavy = fuerza de pierna pesada; light = fuerza ligera, tren
# superior o MMA de técnica. Las "duras" (no dos seguidas) son quality, long y race.
Intensity = Literal["easy", "quality", "long", "race", "heavy", "light"]
HARD: frozenset[str] = frozenset({"quality", "long", "race"})

HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
RUN_KINDS = frozenset({SessionKind.run, SessionKind.long_run})


class SessionPlan(BaseModel):
    day: date
    time: str = Field(description="Hora de inicio HH:MM (Europe/Madrid)")
    kind: SessionKind
    title: str = Field(max_length=120)
    description: str = Field(default="", max_length=500)
    duration_min: int = Field(ge=10, le=360)
    distance_km: float | None = Field(default=None, ge=0, le=50)
    intensity: Intensity | None = None

    @field_validator("time")
    @classmethod
    def _check_time(cls, v: str) -> str:
        if not HHMM.match(v):
            raise ValueError("time debe ser HH:MM")
        return v

    @property
    def is_run(self) -> bool:
        return self.kind in RUN_KINDS


class DayTargets(BaseModel):
    day: date
    kcal_target: int = Field(ge=1200, le=7000)
    protein_target_g: int = Field(ge=60, le=300)
    focus: str = Field(default="", max_length=200)


class PlanBundle(BaseModel):
    """Plan para un rango de días: sesiones + objetivos diarios."""

    sessions: list[SessionPlan] = Field(default_factory=list)
    days: list[DayTargets] = Field(default_factory=list)
    notes: str = ""
