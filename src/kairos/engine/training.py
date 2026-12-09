"""Generador del plan de entreno por reglas. Puro, sin IO ni LLM.

Plan de 90 días (7 dic 2026 - 7 mar 2027): desde el 21 dic el MMA sustituye al gym clásico.
Semana tipo desde el 21 dic: L MMA · M carrera · X MMA · J rodaje suave + pierna ligera y core
20' · V MMA · S descanso real · D tirada larga. MMA de 08:00 a 09:00 (gimnasio junto a la oficina),
carrera a las 07:00. La primera semana del trabajo nuevo, 2 clases como mucho (sin la del viernes).
MMA solo técnica hasta el maratón (intensidad "light"): nunca MMA intenso el día antes de la
calidad o la larga. Taper: 2 clases (L y X); semana de carrera: solo la del lunes.

Fases (del perfil):
- Base (hasta el 3 ene 2027): 3 rodajes suaves (2 entre semana + larga del domingo). Entre semana
  25, 30, 35, 40 y 45' en las cinco primeras semanas (`base_easy_min`); larga de ~8 km subiendo a 12-14 km.
  Antes del 21 dic (trabajo actual): pierna + core (lunes), empuje (miércoles), tirón (viernes).
- Maratón (16 semanas del 4 ene al 25 abr 2027): volumen semanal +10 % como máximo sobre la última
  semana de carga, descarga (−25 %) en las semanas 4, 8 y 12, pico en la 13 y taper de 3 semanas
  al 80/60/40 % del pico (la 16 incluye la carrera). Larga ≤ 50 % del volumen semanal con 3
  carreras (≤ 35 % con 4 o más), tope de 32 km y +2,5 km/semana como mucho.
  Semana: la de MMA de arriba, con la calidad el martes.
- Recuperación (tras la carrera): MMA de técnica (X y V).

Ritmos: `engine.paces` (VDOT de la marca de referencia). Cada sesión sale con día, hora (inicio de
la franja de entreno del día; la larga a las 09:00), duración, km y una descripción concreta.
La movilidad va dentro del calentamiento de fuerza (10'), no como sesión aparte.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, time, timedelta

from kairos.domain.enums import SessionKind
from kairos.domain.types import Intensity, SessionPlan
from kairos.engine.calendar import (
    BASE_PHASE_START,
    MARATHON_PEAK_WEEK,
    MARATHON_PLAN_START,
    MARATHON_PLAN_WEEKS,
    MMA_START,
    RACE_DATE,
    TARGET_TIME_DECISION,
    fmt_hhmm,
    week_start,
)
from kairos.engine.paces import Paces, fmt_pace

Window = Callable[[date], tuple[time, time]]

LEGS_HEAVY = (
    "10' de movilidad de cadera y tobillo. Sentadilla goblet, peso muerto rumano, zancadas, "
    "gemelo, plancha y pallof. Técnica limpia, sin llegar al fallo."
)
LEGS_LIGHT = (
    "10' de movilidad. Pierna ligera: sentadilla con poco peso, puente de glúteo, gemelo y core."
)
PUSH = (
    "10' de movilidad de hombro. Press banca o mancuernas, press militar, fondos o flexiones, "
    "elevaciones laterales y tríceps."
)
PULL = "10' de movilidad torácica. Dominadas (asistidas si hace falta), remo, jalón, face pull y bíceps."
MMA_DESC = (
    "Clase de MMA: técnica de striking y grappling. Sin sparring duro hasta después del maratón. "
    "Si llegas reventado, versión mínima: solo técnica, sin rondas. Molestia en rodilla, tobillo "
    "o gemelo: fuera el impacto antes que la carrera."
)
MMA_TAPER_DESC = "Taper del maratón: solo técnica suave, sin rondas ni impacto."
CORE_LEGS = (
    "Justo después del rodaje: puente de glúteo, zancada atrás, gemelo, plancha y pallof. "
    "Sin carga pesada: el domingo hay tirada larga."
)
MMA_TIME = time(8, 0)
MMA_MIN = 60
CORE_LEGS_MIN = 20


@dataclass(frozen=True)
class TrainingConfig:
    base_start: date = BASE_PHASE_START
    marathon_start: date = MARATHON_PLAN_START
    race_date: date = RACE_DATE
    plan_weeks: int = MARATHON_PLAN_WEEKS
    base_easy_min: tuple[int, ...] = (25, 30, 35, 40, 45)
    base_long_km: tuple[float, ...] = (8.0, 9.0, 10.0, 11.5, 12.5)
    max_weekly_increase: float = 0.10
    first_week_increase: float = 0.05
    cutback_weeks: tuple[int, ...] = (4, 8, 12)
    cutback: float = 0.25
    peak_week: int = MARATHON_PEAK_WEEK
    peak_weekly_km: float = 60.0
    taper: tuple[float, ...] = (0.8, 0.6, 0.4)  # semanas 14, 15, 16 sobre el pico
    long_share_3_runs: float = 0.50
    long_share: float = 0.35
    long_cap_km: float = 32.0
    long_step_km: float = 2.5
    long_time: time = time(9, 0)
    runs_per_week: int = 3
    mma_start: date = MMA_START


DEFAULT_TRAINING = TrainingConfig()


@dataclass(frozen=True)
class WeekPlan:
    monday: date
    phase: str
    week: int | None  # semana del plan de maratón (1-16)
    volume_km: float
    long_km: float
    quality_km: float
    easy_km: float
    cutback: bool
    sessions: list[SessionPlan] = field(default_factory=list)
    notes: tuple[str, ...] = ()


# ----------------------------------------------------------------------------- volumen


def _r(x: float, step: float = 0.5) -> float:
    return round(x / step) * step


def _floor(x: float, step: float = 0.5) -> float:
    """Redondeo hacia abajo: los límites (+10 %, % de larga) nunca se superan por redondeo."""
    return int(x / step + 1e-9) * step


def base_week_km(i: int, paces: Paces, cfg: TrainingConfig = DEFAULT_TRAINING) -> float:
    i = min(i, len(cfg.base_easy_min) - 1)
    easy_km = cfg.base_easy_min[i] * 60 / paces.easy[1]
    return 2 * easy_km + cfg.base_long_km[min(i, len(cfg.base_long_km) - 1)]


def marathon_volumes(start_km: float, cfg: TrainingConfig = DEFAULT_TRAINING) -> list[float]:
    """Volumen semanal (km) de las semanas 1..16. La 16 sin contar la carrera."""
    vols: list[float] = []
    build = start_km * (1 + cfg.first_week_increase)
    for w in range(1, cfg.peak_week + 1):
        if w in cfg.cutback_weeks:
            vols.append(build * (1 - cfg.cutback))
            continue
        if w > 1:
            build = min(build * (1 + cfg.max_weekly_increase), cfg.peak_weekly_km)
        vols.append(build)
    peak = max(vols)
    vols += [peak * f for f in cfg.taper]
    return [_floor(v) for v in vols[: cfg.plan_weeks]]


def long_runs(
    vols: list[float], first_long: float, cfg: TrainingConfig = DEFAULT_TRAINING
) -> list[float]:
    share = cfg.long_share_3_runs if cfg.runs_per_week <= 3 else cfg.long_share
    out: list[float] = []
    build = first_long
    for w, v in enumerate(vols, start=1):
        cap = min(cfg.long_cap_km, share * v)
        if w in cfg.cutback_weeks or w > cfg.peak_week:
            out.append(
                _floor(min(cap, build * (1 - cfg.cutback) if w in cfg.cutback_weeks else cap))
            )
            continue
        build = min(cap, build + cfg.long_step_km) if w > 1 else min(cap, build)
        out.append(_floor(build))
    return out


# ----------------------------------------------------------------------------- calidad


def _dur(km: float, s_per_km: int) -> float:
    return km * s_per_km / 60


def quality_session(week: int, km: float, p: Paces, day: date) -> tuple[str, str, int]:
    """(título, descripción, minutos) de la sesión de calidad de la semana `week`."""
    easy = p.easy[1]
    wu, cd = 2.0, 2.0
    main = max(0.0, km - wu - cd)
    tail = (
        " Hasta mediados de febrero, sin objetivo de tiempo: sensaciones."
        if day < TARGET_TIME_DECISION
        else ""
    )
    e_txt, t_txt, i_txt = p.zone_txt("easy"), p.zone_txt("threshold"), p.zone_txt("interval")
    m_txt = fmt_pace(p.marathon)
    kind = QUALITY_SEQUENCE[min(week, len(QUALITY_SEQUENCE)) - 1]
    if kind == "strides":
        mins = _dur(km, easy) + 4
        return (
            f"Rodaje {km:g} km + 6 rectas",
            f"Rodaje a {e_txt}. Al final, 6 rectas de 20\" progresivas con 1' andando.{tail}",
            round(mins),
        )
    if kind == "fartlek":
        n = 8
        mins = _dur(wu + cd, easy) + n * 2
        return (
            f"Fartlek {n}x1' alegre / 1' suave",
            f"{wu:g} km suaves a {e_txt}, {n} x (1' a {i_txt} + 1' suave), {cd:g} km suaves.{tail}",
            round(mins),
        )
    if kind == "threshold":
        n = int(max(2, min(5, main // 1.6)))
        mins = _dur(wu + cd, easy) + _dur(n * 1.6, p.threshold[1]) + 2 * (n - 1)
        return (
            f"Umbral {n}x1,6 km, rec 2'",
            f"{wu:g} km suaves a {e_txt}, {n} x 1,6 km a {t_txt} con 2' trotando, {cd:g} km suaves.{tail}",
            round(mins),
        )
    if kind == "intervals":
        n = int(max(4, min(6, main)))
        mins = _dur(wu + cd, easy) + _dur(n, p.interval[1]) + 2 * (n - 1)
        return (
            f"Series {n}x1 km, rec 2'",
            f"{wu:g} km suaves a {e_txt}, {n} x 1 km a {i_txt} con 2' trotando, {cd:g} km suaves.{tail}",
            round(mins),
        )
    if kind == "tempo":
        t = max(4.0, min(8.0, _r(main)))
        mins = _dur(wu + cd, easy) + _dur(t, p.threshold[1])
        return (
            f"Tempo {t:g} km a umbral",
            f"{wu:g} km suaves a {e_txt}, {t:g} km continuos a {t_txt}, {cd:g} km suaves.{tail}",
            round(mins),
        )
    if kind == "marathon_pace":
        m = max(4.0, min(12.0, _r(main)))
        mins = _dur(wu + cd, easy) + _dur(m, p.marathon)
        return (
            f"Ritmo maratón {m:g} km",
            f"{wu:g} km suaves a {e_txt}, {m:g} km a {m_txt} (ritmo maratón estimado), "
            f"{cd:g} km suaves.{tail}",
            round(mins),
        )
    # shakeout: semana de carrera
    return (
        "Rodaje 30' con 3x1' a ritmo maratón",
        f"30' a {e_txt} con 3 x 1' a {m_txt}. Piernas sueltas para el domingo.",
        30,
    )


QUALITY_SEQUENCE = [
    "strides", "strides", "fartlek", "strides",
    "threshold", "intervals", "tempo", "strides",
    "intervals", "marathon_pace", "tempo", "strides",
    "marathon_pace", "intervals", "marathon_pace", "shakeout",
]  # fmt: skip


# ----------------------------------------------------------------------------- semana


def _session(
    d: date,
    t: time,
    kind: SessionKind,
    intensity: Intensity,
    title: str,
    desc: str,
    minutes: float,
    km: float | None = None,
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


def _fit(minutes: float, d: date, window: Window) -> float:
    start, end = window(d)
    avail = (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
    return min(minutes, avail)


def _easy_desc(p: Paces, first_weeks: bool) -> str:
    txt = (
        f"5' andando rápido para calentar. Trote continuo a {p.zone_txt('easy')} (Z2, RPE 3-4/10: "
        "puedes hablar en frases completas). 5' andando y estirar gemelo y cuádriceps."
    )
    if first_weeks:
        txt += (
            " Vuelves de un parón: si el pulso se dispara o te ahogas, alterna 4' trote / 1' "
            "andando. Lo que cuenta es terminar con ganas de repetir."
        )
    return txt


def _long_desc(p: Paces, km: float) -> str:
    fuel = " Agua y algo de hidratos (gel o dátiles) a partir de los 75'." if km >= 16 else ""
    return (
        f"Muy suave a {fmt_pace(p.easy[1])}-{fmt_pace(p.easy[1] + 30)} (Z2).{fuel} "
        "Termina con sensación de poder seguir; al volver, hidratos + proteína."
    )


def base_week(
    monday: date, p: Paces, window: Window, cfg: TrainingConfig = DEFAULT_TRAINING
) -> WeekPlan:
    if monday >= cfg.mma_start:
        return _base_week_mma(monday, p, window, cfg)
    i = max(0, (monday - cfg.base_start).days // 7)
    ei = min(i, len(cfg.base_easy_min) - 1)
    easy_min = cfg.base_easy_min[ei]
    long_km = cfg.base_long_km[min(i, len(cfg.base_long_km) - 1)]
    easy_pace = p.easy[1]
    out: list[SessionPlan] = []
    notes: list[str] = []
    for wd in range(7):
        d = monday + timedelta(days=wd)
        start, _ = window(d)
        if wd == 0:
            out.append(
                _session(
                    d, start, SessionKind.strength, "heavy", "Legs: pierna + core", LEGS_HEAVY, 45
                )
            )
        elif wd in (1, 3):
            mins = _fit(easy_min, d, window)
            if mins < easy_min:
                notes.append(f"{d}: rodaje recortado a {mins:.0f}' para no llegar tarde al trabajo")
            km = _r(mins * 60 / easy_pace)
            out.append(
                _session(
                    d,
                    start,
                    SessionKind.run,
                    "easy",
                    f"Rodaje suave {mins:.0f}'",
                    _easy_desc(p, i < 3),
                    mins,
                    km,
                )
            )
        elif wd == 2:
            out.append(
                _session(
                    d,
                    start,
                    SessionKind.strength,
                    "light",
                    "Push: pecho, hombro y tríceps",
                    PUSH,
                    45,
                )
            )
        elif wd == 4:
            out.append(
                _session(
                    d, start, SessionKind.strength, "light", "Pull: espalda y bíceps", PULL, 45
                )
            )
        elif wd == 6:
            out.append(
                _session(
                    d,
                    cfg.long_time,
                    SessionKind.long_run,
                    "long",
                    f"Tirada larga {long_km:g} km",
                    _long_desc(p, long_km),
                    long_km * (easy_pace + 15) / 60,
                    long_km,
                )
            )
    easy_km = sum(s.distance_km or 0 for s in out if s.intensity == "easy")
    return WeekPlan(
        monday, "base", None, _r(easy_km + long_km), long_km, 0.0, easy_km, False, out, tuple(notes)
    )


def _mma(d: date, taper: bool = False) -> SessionPlan:
    return _session(
        d,
        MMA_TIME,
        SessionKind.mma,
        "light",
        "MMA (técnica suave)" if taper else "MMA",
        MMA_TAPER_DESC if taper else MMA_DESC,
        MMA_MIN,
    )


def _thursday(
    d: date, run_min: float, p: Paces, window: Window, title_km: bool, strength: bool = True
) -> tuple[list[SessionPlan], float, float]:
    """Rodaje suave a primera hora y, detrás, pierna ligera + core (20'). Devuelve las sesiones,
    los minutos y los km del rodaje (recortado si no cabe con la fuerza antes del trabajo)."""
    start, end = window(d)
    avail = (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
    extra = CORE_LEGS_MIN + 5 if strength else 0
    mins = min(run_min, avail - extra)
    km = _r(mins * 60 / p.easy[1])
    title = f"Rodaje suave {km:g} km" if title_km else f"Rodaje suave {mins:.0f}'"
    out = [_session(d, start, SessionKind.run, "easy", title, _easy_desc(p, False), mins, km)]
    if strength:
        t = time(*divmod(start.hour * 60 + start.minute + round(mins) + 5, 60))
        out.append(
            _session(
                d,
                t,
                SessionKind.strength,
                "light",
                "Pierna ligera + core",
                CORE_LEGS,
                CORE_LEGS_MIN,
            )
        )
    return out, mins, km


def _base_week_mma(monday: date, p: Paces, window: Window, cfg: TrainingConfig) -> WeekPlan:
    i = max(0, (monday - cfg.base_start).days // 7)
    easy_min = cfg.base_easy_min[min(i, len(cfg.base_easy_min) - 1)]
    long_km = cfg.base_long_km[min(i, len(cfg.base_long_km) - 1)]
    first_week = monday == cfg.mma_start
    out: list[SessionPlan] = []
    notes: list[str] = []
    if first_week:
        notes.append(
            "Primera semana en el trabajo nuevo: 2 clases de MMA como mucho; el viernes, descanso."
        )
    for wd in range(7):
        d = monday + timedelta(days=wd)
        start, _ = window(d)
        if wd in (0, 2) or (wd == 4 and not first_week):
            out.append(_mma(d))
        elif wd == 1:
            mins = _fit(easy_min, d, window)
            km = _r(mins * 60 / p.easy[1])
            out.append(
                _session(
                    d,
                    start,
                    SessionKind.run,
                    "easy",
                    f"Rodaje suave {mins:.0f}'",
                    _easy_desc(p, i < 3),
                    mins,
                    km,
                )
            )
        elif wd == 3:
            sessions, mins, _ = _thursday(d, easy_min, p, window, title_km=False)
            if mins < easy_min:
                notes.append(f"{d}: rodaje recortado a {mins:.0f}' para que quepa la fuerza")
            out += sessions
        elif wd == 6:
            out.append(
                _session(
                    d,
                    cfg.long_time,
                    SessionKind.long_run,
                    "long",
                    f"Tirada larga {long_km:g} km",
                    _long_desc(p, long_km),
                    long_km * (p.easy[1] + 15) / 60,
                    long_km,
                )
            )
    easy_km = sum(s.distance_km or 0 for s in out if s.intensity == "easy")
    return WeekPlan(
        monday, "base", None, _r(easy_km + long_km), long_km, 0.0, easy_km, False, out, tuple(notes)
    )


def marathon_week(
    week: int,
    volume: float,
    long_km: float,
    p: Paces,
    window: Window,
    cfg: TrainingConfig = DEFAULT_TRAINING,
) -> WeekPlan:
    monday = cfg.marathon_start + timedelta(weeks=week - 1)
    taper = week > cfg.peak_week
    race_week = week == cfg.plan_weeks
    rest_km = max(0.0, volume - long_km)
    q_km = _r(max(5.0, rest_km * 0.5))
    e_km = _r(max(4.0, rest_km - q_km))
    easy_pace = p.easy[1]
    out: list[SessionPlan] = []
    notes: list[str] = []
    for wd in range(7):
        d = monday + timedelta(days=wd)
        start, _ = window(d)
        if wd == 0 or (wd == 2 and not race_week) or (wd == 4 and not taper):
            out.append(_mma(d, taper))
        elif wd == 1:
            title, desc, mins = quality_session(week, q_km, p, d)
            fitted = _fit(mins, d, window)
            if fitted < mins:
                notes.append(
                    f"{d}: calidad recortada a {fitted:.0f}' para no llegar tarde al trabajo"
                )
            km = q_km if not race_week else _r(30 * 60 / easy_pace)
            out.append(
                _session(
                    d,
                    start,
                    SessionKind.run,
                    "quality" if not race_week else "easy",
                    title,
                    desc,
                    fitted,
                    _r(km * fitted / mins) if fitted < mins else km,
                )
            )
        elif wd == 3:
            sessions, _, km = _thursday(
                d, e_km * easy_pace / 60, p, window, title_km=True, strength=not race_week
            )
            if km < e_km:
                notes.append(f"{d}: rodaje recortado a {km:g} km por la franja horaria")
            out += sessions
        elif wd == 6:
            if d == cfg.race_date:
                out.append(
                    _session(
                        d,
                        cfg.long_time,
                        SessionKind.long_run,
                        "race",
                        "Maratón de primavera",
                        f"Salida conservadora: primeros 10 km a {fmt_pace(p.marathon + 10)} o más lento; "
                        "luego al ritmo que decidas en febrero. Gel cada 35-40'.",
                        p.predicted_marathon_s / 60,
                        42.2,
                    )
                )
            else:
                out.append(
                    _session(
                        d,
                        cfg.long_time,
                        SessionKind.long_run,
                        "long",
                        f"Tirada larga {long_km:g} km",
                        _long_desc(p, long_km),
                        long_km * (easy_pace + 15) / 60,
                        long_km,
                    )
                )
    run_km = sum(s.distance_km or 0 for s in out if s.intensity in ("easy", "quality", "long"))
    return WeekPlan(
        monday,
        "taper" if taper else "marathon",
        week,
        _r(run_km),
        long_km if not race_week else 0.0,
        q_km,
        e_km,
        week in cfg.cutback_weeks,
        out,
        tuple(notes),
    )


def recovery_week(monday: date, window: Window) -> WeekPlan:
    out = [_mma(monday + timedelta(days=wd), taper=True) for wd in (2, 4)]
    return WeekPlan(monday, "recovery", None, 0.0, 0.0, 0.0, 0.0, False, out)


@dataclass(frozen=True)
class TrainingPlan:
    weeks: list[WeekPlan]

    def sessions_between(self, start: date, end: date) -> list[SessionPlan]:
        return [s for w in self.weeks for s in w.sessions if start <= s.day <= end]

    def week_of(self, d: date) -> WeekPlan | None:
        monday = week_start(d)
        return next((w for w in self.weeks if w.monday == monday), None)


def build_training_plan(
    start: date, end: date, paces: Paces, window: Window, cfg: TrainingConfig = DEFAULT_TRAINING
) -> TrainingPlan:
    """Semanas completas que cubren [start, end]. Determinista: mismas entradas, mismo plan."""
    n_base = max(1, (cfg.marathon_start - cfg.base_start).days // 7)
    last_base = base_week_km(n_base - 1, paces, cfg)
    vols = marathon_volumes(last_base, cfg)
    longs = long_runs(vols, cfg.base_long_km[-1], cfg)
    weeks: list[WeekPlan] = []
    monday = week_start(start)
    while monday <= end:
        if monday < cfg.marathon_start:
            weeks.append(base_week(monday, paces, window, cfg))
        elif monday <= week_start(cfg.race_date):
            w = (monday - cfg.marathon_start).days // 7 + 1
            weeks.append(marathon_week(w, vols[w - 1], longs[w - 1], paces, window, cfg))
        else:
            weeks.append(recovery_week(monday, window))
        monday += timedelta(days=7)
    return TrainingPlan(weeks)


__all__ = [
    "DEFAULT_TRAINING",
    "TrainingConfig",
    "TrainingPlan",
    "WeekPlan",
    "build_training_plan",
    "long_runs",
    "marathon_volumes",
    "quality_session",
]
