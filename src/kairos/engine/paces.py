"""Ritmos de entrenamiento a partir de una marca de referencia. Puro, sin IO.

Fuentes
-------
- VDOT (Daniels & Gilbert, "Oxygen Power", 1979; "Daniels' Running Formula"):
    VO2(v)   = −4,60 + 0,182258·v + 0,000104·v²            (v en m/min)
    %máx(t)  = 0,8 + 0,1894393·e^(−0,012778·t) + 0,2989558·e^(−0,1932605·t)   (t en min)
    VDOT     = VO2(d/t) / %máx(t)
- Predicción de otra distancia: se busca el tiempo que da el mismo VDOT (equivalente a las tablas
  de Daniels). Riegel (T2 = T1·(D2/D1)^1,06) se ofrece como contraste.
- Zonas (en % del VDOT, intensidad sobre la velocidad equivalente):
    suave 62-70 %, umbral 83-88 %, intervalos 95-100 %; maratón = ritmo previsto para 42,195 km.
- Desentrenamiento: −1,25 % de VDOT por semana de parón a partir de la 2.ª, con tope del 12 %
  (aproximación a la tabla de vuelta tras parón de Daniels). El parón se mide desde la marca hasta
  la primera carrera registrada después (o hasta hoy si aún no ha vuelto) y no cambia hasta que
  se registre una marca nueva: la forma no vuelve de golpe por volver a correr.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

MARATHON_M = 42195.0
HALF_M = 21097.5
RIEGEL_EXP = 1.06
DETRAIN_PER_WEEK = 0.0125
DETRAIN_MAX = 0.12

ZONES: dict[str, tuple[float, float]] = {
    "easy": (0.62, 0.70),
    "threshold": (0.83, 0.88),
    "interval": (0.95, 1.00),
}


def vo2(v_m_min: float) -> float:
    return -4.60 + 0.182258 * v_m_min + 0.000104 * v_m_min**2


def pct_max(t_min: float) -> float:
    return 0.8 + 0.1894393 * math.exp(-0.012778 * t_min) + 0.2989558 * math.exp(-0.1932605 * t_min)


def vdot(distance_m: float, time_s: float) -> float:
    t = time_s / 60
    return vo2(distance_m / t) / pct_max(t)


def velocity_for_vo2(target: float) -> float:
    """Inversa de vo2(v): velocidad (m/min) con ese consumo (raíz positiva de la cuadrática)."""
    a, b, c = 0.000104, 0.182258, -4.60 - target
    return (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)


def predict_time_s(v: float, distance_m: float) -> float:
    """Tiempo (s) para `distance_m` con VDOT `v`, por bisección (VDOT decrece con el tiempo)."""
    lo, hi = 60.0, 60.0 * 60 * 10
    for _ in range(80):
        mid = (lo + hi) / 2
        if vdot(distance_m, mid) > v:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def riegel_time_s(time_s: float, distance_m: float, target_m: float) -> float:
    return float(time_s * (target_m / distance_m) ** RIEGEL_EXP)


def detraining_factor(weeks_off: float) -> float:
    """Fracción de VDOT que se conserva tras `weeks_off` semanas sin correr."""
    lost = max(0.0, weeks_off - 1) * DETRAIN_PER_WEEK
    return 1 - min(DETRAIN_MAX, lost)


def sec_per_km(v_m_min: float) -> int:
    return round(60_000 / v_m_min)


def fmt_pace(s_per_km: int) -> str:
    return f"{s_per_km // 60}:{s_per_km % 60:02d}/km"


@dataclass(frozen=True)
class Paces:
    """Ritmos en s/km. Cada zona es (rápido, lento)."""

    vdot: float
    easy: tuple[int, int]
    marathon: int
    threshold: tuple[int, int]
    interval: tuple[int, int]
    predicted_marathon_s: int
    predicted_half_s: int

    def zone_txt(self, zone: str) -> str:
        if zone == "marathon":
            return fmt_pace(self.marathon)
        fast, slow = getattr(self, zone)
        return f"{fmt_pace(fast)[:-3]}-{fmt_pace(slow)}"

    @property
    def easy_mid(self) -> int:
        return (self.easy[0] + self.easy[1]) // 2


def paces_from_vdot(v: float) -> Paces:
    def zone(lo: float, hi: float) -> tuple[int, int]:
        return sec_per_km(velocity_for_vo2(v * hi)), sec_per_km(velocity_for_vo2(v * lo))

    mar = predict_time_s(v, MARATHON_M)
    return Paces(
        vdot=round(v, 1),
        easy=zone(*ZONES["easy"]),
        marathon=round(mar / (MARATHON_M / 1000)),
        threshold=zone(*ZONES["threshold"]),
        interval=zone(*ZONES["interval"]),
        predicted_marathon_s=round(mar),
        predicted_half_s=round(predict_time_s(v, HALF_M)),
    )


@dataclass(frozen=True)
class ReferenceRace:
    distance_km: float
    time_s: int
    on: date
    resumed_on: date | None = None  # primera carrera tras la marca (fin del parón)


def current_paces(ref: ReferenceRace, today: date) -> Paces:
    """Ritmos de hoy: VDOT de la marca × factor de desentrenamiento por el parón."""
    base = vdot(ref.distance_km * 1000, ref.time_s)
    end_of_break = min(ref.resumed_on or today, today)
    weeks_off = max(0.0, (end_of_break - ref.on).days / 7)
    return paces_from_vdot(base * detraining_factor(weeks_off))


__all__ = [
    "Paces",
    "ReferenceRace",
    "current_paces",
    "detraining_factor",
    "fmt_pace",
    "paces_from_vdot",
    "predict_time_s",
    "riegel_time_s",
    "vdot",
]
