"""El programa de cada cuenta: fase del día, carrera objetivo y fechas clave.

La cuenta original sigue con su plan a medida (`maraton2027`: engine/calendar.py y
engine/training.py, sin cambios). El resto usa el plan general (engine/general.py) con las
preferencias de su perfil.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from kairos.engine import general as gen
from kairos.engine.calendar import (
    MARATHON_PLAN_START,
    RACE_DATE,
    TARGET_TIME_DECISION,
    Phase,
    phase_for,
    week_start,
)
from kairos.infra.models import Profile

CUSTOM = "maraton2027"
CUSTOM_RACE = ("Maratón de primavera", RACE_DATE, 42.195)
CUSTOM_KEY_DATES: dict[date, str] = {
    MARATHON_PLAN_START: "Empieza el plan de maratón",
    TARGET_TIME_DECISION: "Decidir objetivo de tiempo del maratón",
    RACE_DATE: "Maratón de primavera",
}


@dataclass(frozen=True)
class Program:
    custom: bool
    prefs: gen.GeneralPrefs | None
    race_name: str | None
    race_date: date | None
    race_km: float | None

    def phase(self, d: date) -> Phase:
        if self.prefs is None:
            return phase_for(d)
        return gen.phase(self.prefs, d)

    def days_to_race(self, d: date) -> int | None:
        if self.race_date is None or self.race_date < d:
            return None
        return (self.race_date - d).days

    def key_dates(self) -> dict[date, str]:
        if self.custom:
            return dict(CUSTOM_KEY_DATES)
        if self.race_date and self.race_name:
            return {self.race_date: self.race_name}
        return {}


def prefs_of(profile: Profile, fallback_start: date) -> gen.GeneralPrefs:
    acts = set(profile.activities or [])
    return gen.GeneralPrefs(
        start=profile.plan_start or week_start(fallback_start),
        goal=profile.goal_type if profile.goal_type in gen.GOALS else "fitness",
        days=min(6, max(2, profile.days_per_week)),
        run="run" in acts or not acts,
        strength="strength" in acts or not acts,
        level=profile.level if profile.level in ("new", "regular") else "new",
        train_time=profile.train_time or "18:30",
        race_name=profile.race_name,
        race_date=profile.race_date,
        race_km=profile.race_km,
    )


def program_of(profile: Profile, today: date | None = None) -> Program:
    if profile.program == CUSTOM:
        name, d, km = CUSTOM_RACE
        return Program(True, None, name, d, km)
    prefs = prefs_of(profile, today or profile.updated_at.date())
    if prefs.has_race:
        return Program(False, prefs, prefs.race_label, prefs.race_date, prefs.race_km)
    return Program(False, prefs, None, None, None)
