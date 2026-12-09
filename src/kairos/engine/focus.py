"""Foco: plan diario por bloques hacia una fecha, y su reparto cuando algo no se hace.

Reglas (deterministas, sin IA):
- Cada día tiene un límite de minutos: el de entre semana o el de fin de semana, salvo los días
  con límite propio (0 = ese día no hay plan).
- Un bloque no hecho (o lo que falta de uno a medias) va al primer día siguiente con hueco.
- Si no cabe en ninguno, se recorta lo de menos prioridad que siga pendiente: primero el área
  que va última en la lista, y dentro de ella lo más tardío. Nunca un bloque protegido ni uno de
  más prioridad que el que se mueve. Si ni así cabe, se recorta el propio bloque.
- Nunca se pasa de un límite ni se añaden horas: lo que no entra se recorta (alcance, no sueño).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

Outcome = Literal["done", "partial", "missed"]
PENDING = "pending"


@dataclass
class Block:
    id: int
    day: date
    minutes: int
    title: str
    area: str = ""
    protected: bool = False
    status: str = PENDING


@dataclass
class Limits:
    start: date
    end: date
    weekday_cap: int
    weekend_cap: int
    day_caps: dict[date, int] = field(default_factory=dict)
    areas: list[str] = field(default_factory=list)

    def cap(self, d: date) -> int:
        if d in self.day_caps:
            return self.day_caps[d]
        return self.weekend_cap if d.weekday() >= 5 else self.weekday_cap

    def rank(self, area: str) -> int:
        """0 = lo más importante. Un área desconocida va la última."""
        return self.areas.index(area) if area in self.areas else len(self.areas)


@dataclass
class Move:
    """Un cambio del reparto, para guardarlo y contarlo."""

    block_id: int | None  # None = bloque nuevo (lo que falta de uno a medias)
    title: str
    minutes: int
    from_day: date
    to_day: date | None  # None = recortado

    def text(self) -> str:
        if self.to_day is None:
            return f"Recortado: {self.title} ({self.minutes}')"
        return f"{self.title} ({self.minutes}') pasa al {self.to_day.day}"


def used(blocks: list[Block], d: date) -> int:
    return sum(b.minutes for b in blocks if b.day == d and b.status == PENDING)


def free(blocks: list[Block], limits: Limits, d: date) -> int:
    return limits.cap(d) - used(blocks, d)


def _place(blocks: list[Block], limits: Limits, minutes: int, after: date) -> date | None:
    d = after + timedelta(days=1)
    while d <= limits.end:
        if limits.cap(d) > 0 and free(blocks, limits, d) >= minutes:
            return d
        d += timedelta(days=1)
    return None


def reschedule(
    blocks: list[Block], limits: Limits, title: str, minutes: int, area: str, after: date
) -> tuple[date | None, list[Move]]:
    """Busca sitio a `minutes` de trabajo pendiente a partir del día siguiente a `after`.

    Si no hay hueco, elige el día donde recortar cueste menos: lo recortado, de la menor
    prioridad posible; a igualdad, menos minutos recortados; luego, el día más cercano. Marca
    lo recortado como 'cut' en `blocks`. Devuelve el día elegido (None = no cabe ni recortando,
    se recorta el propio bloque) y los recortes."""
    target = _place(blocks, limits, minutes, after)
    if target is not None:
        return target, []
    rank = limits.rank(area)
    best: tuple[tuple[int, int, int], date, list[Block]] | None = None
    d = after + timedelta(days=1)
    while d <= limits.end:
        if limits.cap(d) >= minutes:
            cuttable = sorted(
                (
                    b
                    for b in blocks
                    if b.day == d
                    and b.status == PENDING
                    and not b.protected
                    and limits.rank(b.area) > rank
                ),
                key=lambda b: (-limits.rank(b.area), -b.minutes, -b.id),
            )
            room, chosen = free(blocks, limits, d), []
            for b in cuttable:
                if room >= minutes:
                    break
                chosen.append(b)
                room += b.minutes
            if room >= minutes and chosen:
                key = (
                    -min(limits.rank(b.area) for b in chosen),
                    sum(b.minutes for b in chosen),
                    d.toordinal(),
                )
                if best is None or key < best[0]:
                    best = (key, d, chosen)
        d += timedelta(days=1)
    if best is None:
        return None, []
    _, day, chosen = best
    for b in chosen:
        b.status = "cut"
    return day, [Move(b.id, b.title, b.minutes, b.day, None) for b in chosen]


def days_left(today: date, target: date) -> int:
    return (target - today).days


def countdown(today: date, target: date, label: str) -> str:
    n = days_left(today, target)
    if n <= 0:
        return f"Hoy empieza {label}." if n == 0 else ""
    return f"Falta 1 día para {label}." if n == 1 else f"Faltan {n} días para {label}."
