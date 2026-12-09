"""Replanificación determinista de una sesión perdida. Puro, sin IO.

Reglas (perfil + brief):
1. La tirada larga nunca se recoloca (ni se duplica): se retoma la progresión la semana siguiente.
2. Una sesión perdida solo se mueve dentro de su semana (lunes-domingo), a un día posterior a hoy.
3. El día de descanso real (sábado) no se toca.
4. Carreras: como mucho 1 por día y 3 por semana (moverla no suma, pero no puede caer en un día
   que ya tenga carrera).
5. Nunca dos sesiones duras seguidas (calidad, larga, carrera): una calidad movida no puede
   quedar pegada a otra dura.
6. Nunca pierna pesada el día antes de una calidad o larga (ni al revés al mover la calidad).
7. Si no hay hueco que cumpla todo, la sesión se descarta. Nunca se compensa alargando otra.
Cada decisión sale con su motivo en texto (plantilla), que se guarda y se enseña.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, time, timedelta

from kairos.domain.enums import SessionKind
from kairos.domain.types import HARD, SessionPlan
from kairos.engine.calendar import add_minutes, fmt_hhmm, parse_hhmm, week_start

WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
REST_WEEKDAY = 5


@dataclass(frozen=True)
class Move:
    session: SessionPlan
    to_day: date | None  # None = se descarta
    to_time: str | None
    reason: str


def _is_run(s: SessionPlan) -> bool:
    return s.is_run


def _hard(s: SessionPlan) -> bool:
    return (s.intensity or "") in HARD


def _heavy_legs(s: SessionPlan) -> bool:
    return s.intensity == "heavy"


def _end(s: SessionPlan) -> time:
    return add_minutes(parse_hhmm(s.time), s.duration_min)


def _slot(
    d: date,
    day_sessions: list[SessionPlan],
    minutes: int,
    window: Callable[[date], tuple[time, time]],
) -> time | None:
    """Hora de inicio en la franja del día, después de lo que ya haya ese día."""
    start, end = window(d)
    t = max([start, *(_end(s) for s in day_sessions)])
    if (t.hour * 60 + t.minute + minutes) > (end.hour * 60 + end.minute):
        return None
    return t


def replan_missed(
    missed: SessionPlan,
    week: list[SessionPlan],
    today: date,
    window: Callable[[date], tuple[time, time]],
) -> Move:
    """Decide qué hacer con `missed` (perdida). `week` = sesiones vivas (no hechas ni saltadas)
    de su semana, sin incluir `missed`."""
    label = missed.title
    if missed.intensity in ("long", "race") or missed.kind.value == "long_run":
        return Move(
            missed,
            None,
            None,
            f"{label}: la larga no se recoloca; la progresión sigue la semana que viene.",
        )
    if missed.kind == SessionKind.mma:
        return Move(
            missed,
            None,
            None,
            f"{label}: las clases tienen horario fijo; no se recoloca ni se compensa.",
        )
    monday = week_start(missed.day)
    by_day: dict[date, list[SessionPlan]] = {}
    for s in week:
        by_day.setdefault(s.day, []).append(s)

    def day_has(d: date, pred: Callable[[SessionPlan], bool]) -> bool:
        return any(pred(s) for s in by_day.get(d, []))

    candidates = [monday + timedelta(days=i) for i in range(7)]
    for d in candidates:
        if d <= today or d <= missed.day or d.weekday() == REST_WEEKDAY:
            continue
        prev, nxt = d - timedelta(days=1), d + timedelta(days=1)
        if _is_run(missed):
            if day_has(d, _is_run):
                continue
            if _hard(missed) and (
                day_has(prev, _hard) or day_has(nxt, _hard) or day_has(prev, _heavy_legs)
            ):
                continue
            if day_has(d, _heavy_legs) and _hard(missed):
                continue
        else:
            if day_has(d, lambda s: s.kind == missed.kind):
                continue
            if _heavy_legs(missed) and (day_has(nxt, _hard) or day_has(d, _hard)):
                continue
        t = _slot(d, by_day.get(d, []), missed.duration_min, window)
        if t is None:
            continue
        when = f"al {WEEKDAYS[d.weekday()]} a las {fmt_hhmm(t)}"
        return Move(
            missed,
            d,
            fmt_hhmm(t),
            f"{label}: movida {when}, primer hueco que respeta descansos y cargas.",
        )
    return Move(
        missed,
        None,
        None,
        f"{label}: sin hueco esta semana sin romper descansos; se descarta, no se compensa.",
    )


__all__ = ["Move", "replan_missed"]
