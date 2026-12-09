"""Cumplimiento diario de la checklist y rachas. Lógica pura.

Cada ítem tiene un estado por día:
- marcado a mano (hecho / no hecho) → manda siempre;
- si no, los ítems automáticos (entreno / kcal / proteína) se deducen de los datos del día;
- si no hay datos → pendiente (None).

Puntuación del día (0-100) = peso de lo hecho / peso de lo que aplica ese día × 100. Lo pendiente
cuenta como no hecho (la puntuación es lo conseguido). Pesos por defecto por tipo de ítem
(`DEFAULT_WEIGHTS`); cada ítem puede llevar el suyo. Un día cuenta como cumplido con ≥ 80.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from kairos.domain.enums import ChecklistKind

DAY_DONE_THRESHOLD = 0.8  # un día cuenta como "cumplido" con ≥80 de puntuación
DEFAULT_WEIGHTS: dict[ChecklistKind, float] = {
    ChecklistKind.training: 3.0,
    ChecklistKind.kcal: 2.0,
    ChecklistKind.protein: 2.0,
    ChecklistKind.sleep: 2.0,
    ChecklistKind.alcohol: 1.0,
    ChecklistKind.manual: 1.0,
}
KCAL_LOW_FACTOR = 0.85  # comer muy por debajo tampoco es cumplir (nada de extremos)
KCAL_HIGH_MARGIN = 100
PROTEIN_OK_FACTOR = 0.9


@dataclass(frozen=True)
class ItemDef:
    id: int
    label: str
    kind: ChecklistKind
    active_until: date | None = None
    weight: float | None = None  # None = peso por defecto del tipo

    @property
    def w(self) -> float:
        return self.weight if self.weight is not None else DEFAULT_WEIGHTS.get(self.kind, 1.0)

    def applies(self, d: date) -> bool:
        return self.active_until is None or d <= self.active_until


@dataclass(frozen=True)
class DayFacts:
    """Datos del día necesarios para los ítems automáticos."""

    day: date
    planned_sessions: int = 0
    done_sessions: int = 0
    workouts_logged: int = 0
    meals_estimated: int = 0
    kcal: float = 0
    protein_g: float = 0
    kcal_target: int | None = None
    protein_target_g: int | None = None


@dataclass(frozen=True)
class ItemStatus:
    item_id: int
    label: str
    kind: ChecklistKind
    done: bool | None
    source: Literal["manual", "auto", "none"]
    weight: float = 1.0


@dataclass
class DayCompliance:
    day: date
    items: list[ItemStatus] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def done(self) -> int:
        return sum(1 for i in self.items if i.done)

    @property
    def ratio(self) -> float:
        return self.done / self.total if self.total else 0.0

    @property
    def score(self) -> int:
        """0-100, ponderado por el peso de cada ítem."""
        total = sum(i.weight for i in self.items)
        if total <= 0:
            return 0
        return round(100 * sum(i.weight for i in self.items if i.done) / total)

    @property
    def is_done_day(self) -> bool:
        return self.total > 0 and self.score >= DAY_DONE_THRESHOLD * 100

    @property
    def pending(self) -> list[ItemStatus]:
        return [i for i in self.items if i.done is None]

    @property
    def missed(self) -> list[ItemStatus]:
        return [i for i in self.items if i.done is False]


def auto_status(kind: ChecklistKind, facts: DayFacts, is_past: bool) -> bool | None:
    if kind == ChecklistKind.training:
        if facts.planned_sessions == 0:
            return True  # día de descanso planificado: cumplir es descansar
        if facts.done_sessions >= facts.planned_sessions or facts.workouts_logged > 0:
            return True
        return False if is_past else None
    if kind == ChecklistKind.kcal:
        if facts.meals_estimated == 0 or facts.kcal_target is None:
            return None
        low = facts.kcal_target * KCAL_LOW_FACTOR
        if facts.kcal > facts.kcal_target + KCAL_HIGH_MARGIN:
            return False
        if facts.kcal >= low:
            return True
        return False if is_past else None  # el día aún no ha terminado
    if kind == ChecklistKind.protein:
        if facts.meals_estimated == 0 or facts.protein_target_g is None:
            return None
        if facts.protein_g >= facts.protein_target_g * PROTEIN_OK_FACTOR:
            return True
        return False if is_past else None
    return None


def day_compliance(
    day: date,
    items: list[ItemDef],
    manual: dict[int, bool],
    facts: DayFacts,
    today: date,
) -> DayCompliance:
    out = DayCompliance(day)
    is_past = day < today
    for it in items:
        if not it.applies(day):
            continue
        if it.id in manual:
            out.items.append(ItemStatus(it.id, it.label, it.kind, manual[it.id], "manual", it.w))
            continue
        auto = auto_status(it.kind, facts, is_past)
        out.items.append(
            ItemStatus(it.id, it.label, it.kind, auto, "auto" if auto is not None else "none", it.w)
        )
    return out


def streak(days: dict[date, DayCompliance], today: date) -> int:
    """Días cumplidos seguidos terminando hoy (o ayer si hoy aún no está cumplido)."""
    d = today if (today in days and days[today].is_done_day) else today - timedelta(days=1)
    count = 0
    while d in days and days[d].is_done_day:
        count += 1
        d -= timedelta(days=1)
    return count


def item_streak(days: dict[date, DayCompliance], item_id: int, today: date) -> int:
    def done(d: date) -> bool:
        dc = days.get(d)
        return bool(dc and any(i.item_id == item_id and i.done for i in dc.items))

    d = today if done(today) else today - timedelta(days=1)
    count = 0
    while done(d):
        count += 1
        d -= timedelta(days=1)
    return count
