"""Plan general por reglas para cualquier cuenta que no sea la del plan a medida. Puro, sin IO.

Sale de lo que la persona elige en la bienvenida: objetivo, días por semana, qué le gusta hacer
(correr, fuerza), nivel, hora a la que entrena y, si la hay, una carrera con fecha y distancia.

Reglas (las mismas ideas que el plan a medida, sin sus fechas):
- Días fijos por semana según cuántos elige; la tirada larga siempre en fin de semana.
- Carrera: como mucho 3 días a la semana (guardrails). Sube ~3' por semana el rodaje y ~5' la
  tirada larga, con tope según la distancia objetivo. Cada 4.ª semana, descarga (-20 %).
- Nivel "empiezo": las 4 primeras semanas, correr y andar a intervalos.
- Nivel "ya entreno": desde la 3.ª semana, una sesión de calidad (fartlek o umbral) si corre
  2 días o más.
- Fuerza: cuerpo completo A/B (torso/pierna si son 4 o más días de fuerza); series y repeticiones
  según el objetivo.
- Con carrera: puesta a punto de 1-3 semanas según la distancia, sesión de carrera ese día y una
  semana suave después.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time, timedelta

from kairos.domain.enums import SessionKind
from kairos.domain.types import Intensity, SessionPlan
from kairos.engine.calendar import Phase, add_minutes, fmt_hhmm, parse_hhmm, week_start
from kairos.engine.paces import Paces

GOALS = ("fat_loss", "muscle", "fitness", "race")
GOAL_LABEL = {
    "fat_loss": "Perder grasa",
    "muscle": "Ganar músculo",
    "fitness": "Ponerse en forma",
    "race": "Preparar carrera",
}
# Días de la semana (0 = lunes) según cuántos días entrena. El último, si es fin de semana,
# es el de la tirada larga.
SLOTS: dict[int, tuple[int, ...]] = {
    2: (1, 5),
    3: (0, 2, 5),
    4: (0, 1, 3, 5),
    5: (0, 1, 3, 4, 6),
    6: (0, 1, 2, 3, 4, 6),
}
MAX_RUNS = 3
WEEKEND_WINDOW = (time(8, 0), time(21, 0))
WINDOW_MIN = 150  # entre semana: desde su hora, 2 h 30' para empezar y terminar
LONG_TIME = time(9, 30)


@dataclass(frozen=True)
class GeneralPrefs:
    start: date  # día en que empezó el plan (las semanas cuentan desde su lunes)
    goal: str = "fitness"
    days: int = 3
    run: bool = True
    strength: bool = True
    level: str = "new"  # new | regular
    train_time: str = "18:30"
    race_name: str = ""
    race_date: date | None = None
    race_km: float | None = None

    @property
    def has_race(self) -> bool:
        return bool(self.race_date and self.race_km and self.race_date >= self.start)

    @property
    def race_label(self) -> str:
        if self.race_name:
            return self.race_name
        return f"Carrera de {self.race_km:g} km" if self.race_km else "Carrera"


def window(prefs: GeneralPrefs, d: date) -> tuple[time, time]:
    if d.weekday() >= 5:
        return WEEKEND_WINDOW
    t = parse_hhmm(prefs.train_time)
    return t, add_minutes(t, WINDOW_MIN)


def taper_weeks(km: float) -> int:
    return 1 if km <= 10 else 2 if km <= 21.1 else 3


def long_cap_min(prefs: GeneralPrefs) -> int:
    if not prefs.has_race:
        return 60 if prefs.level == "new" else 80
    km = prefs.race_km or 0
    return 50 if km <= 5 else 75 if km <= 10 else 120 if km <= 21.1 else 180


def week_index(prefs: GeneralPrefs, d: date) -> int:
    return max(0, (week_start(d) - week_start(prefs.start)).days // 7)


def phase(prefs: GeneralPrefs, d: date) -> Phase:
    k = week_index(prefs, d) + 1
    if prefs.has_race:
        assert prefs.race_date is not None and prefs.race_km is not None
        race = prefs.race_date
        if d == race:
            return Phase("race", None, f"Día de carrera: {prefs.race_label}")
        if d > race:
            if d - race <= timedelta(days=14):
                return Phase("recovery", None, f"Recuperación tras {prefs.race_label}")
            return Phase("base", k, f"{GOAL_LABEL[prefs.goal]} · semana {k}")
        total = week_index(prefs, race) + 1
        if week_start(race) - week_start(d) < timedelta(weeks=taper_weeks(prefs.race_km)):
            return Phase("taper", k, f"Puesta a punto · {prefs.race_label}")
        return Phase("base", k, f"{prefs.race_label} · semana {k}/{total}")
    return Phase("base", k, f"{GOAL_LABEL.get(prefs.goal, 'Plan')} · semana {k}")


# ----------------------------------------------------------------------------- sesiones


def _km(minutes: float, sec_per_km: int) -> float:
    return round(minutes * 60 / sec_per_km * 2) / 2


def _layout(prefs: GeneralPrefs) -> list[tuple[int, str]]:
    """(día de la semana, 'long' | 'run' | 'strength') para una semana normal."""
    days = min(6, max(2, prefs.days))
    slots = list(SLOTS[days])
    if prefs.run and prefs.strength:
        runs = min(MAX_RUNS, max(1, (days + 1) // 2))
    elif prefs.run:
        runs = min(MAX_RUNS, days)
    else:
        runs = 0
    strength = days - runs if (prefs.strength or runs < days) else 0
    out: list[tuple[int, str]] = []
    if runs and slots[-1] >= 5:
        out.append((slots.pop(), "long"))
        runs -= 1
    # Entre semana se alternan: nunca dos días seguidos de lo mismo si se puede evitar.
    kinds: list[str] = []
    a, b = ("strength", "run") if strength >= runs else ("run", "strength")
    na, nb = (strength, runs) if a == "strength" else (runs, strength)
    while na or nb:
        if na:
            kinds.append(a)
            na -= 1
        if nb:
            kinds.append(b)
            nb -= 1
    out += list(zip(slots, kinds, strict=False))
    return sorted(out)


def _session(
    d: date,
    t: time,
    kind: SessionKind,
    title: str,
    desc: str,
    minutes: float,
    km: float | None = None,
    intensity: Intensity | None = None,
) -> SessionPlan:
    return SessionPlan(
        day=d,
        time=fmt_hhmm(t),
        kind=kind,
        title=title,
        description=desc[:500],
        duration_min=max(10, min(360, round(minutes))),
        distance_km=km,
        intensity=intensity,
    )


STRENGTH_A = "Sentadilla, press de banca o flexiones, remo con mancuerna, plancha."
STRENGTH_B = "Peso muerto rumano, press militar, jalón o dominadas asistidas, zancadas, pallof."
UPPER = "Press de banca, remo, press militar, jalón, bíceps y tríceps."
LOWER = "Sentadilla, peso muerto rumano, zancadas, gemelo y core."


def _strength(prefs: GeneralPrefs, d: date, t: time, n: int, light: bool) -> SessionPlan:
    split = sum(1 for _, k in _layout(prefs) if k == "strength") >= 4
    if split:
        title, moves = ("Fuerza: torso", UPPER) if n % 2 == 0 else ("Fuerza: pierna", LOWER)
    else:
        title, moves = ("Fuerza A", STRENGTH_A) if n % 2 == 0 else ("Fuerza B", STRENGTH_B)
    if light:
        return _session(
            d,
            t,
            SessionKind.strength,
            f"{title} ligera",
            f"10' de movilidad. {moves} 2 series cómodas: mantener, no cansar.",
            30,
            None,
            "light",
        )
    if prefs.goal == "muscle":
        dose = "3-4 series de 8-12; para 1-2 repeticiones antes del fallo y sube carga cuando llegues a 12."
    elif prefs.goal == "fat_loss":
        dose = '3 series de 10-12 con descansos cortos (60-75"): mantén la fuerza mientras bajas.'
    else:
        dose = "3 series de 8-12 con técnica limpia."
    if prefs.level == "new":
        dose = "Técnica primero, cargas ligeras: 2-3 series de 10-12. " + dose.split(";")[0] + "."
    minutes = 40 if prefs.level == "new" else 55
    return _session(
        d,
        t,
        SessionKind.strength,
        title,
        f"10' de movilidad. {moves} {dose}",
        minutes,
        None,
        "heavy" if prefs.level == "regular" else "light",
    )


def _easy_desc(p: Paces, prefs: GeneralPrefs, k: int) -> str:
    if prefs.level == "new" and k < 4:
        run, walk = (1, 1) if k < 2 else (2, 1)
        return (
            f"Alterna {run}' corriendo muy suave y {walk}' andando. Puedes hablar mientras corres."
        )
    return f"Rodaje suave a {p.zone_txt('easy')}: tienes que poder hablar."


def build_general(start: date, end: date, prefs: GeneralPrefs, paces: Paces) -> list[SessionPlan]:
    """Sesiones de [start, end] (incluidos)."""
    out: list[SessionPlan] = []
    monday = week_start(start)
    while monday <= end:
        out += _week(monday, prefs, paces)
        monday += timedelta(days=7)
    return [s for s in out if max(start, prefs.start) <= s.day <= end]


def _week(monday: date, prefs: GeneralPrefs, p: Paces) -> list[SessionPlan]:
    k = week_index(prefs, monday)
    cutback = (k + 1) % 4 == 0
    factor = 0.8 if cutback else 1.0
    race = prefs.race_date if prefs.has_race else None
    taper_left: int | None = None  # semanas que faltan en la puesta a punto (0 = la de carrera)
    recovery = False
    if race is not None and prefs.race_km:
        weeks_to = (week_start(race) - monday).days // 7
        if 0 <= weeks_to < taper_weeks(prefs.race_km):
            taper_left = weeks_to
            factor = (0.5, 0.6, 0.75)[min(weeks_to, 2)]
        recovery = weeks_to == -1
    if recovery:
        factor = 0.5

    new = prefs.level == "new"
    easy_min = min(20 + 3 * k, 40) if new else min(30 + 3 * k, 50)
    long_min = min((30 if new else 45) + 5 * k, long_cap_min(prefs))
    runs_in_week = sum(1 for _, kind in _layout(prefs) if kind in ("run", "long"))
    quality_ok = not new and runs_in_week >= 2 and k >= 2 and not cutback and taper_left is None
    quality_done = False
    out: list[SessionPlan] = []
    n_strength = 0
    for wd, kind in _layout(prefs):
        d = monday + timedelta(days=wd)
        w_start, _ = window(prefs, d)
        if race is not None and race - timedelta(days=3) < d <= race + timedelta(days=3):
            continue  # descanso los 2 días antes de la carrera y los 3 de después
        if kind == "strength":
            out.append(_strength(prefs, d, w_start, n_strength, taper_left is not None))
            n_strength += 1
            continue
        if kind == "long" and not recovery:
            minutes = long_min * factor
            out.append(
                _session(
                    d,
                    LONG_TIME,
                    SessionKind.long_run,
                    f"Tirada larga {round(minutes)}'",
                    f"Todo el rato suave ({p.zone_txt('easy')}). Agua si pasa de 60'.",
                    minutes,
                    _km(minutes, p.easy[1]),
                    "long",
                )
            )
            continue
        minutes = easy_min * factor
        if quality_ok and not quality_done:
            quality_done = True
            if k % 2 == 0:
                reps = min(10, 6 + k // 2)
                out.append(
                    _session(
                        d,
                        w_start,
                        SessionKind.run,
                        f"Fartlek {reps}x1'",
                        f"10' suaves, {reps} veces 1' alegre / 1' suave, 5' suaves.",
                        15 + 2 * reps,
                        _km(15 + 2 * reps, p.easy_mid),
                        "quality",
                    )
                )
            else:
                reps = 3 if k < 8 else 4
                out.append(
                    _session(
                        d,
                        w_start,
                        SessionKind.run,
                        f"Umbral {reps}x8'",
                        f"10' suaves, {reps}x8' a {p.zone_txt('threshold')} con 2' trotando, 5' suaves.",
                        15 + reps * 10,
                        _km(15 + reps * 10, p.easy_mid),
                        "quality",
                    )
                )
            continue
        out.append(
            _session(
                d,
                w_start,
                SessionKind.run,
                f"Rodaje {round(minutes)}'",
                _easy_desc(p, prefs, k),
                minutes,
                _km(minutes, p.easy[1]),
                "easy",
            )
        )
    if race is not None and week_start(race) == monday and prefs.race_km:
        km = min(50.0, float(prefs.race_km))
        minutes = min(360, km * p.easy_mid * 0.9 / 60)
        kind = SessionKind.long_run if race.weekday() >= 5 else SessionKind.run
        t = LONG_TIME if race.weekday() >= 5 else window(prefs, race)[0]
        out = [s for s in out if s.day != race]
        out.append(
            _session(
                race,
                t,
                kind,
                f"{prefs.race_label} ({km:g} km)",
                "Sal más lento de lo que te pide el cuerpo y aprieta solo en el último tercio.",
                minutes,
                km,
                "race",
            )
        )
    return sorted(out, key=lambda s: (s.day, s.time))


def focus(d: date, sessions: list[SessionPlan], prefs: GeneralPrefs) -> str:
    if any(s.intensity == "race" for s in sessions):
        return "Día de carrera: salida conservadora y a disfrutar lo entrenado."
    if any(s.kind == SessionKind.long_run for s in sessions):
        return "Tirada larga tranquila y comer bien después: hidratos + proteína."
    if any(s.intensity == "quality" for s in sessions):
        return "Calidad: calienta bien y respeta los ritmos."
    if any(s.kind == SessionKind.run for s in sessions):
        return "Rodaje suave de verdad: lo que construye base es el volumen fácil."
    if any(s.kind == SessionKind.strength for s in sessions):
        if prefs.goal == "muscle":
            return "Fuerza: apunta cargas y repeticiones para subir poco a poco."
        return "Fuerza con técnica limpia, sin llegar al fallo."
    if prefs.goal == "fat_loss":
        return "Descanso: paseo largo, sueño y proteína en cada comida."
    return "Descanso real: paseo, sueño largo y proteína en cada comida."
