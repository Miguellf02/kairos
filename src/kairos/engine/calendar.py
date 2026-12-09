"""Fechas, fases de entrenamiento y franjas horarias. Lógica pura, sin BD."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

RACE_DATE = date(2027, 4, 25)  # Maratón de primavera
MARATHON_PLAN_START = date(2027, 1, 4)  # lunes: 16 semanas hasta el domingo de la carrera
MARATHON_PLAN_WEEKS = 16
MARATHON_PEAK_WEEK = 13  # después, taper (training.TrainingConfig.peak_week usa este valor)
BASE_PHASE_START = date(2026, 11, 30)  # lunes de la semana en que arranca la vuelta al running
TARGET_TIME_DECISION = date(2027, 2, 15)  # el objetivo de tiempo se decide a mediados de febrero
MMA_START = date(2026, 12, 21)  # lunes: primer día del trabajo nuevo; MMA sustituye al gym clásico
PLAN_REVIEW = date(2027, 3, 7)  # revisión del plan de 90 días (no antes)

PhaseName = Literal["base", "marathon", "taper", "race", "recovery"]


def now_local(tz: ZoneInfo) -> datetime:
    return datetime.now(tz)


def today_local(tz: ZoneInfo) -> date:
    return now_local(tz).date()


def week_start(d: date) -> date:
    """Lunes de la semana ISO de `d`."""
    return d - timedelta(days=d.weekday())


def daterange(start: date, days: int) -> list[date]:
    return [start + timedelta(days=i) for i in range(days)]


def parse_hhmm(value: str) -> time:
    hh, mm = value.strip().split(":")
    return time(int(hh), int(mm))


def fmt_hhmm(t: time) -> str:
    return f"{t.hour:02d}:{t.minute:02d}"


def add_minutes(t: time, minutes: int) -> time:
    total = t.hour * 60 + t.minute + minutes
    total = max(0, min(total, 23 * 60 + 59))
    return time(total // 60, total % 60)


@dataclass(frozen=True)
class Phase:
    name: PhaseName
    week: int | None  # semana del plan de maratón (1-16) si aplica
    label: str


def phase_for(d: date) -> Phase:
    if d < MARATHON_PLAN_START:
        return Phase("base", None, "Recuperar base (dic 2026)")
    if d == RACE_DATE:
        return Phase("race", MARATHON_PLAN_WEEKS, "Día de carrera: Maratón de primavera")
    if d > RACE_DATE:
        return Phase("recovery", None, "Recuperación post-maratón")
    week = (d - MARATHON_PLAN_START).days // 7 + 1
    if week > MARATHON_PEAK_WEEK:
        return Phase("taper", week, f"Plan maratón · semana {week}/{MARATHON_PLAN_WEEKS} (taper)")
    return Phase("marathon", week, f"Plan maratón · semana {week}/{MARATHON_PLAN_WEEKS}")


def base_week_index(d: date) -> int:
    """0 = semana del 30 nov 2026; crece cada semana de la fase base."""
    return max(0, (week_start(d) - BASE_PHASE_START).days // 7)


@dataclass(frozen=True)
class WorkBlock:
    start: time
    end: time
    label: str


def work_block_for(d: date, schedule: list[dict[str, Any]]) -> WorkBlock | None:
    """Horario de trabajo del día (None en fin de semana o fuera de cualquier tramo)."""
    if d.weekday() >= 5:
        return None
    for block in schedule:
        frm = _as_date(block.get("from"))
        until = _as_date(block.get("until"))
        if (frm is None or d >= frm) and (until is None or d <= until):
            return WorkBlock(
                parse_hhmm(str(block["start"])),
                parse_hhmm(str(block["end"])),
                str(block.get("label", "Trabajo")),
            )
    return None


def _as_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


EARLIEST_SESSION = time(7, 0)  # sueño > todo: nunca antes de las 07:00
WEEKEND_WINDOW = (time(8, 0), time(20, 0))
PRE_WORK_MARGIN_MIN = 45  # ducha + desplazamiento


def training_window(d: date, schedule: list[dict[str, Any]]) -> tuple[time, time]:
    """Franja en la que puede EMPEZAR y TERMINAR una sesión ese día.

    Entre semana: desde las 07:00, terminando 45' antes de entrar a trabajar. Con el trabajo nuevo (10:00)
    la franja es 07:00-09:15: carrera a las 07:00 o MMA de 08:00 a 09:00 junto a la oficina.
    Con el actual (09:00), 07:00-08:15.
    """
    work = work_block_for(d, schedule)
    if work is None:
        return WEEKEND_WINDOW if d.weekday() >= 5 else (EARLIEST_SESSION, time(12, 0))
    return EARLIEST_SESSION, add_minutes(work.start, -PRE_WORK_MARGIN_MIN)


WEEKDAY_NAMES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTH_NAMES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]  # fmt: skip


def human_date(d: date) -> str:
    """'Jueves, 3 de diciembre'."""
    return f"{WEEKDAY_NAMES[d.weekday()].capitalize()}, {d.day} de {MONTH_NAMES[d.month - 1]}"
